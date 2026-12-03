"""Minimal headless-Chrome driver over the DevTools protocol for the purchase-workflow UI test.
Env: PYLIB (a folder with websocket-client), RG_CHROME_PROFILES (where throw-away Chrome profiles go; default: the
system temp folder)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE = "http://localhost:8080"
class Browser:
    def __init__(self, shots="."):
        self.shots = shots; os.makedirs(shots, exist_ok=True)
        port = 9300 + random.randint(0, 80); tag = random.randint(1000, 9999)
        self.port = port
        self.proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", "--user-data-dir=" + os.path.join(os.environ.get('RG_CHROME_PROFILES', __import__('tempfile').gettempdir()), f'prof-{tag}'),
                                      "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = None
        for _ in range(300):
            try:
                page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5).read()) if t["type"] == "page"); break
            except Exception as ex: self.err = ex; time.sleep(0.3)
        if not page: raise SystemExit("chrome: " + repr(getattr(self, "err", None)))
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60, suppress_origin=True); self.mid = 0
        self.events = []
        self.send("Page.enable"); self.send("Runtime.enable"); self.send("Network.enable"); self.send("Network.setBypassServiceWorker", bypass=True)
        self.send("Network.setUserAgentOverride", userAgent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        self.viewport(1366)
    def _ev(self, r):
        m = r.get("method")
        if m == "Runtime.exceptionThrown": self.events.append(("exception", r["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:300]))
        elif m == "Runtime.consoleAPICalled" and r["params"]["type"] == "error":
            self.events.append(("console", " ".join(str(a.get("value", a.get("description", "")))[:200] for a in r["params"]["args"])))
        elif m == "Network.responseReceived":
            st = r["params"]["response"]["status"]; u = r["params"]["response"]["url"]
            if st >= 400: self.events.append(("http", f"{st} {u}"))
    def send(self, m, **p):
        self.mid += 1; self.ws.send(json.dumps({"id": self.mid, "method": m, "params": p}))
        while True:
            r = json.loads(self.ws.recv())
            if r.get("id") == self.mid: return r.get("result", {})
            self._ev(r)
    def drain(self, s):
        end = time.time() + s; self.ws.settimeout(0.3)
        while time.time() < end:
            try: self._ev(json.loads(self.ws.recv()))
            except Exception: pass
        self.ws.settimeout(60)
    def js(self, x): return self.send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(self, p, w=3): self.send("Page.navigate", url=BASE + p); self.drain(w)
    def shot(self, n): open(os.path.join(self.shots, n + ".png"), "wb").write(base64.b64decode(self.send("Page.captureScreenshot", format="png")["data"]))
    def text(self): return (self.js("document.body.innerText") or "").replace("\u00a0", " ")
    def viewport(self, w): self.send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def wait_for(self, cond, s=20):
        end = time.time() + s
        while time.time() < end:
            if self.js(cond): return True
            self.drain(0.4)
        return bool(self.js(cond))
    def click(self, sel, txt, exact=True):
        cmp = "e.textContent.trim()===" + json.dumps(txt) if exact else "e.textContent.includes(" + json.dumps(txt) + ")"
        return self.js(f"(() => {{ const el=[...document.querySelectorAll({json.dumps(sel)})].find(e=>{cmp} && !e.disabled); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))};")
    def login(self, email, pw):
        self.go("/admin/login", 2); self.js("localStorage.clear(); sessionStorage.clear(); true"); self.go("/admin/login", 3)
        self.js("(() => {" + self.SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        return self.wait_for("!location.pathname.startsWith('/admin/login')", 25)
    def downloads_to(self, folder):
        """Lets the page save downloads into `folder` (browser-level setting, over the browser's own socket)."""
        folder = os.path.abspath(folder)
        os.makedirs(folder, exist_ok=True)
        url = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=5).read())["webSocketDebuggerUrl"]
        self.bws = websocket.create_connection(url, timeout=30, suppress_origin=True)
        self.bws.send(json.dumps({"id": 1, "method": "Browser.setDownloadBehavior", "params": {"behavior": "allow", "downloadPath": folder}}))
        while json.loads(self.bws.recv()).get("id") != 1:
            pass
    def fill(self, label, value, scope="document"):
        """Sets the input / select / textarea of the field labelled `label` (React-safe)."""
        return self.js("(() => {" + self.SET + f"const sc={scope}; if(!sc) return 'no scope'; const lab=[...sc.querySelectorAll('.field__label, label')].find(l=>l.textContent.replace('*','').trim()==={json.dumps(label)});"
                       "if(!lab) return 'no label'; const f=lab.closest('.field')||lab.parentElement; const el=(lab.htmlFor&&document.getElementById(lab.htmlFor))||f.querySelector('input,select,textarea');"
                       f"if(!el) return 'no input'; setv(el,{json.dumps(value)}); return true }})()")
    def fill_sel(self, selector, value):
        return self.js("(() => {" + self.SET + f"const el=document.querySelector({json.dumps(selector)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def close(self):
        try: self.ws.close()
        except Exception: pass
        self.proc.kill()
