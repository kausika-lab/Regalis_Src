"""API checks for "Who is coming" (visitors kit, 15 Dec 2026), against the LOCAL Dev stack. The acceptance tests of
the brief are numbered T1..T13 in the check names; T2 and T4 are browser behaviour and are also in ui_visitors_who.py.

  API  http://127.0.0.1:81  (local-dev\\api with the visitors kit DLLs), migration 20261215120000_VisitorsWhoIsComing
  Mail the API must send to a local SMTP sink on 127.0.0.1:2525; VIS_MAIL_DIR is the folder it writes .eml files to.

Creates customers vis-who-*@example.test (two in "VisWho Partners", one with pay later allowed and wallet credit),
meeting room bookings made the customer's way (hold -> names on the pending booking -> confirm by wallet or pay
later), one desk booking. Guests use mobiles 98<RUN><nnn> and names "VisWho ...". Time is moved with SQL for test
rows only (a booking's start, to reach the reminder window or "today"). Everything is removed at the end.
Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, VIS_MAIL_DIR.

usage: python -I e2e_visitors_who.py
"""
import datetime as dt, email, email.policy, glob, io, json, os, random, subprocess, sys, time, urllib.request, urllib.error, zipfile

API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|"]
MAIL = os.environ["VIS_MAIL_DIR"]
results = []
RUN = str(random.randint(10000, 99999))


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {str(detail)[:600]}" if detail and not ok else ""), flush=True)


