"""daily-booking-report kit: test bookings and passes around one far-future IST day D, LOCAL Dev only.

D is in 2098 (plus a per-run offset), where Dev has no other bookings, so the counts on D-1, D and D+1 are known
exactly. Several fixtures must start or end at an exact minute (IST midnight) and carry statuses the booking engine
only reaches over time (CheckedIn, Completed, NoShow, Expired), so - as in deploy/expiring-bookings - they are
inserted straight into RegalisWorkSpace_Dev, owned by the run's qa-dbr-cust-<run>@example.test customer (or a
temporary staff account for the "internal" ones), numbered QA-DBR-<run>-<n>, Notes 'QA daily-booking-report <run>',
and DELETED at the end by remove(): they never went through the booking engine, so there is no payment, invoice,
wallet or status history to keep. Passes are numbered QA-DBR-<run>-P<n>; none is marked pay-later (IsPayLater 0),
so the pay-later reminder job never looks at them.

EXPECTED gives, per day offset (-1, 0, +1), the exact counts the report must show for this run's rows alone,
split into bookings and passes per category. One desk booking is made with a hot-desk pass (CustomerPassId), to
prove that a pass is not counted again on a day its own booking already counts."""
from datetime import date, datetime, timedelta, timezone
from qa_accounts import one, q, sql

IST = timezone(timedelta(hours=5, minutes=30))
LOC = 2         # RR Nagar, the active Dev location
OTHER_LOC = 1   # the old, inactive location: only to prove the location filter

# Workspaces (Dev, location 2): 1-5 hot desks, 9 dedicated desk, 13-14 cabins, 19 meeting room.
# key: (workspace, type id override or None, status, start (day offset, "HH:MM" IST), end (day offset, "HH:MM" IST),
#       owner "cust" | "staff", IsDeleted, location)
# BookingStatus: 1 Pending, 2 Confirmed, 3 CheckedIn, 4 Completed, 5 Cancelled, 6 Expired, 7 NoShow
BOOKINGS = {
    "desk_day":        (1, None, 2, (0, "10:00"), (0, "12:00"), "cust", 0, LOC),    # D
    "desk_month":      (9, None, 2, (-15, "08:00"), (15, "21:00"), "cust", 0, LOC), # D-1, D, D+1 (monthly)
    "desk_start_0000": (2, None, 2, (0, "00:00"), (0, "01:00"), "cust", 0, LOC),    # D (starts at IST midnight)
    "desk_end_0000":   (3, None, 2, (-1, "22:00"), (0, "00:00"), "cust", 0, LOC),   # D-1 only (ends at IST midnight)
    "desk_end_0001":   (4, None, 2, (-1, "23:00"), (0, "00:01"), "cust", 0, LOC),   # D-1, D
    "desk_next":       (5, None, 2, (1, "00:00"), (1, "02:00"), "cust", 0, LOC),    # D+1
    "desk_prev":       (1, None, 2, (-1, "10:00"), (-1, "12:00"), "cust", 0, LOC),  # D-1
    "x_pending":       (2, None, 1, (0, "13:00"), (0, "14:00"), "cust", 0, LOC),    # never
    "x_cancelled":     (3, None, 5, (0, "13:00"), (0, "14:00"), "cust", 0, LOC),    # never
    "x_expired":       (4, None, 6, (0, "13:00"), (0, "14:00"), "cust", 0, LOC),    # never
    "desk_checkedin":  (5, None, 3, (0, "14:00"), (0, "15:00"), "cust", 0, LOC),    # D
    "desk_completed":  (1, None, 4, (0, "15:00"), (0, "16:00"), "cust", 0, LOC),    # D
    "desk_noshow":     (2, None, 7, (0, "16:00"), (0, "17:00"), "cust", 0, LOC),    # D
    "x_deleted":       (3, None, 2, (0, "17:00"), (0, "18:00"), "cust", 1, LOC),    # never (soft-deleted)
    "desk_internal":   (4, None, 2, (0, "18:00"), (0, "19:00"), "staff", 0, LOC),   # D, only with includeInternal
    "desk_other_loc":  (5, None, 2, (0, "11:00"), (0, "12:00"), "cust", 0, OTHER_LOC),  # D, all locations only
    "cabin_quarter":   (13, None, 2, (-40, "08:00"), (50, "21:00"), "cust", 0, LOC),  # D-1, D, D+1
    "x_cabin_cancel":  (14, None, 5, (0, "10:00"), (0, "12:00"), "cust", 0, LOC),   # never
    "mr_morning":      (19, None, 2, (0, "10:00"), (0, "11:00"), "cust", 0, LOC),   # D
    "mr_late":         (19, None, 2, (0, "23:00"), (1, "00:00"), "cust", 0, LOC),   # D only
    "x_mr_pending":    (19, None, 1, (0, "12:00"), (0, "13:00"), "cust", 0, LOC),   # never
    "vo_booking":      (1, 4, 2, (0, "09:00"), (0, "09:30"), "cust", 0, LOC),       # D, as Virtual (type VIRTUAL_WORKSPACE)
    "desk_with_pass":  (9, None, 2, (0, "12:00"), (0, "13:00"), "cust", 0, LOC),    # D, made with pass hot_linked (CustomerPassId)
}
LINKED = {"desk_with_pass": "hot_linked"}   # booking key -> the pass it was made with

