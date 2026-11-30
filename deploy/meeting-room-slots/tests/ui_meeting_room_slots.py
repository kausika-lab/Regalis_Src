"""meeting-room-slots kit (30 Nov 2026): headless Chrome checks, LOCAL stack only, 1366 px and 390 px.
http://localhost:8080 (repo frontend/ with apply.mjs run) -> API :81 (D:\\Regalis\\local-dev\\api with the kit),
Dev DB RegalisWorkSpace_Dev; mail to the SMTP sink on 127.0.0.1:2525 (stops first if nothing answers there).

Book Workspace > Meeting Room: one "Date" field (no From / To date), Duration 1 to 8 hours (no 30 min, no
1.5 hours), start times 08:00, 09:10, 10:20 ... from the server's grid, fewer starts for a longer duration, the
chosen start kept when the duration changes while it is still free, the gap named in the hint; a booking made
end to end (Pay online, sandbox) is stored at the chosen grid time for whole hours. Desk and Cabin still show
"Starts on" and the terms; Customisation still has From date / To date. 390 px: no page-wide horizontal scroll.
No uncaught script errors. Admin > Bookings > New booking (only with REGALIS_ADMIN_EMAIL / _PASSWORD): the same
Meeting Room fields.

Creates customer mrsui-<run>@example.test through the normal sign-up (code read from SINK_MAIL_DIR) and one
booking, cancelled at the end through the API (refund to the test customer's wallet; the customer stays).
Env: PYLIB (websocket-client), SINK_MAIL_DIR, SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / _PASSWORD (optional)."""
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

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)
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
def h12(hhmm):
    t = dt.datetime.strptime(hhmm, "%H:%M"); return t.strftime("%I:%M ") + ("am" if t.hour < 12 else "pm")

if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
GAP = int(one("SELECT ISNULL((SELECT TOP 1 TRY_CAST(SettingValue AS int) FROM MST_AppSetting WHERE SettingKey='Booking.MeetingRoomGapMinutes' AND IsDeleted=0), 10)"))
MR_TYPE = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='MEETING_ROOM'"))
LOC = int(one(f"SELECT TOP 1 LocationId FROM MST_Workspace WHERE WorkspaceTypeId={MR_TYPE} AND IsBookable=1 AND IsActive=1 AND Status=1 AND IsDeleted=0"))
ROOMS = [int(r[0]) for r in sql(f"SELECT WorkspaceId FROM MST_Workspace WHERE WorkspaceTypeId={MR_TYPE} AND LocationId={LOC} AND IsBookable=1 AND IsActive=1 AND Status=1 AND IsDeleted=0")]
OPEN, CLOSE, DAYS = sql(f"SELECT CONVERT(char(5), WorkingHoursStart, 108), CONVERT(char(5), WorkingHoursEnd, 108), WorkingDays FROM MST_Location WHERE LocationId={LOC}")[0]
def grid(dur):
    o = dt.datetime.strptime(OPEN, "%H:%M"); c = dt.datetime.strptime(CLOSE, "%H:%M"); out = []; s = o
    while s + dt.timedelta(minutes=dur) <= c: out.append(s.strftime("%H:%M")); s += dt.timedelta(minutes=60 + GAP)
    return out
def ist_sql(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
WD = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY = None
for k in range(20, 56):
    d = dt.datetime.now(IST).date() + dt.timedelta(days=k + random.randint(0, 3))
    if WD[d.weekday()] not in DAYS.split(","): continue
    n = one(f"SELECT COUNT(*) FROM TRN_Booking WHERE WorkspaceId IN ({','.join(map(str, ROOMS))}) AND Status IN (1,2,3) AND IsDeleted=0 AND StartUtc < '{ist_sql(d, CLOSE)}' AND EndUtc > '{ist_sql(d, OPEN)}'")
    if int(n) == 0: DAY = d; break
if not DAY: raise SystemExit("no free meeting-room day")
G1 = grid(60)

EMAIL = f"mrsui-{RUN}@example.test"
PW = "Mr#" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14)) + "9a"
before = set(glob.glob(os.path.join(MAIL, "*.eml")))
s, b = call("POST", "/auth/register", body={"fullName": f"MRS UI {RUN}", "email": EMAIL, "mobileNumber": "+9196" + RUN + str(random.randint(100, 999)),
            "password": PW, "confirmPassword": PW, "companyName": "MRS Test Co", "addressLine1": "1 Test Street", "addressLine2": "Test Area",
            "city": "Bengaluru", "state": "Karnataka", "country": "India", "postalCode": "560098", "dateOfBirth": "1990-01-01", "gender": 1})