def sql(q):
    out = subprocess.run(SQL + ["-b", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


CREDS, RENEWED = {}, {}


def _call(method, path, token=None, body=None, params=None, raw=False):
    url = API + path
    if params:
        url += "?" + "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items() if v is not None)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            content = r.read()
            if raw:
                return r.status, {"_bytes": content}
            return r.status, json.loads(content or b"{}")
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b or b"{}")
        except Exception:
            return e.code, {"_raw": b[:200]}


def call(method, path, token=None, body=None, params=None, raw=False):
    while token in RENEWED:
        token = RENEWED[token]
    for _ in range(10):
        s, b = _call(method, path, token, body, params, raw)
        if s == 401 and token in CREDS:
            RENEWED[token] = login(*CREDS[token])
            token = RENEWED[token]
            continue
        if s == 429:
            time.sleep(15)
            continue
        return s, b
    return s, b


def errs_of(b):
    return {e.get("field"): e.get("message") for e in ((b or {}).get("errors") or []) if isinstance(e, dict)}


def code_of(b):
    errs = (b or {}).get("errors") or []
    return errs[0].get("code") if errs and isinstance(errs[0], dict) else None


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


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
now = dt.datetime.now(dt.timezone.utc)
today = now.astimezone(IST).date()


def next_open(d):
    while d.weekday() == 6:
        d += dt.timedelta(days=1)
    return d


DAY1 = next_open(today + dt.timedelta(days=3))
DAY2 = next_open(DAY1 + dt.timedelta(days=1))


def at(day, hh, mm=0):
    return dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mob(n):
    return f"98{RUN}{n:03d}"


def gmail(n):
    return f"vis-who-g{n}-{RUN}@example.test"


def guest(n, name=None, company="Kestrel Pvt Ltd"):
    return {"kind": 2, "name": name or f"VisWho Guest {n}", "mobile": mob(n), "email": gmail(n), "company": company}


TEST_USERS = "Email LIKE 'vis-who-%@example.test'"
TEST_BOOKINGS = f"SELECT BookingId FROM TRN_Booking WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS})"
TEST_VISITS = f"(VisitorName LIKE 'VisWho%' OR BookingId IN ({TEST_BOOKINGS}) OR HostMemberId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}))"


def purge():
    sql(f"""DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitId FROM TRN_VisitorVisit WHERE {TEST_VISITS};
        DECLARE @p TABLE (id bigint); INSERT INTO @p SELECT DISTINCT VisitorId FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        INSERT INTO @p SELECT VisitorId FROM MST_Visitor WHERE FullName LIKE 'VisWho%' AND VisitorId NOT IN (SELECT id FROM @p);
        DELETE FROM TRN_VisitorEvent WHERE VisitId IN (SELECT id FROM @v) OR (VisitId IS NULL AND NewValue IN (SELECT MobileNumber FROM MST_VisitorDoNotAdmit WHERE Reason LIKE 'VisWho%'));
        DELETE FROM TRN_VisitorInvitation WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorVisit WHERE VisitId IN (SELECT id FROM @v);
        DELETE FROM TRN_VisitorContactHidden WHERE VisitorId IN (SELECT id FROM @p) OR MemberUserId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS});
        DELETE FROM MST_Visitor WHERE VisitorId IN (SELECT id FROM @p) AND NOT EXISTS (SELECT 1 FROM TRN_VisitorVisit x WHERE x.VisitorId = MST_Visitor.VisitorId);
        DELETE FROM TRN_BookingAttendee WHERE BookingId IN ({TEST_BOOKINGS});
        DELETE FROM TRN_BookingAttendeeStatus WHERE BookingId IN ({TEST_BOOKINGS});
        DELETE FROM MST_VisitorDoNotAdmit WHERE Reason LIKE 'VisWho%';
        DELETE FROM TRN_Notification WHERE ReferenceType IN ('VisitorVisit', 'VisitorAttendees') AND UserId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS});
        UPDATE TRN_Booking SET Status = 5, CancelledUtc = SYSUTCDATETIME(), CancellationReason = 'visitors who e2e cleanup' WHERE CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS}) AND Status IN (1, 2, 3);
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")


purge()
admin = login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])
s, b = call("GET", "/admin/visitors/settings", admin)
RULE_BEFORE = (b.get("data") or {}).get("values", {}).get("rooms.attendeesRequiredToPay")


def make_user(tag, name, company):
    pw = "VisWho#" + RUN + "x"
    role = one("SELECT RoleId FROM MST_Role WHERE RoleCode='CUSTOMER'")
    em = f"vis-who-{tag}{RUN}@example.test"
    s, b = call("POST", "/users", admin, {"fullName": name, "email": em, "mobileNumber": f"+9187{RUN}{random.randint(100, 999)}", "password": pw, "userType": 1,
                                          "roleIds": [int(role)], "companyName": company, "defaultLocationId": 2})
    if s not in (200, 201):
        raise SystemExit(f"create user {tag}: {s} {b}")
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', AddressLine2='Block A', City='Bengaluru', State='Karnataka',"
        f" Country='India', PostalCode='560098', Gender=1, PayLaterAllowed=1 WHERE UserId={uid}")
    return uid, em, pw


c1, c1_email, c1_pw = make_user("c1", "VisWho Meera Booker", "VisWho Partners")
c2, c2_email, c2_pw = make_user("c2", "VisWho Arjun Colleague", "VisWho Partners")
c3, c3_email, c3_pw = make_user("c3", "VisWho Tara Colleague", "VisWho Partners")
cust1 = login(c1_email, c1_pw, "customer")

MR = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='MEETING_ROOM'"))
DESK = int(one("SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='DESK'"))
SLOTS = ["10:20", "11:30", "12:40", "13:50", "15:00", "16:10"]
holds = []


def free_rooms(start):
    s, b = call("GET", "/availability/workspaces", admin, params={"locationId": 2, "workspaceTypeId": MR, "startUtc": start, "durationMinutes": 60, "includeBusy": "true"})
    return [w for w in (b.get("data") or []) if w.get("isAvailable") is not False]


def hold_room(day, want_capacity=None, min_capacity=4, skip=()):
    """The customer's own hold (Pending), as the wizard makes it at payment."""
    for slot in SLOTS:
        hh, mm = map(int, slot.split(":"))
        start = at(day, hh, mm)
        if dt.datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc) < now + dt.timedelta(minutes=20):
            continue
        rooms = [w for w in free_rooms(start) if (w.get("capacity") or 0) >= min_capacity and w["workspaceId"] not in skip]
        if want_capacity:
            rooms = [w for w in rooms if w.get("capacity") == want_capacity] or rooms
        for w in sorted(rooms, key=lambda w: (w.get("capacity") != want_capacity, w.get("capacity") or 0)):
            s, b = call("POST", "/bookings", cust1, {"workspaceId": w["workspaceId"], "startUtc": start, "durationMinutes": 60})
            if s in (200, 201):
                bid = b["data"]["bookingId"]
                holds.append(bid)
                return bid, w, start
    return None, None, None


def save_list(bid, rows, unknown=False, channel="whatsapp", email_too=True):
    return call("PUT", f"/portal/bookings/{bid}/attendees", cust1, {"attendees": rows, "channel": channel, "emailToo": email_too, "unknown": unknown})


def visits_of(bid, extra=""):
    return sql(f"SELECT VisitId, VisitorName, State, VisitorMobile FROM TRN_VisitorVisit WHERE BookingId={bid} {extra} ORDER BY VisitId")


# ---- the step: setup and checks (nothing saved) -----------------------------------------------------------
s, b = call("GET", "/portal/visitors/attendee-setup", cust1)
st = b.get("data") or {}
check("setup: rule is soft by default, colleagues from the same company offered", s == 200 and st.get("requiredToPay") == (RULE_BEFORE or "soft")
      and {c2, c3} <= {m["userId"] for m in st.get("members", [])} and st.get("bookerName") == "VisWho Meera Booker", (s, b))

s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [{"kind": 2, "name": "VisWho No Email", "mobile": mob(1)}], "unknown": False})
check("T13 a guest row with no email cannot be saved (check: email required)", s == 400 and "attendees[0].email" in errs_of(b), (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [guest(1), {**guest(2), "mobile": mob(1)}], "unknown": False})
check("duplicate mobile: second row refused 'That number is already on this list.'", s == 400 and errs_of(b).get("attendees[1].mobile") == "That number is already on this list.", (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [guest(1), {**guest(2), "email": gmail(1).upper()}], "unknown": False})
check("duplicate email: second row refused 'That email is already on this list.'", s == 400 and errs_of(b).get("attendees[1].email") == "That email is already on this list.", (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [{**guest(1), "name": "V"}, {**guest(2), "mobile": "12345"}, {**guest(3), "email": "not-an-email"}], "unknown": False})
e = errs_of(b)
check("validation: name 2+ characters, 10-digit Indian mobile, email format - all rows reported at once",
      s == 400 and {"attendees[0].name", "attendees[1].mobile", "attendees[2].email"} <= set(e), (s, b))
