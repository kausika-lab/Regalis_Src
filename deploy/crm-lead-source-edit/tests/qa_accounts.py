"""crm-lead-source-edit kit: shared helpers (copied from deploy/admin-add-customer) for the e2e and UI checks, LOCAL Dev only.

REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD are used when set. When they are not, the scripts make their own
short-lived sign-ins instead of skipping:

  qa-cls-admin-<run>@example.test   role ADMIN    (has CUSTOMER.CREATE)
  qa-cls-mgr-<run>@example.test     role MANAGER  (CUSTOMER.VIEW, no CUSTOMER.CREATE)

They are inserted straight into RegalisWorkSpace_Dev (MST_User + MAP_UserRole) with a random password that is
generated in memory, hashed the way the API hashes (PBKDF2-HMAC-SHA256, 210 000 iterations, "v1.<it>.<salt>.<key>")
and never written anywhere. At the end they are soft-deleted (IsDeleted = 1, inactive) and their refresh tokens
revoked, so they can no longer sign in. Refuses to run against anything but localhost\\SQLEXPRESS2025 /
RegalisWorkSpace_Dev."""
import base64, hashlib, json, os, secrets, socket, string, subprocess, time, urllib.error, urllib.request

API = os.environ.get("REGALIS_API_BASE", "http://127.0.0.1:81") + "/api"
DB_SERVER, DB_NAME = r"localhost\SQLEXPRESS2025", "RegalisWorkSpace_Dev"
SQL = ["sqlcmd", "-S", DB_SERVER, "-E", "-C", "-d", DB_NAME, "-I", "-b", "-h", "-1", "-W", "-s", "|"]
assert DB_NAME.endswith("_Dev"), "local Dev only"


def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


def q(s):
    return "N'" + str(s).replace("'", "''") + "'"


def api(method, path, body=None, token=None):
    for attempt in range(10):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(12 + 4 * attempt)
                continue
            try:
                return e.code, json.loads(e.read() or b"{}")
            except Exception:
                return e.code, {}
    raise SystemExit("rate limited")


def sink_up():
    try:
        with socket.create_connection(("127.0.0.1", 2525), timeout=3) as so:
            return so.recv(100).startswith(b"220")
    except OSError:
        return False


def _hash(password):
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 210000, 32)
    return f"v1.210000.{base64.b64encode(salt).decode()}.{base64.b64encode(key).decode()}"


def _password():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(20)) + "Qa7#"


class TempStaff:
    """Short-lived staff sign-ins for the checks (see the module doc)."""

    def __init__(self, run):
        self.run = run
        self.ids = []

    def make(self, tag, role_code, full_name):
        email = f"qa-cls-{tag}-{self.run}@example.test"
        pw = _password()
        role_id = one(f"SELECT RoleId FROM MST_Role WHERE RoleCode={q(role_code)}")
        if not role_id:
            raise SystemExit(f"role {role_code} missing")
        uid = one(
            "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status,"
            " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, LastPasswordChangeUtc)"
            f" OUTPUT inserted.UserId VALUES (2, {q(full_name)}, {q(email)}, N'', {q(_hash(pw))}, 1, 0, 1, 0, 0, SYSUTCDATETIME(), 1, 0, SYSUTCDATETIME())")
        sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) VALUES ({uid}, {role_id}, SYSUTCDATETIME())")
        self.ids.append(int(uid))
        return int(uid), email, pw

    def remove(self):
        for uid in self.ids:
            sql(f"UPDATE MST_User SET IsDeleted=1, IsActive=0, Status=2, DeletedDate=SYSUTCDATETIME() WHERE UserId={uid};"
                f"UPDATE TRN_RefreshToken SET RevokedUtc=SYSUTCDATETIME(), RevokedReason=N'QaCleanup' WHERE UserId={uid} AND RevokedUtc IS NULL")
        n = len(self.ids)
        self.ids = []
        return n


def admin_signin(staff):
    """(token, email, password, userId): REGALIS_ADMIN_* when set, else a temporary ADMIN account."""
    email, pw = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
    if email and pw:
        uid = int(one(f"SELECT UserId FROM MST_User WHERE Email={q(email)} AND IsDeleted=0"))
    else:
        uid, email, pw = staff.make("admin", "ADMIN", f"QA CLS Admin {staff.run}")
    s, b = api("POST", "/auth/login", {"email": email, "password": pw, "portal": "admin"})
    if s != 200:
        raise SystemExit(f"admin sign-in failed: {s} {b}")
    return b["data"]["accessToken"], email, pw, uid


def make_customer(staff, tag, full_name):
    """A short-lived CUSTOMER sign-in (same insert as TempStaff.make, user type 1, CUSTOMER role).
    Removed by staff.remove() with the staff accounts."""
    email = f"qa-cls-{tag}-{staff.run}@example.test"
    pw = _password()
    role_id = one("SELECT RoleId FROM MST_Role WHERE RoleCode=N'CUSTOMER'")
    uid = one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status,"
        " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, LastPasswordChangeUtc)"
        f" OUTPUT inserted.UserId VALUES (1, {q(full_name)}, {q(email)}, N'+9190000{staff.run}{tag[-1:] if tag[-1:].isdigit() else '0'}', {q(_hash(pw))}, 1, 0, 1, 0, 0, SYSUTCDATETIME(), 1, 0, SYSUTCDATETIME())")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) VALUES ({uid}, {role_id}, SYSUTCDATETIME())")
    staff.ids.append(int(uid))
    return int(uid), email, pw
