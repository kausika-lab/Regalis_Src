"""booking-start-end-popup kit: test customers, bookings and passes for the e2e and UI checks, LOCAL Dev only.

  signup(run, tag)           the real self-registration (POST /auth/register, code from the SMTP sink, verify):
                             a customer with a complete profile, as the UI needs. Returns (userId, email, password).
                             welcome(uid, 1) then marks the welcome pop-up as already seen, like any existing customer.
  customer(run, tag)         a customer row inserted straight into MST_User (CUSTOMER role, a known password), for the
                             API checks; no mail.
  booking(...)               a TRN_Booking row for that customer, inserted with SQL at the given UTC times (a few random
                             milliseconds are added so UX_Booking_Workspace_Start never clashes with a real booking).
  customer_pass(...)         a TRN_CustomerPass row (day pass or monthly plan, e.g. Virtual Office) at the given dates.
  popup_rows(source, id)     the TRN_BookingPopupSeen rows of one booking / pass as [(kind, origin)].
  cleanup()                  every booking made here -> Cancelled + soft-deleted, every pass -> Cancelled +
                             soft-deleted, their TRN_BookingPopupSeen rows deleted, the customers soft-deleted
                             (inactive, refresh tokens revoked).

Every e-mail address is qa-bp-<run>-<tag>@example.test; booking and pass numbers are QA-BP-<run>-<n>."""
import datetime as dt
import email, glob, os, random, re, time
from email import policy
from qa_accounts import _hash, _password, api, one, q, sql

MAIL = os.environ.get("SINK_MAIL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "customer-portal", "tests", "mail")
IST = dt.timedelta(hours=5, minutes=30)
CUSTOMERS, BOOKINGS, PASSES = [], [], []
_n = [0]


def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def today_ist():
    return (now_utc() + IST).date()


def sqldt(d):
    return d.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def parse(s):
    """API UTC string (…Z) -> naive UTC datetime."""
    return dt.datetime.strptime(s.rstrip("Z")[:23], "%Y-%m-%dT%H:%M:%S.%f")


def mobile():
    return "+919" + str(random.randint(100000000, 999999999))


def signup(run, tag):
    if not os.path.isdir(MAIL):
        raise SystemExit(f"SINK_MAIL_DIR {MAIL} does not exist")
    em = f"qa-bp-{run}-{tag}@example.test"
    pw = _password()
    before = set(glob.glob(os.path.join(MAIL, "*.eml")))
    body = {"fullName": f"QA BP {run} {tag}", "email": em, "mobileNumber": mobile(), "companyName": "QA BP Co",
            "addressLine1": "1 Test Street", "addressLine2": "Test Area", "city": "Bengaluru", "state": "Karnataka",
            "country": "India", "postalCode": "560098", "dateOfBirth": "1990-01-01", "gender": 1,
            "password": pw, "confirmPassword": pw}
    s, b = api("POST", "/auth/register", body)
    if s != 200:
        raise SystemExit(f"register {em}: {s} {b}")
    code = None
    for _ in range(60):
        for f in sorted(set(glob.glob(os.path.join(MAIL, "*.eml"))) - before):
            msg = email.message_from_bytes(open(f, "rb").read(), policy=policy.default)
            if em not in (msg.get("X-Sink-Rcpt", "") + msg.get("To", "")):
                continue
            part = msg.get_body(preferencelist=("plain", "html"))
            m = re.search(r"\b(\d{6})\b", part.get_content() if part else "")
            if m:
                code = m.group(1)
        if code:
            break
        time.sleep(0.5)
    if not code:
        raise SystemExit(f"no sign-up code for {em} in {MAIL}")
    s, b = api("POST", "/auth/verify-otp", {"destination": em, "purpose": "registration", "code": code})
    if s != 200:
        raise SystemExit(f"verify {em}: {s} {b}")
    uid = int(one(f"SELECT UserId FROM MST_User WHERE Email={q(em)} AND IsDeleted=0"))
    CUSTOMERS.append(uid)
    return uid, em, pw


def welcome(uid, shown):
    sql(f"UPDATE MST_User SET WelcomeShown = {1 if shown else 0} WHERE UserId = {uid}")


def customer(run, tag):
    em = f"qa-bp-{run}-{tag}@example.test"
    pw = _password()
    uid = int(one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status,"
        " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted)"
        f" OUTPUT inserted.UserId VALUES (1, {q('QA BP ' + run + ' ' + tag)}, {q(em)}, {q(mobile())}, {q(_hash(pw))}, 1, 0, 1,"
        " 0, 0, SYSUTCDATETIME(), 1, 0)"))
    role = one("SELECT RoleId FROM MST_Role WHERE RoleCode=N'CUSTOMER'")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) VALUES ({uid}, {role}, SYSUTCDATETIME())")
    welcome(uid, 1)
    CUSTOMERS.append(uid)
    return uid, em, pw


def login(em, pw, portal="customer"):
    s, b = api("POST", "/auth/login", {"email": em, "password": pw, "portal": portal})
    if s != 200:
        raise SystemExit(f"login {em}: {s} {b}")
    return b["data"]["accessToken"]


