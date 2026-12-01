"""welcome-popup kit (1 Dec 2026): API checks, LOCAL Dev only.
API http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev on localhost\\SQLEXPRESS2025;
mail to the SMTP sink on 127.0.0.1:2525 (stops first if nothing answers there).

  1  database: MST_User.WelcomeShown bit NOT NULL, default 0; every row older than the migration has 1
  2  no token: 401 on both endpoints
  3  self-registration (Register -> code -> sign in): show = true, flag 0, CreatedBy NULL; reading does not consume
     it; welcome-seen -> 200 and flag 1; then show = false, also after a new sign-in; welcome-seen again is harmless
  4  Google-style account (row inserted like CreateGoogleCustomerAsync): show = true; welcome-seen clears it
  5  customer added by an administrator (POST /api/customers): flag 0 and CreatedBy = the admin on insert; at the
     customer's first read show = false and the flag is settled to 1
  6  customer created through admin "New user" (POST /api/users, user type 1): same as 5
  7  existing customer (flag 1, as the migration left every existing row): show = false on every sign-in
  8  staff: show = false, welcome-seen -> 403, flag unchanged
  9  scoping: one customer's welcome-seen does not touch another customer's flag
 10  unchanged: login / auth/me / profile answer as before (no new fields), register still 200 for a used email

Creates qa-wp-<run>-*@example.test customers and soft-deletes them at the end. Sign-ins: qa_accounts.py.
Env: SINK_MAIL_DIR (the sink's mail folder), WP_MIGRATED_UTC (default 2026-12-01T07:00:00)."""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
import wp_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(10000, 99999))
MIGRATED = os.environ.get("WP_MIGRATED_UTC", "2026-12-01T07:00:00")
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


def status(tok):
    s, b = api("GET", "/customer/welcome", token=tok)
    return s, (b.get("data") or {}).get("show") if isinstance(b, dict) else None


def seen(tok):
    s, b = api("POST", "/customer/welcome-seen", token=tok)
    return s, b


if not sink_up():
    raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
