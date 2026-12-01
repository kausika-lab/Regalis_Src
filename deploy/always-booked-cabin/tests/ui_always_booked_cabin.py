"""always-booked-cabin kit (30 Nov 2026): headless Chrome checks, LOCAL stack only, 1366 px and 390 px.
http://localhost:8080 (repo frontend/ with apply.mjs run) -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB
RegalisWorkSpace_Dev; mail to the SMTP sink on 127.0.0.1:2525 (stops first if nothing answers there).

CAB-C-03 ("Private Cabin 03" on Dev, "The Throne" on prod) carries the 'Always booked' block to 2099.
  A  Dev as it is   customer Book Workspace > Cabin, monthly: 1 month and 3 months from one start date, 1 month
                    from a second start date: the CAB-C-03 card is disabled and greyed out, its badge reads
                    "Booked", the card never says "Not available", a real mouse click on it neither asks for a
                    quote nor moves to the pay step. What the other cabins show is printed.
  B  with prices    CAB-C-01 and CAB-C-03 get a monthly price for the run (restored at the end, even after a
                    failure), so the block is the only reason CAB-C-03 is taken: CAB-C-03 still "Booked" and
                    unclickable, CAB-C-01 selectable and its click reaches the review step.
  C  hourly/daily   the page books a Cabin by the month only (no Duration, To date or start-time chips); if it
                    ever offers them this check fails and the hourly list must be tested.
  D  390 px         the same card, no page-wide horizontal scroll.
  E  admin          Admin > Bookings > New booking for the test customer: the same as A and B (at 1366 and 390).
No uncaught script errors.

Creates customer abcui-<run>@example.test through the normal sign-up (code read from SINK_MAIL_DIR); no
booking (the run never confirms or pays). MST_Workspace.PricePerMonth of CAB-C-01 / CAB-C-03 is changed only
during part B and put back. The customer stays.
Env: PYLIB (websocket-client), SINK_MAIL_DIR, SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / _PASSWORD."""
import base64, datetime as dt, email, glob, json, os, random, re, secrets, socket, string, subprocess, sys, time, urllib.error, urllib.request
from email import policy
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
MAIL = os.environ.get("SINK_MAIL_DIR") or os.path.join(HERE, "..", "..", "customer-portal", "tests", "mail")
BASE, API = "http://localhost:8080", "http://127.0.0.1:81/api"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
def call(method, path, token=None, body=None):
    for attempt in range(8):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if token: req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(10 + 5 * attempt); continue
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {}
    raise SystemExit("rate limited")
def sink_up():
    try:
        with socket.create_connection(("127.0.0.1", 2525), timeout=3) as so: return so.recv(100).startswith(b"220")
    except OSError: return False

try:
    with urllib.request.urlopen("http://127.0.0.1:81/health", timeout=10) as r: up = r.status == 200
except Exception: up = False
if not up: raise SystemExit("API health check did not return 200.")
if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")

CODE, OTHER_CODE = "CAB-C-03", "CAB-C-01"
WS, LOC = map(int, sql(f"SELECT WorkspaceId, LocationId FROM MST_Workspace WHERE WorkspaceCode='{CODE}' AND IsDeleted=0")[0])
OTHER = int(one(f"SELECT WorkspaceId FROM MST_Workspace WHERE WorkspaceCode='{OTHER_CODE}' AND IsDeleted=0"))
blk = sql(f"SELECT IsActive, CONVERT(char(10), EndUtc, 120) FROM TRN_WorkspaceBlock WHERE WorkspaceId={WS} AND ReasonNotes='Always booked' AND IsDeleted=0")
if not (len(blk) == 1 and blk[0] == ["1", "2099-12-31"]): raise SystemExit(f"the 'Always booked' block is not in place: {blk}")
DAYS = one(f"SELECT WorkingDays FROM MST_Location WHERE LocationId={LOC}").split(",")
WD = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
def open_day(k):
    d = dt.datetime.now(IST).date() + dt.timedelta(days=k)
    while WD[d.weekday()] not in DAYS: d += dt.timedelta(days=1)
    return d
D1, D2 = open_day(10), open_day(45)
PRICES0 = {w: one(f"SELECT ISNULL(CONVERT(varchar(30), PricePerMonth), 'NULL') FROM MST_Workspace WHERE WorkspaceId={w}") for w in (WS, OTHER)}

