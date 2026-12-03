"""booking-detail-link kit: test customers, bookings and notifications for the e2e and UI checks, LOCAL Dev only.
(Pattern copied from deploy/booking-start-end-popup/tests/bp_fixtures.py.)

  customer(run, tag)        a CUSTOMER inserted straight into MST_User with a complete profile (address, city, state,
                            country, postal code, gender, date of birth, mobile), a random in-memory password, the
                            welcome pop-up already seen. No mail is sent. Returns (userId, email, password).
  booking(...)              a TRN_Booking row at the given UTC times (a few random milliseconds added so
                            UX_Booking_Workspace_Start never clashes with a real booking). Amounts are given by the
                            caller. Book about ten days ahead so no start / end pop-up fires and real data is untouched.
  notification(...)         a TRN_Notification "Booking confirmed" row for that customer, ActionLabel "View booking",
                            ActionRoute "/bookings/{id}", exactly as the API writes them; or any label / route given.
  cleanup()                 bookings -> Cancelled + soft-deleted (pop-up rows deleted), notifications soft-deleted,
                            customers soft-deleted (inactive, refresh tokens revoked). Side effect left behind: the Wi-Fi
                            job's TRN_WifiAccess rows for the confirmed bookings, revoked (Status 5) on cancellation; their
                            "Wi-Fi access has ended" notifications are swept on the next run.

Every e-mail address is qa-bd-<run>-<tag>@example.test; booking numbers are QA-BD-<run>-<n>."""
import datetime as dt
import random
from qa_accounts import _hash, _password, api, one, q, sql

IST = dt.timedelta(hours=5, minutes=30)
CUSTOMERS, BOOKINGS, NOTES = [], [], []
_n = [0]


def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def today_ist():
    return (now_utc() + IST).date()


def sqldt(d):
    return d.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def parse(s):
    s = s.rstrip("Z")
    if "." not in s:
        s += ".000"
    return dt.datetime.strptime(s[:23], "%Y-%m-%dT%H:%M:%S.%f")


def mobile():
    return "+919" + str(random.randint(100000000, 999999999))


def customer(run, tag):
    em = f"qa-bd-{run}-{tag}@example.test"
    pw = _password()
    uid = int(one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, CompanyName, IsEmailVerified, IsMobileVerified,"
        " Status, FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, AddressLine1, AddressLine2, City, State,"
        " Country, PostalCode, Gender, DateOfBirth, WelcomeShown)"
        f" OUTPUT inserted.UserId VALUES (1, {q('QA BD ' + run + ' ' + tag)}, {q(em)}, {q(mobile())}, {q(_hash(pw))}, N'QA BD Co', 1, 0,"
        " 1, 0, 0, SYSUTCDATETIME(), 1, 0, N'1 Test Street', N'Test Area', N'Bengaluru', N'Karnataka', N'India', N'560098', 1,"
        " '1990-01-01', 1)"))
    role = one("SELECT RoleId FROM MST_Role WHERE RoleCode=N'CUSTOMER'")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) VALUES ({uid}, {role}, SYSUTCDATETIME())")
    CUSTOMERS.append(uid)
    return uid, em, pw


def login(em, pw, portal="customer"):
    s, b = api("POST", "/auth/login", {"email": em, "password": pw, "portal": portal})
    if s != 200:
        raise SystemExit(f"login {em}: {s} {b}")
    return b["data"]["accessToken"]


def workspace(code):
    r = sql(f"SELECT w.WorkspaceId, w.WorkspaceTypeId, w.LocationId, w.WorkspaceName, t.TypeName FROM MST_Workspace w"
            f" JOIN MST_WorkspaceType t ON t.WorkspaceTypeId=w.WorkspaceTypeId WHERE w.WorkspaceCode={q(code)}")
    if not r:
        raise SystemExit(f"workspace {code} missing")
    return int(r[0][0]), int(r[0][1]), int(r[0][2]), r[0][3], r[0][4]


