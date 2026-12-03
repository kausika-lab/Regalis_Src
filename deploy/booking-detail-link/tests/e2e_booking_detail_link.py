"""booking-detail-link kit (3 Dec 2026): API checks behind the customer booking details page, LOCAL Dev only.
API http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev on localhost\\SQLEXPRESS2025.
The kit is frontend only; these checks pin the backend behaviour the new page relies on. No mail is sent (customers,
bookings and notifications are inserted with SQL; the API is only read), so no SMTP sink is needed.

  1  no token: GET /bookings/{id} -> 401
  2  own booking, one per workspace type that has spaces in Dev (hot desk, dedicated desk monthly, cabin monthly,
     meeting room, board room): 200 with every field the page shows, equal to the database row
  3  row scoping: customer A asking for B's booking (and B for A's) -> 404 NOT_FOUND, nothing of the other booking in
     the reply; a non-existent id, 0, -1 -> 404; "abc" and an id beyond bigint -> 4xx, never 500
  4  staff with BOOKING.VIEW (temporary ADMIN): 200 for the customer's booking (unchanged)
  5  the booking notification fixture is listed by /notifications/my with ActionRoute /bookings/{id}
  6  unchanged: /bookings/my?tab=upcoming lists A's bookings and not B's

Creates qa-bd-<run>-*@example.test customers with bookings ~10 days ahead and notifications; at the end the bookings
are cancelled + soft-deleted, notifications and customers soft-deleted. Sign-ins: qa_accounts.py."""
import datetime as dt
import json, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, sql
import bd_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(10000, 99999))
results = []
H, D = dt.timedelta(hours=1), dt.timedelta(days=1)


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def close(a, b):
    return a is not None and b is not None and abs((a - b).total_seconds()) < 0.002