s, b = call("POST", "/admin/visitors/blocklist", admin, {"mobile": mob(66), "reason": "VisWho banned"})
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [guest(1), guest(66)], "unknown": False})
e = errs_of(b)
check("do-not-admit guest: that row only, 'This guest cannot be added. Please call the front desk.'",
      s == 400 and e == {"attendees[1].mobile": "This guest cannot be added. Please call the front desk."}, (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [{**guest(1), "mobile": "+91 " + mob(1)[:5] + " " + mob(1)[5:]}], "unknown": False, "workspaceId": None})
check("a formatted mobile (+91, spaces) is accepted", s == 200 and b["data"]["named"] == 2, (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [], "unknown": False})
check("soft gate: nobody beyond the booker and no tick -> refused", s == 400 and "attendees" in errs_of(b), (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [], "unknown": True})
check("soft gate: 'I don't know everyone yet' lets them continue", s == 200, (s, b))
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [{"kind": 1, "memberUserId": c2}], "unknown": False})
check("a colleague counts as a person named beyond the booker", s == 200 and b["data"]["named"] == 2, (s, b))
call("PUT", "/admin/visitors/settings", admin, {"values": {"rooms.attendeesRequiredToPay": "hard"}})
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [{"kind": 3}], "unknown": True})
check("hard: the tick is not enough, one named person is required", s == 400 and "attendees" in errs_of(b), (s, b))
call("PUT", "/admin/visitors/settings", admin, {"values": {"rooms.attendeesRequiredToPay": "off"}})
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": [], "unknown": False})
check("off: the step can be skipped", s == 200, (s, b))
s, b = call("PUT", "/admin/visitors/settings", admin, {"values": {"rooms.attendeesRequiredToPay": "sometimes"}})
check("setting accepts only off / soft / hard", s == 400 and "rooms.attendeesRequiredToPay" in errs_of(b), (s, b))
call("PUT", "/admin/visitors/settings", admin, {"values": {"rooms.attendeesRequiredToPay": "soft"}})

