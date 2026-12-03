"""Shared helpers for the quotation-terms-default tests (LOCAL Dev stack only).

Sign-in: when REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD are set they are used as well (the
settings read cache is then evicted through PUT /api/settings when the default is put back).
The main flow always runs as a temporary Finance user the test creates itself: Finance has
QUOTATION.CREATE / EDIT / DELETE / PRINT but not SETTING.EDIT, which is the case that matters.
Its password is random, generated per run, never printed or written to a file, and hashed here
exactly as Regalis.Infrastructure.Security.PasswordHasher does (PBKDF2-HMAC-SHA256, 210 000
iterations, 16-byte salt, 32-byte subkey, "v1.{iterations}.{salt}.{subkey}"). The user is
soft-deleted at the end.
"""
import base64, hashlib, json, os, random, secrets, subprocess, time, urllib.error, urllib.request

API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b"]
KEY = "Quotation.TermsAndConditions"
RUN = str(random.randint(10000, 99999))
FINANCE_ROLE = "FINANCE"


def sql(q):
    out = subprocess.run(SQL + ["-h", "-1", "-W", "-s", "|", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


def hex_of(q):
    """One nvarchar(max) value as UTF-16LE hex. -y 0 (whole value) cannot be combined with -h / -W."""
    out = subprocess.run(SQL + ["-y", "0", "-Q", "SET NOCOUNT ON; SELECT 'HEX:' + ISNULL(CONVERT(varchar(max), CAST((" + q + ") AS varbinary(max)), 2), 'NULL')"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed (hex): " + out.stdout + out.stderr)
    rows = [l.strip() for l in out.stdout.splitlines() if l.strip().startswith("HEX:")]
    return rows[0][4:] if rows else None


def text_of(q):
    h = hex_of(q)
    return None if h in (None, "NULL") else bytes.fromhex(h).decode("utf-16-le")


def snap():
    """Exact state of the setting row: id, value hex, ModifiedDate, ModifiedBy; None when missing."""
    r = sql(f"SELECT AppSettingId, ISNULL(CONVERT(varchar(30), ModifiedDate, 126), 'NULL'), ISNULL(CAST(ModifiedBy AS varchar(20)), 'NULL'),"
            f" ISNULL(DATALENGTH(SettingValue), 0) / 2, IsDeleted FROM MST_AppSetting WHERE SettingKey = '{KEY}'")
    if not r:
        return None
    h = hex_of(f"SELECT SettingValue FROM MST_AppSetting WHERE SettingKey = '{KEY}'")
    h = "" if h == "NULL" else h
    if len(h) // 4 != int(r[0][3]):
        raise SystemExit("could not read the setting whole; refusing to run (the restore would truncate it)")
    return [r[0][0], h, r[0][1], r[0][2], r[0][4]]


def default_value():
    s = snap()
    return None if s is None else bytes.fromhex(s[1]).decode("utf-16-le")


def quotation_terms(qid):
    return text_of(f"SELECT TermsAndConditions FROM TRN_Quotation WHERE QuotationId = {int(qid)}")


# ------------------------------------------------------------------ HTTP
TOKENS = {}


def raw(method, path, token=None, body=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def login(email, password, portal="admin"):
    for _ in range(8):
        s, b = raw("POST", "/auth/login", None, {"email": email, "password": password, "portal": portal})
        if s == 200:
            tok = json.loads(b)["data"]["accessToken"]
            TOKENS[tok] = (email, password, portal)
            return tok
        if s == 429:
            time.sleep(20)
            continue
        raise SystemExit(f"login {email} failed: {s} {b[:300]!r}")
    raise SystemExit("login rate limited")


def call(method, path, token=None, body=None):
    s, b = 0, b""
    for _ in range(8):
        s, b = raw(method, path, token, body)
        if s == 401 and token in TOKENS:
            token = login(*TOKENS[token])
            continue
        if s == 429:
            time.sleep(15)
            continue
        break
    try:
        return s, json.loads(b or b"{}")
    except Exception:
        return s, {"_raw": b}


# ------------------------------------------------------------------ temporary Finance user
def _hash(password):
    salt = secrets.token_bytes(16)
    sub = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210000, 32)
    return f"v1.210000.{base64.b64encode(salt).decode()}.{base64.b64encode(sub).decode()}"


def create_finance_user(tag):
    """Creates qtd-<tag>-<run>@example.test with the Finance role; returns (userId, email, password)."""
    email = f"qtd-{tag}-{RUN}@example.test"
    password = "Qtd#" + secrets.token_urlsafe(18)
    mobile = "9" + "".join(random.choice("0123456789") for _ in range(9))
    uid = one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status,"
        " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, WelcomeShown, DefaultLocationId)"
        f" OUTPUT inserted.UserId VALUES (2, N'QTD test finance {RUN}', N'{email}', N'{mobile}', N'{_hash(password)}', 1, 0, 1,"
        " 0, 0, SYSUTCDATETIME(), 1, 0, 1, (SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted = 0 ORDER BY LocationId))")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT {uid}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = '{FINANCE_ROLE}'")
    return int(uid), email, password


def remove_user(uid):
    sql(f"UPDATE MST_User SET IsDeleted = 1, IsActive = 0, DeletedDate = SYSUTCDATETIME() WHERE UserId = {int(uid)}")


# ------------------------------------------------------------------ quotations
def quotation_body(terms, name_suffix="", lines=True):
    body = {
        "customerId": None, "customerName": f"QTD e2e lead {RUN}{name_suffix}", "billingAddress": "1 Test Street, Bengaluru",
        "customerGstin": None, "locationId": None, "quotationDate": None, "validUntil": None, "referenceNumber": None,
        "subject": f"quotation-terms-default test {RUN}", "salespersonId": None, "placeOfSupplyStateCode": "29",
        "discountType": 1, "discountValue": 0, "tdsCode": None, "adjustmentLabel": None, "adjustmentAmount": 0,
        "advanceInvoiceEnabled": False, "advanceType": 1, "advanceValue": 1,
        "termsAndConditions": terms, "remarks": None, "internalNote": None,
        "lines": [{"lineType": 2, "serviceType": 5, "workspaceTypeId": None, "serviceItemId": None, "workspaceId": None,
                   "passPlanId": None, "description": f"QTD test item {RUN}", "lineNotes": None, "hsnSacCode": None,
                   "quantity": 1, "durationValue": None, "durationUnit": "One-time", "unitPrice": 100, "standardRate": None,
                   "discountAmount": 0, "taxPercent": 18}] if lines else [],
    }
    return body


def restore_default(found, admin_token=None, log=print):
    """Puts the setting row back exactly as found and makes sure the API serves it again."""
    if admin_token:
        # Evicts the 60 s read cache before the exact SQL restore.
        call("PUT", "/settings", admin_token, {"settings": [{"settingKey": KEY, "settingValue": bytes.fromhex(found[1]).decode("utf-16-le") if found else ""}]})
    if found is None:
        sql(f"DELETE FROM MST_AppSetting WHERE SettingKey = '{KEY}'")
    else:
        md = "NULL" if found[2] == "NULL" else f"'{found[2]}'"
        val = f"CAST(0x{found[1]} AS nvarchar(max))" if found[1] else "N''"
        sql(f"UPDATE MST_AppSetting SET SettingValue = {val}, ModifiedDate = {md}, ModifiedBy = {found[3]} WHERE SettingKey = '{KEY}'")
    if not admin_token:
        log("waiting 61 s for the API's settings read cache to expire (no admin credentials to evict it)")
        time.sleep(61)