staff = TempStaff(RUN)
print(f"run {RUN}", flush=True)
try:
    s, _ = api("GET", "/bookings/1")
    check("1.1 no token: 401", s == 401, s)

    a_id, a_em, a_pw = fx.customer(RUN, "a")
    b_id, b_em, b_pw = fx.customer(RUN, "b")
    TA, TB = fx.login(a_em, a_pw), fx.login(b_em, b_pw)
    s, me = api("GET", "/auth/me", token=TA)
    check("1.2 fixture customer has a complete profile and BOOKING.VIEW", s == 200 and me["data"]["user"]["isProfileComplete"] is True
          and "BOOKING.VIEW" in me["data"]["permissions"], me)

    # 10 days ahead, 10:00 IST
    day0 = dt.datetime.combine(fx.today_ist() + 10 * D, dt.time(10, 0)) - fx.IST
    A = {
        "hot_desk": fx.booking(RUN, a_id, "DEK-D-05", day0, day0 + 3 * H, base=300, tax=54),
        "ded_desk_month": fx.booking(RUN, a_id, "DDK-D-12", day0 - 2 * H, day0 - 2 * H + 30 * D + 13 * H, base=2000, tax=360),
        "cabin_month": fx.booking(RUN, a_id, "CAB-C-02", day0 + 1 * D - 2 * H, day0 + 31 * D + 11 * H, base=100000, tax=18000),
        "meeting_room": fx.booking(RUN, a_id, "MER-M-01", day0 + 2 * D, day0 + 2 * D + 2 * H, base=1234.56, tax=222.22),
        "board_room_paylater": fx.booking(RUN, a_id, "BDR-M-03", day0 + 3 * D, day0 + 3 * D + 1 * H, base=1000, tax=180, pay=1, paylater=1, paid=500),
    }
    Bb = fx.booking(RUN, b_id, "DEK-D-04", day0 + 4 * D, day0 + 4 * D + 2 * H, base=500, tax=90)
    for k, (bid, num, _, _) in A.items():
        fx.booking_note(a_id, bid, num)
    fx.booking_note(b_id, Bb[0], Bb[1])

    for k, (bid, num, st, en) in A.items():
        s, r = api("GET", f"/bookings/{bid}", token=TA)
        d = (r or {}).get("data") or {}
        db = sql("SELECT b.BookingNumber, b.CustomerId, w.WorkspaceCode, w.WorkspaceName, t.TypeName, b.DurationMinutes,"
                 " CAST(b.TotalAmount AS varchar(30)), CAST(b.AmountPaid AS varchar(30)), b.Status, b.IsPayLater FROM TRN_Booking b"
                 " JOIN MST_Workspace w ON w.WorkspaceId=b.WorkspaceId JOIN MST_WorkspaceType t ON t.WorkspaceTypeId=b.WorkspaceTypeId"
                 f" WHERE b.BookingId={bid}")[0]
        ok = (s == 200 and d.get("bookingId") == bid and d.get("bookingNumber") == db[0] == num and d.get("customerId") == a_id
              and d.get("workspaceCode") == db[2] and d.get("workspaceName") == db[3] and d.get("workspaceTypeName") == db[4]
              and d.get("durationMinutes") == int(db[5]) and f"{d.get('totalAmount'):.2f}" == f"{float(db[6]):.2f}"
              and f"{d.get('amountPaid'):.2f}" == f"{float(db[7]):.2f}" and d.get("status") == int(db[8])
              and d.get("isPayLater") == (db[9] == "1") and close(fx.parse(d.get("startUtc", "1900-01-01T00:00:00")), st)
              and close(fx.parse(d.get("endUtc", "1900-01-01T00:00:00")), en))
        check(f"2.{k} own {db[4]} booking {num}: 200, fields equal the database ({db[3]} {db[2]})", ok, (s, d, db))

    tot = {k: api("GET", f"/bookings/{v[0]}", token=TA)[1]["data"]["totalAmount"] for k, v in A.items()}
    check("2.money totals to the paisa: 354.00, 2360.00, 118000.00, 1456.78, 1180.00",
          [f"{tot[k]:.2f}" for k in A] == ["354.00", "2360.00", "118000.00", "1456.78", "1180.00"], tot)

    # ---- 3 row scoping ----------------------------------------------------------------------------------------
    s, r = api("GET", f"/bookings/{Bb[0]}", token=TA)
    txt = json.dumps(r)
    check("3.1 A asks for B's booking: 404 NOT_FOUND", s == 404 and (r.get("errors") or [{}])[0].get("code") == "NOT_FOUND", (s, r))
    check("3.2 ... and nothing of B's booking is in the reply", Bb[1] not in txt and b_em not in txt and "QA BD " + RUN + " b" not in txt
          and "Hot Desk 04" not in txt, txt)
    leaks = [k for k, v in A.items() if api("GET", f"/bookings/{v[0]}", token=TB)[0] != 404]
    check("3.3 B asks for each of A's bookings: 404 every time", not leaks, leaks)
    real = one(f"SELECT TOP 1 BookingId FROM TRN_Booking WHERE CustomerId NOT IN ({a_id},{b_id}) AND IsDeleted=0 ORDER BY BookingId DESC")
    s, r = api("GET", f"/bookings/{real}", token=TA)
    check(f"3.4 A asks for a real customer's booking ({real}): 404, no data", s == 404 and not r.get("data"), (s, str(r)[:200]))
    top = int(one("SELECT MAX(BookingId) FROM TRN_Booking"))
    for name, path in [("non-existent id", f"/bookings/{top + 100000}"), ("id 0", "/bookings/0"), ("id -1", "/bookings/-1")]:
        s, r = api("GET", path, token=TA)
        check(f"3.5 {name}: 404", s == 404, (s, r))
    for name, path in [("'abc'", "/bookings/abc"), ("beyond bigint", "/bookings/99999999999999999999")]:
        s, r = api("GET", path, token=TA)
        check(f"3.6 {name}: a 4xx, not 500", 400 <= s < 500, (s, r))

    # ---- 4 staff ----------------------------------------------------------------------------------------------
    TOK, _, _, _ = admin_signin(staff)
    s, r = api("GET", f"/bookings/{A['cabin_month'][0]}", token=TOK)
    check("4.1 admin (BOOKING.VIEW) reads the customer's booking: 200", s == 200 and r["data"]["bookingId"] == A["cabin_month"][0], (s, r))

    # ---- 5 notifications --------------------------------------------------------------------------------------
    s, r = api("GET", "/notifications/my?page=1&pageSize=50", token=TA)
    items = ((r or {}).get("data") or {}).get("items") or []
    routes = {(i.get("actionLabel"), i.get("actionRoute")) for i in items}
    want = {("View booking", f"/bookings/{v[0]}") for v in A.values()}
    check("5.1 A's notifications carry 'View booking' -> /bookings/{id} for each fixture booking", s == 200 and want <= routes, (s, routes))
    check("5.2 ... and none of B's", ("View booking", f"/bookings/{Bb[0]}") not in routes, routes)

    # ---- 6 unchanged list -------------------------------------------------------------------------------------
    s, r = api("GET", "/bookings/my?tab=upcoming&page=1&pageSize=50", token=TA)
    data = (r or {}).get("data") or {}
    ids = {i.get("bookingId") for i in (data.get("items") if isinstance(data, dict) else data) or []}
    check("6.1 /bookings/my?tab=upcoming: 200, A's five bookings, not B's", s == 200 and {v[0] for v in A.values()} <= ids and Bb[0] not in ids,
          (s, ids))
finally:
    nb, nn, nc = fx.cleanup(); m = staff.remove()
    print(f"cleanup: {nb} test bookings cancelled + soft-deleted, {nn} notifications and {nc} test customers soft-deleted,"
          f" {m} temporary staff accounts soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
