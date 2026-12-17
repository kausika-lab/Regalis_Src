"""daily-booking-report kit, availability details (17 Dec 2026): API checks of
GET /api/reports/daily-bookings/availability?date=&category=&from=&to=&locationId=   LOCAL stack only.

REGALIS_API (default http://127.0.0.1:81) must run the kit. An SMTP sink must answer on 127.0.0.1:2525 (nothing
here sends mail, but the stack is never pointed at real mail while tests write bookings).

1. Access and validation: no token 401; customer 403; SALES (no REPORT.VIEW) 403; ADMIN 200; bad date, bad
   category, bad time, From not before To -> 400 on the right field.
2. Fixtures on a far-future open IST day A (location 2, 08:00-21:00), straight into RegalisWorkSpace_Dev as in
   dbr_fixtures.py and removed at the end:
   monthly dedicated-desk booking (whole day, Booked), a 2-hour hot-desk booking (Partly, exact free ranges), a
   calendar block (Blocked), a live pending hold (Payment pending) next to a stale one (left out), a booking by a
   staff account (internal) and one by a deleted customer account (both still occupy), a cancelled and a
   soft-deleted booking (left out), a booking ending exactly at IST midnight (left out) and one running past
   closing (clipped), meeting-room bookings with the changeover gap, a cabin booking, Virtual Office terms
   (active, internal, awaiting payment) and a day pass.
3. Status per resource, free ranges, busy entries (who, kind, time, booking link id, notes), summary counts,
   the From / To window, a Sunday (location closed).
4. Same answer as /book: for each workspace and each whole hour of the opening hours, the customer hourly
   availability (GET /api/availability/workspaces) says free exactly when the hour lies inside a free range -
   on day A for desks, cabins and meeting rooms, and on real Dev days. The monthly picker
   (GET /api/availability/monthly) for 17 Dec 2026 + 1 month lists as Booked exactly the hot desks (never sold by
   the month) plus the desks that are busy on some day of that term in this view.
5. The tile counts are unchanged: GET /api/reports/daily-bookings for day A equals the plain-SQL count."""
import os, random, sys
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
from dbr_fixtures import sql_counts
sys.stdout.reconfigure(encoding="utf-8")

IST = timezone(timedelta(hours=5, minutes=30))
RUN = str(random.randint(1000, 9999))
LOC = 2
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def utc(d, hhmm):
    hh, mm = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def signin(email, pw, portal="admin"):
    s, b = api("POST", "/auth/login", {"email": email, "password": pw, "portal": portal})
    assert s == 200, (s, b)
    return b["data"]["accessToken"]


def avail(tok, day, category, **p):
    qs = "&".join([f"date={day}", f"category={category}"] + [f"{k}={v}" for k, v in p.items() if v is not None])
    return api("GET", "/reports/daily-bookings/availability?" + qs, token=tok)


def get(tok, day, category, **p):
    s, b = avail(tok, day, category, **p)
    assert s == 200, (s, b)
    return b["data"]


def by_code(d):
    return {r["code"]: r for r in d["resources"]}


def ranges(r):
    return [(x["from"], x["to"]) for x in r["freeRanges"]]


