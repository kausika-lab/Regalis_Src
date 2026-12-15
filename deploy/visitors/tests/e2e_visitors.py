"""End-to-end API checks for the Visitor Management kit (14 Dec 2026), against the LOCAL Dev stack.

  API  http://127.0.0.1:81  (local-dev\\api with the visitors kit DLLs)
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev, migration 20261214120000_Visitors applied
  Mail the API must send to a local SMTP sink (deploy/customer-portal/tests/smtp_sink.py on 127.0.0.1:2525);
       this script reads the saved .eml files from VIS_MAIL_DIR to follow the invitation link.

Creates customers vis-e2e-*@example.test (two in the company "VisE2E Labs", one elsewhere), a Sales user
(front desk: VISITOR.VIEW + EDIT), a Manager and a Support user (no visitor rights), two meeting room
bookings and one desk booking (admin booking, cash). Visitors use mobiles 99<RUN><nnn> and names
"VisE2E ...". At the end every visitor row of the run is deleted, the bookings are cancelled and the
users are soft-deleted.

Time is moved with SQL only for test rows: a visit's VisitDate is set to yesterday so the 8 PM and
midnight jobs pick it up, and a reception token's expiry is moved into the past.
Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, VIS_MAIL_DIR.

usage: python -I e2e_visitors.py
"""
import datetime as dt, email, email.policy, glob, json, os, random, re, subprocess, sys, time, urllib.request, urllib.error

API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|"]
MAIL = os.environ["VIS_MAIL_DIR"]
results = []
RUN = str(random.randint(10000, 99999))
UA = "Mozilla/5.0 (Linux; Android 14) Chrome/130.0 Mobile"


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def sql(q):
    out = subprocess.run(SQL + ["-b", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


CREDS, RENEWED = {}, {}


def _call(method, path, token=None, body=None, params=None, ip=None, raw=False):
    url = API + path
    if params:
        url += "?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items() if v is not None)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", UA)
    if ip:
        req.add_header("X-Forwarded-For", ip)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            content = r.read()
            if raw:
                return r.status, {"_bytes": content, "_type": r.headers.get("Content-Type", ""), "_disp": r.headers.get("Content-Disposition", ""), "_cache": r.headers.get("Cache-Control", "")}
            return r.status, json.loads(content or b"{}")
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b or b"{}")
        except Exception:
            return e.code, {"_raw": b[:200]}


def call(method, path, token=None, body=None, params=None, ip=None, raw=False):
    """Retries the global rate limiter (60 writes a minute); the visitor guard's own 429 is returned."""
    while token in RENEWED:
        token = RENEWED[token]
    for _ in range(10):
        s, b = _call(method, path, token, body, params, ip, raw)
        if s == 401 and token in CREDS:
            RENEWED[token] = login(*CREDS[token])
            token = RENEWED[token]
            continue
        if s == 429 and code_of(b) != "ASK_AT_DESK":
            time.sleep(15)
            continue
        return s, b
    return s, b


def code_of(b):
    errs = (b or {}).get("errors") or []
    return errs[0].get("code") if errs and isinstance(errs[0], dict) else None


def field_of(b):
    errs = (b or {}).get("errors") or []
    return [e.get("field") for e in errs if isinstance(e, dict)]


def login(email_, password, portal="admin"):
    for _ in range(6):
        s, b = _call("POST", "/auth/login", body={"email": email_, "password": password, "portal": portal})
        if s == 200:
            CREDS[b["data"]["accessToken"]] = (email_, password, portal)
            return b["data"]["accessToken"]
        if s == 429:
            time.sleep(20)
            continue
        raise SystemExit(f"login {email_} failed: {s} {b}")
    raise SystemExit("login rate limited")


def wait(fn, timeout=80):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(3)
    return fn()


def mails_to(addr, since=0):
    out = []
    for f in sorted(glob.glob(os.path.join(MAIL, "*.eml"))):
        if os.path.getmtime(f) < since:
            continue
        with open(f, "rb") as h:
            raw = h.read()
        if addr.lower().encode() in raw.split(b"\r\n", 1)[0].lower():
            out.append(email.message_from_bytes(raw.split(b"\r\n", 1)[1], policy=email.policy.default))
    return out


def body_of(m):
    part = m.get_body(preferencelist=("html", "plain"))
    return part.get_content() if part else ""


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
now = dt.datetime.now(dt.timezone.utc)
today = now.astimezone(IST).date()
DAY1 = today + dt.timedelta(days=2)
while DAY1.weekday() == 6:  # Sundays are closed
    DAY1 += dt.timedelta(days=1)


def at(day, hh, mm=0):
    return dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mob(n):
    return f"99{RUN}{n:03d}"


TEST_USERS = "Email LIKE 'vis-e2e-%@example.test'"
TEST_VISITS = ("(VisitorName LIKE 'VisE2E%' OR VisitorMobile LIKE '99_____%' AND VisitorName LIKE 'VisE2E%' "
               f"OR HostMemberId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}) "
               f"OR BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS})))")