CUSTOMERS = []
print(f"run {RUN}", flush=True)
try:
    # ---- 1 database -------------------------------------------------------------------------------------------
    col = sql("SELECT TYPE_NAME(c.system_type_id), c.is_nullable, d.name, d.definition FROM sys.columns c"
              " LEFT JOIN sys.default_constraints d ON d.object_id = c.default_object_id"
              " WHERE c.object_id = OBJECT_ID(N'dbo.MST_User') AND c.name = N'WelcomeShown'")
    check("1.1 MST_User.WelcomeShown bit NOT NULL, DF_User_WelcomeShown = 0",
          col == [["bit", "0", "DF_User_WelcomeShown", "((0))"]], col)
    old0 = int(one(f"SELECT COUNT(*) FROM MST_User WHERE WelcomeShown = 0 AND CreatedDate < '{MIGRATED}'"))
    old_all = int(one(f"SELECT COUNT(*) FROM MST_User WHERE CreatedDate < '{MIGRATED}'"))
    old_cust = int(one(f"SELECT COUNT(*) FROM MST_User WHERE UserType = 1 AND WelcomeShown = 1 AND CreatedDate < '{MIGRATED}'"))
    check(f"1.2 every row older than the migration ({old_all}, {old_cust} customers) has WelcomeShown = 1", old0 == 0 and old_all > 0, old0)

    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)

    # ---- 2 no token -------------------------------------------------------------------------------------------
    check("2.1 GET /customer/welcome without a token -> 401", api("GET", "/customer/welcome")[0] == 401)
    check("2.2 POST /customer/welcome-seen without a token -> 401", api("POST", "/customer/welcome-seen")[0] == 401)

    # ---- 3 self-registration ----------------------------------------------------------------------------------
    uid, em, pw = fx.signup(RUN, "self")
    CUSTOMERS.append(uid)
    check("3.1 registered customer: flag 0, CreatedBy NULL", fx.flag(uid) == (0, "NULL"), fx.flag(uid))
    d = fx.login(em, pw)
    ctok = d["accessToken"]
    check("3.2 sign-in reply unchanged (no welcome field added)", set(d.keys()) == {"accessToken", "accessTokenExpiresUtc", "refreshToken", "user", "roles", "permissions"}
          and "welcomeShown" not in d["user"], sorted(d.keys()) + sorted(d["user"].keys()))
    s, show = status(ctok)
    check("3.3 GET /customer/welcome -> 200 show = true", s == 200 and show is True, (s, show))
    s, show = status(ctok)
    check("3.4 reading again does not consume it (still true, flag 0)", s == 200 and show is True and fx.flag(uid)[0] == 0, (s, show, fx.flag(uid)))
    s, b = seen(ctok)
    check("3.5 POST /customer/welcome-seen -> 200, show = false", s == 200 and b.get("success") is True and b["data"]["show"] is False, (s, b))
    check("3.6 flag now 1", fx.flag(uid)[0] == 1, fx.flag(uid))
    s, show = status(ctok)
    check("3.7 GET after seen -> show = false", s == 200 and show is False, (s, show))
    ctok2 = fx.login(em, pw)["accessToken"]
    s, show = status(ctok2)
    check("3.8 a later sign-in -> show = false", s == 200 and show is False, (s, show))
    s, b = seen(ctok2)
    check("3.9 welcome-seen again -> 200 (idempotent), flag stays 1", s == 200 and fx.flag(uid)[0] == 1, (s, b))

    # ---- 4 Google-style account -------------------------------------------------------------------------------
    gid, gem, gpw = fx.google_like(RUN, "google")
    CUSTOMERS.append(gid)
    check("4.1 Google-style row: flag 0 from the default, CreatedBy NULL", fx.flag(gid) == (0, "NULL"), fx.flag(gid))
    gtok = fx.login(gem, gpw)["accessToken"]
    s, show = status(gtok)
    check("4.2 GET -> show = true", s == 200 and show is True, (s, show))
    s, _ = seen(gtok)
    check("4.3 welcome-seen -> 200, flag 1", s == 200 and fx.flag(gid)[0] == 1, (s, fx.flag(gid)))

    # ---- 5 admin "Add New Customer" ---------------------------------------------------------------------------
    body = fx.addr(f"qa-wp-{RUN}-admin@example.test", f"QA WP {RUN} admin")
    s, b = api("POST", "/customers", body, token=TOK)
    if s != 201:
        raise SystemExit(f"POST /customers: {s} {b}")
    aid = int(b["data"]["userId"])
    CUSTOMERS.append(aid)
    check("5.1 added by an administrator: flag 0, CreatedBy = the admin", fx.flag(aid) == (0, str(ADMIN_ID)), (fx.flag(aid), ADMIN_ID))
    apw = fx.set_password(aid)
    atok = fx.login(body["email"], apw)["accessToken"]
    s, show = status(atok)
    check("5.2 the customer's first GET -> show = false", s == 200 and show is False, (s, show))
    check("5.3 flag settled to 1", fx.flag(aid)[0] == 1, fx.flag(aid))
    s, show = status(fx.login(body["email"], apw)["accessToken"])
    check("5.4 next sign-in -> show = false", s == 200 and show is False, (s, show))

    # ---- 6 admin "New user" (customer) ------------------------------------------------------------------------
    cust_role = int(one("SELECT RoleId FROM MST_Role WHERE RoleCode = N'CUSTOMER'"))
    uem = f"qa-wp-{RUN}-users@example.test"
    s, b = api("POST", "/users", {"userType": 1, "fullName": f"QA WP {RUN} users", "email": uem, "mobileNumber": fx.mobile(),
                                 "companyName": None, "address": None, "password": fx._password(), "defaultLocationId": None,
                                 "roleIds": [cust_role]}, token=TOK)
    if s not in (200, 201):
        check("6.0 POST /users created a customer", False, (s, b))
    else:
        nid = int(one(f"SELECT UserId FROM MST_User WHERE Email = {q(uem)} AND IsDeleted = 0"))
        CUSTOMERS.append(nid)
        check("6.1 New user (customer): flag 0, CreatedBy = the admin", fx.flag(nid) == (0, str(ADMIN_ID)), fx.flag(nid))
        npw = fx.set_password(nid)
        s, show = status(fx.login(uem, npw)["accessToken"])
        check("6.2 GET -> show = false, flag settled to 1", s == 200 and show is False and fx.flag(nid)[0] == 1, (s, show, fx.flag(nid)))

    # ---- 7 existing customer ----------------------------------------------------------------------------------
    eid, eem, epw = fx.google_like(RUN, "existing")
    CUSTOMERS.append(eid)
    sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId = {eid}")  # what the migration did to every existing row
    for i in (1, 2):
        s, show = status(fx.login(eem, epw)["accessToken"])
        check(f"7.{i} existing customer, sign-in {i}: show = false", s == 200 and show is False, (s, show))

    # ---- 8 staff ----------------------------------------------------------------------------------------------
    before = fx.flag(ADMIN_ID)
    s, show = status(TOK)
    check("8.1 admin GET -> show = false", s == 200 and show is False, (s, show))
    s, b = seen(TOK)
    check("8.2 admin welcome-seen -> 403 AUTHORIZATION_FAILED", s == 403, (s, b))
    check("8.3 admin's flag unchanged", fx.flag(ADMIN_ID) == before, (before, fx.flag(ADMIN_ID)))

    # ---- 9 scoping ----------------------------------------------------------------------------------------------
    u2, em2, pw2 = fx.signup(RUN, "self2")
    CUSTOMERS.append(u2)
    g2, gem2, gpw2 = fx.google_like(RUN, "google2")
    CUSTOMERS.append(g2)
    s, _ = seen(fx.login(gem2, gpw2)["accessToken"])
    check("9.1 another customer's welcome-seen leaves this one at 0", s == 200 and fx.flag(u2)[0] == 0 and fx.flag(g2)[0] == 1, (fx.flag(u2), fx.flag(g2)))
    t2 = fx.login(em2, pw2)["accessToken"]
    s, show = status(t2)
    check("9.2 ... and it still gets show = true", s == 200 and show is True, (s, show))

    # ---- 10 unchanged ---------------------------------------------------------------------------------------
    s, b = api("GET", "/auth/me", token=t2)
    check("10.1 GET /auth/me 200, no welcome field", s == 200 and not any("welcome" in k.lower() for k in (b.get("data") or {}).keys()), (s, b))
    s, b = api("GET", "/profile", token=t2)
    check("10.2 GET /profile 200, no welcome field", s == 200 and not any("welcome" in k.lower() for k in (b.get("data") or {}).keys()), (s, b))
    s, b = api("GET", "/menus/my", token=t2)
    check("10.3 GET /menus/my 200 for the new customer", s == 200, s)
    rb = fx.addr(em2, "QA WP dup")
    rb.update({"password": pw2, "confirmPassword": pw2})
    s, b = api("POST", "/auth/register", rb)
    check("10.4 register with a used email -> 200 generic reply (unchanged), flag untouched", s == 200 and fx.flag(u2)[0] == 0, (s, b, fx.flag(u2)))
    s, b = api("GET", "/customers?pageSize=5", token=TOK)
    check("10.5 GET /customers (admin) 200", s == 200, s)
finally:
    n = fx.remove(CUSTOMERS)
    m = staff.remove()
    print(f"cleanup: {n} test customers and {m} temporary staff accounts soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
