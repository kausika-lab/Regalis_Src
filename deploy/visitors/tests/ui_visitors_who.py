"""Headless Chrome checks for "Who is coming" (visitors kit, 15 Dec 2026), desktop (1366 px) and phone (390 px).
LOCAL stack only: http://localhost:8080 -> API :81, Dev DB with 20261215120000_VisitorsWhoIsComing, mail to a local
SMTP sink. The acceptance tests of the brief are numbered T1..T13 in the check names (T12 is API-only: see
e2e_visitors_who.py). Creates two customers "VisWhoUI ..." (vis-whoui-*@example.test, same company, pay later
allowed, wallet credited) and books meeting rooms through the customer's own Book Workspace page.
A failed wallet payment is simulated by answering the confirm call with a 500 in the browser (CDP Fetch); the API is
not touched. Everything created is removed at the end.
Env: PYLIB (websocket-client), SHOTS_DIR, REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import base64, json, os, random, subprocess, sys, time, urllib.request, urllib.error
import datetime as dt
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", "."); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
API = "http://127.0.0.1:81/api"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))


def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q); return r[0][0] if r else None


def api(method, path, token=None, body=None, params=None):
    url = API + path + ("?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items()) if params else "")
    for _ in range(8):
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if token: req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(15); continue
            return e.code, json.loads(e.read() or b"{}")
    raise SystemExit("rate limited")


def api_login(email, pw, portal):
    s, b = api("POST", "/auth/login", body={"email": email, "password": pw, "portal": portal})
    if s != 200: raise SystemExit(f"login {email}: {s} {b}")
    return b["data"]["accessToken"]


USERS = "Email LIKE 'vis-whoui-%@example.test'"
BOOKINGS = f"SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS})"


def purge():
    sql(f"""DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitId FROM TRN_VisitorVisit WHERE VisitorName LIKE 'VisWhoUI%' OR BookingId IN ({BOOKINGS});
        DECLARE @p TABLE (id bigint); INSERT INTO @p SELECT DISTINCT VisitorId FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorEvent WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorInvitation WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM MST_Visitor WHERE (VisitorId IN (SELECT id FROM @p) OR FullName LIKE 'VisWhoUI%') AND NOT EXISTS (SELECT 1 FROM TRN_VisitorVisit x WHERE x.VisitorId = MST_Visitor.VisitorId);
        DELETE FROM TRN_BookingAttendee WHERE BookingId IN ({BOOKINGS});
        DELETE FROM TRN_BookingAttendeeStatus WHERE BookingId IN ({BOOKINGS});
        DELETE FROM TRN_Notification WHERE ReferenceType IN ('VisitorVisit', 'VisitorAttendees') AND UserId IN (SELECT UserId FROM MST_User WHERE {USERS});
        UPDATE TRN_Booking SET Status = 5, CancelledUtc = SYSUTCDATETIME(), CancellationReason = 'visitors who ui cleanup' WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS}) AND Status IN (1, 2, 3);
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {USERS} AND IsDeleted = 0;""")


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
today = dt.datetime.now(dt.timezone.utc).astimezone(IST).date()
DAY1 = today + dt.timedelta(days=4)
while DAY1.weekday() == 6:
    DAY1 += dt.timedelta(days=1)
mob = lambda n: f"96{RUN}{n:03d}"
gmail = lambda n: f"vis-whoui-g{n}-{RUN}@example.test"

# ---- fixtures -----------------------------------------------------------------------------------------
purge()
admin_t = api_login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"], "admin")
ROLE = int(one("SELECT RoleId FROM MST_Role WHERE RoleCode='CUSTOMER'"))


def make(tag, name):
    em, pw = f"vis-whoui-{tag}{RUN}@example.test", "VisWhoUi#" + RUN + "x"
    s, b = api("POST", "/users", admin_t, {"fullName": name, "email": em, "mobileNumber": f"+9186{RUN}{random.randint(100, 999)}", "password": pw, "userType": 1,
                                           "roleIds": [ROLE], "companyName": "VisWhoUI Partners", "defaultLocationId": 2})
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', AddressLine2='Block A', City='Bengaluru', State='Karnataka',"
        f" Country='India', PostalCode='560098', Gender=2, PayLaterAllowed=1 WHERE UserId={uid}")
    if one("SELECT COUNT(*) FROM sys.columns WHERE object_id = OBJECT_ID('MST_User') AND name = 'WelcomeShown'") == "1":
        sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId={uid}")
    return uid, em, pw


cid, cust_email, cust_pw = make("c1", "VisWhoUI Meera Booker")
c2id, _, _ = make("c2", "VisWhoUI Arjun Colleague")
api("POST", f"/wallet/{cid}/adjust", admin_t, {"direction": "credit", "amount": 20000, "reason": "VisWhoUI test"})
api("PUT", "/admin/visitors/settings", admin_t, {"values": {"rooms.attendeesRequiredToPay": "soft"}})

# ---- browser ------------------------------------------------------------------------------------------
proc = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=9377", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-viswho-prof",
                         "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
import atexit
atexit.register(proc.kill)   # the browser goes even if a step crashes
for _ in range(60):
    try:
        page = next(t for t in json.loads(urllib.request.urlopen("http://127.0.0.1:9377/json").read()) if t["type"] == "page"); break
    except Exception: time.sleep(0.3)
ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid, events, results = 0, [], []
FAIL_CONFIRM = {"on": False, "hits": 0}


def handle(r):
    # The simulated wallet failure: answer the confirm call with a 500, once, without reaching the API.
    if r.get("method") == "Fetch.requestPaused":
        rid = r["params"]["requestId"]
        if FAIL_CONFIRM["on"] and r["params"]["request"]["method"] == "POST":
            FAIL_CONFIRM["on"] = False; FAIL_CONFIRM["hits"] += 1
            body = base64.b64encode(json.dumps({"success": False, "message": "Simulated: the wallet payment did not go through."}).encode()).decode()
            ws.send(json.dumps({"id": 900000 + FAIL_CONFIRM["hits"], "method": "Fetch.fulfillRequest", "params": {"requestId": rid, "responseCode": 500,
                    "responseHeaders": [{"name": "Content-Type", "value": "application/json"}, {"name": "Access-Control-Allow-Origin", "value": "*"}], "body": body}}))
        else:
            ws.send(json.dumps({"id": 950000 + random.randint(0, 9999), "method": "Fetch.continueRequest", "params": {"requestId": rid}}))
    events.append(r)


def send(m, **p):
    global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
    while True:
        r = json.loads(ws.recv())
        if r.get("id") == mid: return r.get("result", {})
        handle(r)


def drain(s):
    end = time.time() + s; ws.settimeout(0.3)
    while time.time() < end:
        try: handle(json.loads(ws.recv()))
        except Exception: pass
    ws.settimeout(60)


def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)
def text(): return (js("document.body.innerText") or "").replace("\u00a0", " ")
def click(sel, txt, exact=False):
    cond = f"e.textContent.trim()==={json.dumps(txt)}" if exact else f"e.textContent.trim().includes({json.dumps(txt)})"
    return js(f"(() => {{ const el=[...document.querySelectorAll({json.dumps(sel)})].find(e=>{cond} && !e.disabled && e.offsetParent!==null); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
def click_tid(tid): return js(f"(() => {{ const el=[...document.querySelectorAll('[data-testid=\"{tid}\"]')].find(e=>e.offsetParent!==null); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true }})()")
def wait_for(cond, s=15):
    end = time.time() + s
    while time.time() < end:
        if js(cond): return True
        drain(0.4)
    return bool(js(cond))
def wait_text(t, s=12): return wait_for(f"document.body.innerText.includes({json.dumps(t)})", s)
def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
def exceptions(n): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events[n:] if e.get("method") == "Runtime.exceptionThrown"]
def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
       "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
       "const byLabel=(t,root)=>{const l=[...(root||document).querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t && l.offsetParent!==null);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
def fill_nth(tid, n, value): return js(f"(() => {{{SET} const el=document.querySelectorAll('[data-testid=\"{tid}\"]')[{n}]; if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
def vals(tid): return js(f"[...document.querySelectorAll('[data-testid=\"{tid}\"]')].map(e=>e.value)") or []
def guest(n, i, name):
    fill_nth("who-name", i, name); fill_nth("who-mobile", i, mob(n)); fill_nth("who-email", i, gmail(n)); drain(0.2)


def to_rooms(slot_index=0):
    """Book Workspace -> Meeting Room -> DAY1 -> a start time -> Find available workspaces."""
    go("/book", 4)
    wait_for("[...document.querySelectorAll('.choice-card')].some(c=>c.textContent.includes('Meeting Room'))", 10)
    click(".choice-card", "Meeting Room"); drain(1.5)
    fill("Date", DAY1.isoformat()); drain(2)
    wait_for("document.querySelectorAll('.slot-grid .slot-chip:not([disabled])').length > 0", 12)
    js(f"(() => {{ const c=[...document.querySelectorAll('.slot-grid .slot-chip')].filter(c=>!c.disabled); const x=c[Math.min({slot_index}, c.length-1)]; x.click(); return true }})()"); drain(0.5)
    click("button", "Find available workspaces"); drain(3)
    return wait_for("document.querySelectorAll('.choice-card').length >= 1", 8)


def pick_room():
    name = js("(() => { const c=[...document.querySelectorAll('.choice-card')].find(c=>!c.disabled && c.offsetParent!==null && !/Booked/.test(c.textContent)); c.click(); return c.textContent })()")
    drain(3)
    return name


send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
send("Fetch.enable", patterns=[{"urlPattern": "*/api/bookings/*/confirm*", "requestStage": "Request"}])
viewport(1366)

go("/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/login", 3)
wait_for("!!document.querySelector('input[type=email]') && !!document.querySelector('form button[type=submit]')", 20)
js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(cust_email)});setv(document.querySelector('input[type=password]'),{json.dumps(cust_pw)});document.querySelector('form button[type=submit]').click();return true}})()")
wait_for("!location.pathname.includes('login')", 20)
n0 = len(events)

# ---- flow 1: the step, Back / Change dates, failed wallet payment and retry -------------------------
check("rooms listed for a meeting room", to_rooms(0), text()[:300])
pick_room()
check("picking a room opens 'Who is coming' (not Review & pay)", wait_for("!!document.querySelector('[data-testid=who-step]')", 10) and "Who is coming" in text() and "Review & pay" not in text(), text()[:500])
sub = js("document.querySelector('[data-testid=who-room]').textContent")
room_name, seats = sub.split(" · seats ")[0], int(sub.split(" · seats ")[1])
cap = one(f"SELECT Capacity FROM MST_Workspace WHERE WorkspaceName = N'{room_name}' AND IsDeleted = 0")
check("sub-line: the room and its real seat count", cap is not None and int(cap) == seats, (sub, cap))
check("booker row, running count '1 of N named', Continue disabled until someone is named",
      "VisWhoUI Meera Booker" in text() and js("document.querySelector('[data-testid=who-count]').textContent") == f"1 of {seats} named"
      and js("document.querySelector('[data-testid=who-continue]').disabled"), text()[:500])
shot("who-1366-empty")
click_tid("who-add-guest"); drain(0.5)
fill_nth("who-name", 0, "VisWhoUI Asha Rao"); fill_nth("who-mobile", 0, mob(1)); drain(0.3)
click_tid("who-continue"); drain(2)
check("T13 a guest row with no email cannot be saved (email error on the row)", js("!!document.querySelector('[data-testid=who-step]')") and "email" in (text().lower()) and "Review & pay" not in text(), text()[:600])
fill_nth("who-email", 0, gmail(1))
click_tid("who-add-guest"); drain(0.3); guest(2, 1, "VisWhoUI Bilal Khan")
click_tid("who-add-guest"); drain(0.3); guest(3, 2, "VisWhoUI Chitra Iyer")
fill("+ Add someone from my company", str(c2id)); drain(0.5)
check("colleague added from my company (no contact details asked)", "VisWhoUI Arjun Colleague" in text() and len(js("document.querySelectorAll('[data-testid=who-member]')") or {}) >= 0
      and js("document.querySelectorAll('[data-testid=who-member]').length") == 1, text()[:600])
check("running count '5 of N named'", js("document.querySelector('[data-testid=who-count]').textContent") == f"5 of {seats} named")
shot("who-1366-filled")
click_tid("who-continue"); drain(3)
check("Continue to payment -> Review & pay", wait_text("Review & pay", 8) and wait_text("Pay later at the front desk", 5), text()[:500])
shown_total = js("(() => { const r=[...document.querySelectorAll('.summary-rows > div')].find(d=>d.firstElementChild && d.firstElementChild.textContent.trim()==='Total'); return r ? r.lastElementChild.textContent.trim() : null })()")
click("button", "Back", exact=True); drain(2)
check("T4 'Back' from Review & pay returns to Who is coming with everything filled in",
      js("!!document.querySelector('[data-testid=who-step]')") and vals("who-name") == ["VisWhoUI Asha Rao", "VisWhoUI Bilal Khan", "VisWhoUI Chitra Iyer"] and "VisWhoUI Arjun Colleague" in text(), vals("who-name"))
click("button", "Back", exact=True); drain(2)
click("button", "Change dates"); drain(2)
click("button", "Find available workspaces"); drain(3)
wait_for("document.querySelectorAll('.choice-card').length >= 1", 8)
js(f"(() => {{ const c=[...document.querySelectorAll('.choice-card')].find(c=>c.textContent.includes({json.dumps(room_name)}) && !c.disabled); (c||document.querySelector('.choice-card')).click(); return true }})()"); drain(3)
check("T4 'Change dates' keeps the list", js("!!document.querySelector('[data-testid=who-step]')") and vals("who-name") == ["VisWhoUI Asha Rao", "VisWhoUI Bilal Khan", "VisWhoUI Chitra Iyer"], vals("who-name"))
click_tid("who-continue"); drain(3)
wait_text("Review & pay", 8)
before = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={cid}"))
FAIL_CONFIRM["on"] = True
click("button", "Wallet"); drain(5)
held = sql(f"SELECT TOP 1 BookingId, Status FROM TRN_Booking WHERE CustomerId={cid} ORDER BY BookingId DESC")
bid1 = int(held[0][0]) if held else 0
check("set-up: the wallet payment failed (simulated) and the booking was not confirmed", FAIL_CONFIRM["hits"] == 1 and held and held[0][1] == "1", (FAIL_CONFIRM, held))
check("failed payment: names kept on the pending booking, no visitor record",
      one(f"SELECT COUNT(*) FROM TRN_BookingAttendee WHERE BookingId={bid1} AND RemovedUtc IS NULL AND Kind = 2") == "3" and one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE BookingId={bid1}") == "0")
click("button", "Back", exact=True); drain(2)
check("T3 retry after a failed wallet payment: the names are still filled in", vals("who-name") == ["VisWhoUI Asha Rao", "VisWhoUI Bilal Khan", "VisWhoUI Chitra Iyer"], vals("who-name"))
click_tid("who-continue"); drain(3); wait_text("Review & pay", 8)
click("button", "Wallet"); drain(6)
wait_for("document.body.innerText.includes('REG-')", 15)
after = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={cid}"))
check("the retry paid the same held booking (no second hold)", after == before + 1 and one(f"SELECT Status FROM TRN_Booking WHERE BookingId={bid1}") == "2", (before, after))
bk1 = sql(f"SELECT TotalAmount, WorkspaceId, CONVERT(varchar(30), StartUtc, 127) FROM TRN_Booking WHERE BookingId={bid1}")[0]
s, q = api("POST", "/bookings/quote", api_login(cust_email, cust_pw, "customer"), {"workspaceId": int(bk1[1]), "startUtc": bk1[2][:19] + "Z", "durationMinutes": 60})
qt = (q.get("data") or {}).get("totalAmount")
check("the headcount changes no figure on Review & pay: total shown = plain quote = amount booked",
      qt is not None and shown_total and shown_total.replace("₹", "").strip() == f"{qt:,.2f}" and float(bk1[0]) == float(qt), (shown_total, qt, bk1))
check("wallet confirmation: three Expected visits, none for the colleague",
      one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE BookingId={bid1} AND State = 1") == "3" and one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE VisitorName LIKE 'VisWhoUI Arjun%'") == "0")
shot("who-1366-done")

# ---- flow 2: T2 - reach Review & pay, then close the tab -------------------------------------------
to_rooms(1); pick_room(); wait_for("!!document.querySelector('[data-testid=who-step]')", 10)
for i, (n, nm) in enumerate([(11, "VisWhoUI Tab One"), (12, "VisWhoUI Tab Two"), (13, "VisWhoUI Tab Three")]):
    click_tid("who-add-guest"); drain(0.3); guest(n, i, nm)
click_tid("who-continue"); drain(3)
check("T2 set-up: Review & pay reached with three guests typed", wait_text("Review & pay", 8))
count_before = one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={cid}")
go("/bookings", 3)   # the member leaves Review & pay (closing the tab ends the page the same way: the list lived only there)
check("T2 no visitor record in the database", one("SELECT COUNT(*) FROM TRN_VisitorVisit WHERE VisitorName LIKE 'VisWhoUI Tab%'") == "0"
      and one("SELECT COUNT(*) FROM TRN_BookingAttendee WHERE FullName LIKE 'VisWhoUI Tab%'") == "0" and one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={cid}") == count_before)
s, b = api("GET", "/admin/visitors/today", admin_t)
check("T2 nothing on the reception screen", s == 200 and not any("VisWhoUI Tab" in r["name"] for r in b["data"]["expected"] + b["data"]["waiting"]))

# ---- flow 3: pay later, a name to follow, more names than seats --------------------------------------
to_rooms(2); pick_room(); wait_for("!!document.querySelector('[data-testid=who-step]')", 10)
sub3 = js("document.querySelector('[data-testid=who-room]').textContent"); seats3 = int(sub3.split(" · seats ")[1])
for i in range(seats3):
    click_tid("who-add-guest"); drain(0.15)
click_tid("who-unknown"); drain(0.5)
check("T11 more people than seats: a warning, Continue still allowed", js("!!document.querySelector('[data-testid=who-over]')") and not js("document.querySelector('[data-testid=who-continue]').disabled"), text()[:500])
shot("who-1366-over")
js("(() => { const x=[...document.querySelectorAll('[data-testid=who-remove]')]; x.slice(5).forEach(b=>b.click()); return true })()"); drain(0.5)
while js("document.querySelectorAll('[data-testid=who-guest]').length") > 5:
    js("(() => { const x=[...document.querySelectorAll('[data-testid=who-remove]')]; x[x.length-1].click(); return true })()"); drain(0.3)
for i, (n, nm) in enumerate([(21, "VisWhoUI Dev Menon"), (22, "VisWhoUI Esha Nair"), (23, "VisWhoUI Farah Ali"), (24, "VisWhoUI Gopal Das")]):
    guest(n, i, nm)
fill("+ Add someone from my company", str(c2id)); drain(0.5)
check("every row has an × to remove it", js("document.querySelectorAll('[data-testid=who-remove]').length") == 6)
check("the empty row reads 'Guest N — name to follow'", js("[...document.querySelectorAll('[data-testid=who-name]')].some(e=>/name to follow/.test(e.placeholder))"))
click_tid("who-continue"); drain(3); wait_text("Review & pay", 8)
click("button", "Pay later at the front desk"); drain(6)
wait_for("document.body.innerText.includes('REG-')", 15)
bid3 = int(one(f"SELECT TOP 1 BookingId FROM TRN_Booking WHERE CustomerId={cid} ORDER BY BookingId DESC"))
v3 = sql(f"SELECT VisitId, VisitorName, State FROM TRN_VisitorVisit WHERE BookingId={bid3}")
check("T1 'Pay later at the front desk' creates the visitor records exactly as the wallet did", one(f"SELECT Status FROM TRN_Booking WHERE BookingId={bid3}") == "2" and len(v3) == 4 and all(v[2] == "1" for v in v3), v3)
check("T1 ... and the invitations (one per guest)", one(f"SELECT COUNT(*) FROM TRN_VisitorInvitation WHERE VisitId IN (SELECT VisitId FROM TRN_VisitorVisit WHERE BookingId={bid3})") == "4")
check("the list is flagged incomplete (one name to follow)", one(f"SELECT CAST(IsComplete AS int) FROM TRN_BookingAttendeeStatus WHERE BookingId={bid3}") == "0")
check("no JS errors in the booking pages", not exceptions(n0), exceptions(n0))

viewport(390)
to_rooms(0); pick_room(); wait_for("!!document.querySelector('[data-testid=who-step]')", 10)
click_tid("who-add-guest"); drain(0.4)
check("phone: the Who is coming step fits (no sideways scroll)", no_hscroll())
shot("who-390-step")
viewport(1366)

# ---- desk unchanged -----------------------------------------------------------------------------------
go("/book", 4); click(".choice-card", "Desk"); drain(1.5)
js("(() => { const c=[...document.querySelectorAll('.choice-card')].find(c=>/^\\d+ months?$/i.test((c.querySelector('.choice-card__title')||{}).textContent||'') && c.offsetParent!==null); if(c) c.click(); return !!c })()"); drain(0.5)
fill("Starts on", DAY1.isoformat()); drain(2)
click("button", "Find available workspaces"); drain(3)
wait_for("document.querySelectorAll('.choice-card').length >= 1", 8)
pick_room()
check("a desk goes straight from the workspace to Review & pay (no Who is coming)", wait_text("Review & pay", 8) and not js("!!document.querySelector('[data-testid=who-step]')"), text()[:400])

# ---- admin: Today, the record, the log ----------------------------------------------------------------
sql(f"UPDATE TRN_VisitorVisit SET VisitDate = '{today.isoformat()}' WHERE BookingId = {bid3}")   # the day of the meeting, for the test rows only
go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(os.environ['REGALIS_ADMIN_EMAIL'])});setv(document.querySelector('input[type=password]'),{json.dumps(os.environ['REGALIS_ADMIN_PASSWORD'])});document.querySelector('form button[type=submit]').click();return true}})()")
wait_for("!location.pathname.includes('login')", 20)
n1 = len(events)
go("/admin/visitors", 5)
grp = f"[data-testid=vs-group][data-booking='{bid3}']"
check("T6 the four guests under 'Expected today, still to arrive', grouped", "Expected today, still to arrive" in text()
      and js(f"document.querySelectorAll(\"{grp} [data-testid=vs-expected-row]\").length") == 4, text()[:900])
room3 = one(f"SELECT w.WorkspaceName FROM TRN_Booking b JOIN MST_Workspace w ON w.WorkspaceId = b.WorkspaceId WHERE b.BookingId={bid3}")
check("T6 the group shows the room name first and who booked it",
      js(f"document.querySelector(\"{grp} [data-testid=vs-group-room]\").textContent") == f"Meeting room — {room3}" and "Booked by VisWhoUI Meera Booker" in (js(f"document.querySelector(\"{grp} [data-testid=vs-group-sub]\").textContent") or ""), js(f"document.querySelector(\"{grp}\") && document.querySelector(\"{grp}\").innerText"))
check("registered by 'Attendee list' with the '... named' warning; members only as context",
      "Registered by Attendee list (6 of 7 named)" in (js(f"document.querySelector(\"{grp}\").innerText") or "") and "+1 member from VisWhoUI Partners" in (js(f"document.querySelector(\"{grp}\").innerText") or ""), js(f"document.querySelector(\"{grp}\").innerText"))
check("T8 the pay-later group is marked Unpaid", "Unpaid" in (js(f"document.querySelector(\"{grp} .vs-group__head\").innerText") or ""), js(f"document.querySelector(\"{grp} .vs-group__head\").innerText"))
shot("who-admin-today")
js(f"(() => {{ const r=[...document.querySelectorAll(\"{grp} [data-testid=vs-expected-row]\")].find(r=>r.textContent.includes('VisWhoUI Dev Menon')); r.querySelector('[data-testid=vs-checkin]').click(); return true }})()"); drain(4)
inside = js("[...document.querySelectorAll('[data-testid=vs-list-inside] [data-testid=vs-inside-row]')].map(r=>r.textContent)") or []
exp = js(f"[...document.querySelectorAll(\"{grp} [data-testid=vs-expected-row]\")].map(r=>r.textContent)") or []
check("T7 checked-in guest moves to 'In the building now'", any("VisWhoUI Dev Menon" in r for r in inside) and "In the building now" in text(), inside)
check("T7 the other three stay Expected", len(exp) == 3 and not any("VisWhoUI Dev Menon" in r for r in exp), exp)
esha = one(f"SELECT VisitId FROM TRN_VisitorVisit WHERE BookingId={bid3} AND VisitorName='VisWhoUI Esha Nair'")
go(f"/admin/visitors/{esha}", 4)
t = text()
check("record: the booking (link, room, date, time, who booked it)", js("!!document.querySelector('[data-testid=vs-rec-booking] a[href^=\"/admin/bookings?booking=\"]')") and room3 in t and "booked by VisWhoUI Meera Booker" in t, t[:900])
check("record: first event 'Added to the attendee list by VisWhoUI Meera Booker'", js("document.querySelector('[data-testid=vs-timeline] li b').textContent") == "Added to the attendee list by VisWhoUI Meera Booker", js("document.querySelector('[data-testid=vs-timeline]').innerText"))
shot("who-admin-record")
go("/admin/visitors/log", 4)
opts = js("[...document.querySelectorAll('select option')].map(o=>o.textContent)") or []
check("T9 'Attendee list' is selectable in the 'How registered' filter", "Attendee list" in opts, opts)
js("(() => {" + SET + "const s=[...document.querySelectorAll('select')].find(s=>[...s.options].some(o=>o.textContent==='Attendee list')); const o=[...s.options].find(o=>o.textContent==='Attendee list'); setv(s,o.value); return true})()"); drain(3)
rows = js("[...document.querySelectorAll('table tbody tr')].map(r=>r.innerText)") or []
via3 = {r[0] for r in sql("SELECT DISTINCT VisitorName FROM TRN_VisitorVisit WHERE RegisteredVia = 3")}
row_names = [r.split("\t")[1].split("\n")[0].strip() for r in rows if "\t" in r]
check("T9 filtered by 'Attendee list': only attendee-list guests", row_names and all(n in via3 for n in row_names) and "VisWhoUI Esha Nair" in row_names, row_names[:8])
go("/admin/visitors/settings", 4)
check("setting on the Visitors settings screen: off / soft / hard", js("(() => { const s=document.querySelector('[data-key=\"rooms.attendeesRequiredToPay\"] select'); return !!s && [...s.options].map(o=>o.value).join(',') === 'off,soft,hard' && s.value === 'soft' })()"))
check("no JS errors on the admin visitor pages", not exceptions(n1), exceptions(n1))

# ---- T10: the member removes a guest; the reception screen follows ------------------------------------
go("/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/login", 3)
js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(cust_email)});setv(document.querySelector('input[type=password]'),{json.dumps(cust_pw)});document.querySelector('form button[type=submit]').click();return true}})()")
wait_for("!location.pathname.includes('login')", 20)
go(f"/bookings/{bid3}/attendees", 4)
check("the edit screen shows the list with its 'name to follow' seat", "Guest 7 — name to follow" in text() and "VisWhoUI Farah Ali" in text(), text()[:900])
js("(() => { const r=[...document.querySelectorAll('[data-testid=pa-row]')].find(r=>r.textContent.includes('VisWhoUI Farah Ali')); [...r.querySelectorAll('button')].find(b=>b.textContent.includes('Remove')).click(); return true })()"); drain(0.5)
click_tid("pa-save"); drain(4)
s, b = api("GET", "/admin/visitors/today", admin_t)
check("T10 the removed guest disappears from the reception screen", s == 200 and not any(r["name"] == "VisWhoUI Farah Ali" for r in b["data"]["expected"])
      and any(r["name"] == "VisWhoUI Esha Nair" for r in b["data"]["expected"]), [r["name"] for r in b["data"]["expected"] if r.get("bookingId") == bid3])
viewport(390)
go(f"/bookings/{bid3}/attendees", 4)
check("phone: the edit screen fits", no_hscroll())
viewport(1366)

# ---- clean up -------------------------------------------------------------------------------------------
ws.close(); proc.terminate()
purge()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