def booking(run, cust, ws_code, start, end, base=100.0, tax=18.0, status=2, pay=2, paylater=0, paid=None):
    """start / end: naive UTC datetimes. total = base + tax. Returns (bookingId, number, startUtc, endUtc) as stored."""
    _n[0] += 1
    ws, wtype, loc, _, _ = workspace(ws_code)
    jitter = dt.timedelta(milliseconds=random.randint(1, 997))
    s, e = start + jitter, end + jitter
    mins = max(1, int((e - s).total_seconds() // 60))
    total = round(base + tax, 2)
    if paid is None:
        paid = total if pay == 2 else 0
    num = f"QA-BD-{run}-{_n[0]}"
    bid = int(one(
        "INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
        " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
        " CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)"
        f" OUTPUT inserted.BookingId VALUES ({q(num)}, {cust}, {loc}, {ws}, {wtype}, '{(s + IST).date()}',"
        f" '{sqldt(s)}', '{sqldt(e)}', {mins}, {base}, 0, {tax}, {total}, {status}, {pay}, 1, {cust}, SYSUTCDATETIME(), 1, 0,"
        f" {paid}, {paylater})"))
    BOOKINGS.append(bid)
    got = sql(f"SELECT CONVERT(varchar(23), StartUtc, 126), CONVERT(varchar(23), EndUtc, 126) FROM TRN_Booking WHERE BookingId={bid}")[0]
    return bid, num, parse(got[0]), parse(got[1])


def notification(cust, title, message, label, route, ref_type=None, ref_id=None):
    nid = int(one(
        "INSERT INTO TRN_Notification (UserId, Audience, Title, Message, Category, Priority, ReferenceType, ReferenceId, ActionLabel,"
        " ActionRoute, IsRead, SentUtc, CreatedBy, CreatedDate, IsActive, IsDeleted)"
        f" OUTPUT inserted.NotificationId VALUES ({cust}, 1, {q(title)}, {q(message)}, 1, 2,"
        f" {q(ref_type) if ref_type else 'NULL'}, {ref_id if ref_id else 'NULL'}, {q(label)}, {q(route)}, 0, SYSUTCDATETIME(), {cust},"
        " SYSUTCDATETIME(), 1, 0)"))
    NOTES.append(nid)
    return nid


def booking_note(cust, bid, num):
    return notification(cust, "Booking confirmed", f"{num}: QA booking-detail-link fixture.", "View booking", f"/bookings/{bid}", "Booking", bid)


def cleanup():
    if BOOKINGS:
        ids = ",".join(map(str, BOOKINGS))
        sql(f"DELETE FROM TRN_BookingPopupSeen WHERE SourceType=1 AND SourceId IN ({ids});"
            f"UPDATE TRN_Booking SET Status=5, IsDeleted=1, DeletedDate=SYSUTCDATETIME(), CancelledUtc=ISNULL(CancelledUtc, SYSUTCDATETIME()),"
            f" CancellationReason=N'QA test data' WHERE BookingId IN ({ids})")
    if NOTES:
        ids = ",".join(map(str, NOTES))
        sql(f"UPDATE TRN_Notification SET IsDeleted=1, IsActive=0, DeletedDate=SYSUTCDATETIME() WHERE NotificationId IN ({ids})")
    for uid in CUSTOMERS:
        sql(f"UPDATE MST_User SET IsDeleted=1, IsActive=0, Status=2, DeletedDate=SYSUTCDATETIME() WHERE UserId={uid};"
            f"UPDATE TRN_Notification SET IsDeleted=1, IsActive=0, DeletedDate=SYSUTCDATETIME() WHERE UserId={uid} AND IsDeleted=0;"
            f"UPDATE TRN_RefreshToken SET RevokedUtc=SYSUTCDATETIME(), RevokedReason=N'QaCleanup' WHERE UserId={uid} AND RevokedUtc IS NULL")
    # The Wi-Fi kit's job grants Wi-Fi for confirmed desk / meeting-room bookings and, once the cleanup above cancels
    # them, revokes it and writes "Your Wi-Fi access has ended" for the customer a few seconds later. Those arrive after
    # this cleanup, so each run also soft-deletes any left on earlier runs' (already soft-deleted) qa-bd customers.
    sql("UPDATE TRN_Notification SET IsDeleted=1, IsActive=0, DeletedDate=SYSUTCDATETIME() WHERE IsDeleted=0 AND UserId IN"
        " (SELECT UserId FROM MST_User WHERE Email LIKE N'qa-bd-%@example.test' AND IsDeleted=1)")
    out = (len(BOOKINGS), len(NOTES), len(CUSTOMERS))
    BOOKINGS.clear(); NOTES.clear(); CUSTOMERS.clear()
    return out