# key: (plan code, status, ValidFrom offset, ValidTo offset, fully paid, owner)
# CustomerPassStatus: 1 Active, 2 Used, 3 Expired, 4 Cancelled, 5 AwaitingPayment
PASSES = {
    "vo_active":      ("MEM-VIRTUAL-1M", 1, -10, 20, True, "cust"),   # Virtual D-1, D, D+1
    "vo_used":        ("MEM-VIRTUAL-1M", 2, -5, 0, True, "cust"),     # Virtual D-1, D
    "vo_exp_paid":    ("MEM-VIRTUAL-3M", 3, -30, 0, True, "cust"),    # Virtual D-1, D (expired, was paid)
    "x_vo_exp_unpaid": ("MEM-VIRTUAL-1M", 3, -30, 0, False, "cust"),  # never (expired unpaid)
    "x_vo_awaiting":  ("MEM-VIRTUAL-1M", 5, -5, 5, False, "cust"),    # never
    "x_vo_cancelled": ("MEM-VIRTUAL-1M", 4, -5, 5, True, "cust"),     # never
    "vo_next":        ("MEM-VIRTUAL-1M", 1, 1, 30, True, "cust"),     # Virtual D+1
    "vo_before":      ("MEM-VIRTUAL-1M", 1, -30, -1, True, "cust"),   # Virtual D-1
    "vo_internal":    ("MEM-VIRTUAL-1M", 1, -5, 5, True, "staff"),    # Virtual D-1, D, D+1 only with includeInternal
    "day_d":          ("DAYPASS-1", 1, 0, 0, True, "cust"),           # Desk D (a day pass)
    "day_used_prev":  ("DAYPASS-1", 2, -1, -1, True, "cust"),         # Desk D-1 (a used day pass)
    "hot_month":      ("MEM-HOT-1M", 1, -10, 20, True, "cust"),       # Desk D-1, D, D+1 (hot-desk membership)
    "ded_exp_paid":   ("MEM-DEDICATED-1M", 3, -29, 0, True, "cust"),  # Desk D-1, D (dedicated desk, expired, was paid)
    "x_hot_awaiting": ("MEM-HOT-1M", 5, -5, 5, False, "cust"),        # never
    "x_hot_cancelled": ("MEM-HOT-1M", 4, -5, 5, True, "cust"),        # never
    "x_hot_exp_unpaid": ("MEM-HOT-1M", 3, -29, 0, False, "cust"),     # never
    "cabin_mem":      ("MEM-CABIN4-1M", 1, -5, 5, True, "cust"),      # Cabin D-1, D, D+1 (cabin membership)
    "hot_internal":   ("MEM-HOT-1M", 1, -5, 5, True, "staff"),        # Desk D-1, D, D+1 only with includeInternal
    "hot_linked":     ("MEM-HOT-1M", 1, -1, 1, True, "cust"),         # Desk D-1, D+1; NOT D (its own booking desk_with_pass counts there)
}

# Exact counts for this run's rows: offset -> {field: count}. "all" = every location, internal left out.
SPLIT = ["desk", "deskBookings", "deskPasses", "cabin", "cabinBookings", "cabinPasses", "meetingRoom",
         "virtualOffice", "virtualOfficeBookings", "virtualOfficePasses", "other", "otherBookings", "otherPasses", "total"]


def _c(db=0, dp=0, cb=0, cp=0, mr=0, vb=0, vp=0, ob=0, op=0):
    return {"desk": db + dp, "deskBookings": db, "deskPasses": dp, "cabin": cb + cp, "cabinBookings": cb, "cabinPasses": cp,
            "meetingRoom": mr, "virtualOffice": vb + vp, "virtualOfficeBookings": vb, "virtualOfficePasses": vp,
            "other": ob + op, "otherBookings": ob, "otherPasses": op, "total": db + dp + cb + cp + mr + vb + vp + ob + op}


