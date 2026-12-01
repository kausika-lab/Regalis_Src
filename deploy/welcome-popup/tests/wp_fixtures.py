"""welcome-popup kit: test customers for the e2e and UI checks, LOCAL Dev only.

  signup(run, tag)          the real self-registration: POST /auth/register, the 6-digit code read from the SMTP sink
                            (SINK_MAIL_DIR), POST /auth/verify-otp. Returns (userId, email, password).
  google_like(run, tag)     an MST_User row inserted the way AuthService.CreateGoogleCustomerAsync inserts one
                            (decompiled): customer, GoogleId set, empty mobile, active, email verified, CUSTOMER role,
                            inserted anonymously so CreatedBy is NULL and WelcomeShown is left to the column default
                            (no wallet row: not needed for these checks). A real Google sign-in needs a Google ID token, which a script cannot get. A
                            password hash is added so the script can sign in.
  set_password(uid)         gives an account a known password (for accounts created by an administrator, whose
                            password nobody is told), so the script can sign in as that customer.
  remove(ids)               soft-deletes the customers (inactive, refresh tokens revoked). Wallet rows stay, as for any
                            deleted customer.

Every e-mail address is qa-wp-<run>-<tag>@example.test."""
import email, glob, os, random, re, time
from email import policy
from qa_accounts import _hash, _password, api, one, q, sql

MAIL = os.environ.get("SINK_MAIL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "customer-portal", "tests", "mail")


def mobile():
    return "+919" + str(random.randint(100000000, 999999999))


def addr(email_, name):
    return {"fullName": name, "email": email_, "mobileNumber": mobile(), "companyName": "QA WP Co", "addressLine1": "1 Test Street",
            "addressLine2": "Test Area", "city": "Bengaluru", "state": "Karnataka", "country": "India", "postalCode": "560098",
            "dateOfBirth": "1990-01-01", "gender": 1}


def signup(run, tag):
    if not os.path.isdir(MAIL):
        raise SystemExit(f"SINK_MAIL_DIR {MAIL} does not exist")
    em = f"qa-wp-{run}-{tag}@example.test"
    pw = _password()
    before = set(glob.glob(os.path.join(MAIL, "*.eml")))
    body = addr(em, f"QA WP {run} {tag}")
    body.update({"password": pw, "confirmPassword": pw})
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
    return uid, em, pw


def google_like(run, tag):
    em = f"qa-wp-{run}-{tag}@example.test"
    pw = _password()
    uid = int(one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, GoogleId, IsEmailVerified, IsMobileVerified, Status,"
        " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted)"
        f" OUTPUT inserted.UserId VALUES (1, {q('QA WP ' + run + ' ' + tag)}, {q(em)}, N'', {q(_hash(pw))}, {q('qa-wp-google-' + run + '-' + tag)}, 1, 0, 1,"
        " 0, 0, SYSUTCDATETIME(), 1, 0)"))
    role = one("SELECT RoleId FROM MST_Role WHERE RoleCode=N'CUSTOMER'")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) VALUES ({uid}, {role}, SYSUTCDATETIME())")
    return uid, em, pw


def set_password(uid):
    pw = _password()
    sql(f"UPDATE MST_User SET PasswordHash={q(_hash(pw))}, MustChangePassword=0, FailedLoginCount=0, LockoutEndUtc=NULL WHERE UserId={uid}")
    return pw


def login(em, pw, portal="customer"):
    s, b = api("POST", "/auth/login", {"email": em, "password": pw, "portal": portal})
    if s != 200:
        raise SystemExit(f"login {em}: {s} {b}")
    return b["data"]


def flag(uid):
    r = sql(f"SELECT CAST(WelcomeShown AS int), ISNULL(CAST(CreatedBy AS varchar(20)), 'NULL') FROM MST_User WHERE UserId={uid}")
    return (int(r[0][0]), r[0][1]) if r else (None, None)


def remove(ids):
    for uid in ids:
        sql(f"UPDATE MST_User SET IsDeleted=1, IsActive=0, Status=2, DeletedDate=SYSUTCDATETIME() WHERE UserId={uid};"
            f"UPDATE TRN_RefreshToken SET RevokedUtc=SYSUTCDATETIME(), RevokedReason=N'QaCleanup' WHERE UserId={uid} AND RevokedUtc IS NULL")
    return len(ids)
