"""booking-start-end-popup kit (1 Dec 2026): API checks, LOCAL Dev only.
API http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev on localhost\\SQLEXPRESS2025.
No mail is sent by these checks (customers, bookings and passes are inserted with SQL), but the script still stops
when no SMTP sink answers on 127.0.0.1:2525, so the API is known to be on the sink.

  1  database: TRN_BookingPopupSeen with its unique key; setting Booking.PopupEndedShowDays = 7; release settling:
     every booking / pass whose start or end was reached before the migration has its row (Origin 2)
  2  no token: 401 on both endpoints; staff: 403 on both, nothing written
  3  due list, all types and statuses: started while running (desk, dedicated desk, checked-in, pay-later confirmed,
     day pass); ended within 7 days (meeting room, cabin 6 days ago, completed, paid expired Virtual Office plan);
     nothing for: Cancelled, Pending, Expired, NoShow, soft-deleted, ended 8 days ago, not yet started,
     unpaid expired pass, pass awaiting payment, cancelled pass, pass ended 10 days ago
  4  exact times: bookings use StartUtc / EndUtc; passes the centre's opening / closing time (IST); oldest first;
     names and references; nextAtUtc = the next start or end within 24 h
  5  missed start then the end passed: only "ended" (never both)
  6  reading does not consume; seen -> 200, gone, row Origin 1; seen again harmless; once only after a new sign-in
  7  seen refused: not reached yet (422), bad kind / source (400), another customer's booking (404, nothing written)
  8  live: a booking that starts ~70 s later is not due, nextAtUtc points at its start, and it is due once reached
  9  unchanged: /customer/welcome, /bookings/my?tab=upcoming, /passes/my, /auth/me answer 200 as before

Creates qa-bp-<run>-*@example.test customers with bookings / passes; at the end the bookings and passes are cancelled
and soft-deleted, their pop-up rows deleted and the customers soft-deleted. Sign-ins: qa_accounts.py."""
import datetime as dt
import os, random, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, sink_up, sql
import bp_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(10000, 99999))
results = []
H, D, M = dt.timedelta(hours=1), dt.timedelta(days=1), dt.timedelta(minutes=1)


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def due(tok):
    s, b = api("GET", "/customer/booking-popups", token=tok)
    return s, (b.get("data") or {}) if isinstance(b, dict) else {}


def keys(data):
    return [(i["source"], i["bookingId"], i["kind"]) for i in data.get("items", [])]


def seen(tok, bid, kind, source="booking"):
    return api("POST", "/customer/booking-popups/seen", {"bookingId": bid, "kind": kind, "source": source}, token=tok)


def close(a, b, tol=1.0):
    return a is not None and b is not None and abs((a - b).total_seconds()) <= tol


if not sink_up():
    raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