def workspace(code):
    r = sql(f"SELECT WorkspaceId, WorkspaceTypeId, LocationId, WorkspaceName FROM MST_Workspace WHERE WorkspaceCode={q(code)}")
    if not r:
        raise SystemExit(f"workspace {code} missing")
    return int(r[0][0]), int(r[0][1]), int(r[0][2]), r[0][3]


def booking(run, cust, ws_code, start, end, status=2, pay=2, paylater=0, deleted=0):
    """start / end: naive UTC datetimes. Returns (bookingId, startUtc, endUtc) as stored."""
    _n[0] += 1
    ws, wtype, loc, _ = workspace(ws_code)
    jitter = dt.timedelta(milliseconds=random.randint(1, 997))
    s, e = start + jitter, end + jitter
    mins = max(1, int((e - s).total_seconds() // 60))
    bid = int(one(
        "INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
        " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
        " CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)"
        f" OUTPUT inserted.BookingId VALUES ({q(f'QA-BP-{run}-{_n[0]}')}, {cust}, {loc}, {ws}, {wtype}, '{(s + IST).date()}',"
        f" '{sqldt(s)}', '{sqldt(e)}', {mins}, 100, 0, 18, 118, {status}, {pay}, 1, {cust}, SYSUTCDATETIME(), 1, {deleted},"
        f" {118 if pay == 2 else 0}, {paylater})"))
    BOOKINGS.append(bid)
    got = sql(f"SELECT CONVERT(varchar(23), StartUtc, 126), CONVERT(varchar(23), EndUtc, 126) FROM TRN_Booking WHERE BookingId={bid}")[0]
    return bid, parse(got[0]), parse(got[1])


def location_hours(loc=2):
    r = sql(f"SELECT CONVERT(varchar(8), WorkingHoursStart, 108), CONVERT(varchar(8), WorkingHoursEnd, 108) FROM MST_Location WHERE LocationId={loc}")[0]
    return dt.datetime.strptime(r[0], "%H:%M:%S").time(), dt.datetime.strptime(r[1], "%H:%M:%S").time()


def pass_times(vfrom, vto, loc=2):
    """The kit's rule: ValidFrom at the opening time, ValidTo at the closing time (IST) -> UTC."""
    o, c = location_hours(loc)
    s = dt.datetime.combine(vfrom, o) - IST
    e = (dt.datetime.combine(vto, c) if c > o else dt.datetime.combine(vto + dt.timedelta(days=1), dt.time(0))) - IST
    return s, e


def customer_pass(run, cust, plan_id, vfrom, vto, status=1, paid=True, paylater=0, loc=2):
    _n[0] += 1
    ptype = int(one(f"SELECT PassType FROM MST_PassPlan WHERE PassPlanId={plan_id}"))
    pid = int(one(
        "INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo,"
        " GuestCount, Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)"
        f" OUTPUT inserted.CustomerPassId VALUES ({q(f'QA-BP-{run}-{_n[0]}')}, {cust}, {plan_id}, {loc}, {ptype}, SYSUTCDATETIME(),"
        f" '{vfrom}', '{vto}', 0, 100, 18, 118, {status}, SYSUTCDATETIME(), 1, 0, {118 if paid else 0}, {paylater})"))
    PASSES.append(pid)
    return pid


def popup_rows(source, sid):
    st = 1 if source == "booking" else 2
    return [(int(r[0]), int(r[1])) for r in sql(f"SELECT Kind, Origin FROM TRN_BookingPopupSeen WHERE SourceType={st} AND SourceId={sid} ORDER BY Kind")]


def cleanup():
    if BOOKINGS:
        ids = ",".join(map(str, BOOKINGS))
        sql(f"DELETE FROM TRN_BookingPopupSeen WHERE SourceType=1 AND SourceId IN ({ids});"
            f"UPDATE TRN_Booking SET Status=5, IsDeleted=1, DeletedDate=SYSUTCDATETIME(), CancelledUtc=ISNULL(CancelledUtc, SYSUTCDATETIME()),"
            f" CancellationReason=N'QA test data' WHERE BookingId IN ({ids})")
    if PASSES:
        ids = ",".join(map(str, PASSES))
        sql(f"DELETE FROM TRN_BookingPopupSeen WHERE SourceType=2 AND SourceId IN ({ids});"
            f"UPDATE TRN_CustomerPass SET Status=4, IsDeleted=1, DeletedDate=SYSUTCDATETIME() WHERE CustomerPassId IN ({ids})")
    for uid in CUSTOMERS:
        sql(f"UPDATE MST_User SET IsDeleted=1, IsActive=0, Status=2, DeletedDate=SYSUTCDATETIME() WHERE UserId={uid};"
            f"UPDATE TRN_RefreshToken SET RevokedUtc=SYSUTCDATETIME(), RevokedReason=N'QaCleanup' WHERE UserId={uid} AND RevokedUtc IS NULL")
    out = (len(BOOKINGS), len(PASSES), len(CUSTOMERS))
    BOOKINGS.clear(); PASSES.clear(); CUSTOMERS.clear()
    return out
