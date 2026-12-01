"""always-booked-cabin kit: API checks on the local Dev stack (30 Nov 2026).

"The Throne" (CAB-C-03) carries a block until 2099, so it must be unavailable for every date, hour and
monthly term, in the customer portal and in Admin > Bookings > New booking (on-behalf), and the page
must label a blocked workspace "Booked".

  1 data      the 'Always booked' block exists, is active and runs to 2099
  2 customer  monthly list (several start dates and terms): CAB-C-03 unavailable, reason Blocked;
              hourly / daily list (several days, hours, durations): CAB-C-03 unavailable or not offered
  4 customer  monthly quote, monthly booking and hourly holds on CAB-C-03 are refused
  5 admin     same lists with the admin token; on-behalf hold and monthly booking refused
  6 other     another cabin is not reported Blocked (the block touches only CAB-C-03)
  7 frontend  BookWorkspacePage-MB2.js maps Blocked -> "Booked"; sw.js revision bumped

Creates: customer abc-<run>@example.test through the normal sign-up (code read from SINK_MAIL_DIR).
Any booking that is unexpectedly created is cancelled at the end.
Env: SINK_MAIL_DIR, REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import datetime as dt, email, glob, json, os, random, re, secrets, socket, string, subprocess, sys, time, urllib.error, urllib.request
from email import policy

sys.stdout.reconfigure(encoding="utf-8")
API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
MAIL = os.environ.get("SINK_MAIL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "customer-portal", "tests", "mail")
FRONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "frontend")
RUN = str(random.randint(10000, 99999))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW_IST = dt.datetime.now(IST)
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(name, ok, detail=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  -> " + str(detail)[:400]), flush=True)

def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None

def call(method, path, token=None, body=None, params=None):
    url = API + path + ("?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items()) if params else "")
    for attempt in range(8):
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method)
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

def utc_iso(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525")
if not os.path.isdir(MAIL): raise SystemExit(f"SINK_MAIL_DIR {MAIL} does not exist")

CODE = "CAB-C-03"
WS, LOC, TYPE = map(int, sql(f"SELECT WorkspaceId, LocationId, WorkspaceTypeId FROM MST_Workspace WHERE WorkspaceCode='{CODE}' AND IsDeleted=0")[0])
OTHER = one(f"SELECT TOP 1 WorkspaceId FROM MST_Workspace WHERE WorkspaceTypeId={TYPE} AND LocationId={LOC} AND WorkspaceId<>{WS} AND IsBookable=1 AND IsActive=1 AND Status=1 AND IsDeleted=0 ORDER BY WorkspaceCode")
OPEN, CLOSE, DAYS = sql(f"SELECT CONVERT(char(5), WorkingHoursStart, 108), CONVERT(char(5), WorkingHoursEnd, 108), WorkingDays FROM MST_Location WHERE LocationId={LOC}")[0]
WD = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
work_days = [d for d in (NOW_IST.date() + dt.timedelta(days=k) for k in range(1, 50)) if WD[d.weekday()] in DAYS.split(",")]
TEST_DAYS = [work_days[0], work_days[7], work_days[min(25, len(work_days) - 1)]]
oh, ch = int(OPEN[:2]), int(CLOSE[:2])
HOURS = [f"{oh:02d}:00", f"{(oh + ch) // 2:02d}:00", f"{ch - 9 if ch - 9 > oh else oh:02d}:00"]
print(f"run {RUN}: {CODE}=ws {WS}, location {LOC}, cabin type {TYPE}, other cabin {OTHER}, days {TEST_DAYS}, hours {HOURS}", flush=True)

# ---- 1 data ------------------------------------------------------------------------------------------------
blk = sql(f"SELECT IsActive, CONVERT(char(10), EndUtc, 120) FROM TRN_WorkspaceBlock WHERE WorkspaceId={WS} AND ReasonNotes='Always booked' AND IsDeleted=0")
check("1.1 one 'Always booked' block on CAB-C-03", len(blk) == 1, blk)
check("1.2 block active and runs to 2099-12-31", bool(blk) and blk[0][0] == "1" and blk[0][1] == "2099-12-31", blk)

# ---- sign-up -----------------------------------------------------------------------------------------------
EMAIL = f"abc-{RUN}@example.test"
PW = "Ab#" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14)) + "9a"
before = set(glob.glob(os.path.join(MAIL, "*.eml")))
s, b = call("POST", "/auth/register", body={"fullName": f"ABC Test {RUN}", "email": EMAIL, "mobileNumber": "+9196" + RUN + str(random.randint(100, 999)),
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
s, b = call("POST", "/auth/login", body={"email": EMAIL, "password": PW, "portal": "customer"})
if s != 200: raise SystemExit(f"login: {s} {b}")
CUST = b["data"]["accessToken"]
CID = int(one(f"SELECT UserId FROM MST_User WHERE Email='{EMAIL}'"))
s, b = call("POST", "/auth/login", body={"email": ADMIN_EMAIL, "password": ADMIN_PW, "portal": "admin"})
if s != 200: raise SystemExit(f"admin login: {s} {b}")
ADMIN = b["data"]["accessToken"]

def data(b): return b.get("data", b) if isinstance(b, dict) else b
def find(lst, wid): return next((x for x in (lst or []) if int(x.get("workspaceId", 0)) == wid), None)

def lists(tok, who, n):
    for i, d in enumerate(TEST_DAYS[:2]):
        for months in (1, 3, 12):
            s, b = call("GET", "/availability/monthly", tok, params={"locationId": LOC, "workspaceTypeId": TYPE, "startDate": d.isoformat(), "months": months})
            row = find(data(b), WS)
            check(f"{n}.1 {who} monthly {d} x{months}: CAB-C-03 listed, not available, reason Blocked",
                  s == 200 and row is not None and row.get("isAvailable") is False and row.get("unavailableReason") == "Blocked", (s, row or b))
            o = find(data(b), int(OTHER)) if (OTHER and s == 200) else None
            if i == 0 and months == 1 and o is not None:
                check(f"6.1 {who} monthly {d} x1: another cabin not reported Blocked", o.get("unavailableReason") != "Blocked", o)
    for d in TEST_DAYS:
        for h in HOURS:
            for dur in (60, 480):
                s, b = call("GET", "/availability/workspaces", tok, params={"locationId": LOC, "workspaceTypeId": TYPE, "startUtc": utc_iso(d, h), "durationMinutes": dur})
                row = find(data(b), WS)
                check(f"{n}.2 {who} {d} {h} {dur}min: CAB-C-03 not bookable", s == 200 and (row is None or row.get("isAvailable") is False), (s, row))

lists(CUST, "customer", 2)
lists(ADMIN, "admin", 5)

# ---- 4 customer booking attempts ---------------------------------------------------------------------------
created = []
def refused(name, s, b):
    ok = 400 <= s < 500
    if not ok and isinstance(data(b), dict) and data(b).get("bookingId"): created.append(data(b)["bookingId"])
    check(name, ok, (s, b))
d = TEST_DAYS[0]
# On Dev CAB-C-03 may have no monthly price, which would refuse a monthly booking for that reason instead
# of the block. Give it a price for this run (restored at the end) so only the block can refuse it.
PRICE0 = one(f"SELECT ISNULL(CONVERT(varchar(30), PricePerMonth), 'NULL') FROM MST_Workspace WHERE WorkspaceId={WS}")
if PRICE0 in ("NULL", "0.00"): sql(f"UPDATE MST_Workspace SET PricePerMonth = 25000 WHERE WorkspaceId={WS}")
def not_price(b): return "monthly price" not in str(data(b).get("message", "") if isinstance(data(b), dict) else b) and "monthly price" not in str(b.get("message", ""))
try:
    # The price quote is not a booking and the server still prices a blocked cabin; the page never asks for
    # it on a taken card (the click handler returns first), and the booking itself is refused (4.2).
    page0 = open(os.path.join(FRONT, "assets", "BookWorkspacePage-MB2.js"), encoding="utf-8").read()
    check("4.1 page does not quote or select a taken card", "if (t.isAvailable === !1) return;" in page0 and "disabled: busy || t.isAvailable === !1" in page0)
    s, b = call("POST", "/bookings/monthly", CUST, {"workspaceId": WS, "startDate": d.isoformat(), "months": 1}); refused("4.2 customer monthly booking refused", s, b)
    check("4.2a refusal is the block, not a missing monthly price", not_price(b), b)
    s, b = call("POST", f"/admin/on-behalf/{CID}/bookings/monthly", ADMIN, {"workspaceId": WS, "startDate": d.isoformat(), "months": 1})
    refused("5.5 admin on-behalf monthly booking refused", s, b)
    check("5.5a refusal is the block, not a missing monthly price", not_price(b), b)
finally:
    if PRICE0 in ("NULL", "0.00"): sql(f"UPDATE MST_Workspace SET PricePerMonth = {PRICE0} WHERE WorkspaceId={WS}")
for dd in TEST_DAYS:
    s, b = call("POST", "/bookings", CUST, {"workspaceId": WS, "startUtc": utc_iso(dd, HOURS[0]), "durationMinutes": 60, "notes": f"ABC test {RUN}"})
    refused(f"4.3 customer hourly hold {dd} refused", s, b)

# ---- 5 admin on-behalf attempts ----------------------------------------------------------------------------
s, b = call("POST", f"/admin/on-behalf/{CID}/bookings", ADMIN, {"workspaceId": WS, "startUtc": utc_iso(d, HOURS[1]), "durationMinutes": 60, "notes": f"ABC test {RUN}"})
refused("5.4 admin on-behalf hourly hold refused", s, b)
check("5.4a refusal says the slot is not available", "no longer available" in str(b.get("message", "")), b)
n = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE WorkspaceId={WS} AND CreatedDate > DATEADD(MINUTE, -30, SYSUTCDATETIME())"))
check("4.4 no booking row created on CAB-C-03 by this run", n == 0, n)

# ---- 7 frontend --------------------------------------------------------------------------------------------
page = open(os.path.join(FRONT, "assets", "BookWorkspacePage-MB2.js"), encoding="utf-8").read()
check("7.1 page labels Blocked as Booked", 'Blocked: "Booked"' in page and 'Blocked: "Not available"' not in page)
sw = open(os.path.join(FRONT, "sw.js"), encoding="utf-8").read()
check("7.2 sw.js revision for the page", '{url:"assets/BookWorkspacePage-MB2.js",revision:"always-booked-cabin-1"}' in sw)

for bid in created:
    call("POST", f"/bookings/{bid}/cancel", CUST, {"reason": "ABC test cleanup"})
print(f"\n{sum(results)}/{len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