EXPECTED = {
    # bookings: desk_month, desk_end_0000, desk_end_0001, desk_prev | cabin_quarter
    # passes: day_used_prev, hot_month, ded_exp_paid, hot_linked | cabin_mem | vo_active, vo_used, vo_exp_paid, vo_before
    -1: _c(db=4, dp=4, cb=1, cp=1, mr=0, vb=0, vp=4),
    # bookings: day, month, start_0000, end_0001, checkedin, completed, noshow, other_loc, desk_with_pass | cabin_quarter |
    #           mr_morning, mr_late | vo_booking;  passes: day_d, hot_month, ded_exp_paid | cabin_mem | vo_active, vo_used, vo_exp_paid
    0: _c(db=9, dp=3, cb=1, cp=1, mr=2, vb=1, vp=3),
    # bookings: desk_month, desk_next | cabin_quarter;  passes: hot_month, hot_linked | cabin_mem | vo_active, vo_next
    1: _c(db=2, dp=2, cb=1, cp=1, mr=0, vb=0, vp=2),
}
EXPECTED_LOC2_D = _c(db=8, dp=3, cb=1, cp=1, mr=2, vb=1, vp=3)       # D at location 2: desk_other_loc left out
EXPECTED_INTERNAL_D = _c(db=10, dp=4, cb=1, cp=1, mr=2, vb=1, vp=4)  # D with includeInternal: + desk_internal, hot_internal, vo_internal


def target_day(run):
    """A far-future IST day, different per run, so runs never see each other's rows."""
    return date(2098, 1, 1) + timedelta(days=int(run) % 300)


def _utc(d, hhmm):
    hh, mm = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Fixtures:
    def __init__(self, run, customer_id, staff_id, creator_id):
        self.run, self.cust, self.staff, self.creator = run, customer_id, staff_id, creator_id
        self.day = target_day(run)
        self.note = f"QA daily-booking-report {run}"
        self.prefix = f"QA-DBR-{run}-"

    def seed(self):
        plans = dict((r[0], int(r[1])) for r in sql("SELECT PlanCode, PassPlanId FROM MST_PassPlan"))
        self.pass_ids = {}
        for n, (key, (code, status, fo, to, paid, owner)) in enumerate(PASSES.items(), start=1):
            vf, vt = self.day + timedelta(days=fo), self.day + timedelta(days=to)
            cust = self.cust if owner == "cust" else self.staff
            self.pass_ids[key] = int(one(
                "INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount,"
                " Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, IsPayLater, AmountPaid)"
                f" OUTPUT inserted.CustomerPassId VALUES ({q(self.prefix + 'P' + str(n))}, {cust}, {plans[code]}, {LOC}, {1 if code.startswith('DAYPASS') else 2}, SYSUTCDATETIME(), '{vf.isoformat()}',"
                f" '{vt.isoformat()}', 0, 1000, 180, 1180, {status}, SYSUTCDATETIME(), 1, 0, 0, {1180 if paid else 0})"))
        types = dict((int(r[0]), int(r[1])) for r in sql("SELECT WorkspaceId, WorkspaceTypeId FROM MST_Workspace"))
        for n, (key, (ws, type_override, status, (so, st), (eo, et), owner, deleted, loc)) in enumerate(BOOKINGS.items(), start=1):
            s_day, e_day = self.day + timedelta(days=so), self.day + timedelta(days=eo)
            s_utc, e_utc = _utc(s_day, st), _utc(e_day, et)
            cust = self.cust if owner == "cust" else self.staff
            type_id = type_override or types[ws]
            months = 1 if key in ("desk_month", "cabin_quarter") else None
            pass_id = self.pass_ids[LINKED[key]] if key in LINKED else None
            sql("INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
                " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
                " Notes, CreatedDate, IsActive, IsDeleted, BillingMonths, AmountPaid, IsPayLater, CustomerPassId)"
                f" VALUES ({q(self.prefix + str(n))}, {cust}, {loc}, {ws}, {type_id}, '{s_day.isoformat()}', '{s_utc}', '{e_utc}',"
                f" DATEDIFF(MINUTE, '{s_utc}', '{e_utc}'), 1000, 0, 180, 1180, {status}, 2, {3 if pass_id else 2}, {self.creator}, {q(self.note)}, SYSUTCDATETIME(), 1, {deleted},"
                f" {months if months else 'NULL'}, 1180, 0, {pass_id if pass_id else 'NULL'})")
        return self

    def remove(self):
        """Deletes this run's fixture rows (they never went through the booking engine; see the module doc)."""
        like = q(self.prefix + "%")
        sql(f"DELETE FROM TRN_Booking WHERE Notes={q(self.note)} AND BookingNumber LIKE {like};"
            f"DELETE FROM TRN_CustomerPass WHERE PassNumber LIKE {like}")
        return int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE BookingNumber LIKE {like}") or 0) + \
            int(one(f"SELECT COUNT(*) FROM TRN_CustomerPass WHERE PassNumber LIKE {like}") or 0)


