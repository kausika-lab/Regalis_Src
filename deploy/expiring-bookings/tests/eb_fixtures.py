"""expiring-bookings kit: test bookings and passes for the e2e and UI checks, LOCAL Dev only.

The terms must end a set number of days from today, and most of them must have started in the past, which the
booking API rightly refuses. So they are inserted straight into RegalisWorkSpace_Dev, owned by the run's own
qa-eb-cust-<run>@example.test customer, numbered REG-9<run><n> / MEM-9<run><n> (far above the Dev sequences),
and DELETED again at the end by remove(): they are test fixtures that never went through the booking engine,
so there is no payment, invoice, wallet or status history to keep. Rows carry Notes 'QA expiring-bookings <run>'.

Days below are "days left" counted from today's IST date. A term's expiry date is its last IST day: a monthly
booking ends at 21:00 IST that day (EndUtc), like the Dev monthly bookings."""
from datetime import datetime, timedelta, timezone
from qa_accounts import one, q, sql

IST = timezone(timedelta(hours=5, minutes=30))
LOC = 2  # RR Nagar, the active Dev location

# key: (days left, workspace id, status, billing months, ends at IST midnight instead of 21:00)
# Workspaces: 1-5 hot desks, 9-12 dedicated desks, 13-15 cabins, 19 meeting room (Dev, location 2).
BOOKINGS = {
    "d0":         (0, 1, 2, 1, True),     # last day today, EndUtc = tomorrow 00:00 IST (exclusive end)  -> in, danger, "Ends today"
    "d1_in":      (1, 9, 3, 1, False),    # CheckedIn                                                   -> in, danger
    "d2_cabin":   (2, 13, 2, 3, False),   # Cabin, 3 months                                             -> in, danger
    "d3":         (3, 2, 2, 1, False),    #                                                             -> in, warning
    "d7":         (7, 3, 2, 1, False),    #                                                             -> in, warning
    "d8":         (8, 4, 2, 1, False),    #                                                             -> in, neutral
    "d30_cabin":  (30, 14, 2, 1, False),  #                                                             -> in, neutral
    "d31":        (31, 5, 2, 1, False),   # one day past the window                                     -> out
    "x_pending":  (5, 10, 1, 1, False),   # Pending hold                                                -> out
    "x_cancel":   (5, 11, 5, 1, False),   # Cancelled                                                   -> out
    "x_expired":  (5, 12, 6, 1, False),   # Expired                                                     -> out
    "x_hourly":   (5, 12, 2, None, False),  # an ordinary desk booking (no BillingMonths)               -> out
    "x_meeting":  (5, 19, 2, 1, False),   # Meeting Room (even with BillingMonths set)                  -> out
    "x_ended":    (-1, 15, 2, 1, False),  # ended yesterday, still Confirmed                            -> out
}
IN_BOOKINGS = ["d0", "d1_in", "d2_cabin", "d3", "d7", "d8", "d30_cabin"]

# key: (days left, plan code, status)   CustomerPassStatus: 1 Active, 4 Cancelled, 5 AwaitingPayment
PASSES = {
    "vo0":       (0, "MEM-VIRTUAL-1M", 1),   # -> in, danger
    "vo4":       (4, "MEM-VIRTUAL-3M", 1),   # -> in, warning
    "x_vo_pay":  (4, "MEM-VIRTUAL-1M", 5),   # awaiting payment -> out
    "x_vo_can":  (4, "MEM-VIRTUAL-1M", 4),   # cancelled        -> out
    "x_vo31":    (31, "MEM-VIRTUAL-1M", 1),  # past the window  -> out
    "x_hot":     (4, "MEM-HOT-1M", 1),       # hot-desk membership, not a Virtual Office -> out
}
IN_PASSES = ["vo0", "vo4"]


def today_ist():
    return datetime.now(IST).date()