print(f"run {RUN}", flush=True)
try:
    # ---- 1 database -------------------------------------------------------------------------------------------
    check("1.1 TRN_BookingPopupSeen exists", one("SELECT OBJECT_ID(N'dbo.TRN_BookingPopupSeen')") not in (None, "NULL"))
    ux = sql("SELECT i.is_unique, STRING_AGG(c.name, ',') WITHIN GROUP (ORDER BY ic.key_ordinal) FROM sys.indexes i"
             " JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id JOIN sys.columns c ON c.object_id=ic.object_id"
             " AND c.column_id=ic.column_id WHERE i.name=N'UX_BookingPopupSeen_Source_Kind' GROUP BY i.is_unique")
    check("1.2 unique (SourceType, SourceId, Kind)", ux == [["1", "SourceType,SourceId,Kind"]], ux)
    check("1.3 setting Booking.PopupEndedShowDays = 7", one("SELECT SettingValue FROM MST_AppSetting WHERE SettingKey=N'Booking.PopupEndedShowDays' AND IsDeleted=0") == "7")
    mig = one("SELECT CONVERT(varchar(23), MIN(SeenUtc), 126) FROM TRN_BookingPopupSeen WHERE Origin=2")
    miss_b = one(f"SELECT COUNT(*) FROM TRN_Booking b WHERE b.CreatedDate < '{mig}' AND ((b.StartUtc <= '{mig}' AND NOT EXISTS (SELECT 1 FROM TRN_BookingPopupSeen s"
                 " WHERE s.SourceType=1 AND s.SourceId=b.BookingId AND s.Kind=1)) OR (b.EndUtc <= '" + mig + "' AND NOT EXISTS (SELECT 1 FROM TRN_BookingPopupSeen s"
                 " WHERE s.SourceType=1 AND s.SourceId=b.BookingId AND s.Kind=2)))")
    check(f"1.4 release settling: every older booking already started / ended has its row (migration {mig})", miss_b == "0", miss_b)
    fut = one(f"SELECT COUNT(*) FROM TRN_BookingPopupSeen s JOIN TRN_Booking b ON b.BookingId=s.SourceId AND s.SourceType=1 WHERE s.Origin=2"
              f" AND ((s.Kind=1 AND b.StartUtc > '{mig}') OR (s.Kind=2 AND b.EndUtc > '{mig}'))")
    check("1.5 ... and nothing was settled for a time not yet reached", fut == "0", fut)
    pass_rows = int(one("SELECT COUNT(*) FROM TRN_BookingPopupSeen WHERE SourceType=2 AND Origin=2"))
    check("1.6 passes settled too", pass_rows > 0, pass_rows)

    # ---- 2 401 / staff ----------------------------------------------------------------------------------------
    s1, _ = api("GET", "/customer/booking-popups")
    s2, _ = api("POST", "/customer/booking-popups/seen", {"bookingId": 1, "kind": "started"})
    check("2.1 no token: 401 on both", (s1, s2) == (401, 401), (s1, s2))
    TOK, _, _, ADMIN_ID = admin_signin(staff)
    any_b = int(one("SELECT TOP 1 BookingId FROM TRN_Booking ORDER BY BookingId DESC"))
    rows_before = one("SELECT COUNT(*) FROM TRN_BookingPopupSeen")
    s1, b1 = api("GET", "/customer/booking-popups", token=TOK)
    s2, b2 = seen(TOK, any_b, "started")
    check("2.2 staff: GET 403", s1 == 403, (s1, b1))
    check("2.3 staff: seen 403, nothing written", s2 == 403 and one("SELECT COUNT(*) FROM TRN_BookingPopupSeen") == rows_before, (s2, b2))

    # ---- 3 fixtures -------------------------------------------------------------------------------------------
    a_id, a_em, a_pw = fx.customer(RUN, "a")
    b_id, b_em, b_pw = fx.customer(RUN, "b")
    now = fx.now_utc()
    today = fx.today_ist()
    B = {}
    B["desk_run"] = fx.booking(RUN, a_id, "DEK-D-01", now - 30 * M, now + 2 * H)                        # started
    B["ded_run"] = fx.booking(RUN, a_id, "DDK-D-09", now - 5 * H, now + 26 * D)                          # started (monthly)
    B["chk_run"] = fx.booking(RUN, a_id, "DEK-D-02", now - 50 * M, now + 3 * H, status=3)               # CheckedIn -> started
    B["paylater_run"] = fx.booking(RUN, a_id, "DEK-D-03", now - 20 * M, now + 4 * H, pay=1, paylater=1)  # pay-later confirmed
    B["mr_ended"] = fx.booking(RUN, a_id, "MER-M-01", now - 3 * H, now - 1 * H)                          # missed start + end -> ended only
    B["cab_6d"] = fx.booking(RUN, a_id, "CAB-C-01", now - 6 * D - 9 * H, now - 6 * D)                    # ended 6 days ago
    B["done_ended"] = fx.booking(RUN, a_id, "BDR-M-03", now - 5 * H, now - 4 * H, status=4)             # Completed -> ended
    B["cab_8d"] = fx.booking(RUN, a_id, "CAB-C-02", now - 8 * D - 9 * H, now - 8 * D)                    # too old
    B["cancel_run"] = fx.booking(RUN, a_id, "DEK-D-04", now - 40 * M, now + 2 * H, status=5)
    B["cancel_ended"] = fx.booking(RUN, a_id, "DEK-D-05", now - 4 * H, now - 2 * H, status=5, pay=4)
    B["pending_run"] = fx.booking(RUN, a_id, "DDK-D-10", now - 10 * M, now + 2 * H, status=1, pay=1)
    B["expired_ended"] = fx.booking(RUN, a_id, "DDK-D-11", now - 6 * H, now - 5 * H, status=6, pay=1)
    B["noshow_ended"] = fx.booking(RUN, a_id, "DDK-D-12", now - 7 * H, now - 6 * H, status=7)
    B["deleted_run"] = fx.booking(RUN, a_id, "MER-M-01", now - 15 * M, now + 30 * M, deleted=1)
    B["future"] = fx.booking(RUN, a_id, "CAB-C-03", now + 5 * H, now + 7 * H)                            # not yet
    P = {}
    P["day_run"] = fx.customer_pass(RUN, a_id, 1, today - D, today + D)                                   # day pass, running
    P["vo_ended"] = fx.customer_pass(RUN, a_id, 21, today - 31 * D, today - D, status=3)                 # Virtual Office, paid, expired
    P["unpaid_ended"] = fx.customer_pass(RUN, a_id, 21, today - 31 * D, today - D, status=3, paid=False, paylater=1)
    P["awaiting_run"] = fx.customer_pass(RUN, a_id, 5, today - D, today + 28 * D, status=5, paid=False, paylater=1)
    P["cancel_run"] = fx.customer_pass(RUN, a_id, 1, today - D, today + D, status=4)
    P["old_ended"] = fx.customer_pass(RUN, a_id, 1, today - 10 * D, today - 10 * D, status=2)

    A = fx.login(a_em, a_pw)
    s, d = due(A)
    check("3.1 customer: GET 200", s == 200, (s, d))
    want = {("booking", B["desk_run"][0], "started"), ("booking", B["ded_run"][0], "started"), ("booking", B["chk_run"][0], "started"),
            ("booking", B["paylater_run"][0], "started"), ("booking", B["mr_ended"][0], "ended"), ("booking", B["cab_6d"][0], "ended"),
            ("booking", B["done_ended"][0], "ended"), ("pass", P["day_run"], "started"), ("pass", P["vo_ended"], "ended")}
    got = set(keys(d))
    check("3.2 due exactly: started (desk, dedicated desk, checked-in, pay-later, day pass), ended (meeting room, cabin 6 d, completed, Virtual Office)",
          got == want, {"missing": want - got, "extra": got - want})
    never = {"cancel_run", "cancel_ended", "pending_run", "expired_ended", "noshow_ended", "deleted_run", "cab_8d", "future"}
    check("3.3 none for Cancelled, Pending, Expired, NoShow, soft-deleted, ended 8 days ago, not started",
          not any(k[1] in {B[n][0] for n in never} for k in got if k[0] == "booking"))
    check("3.4 none for unpaid expired pass, awaiting payment, cancelled pass, pass ended 10 days ago",
          not any(k[1] in {P[n] for n in ("unpaid_ended", "awaiting_run", "cancel_run", "old_ended")} for k in got if k[0] == "pass"))

    # ---- 4 times / order / names ------------------------------------------------------------------------------
    items = {(i["source"], i["bookingId"], i["kind"]): i for i in d.get("items", [])}
    ok_times = all(close(fx.parse(items[("booking", B[n][0], k)]["atUtc"]), B[n][1 if k == "started" else 2])
                   for n, k in [("desk_run", "started"), ("mr_ended", "ended"), ("cab_6d", "ended")] if ("booking", B[n][0], k) in items)
    check("4.1 bookings: atUtc = the stored StartUtc (started) / EndUtc (ended)", ok_times)
    ps, pe = fx.pass_times(today - D, today + D)
    di = items.get(("pass", P["day_run"], "started"), {})
    check("4.2 day pass: start = ValidFrom at the opening time (IST), end = ValidTo at the closing time",
          di and close(fx.parse(di["startUtc"]), ps) and close(fx.parse(di["endUtc"]), pe) and close(fx.parse(di["atUtc"]), ps), (di, ps, pe))
    vs, ve = fx.pass_times(today - 31 * D, today - D)
    vi = items.get(("pass", P["vo_ended"], "ended"), {})
    check("4.3 Virtual Office plan: ended at ValidTo's closing time; name is the plan name",
          vi and close(fx.parse(vi["atUtc"]), ve) and vi.get("workspaceName") == "Virtual Office - Monthly", vi)
    ats = [fx.parse(i["atUtc"]) for i in d.get("items", [])]
    check("4.4 oldest first", ats == sorted(ats), ats)
    mi = items.get(("booking", B["mr_ended"][0], "ended"), {})
    check("4.5 booking: workspace name, type and booking number", mi.get("workspaceName") == "Meeting Room 01" and mi.get("workspaceType") == "Meeting Room"
          and mi.get("reference") == f"QA-BP-{RUN}-5", mi)
    nexts = [t for n in B if n not in never - {"future"} for t in (B[n][1], B[n][2]) if now < t <= now + 24 * H] + \
            [t for t in (ps, pe) if now < t <= now + 24 * H]
    check("4.6 nextAtUtc = the next start / end within 24 h", close(fx.parse(d["nextAtUtc"]), min(nexts)) if d.get("nextAtUtc") else not nexts,
          (d.get("nextAtUtc"), min(nexts) if nexts else None))
    check("4.7 serverNowUtc close to now", close(fx.parse(d["serverNowUtc"]), fx.now_utc(), 30), d.get("serverNowUtc"))

    # ---- 5 missed start, then end passed: only ended ----------------------------------------------------------
    check("5.1 missed start and end: only 'ended' for that booking",
          [k for k in got if k[1] == B["mr_ended"][0] and k[0] == "booking"] == [("booking", B["mr_ended"][0], "ended")])

    # ---- 6 seen / once only -----------------------------------------------------------------------------------
    s, d2 = due(A)
    check("6.1 reading does not consume", set(keys(d2)) == want)
    s, b = seen(A, B["desk_run"][0], "started")
    check("6.2 seen -> 200", s == 200 and (b.get("data") or {}).get("seen") is True, (s, b))
    check("6.3 row written, Origin 1 (customer)", fx.popup_rows("booking", B["desk_run"][0]) == [(1, 1)], fx.popup_rows("booking", B["desk_run"][0]))
    s, d3 = due(A)
    check("6.4 gone from the due list", ("booking", B["desk_run"][0], "started") not in keys(d3) and len(keys(d3)) == len(want) - 1, keys(d3))
    s, b = seen(A, B["desk_run"][0], "started")
    check("6.5 seen again: 200, still one row", s == 200 and fx.popup_rows("booking", B["desk_run"][0]) == [(1, 1)], (s, fx.popup_rows("booking", B["desk_run"][0])))
    s, b = seen(A, P["vo_ended"], "ended", "pass")
    check("6.6 pass seen (source pass) -> 200, row written", s == 200 and fx.popup_rows("pass", P["vo_ended"]) == [(2, 1)], (s, b))
    s, b = seen(A, B["mr_ended"][0], "ENDED")
    check("6.7 kind is not case-sensitive", s == 200, (s, b))
    A2 = fx.login(a_em, a_pw)
    s, d4 = due(A2)
    gone = {("booking", B["desk_run"][0], "started"), ("pass", P["vo_ended"], "ended"), ("booking", B["mr_ended"][0], "ended")}
    check("6.8 after a new sign-in: the seen ones stay gone (once per booking)", set(keys(d4)) == want - gone, set(keys(d4)) ^ (want - gone))

    # ---- 7 refusals -------------------------------------------------------------------------------------------
    s, b = seen(A, B["future"][0], "started")
    check("7.1 not started yet: 422, nothing written", s == 422 and not fx.popup_rows("booking", B["future"][0]), (s, b))
    s, b = seen(A, B["chk_run"][0], "ended")
    check("7.2 not ended yet: 422", s == 422, (s, b))
    s, b = seen(A, B["chk_run"][0], "halfway")
    check("7.3 bad kind: 400", s == 400, (s, b))
    s, b = seen(A, B["chk_run"][0], "started", "invoice")
    check("7.4 bad source: 400", s == 400, (s, b))
    Bt = fx.login(b_em, b_pw)
    s, b = seen(Bt, B["chk_run"][0], "started")
    check("7.5 another customer's booking: 404, nothing written", s == 404 and not fx.popup_rows("booking", B["chk_run"][0]), (s, b))
    s, b = seen(Bt, P["day_run"], "started", "pass")
    check("7.6 another customer's pass: 404", s == 404, (s, b))
    s, db_ = due(Bt)
    check("7.7 the other customer sees none of them", s == 200 and keys(db_) == [], keys(db_))
    s, d5 = due(A)
    check("7.8 customer A's list unchanged by B", set(keys(d5)) == want - gone)

    # ---- 8 live -----------------------------------------------------------------------------------------------
    live = fx.booking(RUN, b_id, "MER-M-01", fx.now_utc() + 70 * dt.timedelta(seconds=1), fx.now_utc() + 40 * M)
    s, dl = due(Bt)
    check("8.1 live booking: not due before its start", ("booking", live[0], "started") not in keys(dl), keys(dl))
    check("8.2 nextAtUtc = its start", dl.get("nextAtUtc") and close(fx.parse(dl["nextAtUtc"]), live[1]), (dl.get("nextAtUtc"), live[1]))
    wait = (live[1] - fx.now_utc()).total_seconds() + 1.5
    print(f"  (waiting {wait:.0f} s for the live booking to start)", flush=True)
    time.sleep(max(0, wait))
    s, dl2 = due(Bt)
    check("8.3 due once its start is reached", ("booking", live[0], "started") in keys(dl2), keys(dl2))

    # ---- 9 unchanged ------------------------------------------------------------------------------------------
    s, b = api("GET", "/customer/welcome", token=A)
    check("9.1 GET /customer/welcome still works (200, show false)", s == 200 and (b.get("data") or {}).get("show") is False, (s, b))
    s, b = api("GET", "/bookings/my?tab=upcoming", token=A)  # tab is required (existing validation; the SPA always sends it)
    check("9.2 GET /bookings/my?tab=upcoming 200", s == 200, s)
    s, b = api("GET", "/passes/my", token=A)
    check("9.3 GET /passes/my 200", s == 200, s)
    s, b = api("GET", "/auth/me", token=A)
    check("9.4 GET /auth/me 200, no new field", s == 200 and not any("popup" in k.lower() for k in (b.get("data") or {})), (s, list((b.get("data") or {}).keys())))
finally:
    nb, np_, nc = fx.cleanup()
    m = staff.remove()
    print(f"cleanup: {nb} test bookings and {np_} test passes cancelled + soft-deleted (pop-up rows deleted), {nc} test customers and"
          f" {m} temporary staff accounts soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