# An independent count in plain SQL (does not use the API's code), for any IST day, location and internal flag.
# Same rules as the README: booking statuses 2,3,4,7 overlapping the IST day, by MST_WorkspaceType.TypeCode; passes
# Active / Used / Expired-and-paid with ValidFrom <= day <= ValidTo, by plan code prefix, not counted on a day their own
# counted booking covers; internal = the customer is not a (live) customer account.
def sql_counts(day, location_id=None, include_internal=False):
    loc_b = f" AND b.LocationId={int(location_id)}" if location_id else ""
    loc_p = f" AND p.LocationId={int(location_id)}" if location_id else ""
    cust_b = "" if include_internal else " AND EXISTS (SELECT 1 FROM MST_User u WHERE u.UserId=b.CustomerId AND u.UserType=1 AND u.IsDeleted=0)"
    cust_p = "" if include_internal else " AND EXISTS (SELECT 1 FROM MST_User u WHERE u.UserId=p.CustomerId AND u.UserType=1 AND u.IsDeleted=0)"
    d = day.isoformat()
    bounds = f"DECLARE @s datetime2 = DATEADD(MINUTE, -330, CAST('{d}' AS datetime2)); DECLARE @e datetime2 = DATEADD(DAY, 1, @s);"
    rows = sql(bounds +
        " SELECT CASE t.TypeCode WHEN 'DESK' THEN 'desk' WHEN 'CABIN' THEN 'cabin' WHEN 'MEETING_ROOM' THEN 'mr' WHEN 'VIRTUAL_WORKSPACE' THEN 'vo' ELSE 'other' END, COUNT(*)"
        " FROM TRN_Booking b LEFT JOIN MST_WorkspaceType t ON t.WorkspaceTypeId=b.WorkspaceTypeId"
        f" WHERE b.IsDeleted=0 AND b.Status IN (2,3,4,7) AND b.StartUtc < @e AND @s < b.EndUtc{loc_b}{cust_b}"
        " GROUP BY CASE t.TypeCode WHEN 'DESK' THEN 'desk' WHEN 'CABIN' THEN 'cabin' WHEN 'MEETING_ROOM' THEN 'mr' WHEN 'VIRTUAL_WORKSPACE' THEN 'vo' ELSE 'other' END")
    bk = {r[0]: int(r[1]) for r in rows}
    cat = ("CASE WHEN pp.PlanCode LIKE 'MEM-VIRTUAL-%' THEN 'vo' WHEN pp.PlanCode LIKE 'DAYPASS-%' OR pp.PlanCode LIKE 'MEM-HOT-%' OR pp.PlanCode LIKE 'MEM-DEDICATED-%' THEN 'desk'"
           " WHEN pp.PlanCode LIKE 'MEM-CABIN%' THEN 'cabin' ELSE 'other' END")
    rows = sql(bounds +
        f" SELECT {cat}, COUNT(*) FROM TRN_CustomerPass p JOIN MST_PassPlan pp ON pp.PassPlanId=p.PassPlanId"
        " WHERE p.IsDeleted=0 AND (p.Status IN (1,2) OR (p.Status=3 AND p.AmountPaid >= p.TotalAmount))"
        f" AND p.ValidFrom <= '{d}' AND p.ValidTo >= '{d}'{loc_p}{cust_p}"
        " AND NOT EXISTS (SELECT 1 FROM TRN_Booking x WHERE x.IsDeleted=0 AND x.CustomerPassId=p.CustomerPassId AND x.Status IN (2,3,4,7) AND x.StartUtc < @e AND @s < x.EndUtc)"
        f" GROUP BY {cat}")
    ps = {r[0]: int(r[1]) for r in rows}
    return _c(db=bk.get("desk", 0), dp=ps.get("desk", 0), cb=bk.get("cabin", 0), cp=ps.get("cabin", 0), mr=bk.get("mr", 0),
              vb=bk.get("vo", 0), vp=ps.get("vo", 0), ob=bk.get("other", 0), op=ps.get("other", 0))