# ---- T2: names typed, payment never made -> nothing exists ---------------------------------------------------
bA, roomA, startA = hold_room(DAY1)
check("set-up: the customer holds a meeting room (Pending)", bA is not None)
s, b = save_list(bA, [guest(11), guest(12), guest(13)])
check("names saved on the PENDING booking (the wizard does this at payment)", s == 200 and b["data"]["named"] == 4 and not b["data"]["confirmed"], (s, b))
check("T2 three guests typed, payment never made: no visitor record exists", visits_of(bA) == [], visits_of(bA))
check("T2 ... and nobody was told anything (no invitation email)", not any(mails_to(gmail(n)) for n in (11, 12, 13)))
s, b = call("GET", "/admin/visitors/today", admin)
check("T2 ... and nothing about them on the reception screen", s == 200 and not any("VisWho Guest 1" in r["name"] for r in b["data"]["expected"]), s)
s, b = call("GET", "/portal/visitors/attendee-prompt", cust1)
check("no 'who is coming' prompt for a booking that already has its names", s == 200 and not b.get("data"), b)

# ---- T3: failed wallet payment, then retry ------------------------------------------------------------------
s, b = call("POST", f"/bookings/{bA}/confirm", cust1, {"paymentMethod": "wallet"})
check("set-up: wallet payment fails (empty wallet)", s >= 400, (s, b))
check("T3 failed wallet payment: still no visitor record", visits_of(bA) == [])
s, b = call("GET", f"/portal/bookings/{bA}/attendees", cust1)
check("T3 the names are still on the pending booking", s == 200 and [a["name"] for a in b["data"]["attendees"][1:]] == ["VisWho Guest 11", "VisWho Guest 12", "VisWho Guest 13"], b.get("data"))
s, b = call("GET", "/portal/visitors/attendee-setup", cust1, params={"workspaceId": roomA["workspaceId"], "startUtc": startA})
check("T3 a retry of the same room and time gets the names back (no retyping)", s == 200 and b["data"]["draftBookingId"] == bA and [d["name"] for d in b["data"]["draft"]] == ["VisWho Guest 11", "VisWho Guest 12", "VisWho Guest 13"], b.get("data"))
s, b = call("GET", f"/bookings/{bA}", cust1)
total_A = (b.get("data") or {}).get("totalAmount", 0)
s, b = call("POST", f"/wallet/{c1}/adjust", admin, {"direction": "credit", "amount": float(total_A) + 100, "reason": "VisWho e2e"})
t_wallet = time.time()
s, b = call("POST", f"/bookings/{bA}/confirm", cust1, {"paymentMethod": "wallet"})
check("retry by wallet: confirmed", s == 200 and b["data"]["booking"]["status"] == 2, (s, b))
vA = visits_of(bA)
check("wallet: one Expected visit per guest, created at confirmation", len(vA) == 3 and all(v[2] == "1" for v in vA), vA)
check("wallet: one invitation email per guest", wait(lambda: all(len(mails_to(gmail(n), t_wallet)) == 1 for n in (11, 12, 13)), 40), [len(mails_to(gmail(n), t_wallet)) for n in (11, 12, 13)])

# ---- T1 / T5 / T6 / T7 / T8: pay later at the front desk, a group of four on the day ---------------------------
bP, roomP, startP = hold_room(today, min_capacity=6, skip=())
moved = False
if bP is None:  # no meeting room slot left today: book another day and move the test booking's start to today
    bP, roomP, startP = hold_room(DAY2, min_capacity=6)
    moved = True
