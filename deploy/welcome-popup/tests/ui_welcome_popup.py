"""welcome-popup kit (1 Dec 2026): headless Chrome checks, LOCAL stack only.
http://localhost:8080 -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev; mail to the SMTP sink on
127.0.0.1:2525 (stops first if nothing answers there).

  A  1366 px, newly registered customer signs in: the pop-up shows over the customer home with the exact title and
     both lines, the brand crown and a Get Started button; Get Started closes it, the customer home ("/") is open,
     the flag is 1; reload and a new sign-in: no pop-up
  B  390 px, another new customer: the pop-up fits the screen (no sideways scroll, inside the viewport), Get Started
     is full width; the close button (X) also marks it seen, and the page does not move
  C  the "seen" call fails (blocked in the browser): the pop-up still closes and Get Started still opens "/"; the
     flag stays 0 on the server; it does not come back in the same browser session
  D  existing customer (flag 1) and a customer added by an administrator: no pop-up
  E  admin portal: no pop-up and no call to /api/customer/welcome
  F  customer pages open as before (home, bookings) with the pop-up closed; no uncaught script errors

Creates qa-wp-<run>-*@example.test customers and soft-deletes them at the end. Sign-ins: qa_accounts.py.
Env: SINK_MAIL_DIR, PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/welcome-popup/evidence, not committed)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, api, one, sink_up, sql
import wp_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
RUN = str(random.randint(10000, 99999))
TITLE = "Welcome to Regalis Workspace!"
LINE1 = "Thank you for registering with Regalis Workspace. We're delighted to have you with us!"
LINE2 = "Explore our workspace solutions and enjoy a seamless booking experience."
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
CUSTOMERS, proc, ws = [], None, None
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    a_id, a_em, a_pw = fx.signup(RUN, "ui-a"); CUSTOMERS.append(a_id)
    b_id, b_em, b_pw = fx.signup(RUN, "ui-b"); CUSTOMERS.append(b_id)
    c_id, c_em, c_pw = fx.signup(RUN, "ui-c"); CUSTOMERS.append(c_id)
    e_id, e_em, e_pw = fx.signup(RUN, "ui-old"); CUSTOMERS.append(e_id)
    sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId = {e_id}")  # as the migration left every existing customer
    body = fx.addr(f"qa-wp-{RUN}-ui-admin@example.test", f"QA WP {RUN} ui-admin")
    s, b = api("POST", "/customers", body, token=TOK)
    if s != 201: raise SystemExit(f"POST /customers: {s} {b}")
    d_id = int(b["data"]["userId"]); CUSTOMERS.append(d_id); d_em = body["email"]; d_pw = fx.set_password(d_id)

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-wp-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    ERRORS, REQS, PAUSED = [], [], []

    def note(m):
        meth = m.get("method")
        if meth == "Runtime.exceptionThrown":
            ERRORS.append(m["params"]["exceptionDetails"].get("exception", {}).get("description") or m["params"]["exceptionDetails"].get("text"))
        elif meth == "Network.requestWillBeSent":
            REQS.append(m["params"]["request"]["method"] + " " + m["params"]["request"]["url"])
        elif meth == "Fetch.requestPaused":
            PAUSED.append(m["params"]["requestId"])

    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", {})
            note(r)

    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: note(json.loads(ws.recv()))
            except Exception: pass
            while PAUSED:  # requests blocked in part C
                send("Fetch.failRequest", requestId=PAUSED.pop(0), errorReason="Failed")
        ws.settimeout(60)

    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    POP = "document.querySelector('[data-testid=welcome-popup]')"
    def popup(): return bool(js(f"!!{POP}"))

    def signin(email, pw, portal="customer"):
        # The API allows 5 sign-ins a minute per IP ("auth" rate limit); on a refusal wait and try again.
        done = ("location.pathname.startsWith('/admin') && !location.pathname.includes('login')" if portal == "admin" else
                "!['/login','/verify-otp','/onboarding'].includes(location.pathname) && !!document.querySelector('.sidebar, nav, main')")
        for attempt in range(5):
            js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login" if portal == "admin" else "/login", 3)
            js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
               + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
            if wait_for(done, 15):
                return True
            print(f"  (sign-in refused, attempt {attempt + 1}; waiting for the rate-limit window)", flush=True)
            drain(20)
        return False

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)

    # ---- A 1366 -------------------------------------------------------------------------------------------
    viewport(1366)
    check("A.1 new customer signs in", signin(a_em, a_pw), js("location.pathname"))
    check("A.2 the welcome pop-up appears", wait_for(f"!!{POP}", 12))
    drain(0.8)
    shot("wp-01-popup-1366")
    check("A.3 title exactly 'Welcome to Regalis Workspace!'", js("document.querySelector('.modal .modal__title')?.textContent") == TITLE,
          js("document.querySelector('.modal .modal__title')?.textContent"))
    paras = js(f"[...{POP}.querySelectorAll('p')].map(p=>p.textContent)") or []
    check("A.4 the two lines, exactly", paras == [LINE1, LINE2], paras)
    check("A.5 Get Started button in the footer", js("document.querySelector('.modal .modal__footer [data-testid=welcome-get-started]')?.textContent.trim()") == "Get Started")
    check("A.6 brand crown shown (image loaded)", js(f"(() => {{ const i={POP}.querySelector('img'); return !!i && i.complete && i.naturalWidth > 0 }})()") is True)
    check("A.7 uses the app's modal (overlay + .modal, aria-modal)", js("!!document.querySelector('.modal-overlay .modal[role=dialog][aria-modal=true]')") is True)
    check("A.8 desktop: button not stretched", (js("document.querySelector('[data-testid=welcome-get-started]').getBoundingClientRect().width") or 999) < 300)
    js("document.querySelector('[data-testid=welcome-get-started]').click(); true")
    check("A.9 Get Started closes the pop-up", wait_for(f"!{POP}", 10))
    check("A.10 customer home ('/') is open", wait_for("location.pathname === '/'", 5), js("location.pathname"))
    drain(1)
    check("A.11 flag 1 on the server", fx.flag(a_id)[0] == 1, fx.flag(a_id))
    shot("wp-02-after-get-started-1366")
    go("/", 4)
    check("A.12 reload: no pop-up", not popup())
    check("A.13 a new sign-in: no pop-up", signin(a_em, a_pw) and not wait_for(f"!!{POP}", 4))
    go("/bookings", 4)
    check("F.1 My Bookings opens, no pop-up", js("location.pathname") == "/bookings" and not popup())

    # ---- B 390 --------------------------------------------------------------------------------------------
    viewport(390)
    check("B.1 new customer signs in at 390 px", signin(b_em, b_pw), js("location.pathname"))
    b_open = wait_for(f"!!{POP}", 12)
    check("B.2 pop-up appears", b_open)
    drain(0.8)
    shot("wp-03-popup-390")
    r = js("(() => { const m=document.querySelector('.modal').getBoundingClientRect(); return [m.left, m.right, m.top, m.bottom, innerWidth, innerHeight] })()")
    check("B.3 the pop-up is inside the 390 px viewport", r and r[0] >= 0 and r[1] <= r[4] and r[2] >= 0 and r[3] <= r[5], r)
    check("B.4 no sideways scroll", js("document.documentElement.scrollWidth <= innerWidth + 1") is True)
    bw = js("(() => { const b=document.querySelector('[data-testid=welcome-get-started]').getBoundingClientRect(); const f=document.querySelector('.modal__footer'); const cs=getComputedStyle(f); return [b.width, f.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)] })()")
    check("B.5 Get Started is full width on mobile", bw and abs(bw[0] - bw[1]) < 2, bw)
    where = js("location.pathname")
    js("document.querySelector('.modal__header button[aria-label=Close]').click(); true")
    check("B.6 the close button closes it", b_open and wait_for(f"!{POP}", 10))
    drain(1)
    check("B.7 ... marks it seen (flag 1) and the page does not move", fx.flag(b_id)[0] == 1 and js("location.pathname") == where, (fx.flag(b_id), where, js("location.pathname")))
    check("B.8 a new sign-in at 390 px: no pop-up", signin(b_em, b_pw) and not wait_for(f"!!{POP}", 4))

    # ---- C "seen" call fails ------------------------------------------------------------------------------
    viewport(1366)
    send("Fetch.enable", patterns=[{"urlPattern": "*customer/welcome-seen*", "requestStage": "Request"}])
    check("C.1 new customer signs in", signin(c_em, c_pw), js("location.pathname"))
    check("C.2 pop-up appears", wait_for(f"!!{POP}", 12))
    go_from = "/bookings"
    js(f"history.pushState({{}}, '', {json.dumps(go_from)}); dispatchEvent(new PopStateEvent('popstate')); true"); drain(1.5)
    js("document.querySelector('[data-testid=welcome-get-started]').click(); true")
    check("C.3 the call fails, the pop-up still closes", wait_for(f"!{POP}", 10))
    check("C.4 ... and Get Started moves from /bookings to the customer home", wait_for("location.pathname === '/'", 5), js("location.pathname"))
    check("C.5 flag still 0 on the server", fx.flag(c_id)[0] == 0, fx.flag(c_id))
    send("Fetch.disable")
    go("/", 4)
    check("C.6 reload in the same session: no pop-up", not wait_for(f"!!{POP}", 4))

    # ---- D existing / admin-created --------------------------------------------------------------------------
    check("D.1 existing customer signs in", signin(e_em, e_pw), js("location.pathname"))
    check("D.2 ... no pop-up", not wait_for(f"!!{POP}", 5))
    check("D.3 customer added by an administrator signs in", signin(d_em, d_pw), js("location.pathname"))
    check("D.4 ... no pop-up, flag settled to 1", not wait_for(f"!!{POP}", 5) and fx.flag(d_id)[0] == 1, fx.flag(d_id))
    shot("wp-04-existing-no-popup")

    # ---- E admin ------------------------------------------------------------------------------------------
    REQS.clear()
    check("E.1 admin signs in to the admin portal", signin(ADMIN_EMAIL, ADMIN_PW, "admin"), js("location.pathname"))
    drain(3)
    check("E.2 no pop-up in the admin portal", not popup())
    check("E.3 no call to /api/customer/welcome", not any("/customer/welcome" in r for r in REQS), [r for r in REQS if "welcome" in r])

    # ---- F ------------------------------------------------------------------------------------------------
    check("F.2 no uncaught script errors", not ERRORS, ERRORS)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    n = fx.remove(CUSTOMERS); m = staff.remove()
    print(f"cleanup: {n} test customers and {m} temporary staff accounts soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