if s != 200: raise SystemExit(f"register: {s} {b}")
code = None
for _ in range(40):
    for f in sorted(set(glob.glob(os.path.join(MAIL, "*.eml"))) - before):
        msg = email.message_from_bytes(open(f, "rb").read(), policy=policy.default)
        if EMAIL not in msg.get("X-Sink-Rcpt", ""): continue
        body = msg.get_body(preferencelist=("plain", "html"))
        m = re.search(r"\b(\d{6})\b", body.get_content() if body else "")
        if m: code = m.group(1)
    if code: break
    time.sleep(0.5)
s, b = call("POST", "/auth/verify-otp", body={"destination": EMAIL, "purpose": "registration", "code": code})
if s != 200: raise SystemExit(f"verify: {s} {b}")
CID = int(one(f"SELECT UserId FROM MST_User WHERE Email='{EMAIL}'"))
print(f"run {RUN}: {DAY}, location {LOC}, rooms {ROOMS}, gap {GAP}", flush=True)

proc = ws = None
try:
    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-mrs-prof-{RUN}",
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
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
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
    def wait_text(t, s=12): return wait_for(f"document.body.innerText.includes({json.dumps(t)})", s)
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const byLabel=(t,root)=>{const l=[...(root||document).querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t && l.offsetParent!==null);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def labels(): return js("[...document.querySelectorAll('.toolbar--when label, .toolbar--when .field__label')].filter(l=>l.offsetParent!==null).map(l=>l.textContent.trim().replace(/\\s*\\*$/,''))") or []
    def durations(): return js("(() => { const l=[...document.querySelectorAll('label')].find(l=>l.textContent.trim()==='Duration' && l.offsetParent!==null); if(!l) return null; const s=l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('select'); return s?[...s.options].map(o=>o.textContent.trim()):null })()")
    def chips(): return js("[...document.querySelectorAll('.slot-grid .slot-chip')].map(c=>({t:c.textContent.trim().toLowerCase(),d:c.disabled,s:c.className.includes('selected')}))") or []
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]
    def pick_type(name): return click(".choice-card", name) and drain(1.5) is None
    def wait_chips(n, s=12): return wait_for(f"document.querySelectorAll('.slot-grid .slot-chip').length === {n}", s)

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    viewport(1366)
    go("/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/login", 3)
    wait_for("!!document.querySelector('input[type=email]') && !!document.querySelector('form button[type=submit]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    wait_for("!location.pathname.includes('login')", 20)
    check("customer signed in", "login" not in (js("location.pathname") or ""), js("location.pathname"))

    go("/book", 4)
    check("Book Workspace: Meeting Room card", wait_for("[...document.querySelectorAll('.choice-card')].some(c=>c.textContent.includes('Meeting Room'))", 10))
    pick_type("Meeting Room")
    lb = labels()
    check("Meeting Room: one 'Date' field, no 'From date' / 'To date'", "Date" in lb and "From date" not in lb and "To date" not in lb, lb)
    du = durations()
    check("Meeting Room: Duration 1 to 8 hours, no '30 min' or '1.5 hours'", du == ["1 hour"] + [f"{h} hours" for h in range(2, 9)], du)
    fill("Date", DAY.isoformat()); drain(2)
    check(f"Meeting Room slots for {DAY}: {len(G1)} start times", wait_chips(len(G1)), len(chips()))
    ch = chips()
    check(f"start times {h12(G1[0])}, {h12(G1[1])}, {h12(G1[2])} ... {h12(G1[-1])}", [c["t"] for c in ch] == [h12(x) for x in G1], [c["t"] for c in ch])
    check(f"hint names the {GAP}-minute gap and one date", wait_text(f"{GAP}-minute gap", 5) and "Booked by the whole hour on one date" in text(), text()[:600])
    shot("mrs-1366-meeting-room")
    fill("Duration", "480"); drain(2)
    G8 = grid(480)
    check(f"8 hours: {len(G8)} starts, last {h12(G8[-1])}", wait_chips(len(G8)) and [c["t"] for c in chips()] == [h12(x) for x in G8], [c["t"] for c in chips()])
    fill("Duration", "60"); wait_chips(len(G1))
    click(".slot-grid .slot-chip", h12(G1[1]), exact=True); drain(0.5)
    fill("Duration", "120"); drain(2); wait_chips(len(grid(120)))
    sel = [c["t"] for c in chips() if c["s"]]
    check(f"chosen start {h12(G1[1])} kept after changing the duration to 2 hours (still free)", sel == [h12(G1[1])], sel)
    fill("Duration", "60"); drain(2)
    click("button", "Find available workspaces"); drain(3)
    check("workspace step: 'Available ... · 60 min' and the meeting rooms", wait_text("60 min", 8) and wait_for("document.querySelectorAll('.choice-card').length >= 1", 8), text()[:400])
    js("(() => { const c=[...document.querySelectorAll('.choice-card')].find(c=>!c.disabled && c.offsetParent!==null); c.click(); return true })()"); drain(3)
    check("review step reached", wait_text("Pay online", 10), text()[:400])
    click("button", "Pay online"); drain(6)
    wait_for("document.body.innerText.includes('REG-')", 15)
    row = sql(f"SELECT TOP 1 BookingId, Status, CONVERT(varchar(19), StartUtc, 120), DurationMinutes, WorkspaceTypeId FROM TRN_Booking WHERE CustomerId={CID} ORDER BY BookingId DESC")
    BID = int(row[0][0]) if row else None
    check(f"booked end to end: Confirmed, {DAY} {G1[1]} IST, 60 min, Meeting Room", bool(row) and row[0][1] == "2" and row[0][2] == ist_sql(DAY, G1[1]) and row[0][3] == "60" and int(row[0][4]) == MR_TYPE, row)
    shot("mrs-1366-done")

    go("/book", 4); pick_type("Desk")
    lb = labels()
    check("Desk unchanged: 'Starts on', no Date / To date / Duration", "Starts on" in lb and "To date" not in lb and "Date" not in lb and durations() is None, lb)
    pick_type("Cabin")
    lb = labels()
    check("Cabin unchanged: 'Starts on'", "Starts on" in lb and "To date" not in lb, lb)
    pick_type("Customisation")
    lb = labels()
    check("Customisation unchanged: 'From date' and 'To date'", "From date" in lb and "To date" in lb, lb)

    viewport(390); go("/book", 4); pick_type("Meeting Room"); fill("Date", DAY.isoformat()); drain(2)
    check("390 px: Meeting Room 'Date', chips shown, no horizontal scroll", "Date" in labels() and wait_for("document.querySelectorAll('.slot-grid .slot-chip').length > 0", 8) and no_hscroll(), (labels(), js("document.documentElement.scrollWidth")))
    shot("mrs-390-meeting-room")
    viewport(1366)

    if ADMIN_EMAIL and ADMIN_PW:
        go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
        wait_for("!!document.querySelector('input[type=email]') && !!document.querySelector('form button[type=submit]')", 20)
        js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
        wait_for("!location.pathname.includes('login')", 20); go("/admin/bookings", 4)
        click("button", "New booking"); drain(2)
        fill("Find customer", EMAIL); drain(3)
        pick_type("Meeting Room"); lb = labels()
        check("admin New booking, Meeting Room: one 'Date', durations 1 to 8 hours", "Date" in lb and "To date" not in lb and durations() == ["1 hour"] + [f"{h} hours" for h in range(2, 9)], (lb, durations()))
        fill("Date", DAY.isoformat()); drain(2)
        check("admin New booking: the same start times", wait_chips(len(G1)) and [c["t"] for c in chips()] == [h12(x) for x in G1], [c["t"] for c in chips()])
    else:
        print("SKIP admin New booking (set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD)", flush=True)
    ex = exceptions()
    check("no uncaught script errors", not ex, ex)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    s, b = call("POST", "/auth/login", body={"email": EMAIL, "password": PW, "portal": "customer"})
    tok = (b.get("data") or {}).get("accessToken")
    for (bid,) in sql(f"SELECT BookingId FROM TRN_Booking WHERE CustomerId={CID} AND Status IN (1,2,3)"):
        call("POST", f"/bookings/{bid}/cancel", tok, {"reason": f"MRS UI test {RUN} clean-up"})
    print(f"clean-up: open bookings left {one(f'SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={CID} AND Status IN (1,2,3)')}; customer {EMAIL} kept", flush=True)

print(f"\n{sum(results)} / {len(results)} passed")
sys.exit(0 if all(results) else 1)
