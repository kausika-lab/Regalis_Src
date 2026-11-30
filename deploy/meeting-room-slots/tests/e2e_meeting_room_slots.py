"""meeting-room-slots kit (30 Nov 2026): API checks, LOCAL stack only.
API http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api with the kit), Dev DB RegalisWorkSpace_Dev on SQLEXPRESS2025,
mail to the SMTP sink on 127.0.0.1:2525 (the script stops first if nothing answers there).

Meeting Room (workspace type MEETING_ROOM) only:
  1 slots: opening time then every 60 + gap minutes, only starts that end by closing, for the asked whole hours;
    Desk / Cabin slots unchanged (30-minute grid, durationMinutes ignored)
  2 quote / hold: whole hours only (30, 90 and over-max refused), start on the grid only, end by closing
  3 the gap: a booking or block inside the gap refuses the hold (409), slots and the workspace list show the
    room taken, a booking exactly one gap away is allowed; a desk can still be booked back to back
  4 confirm (sandbox gateway), extend (whole hours; the gap after it), reschedule (grid)
  5 existing Dev Meeting Room bookings (any start) still block the grid starts they touch
  6 staff paths (only with REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD): on-behalf hold and the old
    /bookings/admin follow the same rules

Creates: customer mrs-<run>@example.test through the normal sign-up (code read from the sink's mail folder,
SINK_MAIL_DIR), its holds / one confirmed booking, and test blocks. Removes: every booking cancelled by the
customer, test blocks deleted. The customer stays (its wallet holds the refund of the cancelled booking, and
account deletion refuses an account with wallet money).
Env: SINK_MAIL_DIR (folder the sink writes .eml files to), optional REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import datetime as dt, email, glob, json, os, random, re, secrets, socket, string, subprocess, sys, time, urllib.error, urllib.request
from email import policy

sys.stdout.reconfigure(encoding="utf-8")
API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
MAIL = os.environ.get("SINK_MAIL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "customer-portal", "tests", "mail")
RUN = str(random.randint(10000, 99999))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW_IST = dt.datetime.now(IST)
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")

results = []
def check(name, ok, detail=""):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  -> " + str(detail)[:400]), flush=True)
def skip(name, why): print(f"SKIP {name} ({why})", flush=True)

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
def parse_utc(v):
    v = v.rstrip("Z").split(".")[0]
    return dt.datetime.fromisoformat(v).replace(tzinfo=dt.timezone.utc)
def ist_hhmm(v): return parse_utc(v).astimezone(IST).strftime("%H:%M")
def sql_utc(day, hhmm): return utc_iso(day, hhmm).replace("T", " ").rstrip("Z")

def grid(open_hhmm, close_hhmm, dur, gap):
    o = dt.datetime.strptime(open_hhmm, "%H:%M"); c = dt.datetime.strptime(close_hhmm, "%H:%M"); out = []
    s = o
    while s + dt.timedelta(minutes=dur) <= c:
        out.append(s.strftime("%H:%M")); s += dt.timedelta(minutes=60 + gap)
    return out

if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525 - start deploy/customer-portal/tests/smtp_sink.py first.")
if not os.path.isdir(MAIL): raise SystemExit(f"SINK_MAIL_DIR {MAIL} does not exist")

# ---- setup ----------------------------------------------------------------------------------------------------
MR_TYPE = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='MEETING_ROOM'"))
DESK_TYPE = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='DESK'"))
CABIN_TYPE = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='CABIN'"))
GAP = int(one("SELECT ISNULL((SELECT TOP 1 TRY_CAST(SettingValue AS int) FROM MST_AppSetting WHERE SettingKey='Booking.MeetingRoomGapMinutes' AND IsDeleted=0), 10)"))
GRAN = int(one("SELECT TOP 1 SettingValue FROM MST_AppSetting WHERE SettingKey='Booking.SlotGranularityMinutes' AND IsDeleted=0"))
MAXMIN = int(one("SELECT TOP 1 SettingValue FROM MST_AppSetting WHERE SettingKey='Booking.MaxMinutes' AND IsDeleted=0"))
rooms = sql(f"SELECT w.WorkspaceId, w.LocationId, w.PricePerHour, w.WorkspaceName FROM MST_Workspace w WHERE w.WorkspaceTypeId={MR_TYPE} AND w.IsBookable=1 AND w.IsActive=1 AND w.Status=1 AND w.IsDeleted=0 ORDER BY w.LocationId, w.WorkspaceId")
LOC = int(rooms[0][1]); ROOMS = [int(r[0]) for r in rooms if int(r[1]) == LOC]
R1 = ROOMS[-1]; PRICE = float([r[2] for r in rooms if int(r[0]) == R1][0])
OPEN, CLOSE, DAYS = sql(f"SELECT CONVERT(char(5), WorkingHoursStart, 108), CONVERT(char(5), WorkingHoursEnd, 108), WorkingDays FROM MST_Location WHERE LocationId={LOC}")[0]
WD = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY = None
for k in range(20, 56):
    d = NOW_IST.date() + dt.timedelta(days=k + random.randint(0, 3))
    if WD[d.weekday()] not in DAYS.split(","): continue
    busy = one(f"SELECT (SELECT COUNT(*) FROM TRN_Booking WHERE WorkspaceId IN ({','.join(map(str, ROOMS))}) AND Status IN (1,2,3) AND IsDeleted=0 AND StartUtc < '{sql_utc(d, CLOSE)}' AND EndUtc > '{sql_utc(d, OPEN)}')"
              f" + (SELECT COUNT(*) FROM TRN_WorkspaceBlock WHERE WorkspaceId IN ({','.join(map(str, ROOMS))}) AND IsActive=1 AND IsDeleted=0 AND StartUtc < '{sql_utc(d, CLOSE)}' AND EndUtc > '{sql_utc(d, OPEN)}')")
    if int(busy) == 0: DAY = d; break
if not DAY: raise SystemExit("no free meeting-room day found in the next 8 weeks")
print(f"run {RUN}: location {LOC} rooms {ROOMS} (testing {R1}), {DAY} {OPEN}-{CLOSE}, gap {GAP}, granularity {GRAN}, max {MAXMIN}", flush=True)

# customer through the normal sign-up; the code comes from the sink
EMAIL = f"mrs-{RUN}@example.test"
PW = "Mr#" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(14)) + "9a"
before = set(glob.glob(os.path.join(MAIL, "*.eml")))
s, b = call("POST", "/auth/register", body={"fullName": f"MRS Test {RUN}", "email": EMAIL, "mobileNumber": "+9197" + RUN + str(random.randint(100, 999)),
            "password": PW, "confirmPassword": PW, "companyName": "MRS Test Co", "addressLine1": "1 Test Street", "addressLine2": "Test Area",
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
TOK = b["data"]["accessToken"]
CID = int(one(f"SELECT UserId FROM MST_User WHERE Email='{EMAIL}'"))
ADMIN = None
if ADMIN_EMAIL and ADMIN_PW:
    s, b = call("POST", "/auth/login", body={"email": ADMIN_EMAIL, "password": ADMIN_PW, "portal": "admin"})
    ADMIN = b["data"]["accessToken"] if s == 200 else None

HOLDS, BLOCKS = [], []
def slots(type_id, dur=None, day=None):
    p = {"locationId": LOC, "workspaceTypeId": type_id, "date": (day or DAY).isoformat()}
    if dur is not None: p["durationMinutes"] = dur
    s, b = call("GET", "/availability/slots", TOK, params=p)
    return s, (b.get("data") or [])
def quote(ws, hhmm, dur, day=None): return call("POST", "/bookings/quote", TOK, {"workspaceId": ws, "startUtc": utc_iso(day or DAY, hhmm), "durationMinutes": dur})
def hold(ws, hhmm, dur, tok=None, path="/bookings"):
    s, b = call("POST", path, tok or TOK, {"workspaceId": ws, "startUtc": utc_iso(DAY, hhmm), "durationMinutes": dur, "notes": f"MRS test {RUN}"})
    if ok2(s): HOLDS.append(b["data"]["bookingId"])
    return s, b
def block(ws, a, z):
    sql(f"INSERT TRN_WorkspaceBlock (WorkspaceId, LocationId, StartUtc, EndUtc, BlockReason, ReasonNotes, BlockedByUserId, CreatedDate, IsActive, IsDeleted) "
        f"VALUES ({ws}, {LOC}, '{sql_utc(DAY, a)}', '{sql_utc(DAY, z)}', 1, 'MRS test {RUN}', {CID}, SYSUTCDATETIME(), 1, 0)")
    bid = int(one(f"SELECT MAX(WorkspaceBlockId) FROM TRN_WorkspaceBlock WHERE ReasonNotes='MRS test {RUN}'")); BLOCKS.append(bid); return bid
def unblock(bid): sql(f"DELETE FROM TRN_WorkspaceBlock WHERE WorkspaceBlockId={bid}"); BLOCKS.remove(bid)
def ws_list(type_id, hhmm, dur):
    s, b = call("GET", "/availability/workspaces", TOK, params={"locationId": LOC, "workspaceTypeId": type_id, "startUtc": utc_iso(DAY, hhmm), "durationMinutes": dur, "includeBusy": "true"})
    return {w["workspaceId"]: w["isAvailable"] for w in (b.get("data") or [])}
def chk(ws, hhmm, dur):
    s, b = call("POST", "/availability/check", TOK, {"workspaceId": ws, "startUtc": utc_iso(DAY, hhmm), "endUtc": (parse_utc(utc_iso(DAY, hhmm)) + dt.timedelta(minutes=dur)).strftime("%Y-%m-%dT%H:%M:%SZ")})
    return (b.get("data") or {}).get("conflictReason") if s == 200 else f"HTTP {s}"
def ok2(s): return 200 <= s < 300
def msg(b): return (b or {}).get("message") or json.dumps(b)[:200]

try:
    # ---- 1 slots ---------------------------------------------------------------------------------------------
    s, sl = slots(MR_TYPE)
    exp = grid(OPEN, CLOSE, 60, GAP)
    check(f"1.1 Meeting Room slots: {exp[0]}, {exp[1]}, {exp[2]} ... {exp[-1]} ({len(exp)} starts, 1 hour)", s == 200 and [ist_hhmm(x["startUtc"]) for x in sl] == exp, [ist_hhmm(x["startUtc"]) for x in sl])
    check("1.2 each slot ends one hour after it starts, all free on a free day", all((parse_utc(x["endUtc"]) - parse_utc(x["startUtc"])).seconds == 3600 and x["isAvailable"] for x in sl), sl[:2])
    for dur in (120, 480):
        s, sl = slots(MR_TYPE, dur); exp = grid(OPEN, CLOSE, dur, GAP)
        check(f"1.3 durationMinutes={dur}: {len(exp)} starts, last {exp[-1]} (ends by {CLOSE})", [ist_hhmm(x["startUtc"]) for x in sl] == exp and all((parse_utc(x["endUtc"]) - parse_utc(x["startUtc"])).seconds // 60 == dur % 1440 for x in sl), [ist_hhmm(x["startUtc"]) for x in sl])
    s, sl = slots(MR_TYPE, 90)
    check("1.4 a duration that is not whole hours draws the 1-hour grid", [ist_hhmm(x["startUtc"]) for x in sl] == grid(OPEN, CLOSE, 60, GAP))
    for name, t in (("Desk", DESK_TYPE), ("Cabin", CABIN_TYPE)):
        s, a1 = slots(t); s2, a2 = slots(t, 120)
        starts = [ist_hhmm(x["startUtc"]) for x in a1]
        o = dt.datetime.strptime(OPEN, "%H:%M"); c = dt.datetime.strptime(CLOSE, "%H:%M")
        exp = [(o + dt.timedelta(minutes=GRAN * i)).strftime("%H:%M") for i in range(int((c - o).seconds / 60 // GRAN))]
        if not a1: skip(f"1.5 {name} slots unchanged", "no bookable workspace of this type"); continue
        check(f"1.5 {name} slots unchanged: {GRAN}-minute grid {exp[0]}..{exp[-1]}, each {GRAN} min", starts == exp and all((parse_utc(x["endUtc"]) - parse_utc(x["startUtc"])).seconds == GRAN * 60 for x in a1), starts[:5])
        check(f"1.6 {name}: durationMinutes is ignored", a1 == a2)
        s, b = call("GET", "/availability/monthly", TOK, params={"locationId": LOC, "workspaceTypeId": t, "startDate": DAY.isoformat(), "months": 1})
        check(f"1.7 {name}: monthly availability still answers (200, a list)", s == 200 and isinstance(b.get("data"), list), (s, msg(b)))

    # ---- 2 quote / hold rules -----------------------------------------------------------------------------------
    g = grid(OPEN, CLOSE, 60, GAP)
    s, b = quote(R1, g[1], 60)
    check(f"2.1 quote {g[1]} for 1 hour: 200, base = 1 x price per hour", s == 200 and abs(b["data"]["baseAmount"] - PRICE) < 0.01, msg(b))
    off = (dt.datetime.strptime(g[1], "%H:%M") - dt.timedelta(minutes=10)).strftime("%H:%M")
    s, b = quote(R1, off, 60)
    check(f"2.2 quote off the grid ({off}): 422 naming the start times", s == 422 and "every" in msg(b) and g[1] in msg(b), (s, msg(b)))
    for dur in (30, 90, 150):
        s, b = quote(R1, g[1], dur)
        check(f"2.3 quote {dur} min: 422 whole hours", s == 422 and "whole hour" in msg(b), (s, msg(b)))
    last8 = grid(OPEN, CLOSE, 480, GAP)[-1]
    s, b = quote(R1, last8, 480)
    check(f"2.4 8 hours from {last8} (ends by closing): 200", s == 200, msg(b))
    nxt = grid(OPEN, "23:59", 60, GAP)[len(grid(OPEN, CLOSE, 480, GAP))]
    s, b = quote(R1, nxt, 480)
    check(f"2.5 8 hours from {nxt} (past closing): 422", s == 422 and "working hours" in msg(b), (s, msg(b)))
    s, b = quote(R1, OPEN, MAXMIN + 60)
    check(f"2.6 more than the maximum ({MAXMIN + 60} min, e.g. a whole working day): 422", s == 422, (s, msg(b)))
    s, b = hold(R1, off, 60)
    check("2.7 hold off the grid: 422, nothing created", s == 422 and int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={CID}")) == 0, (s, msg(b)))
    s, b = hold(R1, g[1], 30)
    check("2.8 hold 30 minutes: 422", s == 422, (s, msg(b)))

    # ---- 3 the gap -------------------------------------------------------------------------------------------
    s, b = hold(R1, g[2], 60); hA = b.get("data", {}).get("bookingId")
    check(f"3.1 hold {g[2]}-{(dt.datetime.strptime(g[2], '%H:%M') + dt.timedelta(minutes=60)).strftime('%H:%M')}: 201 Pending", ok2(s) and b["data"]["status"] == 1, msg(b))
    s, b = hold(R1, g[3], 60); hB = b.get("data", {}).get("bookingId")
    check(f"3.2 next grid start {g[3]} (exactly {GAP} min after): 201", ok2(s), msg(b))
    s, b = hold(R1, g[1], 60); hC = b.get("data", {}).get("bookingId")
    check(f"3.3 previous grid start {g[1]} (ends {GAP} min before): 201", ok2(s), msg(b))
    # an off-grid neighbour (as old bookings are): hB made to end 5 minutes before the next grid start
    endB = (dt.datetime.strptime(g[4], "%H:%M") - dt.timedelta(minutes=5)).strftime("%H:%M")
    sql(f"UPDATE TRN_Booking SET EndUtc='{sql_utc(DAY, endB)}' WHERE BookingId={hB}")
    s, b = hold(R1, g[4], 60)
    check(f"3.4 a booking ending {endB} blocks a hold at {g[4]} (5 min gap): 409", s == 409, (s, msg(b)))
    wl = ws_list(MR_TYPE, g[4], 60)
    check(f"3.5 workspace list at {g[4]}: this room taken, the other room free", wl.get(R1) is False and all(wl.get(r) for r in ROOMS if r != R1), wl)
    check(f"3.6 availability check at {g[4]}: Booked", chk(R1, g[4], 60) == "Booked")
    s, b = quote(R1, g[4], 60)
    check("3.7 quote does not reserve (200) - the hold is where the gap is enforced", s == 200, msg(b))
    sql(f"UPDATE TRN_Booking SET EndUtc=DATEADD(minute, 60, StartUtc) WHERE BookingId={hB}")
    # a block just before a grid start, on every room: the start and the one before it go
    bA, bZ = (dt.datetime.strptime(g[7], "%H:%M") - dt.timedelta(minutes=5)).strftime("%H:%M"), (dt.datetime.strptime(g[7], "%H:%M") - dt.timedelta(minutes=2)).strftime("%H:%M")
    for r in ROOMS: block(r, bA, bZ)
    s, sl = slots(MR_TYPE); av = {ist_hhmm(x["startUtc"]): x["isAvailable"] for x in sl}
    check(f"3.8 blocks {bA}-{bZ} on every room: slot {g[7]} (block inside its gap before) and {g[6]} (block inside its gap after) taken, {g[5]} and {g[8]} free",
          av.get(g[7]) is False and av.get(g[6]) is False and av.get(g[5]) is True and av.get(g[8]) is True, av)
    s, b = hold(R1, g[7], 60)
    check(f"3.9 hold {g[7]} with a block ending {bZ}: 409", s == 409, (s, msg(b)))
    check(f"3.10 availability check {g[6]}: Blocked (block {bA} is inside the gap after it)", chk(R1, g[6], 60) == "Blocked")
    for bid in list(BLOCKS): unblock(bid)
    s, b = hold(R1, g[7], 60)
    check(f"3.11 block removed: hold {g[7]} 201", ok2(s), msg(b))
    s, sl = slots(MR_TYPE, 120); av = {ist_hhmm(x["startUtc"]): x["isAvailable"] for x in sl}
    if len(ROOMS) > 1:
        check("3.12 2-hour slots with one room partly held: still offered (the other room is free)", all(av.values()), av)
    # desks / cabins: no gap
    t_ok = None
    for t in (DESK_TYPE, CABIN_TYPE):
        w = ws_list(t, "10:00", 60)
        free = [k for k, v in w.items() if v and float(one(f"SELECT PricePerHour FROM MST_Workspace WHERE WorkspaceId={k}") or 0) > 0]
        if free: t_ok = (t, free[0]); break
    if t_ok:
        s1, b1 = hold(t_ok[1], "10:00", 30); s2, b2 = hold(t_ok[1], "10:30", 30)
        check(f"3.13 {'desk' if t_ok[0] == DESK_TYPE else 'cabin'} {t_ok[1]}: 10:00-10:30 and 10:30-11:00 back to back, both held (no gap outside meeting rooms)", ok2(s1) and ok2(s2), (s1, msg(b1), s2, msg(b2)))
    else:
        skip("3.13 desk/cabin back to back", "no free desk or cabin with an hourly price at 10:00")

    # ---- 4 confirm, extend, reschedule ---------------------------------------------------------------------------
    s, b = call("POST", "/payments/order", TOK, {"bookingId": hA})
    oid = (b.get("data") or {}).get("gatewayOrderId")
    s2, p = call("POST", "/payments/sandbox-complete", TOK, {"gatewayOrderId": oid}) if oid else (s, b)
    pd = p.get("data") or {}
    s3, c = call("POST", f"/bookings/{hA}/confirm", TOK, {"paymentMethod": "gateway", "gatewayOrderId": oid, "gatewayPaymentId": pd.get("gatewayPaymentId"), "gatewaySignature": pd.get("gatewaySignature")})
    check(f"4.1 the {g[2]} hold confirms (sandbox gateway) next to holds {GAP} min either side", s3 == 200 and one(f"SELECT Status FROM TRN_Booking WHERE BookingId={hA}") == "2", (s, s2, s3, msg(c)))
    s, b = call("POST", f"/bookings/{hA}/extend", TOK, {"additionalMinutes": 30, "paymentMethod": "wallet"})
    check("4.2 extend a meeting room by 30 min: 422 whole hours", s == 422 and "60" in msg(b), (s, msg(b)))
    s, b = call("POST", f"/bookings/{hA}/extend", TOK, {"additionalMinutes": 60, "paymentMethod": "wallet"})
    check(f"4.3 extend by 1 hour into the next booking ({g[3]}): 409", s == 409, (s, msg(b)))
    call("POST", f"/bookings/{hB}/cancel", TOK, {"reason": "MRS test"})
    endA = parse_utc(utc_iso(DAY, g[2])) + dt.timedelta(minutes=60)
    bA = (endA + dt.timedelta(minutes=65)).astimezone(IST).strftime("%H:%M"); bZ = (endA + dt.timedelta(minutes=80)).astimezone(IST).strftime("%H:%M")
    bid = block(R1, bA, bZ)
    s, b = call("POST", f"/bookings/{hA}/extend", TOK, {"additionalMinutes": 60, "paymentMethod": "wallet"})
    check(f"4.4 extend by 1 hour with a block from {bA} (5 min after the new end): 409", s == 409, (s, msg(b)))
    unblock(bid)
    s, b = call("POST", f"/bookings/{hA}/extend", TOK, {"additionalMinutes": 60, "paymentMethod": "wallet"})
    check("4.5 gap free: the extension passes the time rules (then needs wallet money: 422 on an empty wallet, or 200)", s == 200 or (s == 422 and "alance" in msg(b)), (s, msg(b)))
    s, b = call("PUT", f"/bookings/{hA}", TOK, {"newStartUtc": utc_iso(DAY, "13:00")})
    check("4.6 reschedule a meeting room to 13:00 (off the grid): 422", s == 422 and "every" in msg(b), (s, msg(b)))
    s, b = call("PUT", f"/bookings/{hA}", TOK, {"newStartUtc": utc_iso(DAY, g[9])})
    check(f"4.7 reschedule to {g[9]} (grid): 200", s == 200 and ist_hhmm(b["data"]["startUtc"]) == g[9], (s, msg(b)))

    # ---- 5 existing Dev meeting-room bookings (any start) ----------------------------------------------------------
    rows = sql(f"SELECT TOP 12 b.WorkspaceId, CONVERT(varchar(19), b.StartUtc, 126), CONVERT(varchar(19), b.EndUtc, 126), b.BookingNumber FROM TRN_Booking b JOIN MST_Workspace w ON w.WorkspaceId=b.WorkspaceId "
               f"WHERE w.WorkspaceTypeId={MR_TYPE} AND b.Status IN (2,3) AND b.IsDeleted=0 AND b.StartUtc > SYSUTCDATETIME() AND b.CustomerId<>{CID} ORDER BY b.StartUtc")
    bad = []
    for ws, a, z, num in rows:
        sa = parse_utc(a); ia = sa.astimezone(IST); lo = int(one(f"SELECT LocationId FROM MST_Workspace WHERE WorkspaceId={ws}"))
        oh = sql(f"SELECT CONVERT(char(5), WorkingHoursStart, 108) FROM MST_Location WHERE LocationId={lo}")[0][0]
        o = dt.datetime(ia.year, ia.month, ia.day, int(oh[:2]), int(oh[3:]), tzinfo=IST)
        k = max(0, int((ia - o).total_seconds() // 60 // (60 + GAP))); s0 = o + dt.timedelta(minutes=k * (60 + GAP))
        s, b = call("POST", "/availability/check", TOK, {"workspaceId": int(ws), "startUtc": s0.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "endUtc": (s0 + dt.timedelta(minutes=60)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        if (b.get("data") or {}).get("conflictReason") != "Booked": bad.append((num, ia.strftime("%d %b %H:%M"), s0.strftime("%H:%M")))
    if rows: check(f"5.1 {len(rows)} existing confirmed meeting-room bookings: each blocks the grid start it touches", not bad, bad)
    else: skip("5.1 existing bookings", "none in the future on Dev")

    # ---- 6 staff paths ---------------------------------------------------------------------------------------------
    if ADMIN:
        s, b = call("POST", f"/admin/on-behalf/{CID}/bookings", ADMIN, {"workspaceId": R1, "startUtc": utc_iso(DAY, off), "durationMinutes": 60, "notes": f"MRS test {RUN}"})
        check("6.1 admin New booking (on-behalf) off the grid: 422", s == 422, (s, msg(b)))
        s, b = call("POST", f"/admin/on-behalf/{CID}/bookings", ADMIN, {"workspaceId": R1, "startUtc": utc_iso(DAY, g[1]), "durationMinutes": 90, "notes": f"MRS test {RUN}"})
        check("6.2 admin New booking 1.5 hours: 422", s == 422, (s, msg(b)))
        bid = block(R1, (dt.datetime.strptime(g[10], "%H:%M") - dt.timedelta(minutes=6)).strftime("%H:%M"), (dt.datetime.strptime(g[10], "%H:%M") - dt.timedelta(minutes=3)).strftime("%H:%M"))
        s, b = call("POST", f"/admin/on-behalf/{CID}/bookings", ADMIN, {"workspaceId": R1, "startUtc": utc_iso(DAY, g[10]), "durationMinutes": 60, "notes": f"MRS test {RUN}"})
        check("6.3 admin New booking inside the gap of a block: 409", s == 409, (s, msg(b)))
        unblock(bid)
        s, b = call("POST", f"/admin/on-behalf/{CID}/bookings", ADMIN, {"workspaceId": R1, "startUtc": utc_iso(DAY, g[10]), "durationMinutes": 60, "notes": f"MRS test {RUN}"})
        if ok2(s): HOLDS.append(b["data"]["bookingId"])
        check("6.4 admin New booking on the grid: held", ok2(s), (s, msg(b)))
        s, b = call("POST", "/bookings/admin", ADMIN, {"customerId": CID, "workspaceId": R1, "startUtc": utc_iso(DAY, off), "durationMinutes": 60, "paymentMethod": "cash", "notes": f"MRS test {RUN}"})
        check("6.5 old POST /bookings/admin off the grid: 422 before any payment", s == 422, (s, msg(b)))
    else:
        skip("6 staff paths", "set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")
finally:
    for bid in list(BLOCKS): unblock(bid)
    for h in HOLDS:
        if one(f"SELECT Status FROM TRN_Booking WHERE BookingId={h}") in ("1", "2", "3"):
            call("POST", f"/bookings/{h}/cancel", TOK, {"reason": f"MRS test {RUN} clean-up"})
    left = one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={CID} AND Status IN (1,2,3)")
    print(f"clean-up: {len(HOLDS)} bookings cancelled ({left} still open), test blocks removed; customer {EMAIL} (id {CID}) kept", flush=True)

print(f"\n{sum(results)} / {len(results)} passed")
sys.exit(0 if all(results) else 1)