check("set-up: a second hold (for the day view)", bP is not None)
t_typed = dt.datetime.now(dt.timezone.utc)
rows_P = [{"kind": 1, "memberUserId": c2}, {"kind": 1, "memberUserId": c3}, guest(21, "VisWho Asha Rao"), guest(22, "VisWho Bilal Khan"), guest(23, "VisWho Chitra Iyer"), guest(24, "VisWho Dev Menon"), {"kind": 3}]
s, b = save_list(bP, rows_P, unknown=True)
check("list saved on the hold: 2 colleagues, 4 guests, 1 'name to follow'", s == 200 and b["data"]["named"] == 7 and b["data"]["listed"] == 8 and not b["data"]["complete"]
      and b["data"]["attendees"][-1]["name"] == "Guest 8 — name to follow", (s, b))
time.sleep(1.5)
t_pay = time.time()
s, b = call("POST", f"/bookings/{bP}/confirm", cust1, {"paymentMethod": "paylater"})
check("pay later at the front desk: booking confirmed, nothing paid", s == 200 and b["data"]["booking"]["status"] == 2 and float(b["data"]["booking"]["amountPaid"]) == 0, (s, b))
vP = visits_of(bP)
check("T1 pay later creates the visitor records, exactly as the wallet did", len(vP) == 4 and all(v[2] == "1" for v in vP), vP)
check("T1 pay later sends the invitations, exactly as the wallet did (one email each)", wait(lambda: all(len(mails_to(gmail(n), t_pay)) == 1 for n in (21, 22, 23, 24)), 40),
      [len(mails_to(gmail(n), t_pay)) for n in (21, 22, 23, 24)])