def mins(hm):
    h, m = map(int, hm.split(":"))
    return h * 60 + m


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
prefix, note = f"QA-DBA-{RUN}-", f"QA daily-booking-availability {RUN}"
blocks = []
print(f"run {RUN}", flush=True)
try:
    TOK, _, _, ADMIN_ID = admin_signin(staff)
    CUST_ID, CUST_EMAIL, CUST_PW = staff.make("acust", "CUSTOMER", f"QA DBA Customer {RUN}", user_type=1)
    GONE_ID, _, _ = staff.make("agone", "CUSTOMER", f"QA DBA Gone {RUN}", user_type=1)
    STAFF_ID, _, _ = staff.make("astaff", "SUPPORT", f"QA DBA Staff {RUN}")
    _, SALES_EMAIL, SALES_PW = staff.make("asales", "SALES", f"QA DBA Sales {RUN}")

    # ---- 1. access and validation ----
    today = datetime.now(IST).date().isoformat()
    s, _ = api("GET", f"/reports/daily-bookings/availability?date={today}&category=desk")
    check("1a no token -> 401", s == 401, s)
    s, _ = avail(signin(CUST_EMAIL, CUST_PW, "customer"), today, "desk")
    check("1b customer -> 403", s == 403, s)
    s, _ = avail(signin(SALES_EMAIL, SALES_PW), today, "desk")
    check("1c SALES (no REPORT.VIEW) -> 403", s == 403, s)
    s, b = avail(TOK, today, "desk")
    check("1d ADMIN -> 200", s == 200 and b["data"]["category"] == "desk", s)
    for label, day, cat, extra, field in [("bad date", "2026-02-30", "desk", {}, "date"), ("year 1999", "1999-12-31", "desk", {}, "date"),
                                         ("bad category", today, "lounge", {}, "category"), ("bad from", today, "desk", {"from": "9am"}, "from"),
                                         ("From after To", today, "desk", {"from": "14:00", "to": "10:00"}, "to"),
                                         ("From equal To", today, "desk", {"from": "10:00", "to": "10:00"}, "to")]:
        s, b = avail(TOK, day, cat, **extra)
        fields = [e.get("field") for e in (b or {}).get("errors") or []]
        check(f"1e {label} -> 400 on '{field}'", s == 400 and field in fields, (s, b))
    s, b = avail(TOK, today, "MEETINGROOM")
    check("1f category is not case-sensitive (MEETINGROOM -> meetingRoom)", s == 200 and b["data"]["category"] == "meetingRoom", (s, b))

    # ---- 2. fixtures on day A ----
    A = date(2097, 1, 1) + timedelta(days=int(RUN) % 300)
    while A.weekday() in (6, 0): A += timedelta(days=1)     # location 2 opens MON-SAT; A and A-1 both open
    SUN = A + timedelta(days=(6 - A.weekday()))
    nxt, prv = A + timedelta(days=1), A - timedelta(days=1)
    print(f"day A {A} ({A.strftime('%a')}), Sunday {SUN}", flush=True)
    ws = {r[0]: int(r[1]) for r in sql("SELECT WorkspaceCode, WorkspaceId FROM MST_Workspace WHERE LocationId=2 AND IsActive=1 AND IsDeleted=0")}
    wname = {int(r[0]): r[1] for r in sql("SELECT WorkspaceId, WorkspaceName FROM MST_Workspace")}
    wcode = {v: k for k, v in ws.items()}
    types = {int(r[0]): int(r[1]) for r in sql("SELECT WorkspaceId, WorkspaceTypeId FROM MST_Workspace")}
    plans = {r[0]: int(r[1]) for r in sql("SELECT PlanCode, PassPlanId FROM MST_PassPlan")}
    hot = sorted([i for i, n in wname.items() if n.startswith("Hot Desk") and i in wcode])
    ded = sorted([i for i, n in wname.items() if n.startswith("Dedicated Desk") and i in wcode])
    cab = sorted([i for i, n in wname.items() if n.startswith("Private Cabin") and i in wcode])
    mrs = sorted([i for i, n in wname.items() if types.get(i) == 3 and i in wcode])
    assert len(hot) >= 5 and len(ded) >= 4 and len(cab) >= 3 and len(mrs) >= 2, (hot, ded, cab, mrs)
    HD1, HD2, HD3, HD4, HD5 = hot[:5]
    DD1, DD2, DD3, DD4 = ded[:4]
    CB1, CB2 = cab[:2]
    MR1, MR2 = mrs[:2]

    seq = [0]

    def booking(w, start, end, status=2, cust=None, deleted=0, created="SYSUTCDATETIME()", months=None):
        seq[0] += 1
        num = prefix + str(seq[0])
        s_utc, e_utc = utc(*start), utc(*end)
        bid = one("INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
                  " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
                  " Notes, CreatedDate, IsActive, IsDeleted, BillingMonths, AmountPaid, IsPayLater)"
                  f" OUTPUT inserted.BookingId VALUES ({q(num)}, {cust or CUST_ID}, {LOC}, {w}, {types[w]}, '{start[0].isoformat()}', '{s_utc}', '{e_utc}',"
                  f" DATEDIFF(MINUTE, '{s_utc}', '{e_utc}'), 1000, 0, 180, 1180, {status}, 2, 2, {ADMIN_ID}, {q(note)}, {created}, 1, {deleted},"
                  f" {months or 'NULL'}, 1180, 0)")
        return int(bid), num

    def block(w, start, end, notes):
        bid = one("INSERT INTO TRN_WorkspaceBlock (WorkspaceId, LocationId, StartUtc, EndUtc, BlockReason, ReasonNotes, BlockedByUserId, CreatedBy, CreatedDate, IsActive, IsDeleted)"
                  f" OUTPUT inserted.WorkspaceBlockId VALUES ({w}, {LOC}, '{utc(*start)}', '{utc(*end)}', 1, {q(notes)}, {ADMIN_ID}, {ADMIN_ID}, SYSUTCDATETIME(), 1, 0)")
        blocks.append(int(bid))

    def pas(code, status, vf, vt, cust, paid=True):
        seq[0] += 1
        return int(one("INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount,"
                       " Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, IsPayLater, AmountPaid)"
                       f" OUTPUT inserted.CustomerPassId VALUES ({q(prefix + 'P' + str(seq[0]))}, {cust}, {plans[code]}, {LOC}, {1 if code.startswith('DAYPASS') else 2},"
                       f" SYSUTCDATETIME(), '{vf.isoformat()}', '{vt.isoformat()}', 0, 1000, 180, 1180, {status}, SYSUTCDATETIME(), 1, 0, 0, {1180 if paid else 0})"))

    base_counts = sql_counts(A, LOC)
    B = {}
    B["month"] = booking(DD1, (A - timedelta(days=10), "08:00"), (A + timedelta(days=20), "21:00"), months=1)
    B["hd1"] = booking(HD1, (A, "10:00"), (A, "12:00"))
    block(HD2, (A, "13:00"), (A, "15:00"), f"QA DBA block {RUN}")
    B["hold_live"] = booking(HD3, (A, "09:00"), (A, "11:00"), status=1)
    B["hold_stale"] = booking(HD3, (A, "15:00"), (A, "16:00"), status=1, created="DATEADD(MINUTE, -60, SYSUTCDATETIME())")
    B["internal"] = booking(HD4, (A, "08:00"), (A, "21:00"), cust=STAFF_ID)
    B["gone"] = booking(HD5, (A, "18:00"), (A, "19:00"), cust=GONE_ID)
    B["x_cancel"] = booking(HD5, (A, "10:00"), (A, "11:00"), status=5)
    B["x_deleted"] = booking(HD5, (A, "12:00"), (A, "13:00"), deleted=1)
    B["x_expired"] = booking(HD5, (A, "14:00"), (A, "15:00"), status=6)
    B["midnight"] = booking(DD2, (prv, "20:00"), (A, "00:00"))
    B["late"] = booking(DD3, (A, "20:00"), (nxt, "02:00"))
    B["mr1"] = booking(MR1, (A, "10:00"), (A, "11:00"))
    B["mr1b"] = booking(MR1, (A, "13:00"), (A, "14:30"), status=3)
    B["mr2"] = booking(MR2, (A, "08:00"), (A, "21:00"))
    P = date(2020, 1, 7)                                     # a past Tuesday with no Dev data
    B["past_done"] = booking(MR2, (P, "10:00"), (P, "11:00"), status=4)
    B["past_noshow"] = booking(DD4, (P, "12:00"), (P, "13:00"), status=7)
    B["past_cancel"] = booking(DD4, (P, "15:00"), (P, "16:00"), status=5)
    B["cabin"] = booking(CB1, (A - timedelta(days=5), "08:00"), (A + timedelta(days=25), "21:00"), months=1)
    sql(f"UPDATE MST_User SET IsDeleted=1, IsActive=0, DeletedDate=SYSUTCDATETIME() WHERE UserId={GONE_ID}")
    vo_cust = pas("MEM-VIRTUAL-1M", 1, A - timedelta(days=3), A + timedelta(days=27), CUST_ID)
    vo_staff = pas("MEM-VIRTUAL-1M", 1, A, A, STAFF_ID)
    vo_wait = pas("MEM-VIRTUAL-1M", 5, A - timedelta(days=3), A + timedelta(days=27), CUST_ID, paid=False)
    vo_prev = pas("MEM-VIRTUAL-1M", 1, A - timedelta(days=30), prv, CUST_ID)
    day_pass = pas("DAYPASS-1", 1, A, A, CUST_ID)
    print("fixtures seeded", flush=True)

    # ---- 3. desk on day A ----
    d = get(TOK, A, "desk", locationId=LOC)
    R = by_code(d)
    r = R[wcode[DD1]]
    check("3a monthly dedicated desk -> booked, one whole-day busy entry 08:00-21:00 with the booking",
          r["status"] == "booked" and not r["freeRanges"] and len(r["busy"]) == 1 and r["busy"][0]["wholeDay"] and r["busy"][0]["from"] == "08:00"
          and r["busy"][0]["to"] == "21:00" and r["busy"][0]["bookingId"] == B["month"][0] and r["busy"][0]["bookingNumber"] == B["month"][1]
          and r["busy"][0]["kind"] == "booking" and r["busy"][0]["who"] == f"QA DBA Customer {RUN}", r)
    r = R[wcode[HD1]]
    check("3b hot desk booked 10:00-12:00 -> partly, free 08:00-10:00 and 12:00-21:00",
          r["status"] == "partly" and ranges(r) == [("08:00", "10:00"), ("12:00", "21:00")] and [(x["from"], x["to"], x["wholeDay"]) for x in r["busy"]] == [("10:00", "12:00", False)], r)
    check("3c hot desks carry the note that /book's monthly picker always lists them as Booked", "monthly picker" in (r["note"] or ""), r["note"])
    r = R[wcode[HD2]]
    check("3d calendar block 13:00-15:00 -> partly, busy kind 'block', who 'Blocked', the block's notes, no booking link",
          r["status"] == "partly" and ranges(r) == [("08:00", "13:00"), ("15:00", "21:00")] and len(r["busy"]) == 1 and r["busy"][0]["kind"] == "block"
          and r["busy"][0]["who"] == "Blocked" and r["busy"][0]["note"] == f"QA DBA block {RUN}" and r["busy"][0]["bookingId"] is None, r)
    r = R[wcode[HD3]]
    check("3e live pending hold 09:00-11:00 occupies (kind 'hold', who 'Payment pending', customer named); the stale hold 15:00-16:00 does not",
          r["status"] == "partly" and ranges(r) == [("08:00", "09:00"), ("11:00", "21:00")] and len(r["busy"]) == 1 and r["busy"][0]["kind"] == "hold"
          and r["busy"][0]["who"] == "Payment pending" and r["busy"][0]["customerName"] == f"QA DBA Customer {RUN}" and r["busy"][0]["bookingId"] == B["hold_live"][0], r)
    r = R[wcode[HD4]]
    check("3f booking by a staff account occupies the whole day, noted 'internal booking'",
          r["status"] == "booked" and r["busy"][0]["note"] == "internal booking" and r["busy"][0]["who"] == f"QA DBA Staff {RUN}", r)
    r = R[wcode[HD5]]
    check("3g booking by a deleted customer account occupies 18:00-19:00 (noted); cancelled, expired and soft-deleted bookings do not",
          r["status"] == "partly" and ranges(r) == [("08:00", "18:00"), ("19:00", "21:00")] and len(r["busy"]) == 1 and r["busy"][0]["note"] == "deleted account", r)
    r = R[wcode[DD2]]
    check("3h booking ending exactly at IST midnight of day A -> available, no busy entry", r["status"] == "available" and not r["busy"] and ranges(r) == [("08:00", "21:00")], r)
    r = R[wcode[DD3]]
    check("3i booking 20:00 to 02:00 next day -> partly, busy clipped to 20:00-21:00, free 08:00-20:00",
          r["status"] == "partly" and ranges(r) == [("08:00", "20:00")] and [(x["from"], x["to"]) for x in r["busy"]] == [("20:00", "21:00")], r)
    r = R[wcode[DD4]]
    check("3j untouched dedicated desk -> available all day", r["status"] == "available" and ranges(r) == [("08:00", "21:00")] and not r["busy"], r)
    s = d["summary"]
    check("3k summary counts match the rows", s["total"] == len(d["resources"]) and s["available"] == sum(x["status"] == "available" for x in d["resources"])
          and s["partly"] == sum(x["status"] == "partly" for x in d["resources"]) and s["booked"] == sum(x["status"] == "booked" for x in d["resources"])
          and s["total"] == s["available"] + s["partly"] + s["booked"] + s["notAvailable"] + s["closed"], s)
    check("3l opening hours on every row 08:00-21:00 at location 2", all(x["opens"] == "08:00" and x["closes"] == "21:00" for x in d["resources"]), d["resources"][0])
    check("3m desk passes that hold no desk are counted apart (the day pass)", d["passesWithoutResource"] >= 1 and d["terms"] == [], d["passesWithoutResource"])

    # From / To window
    w = by_code(get(TOK, A, "desk", locationId=LOC, **{"from": "12:00", "to": "14:00"}))
    check("3n window 12:00-14:00: hot desk 1 (busy 10-12) available, free 12:00-14:00", w[wcode[HD1]]["status"] == "available" and ranges(w[wcode[HD1]]) == [("12:00", "14:00")], w[wcode[HD1]])
    check("3o window 12:00-14:00: blocked hot desk 2 partly, free 12:00-13:00; busy list still the whole day",
          w[wcode[HD2]]["status"] == "partly" and ranges(w[wcode[HD2]]) == [("12:00", "13:00")] and len(w[wcode[HD2]]["busy"]) == 1, w[wcode[HD2]])
    w = by_code(get(TOK, A, "desk", locationId=LOC, **{"from": "13:00", "to": "15:00"}))
    check("3p window 13:00-15:00: blocked hot desk 2 booked", w[wcode[HD2]]["status"] == "booked" and not w[wcode[HD2]]["freeRanges"], w[wcode[HD2]])
    w = get(TOK, A, "desk", locationId=LOC, **{"from": "06:00", "to": "09:00"})
    check("3q window 06:00-09:00 is cut to the opening hours (08:00-09:00)", ranges(by_code(w)[wcode[DD4]]) == [("08:00", "09:00")] and w["from"] == "06:00", by_code(w)[wcode[DD4]])
    w = by_code(get(TOK, A, "desk", locationId=LOC, **{"from": "21:30", "to": "23:00"}))
    check("3r window outside the opening hours -> closed with a note", w[wcode[DD4]]["status"] == "closed" and "outside the opening hours" in (w[wcode[DD4]]["note"] or ""), w[wcode[DD4]])
    w = by_code(get(TOK, A, "desk", locationId=LOC, **{"from": "20:00", "to": "24:00"}))
    check("3s To 24:00 accepted (end of day)", ranges(w[wcode[DD4]]) == [("20:00", "21:00")], w[wcode[DD4]])
    sun = get(TOK, SUN, "desk", locationId=LOC)
    check("3t a Sunday: every desk 'closed' (location opens MON-SAT)", sun["resources"] and all(x["status"] == "closed" for x in sun["resources"]) and sun["summary"]["closed"] == len(sun["resources"]), sun["summary"])
    nx = by_code(get(TOK, nxt, "desk", locationId=LOC))
    check("3u next day: the late booking does not reach the opening hours (02:00 < 08:00) -> available", nx[wcode[DD3]]["status"] == "available", nx[wcode[DD3]])
    pv = by_code(get(TOK, prv, "desk", locationId=LOC))
    check("3v day before A: the booking from 20:00 -> partly, busy 20:00-21:00", pv[wcode[DD2]]["status"] == "partly" and [(x["from"], x["to"]) for x in pv[wcode[DD2]]["busy"]] == [("20:00", "21:00")], pv[wcode[DD2]])
    allloc = get(TOK, A, "desk")
    check("3w without locationId: every active location (here only location 2) - same rows", sorted(x["code"] for x in allloc["resources"]) == sorted(R), [x["code"] for x in allloc["resources"]])

    # ---- meeting rooms (changeover gap) ----
    m = get(TOK, A, "meetingRoom", locationId=LOC)
    gap = m["meetingRoomGapMinutes"]
    setting = int(one("SELECT SettingValue FROM MST_AppSetting WHERE SettingKey='Booking.MeetingRoomGapMinutes'") or 10)
    check("3x meeting-room gap comes from MST_AppSetting", gap == setting, (gap, setting))
    M = by_code(m)

    def hm(x): return f"{x // 60:02d}:{x % 60:02d}"
    want = [("08:00", hm(600 - gap)), (hm(660 + gap), hm(780 - gap)), (hm(870 + gap), "21:00")]
    r = M[wcode[MR1]]
    check(f"3y meeting room booked 10:00-11:00 and 13:00-14:30 -> partly, free ranges leave a {gap}-min changeover", r["status"] == "partly" and ranges(r) == want, (ranges(r), want))
    check("3z the checked-in booking counts as busy", [(x["from"], x["to"]) for x in r["busy"]] == [("10:00", "11:00"), ("13:00", "14:30")], r["busy"])
    check("3aa meeting room with a whole-day booking -> booked", M[wcode[MR2]]["status"] == "booked", M[wcode[MR2]])
    pm = by_code(get(TOK, P, "meetingRoom", locationId=LOC))
    check("3aa2 a past day: a completed booking still shows as booked time", [(x["from"], x["to"]) for x in pm[wcode[MR2]]["busy"]] == [("10:00", "11:00")] and pm[wcode[MR2]]["status"] == "partly", pm[wcode[MR2]])
    pd = by_code(get(TOK, P, "desk", locationId=LOC))
    check("3aa3 a past day: a no-show booking shows as booked time; a cancelled one does not", [(x["from"], x["to"]) for x in pd[wcode[DD4]]["busy"]] == [("12:00", "13:00")], pd[wcode[DD4]])
    check("3ab meeting rooms list no passes", m["passesWithoutResource"] == 0 and m["terms"] == [], m)

    # ---- cabins ----
    c = by_code(get(TOK, A, "cabin", locationId=LOC))
    check("3ac cabin with a monthly booking -> booked", c[wcode[CB1]]["status"] == "booked" and c[wcode[CB1]]["busy"][0]["wholeDay"], c[wcode[CB1]])
    check("3ad untouched cabin -> available", c[wcode[CB2]]["status"] == "available", c[wcode[CB2]])
    blocked = [k for k, v in c.items() if any(x["kind"] == "block" for x in v["busy"])]
    lb = [r[0] for r in sql(f"SELECT w.WorkspaceCode FROM TRN_WorkspaceBlock k JOIN MST_Workspace w ON w.WorkspaceId=k.WorkspaceId WHERE k.IsActive=1 AND w.WorkspaceTypeId=2"
                            f" AND k.StartUtc < '{utc(A, '21:00')}' AND k.EndUtc > '{utc(A, '08:00')}'")]
    check("3ae cabins blocked in the calendar on day A show as Blocked (here the always-booked cabin)", sorted(blocked) == sorted(lb), (blocked, lb))

    # ---- Virtual Office ----
    v = get(TOK, A, "virtualOffice", locationId=LOC)
    vo_ws = int(one("SELECT COUNT(*) FROM MST_Workspace w JOIN MST_WorkspaceType t ON t.WorkspaceTypeId=w.WorkspaceTypeId WHERE t.TypeCode='VIRTUAL_WORKSPACE' AND w.IsActive=1 AND w.IsDeleted=0"))
    print(f"Virtual Office workspaces on Dev: {vo_ws}", flush=True)
    check("3af Virtual Office: resources only when VO workspaces exist", len(v["resources"]) == vo_ws, len(v["resources"]))
    ids = [t["customerPassId"] for t in v["terms"]]
    check("3ag VO terms active on A listed (customer's and staff account's); awaiting-payment and ended ones not",
          vo_cust in ids and vo_staff in ids and vo_wait not in ids and vo_prev not in ids, ids)
    t = next(t for t in v["terms"] if t["customerPassId"] == vo_staff)
    check("3ah the staff-account term is flagged Internal", t["note"] == "Internal" and t["planName"], t)
    t = next(t for t in v["terms"] if t["customerPassId"] == vo_cust)
    check("3ai term rows carry customer, plan and dates", t["customerName"] == f"QA DBA Customer {RUN}" and t["validFrom"] == (A - timedelta(days=3)).isoformat()
          and t["validTo"] == (A + timedelta(days=27)).isoformat() and t["status"] == "Active", t)

    # ---- 4. same answer as /book (hourly), on A and on real Dev days ----
    def hourly_matches(day, category, type_ids):
        bad = []
        view = by_code(get(TOK, day, category, locationId=LOC))
        for tid in type_ids:
            for h in range(8, 21):
                st = datetime(day.year, day.month, day.day, h, 0, tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                s, b = api("GET", f"/availability/workspaces?locationId={LOC}&workspaceTypeId={tid}&startUtc={st}&durationMinutes=60&includeBusy=true", token=TOK)
                if s != 200: bad.append((tid, h, s)); continue
                for x in b["data"]:
                    r = view.get(x["workspaceCode"])
                    if r is None: bad.append(("missing", x["workspaceCode"])); continue
                    free = any(mins(a) <= h * 60 and (h + 1) * 60 <= mins(z) for a, z in ranges(r))
                    if free != x["isAvailable"]: bad.append((x["workspaceCode"], f"{h:02d}:00", "book" if x["isAvailable"] else "busy", r["status"]))
        return bad

    tids = {code: [int(r[0]) for r in sql(f"SELECT WorkspaceTypeId FROM MST_WorkspaceType WHERE TypeCode='{code}'")] for code in ("DESK", "CABIN", "MEETING_ROOM")}
    for cat, code in (("desk", "DESK"), ("cabin", "CABIN"), ("meetingRoom", "MEETING_ROOM")):
        bad = hourly_matches(A, cat, tids[code])
        check(f"4a day A {cat}: every whole hour is free here exactly when /book's hourly availability offers it", not bad, bad)
    for real in (date(2026, 12, 22), date(2026, 12, 16), date(2026, 12, 18)):
        if real < datetime.now(IST).date(): continue        # /book does not offer past hours
        for cat, code in (("desk", "DESK"), ("meetingRoom", "MEETING_ROOM")):
            bad = hourly_matches(real, cat, tids[code])
            check(f"4b Dev {real} {cat}: matches /book hourly availability", not bad, bad)

    # The screenshot case: /book monthly, 17 Dec 2026 for 1 month.
    s, b = api("GET", f"/availability/monthly?locationId={LOC}&workspaceTypeId={tids['DESK'][0]}&startDate=2026-12-17&months=1", token=TOK)
    monthly_booked = sorted(x["workspaceName"] for x in b["data"] if not x["isAvailable"]) if s == 200 else None
    busy_any = set()
    dd = date(2026, 12, 17)
    while dd <= date(2027, 1, 16):
        for r in get(TOK, dd, "desk", locationId=LOC)["resources"]:
            if r["busy"]: busy_any.add(r["name"])
        dd += timedelta(days=1)
    hot_names = {wname[i] for i in hot}
    view_set = sorted(busy_any | hot_names)
    print(f"monthly picker Booked: {monthly_booked}", flush=True)
    print(f"busy in this view on some day of the term: {sorted(busy_any)}", flush=True)
    check("4c /book monthly 17 Dec 2026 + 1 month: Booked = hot desks + desks busy on some day of the term here", monthly_booked == view_set, (monthly_booked, view_set))

    # ---- 5. tile counts unchanged ----
    s, b = api("GET", f"/reports/daily-bookings?date={A}&locationId={LOC}", token=TOK)
    sqlc = sql_counts(A, LOC)
    check("5a tile counts for day A still equal the plain-SQL count", s == 200 and all(b["data"][k] == sqlc[k] for k in sqlc), (b and b.get("data"), sqlc))
    check("5b this run adds exactly its counted rows to the tiles (blocks, holds, internal and deleted-account bookings are not counted)",
          sqlc["deskBookings"] - base_counts["deskBookings"] == 3 and sqlc["meetingRoom"] - base_counts["meetingRoom"] == 3 and sqlc["cabinBookings"] - base_counts["cabinBookings"] == 1,
          (sqlc, base_counts))
finally:
    like = q(prefix + "%")
    sql(f"DELETE FROM TRN_Booking WHERE Notes={q(note)} AND BookingNumber LIKE {like}; DELETE FROM TRN_CustomerPass WHERE PassNumber LIKE {like}")
    for k in blocks: sql(f"DELETE FROM TRN_WorkspaceBlock WHERE WorkspaceBlockId={k}")
    left = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE BookingNumber LIKE {like}") or 0) + int(one(f"SELECT COUNT(*) FROM TRN_CustomerPass WHERE PassNumber LIKE {like}") or 0)
    print(f"cleanup: fixtures left {left}; {staff.remove()} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)}/{len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
