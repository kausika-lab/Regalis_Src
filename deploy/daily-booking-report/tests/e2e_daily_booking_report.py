"""daily-booking-report kit (17 Dec 2026): API checks of GET /api/reports/daily-bookings, LOCAL Dev only.

REGALIS_API (default http://127.0.0.1:81) must run a build with the kit; the Dev DB is RegalisWorkSpace_Dev.
No booking engine call is made and no mail is sent; the SMTP sink is still required, as for every kit test.

1. Access: no token 401; customer 403; SALES (no REPORT.VIEW) 403; SUPPORT (REPORT.VIEW) 200; ADMIN 200.
2. Exact counts from this run's fixtures (dbr_fixtures.py) on D-1, D and D+1 of a far-future day: multi-day
   (monthly / quarterly) bookings, IST-midnight starts and ends (half-open), every status, soft-deleted rows,
   Virtual Office passes (active, used, expired paid / unpaid, awaiting payment, cancelled, starting the next day,
   ended the day before), desk day passes, hot-desk and dedicated-desk memberships, a cabin membership (same pass
   rules), a desk booking made with a pass (the pass is not counted again that day), a VIRTUAL_WORKSPACE booking,
   internal (staff) bookings and passes, another location. Checked as a difference against the same day before seeding, and against independent SQL.
3. Filters: locationId, includeInternal. Total = the sum of the categories in every answer.
4. Live data: a booking cancelled in the database drops out of the next answer; restored, it is back. Cancelling
   the booking made with a pass makes the pass count instead.
5. Date handling: default today (IST), yyyy-MM-dd only, 2000..2100.
6. Real Dev data: the API equals the independent SQL for several real dates (printed).
7. Nothing else changed: /reports, /reports/booking, /dashboard/admin, /dashboard/expiring-bookings, /bookings,
   /menus/my (the new menu row for ADMIN; none for a customer)."""
import os, random, sys
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, sink_up, sql
from dbr_fixtures import EXPECTED, EXPECTED_INTERNAL_D, EXPECTED_LOC2_D, SPLIT, Fixtures, sql_counts, target_day
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(1000, 9999))
FIELDS = SPLIT
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def counts(data):
    return {k: data[k] for k in FIELDS}


def report(tok, day=None, **params):
    qs = "&".join(f"{k}={v}" for k, v in ([("date", day.isoformat() if isinstance(day, date) else day)] if day is not None else []) + list(params.items()))
    return api("GET", "/reports/daily-bookings" + ("?" + qs if qs else ""), token=tok)


def get(tok, day, **params):
    s, b = report(tok, day, **params)
    if s != 200:
        raise SystemExit(f"report {day} {params}: {s} {b}")
    return b["data"]


def sums_ok(d):
    return d["total"] == d["desk"] + d["cabin"] + d["meetingRoom"] + d["virtualOffice"] + d["other"] and \
        all(d[k] == d[k + "Bookings"] + d[k + "Passes"] for k in ("desk", "cabin", "virtualOffice", "other"))


def minus(a, b):
    return {k: a[k] - b[k] for k in FIELDS}


def signin(email, pw, portal="admin"):
    s, b = api("POST", "/auth/login", {"email": email, "password": pw, "portal": portal})
    if s != 200:
        raise SystemExit(f"sign-in {email} failed: {s} {b}")
    return b["data"]["accessToken"]


if not sink_up():
    raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
