"""expiring-bookings kit (1 Dec 2026): API checks for GET /api/dashboard/expiring-bookings, LOCAL stack only.
API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev on localhost\\SQLEXPRESS2025.

Covers: the scope (monthly Desk / Cabin bookings Confirmed or CheckedIn and not yet ended, active MEM-VIRTUAL-*
passes; not Pending / Cancelled / Expired, hourly, Meeting Room, ended, awaiting-payment, cancelled or hot-desk
passes), the window (today .. today + 30 IST, 31 days out), days left and the level thresholds (0, 1, 2 danger;
3, 7 warning; 8, 30 neutral), soonest first, take / days / locationId, validation (400), permissions (401 without a
token, 403 for a customer, an empty list for a role with DASHBOARD.VIEW but neither BOOKING.VIEW nor PASS.VIEW),
the window and warn settings read from MST_AppSetting, and that GET /dashboard/admin and GET /bookings still answer
as before.

Test data: see eb_fixtures.py (inserted and deleted again) and qa_accounts.py (temporary sign-ins, soft-deleted).
Nothing here creates a booking through the API, so no mail is sent; the SMTP sink is still required, as for every kit."""
import os, random, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
from eb_fixtures import Fixtures, IN_BOOKINGS, IN_PASSES, BOOKINGS, PASSES, today_ist
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(1000, 9999))
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def get(params="", token=None):
    return api("GET", "/dashboard/expiring-bookings" + params, token=token)


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
fx = None
settings_before = {}
print(f"run {RUN}", flush=True)
try:
    TOK, _, _, ADMIN_ID = admin_signin(staff)
    CUST_ID, CUST_EMAIL, CUST_PW = staff.make("cust", "CUSTOMER", f"QA EB Customer {RUN}", user_type=1)
    _, SALES_EMAIL, SALES_PW = staff.make("sales", "SALES", f"QA EB Sales {RUN}")
    s0, admin_before = api("GET", "/dashboard/admin", token=TOK)
    fx = Fixtures(RUN, CUST_ID, ADMIN_ID).seed()
    T = today_ist().isoformat()

    # ---- 1. permissions -------------------------------------------------------------------------------------
    s, _ = get()
    check("no token: 401", s == 401, s)
    s, b = api("POST", "/auth/login", {"email": CUST_EMAIL, "password": CUST_PW, "portal": "customer"})
    ctok = (b.get("data") or {}).get("accessToken") if s == 200 else None
    if ctok:
        s, _ = get(token=ctok)
        check("customer: 403", s == 403, s)
    else:
        check("customer sign-in for the 403 check", False, (s, b))
    s, b = api("POST", "/auth/login", {"email": SALES_EMAIL, "password": SALES_PW, "portal": "admin"})
    stok = (b.get("data") or {}).get("accessToken") if s == 200 else None
    s, b = get("?take=100", token=stok)
    check("SALES (DASHBOARD.VIEW, no BOOKING.VIEW / PASS.VIEW): 200 with no rows", s == 200 and b["data"]["items"] == [] and b["data"]["totalCount"] == 0, (s, b))

    # ---- 2. scope, window, days left, levels ----------------------------------------------------------------
    s, b = get("?take=100", token=TOK)
    d = b.get("data") or {}
    items = d.get("items") or []
    check("admin: 200", s == 200, (s, b))
    check("defaults from the settings: window 30, warn 7, urgent 2; today is the IST date",
          (d.get("windowDays"), d.get("warnDays"), d.get("urgentDays"), d.get("todayIst")) == (30, 7, 2, T), d)
    refs = {i["reference"]: i for i in items}
    for key in IN_BOOKINGS:
        bid, ref, exp = fx.bookings[key]
        row = refs.get(ref)
        left = exp["daysLeft"]
        want_level = "danger" if left <= 2 else "warning" if left <= 7 else "neutral"
        ok = bool(row) and row["kind"] == "Booking" and row["id"] == bid and row["customerName"] == f"QA EB Customer {RUN}" \
            and row["customerId"] == CUST_ID and row["workspaceTypeName"] == exp["workspaceTypeName"] and row["spaceName"] == exp["spaceName"] \
            and row["startDate"] == exp["startDate"] and row["expiryDate"] == exp["expiryDate"] and row["daysLeft"] == left \
            and row["level"] == want_level and row["locationId"] == 2
        check(f"booking {key}: listed, {left} days left, {want_level}, type / space / dates right", ok, (row, exp))
    for key in IN_PASSES:
        pid, ref, exp = fx.passes[key]
        row = refs.get(ref)
        left = exp["daysLeft"]
        want_level = "danger" if left <= 2 else "warning"
        ok = bool(row) and row["kind"] == "Pass" and row["id"] == pid and row["workspaceTypeName"] == "Virtual Office" \
            and row["spaceName"] == exp["spaceName"] and row["startDate"] == exp["startDate"] and row["expiryDate"] == exp["expiryDate"] \
            and row["daysLeft"] == left and row["level"] == want_level and row["customerName"] == f"QA EB Customer {RUN}"
        check(f"Virtual Office pass {key}: listed with the pass number, 'Virtual Office', plan name, {want_level}", ok, (row, exp))
    for key in [k for k in BOOKINGS if k not in IN_BOOKINGS]:
        check(f"booking {key}: not listed", fx.bookings[key][1] not in refs, refs.get(fx.bookings[key][1]))
    for key in [k for k in PASSES if k not in IN_PASSES]:
        check(f"pass {key}: not listed", fx.passes[key][1] not in refs, refs.get(fx.passes[key][1]))
    check("every row is within today .. today + 30, days left matches the expiry date",
          all(T <= i["expiryDate"] and 0 <= i["daysLeft"] <= 30 for i in items), [(i["reference"], i["expiryDate"], i["daysLeft"]) for i in items])
    check("soonest expiry first", [i["expiryDate"] for i in items] == sorted(i["expiryDate"] for i in items), [i["expiryDate"] for i in items])
    check("totalCount = all rows (take 100)", d.get("totalCount") == len(items), (d.get("totalCount"), len(items)))
    check("only Desk, Cabin and Virtual Office rows", {i["workspaceTypeName"] for i in items} <= {"Desk", "Cabin", "Virtual Office"}, {i["workspaceTypeName"] for i in items})
    # Every Dev term the card should list is listed (independent SQL over the same rules).
    want = int(one(
        "DECLARE @now datetime2 = SYSUTCDATETIME(); DECLARE @t date = CAST(DATEADD(MINUTE, 330, @now) AS date);"
        " SELECT (SELECT COUNT(*) FROM TRN_Booking b JOIN MST_Workspace w ON w.WorkspaceId=b.WorkspaceId JOIN MST_WorkspaceType ty ON ty.WorkspaceTypeId=w.WorkspaceTypeId"
        "   JOIN MST_User u ON u.UserId=b.CustomerId AND u.IsDeleted=0"
        "   WHERE b.IsDeleted=0 AND b.BillingMonths IS NOT NULL AND b.Status IN (2,3) AND ty.TypeCode<>'MEETING_ROOM' AND b.EndUtc > @now"
        "   AND b.EndUtc <= DATEADD(MINUTE, -330, CAST(DATEADD(DAY, 31, @t) AS datetime2)))"
        " + (SELECT COUNT(*) FROM TRN_CustomerPass p JOIN MST_PassPlan pp ON pp.PassPlanId=p.PassPlanId JOIN MST_User u ON u.UserId=p.CustomerId AND u.IsDeleted=0"
        "   WHERE p.IsDeleted=0 AND p.Status=1 AND pp.PlanCode LIKE 'MEM-VIRTUAL-%' AND p.ValidTo BETWEEN @t AND DATEADD(DAY, 30, @t))"))
    check("count matches an independent SQL over the same rules (Dev's own terms included)", d.get("totalCount") == want, (d.get("totalCount"), want))

    # ---- 3. take, days, location -----------------------------------------------------------------------------
    s, b = get(token=TOK)
    six = (b.get("data") or {}).get("items") or []
    check("default take: 6 rows, the 6 soonest", s == 200 and len(six) == 6 and [i["reference"] for i in six] == [i["reference"] for i in items[:6]],
          [i["reference"] for i in six])
    check("default take: totalCount still counts every row", (b.get("data") or {}).get("totalCount") == len(items))
    s, b = get("?days=7&take=100", token=TOK)
    seven = {i["reference"] for i in (b.get("data") or {}).get("items") or []}
    check("days=7: 7 days left still in, 8 and 30 out",
          s == 200 and fx.bookings["d7"][1] in seven and fx.bookings["d8"][1] not in seven and fx.bookings["d30_cabin"][1] not in seven and b["data"]["windowDays"] == 7,
          (s, sorted(seven)))
    s, b = get("?locationId=2&take=100", token=TOK)
    check("locationId=2 (RR Nagar): the test rows are there", s == 200 and all(fx.bookings[k][1] in {i["reference"] for i in b["data"]["items"]} for k in IN_BOOKINGS))
    s, b = get("?locationId=1&take=100", token=TOK)
    check("locationId=1: none of the RR Nagar rows", s == 200 and all(i["locationId"] == 1 for i in b["data"]["items"])
          and not ({i["reference"] for i in b["data"]["items"]} & set(refs)), (s, b))
    for bad in ["?days=0", "?days=367", "?take=0", "?take=101"]:
        s, b = get(bad, token=TOK)
        check(f"{bad}: 400 validation error", s == 400 and (b.get("errors") or [{}])[0].get("field") in ("days", "take"), (s, b))

    # ---- 4. settings ------------------------------------------------------------------------------------------
    for k in ("Dashboard.ExpiringBookingsWindowDays", "Dashboard.ExpiringBookingsWarnDays"):
        settings_before[k] = one(f"SELECT SettingValue FROM MST_AppSetting WHERE SettingKey={q(k)}")
    sql("UPDATE MST_AppSetting SET SettingValue=N'8' WHERE SettingKey=N'Dashboard.ExpiringBookingsWarnDays';"
        "UPDATE MST_AppSetting SET SettingValue=N'31' WHERE SettingKey=N'Dashboard.ExpiringBookingsWindowDays'")
    print("waiting 62 s for the 60-second settings cache ...", flush=True)
    time.sleep(62)
    s, b = get("?take=100", token=TOK)
    r2 = {i["reference"]: i for i in (b.get("data") or {}).get("items") or []}
    check("settings: window 31 lists the 31-day term; warn 8 makes 8 days left amber",
          s == 200 and b["data"]["windowDays"] == 31 and b["data"]["warnDays"] == 8 and fx.bookings["d31"][1] in r2
          and r2.get(fx.bookings["d8"][1], {}).get("level") == "warning", (s, b.get("data", {}).get("windowDays"), r2.get(fx.bookings["d8"][1])))
    for k, v in settings_before.items():
        sql(f"UPDATE MST_AppSetting SET SettingValue={q(v)} WHERE SettingKey={q(k)}")
    settings_before = {}

    # ---- 5. unchanged endpoints --------------------------------------------------------------------------------
    s, b = api("GET", "/dashboard/admin", token=TOK)
    check("GET /dashboard/admin: 200, same cards as before the test", s == 200 and s0 == 200
          and [c["key"] for c in b["data"]["cards"]] == [c["key"] for c in admin_before["data"]["cards"]], (s, s0))
    s, b = api("GET", f"/bookings?page=1&pageSize=5&from={T}&to={T}&locationId=2", token=TOK)
    check("GET /bookings (Today's Bookings list): 200", s == 200, (s, b))
    s, b = api("GET", f"/bookings/{fx.bookings['d7'][0]}", token=TOK)
    check("GET /bookings/{id} (what a row click opens): 200 with that booking", s == 200 and b["data"]["bookingNumber"] == fx.bookings["d7"][1], (s, b))
finally:
    for k, v in settings_before.items():
        sql(f"UPDATE MST_AppSetting SET SettingValue={q(v)} WHERE SettingKey={q(k)}")
    left = fx.remove() if fx else 0
    n = staff.remove()
    print(f"\ncleanup: fixture rows left {left}; {n} temporary sign-ins (staff + customer) soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if results and all(results) else 1)