inv = sql(f"SELECT v.VisitId, (SELECT COUNT(*) FROM TRN_VisitorInvitation i WHERE i.VisitId = v.VisitId) FROM TRN_VisitorVisit v WHERE v.BookingId IN ({bA}, {bP})")
check("T5 each named guest: exactly one Expected record and exactly one invitation", len(inv) == 7 and all(r[1] == "1" for r in inv), inv)
members_rows = one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE VisitorName IN ('VisWho Arjun Colleague', 'VisWho Tara Colleague') OR HostMemberId IN ({c2}, {c3})")
check("T5 members on the list have no visitor record", members_rows == "0", members_rows)
check("T5 members on the list got no invitation", not mails_to(c2_email, t_pay) and not mails_to(c3_email, t_pay))
check("the booking is flagged incomplete while a name is to follow", one(f"SELECT CAST(IsComplete AS int) FROM TRN_BookingAttendeeStatus WHERE BookingId={bP}") == "0")
check("the member is told in the app that the guests were invited", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceType='VisitorAttendees' AND ReferenceId={bP}") == "1")
s, b = call("GET", f"/portal/bookings/{bP}/attendees", cust1)
check("guests now have pass numbers and a WhatsApp link for the member", s == 200 and all(a["code"] and (a["whatsAppUrl"] or "").startswith("https://wa.me/91") for a in b["data"]["attendees"] if a["kind"] == 2), b.get("data"))

if moved:
    sql(f"UPDATE TRN_VisitorVisit SET VisitDate = '{today.isoformat()}' WHERE BookingId = {bP}")
s, b = call("GET", "/admin/visitors/today", admin)
d = b.get("data") or {}
mine = [r for r in d.get("expected", []) if r.get("bookingId") == bP]
grp = [g for g in (d.get("bookings") or []) if g["bookingId"] == bP]
check("T6 all four guests under 'Expected today'", len(mine) == 4, [r["name"] for r in mine])
check("T6 grouped by booking, room name first and who booked it",
      grp and grp[0]["roomName"] == roomP["workspaceName"] and grp[0]["bookedBy"] == "VisWho Meera Booker"
      and all(r["hostName"] == "Meeting room — " + roomP["workspaceName"] and r["hostWhere"] == "Booked by VisWho Meera Booker" for r in mine), (grp, mine[:1]))
check("T6 expected = the booking start, registered by 'Attendee list'", all(r["expectedUtc"].startswith(startP[:16]) or moved for r in mine) and all(r["registeredByLabel"] == "Attendee list" and r["viaLabel"] == "Attendee list" for r in mine), mine[:1])
check("incomplete list warned on the group: '7 of 8 named'", grp and grp[0]["namedNote"] == "7 of 8 named", grp)
check("members shown only as context: '+2 members from VisWho Partners'", grp and grp[0]["membersNote"] == "+2 members from VisWho Partners", grp)
check("T8 the pay-later booking's group is marked Unpaid", grp and grp[0]["unpaid"] is True, grp)
first = next((r for r in mine if r["name"] == "VisWho Asha Rao"), None)
s, b = call("POST", f"/admin/visitors/{first['id'] if first else 0}/checkin", admin)
check("check in one guest", s == 200 and b["data"]["state"] == 3, (s, b))
s, b = call("GET", "/admin/visitors/today", admin)
d = b.get("data") or {}
check("T7 that guest moved to 'In the building'", any(r["id"] == (first or {}).get("id") for r in d.get("inside", [])))
check("T7 the other three stay Expected", sorted(r["name"] for r in d.get("expected", []) if r.get("bookingId") == bP) == ["VisWho Bilal Khan", "VisWho Chitra Iyer", "VisWho Dev Menon"],
      [r["name"] for r in d.get("expected", []) if r.get("bookingId") == bP])

# ---- the visitor record ------------------------------------------------------------------------------------
bilal = next((r for r in d.get("expected", []) if r["name"] == "VisWho Bilal Khan"), {})
s, b = call("GET", f"/admin/visitors/{bilal.get('id', 0)}", admin)
rec = b.get("data") or {}
bk = rec.get("booking") or {}
check("record: the booking it belongs to (number, room, time, who booked it, unpaid)", s == 200 and bk.get("bookingId") == bP and bk.get("roomName") == roomP["workspaceName"]
      and bk.get("bookedBy") == "VisWho Meera Booker" and bk.get("bookingNumber") and bk.get("unpaid") is True, bk)
tl = rec.get("timeline") or []
first_at = dt.datetime.fromisoformat(tl[0]["atUtc"].replace("Z", "+00:00")) if tl else None
if first_at and first_at.tzinfo is None:
    first_at = first_at.replace(tzinfo=dt.timezone.utc)
check("record: first event 'Added to the attendee list by VisWho Meera Booker', at the time the name was typed",
      tl and tl[0]["label"] == "Added to the attendee list by VisWho Meera Booker" and first_at and abs((first_at - t_typed).total_seconds()) < 5, tl[:2])

# ---- T9: the log filter and the export ---------------------------------------------------------------------
frm, to = (today - dt.timedelta(days=1)).isoformat(), DAY2.isoformat()
s, b = call("GET", "/admin/visitors/log", admin, params={"from": frm, "to": to, "via": 3, "search": "VisWho", "pageSize": 200})
rows = (b.get("data") or {}).get("rows", [])
check("T9 log filtered by 'Attendee list': only attendee-list guests, all of ours", s == 200 and rows and all(r["via"] == 3 for r in rows)
      and {"VisWho Asha Rao", "VisWho Bilal Khan", "VisWho Guest 11"} <= {r["name"] for r in rows}, [(r["name"], r["via"]) for r in rows][:10])
s, b = call("GET", "/admin/visitors/log", admin, params={"from": frm, "to": to, "via": 1, "search": "VisWho", "pageSize": 200})
check("T9 ... and another 'how registered' value does not return them", s == 200 and not any(r["name"].startswith("VisWho") for r in b["data"]["rows"]), s)
s, b = call("GET", "/admin/visitors/log/export", admin, params={"from": frm, "to": to, "via": 3, "search": "VisWho"}, raw=True)
xml = ""
if s == 200:
    z = zipfile.ZipFile(io.BytesIO(b["_bytes"]))
    xml = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
bnum = one(f"SELECT BookingNumber FROM TRN_Booking WHERE BookingId={bP}")
check("export: 'Booking' and 'Meeting room' columns with the booking reference and room name", s == 200 and "Booking" in xml and "Meeting room" in xml and bnum in xml and roomP["workspaceName"] in xml, s)

# ---- T10: edit later - remove one, add one; only the new one is invited ------------------------------------
t_edit = time.time()
s, b = call("GET", f"/portal/bookings/{bP}/attendees", cust1)
keep = [{"kind": a["kind"], "memberUserId": a["memberUserId"], "name": a["name"], "mobile": a["mobile"], "company": a["company"], "email": a["email"]}
        for a in b["data"]["attendees"][1:] if a["kind"] != 3 and a["name"] != "VisWho Dev Menon"]
s, b = save_list(bP, keep + [guest(25, "VisWho Esha Nair"), {"kind": 3}])
check("edit screen: Dev removed, Esha added", s == 200 and "VisWho Esha Nair" in [a["name"] for a in b["data"]["attendees"]] and "VisWho Dev Menon" not in [a["name"] for a in b["data"]["attendees"]], (s, b))
s, b = call("GET", "/admin/visitors/today", admin)
names = [r["name"] for r in b["data"]["expected"] if r.get("bookingId") == bP]
if moved:
    sql(f"UPDATE TRN_VisitorVisit SET VisitDate = '{today.isoformat()}' WHERE BookingId = {bP}")
    s, b = call("GET", "/admin/visitors/today", admin)
    names = [r["name"] for r in b["data"]["expected"] if r.get("bookingId") == bP]
check("T10 the removed guest disappears from the reception screen at once", "VisWho Dev Menon" not in names, names)
check("added guest appears on the reception screen at once", "VisWho Esha Nair" in names, names)
check("only the newly added guest is invited; nobody is messaged twice", wait(lambda: len(mails_to(gmail(25), t_edit)) == 1, 30)
      and all(len(mails_to(gmail(n), t_edit)) == 0 for n in (21, 22, 23, 24)), [len(mails_to(gmail(n), t_edit)) for n in (21, 22, 23, 24, 25)])
check("the removed guest's visit is cancelled and kept, with no message", one(f"SELECT State FROM TRN_VisitorVisit WHERE BookingId={bP} AND VisitorName='VisWho Dev Menon'") == "7")
s, b = save_list(bP, [{"kind": 2, "name": "VisWho No Mail Edit", "mobile": mob(26)}] + keep)
check("T13 the edit screen refuses a guest row with no email", s == 400 and any(k.endswith(".email") for k in errs_of(b)), (s, b))

# ---- T11: nine people for an eight-seat room -------------------------------------------------------------
bB, roomB, startB = hold_room(DAY2, want_capacity=8, min_capacity=2, skip=())
seats = (roomB or {}).get("capacity") or 0
rows_B = [guest(30 + i) for i in range(seats)]  # the booker + seats guests = seats + 1 people
s, b = call("POST", "/portal/visitors/attendees/check", cust1, {"attendees": rows_B, "unknown": False, "workspaceId": (roomB or {}).get("workspaceId")})
check(f"T11 {seats + 1} people named for the {seats}-seat {(roomB or {}).get('workspaceName')}: a warning", s == 200 and b["data"]["named"] == seats + 1 and b["data"]["seats"] == seats and b["data"]["warning"], (s, b))
s, b = save_list(bB, rows_B)
check("T11 ... and the list still saves", s == 200 and b["data"]["named"] == seats + 1 and b["data"]["warning"], (s, b))
s, q = call("POST", "/bookings/quote", cust1, {"workspaceId": roomB["workspaceId"], "startUtc": startB, "durationMinutes": 60}) if roomB else (0, {})
s2, bb = call("GET", f"/bookings/{bB}", cust1)
check("the headcount changes no price: the held booking costs what the plain quote says", bB and float(bb["data"]["totalAmount"]) == float((q.get("data") or {}).get("totalAmount", -1))
      and float(bb["data"]["baseAmount"]) == float((q.get("data") or {}).get("baseAmount", -1)), (q.get("data"), bb.get("data", {}).get("totalAmount")))
call("POST", f"/bookings/{bB}/cancel", cust1, {"reason": "VisWho e2e"})
check("a hold given up: still no visitor record", visits_of(bB) == [])

# ---- T12: reminders only while names are to follow ---------------------------------------------------------
# bA (wallet) has every row named; bP has one 'name to follow'. Move both starts to 90 minutes from now (test rows only).
sql(f"""UPDATE TRN_Booking SET StartUtc = DATEADD(minute, CASE WHEN BookingId = {bA} THEN 90 ELSE 91 END, SYSUTCDATETIME()),
        EndUtc = DATEADD(minute, 150, SYSUTCDATETIME()), CreatedDate = DATEADD(hour, -3, SYSUTCDATETIME()) WHERE BookingId IN ({bA}, {bP});
        UPDATE TRN_BookingAttendeeStatus SET EveReminderUtc = NULL, LateReminderUtc = NULL WHERE BookingId IN ({bA}, {bP});""")
got = wait(lambda: one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceType='VisitorAttendees' AND ReferenceId={bP} AND Title='Your attendee list is incomplete'") == "1", 90)
check("a list with a 'name to follow' row gets the two-hours-ahead reminder", got)
check("T12 a list with every row named produces no reminder at all",
      one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={c1} AND ReferenceId={bA} AND Title='Your attendee list is incomplete'") == "0"
      and one(f"SELECT LateReminderUtc FROM TRN_BookingAttendeeStatus WHERE BookingId={bA}") in (None, "NULL"))

# ---- cancelled / released bookings ---------------------------------------------------------------------------
t_cancel = time.time()
s, b = call("POST", f"/bookings/{bA}/cancel", cust1, {"reason": "VisWho e2e: plans changed"})
check("set-up: the wallet booking is cancelled", s == 200, (s, b))
check("booking cancelled: its guests' visits are cancelled", wait(lambda: all(v[2] == "7" for v in visits_of(bA)), 20), visits_of(bA))
check("... and the guests are not messaged about it", all(len(mails_to(gmail(n), t_cancel)) == 0 for n in (11, 12, 13)))
sql(f"UPDATE TRN_Booking SET Status = 5, CancellationReason = 'VisWho e2e: released' WHERE BookingId = {bP}")
check("a booking released outside the booking screens (worker safety net): visits cancelled", wait(lambda: not visits_of(bP, "AND State = 1"), 90), visits_of(bP, "AND State = 1"))
check("a booking is never cancelled for an incomplete list (only by the test above)", one(f"SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId={c1} AND CancellationReason LIKE '%list%'") == "0")

# ---- other workspace types unchanged ---------------------------------------------------------------------
s, b = call("GET", "/availability/workspaces", admin, params={"locationId": 2, "workspaceTypeId": DESK, "startUtc": at(DAY1, 9), "durationMinutes": 60})
desks = [w for w in (b.get("data") or []) if w.get("isAvailable") is not False]
if desks:
    s, b = call("POST", "/bookings", cust1, {"workspaceId": desks[0]["workspaceId"], "startUtc": at(DAY1, 9), "durationMinutes": 60})
    dk = (b.get("data") or {}).get("bookingId")
    holds.append(dk)
    s, b = save_list(dk, [guest(40)])
    check("a desk booking has no attendee list (422), unchanged", s == 422 and code_of(b) == "VISITOR_NOT_MEETING", (s, b))
    s, b = call("POST", f"/bookings/{dk}/confirm", cust1, {"paymentMethod": "paylater"})
    check("a desk booking confirms as before and creates no visitor record", s == 200 and visits_of(dk) == [], (s, visits_of(dk)))
    call("POST", f"/bookings/{dk}/cancel", cust1, {"reason": "VisWho e2e"})
else:
    check("a desk booking (no desk free on the test day)", False)

# ---- clean-up -------------------------------------------------------------------------------------------
call("PUT", "/admin/visitors/settings", admin, {"values": {"rooms.attendeesRequiredToPay": RULE_BEFORE or "soft"}})
if os.environ.get("VIS_KEEP") != "1":
    purge()
    left = one(f"SELECT COUNT(*) FROM TRN_VisitorVisit WHERE {TEST_VISITS}")
    check("clean-up: no visitor rows of the run left", left == "0", left)

passed = sum(1 for _, ok in results if ok)
print(f"\n{passed}/{len(results)} passed")
sys.exit(0 if passed == len(results) else 1)