def purge():
    sql(f"""DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitId FROM TRN_VisitorVisit WHERE {TEST_VISITS};
        DECLARE @p TABLE (id bigint); INSERT INTO @p SELECT DISTINCT VisitorId FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        INSERT INTO @p SELECT VisitorId FROM MST_Visitor WHERE FullName LIKE 'VisE2E%' AND VisitorId NOT IN (SELECT id FROM @p);
        DELETE FROM TRN_VisitorEvent WHERE VisitId IN (SELECT id FROM @v) OR (VisitId IS NULL AND NewValue IN (SELECT MobileNumber FROM MST_VisitorDoNotAdmit WHERE Reason LIKE 'VisE2E%'));
        DELETE FROM TRN_VisitorInvitation WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorContactHidden WHERE VisitorId IN (SELECT id FROM @p) OR MemberUserId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS});
        DELETE FROM MST_Visitor WHERE VisitorId IN (SELECT id FROM @p) AND NOT EXISTS (SELECT 1 FROM TRN_VisitorVisit x WHERE x.VisitorId = MST_Visitor.VisitorId);
        DELETE FROM TRN_BookingAttendee WHERE BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}));
        DELETE FROM TRN_BookingAttendeeStatus WHERE BookingId IN (SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}));
        DELETE FROM MST_VisitorDoNotAdmit WHERE Reason LIKE 'VisE2E%';
        DELETE FROM TRN_Notification WHERE ReferenceType = 'VisitorVisit' AND UserId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS});
        UPDATE TRN_Booking SET Status = 5, CancelledUtc = SYSUTCDATETIME(), CancellationReason = 'visitors e2e cleanup' WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}) AND Status IN (1, 2, 3);
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")


purge()
admin = login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])


def make_user(tag, name, utype, role_code, company=None):
    pw = "VisE2e#" + RUN + "x"
    role = one(f"SELECT RoleId FROM MST_Role WHERE RoleCode='{role_code}'")
    em = f"vis-e2e-{tag}{RUN}@example.test"
    s, b = call("POST", "/users", admin, {"fullName": name, "email": em, "mobileNumber": f"+9188{RUN}{random.randint(100, 999)}", "password": pw, "userType": utype,
                                          "roleIds": [int(role)], "companyName": company, "defaultLocationId": 2})
    if s not in (200, 201):
        raise SystemExit(f"create user {tag}: {s} {b}")
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', AddressLine2='Block A', City='Bengaluru', State='Karnataka',"
        f" Country='India', PostalCode='560098', Gender=1 WHERE UserId={uid}")
    return uid, em, pw


c1, c1_email, c1_pw = make_user("c1", "VisE2E Kavya Host", 1, "CUSTOMER", "VisE2E Labs")
c2, c2_email, c2_pw = make_user("c2", "VisE2E Ravi Colleague", 1, "CUSTOMER", "VisE2E Labs")
c3, c3_email, c3_pw = make_user("c3", "VisE2E Other Member", 1, "CUSTOMER", "Elsewhere Pvt")
sa, sa_email, sa_pw = make_user("sales", "VisE2E Front Desk", 3, "SALES")
mg, mg_email, mg_pw = make_user("mgr", "VisE2E Manager", 3, "MANAGER")
su, su_email, su_pw = make_user("sup", "VisE2E Support", 3, "SUPPORT")
cust1 = login(c1_email, c1_pw, "customer")
cust2 = login(c2_email, c2_pw, "customer")
cust3 = login(c3_email, c3_pw, "customer")
desk = login(sa_email, sa_pw)
mgr = login(mg_email, mg_pw)
sup = login(su_email, su_pw)

# ---- existing behaviour: unchanged endpoints still answer ---------------------------------------
for path, tok, who in [("/bookings/my", cust1, "customer"), ("/tickets", admin, "admin"), ("/payments", admin, "admin"), ("/expenses", admin, "admin"),
                       ("/purchase-bills", admin, "admin"), ("/compliance/calendar", admin, "admin"), ("/admin/reports/overview", admin, "admin"), ("/notifications/my", cust1, "customer")]:
    s, b = call("GET", path, tok)
    check(f"existing GET {path} ({who}) still 200", s == 200, (s, b))

# ---- 1. menus and permissions -------------------------------------------------------------------
s, b = call("GET", "/menus/my", admin)
check("admin sidebar: Operations > Visitors and Visitor log", "ADM_VISITORS" in json.dumps(b) and "ADM_VISITOR_LOG" in json.dumps(b), s)
s, b = call("GET", "/menus/my", desk)
check("front desk (Sales) sidebar has Visitors", "ADM_VISITORS" in json.dumps(b), s)
s, b = call("GET", "/menus/my", sup)
check("Support sidebar has no Visitors", "ADM_VISITORS" not in json.dumps(b), s)
s, b = call("GET", "/menus/my", cust1)
check("customer sidebar: Visitors (/visitors)", "CUST_VISITORS" in json.dumps(b) and '"/visitors"' in json.dumps(b), s)
check("Support (no VISITOR.VIEW): today is 403", call("GET", "/admin/visitors/today", sup)[0] == 403)
check("customer: admin today is 403", call("GET", "/admin/visitors/today", cust1)[0] == 403)
check("front desk: today 200", call("GET", "/admin/visitors/today", desk)[0] == 200)
check("front desk: settings 403 (VISITOR.SETTINGS)", call("GET", "/admin/visitors/settings", desk)[0] == 403)
check("front desk: export 403 (VISITOR.EXPORT)", call("GET", "/admin/visitors/log/export", desk, raw=True)[0] == 403)
check("front desk: do-not-admit list 403", call("GET", "/admin/visitors/blocklist", desk)[0] == 403)
check("manager: settings 200", call("GET", "/admin/visitors/settings", mgr)[0] == 200)
check("manager: do-not-admit list 403 (owner only)", call("GET", "/admin/visitors/blocklist", mgr)[0] == 403)
check("admin: do-not-admit list 200", call("GET", "/admin/visitors/blocklist", admin)[0] == 200)
check("Support: create visit 403", call("POST", "/admin/visitors", sup, {"fullName": "VisE2E X", "mobile": mob(999), "hostKind": "frontdesk", "purpose": 3, "now": True})[0] == 403)

# ---- 2. door 1: the desk types a visitor in -------------------------------------------------------
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(1), "fullName": "", "hostMemberId": c1, "purpose": 1, "now": True})
check("door 1: no name -> 400 on fullName", s == 400 and "fullName" in field_of(b), (s, b))
s, b = call("POST", "/admin/visitors", desk, {"mobile": "12345", "fullName": "VisE2E Bad", "hostMemberId": c1, "purpose": 1, "now": True})
check("door 1: bad mobile -> 400 on mobile", s == 400 and "mobile" in field_of(b), (s, b))
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(1), "fullName": "VisE2E Anil Walkin", "purpose": 1, "now": True})
check("door 1: no host -> 400 on host", s == 400 and "host" in field_of(b), (s, b))
s, b = call("GET", "/admin/visitors/hosts", desk, params={"q": "VisE2E Kav"})
check("host search finds the member", s == 200 and any(h.get("memberId") == c1 for h in b["data"]) and b["data"][0]["kind"] == "frontdesk", b)
s, b = call("GET", f"/admin/visitors/hosts/{c1}", desk)
check("host detail: name and company", s == 200 and b["data"]["company"] == "VisE2E Labs", b)
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(1), "fullName": "VisE2E Anil Walkin", "company": "Acme", "hostMemberId": c1, "purpose": 1, "now": True})
v1 = (b.get("data") or {})
check("door 1: checked in now (state In the building, pass V-nnnn)", s == 200 and v1.get("state") == 3 and re.match(r"^V-\d{4}$", v1.get("code", "")), (s, b))
check("door 1: host told in the app (Notification for the member)", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceType='VisitorVisit' AND ReferenceId={v1.get('id', 0)}") == "1")
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(1), "fullName": "VisE2E Anil Walkin", "hostMemberId": c1, "purpose": 1, "now": True})
check("door 1: same person again while inside -> 409 already in the building", s == 409 and code_of(b) == "VISITOR_OPEN_VISIT", (s, b))
s, b = call("GET", "/admin/visitors/lookup", desk, params={"mobile": mob(1)})
check("lookup: returning visitor found with the open visit", s == 200 and b["data"]["found"] and b["data"]["openVisit"]["id"] == v1.get("id"), b)
s, b = call("GET", "/admin/visitors/today", desk)
check("today: the visitor is in the Inside list", s == 200 and any(r["id"] == v1.get("id") for r in b["data"]["inside"]), s)
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/checkin", desk)
check("check in twice -> 409 with who and when", s == 409 and "checked in at" in (b.get("message") or ""), (s, b))
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/checkout", desk)
check("check out -> Departed", s == 200 and b["data"]["state"] == 4, (s, b))
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/checkout", desk)
check("check out twice -> 409 already closed", s == 409, (s, b))
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/checkin", desk)
check("checked out by mistake, same day: checked back in", s == 200 and b["data"]["state"] == 3 and "back in" in b.get("message", ""), (s, b))
s, b = call("PATCH", f"/admin/visitors/{v1.get('id')}", desk, {"company": "Acme Logistics"})
check("edit: company changed", s == 200 and b["data"]["company"] == "Acme Logistics", (s, b))
s, b = call("GET", f"/admin/visitors/{v1.get('id')}", desk)
tl = [e["kind"] for e in (b.get("data") or {}).get("timeline", [])]
check("record: timeline has registered, checked in, host message, out, back in, edited", s == 200 and all(k in tl for k in ["registered", "checked_in", "host_message", "checked_out", "checked_in_again", "edited"]), tl)
check("record: host message listed", s == 200 and len(b["data"]["hostMessages"]) >= 1, b.get("data", {}).get("hostMessages"))

later = at(DAY1, 11)
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(2), "fullName": "VisE2E Later Guest", "hostKind": "frontdesk", "purpose": 3, "now": False, "expectedUtc": later})
v2 = b.get("data") or {}
check("door 1: saved for later -> Expected, front desk host", s == 200 and v2.get("state") == 1 and v2.get("hostKind") == 2, (s, b))
s, b = call("POST", f"/admin/visitors/{v2.get('id')}/checkin", desk)
check("expected for another day: check-in refused (wrong day)", s == 422 and code_of(b) == "VISITOR_WRONG_DAY", (s, b))
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(3), "fullName": "VisE2E Past", "hostKind": "frontdesk", "purpose": 3, "now": False, "expectedUtc": at(today - dt.timedelta(days=3), 11)})
check("door 1: a past date is refused", s == 400 and "expectedUtc" in field_of(b), (s, b))

# reject
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(4), "fullName": "VisE2E Reject Me", "hostKind": "frontdesk", "purpose": 7, "now": False, "expectedUtc": at(today, 23, 30)})
v4 = b.get("data") or {}
s, b = call("POST", f"/admin/visitors/{v4.get('id')}/reject", desk, {"reason": ""})
check("turn away without a reason -> 400", s == 400, (s, b))
s, b = call("POST", f"/admin/visitors/{v4.get('id')}/reject", desk, {"reason": "VisE2E no appointment"})
check("turn away with a reason -> Turned away, reason kept", s == 200 and b["data"]["state"] == 8 and b["data"]["rejectReason"] == "VisE2E no appointment", (s, b))

# ---- 3. door 2: rotating reception code, walk-in form, pass ---------------------------------------
s, tk = call("GET", "/admin/visitors/token", desk)
tok = (tk.get("data") or {})
check("reception code: token + 4 digits, valid 15 min, redrawn every 2 min", s == 200 and len(tok.get("token", "")) >= 16 and re.match(r"^\d{4}$", tok.get("shortCode", "")) and tok.get("refreshSeconds") == 120 and tok.get("validMinutes") == 15, tk)
IP = f"198.51.100.{random.randint(2, 250)}"
s, b = call("GET", f"/v/{tok.get('token')}", ip=IP, raw=True)
check("public form: no-store cache header", s == 200 and "no-store" in b.get("_cache", ""), (s, b.get("_cache")))
s, b = call("GET", f"/v/{tok.get('token')}", ip=IP)
form = b.get("data") or {}
check("public form opens with exactly five reasons", s == 200 and len(form.get("purposes", [])) == 5 and form.get("retentionMonths") == 12, b)
s, b = call("GET", f"/v/{tok.get('shortCode')}", ip=IP)
check("public form opens with the 4-digit code too", s == 200, (s, b))
s, b = call("GET", "/v/hosts", params={"token": tok.get("token"), "q": "Vi"}, ip=IP)
check("host search on the phone needs 3 letters", s == 200 and b["data"] == [], b)
s, b = call("GET", "/v/hosts", params={"token": tok.get("token"), "q": "VisE2E Kav"}, ip=IP)
hits = b.get("data") or []
check("host search on the phone: names only (no company, no desk)", s == 200 and any(h["id"] == c1 for h in hits) and all(set(h.keys()) == {"id", "name"} for h in hits), b)
s, bad = _call("GET", "/v/notarealtoken00000000", ip=IP)
s2, bad2 = _call("POST", "/v/notarealtoken00000000/register", body={"name": "x", "mobile": mob(5), "purpose": 1}, ip=IP)
check("unknown code -> 410 'This code has expired…'", s == 410 and "expired" in (bad.get("message") or ""), (s, bad))
s, b = call("POST", f"/v/{tok.get('token')}/register", body={"name": "VisE2E Walk In", "mobile": mob(5), "company": "Walkers", "hostMemberId": c1, "purpose": 1}, ip=IP)
reg = b.get("data") or {}
check("walk-in registers: pass token and V- code", s == 200 and reg.get("passToken") and reg.get("code", "").startswith("V-"), (s, b))
s, b = call("GET", f"/v/pass/{reg.get('passToken')}", ip=IP)
check("pass page: waiting at reception", s == 200 and b["data"]["state"] == 2 and b["data"]["wifiLine"] == "Ask at the desk", b)
s, b = call("GET", "/admin/visitors/today", desk)
w = [r for r in b["data"]["waiting"] if r["code"] == reg.get("code")]
check("desk sees the walk-in in Waiting, marked Scanned the QR", len(w) == 1 and w[0]["via"] == 2, b["data"]["waiting"])
wid = w[0]["id"] if w else 0
s, b = call("POST", f"/admin/visitors/{wid}/checkin", desk)
check("desk checks the walk-in in", s == 200 and b["data"]["state"] == 3, (s, b))
s, b = call("GET", f"/v/pass/{reg.get('passToken')}", ip=IP)
check("pass page now says checked in", s == 200 and b["data"]["state"] == 3, b)
s, b = call("POST", f"/v/{tok.get('token')}/register", body={"name": "VisE2E Walk In", "mobile": mob(5), "hostMemberId": c1, "purpose": 1}, ip=IP)
check("scanning again while inside joins the open visit (same pass)", s == 200 and b["data"]["code"] == reg.get("code"), (s, b))
# expired code answers exactly like an unknown one
sql(f"UPDATE TRN_VisitorReceptionToken SET ExpiresUtc = DATEADD(minute, -1, SYSUTCDATETIME()) WHERE Token = '{tok.get('token')}'")
s, b = _call("GET", f"/v/{tok.get('token')}", ip=IP)
check("expired code -> 410, identical body to an unknown code", s == 410 and json.dumps(b, sort_keys=True) == json.dumps(bad, sort_keys=True), (b, bad))
s, b = _call("POST", f"/v/{tok.get('token')}/register", body={"name": "x", "mobile": mob(5), "purpose": 1}, ip=IP)
check("expired code on submit -> 410, identical to an unknown code", s == 410 and json.dumps(b, sort_keys=True) == json.dumps(bad2, sort_keys=True), (b, bad2))
# guessing the 4 digits locks the phone out
IP2 = f"203.0.113.{random.randint(2, 250)}"
codes = []
for i in range(11):
    s, b = _call("GET", f"/v/{random.randint(0, 9999):04d}" if i else "/v/0000", ip=IP2)
    codes.append(s)
s, b = _call("GET", f"/v/{tok.get('shortCode')}", ip=IP2)
check("too many wrong codes -> 429 'Please ask at the front desk.'", s == 429 and b.get("message") == "Please ask at the front desk." and code_of(b) == "ASK_AT_DESK", (codes, s, b))
s, b = call("GET", "/admin/visitors/token", desk)
s2, b2 = _call("GET", f"/v/{b['data']['token']}", ip=f"192.0.2.{random.randint(2, 250)}")
check("another phone is not locked out", s2 == 200, (s2, b2))

# ---- 4. do-not-admit list ------------------------------------------------------------------------
t0 = time.time()
s, b = call("POST", "/admin/visitors/blocklist", admin, {"mobile": mob(9), "reason": "VisE2E banned"})
blk = (b.get("data") or {}).get("id")
check("owner adds a number to the do-not-admit list", s == 200 and blk, (s, b))
s, b = call("POST", "/admin/visitors/blocklist", mgr, {"mobile": mob(8), "reason": "VisE2E x"})
check("manager cannot add to the list (403)", s == 403, s)
s, b = call("GET", "/admin/visitors/lookup", desk, params={"mobile": mob(9)})
check("desk lookup of the number: blocked, nothing else shown", s == 200 and b["data"]["blocked"] and not b["data"]["found"] and b["data"]["fullName"] is None, b)
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(9), "fullName": "VisE2E Banned", "hostMemberId": c1, "purpose": 1, "now": True})
check("desk cannot register the number (409)", s == 409 and code_of(b) == "VISITOR_BLOCKED", (s, b))
s, tk2 = call("GET", "/admin/visitors/token", desk)
s, b = call("POST", f"/v/{tk2['data']['token']}/register", body={"name": "VisE2E Banned", "mobile": mob(9), "hostMemberId": c1, "purpose": 1}, ip=f"198.18.0.{random.randint(2, 250)}")
check("QR form: the number is told only to see the desk", s == 409 and "front desk" in (b.get("message") or "").lower() and "list" not in (b.get("message") or "").lower(), (s, b))
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": "VisE2E Banned", "mobile": mob(9)}], "date": DAY1.isoformat(), "from": "10:00", "purpose": 1, "channel": "none", "emailToo": False})
check("member invitation of the number -> 409 'cannot be sent… call the front desk'", s == 409 and b.get("message") == "This invitation cannot be sent. Please call the front desk.", (s, b))
alerts = wait(lambda: [m for m in mails_to(os.environ["REGALIS_ADMIN_EMAIL"], t0) if "do-not-admit" in (m["subject"] or "")], 40)
check("owner is emailed that a do-not-admit number was tried", len(alerts) >= 1, len(alerts))
check("alerts are throttled (one per number and door within 2 min)", one(f"SELECT COUNT(*) FROM TRN_VisitorEvent WHERE Kind='blocklist_alert' AND NewValue='{mob(9)}'") in ("3",), one(f"SELECT COUNT(*) FROM TRN_VisitorEvent WHERE Kind='blocklist_alert' AND NewValue='{mob(9)}'"))
s, b = call("DELETE", f"/admin/visitors/blocklist/{blk}", admin)
check("owner removes the number; audit row written", s == 200 and one(f"SELECT COUNT(*) FROM TRN_AuditLog WHERE Action='DELETE' AND EntityName='VisitorDoNotAdmit' AND EntityId='{mob(9)}'") not in (None, "0"), (s, b))
sql(f"UPDATE MST_VisitorDoNotAdmit SET Reason = 'VisE2E banned' WHERE DoNotAdmitId = {blk or 0}")

# ---- 5. door 4: member invitations -----------------------------------------------------------------
t1 = time.time()
g1_mail = f"vis-e2e-guest{RUN}@example.test"
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": "VisE2E Guest One", "mobile": mob(10), "company": "Partner Co", "email": g1_mail},
                                                                  {"name": "VisE2E Guest Two", "mobile": mob(11)}],
                                                       "date": DAY1.isoformat(), "from": "11:00", "until": "12:00", "purpose": 1, "deskNote": "Bring them to the cabin", "channel": "whatsapp", "emailToo": True})
inv = b.get("data") or {}
rows = inv.get("visits") or []
check("member invites two guests: two Expected visits", s == 200 and len(rows) == 2, (s, b))
check("WhatsApp click-to-chat links prepared (nothing claimed as delivered)", all((r.get("whatsAppUrl") or "").startswith("https://wa.me/91") for r in rows), rows)
check("guest with an email: emailed (state sent)", any(r.get("emailState") == "sent" for r in rows), rows)
mails = wait(lambda: mails_to(g1_mail, t1), 40)
link = re.search(r"/i/([A-Za-z0-9_\-]+)", body_of(mails[0])) if mails else None
check("invitation email has the /i/ link", bool(link), len(mails))
itok = link.group(1) if link else "x"
s, b = call("GET", f"/i/{itok}", ip=IP)
check("invitation page: host, guest, pass code; nothing about the member's other guests", s == 200 and b["data"]["guestName"] == "VisE2E Guest One" and b["data"]["hostName"] == "VisE2E Kavya Host" and b["data"]["code"] == rows[0]["code"], b)
s, b = call("POST", f"/i/{itok}/confirm", ip=IP)
check("guest confirms", s == 200, (s, b))
s, b = call("POST", f"/i/{itok}/correct", body={"name": "VisE2E Guest Uno", "company": "Partner Co"}, ip=IP)
check("guest corrects the name", s == 200 and b["data"]["guestName"] == "VisE2E Guest Uno", (s, b))
check("member is told about the correction", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceType='VisitorVisit' AND ReferenceId={rows[0]['id']}") not in (None, "0"))
s, b = call("GET", "/portal/visitors", cust1)
exp = {r["id"]: r for r in (b.get("data") or {}).get("expected", [])}
check("member sees both under Expected, the first confirmed", s == 200 and rows[0]["id"] in exp and rows[1]["id"] in exp and exp[rows[0]["id"]]["invitation"]["state"] == "confirmed", b.get("data", {}).get("expected"))
s, b = call("GET", "/portal/visitors", cust3)
check("another member does not see them", s == 200 and not any(r["id"] == rows[0]["id"] for r in b["data"]["expected"]), s)
s, b = call("PATCH", f"/portal/visitors/{rows[1]['id']}", cust3, {"deskNote": "x"})
check("another member cannot change the invitation (404)", s == 404, s)
s, b = call("PATCH", f"/portal/visitors/{rows[1]['id']}", cust1, {"from": "15:00", "until": "16:00"})
check("member moves the time", s == 200 and b["data"]["expectedUtc"].startswith(at(DAY1, 15)[:16]), (s, b))
s, b = call("POST", f"/portal/visitors/{rows[1]['id']}/cancel", cust1)
s2, b2 = call("GET", f"/admin/visitors/{rows[1]['id']}", desk)
check("member cancels: visit Cancelled, desk no longer expects it", s == 200 and b2["data"]["visit"]["state"] == 7, (s, b, b2.get("data", {}).get("visit", {}).get("state")))
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": f"VisE2E G{i}", "mobile": mob(20 + i)} for i in range(7)], "date": DAY1.isoformat(), "from": "10:00", "purpose": 1, "channel": "none", "emailToo": False})
check("more than six guests -> 422 'book a meeting room'", s == 422 and code_of(b) == "VISITOR_TOO_MANY", (s, b))
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": "VisE2E Far", "mobile": mob(30)}], "date": (today + dt.timedelta(days=90)).isoformat(), "from": "10:00", "purpose": 1, "channel": "none", "emailToo": False})
check("more than 60 days ahead -> 422", s == 422 and code_of(b) == "VISITOR_TOO_FAR", (s, b))
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": "VisE2E Past", "mobile": mob(31)}], "date": (today - dt.timedelta(days=1)).isoformat(), "from": "10:00", "purpose": 1, "channel": "none", "emailToo": False})
check("a past date -> 422", s == 422 and code_of(b) == "VISITOR_PAST_DATE", (s, b))
s, b = call("POST", "/portal/visitors/invite", cust1, {"guests": [{"name": "VisE2E Today", "mobile": mob(32)}], "date": today.isoformat(), "from": "10:00", "purpose": 1, "channel": "none", "emailToo": False})
today_v = ((b.get("data") or {}).get("visits") or [{}])[0]
check("invite for today, channel none: no link, no email", s == 200 and not today_v.get("whatsAppUrl") and not today_v.get("emailState"), (s, b))
s, tk3 = call("GET", "/admin/visitors/token", desk)
s, b = call("POST", f"/v/{tk3['data']['token']}/register", body={"name": "VisE2E Today", "mobile": mob(32), "hostMemberId": c1, "purpose": 1}, ip=f"198.18.1.{random.randint(2, 250)}")
check("invited guest scans the QR the same day: already on the list, moved to Waiting", s == 200 and b["data"]["alreadyOnList"] and b["data"]["code"] == today_v.get("code"), (s, b))
s, b = call("GET", "/portal/visitors/contacts", cust1)
check("saved contacts: people invited before (max 8)", s == 200 and len(b["data"]) <= 8 and any(c["name"].startswith("VisE2E Guest") for c in b["data"]), b)
cid = next((c["visitorId"] for c in b["data"] if c["name"].startswith("VisE2E Guest")), 0)
s, b = call("DELETE", f"/portal/visitors/contacts/{cid}", cust1)
s2, b2 = call("GET", "/portal/visitors/contacts", cust1)
check("hide a contact: off the shortcuts, visits unchanged", s == 200 and not any(c["visitorId"] == cid for c in b2["data"]) and one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE VisitorId={cid}") != "0", (s, b2))
s, b = call("GET", "/portal/visitors/export", cust1, raw=True)
check("member export: an xlsx of their own visitors", s == 200 and b["_bytes"][:2] == b"PK", (s, b.get("_type")))

# ---- 6. door 3: meeting room attendee list ---------------------------------------------------------
def free_ws(type_id, start, minutes):
    s, b = call("GET", "/availability/workspaces", admin, params={"locationId": 2, "workspaceTypeId": type_id, "startUtc": start, "durationMinutes": minutes, "includeBusy": "true"})
    return [w for w in (b.get("data") or []) if w.get("isAvailable") is not False]


MR = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='MEETING_ROOM'"))
DESK = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='DESK'"))
bookings = []
room_id = None
for slot in ["10:20", "11:30", "12:40", "13:50", "15:00", "16:10"]:
    hh, mm = map(int, slot.split(":"))
    free = [w for w in free_ws(MR, at(DAY1, hh, mm), 60) if (w.get("capacity") or 0) >= 4]
    if not free:
        continue
    room = sorted(free, key=lambda w: w.get("capacity") or 0)[0]
    s, b = call("POST", "/bookings/admin", admin, {"customerId": c1, "workspaceId": room["workspaceId"], "startUtc": at(DAY1, hh, mm), "durationMinutes": 60, "paymentMethod": "cash"})
    if s == 200:
        room_id = b["data"]["booking"]["bookingId"]
        bookings.append(room_id)
        seats = int(one(f"SELECT Capacity FROM MST_Workspace WHERE WorkspaceId={room['workspaceId']}"))
        break
check("set-up: a meeting room booking for the member", room_id is not None)
s, b = call("GET", "/portal/visitors/attendee-prompt", cust1)
check("after booking a meeting room the member is asked for names once", s == 200 and b.get("data") and b["data"]["bookingId"] == room_id, b)
s, b = call("GET", "/portal/visitors/attendee-prompt", cust1)
check("the prompt does not come back", s == 200 and not b.get("data"), b)
s, b = call("GET", f"/portal/bookings/{room_id}/attendees", cust1)
lst = b.get("data") or {}
check("attendee list: the booker is on it, seats from the room", s == 200 and lst["named"] == 1 and lst["seats"] == seats and lst["attendees"][0]["isBooker"], b)
s, b = call("GET", "/portal/visitors/company-members", cust1)
check("colleagues: same company only", s == 200 and any(m["userId"] == c2 for m in b["data"]) and not any(m["userId"] == c3 for m in b["data"]), b)
s, b = call("GET", f"/portal/bookings/{room_id}/attendees", cust3)
check("another company's member cannot open the list", s in (403, 404), s)
s, b = call("PUT", f"/portal/bookings/{room_id}/attendees", cust1, {"attendees": [{"kind": 1, "memberUserId": c3}], "channel": "none", "emailToo": False})
check("a member from another company cannot be added as a member", s == 400, (s, b))
s, b = call("PUT", f"/portal/bookings/{room_id}/attendees", cust1, {"attendees": [{"kind": 1, "memberUserId": c2}, {"kind": 2, "name": "VisE2E Room Guest A", "mobile": mob(40), "email": f"vis-e2e-ra{RUN}@example.test"},
                                                                               {"kind": 2, "name": "VisE2E Room Guest B", "mobile": mob(41), "email": f"vis-e2e-rb{RUN}@example.test"}], "channel": "whatsapp", "emailToo": True})
lst = b.get("data") or {}
gA = [a for a in lst.get("attendees", []) if a["name"] == "VisE2E Room Guest A"]
check("save the list: colleague + two guests, guests get passes", s == 200 and lst["named"] == 4 and gA and gA[0]["code"] and gA[0]["whatsAppUrl"].startswith("https://wa.me/91"), (s, b))
vA = one(f"SELECT RegisteredVia FROM TRN_VisitorVisit WHERE BookingId={room_id} AND VisitorMobile='{mob(40)}' AND State=1")
check("guest visits are Expected, registered via the attendee list, tied to the booking", vA == "3", vA)
check("the side table keeps the count, no column on TRN_Booking", one(f"SELECT NamedCount FROM TRN_BookingAttendeeStatus WHERE BookingId={room_id}") == "4")
over = [{"kind": 1, "memberUserId": c2}] + [{"kind": 2, "name": f"VisE2E Room Guest {i}", "mobile": mob(40 + i), "email": f"vis-e2e-r{i}-{RUN}@example.test"} for i in range(seats + 1)]
s, b = call("PUT", f"/portal/bookings/{room_id}/attendees", cust1, {"attendees": over, "channel": "none", "emailToo": False})
check("more names than seats: saved with a warning, never refused", s == 200 and b["data"]["named"] > seats and b["data"]["warning"] and b["data"]["complete"], (s, b))
s, b = call("PUT", f"/portal/bookings/{room_id}/attendees", cust1, {"attendees": [{"kind": 2, "name": "VisE2E Room Guest A", "mobile": mob(40), "email": f"vis-e2e-ra{RUN}@example.test"}], "channel": "none", "emailToo": False})
cancelled = one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE BookingId={room_id} AND State=7")
check("names taken off the list: their visits are cancelled, kept on record", s == 200 and b["data"]["named"] == 2 and int(cancelled or 0) >= 1, (s, cancelled))
s, b = call("PUT", f"/portal/bookings/{room_id}/attendees", cust2, {"attendees": [], "channel": "none", "emailToo": False})
check("only the booker can change the list", s in (403, 404), (s, b))
s, b = call("GET", "/admin/visitors/today", desk)
check("today endpoint still answers with lists after attendee work", s == 200, s)
desk_bk = None
free = free_ws(DESK, at(DAY1, 9), 60)
if free:
    s, b = call("POST", "/bookings/admin", admin, {"customerId": c1, "workspaceId": free[0]["workspaceId"], "startUtc": at(DAY1, 9), "durationMinutes": 60, "paymentMethod": "cash"})
    if s == 200:
        desk_bk = b["data"]["booking"]["bookingId"]
        bookings.append(desk_bk)
s, b = call("GET", f"/portal/bookings/{desk_bk or 0}/attendees", cust1)
check("a desk booking has no attendee list (422)", s == 422 and code_of(b) == "VISITOR_NOT_MEETING", (s, b))
s, b = call("GET", f"/bookings/{room_id}", cust1)
check("the booking itself is unchanged (still confirmed and paid)", s == 200 and b["data"]["status"] in (2, 3) and b["data"]["paymentStatus"] == 2, b.get("data"))

# ---- 7. the jobs: 8 PM no-show and midnight close ---------------------------------------------------
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(50), "fullName": "VisE2E No Show", "hostMemberId": c1, "purpose": 1, "now": False, "expectedUtc": at(today, 23, 0)})
ns = (b.get("data") or {}).get("id", 0)
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(51), "fullName": "VisE2E Stayed Late", "hostMemberId": c1, "purpose": 1, "now": True})
ul = (b.get("data") or {}).get("id", 0)
sql(f"UPDATE TRN_VisitorVisit SET VisitDate = DATEADD(day, -1, VisitDate) WHERE VisitId IN ({ns}, {ul})")
st = wait(lambda: one(f"SELECT CAST(State AS varchar) + ',' + (SELECT CAST(State AS varchar) FROM TRN_VisitorVisit WHERE VisitId={ul}) FROM TRN_VisitorVisit WHERE VisitId={ns}") == "6,5" and "6,5", 75)
check("8 PM job: still Expected -> Did not turn up; midnight job: still inside -> Never checked out", st == "6,5", one(f"SELECT State FROM TRN_VisitorVisit WHERE VisitId IN ({ns}, {ul})"))
check("never-checked-out visit keeps a blank leaving time", one(f"SELECT CASE WHEN DepartedUtc IS NULL AND NeverCheckedOut = 1 THEN 1 ELSE 0 END FROM TRN_VisitorVisit WHERE VisitId={ul}") == "1")
check("host told once that the guest did not turn up", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceId={ns} AND Title LIKE '%did not turn up%'") == "1")
s, b = call("POST", "/admin/visitors", desk, {"mobile": mob(50), "fullName": "VisE2E No Show", "hostMemberId": c1, "purpose": 1, "now": True})
check("the no-show turns up later: a new visit with a new pass", s == 200 and b["data"]["id"] != ns and b["data"]["state"] == 3, (s, b))
# user decision 14 Dec: a QR walk-in still Waiting at the close is turned away by the system, silently
s, tk4 = call("GET", "/admin/visitors/token", desk)
s, b = call("POST", f"/v/{tk4['data']['token']}/register", body={"name": "VisE2E Left Waiting", "mobile": mob(52), "hostMemberId": c1, "purpose": 1}, ip=f"198.18.2.{random.randint(2, 250)}")
lw = int(one(f"SELECT VisitId FROM TRN_VisitorVisit WHERE VisitorMobile='{mob(52)}' AND State=2") or 0)
check("set-up: a QR walk-in left Waiting", s == 200 and lw > 0, (s, b))
notes_before = one(f"SELECT COUNT(*) FROM TRN_Notification WHERE ReferenceType='VisitorVisit' AND ReferenceId={lw}")
t_lw = time.time()
sql(f"UPDATE TRN_VisitorVisit SET VisitDate = DATEADD(day, -1, VisitDate) WHERE VisitId = {lw}")
s, b = call("GET", "/admin/visitors/today", desk)
check("Today never shows a Waiting visit from an earlier day", s == 200 and not any(r["id"] == lw for r in b["data"]["waiting"]), b.get("data", {}).get("waiting"))
st = wait(lambda: one(f"SELECT State FROM TRN_VisitorVisit WHERE VisitId={lw}") == "8", 75)
check("midnight job: still Waiting -> Turned away", st, one(f"SELECT State FROM TRN_VisitorVisit WHERE VisitId={lw}"))
check("reason 'Not checked in by end of day', closed, nobody checked them in", one(f"SELECT CASE WHEN RejectReason='Not checked in by end of day' AND ClosedUtc IS NOT NULL AND ArrivedUtc IS NULL AND ArrivedByUserId IS NULL THEN 1 ELSE 0 END FROM TRN_VisitorVisit WHERE VisitId={lw}") == "1")
check("timeline event recorded as the system (no user)", one(f"SELECT COUNT(*) FROM TRN_VisitorEvent WHERE VisitId={lw} AND Kind='closed_not_checked_in' AND ByUserId IS NULL AND ByMemberId IS NULL") == "1")
check("no message to anyone (no new notification, no email to the host)",
      one(f"SELECT COUNT(*) FROM TRN_Notification WHERE ReferenceType='VisitorVisit' AND ReferenceId={lw}") == notes_before and not mails_to(c1_email, t_lw), notes_before)
s, b = call("GET", f"/admin/visitors/{lw}", desk)
check("record shows Turned away with the reason", s == 200 and b["data"]["visit"]["state"] == 8 and b["data"]["visit"]["rejectReason"] == "Not checked in by end of day", b.get("data", {}).get("visit"))

# ---- 8. log, export, settings ------------------------------------------------------------------------
s, b = call("GET", "/admin/visitors/log", desk, params={"from": (today - dt.timedelta(days=2)).isoformat(), "to": DAY1.isoformat(), "search": "VisE2E"})
check("visitor log finds the run's visits", s == 200 and b["data"]["total"] >= 8, (s, b.get("data", {}).get("total")))
s, b = call("GET", "/admin/visitors/log", desk, params={"outcome": "noshow", "from": (today - dt.timedelta(days=2)).isoformat(), "to": today.isoformat(), "search": "VisE2E No Show"})
check("log filter: did not turn up", s == 200 and b["data"]["total"] == 1, b.get("data"))
s, b = call("GET", "/admin/visitors/log/export", mgr, params={"from": today.isoformat(), "to": today.isoformat()}, raw=True)
check("manager export: xlsx named visitors-<from>-to-<to>.xlsx (spec 11)", s == 200 and b["_bytes"][:2] == b"PK" and f"visitors-{today.isoformat()}-to-{today.isoformat()}.xlsx" in b["_disp"], (s, b.get("_disp")))
check("export is written to the audit log", one(f"SELECT COUNT(*) FROM TRN_AuditLog WHERE UserId={mg} AND Action LIKE '%EXPORT%'") not in (None, "0"))
s, b = call("PUT", "/admin/visitors/settings", mgr, {"values": {"fields.photo": "true"}})
check("a locked switch cannot be turned on", s in (400, 422), (s, b))
s, b = call("PUT", "/admin/visitors/settings", mgr, {"values": {"code.validMinutes": "0"}})
check("a nonsense value is refused", s in (400, 422), (s, b))
s, b = call("PUT", "/admin/visitors/settings", mgr, {"values": {"pass.wifiLine": "Ask at the desk"}})
check("manager saves a setting", s == 200, (s, b))

# ---- 9. privacy: delete a person's details -----------------------------------------------------------
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/strip", mgr)
check("manager cannot delete a person's details (owner only)", s == 403, s)
s, b = call("POST", f"/admin/visitors/{v1.get('id')}/strip", admin)
s2, b2 = call("GET", f"/admin/visitors/{v1.get('id')}", admin)
check("owner deletes the details: name removed, mobile gone, visit kept", s == 200 and b2["data"]["visit"]["anonymised"] and b2["data"]["visit"]["mobile"] is None and b2["data"]["visit"]["name"] == "Name removed", b2.get("data", {}).get("visit"))
sql(f"UPDATE TRN_VisitorVisit SET VisitorName = 'VisE2E stripped' WHERE VisitId = {v1.get('id', 0)}; UPDATE MST_Visitor SET FullName = 'VisE2E stripped' WHERE VisitorId = (SELECT VisitorId FROM TRN_VisitorVisit WHERE VisitId = {v1.get('id', 0)})")

# ---- clean-up -------------------------------------------------------------------------------------------
for bid in bookings:
    call("POST", f"/bookings/{bid}/cancel", admin, {"reason": "visitors e2e clean-up"})
if os.environ.get("VIS_KEEP") != "1":
    purge()
    left = one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE {TEST_VISITS}")
    check("clean-up: no visitor rows of the run left", left == "0", left)

passed = sum(1 for _, ok in results if ok)
print(f"\n{passed}/{len(results)} passed")
sys.exit(0 if passed == len(results) else 1)
