"""admin-add-customer kit (30 Nov 2026): API checks, LOCAL stack only.
API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev, mail to the SMTP sink on 127.0.0.1:2525 (stops first if
nothing answers there).

  1 permission    no token -> 401; MANAGER (CUSTOMER.VIEW, no CUSTOMER.CREATE) -> 403 and nothing created
  2 create        full form -> 201, a customer (type 1, CUSTOMER role only, wallet, password history, email
                  verified, must change password), every field stored as registration stores it, one CREATE
                  audit row by the admin, no mail to the customer; list / detail show it
  3 sign-in       Forgot password works for the new account (reset code to the sink); a guessed password fails
  4 never staff   userType / roleIds / password in the body are ignored -> still a customer
  5 duplicates    same email (other case), same mobile (10-digit form), a staff email -> 400 field errors
  6 validation    name / email / mobile required, the rest optional (16 Dec); PIN, date of birth, gender, GSTIN,
                  unknown location rules when given -> 400 field errors
  7 optional      no company / GSTIN / location -> 201 with nulls
  8 unchanged     GET /customers, /customers/{staff id} 404, POST /users (admin New user) still work

Creates customers qa-aac-<run>-*@example.test and removes them at the end (DELETE /users/{id}, soft delete).
Sign-ins: see qa_accounts.py (REGALIS_ADMIN_* or temporary staff accounts, soft-deleted at the end).
Env: SINK_MAIL_DIR (folder the sink writes .eml files to)."""
import datetime as dt, glob, os, random, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
sys.stdout.reconfigure(encoding="utf-8")

RUN = str(random.randint(10000, 99999))
MAIL_DIR = os.environ.get("SINK_MAIL_DIR")
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


def ok2(s): return 200 <= s < 300


def fields(b): return {e.get("field"): e for e in (b.get("errors") or [])}


def mails_to(addr):
    """Mails in the sink addressed To: addr (staff alerts that only mention the address do not count)."""
    n = 0
    for f in glob.glob(os.path.join(MAIL_DIR, "*.eml")):
        try:
            head = open(f, encoding="utf-8", errors="ignore").read().replace("\r", "").split("\n\n", 1)[0]
        except OSError: continue
        to = [l for l in head.split("\n") if l.lower().startswith("to:")]
        if to and addr.lower() in to[0].lower(): n += 1
    return n


def mobile():
    return "+919" + str(random.randint(100000000, 999999999))