EMAIL = f"abcui-{RUN}@example.test"
PW = "Ab#" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14)) + "9a"
before = set(glob.glob(os.path.join(MAIL, "*.eml")))
s, b = call("POST", "/auth/register", body={"fullName": f"ABC UI {RUN}", "email": EMAIL, "mobileNumber": "+9195" + RUN + str(random.randint(100, 999)),
            "password": PW, "confirmPassword": PW, "companyName": "ABC Test Co", "addressLine1": "1 Test Street", "addressLine2": "Test Area",
            "city": "Bengaluru", "state": "Karnataka", "country": "India", "postalCode": "560098", "dateOfBirth": "1990-01-01", "gender": 1})
if s != 200: raise SystemExit(f"register: {s} {b}")
code = None
for _ in range(40):
    for f in sorted(set(glob.glob(os.path.join(MAIL, "*.eml"))) - before):
        msg = email.message_from_bytes(open(f, "rb").read(), policy=policy.default)
        if EMAIL not in (msg.get("X-Sink-Rcpt", "") + msg.get("To", "")): continue
        body = msg.get_body(preferencelist=("plain", "html"))
        m = re.search(r"\b(\d{6})\b", body.get_content() if body else "")
        if m: code = m.group(1)
    if code: break
    time.sleep(0.5)
if not code: raise SystemExit("no sign-up code in the sink")
s, b = call("POST", "/auth/verify-otp", body={"destination": EMAIL, "purpose": "registration", "code": code})
if s != 200: raise SystemExit(f"verify: {s} {b}")
CID = int(one(f"SELECT UserId FROM MST_User WHERE Email='{EMAIL}'"))
print(f"run {RUN}: {CODE}=ws {WS}, {OTHER_CODE}=ws {OTHER}, location {LOC}, start dates {D1} {D2}, prices {PRICES0}, customer {CID}", flush=True)