def _utc(d, hh, mm):
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Fixtures:
    def __init__(self, run, customer_id, staff_id):
        self.run, self.cust, self.staff = run, customer_id, staff_id
        self.bookings, self.passes = {}, {}   # key -> (id, reference, expected dict)
        self.note = f"QA expiring-bookings {run}"

    def seed(self):
        t = today_ist()
        types = dict((int(r[0]), (int(r[1]), r[2], r[3])) for r in sql(
            "SELECT w.WorkspaceId, w.WorkspaceTypeId, w.WorkspaceName, ty.TypeName FROM MST_Workspace w JOIN MST_WorkspaceType ty ON ty.WorkspaceTypeId=w.WorkspaceTypeId"))
        for n, (key, (left, ws, status, months, midnight)) in enumerate(BOOKINGS.items(), start=1):
            last = t + timedelta(days=left)
            start = last - timedelta(days=29 if (months or 0) <= 1 else 89)
            if months is None:
                start, last = t + timedelta(days=left), t + timedelta(days=left)
            s_utc = _utc(start, 8, 0) if months is not None else _utc(start, 10, 0)
            e_utc = _utc(last + timedelta(days=1), 0, 0) if midnight else (_utc(last, 21, 0) if months is not None else _utc(last, 11, 0))
            ref = f"REG-9{self.run}{n:02d}"[:12]
            type_id = types[ws][0]
            bid = one(
                "INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
                " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
                " Notes, CreatedDate, IsActive, IsDeleted, BillingMonths, AmountPaid, IsPayLater)"
                f" OUTPUT inserted.BookingId VALUES ({q(ref)}, {self.cust}, {LOC}, {ws}, {type_id}, '{start.isoformat()}', '{s_utc}', '{e_utc}',"
                f" DATEDIFF(MINUTE, '{s_utc}', '{e_utc}'), 1000, 0, 180, 1180, {status}, 2, 2, {self.staff}, {q(self.note)}, SYSUTCDATETIME(), 1, 0,"
                f" {months if months is not None else 'NULL'}, 0, 0)")
            self.bookings[key] = (int(bid), ref, {"startDate": start.isoformat(), "expiryDate": last.isoformat(), "daysLeft": left,
                                                 "workspaceTypeName": types[ws][2], "spaceName": types[ws][1]})
        plans = dict((r[0], (int(r[1]), r[2])) for r in sql("SELECT PlanCode, PassPlanId, PlanName FROM MST_PassPlan"))
        for n, (key, (left, code, status)) in enumerate(PASSES.items(), start=1):
            last = t + timedelta(days=left)
            start = last - timedelta(days=29)
            ref = f"MEM-9{self.run}{n:02d}"[:12]
            pid = one(
                "INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount,"
                " Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, IsPayLater, AmountPaid)"
                f" OUTPUT inserted.CustomerPassId VALUES ({q(ref)}, {self.cust}, {plans[code][0]}, {LOC}, 2, SYSUTCDATETIME(), '{start.isoformat()}',"
                f" '{last.isoformat()}', 0, 1000, 180, 1180, {status}, SYSUTCDATETIME(), 1, 0, {1 if status == 5 else 0}, 0)")
            self.passes[key] = (int(pid), ref, {"startDate": start.isoformat(), "expiryDate": last.isoformat(), "daysLeft": left,
                                               "workspaceTypeName": "Virtual Office", "spaceName": plans[code][1]})
        return self

    def remove(self):
        """Deletes this run's fixture rows (they never went through the booking engine; see the module doc)."""
        sql(f"DELETE FROM TRN_Booking WHERE CustomerId={int(self.cust)} AND Notes={q(self.note)};"
            f"DELETE FROM TRN_CustomerPass WHERE CustomerId={int(self.cust)} AND PassNumber LIKE {q('MEM-9' + self.run + '%')}")
        left = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE Notes={q(self.note)}") or 0) + \
            int(one(f"SELECT COUNT(*) FROM TRN_CustomerPass WHERE PassNumber LIKE {q('MEM-9' + self.run + '%')}") or 0)
        return left