def body(tag, **over):
    b = {"fullName": f"QA AAC {RUN} {tag}", "email": f"qa-aac-{RUN}-{tag}@example.test", "mobileNumber": mobile(),
         "companyName": f"QA AAC Co {RUN}", "addressLine1": "12 Test Street", "addressLine2": "Test Layout",
         "city": "Bengaluru", "state": "Karnataka", "country": "India", "postalCode": "560001",
         "dateOfBirth": "1990-05-17", "gender": 2, "gstin": "29abcde1234f1z5", "defaultLocationId": None}
    b.update(over)
    return b


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
if not MAIL_DIR or not os.path.isdir(MAIL_DIR): raise SystemExit("Set SINK_MAIL_DIR to the sink's mail folder.")
staff = TempStaff(RUN)
CREATED = []
TOK = None
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, _, ADMIN_ID = admin_signin(staff)
    CUST_ROLE = int(one("SELECT RoleId FROM MST_Role WHERE RoleCode='CUSTOMER'"))
    LOC = one("SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted=0 AND IsActive=1 ORDER BY LocationId")

    # 1 permission
    s, b = api("POST", "/customers", body("anon"))
    check("1a no token -> 401", s == 401, (s, b))
    _, mgr_email, mgr_pw = staff.make("mgr", "MANAGER", f"QA AAC Manager {RUN}")
    s, b = api("POST", "/auth/login", {"email": mgr_email, "password": mgr_pw, "portal": "admin"})
    MTOK = b.get("data", {}).get("accessToken")
    perms = b.get("data", {}).get("permissions") or []
    check("1b manager signs in, has CUSTOMER.VIEW and not CUSTOMER.CREATE", s == 200 and "CUSTOMER.VIEW" in perms and "CUSTOMER.CREATE" not in perms, (s, perms))
    s, b = api("GET", "/customers?page=1&pageSize=5", token=MTOK)
    check("1c manager can list customers", s == 200, (s, b))
    mb = body("mgr")
    s, b = api("POST", "/customers", mb, token=MTOK)
    check("1d manager POST /customers -> 403", s == 403, (s, b))
    check("1e nothing created", one(f"SELECT COUNT(*) FROM MST_User WHERE Email={q(mb['email'])}") == "0")

    # 2 create
    full = body("full", defaultLocationId=int(LOC))
    mails_before = mails_to(full["email"])
    audit_before = int(one("SELECT ISNULL(MAX(AuditLogId),0) FROM TRN_AuditLog"))
    s, b = api("POST", "/customers", full, token=TOK)
    d = b.get("data") or {}
    check("2a admin POST /customers -> 201", s == 201 and d.get("userId"), (s, b))
    UID = d.get("userId")
    if UID: CREATED.append(UID)
    check("2b reply: customer, CUSTOMER role only, active, email verified, must change password",
          d.get("userType") == 1 and d.get("roleIds") == [CUST_ROLE] and d.get("status") == 1 and d.get("isEmailVerified") is True
          and d.get("mustChangePassword") is True, d)
    check("2c reply: fields as entered (GSTIN upper-cased, address composed)",
          d.get("fullName") == full["fullName"] and d.get("email") == full["email"] and d.get("mobileNumber") == full["mobileNumber"]
          and d.get("companyName") == full["companyName"] and d.get("addressLine1") == "12 Test Street" and d.get("addressLine2") == "Test Layout"
          and d.get("city") == "Bengaluru" and d.get("state") == "Karnataka" and d.get("country") == "India" and d.get("postalCode") == "560001"
          and d.get("dateOfBirth") == "1990-05-17" and d.get("gender") == 2 and d.get("gstin") == "29ABCDE1234F1Z5"
          and d.get("defaultLocationId") == int(LOC) and d.get("address") == "12 Test Street, Test Layout, Bengaluru, Karnataka, 560001, India"
          and d.get("isProfileComplete") is True, d)
    if UID:
        row = sql(f"SELECT u.UserType, u.Status, u.IsEmailVerified, u.MustChangePassword, CASE WHEN u.PasswordHash LIKE 'v1.%' THEN 1 ELSE 0 END,"
                  f" (SELECT COUNT(*) FROM MAP_UserRole ur JOIN MST_Role r ON r.RoleId=ur.RoleId WHERE ur.UserId=u.UserId),"
                  f" (SELECT COUNT(*) FROM MAP_UserRole ur JOIN MST_Role r ON r.RoleId=ur.RoleId WHERE ur.UserId=u.UserId AND r.RoleCode='CUSTOMER'),"
                  f" (SELECT COUNT(*) FROM MST_Wallet w WHERE w.CustomerId=u.UserId), (SELECT COUNT(*) FROM TRN_PasswordHistory p WHERE p.UserId=u.UserId),"
                  f" u.CreatedBy, u.Gender, CONVERT(varchar(10), u.DateOfBirth, 23) FROM MST_User u WHERE u.UserId={UID}")[0]
        check("2d DB: customer, active, verified, must change, hashed password, 1 role = CUSTOMER, 1 wallet, 1 password history, created by the admin",
              row[:9] == ["1", "1", "1", "1", "1", "1", "1", "1", "1"] and row[9] == str(ADMIN_ID) and row[10] == "2" and row[11] == "1990-05-17", row)
        aud = sql(f"SELECT Action, UserId, ModuleName, CASE WHEN NewValue LIKE '%29ABCDE1234F1Z5%' AND NewValue LIKE '%12 Test Street%' THEN 1 ELSE 0 END,"
                  f" CASE WHEN NewValue LIKE '%v1.210000%' THEN 1 ELSE 0 END"
                  f" FROM TRN_AuditLog WHERE AuditLogId>{audit_before} AND EntityName='User' AND EntityId='{UID}'")
        creates = [a for a in aud if a[0] == "CREATE"]
        check("2e audit: one CREATE row for the new user, by the admin, with the profile fields, no password hash",
              len(creates) == 1 and creates[0][1] == str(ADMIN_ID) and creates[0][3] == "1" and creates[0][4] == "0", aud)
        check("2f audit: no UPDATE row for the new user (fields saved with the insert)", not [a for a in aud if a[0] == "UPDATE"], aud)
        time.sleep(4)
        check("2g no mail sent to the new customer", mails_to(full["email"]) == mails_before, (mails_before, mails_to(full["email"])))
        alert = one(f"SELECT COUNT(*) FROM TRN_AdminNotification WHERE EventCode='customer.registered' AND CustomerId={UID}")
        check("2g2 the existing staff alert 'New customer registered' is raised (once)", alert == "1", alert)
        s, b = api("GET", f"/customers/{UID}", token=TOK)
        check("2h GET /customers/{id} shows the new customer", s == 200 and b["data"]["gstin"] == "29ABCDE1234F1Z5", (s, b))
        s, b = api("GET", f"/customers?page=1&pageSize=10&search={full['email']}", token=TOK)
        check("2i the list finds it", s == 200 and [i["userId"] for i in b["data"]["items"]] == [UID], (s, b))
        s, b = api("GET", f"/customers/{UID}", token=MTOK)
        check("2j a CUSTOMER.VIEW user (manager) can open it", s == 200, s)

        # 3 sign-in
        s, b = api("POST", "/auth/login", {"email": full["email"], "password": "Guess1234#", "portal": "customer"})
        check("3a a guessed password does not sign in", s == 401, (s, b))
        before = mails_to(full["email"])
        s, b = api("POST", "/auth/forgot-password", {"email": full["email"]})
        got = False
        for _ in range(20):
            if mails_to(full["email"]) > before: got = True; break
            time.sleep(1)
        check("3b Forgot password sends the new customer a reset code (to the sink)", s == 200 and got, (s, b, before))

    # 4 never staff
    sneaky = body("sneaky", userType=2, roleIds=[2], password="Admin1234#x", portalType=2)
    s, b = api("POST", "/customers", sneaky, token=TOK)
    d = b.get("data") or {}
    if d.get("userId"): CREATED.append(d["userId"])
    check("4 userType / roleIds / password in the body are ignored: still a customer with the CUSTOMER role only",
          s == 201 and d.get("userType") == 1 and d.get("roleIds") == [CUST_ROLE], (s, b))
    if d.get("userId"):
        s2, b2 = api("POST", "/auth/login", {"email": sneaky["email"], "password": "Admin1234#x", "portal": "admin"})
        check("4b the posted password is not the account's password", s2 == 401, (s2, b2))

    # 5 duplicates
    n_before = one("SELECT COUNT(*) FROM MST_User")
    s, b = api("POST", "/customers", body("dup1", email=full["email"].upper()), token=TOK)
    f = fields(b)
    check("5a same email (upper case) -> 400 on the email field, names the customer",
          s == 400 and f.get("email", {}).get("code") == "DUPLICATE_RECORD" and f"#{UID}" in f["email"]["message"], (s, b))
    s, b = api("POST", "/customers", body("dup2", mobileNumber=full["mobileNumber"][3:]), token=TOK)
    f = fields(b)
    check("5b same mobile in the 10-digit form -> 400 on the mobile field", s == 400 and "mobileNumber" in f and "email" not in f, (s, b))
    s, b = api("POST", "/customers", body("dup3", email=ADMIN_EMAIL), token=TOK)
    f = fields(b)
    check("5c a staff email -> 400, 'staff account', no customer made", s == 400 and "staff account" in f.get("email", {}).get("message", ""), (s, b))
    check("5d no account created by 5a-5c", one("SELECT COUNT(*) FROM MST_User") == n_before)

    # 6 validation
    s, b = api("POST", "/customers", {"fullName": "", "email": "", "mobileNumber": "", "addressLine1": "", "addressLine2": "", "city": "",
                                      "state": "", "country": "", "postalCode": "", "dateOfBirth": None, "gender": None}, token=TOK)
    f = fields(b)
    check("6a empty form -> 400 with errors on name, email and mobile only", s == 400 and sorted(f) == ["email", "fullName", "mobileNumber"], (s, sorted(f)))
    check("6b profile fields, company, GSTIN and location are optional (no error)",
          not any(k in f for k in ("companyName", "gstin", "defaultLocationId", "addressLine1", "addressLine2", "city", "state", "country",
                                    "postalCode", "dateOfBirth", "gender")), sorted(f))
    future = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    s, b = api("POST", "/customers", body("bad", email="not-an-email", mobileNumber="12345", postalCode="012345", dateOfBirth=future,
                                          gender=3, gstin="22AAAAA0000A1Z", defaultLocationId=999999), token=TOK)
    f = fields(b)
    check("6c bad email, mobile, PIN, future date of birth, gender 3, short GSTIN -> field errors",
          s == 400 and all(k in f for k in ("email", "mobileNumber", "postalCode", "dateOfBirth", "gender", "gstin")), (s, b))
    check("6d PIN / date of birth messages are the Register page's",
          f.get("postalCode", {}).get("message") == "Enter a valid 6-digit PIN code." and f.get("dateOfBirth", {}).get("message") == "Date of birth must be in the past.", f)
    s, b = api("POST", "/customers", body("loc", defaultLocationId=999999), token=TOK)
    check("6e unknown home location -> 400 on defaultLocationId", s == 400 and "defaultLocationId" in fields(b), (s, b))
    check("6f no account created by 6a-6e", one("SELECT COUNT(*) FROM MST_User") == n_before)

    # 7 optional fields
    s, b = api("POST", "/customers", body("min", companyName=None, gstin=None, defaultLocationId=None), token=TOK)
    d = b.get("data") or {}
    if d.get("userId"): CREATED.append(d["userId"])
    check("7 without company / GSTIN / location -> 201 with nulls", s == 201 and d.get("companyName") is None and d.get("gstin") is None
          and d.get("defaultLocationId") is None and d.get("isProfileComplete") is True, (s, b))

    # 7b only name, email and mobile (16 Dec 2026): no date of birth, gender, address, PIN, city, state, country
    s, b = api("POST", "/customers", body("bare", companyName=None, gstin=None, addressLine1=None, addressLine2="", city=None, state="",
                                          country=None, postalCode="", dateOfBirth=None, gender=None), token=TOK)
    d = b.get("data") or {}
    if d.get("userId"): CREATED.append(d["userId"])
    check("7b only name / email / mobile -> 201", s == 201 and d.get("userType") == 1, (s, b))
    if d.get("userId"):
        row = sql(f"SELECT ISNULL(AddressLine1,'~'), ISNULL(AddressLine2,'~'), ISNULL(City,'~'), ISNULL(State,'~'), ISNULL(Country,'~'),"
                  f" ISNULL(PostalCode,'~'), ISNULL(CONVERT(varchar(10),DateOfBirth),'~'), ISNULL(CONVERT(varchar(3),Gender),'~'),"
                  f" ISNULL(Address,'~') FROM MST_User WHERE UserId={d['userId']}")[0]
        check("7c the blank profile fields are stored as NULL", row == ["~"] * 9, row)
        check("7d the customer opens in the list's detail call", api("GET", f"/customers/{d['userId']}", token=TOK)[0] == 200)
    s, b = api("POST", "/customers", body("part", addressLine2=None, state=None, country=None, gender=None, dateOfBirth=None), token=TOK)
    d = b.get("data") or {}
    if d.get("userId"): CREATED.append(d["userId"])
    check("7e some profile fields only -> 201, address composed from what was given",
          s == 201 and one(f"SELECT Address FROM MST_User WHERE UserId={d.get('userId', 0)}") == "12 Test Street, Bengaluru, 560001", (s, b))

    # 8 unchanged
    s, b = api("GET", "/customers?page=1&pageSize=5", token=TOK)
    check("8a GET /customers unchanged (200, paged)", s == 200 and "items" in b["data"] and "totalCount" in b["data"], s)
    s, b = api("GET", f"/customers/{ADMIN_ID}", token=TOK)
    check("8b GET /customers/{staff id} still 404", s == 404, s)
    u = {"fullName": f"QA AAC {RUN} users", "email": f"qa-aac-{RUN}-users@example.test", "mobileNumber": mobile(), "password": "Qa-Test-1234#",
         "userType": 1, "roleIds": [CUST_ROLE], "companyName": None, "defaultLocationId": None}
    s, b = api("POST", "/users", u, token=TOK)
    d = b.get("data") or {}
    if d.get("userId"): CREATED.append(d["userId"])
    check("8c POST /users (admin New user) still creates as before", s == 201 and d.get("userType") == 1, (s, b))
    s, b = api("POST", "/users", dict(u, email=f"qa-aac-{RUN}-users2@example.test", mobileNumber=u["mobileNumber"]), token=TOK)
    check("8d POST /users duplicate mobile still 422 DUPLICATE_RECORD", s == 422, (s, b))
finally:
    for cid in CREATED:
        s, _ = api("DELETE", f"/users/{cid}", token=TOK)
        if not ok2(s): print(f"cleanup: could not delete customer {cid}: {s}", flush=True)
    left = one(f"SELECT COUNT(*) FROM MST_User WHERE Email LIKE {q(f'qa-aac-{RUN}-%')} AND IsDeleted=0")
    n = staff.remove()
    print(f"cleanup: {len(CREATED)} test customers deleted (soft), {left} left active; {n} temporary staff sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