proc = ws = None
try:
    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-abc-prof-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid, events = 0, []
    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", {})
            events.append(r)
    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: events.append(json.loads(ws.recv()))
            except Exception: pass
        ws.settimeout(60)
    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n):
        path = os.path.abspath(os.path.join(SHOTS, n + ".png"))
        open(path, "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"])); return path
    def click(sel, txt, exact=False):
        cond = f"e.textContent.trim()==={json.dumps(txt)}" if exact else f"e.textContent.trim().includes({json.dumps(txt)})"
        return js(f"(() => {{ const el=[...document.querySelectorAll({json.dumps(sel)})].find(e=>{cond} && !e.disabled && e.offsetParent!==null); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
    def text(): return (js("document.body.innerText") or "").replace("\u00a0", " ")
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const byLabel=(t,root)=>{const l=[...(root||document).querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t && l.offsetParent!==null);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def labels(): return js("[...document.querySelectorAll('.toolbar--when label, .toolbar--when .field__label')].filter(l=>l.offsetParent!==null).map(l=>l.textContent.trim().replace(/\\s*\\*$/,''))") or []
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]
    def pick_title(t):
        return js(f"(() => {{ const c=[...document.querySelectorAll('.choice-card')].find(c=>c.offsetParent!==null && (c.querySelector('.choice-card__title')||c).textContent.trim()==={json.dumps(t)}); if(!c) return false; c.scrollIntoView({{block:'center'}}); c.click(); return true }})()")
    def cards():
        return js("""[...document.querySelectorAll('.choice-card')].filter(c=>c.offsetParent!==null && /CAB-/.test(c.textContent)).map(c=>({
            code:(c.textContent.match(/CAB-[A-Z]-\\d+/)||[''])[0], name:(c.querySelector('.choice-card__title span')||{}).textContent||'',
            disabled:c.disabled, aria:c.getAttribute('aria-disabled'), grey:(c.getAttribute('style')||'').includes('grayscale'),
            badge:((c.querySelector('.badge')||{}).textContent||'').trim(), text:c.innerText.replace(/\\s+/g,' ').trim()}))""") or []
    def on_workspace_step(): return js("[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==='Change dates' && b.offsetParent!==null)")
    def on_review_step(admin): return js("!!document.querySelector('[data-rg=admin-booking-confirm]')" if admin else "document.body.innerText.includes('Pay online')")
    def quote_requests(wid):
        return [e for e in events if e.get("method") == "Network.requestWillBeSent" and "/bookings/monthly/quote" in e["params"]["request"]["url"]
                and f'"workspaceId":{wid}' in (e["params"]["request"].get("postData") or "").replace(" ", "")]
    def mouse_click(code):
        r = js(f"(() => {{ const c=[...document.querySelectorAll('.choice-card')].find(c=>c.offsetParent!==null && c.textContent.includes({json.dumps(code)})); if(!c) return null; c.scrollIntoView({{block:'center'}}); const b=c.getBoundingClientRect(); return [b.left+b.width/2, b.top+b.height/2] }})()")
        if not r: return False
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            send("Input.dispatchMouseEvent", type=t, x=r[0], y=r[1], button="left", clickCount=1)
        drain(2.5); return True
    def login(path, user, pw):
        for attempt in range(6):
            go(path, 3); js("localStorage.clear(); sessionStorage.clear(); true"); go(path, 3)
            wait_for("!!document.querySelector('input[type=email]') && !!document.querySelector('form button[type=submit]')", 20)
            js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(user)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
            if wait_for("!location.pathname.includes('login')", 20): return True
            print(f"  login on {path} still on the login page (attempt {attempt + 1}): {text()[:160]!r}; backing off", flush=True)
            time.sleep(20 + 15 * attempt)
        return False

    def open_cabins(admin, day, months, w=1366):
        """Book Workspace > Cabin, start date, term, Find available workspaces; returns the cards."""
        all_ex.extend(exceptions()); events.clear()
        if admin:
            go("/admin/bookings", 4); click("button", "New booking"); drain(2)
            fill("Find customer", EMAIL)
            wait_for(f"(() => {{ const s=document.querySelector('[data-rg=admin-booking-customer] select, select[data-rg=admin-booking-customer]'); return !!s && s.value==='{CID}' }})()", 12)
            fill("Location", str(LOC)); drain(1)
        else:
            go("/book", 2)
            js(f"localStorage.setItem('regalis-ui', JSON.stringify({{state:{{sidebarCollapsed:false,locationId:{LOC}}},version:0}})); true"); go("/book", 4)
        wait_for("[...document.querySelectorAll('.choice-card')].some(c=>c.textContent.includes('Cabin'))", 12)
        pick_title("Cabin"); drain(1.5)
        fill("Starts on", day.isoformat()); drain(1)
        pick_title("1 month" if months == 1 else f"{months} months"); drain(0.8)
        click("button", "Find available workspaces"); drain(3)
        wait_for("[...document.querySelectorAll('.choice-card')].some(c=>/CAB-/.test(c.textContent))", 12)
        return cards()

    def check_throne(tag, cs, admin):
        t = next((c for c in cs if c["code"] == CODE), None)
        print(f"  {tag} cards: " + " | ".join(f"{c['code']} {'disabled' if c['disabled'] else 'selectable'} badge={c['badge']!r}" for c in cs), flush=True)
        check(f"{tag}: {CODE} card listed", t is not None, cs)
        if not t: return
        check(f"{tag}: {CODE} disabled (aria-disabled) and greyed out", t["disabled"] and t["aria"] == "true" and t["grey"], t)
        check(f"{tag}: {CODE} badge reads 'Booked'", t["badge"] == "Booked", t)
        check(f"{tag}: 'Not available' not on the {CODE} card", "not available" not in t["text"].lower(), t["text"])
        before_q = len(quote_requests(WS))
        mouse_click(CODE)
        check(f"{tag}: clicking {CODE} does nothing (still on Pick a workspace, no quote asked, not on review)",
              on_workspace_step() and not on_review_step(admin) and len(quote_requests(WS)) == before_q,
              (on_workspace_step(), on_review_step(admin), len(quote_requests(WS))))

    def check_other_selectable(tag, admin):
        o = next((c for c in cards() if c["code"] == OTHER_CODE), None)
        check(f"{tag}: {OTHER_CODE} selectable, no 'Booked' badge", bool(o) and not o["disabled"] and o["badge"] == "", o)
        if o and not o["disabled"]:
            mouse_click(OTHER_CODE)
            ok = wait_for("document.body.innerText.includes('Pay online')" if not admin else "!!document.querySelector('[data-rg=admin-booking-confirm]')", 12)
            check(f"{tag}: clicking {OTHER_CODE} reaches the review step", ok, text()[:300])
            return ok

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    viewport(1366)
    all_ex = []
    check("customer signed in", login("/login", EMAIL, PW), js("location.pathname"))

    # ---- A customer, Dev as it is -------------------------------------------------------------------------
    for day, months, n in ((D1, 1, "a1"), (D1, 3, "a2"), (D2, 1, "a3")):
        cs = open_cabins(False, day, months)
        p = shot(f"abc-1366-customer-{n}-{day}-{months}m")
        print(f"  screenshot {p}", flush=True)
        check_throne(f"A customer {day} x{months}", cs, False)
    # C: cabins offer no hourly / daily choice on this page
    go("/book", 4); pick_title("Cabin"); drain(1.5)
    lb = labels()
    hourly = js("!!document.querySelector('.slot-grid') || [...document.querySelectorAll('label')].some(l=>/^(Duration|To date|Date)$/.test(l.textContent.trim().replace(/\\s*\\*$/,'')) && l.offsetParent!==null)")
    check("C customer Cabin: monthly only ('Starts on' and Term; no Date / To date / Duration / start-time chips)",
          "Starts on" in lb and "Term" in text() and not hourly, (lb, hourly))

    # ---- B with monthly prices (restored in finally) ------------------------------------------------------
    sql(f"UPDATE MST_Workspace SET PricePerMonth = 25000 WHERE WorkspaceId IN ({WS},{OTHER})")
    for day, months, n in ((D1, 1, "b1"), (D2, 3, "b2")):
        cs = open_cabins(False, day, months)
        p = shot(f"abc-1366-customer-{n}-priced-{day}-{months}m"); print(f"  screenshot {p}", flush=True)
        check_throne(f"B customer priced {day} x{months}", cs, False)
        if check_other_selectable(f"B customer priced {day} x{months}", False): shot(f"abc-1366-customer-{n}-other-review")

    # ---- D 390 px -----------------------------------------------------------------------------------------
    viewport(390)
    cs = open_cabins(False, D1, 1)
    check("D 390 px customer: no page-wide horizontal scroll", no_hscroll(), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    p = shot("abc-390-customer-d1-1m"); print(f"  screenshot {p}", flush=True)
    check_throne(f"D 390 px customer {D1} x1", cs, False)
    viewport(1366)

    # ---- E admin New booking ------------------------------------------------------------------------------
    sql(f"UPDATE MST_Workspace SET PricePerMonth = {PRICES0[WS]} WHERE WorkspaceId={WS}; UPDATE MST_Workspace SET PricePerMonth = {PRICES0[OTHER]} WHERE WorkspaceId={OTHER}")
    if not login("/admin/login", ADMIN_EMAIL, ADMIN_PW):
        check("admin signed in", False, text()[:300])
    else:
        check("admin signed in", True)
        for day, months, n in ((D1, 1, "e1"), (D1, 3, "e2"), (D2, 1, "e3")):
            cs = open_cabins(True, day, months)
            p = shot(f"abc-1366-admin-{n}-{day}-{months}m"); print(f"  screenshot {p}", flush=True)
            check_throne(f"E admin {day} x{months}", cs, True)
        sql(f"UPDATE MST_Workspace SET PricePerMonth = 25000 WHERE WorkspaceId IN ({WS},{OTHER})")
        cs = open_cabins(True, D2, 3)
        p = shot(f"abc-1366-admin-e4-priced-{D2}-3m"); print(f"  screenshot {p}", flush=True)
        check_throne(f"E admin priced {D2} x3", cs, True)
        if check_other_selectable(f"E admin priced {D2} x3", True): shot("abc-1366-admin-e4-other-review")
        viewport(390)
        cs = open_cabins(True, D1, 1)
        check("E 390 px admin: no page-wide horizontal scroll", no_hscroll(), js("[document.documentElement.scrollWidth, window.innerWidth]"))
        p = shot("abc-390-admin-d1-1m"); print(f"  screenshot {p}", flush=True)
        check_throne(f"E 390 px admin {D1} x1", cs, True)
        viewport(1366)
    all_ex.extend(exceptions())
    check("no uncaught script errors", not all_ex, all_ex)
finally:
    for w, v in PRICES0.items():
        try: sql(f"UPDATE MST_Workspace SET PricePerMonth = {v} WHERE WorkspaceId={w}")
        except SystemExit as e: print("RESTORE FAILED", w, e, flush=True)
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    now = {w: one(f"SELECT ISNULL(CONVERT(varchar(30), PricePerMonth), 'NULL') FROM MST_Workspace WHERE WorkspaceId={w}") for w in PRICES0}
    nb = one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={CID}")
    print(f"clean-up: prices restored {now == PRICES0} {now}; bookings for the test customer {nb}; customer {EMAIL} kept", flush=True)

print(f"\n{sum(results)} / {len(results)} passed")
sys.exit(0 if all(results) else 1)