fx = None
print(f"run {RUN}  api {os.environ.get('REGALIS_API', 'http://127.0.0.1:81')}", flush=True)
try:
    TOK, _, _, ADMIN_ID = admin_signin(staff)
    CUST_ID, CUST_EMAIL, CUST_PW = staff.make("cust", "CUSTOMER", f"QA DBR Customer {RUN}", user_type=1)
    _, SALES_EMAIL, SALES_PW = staff.make("sales", "SALES", f"QA DBR Sales {RUN}")
    SUPPORT_ID, SUPPORT_EMAIL, SUPPORT_PW = staff.make("support", "SUPPORT", f"QA DBR Support {RUN}")

    # 1. access -----------------------------------------------------------------------------------
    s, _ = report(None)
    check("1a no token -> 401", s == 401, s)
    s, _ = report(signin(CUST_EMAIL, CUST_PW, "customer"))
    check("1b customer -> 403", s == 403, s)
    s, _ = report(signin(SALES_EMAIL, SALES_PW))
    check("1c SALES (no REPORT.VIEW) -> 403", s == 403, s)
    s, b = report(signin(SUPPORT_EMAIL, SUPPORT_PW))
    check("1d SUPPORT (REPORT.VIEW) -> 200", s == 200, (s, b))
    s, b = report(TOK)
    check("1e ADMIN -> 200 with the envelope", s == 200 and b.get("success") is True and "data" in b, (s, b))

    # 2. exact counts from the fixtures --------------------------------------------------------------
    D = target_day(RUN)
    days = {o: D + timedelta(days=o) for o in (-1, 0, 1)}
    before = {o: counts(get(TOK, d)) for o, d in days.items()}
    before_loc2 = counts(get(TOK, D, locationId=2))
    before_int = counts(get(TOK, D, includeInternal="true"))
    before_loc1 = counts(get(TOK, D, locationId=1))
    fx = Fixtures(RUN, CUST_ID, SUPPORT_ID, ADMIN_ID).seed()
    for o, d in days.items():
        got = get(TOK, d)
        check(f"2a {d} (D{o:+d}): this run's rows add exactly {EXPECTED[o]}", minus(counts(got), before[o]) == EXPECTED[o], minus(counts(got), before[o]))
        check(f"2b {d} (D{o:+d}): API equals independent SQL", counts(got) == sql_counts(d), (counts(got), sql_counts(d)))
        check(f"2c {d} (D{o:+d}): date echoed, total = sum of categories", got["date"] == d.isoformat() and sums_ok(got), got)

    # 3. filters --------------------------------------------------------------------------------------
    g = get(TOK, D, locationId=2)
    check("3a locationId=2: the other location's desk booking is left out", minus(counts(g), before_loc2) == EXPECTED_LOC2_D and g["locationId"] == 2, minus(counts(g), before_loc2))
    check("3b locationId=2 equals independent SQL", counts(g) == sql_counts(D, 2), (counts(g), sql_counts(D, 2)))
    g = get(TOK, D, locationId=1)
    check("3c locationId=1: only that location's one desk booking", minus(counts(g), before_loc1) == {**{k: 0 for k in FIELDS}, "desk": 1, "deskBookings": 1, "total": 1}, minus(counts(g), before_loc1))
    g = get(TOK, D, includeInternal="true")
    check("3d includeInternal: the staff booking, hot-desk pass and Virtual Office term count", minus(counts(g), before_int) == EXPECTED_INTERNAL_D and g["includeInternal"] is True, minus(counts(g), before_int))
    check("3e includeInternal equals independent SQL", counts(g) == sql_counts(D, None, True), (counts(g), sql_counts(D, None, True)))
    check("3f includeInternal=false is the default", get(TOK, D, includeInternal="false")["total"] == get(TOK, D)["total"])

    # 4. live -----------------------------------------------------------------------------------------
    num = fx.prefix + "1"  # desk_day
    sql(f"UPDATE TRN_Booking SET Status=5 WHERE BookingNumber='{num}'")
    g = get(TOK, D)
    check("4a a booking cancelled in the database drops out at once", g["desk"] == before[0]["desk"] + EXPECTED[0]["desk"] - 1 and sums_ok(g), g)
    sql(f"UPDATE TRN_Booking SET Status=2 WHERE BookingNumber='{num}'")
    g = get(TOK, D)
    check("4b restored, it is counted again", g["desk"] == before[0]["desk"] + EXPECTED[0]["desk"], g)
    linked = fx.prefix + str(list(__import__("dbr_fixtures").BOOKINGS).index("desk_with_pass") + 1)
    sql(f"UPDATE TRN_Booking SET Status=5 WHERE BookingNumber='{linked}'")
    g = get(TOK, D)
    check("4c cancel the booking made with a pass: the booking drops out and the pass counts instead (total unchanged)",
          g["deskBookings"] == before[0]["deskBookings"] + EXPECTED[0]["deskBookings"] - 1 and g["deskPasses"] == before[0]["deskPasses"] + EXPECTED[0]["deskPasses"] + 1
          and g["total"] == before[0]["total"] + EXPECTED[0]["total"], g)
    sql(f"UPDATE TRN_Booking SET Status=2 WHERE BookingNumber='{linked}'")

    # 5. dates ----------------------------------------------------------------------------------------
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    g = get(TOK, None)
    check("5a no date -> today in IST", g["date"] == today.isoformat() and g["todayIst"] == today.isoformat(), (g["date"], today))
    for bad in ("17-12-2026", "2026-13-01", "2026-02-30", "abc"):
        s, b = report(TOK, bad)
        check(f"5b date '{bad}' -> 400 on the date field", s == 400 and any(e.get("field") == "date" for e in b.get("errors", [])), (s, b))
    for bad in ("1999-12-31", "2101-01-01"):
        s, b = report(TOK, bad)
        check(f"5c date {bad} out of range -> 400", s == 400, (s, b))
    s, _ = report(TOK, "2000-01-01")
    check("5d 2000-01-01 accepted", s == 200, s)

    # 6. real Dev data ---------------------------------------------------------------------------------
    real = [today, date(2026, 12, 1), date(2026, 12, 16), date(2026, 11, 16), date(2026, 11, 30), date(2026, 12, 31), date(2027, 1, 10)]
    for d in real:
        g = get(TOK, d)
        sq = sql_counts(d)
        check(f"6 {d}: API equals SQL  total {g['total']} = desk {g['desk']} ({g['deskBookings']} bookings + {g['deskPasses']} passes) + cabin {g['cabin']} ({g['cabinBookings']}+{g['cabinPasses']})"
              f" + meeting {g['meetingRoom']} + virtual {g['virtualOffice']} ({g['virtualOfficeBookings']}+{g['virtualOfficePasses']}) + other {g['other']}",
              counts(g) == sq and sums_ok(g), (counts(g), sq))
    g, sq = get(TOK, today, locationId=2, includeInternal="true"), sql_counts(today, 2, True)
    check(f"6 {today} location 2 + internal: API equals SQL", counts(g) == sq, (counts(g), sq))

    # 7. nothing else changed ---------------------------------------------------------------------------
    for path in ["/reports", "/dashboard/admin", "/dashboard/expiring-bookings", "/bookings?page=1&pageSize=5"]:
        s, b = api("GET", path, token=TOK)
        check(f"7 GET {path} still 200", s == 200, (s, str(b)[:200]))
    s, b = api("GET", "/reports/booking", token=TOK)
    check("7 GET /reports/booking (the {key} route) still answers the Booking Report", s == 200, (s, str(b)[:200]))
    s, b = api("GET", "/menus/my", token=TOK)
    flat = []
    def walk(items):
        for m in items or []:
            flat.append(m); walk(m.get("children"))
    walk(b.get("data") if isinstance(b.get("data"), list) else (b.get("data") or {}).get("items"))
    mine = [m for m in flat if m.get("route") == "/admin/reports/daily-bookings"]
    check("7 ADMIN /menus/my has Daily Booking Report under Reports & Analysis", s == 200 and len(mine) == 1 and mine[0].get("displayName", mine[0].get("menuName")) == "Daily Booking Report", (s, mine, [m.get("route") for m in flat][:60]))
finally:
    if fx:
        left = fx.remove()
        print(f"cleanup: fixture rows left {left}")
    print(f"cleanup: {staff.remove()} temporary sign-ins soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
