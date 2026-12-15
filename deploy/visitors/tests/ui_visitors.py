"""Headless Chrome checks for the Visitor Management kit, desktop (1366 px) and phone (390 px).
LOCAL stack only: http://localhost:8080 -> API :81 (local-dev\\api with the kit), Dev DB with the
migration, mail to a local SMTP sink. Sets up a customer in the company "VisUI Labs" with a meeting room
booking through the API, then drives:
  admin   Today, New visitor (door 1), the visit record, Visitor log, Settings, Reception screen (door 2)
  phone   the walk-in form from the reception QR, the pass, the 4-digit code page, an invitation page
  member  My visitors, Invite a guest (door 4), Who is coming on a meeting room booking (door 3)
and the existing pages next to them. Removes what it created (people "VisUI ...", vis-ui-*@example.test).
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
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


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
        req.add_header("Content-Type", "application/json"); req.add_header("User-Agent", UA)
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


USERS = "Email LIKE 'vis-ui-%@example.test'"


def purge():
    sql(f"""DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitId FROM TRN_VisitorVisit WHERE VisitorName LIKE 'VisUI%'
            OR HostMemberId IN (SELECT UserId FROM MST_User WHERE {USERS}) OR BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS}));
        DECLARE @p TABLE (id bigint); INSERT INTO @p SELECT DISTINCT VisitorId FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorEvent WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorInvitation WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorContactHidden WHERE VisitorId IN (SELECT id FROM @p);
        DELETE FROM MST_Visitor WHERE (VisitorId IN (SELECT id FROM @p) OR FullName LIKE 'VisUI%') AND NOT EXISTS (SELECT 1 FROM TRN_VisitorVisit x WHERE x.VisitorId = MST_Visitor.VisitorId);
        DELETE FROM TRN_BookingAttendee WHERE BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS}));
        DELETE FROM TRN_BookingAttendeeStatus WHERE BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS}));
        DELETE FROM TRN_Notification WHERE ReferenceType = 'VisitorVisit' AND UserId IN (SELECT UserId FROM MST_User WHERE {USERS});
        UPDATE TRN_Booking SET Status = 5, CancelledUtc = SYSUTCDATETIME(), CancellationReason = 'visitors ui cleanup' WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {USERS}) AND Status IN (1, 2, 3);
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {USERS} AND IsDeleted = 0;""")


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
today = dt.datetime.now(dt.timezone.utc).astimezone(IST).date()
DAY1 = today + dt.timedelta(days=3)
while DAY1.weekday() == 6:
    DAY1 += dt.timedelta(days=1)
at = lambda d, h, m=0: dt.datetime(d.year, d.month, d.day, h, m, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
mob = lambda n: f"97{RUN}{n:03d}"

# ---- fixtures through the API ------------------------------------------------------------------------
purge()
admin_t = api_login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"], "admin")
cust_email, cust_pw = f"vis-ui-c{RUN}@example.test", "VisUi#" + RUN + "x"
s, b = api("POST", "/users", admin_t, {"fullName": "VisUI Meera Host", "email": cust_email, "mobileNumber": f"+9187{RUN}123", "password": cust_pw, "userType": 1,
                                       "roleIds": [int(one("SELECT RoleId FROM MST_Role WHERE RoleCode='CUSTOMER'"))], "companyName": "VisUI Labs", "defaultLocationId": 2})
cust_id = b["data"]["userId"]
sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', AddressLine2='Block A', City='Bengaluru', State='Karnataka', Country='India', PostalCode='560098', Gender=2 WHERE UserId={cust_id}")
if one("SELECT COUNT(*) FROM sys.columns WHERE object_id = OBJECT_ID('MST_User') AND name = 'WelcomeShown'") == "1":
    sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId={cust_id}")
cust_t = api_login(cust_email, cust_pw, "customer")
MR = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='MEETING_ROOM'"))
room_bk = None
for hh, mm in [(10, 20), (11, 30), (12, 40), (13, 50), (15, 0)]:
    s, b = api("GET", "/availability/workspaces", admin_t, params={"locationId": 2, "workspaceTypeId": MR, "startUtc": at(DAY1, hh, mm), "durationMinutes": 60, "includeBusy": "true"})
    free = [w for w in (b.get("data") or []) if w.get("isAvailable") is not False]
    if free:
        s, b = api("POST", "/bookings/admin", admin_t, {"customerId": cust_id, "workspaceId": free[0]["workspaceId"], "startUtc": at(DAY1, hh, mm), "durationMinutes": 60, "paymentMethod": "cash"})
        if s == 200:
            room_bk = b["data"]["booking"]["bookingId"]; break
if not room_bk: raise SystemExit("no meeting room booking could be made")
# an invitation for the /i/ page (channel none: nothing is sent)
s, b = api("POST", "/portal/visitors/invite", cust_t, {"guests": [{"name": "VisUI Invited Guest", "mobile": mob(1), "company": "Partner"}], "date": DAY1.isoformat(), "from": "11:00", "purpose": 1, "channel": "none", "emailToo": False})
inv_visit = b["data"]["visits"][0]["id"]
inv_token = one(f"SELECT Token FROM TRN_VisitorInvitation WHERE VisitId={inv_visit}")

# ---- browser -------------------------------------------------------------------------------------
proc = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=9376", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-vis-prof",
                         "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        page = next(t for t in json.loads(urllib.request.urlopen("http://127.0.0.1:9376/json").read()) if t["type"] == "page"); break
    except Exception: time.sleep(0.3)
ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid, events, results = 0, [], []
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
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)
def click(sel, txt, root="document"):
    return js(f"(() => {{ const el=[...{root}.querySelectorAll({json.dumps(sel)})].find(e=>e.textContent.trim().includes({json.dumps(txt)}) && !e.disabled); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
def click_tid(tid): return js(f"(() => {{ const el=document.querySelector('[data-testid=\"{tid}\"]'); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true }})()")
def text(): return js("document.body.innerText") or ""
def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
def exceptions(n): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events[n:] if e.get("method") == "Runtime.exceptionThrown"]
SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
       "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};")
def fill_tid(tid, value):
    return js(f"(() => {{{SET} const el=document.querySelector('[data-testid=\"{tid}\"]'); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
def viewport(w):
    send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)

send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
send("Network.setUserAgentOverride", userAgent=UA)
viewport(1366)

# ---- admin -----------------------------------------------------------------------------------------
go("/admin/login", 3)
js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(os.environ['REGALIS_ADMIN_EMAIL'])});setv(document.querySelector('input[type=password]'),{json.dumps(os.environ['REGALIS_ADMIN_PASSWORD'])});document.querySelector('form button[type=submit]').click();return true}})()")
drain(5)
n0 = len(events)
go("/admin/visitors", 5)
t = text()
check("sidebar: Visitors and Visitor log links", js("!!document.querySelector('a[href=\"/admin/visitors\"]') && !!document.querySelector('a[href=\"/admin/visitors/log\"]')"), t[:300])
check("Today: cards and lists", all(x in t for x in ["In the building", "Expected today", "Walked in", "Left today", "New visitor", "Reception screen"]), t[:600])
shot("admin_today_desktop")

click_tid("vs-new"); drain(3)
check("New visitor form opens", js("location.pathname") == "/admin/visitors/new" and "Mobile number" in text())
fill_tid("vs-mobile", mob(2)); drain(1.5)
fill_tid("vs-name", "VisUI Desk Visitor")
fill_tid("vs-host-search", "VisUI Meera"); drain(2)
check("host search lists the member", js("[...document.querySelectorAll('[data-testid=vs-host-hit]')].some(b=>b.textContent.includes('VisUI Meera Host'))"), text()[:400])
js("[...document.querySelectorAll('[data-testid=vs-host-hit]')].find(b=>b.textContent.includes('VisUI Meera Host')).click()"); drain(2)
check("picked host shows the company", "VisUI Labs" in text(), text()[:500])
shot("admin_new_desktop")
click_tid("vs-save"); drain(4)
t = text()
check("checked in from the desk: back on Today, in the building", js("location.pathname") == "/admin/visitors" and "VisUI Desk Visitor" in t, t[:600])
js("[...document.querySelectorAll('a')].find(a=>a.textContent.trim()==='VisUI Desk Visitor').click()"); drain(3)
t = text()
check("visit record: details and timeline", "What happened" in t and "Checked in" in t and "VisUI Meera Host" in t, t[:600])
shot("admin_record_desktop")
click_tid("vs-rec-checkout"); drain(3)
check("check out from the record", "Departed" in text(), text()[:400])

go("/admin/visitors/kiosk", 4)
tok = js("document.querySelector('[data-token]') && document.querySelector('[data-token]').dataset.token")
code = js("document.querySelector('[data-testid=vs-kiosk-code]') && document.querySelector('[data-testid=vs-kiosk-code]').textContent")
check("reception screen: QR drawn and the 4-digit code shown", bool(tok) and js("!!document.querySelector('.vs-kiosk__qr svg path')") and code and len(code) == 4, (tok, code))
shot("admin_kiosk_desktop")

go("/admin/visitors/log", 4)
check("visitor log lists the visit", "VisUI Desk Visitor" in text() and "Export to Excel" in text(), text()[:500])
shot("admin_log_desktop")
go("/admin/visitors/settings", 4)
t = text()
check("settings: groups and the do-not-admit list", all(x in t for x in ["What the walk-in form asks", "Reception QR code", "Do-not-admit list", "Fixed in this version"]), t[:500])
check("locked switches are disabled", js("(() => { const r=document.querySelector('[data-key=\"fields.photo\"] input'); return !!r && r.disabled })()"))
viewport(390)
for p in ["/admin/visitors", "/admin/visitors/new", "/admin/visitors/log", "/admin/visitors/kiosk"]:
    go(p, 4)
    check(f"phone: {p} fits (no sideways scroll)", no_hscroll())
shot("admin_today_phone")
viewport(1366)
check("no JS errors on the admin visitor pages", not exceptions(n0), exceptions(n0))
n1 = len(events)
for p, needle in [("/admin", "Today's Bookings"), ("/admin/access/logs", "Access"), ("/admin/customers", "Customers"), ("/admin/wifi", "Wi-Fi")]:
    go(p, 4)
    check(f"existing page still works: {p}", needle in text(), text()[:200])
check("no JS errors on existing admin pages", not exceptions(n1), exceptions(n1))

# ---- the visitor's phone ---------------------------------------------------------------------------
js("localStorage.clear(); sessionStorage.clear(); true")
viewport(390)
n2 = len(events)
go(f"/v/{tok}", 4)
t = text()
check("walk-in form opens from the QR (no sign-in)", "Who are you visiting?" in t and "Get my pass" in t, t[:400])
fill_tid("vp-name", "VisUI Walk In"); fill_tid("vp-mobile", mob(3)); fill_tid("vp-host", "VisUI Mee"); drain(2.5)
js("(() => { const b=[...document.querySelectorAll('[data-testid=vp-host-hit]')].find(x=>x.textContent.includes('VisUI Meera')); if(b) b.click(); return !!b })()"); drain(0.5)
check("host picked by name only", "VisUI Meera Host" in text() and "VisUI Labs" not in text(), text()[:400])
click("button.vp__chip", "Meeting"); drain(0.3)
check("phone: the form fits", no_hscroll())
shot("phone_form")
click_tid("vp-submit"); drain(4)
t = text()
check("pass page: V- number, waiting at reception, QR", js("location.pathname.startsWith('/v/pass/')") and "V-" in t and "Waiting at reception" in t and js("!!document.querySelector('.vp__qr svg path')"), t[:400])
check("nothing stored on the phone", js("localStorage.length === 0 && sessionStorage.length === 0"), js("Object.keys(localStorage)"))
shot("phone_pass")
go("/v", 3)
fill_tid("vp-code", code); click("button", "Continue"); drain(3)
check("4-digit code page leads to the form", "Get my pass" in text(), text()[:300])
go("/v/notarealcode000000000000", 3)
check("an unknown code says it has expired, nothing more", "expired" in text().lower(), text()[:300])
go("/v/0000", 3)
check("a wrong typed code says it is not right", "not right" in text(), text()[:300])
go(f"/i/{inv_token}", 4)
t = text()
check("invitation page: host, guest, pass", "is expecting you" in t and "VisUI Invited Guest" in t and "V-" in t, t[:400])
click_tid("vp-confirm"); drain(2)
check("guest confirms on the invitation page", "coming" in text().lower() and one(f"SELECT CASE WHEN ConfirmedUtc IS NULL THEN 0 ELSE 1 END FROM TRN_VisitorInvitation WHERE VisitId={inv_visit}") == "1", text()[:400])
check("phone: invitation fits", no_hscroll())
shot("phone_invitation")
check("no JS errors on the public pages", not exceptions(n2), exceptions(n2))
viewport(1366)

# ---- member ---------------------------------------------------------------------------------------
go("/login", 3)
js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(cust_email)});setv(document.querySelector('input[type=password]'),{json.dumps(cust_pw)});document.querySelector('form button[type=submit]').click();return true}})()")
drain(6)
n3 = len(events)
prompt = "Who is coming to your meeting?" in text()
check("attendee prompt after the meeting room booking", prompt, text()[:300])
if prompt:
    click_tid("vs-prompt-go"); drain(3)
    check("prompt leads to the attendee list", js("location.pathname") == f"/bookings/{room_bk}/attendees", js("location.pathname"))
go("/portal/visitors", 4)
t = text()
check("/portal/visitors opens My visitors at /visitors", js("location.pathname") == "/visitors" and "My visitors" in t, js("location.pathname"))
check("customer sidebar: Visitors", js("!!document.querySelector('a[href=\"/visitors\"]')"))
check("the invited guest is expected and confirmed", "VisUI Invited Guest" in t and "Opened and confirmed" in t, t[-900:])
shot("member_visitors_desktop")
click_tid("pv-invite"); drain(3)
fill_tid("pi-name", "VisUI New Guest"); fill_tid("pi-mobile", mob(4)); fill_tid("pi-date", DAY1.isoformat()); fill_tid("pi-from", "14:00")
click_tid("pi-send"); drain(4)
t = text()
check("invite a guest: WhatsApp link ready, nothing claimed as delivered", "Invitation ready" in t and "Send on WhatsApp" in t and "delivered" not in t.lower(), t[:500])
shot("member_invite_result")
go(f"/bookings/{room_bk}", 4)
check("booking details: Who is coming row", "Who is coming" in text() and "1 of" in text(), text()[:600])
go(f"/bookings/{room_bk}/attendees", 4)
fill_tid("pa-name", "VisUI Room Guest"); fill_tid("pa-mobile", mob(5)); fill_tid("pa-email", f"vis-ui-g5-{RUN}@example.test"); click_tid("pa-add"); drain(0.5)
click_tid("pa-save"); drain(4)
t = text()
check("attendee list saved: guest has a pass", "VisUI Room Guest" in t and "V-" in t and "2 of" in t, t[:600])
shot("member_attendees_desktop")
viewport(390)
for p in ["/visitors", "/visitors/invite", f"/bookings/{room_bk}/attendees"]:
    go(p, 4)
    check(f"phone: {p} fits", no_hscroll())
shot("member_attendees_phone")
viewport(1366)
check("no JS errors on member visitor pages", not exceptions(n3), exceptions(n3))
n4 = len(events)
for p, needle in [("/bookings", "Bookings"), ("/payments", "Payment"), ("/wifi", "Wi-Fi")]:
    go(p, 4)
    check(f"existing customer page still works: {p}", needle in text(), text()[:200])
check("no JS errors on existing customer pages", not exceptions(n4), exceptions(n4))

# ---- clean up -------------------------------------------------------------------------------------
ws.close(); proc.terminate()
api("POST", f"/bookings/{room_bk}/cancel", admin_t, {"reason": "visitors ui clean-up"})
purge()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
