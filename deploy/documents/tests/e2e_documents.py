"""Full API test of the Documents kit (deploy/documents), against a LOCAL stack only. Standard library only.

  API  REGALIS_API (default http://127.0.0.1:5081/api) - a build that carries the documents kit
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev, migration 20261224120000_Documents applied
  Mail the API must send to the local SMTP sink on 127.0.0.1:2525; DOC_MAIL_DIR is the folder the sink writes .eml to
  Files DOC_UPLOAD_ROOT is the API's upload root (App_Data/uploads) so the files the run made can be removed

Covers spec section 21.1 item by item, and: list merging, the Required lists tab (line added later, Ask for it, take
off), refused file types and the 25 MB boundary, HEIC (original kept, browser preview), send back / accept / replace
(the count never dips), sensitive lines and the front desk, row scoping (another customer's id in path, body, header,
query, version id, zip), signed links (10 minutes, tampering, expiry proved by setting link.minutes to 1 and by a real
11-minute wait, re-checked when used), the virtual office hold (automatic release, early release with reason, send
with a release reason, the referenced electricity bill follows renewals), Send a document (kinds, templates and drafts,
expects return, keep a copy, WhatsApp link, no email address), our own documents (figures, renew / superseded kept,
archive / restore, permanent delete owner-only with a typed reason, owner-only rows absent), the reminder ladder and
the admin "uploads waiting" notice (run by the API's own 5-minute job), retention, Settings, and the role matrix.

Creates: customers and staff doct-*@example.test (passes inserted by SQL, PassNumber DOCT-<run>-*), company documents
named DocT<run>*, list lines and a template named DocT<run>*, a team.DocT<run> setting. Removes all of it at the end,
even after a failure (rows deleted, files deleted, users soft-deleted), restores every setting it changed, and deletes
the job marker rows it caused (today's retention marker is re-created by the job).

Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, DOC_MAIL_DIR, DOC_UPLOAD_ROOT, DOC_LONG_WAIT=0 to skip the real
11-minute link wait.   usage: python -I e2e_documents.py
"""
import base64, datetime as dt, email, email.header, glob, io, json, os, random, shutil, subprocess, sys, threading, time
import urllib.error, urllib.request, uuid, zipfile

sys.stdout.reconfigure(encoding="utf-8")
API = os.environ.get("REGALIS_API", "http://127.0.0.1:5081/api")
ROOT = API[:-4] if API.endswith("/api") else API
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|", "-f", "65001"]
MAIL = os.environ["DOC_MAIL_DIR"]
UPLOAD_ROOT = os.environ.get("DOC_UPLOAD_ROOT")
LONG_WAIT = os.environ.get("DOC_LONG_WAIT", "1") != "0"
RUN = str(random.randint(10000, 99999))
T = f"DocT{RUN}"
UA = "doc-e2e/1.0"
START = time.time()
results = []

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
PDF3 = PDF.replace(b"/Count 1>>", b"/Count 3>>") + b"4 0 obj<</Type/Page>>endobj 5 0 obj<</Type/Page>>endobj\n"
JPG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAeACgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD1Ciiiv5MP1AKKKKACiiigAooooAKKKKACiiigD//Z")
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAACgAAAAeCAYAAABe3VzdAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAADsMAAA7DAcdvqGQAAAA/SURBVFhH7c4hAQAgAMAw4hCbOLQCj71BTMxcfew1z8/GG35jsDJYGawMVgYrg5XBymBlsDJYGawMVgYrg9UFX4z+9gBf6X0AAAAASUVORK5CYII=")
# An iPhone HEIC begins with an ISO-BMFF 'ftyp' box, brand 'heic'. The server never decodes it; it keeps the original.
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + bytes(range(256)) * 8
DOCX = b"PK\x03\x04" + b"\x14\x00\x06\x00" + b"\x00" * 200
DOC_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200
MB = 1024 * 1024


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def section(n):
    print(f"\n== {n} ==", flush=True)


def sql(q):
    out = subprocess.run(SQL + ["-b", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise RuntimeError("SQL failed: " + q[:300] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


# ---- HTTP ------------------------------------------------------------------------------------------

def _req(method, url, token=None, data=None, ctype="application/json", headers=None):
    for attempt in range(30):
        req = urllib.request.Request(url, data=data, method=method)
        if ctype:
            req.add_header("Content-Type", ctype)
        req.add_header("User-Agent", UA)
        if token:
            req.add_header("Authorization", "Bearer " + token)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 29:
                time.sleep(4)
                continue
            return e.code, e.read(), e.headers
    raise RuntimeError("rate limited")


def _json(b):
    try:
        return json.loads(b) if b else {}
    except ValueError:
        return {"raw": b[:300]}


def multipart(fields=None, files=None):
    bnd = uuid.uuid4().hex
    parts = []
    for k, v in (fields or {}).items():
        parts.append(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    for (field, name, content, ctype) in (files or []):
        parts.append(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={bnd}"


class Who:
    """A signed-in user. Logs in again on 401 (customer tokens last about five minutes)."""

    def __init__(self, email_, password, portal, label):
        self.email, self.password, self.portal, self.label = email_, password, portal, label
        self.token = None
        self.login()

    def login(self):
        s, b, _ = _req("POST", API + "/auth/login", None, json.dumps({"email": self.email, "password": self.password, "portal": self.portal}).encode())
        if s != 200:
            raise RuntimeError(f"login {self.label} failed: {s} {b[:300]}")
        self.token = _json(b)["data"]["accessToken"]

    def raw(self, method, path, data=None, ctype="application/json", headers=None):
        s, b, h = _req(method, API + path, self.token, data, ctype, headers)
        if s == 401:
            self.login()
            s, b, h = _req(method, API + path, self.token, data, ctype, headers)
        return s, b, h

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else (b"{}" if method in ("POST", "PUT") else None)
        s, b, _ = self.raw(method, path, data, "application/json", headers)
        return s, _json(b)

    def upload(self, path, name, content, ctype="application/pdf", fields=None, preview=None):
        files = [("file", name, content, ctype)] if content is not None else []
        if preview is not None:
            files.append(("preview", "preview.jpg", preview, "image/jpeg"))
        data, ct = multipart(fields, files)
        s, b, _ = self.raw("POST", path, data, ct)
        return s, _json(b)


def fetch(url, headers=None):
    """Open a signed link anonymously, like a different browser with no session."""
    s, b, h = _req("GET", ROOT + url, None, None, None, headers)
    return s, b, h


def mails_to(addr, since):
    out = []
    for f in sorted(glob.glob(os.path.join(MAIL, "*.eml"))):
        if os.path.getmtime(f) < since:
            continue
        raw = open(f, "rb").read()
        first = raw.split(b"\r\n", 1)[0].lower()
        if addr.lower().encode() not in first:
            continue
        m = email.message_from_bytes(raw.split(b"\r\n", 1)[1])
        subj = str(email.header.make_header(email.header.decode_header(m.get("Subject", ""))))
        body = ""
        for part in m.walk():
            if part.get_content_maintype() == "text":
                body += (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        out.append({"subject": subj, "body": body, "raw": raw.decode("utf-8", "replace"), "rcpt": raw.split(b"\r\n", 1)[0].decode()})
    return out


def wait_mails(addr, since, n=1, secs=8):
    end = time.time() + secs
    while True:
        m = mails_to(addr, since)
        if len(m) >= n or time.time() > end:
            return m
        time.sleep(0.5)


# ---- test data ---------------------------------------------------------------------------------------

TEST_USERS = "(Email LIKE 'doct-%@example.test' OR Email LIKE 'doct-%@example.invalid')"
CHANGED_SETTINGS = {}


def purge():
    rows = sql(f"SELECT UserId FROM MST_User WHERE {TEST_USERS}")
    company_files = [r[0] for r in sql("SELECT v.StoredName FROM TRN_CompanyDocumentVersion v JOIN MST_CompanyDocument c ON c.CompanyDocumentId = v.CompanyDocumentId WHERE c.Name LIKE 'DocT%'")]
    sql(f"""DECLARE @u TABLE (id bigint); INSERT INTO @u SELECT UserId FROM MST_User WHERE {TEST_USERS};
        DECLARE @d TABLE (id bigint); INSERT INTO @d SELECT CustomerDocumentId FROM TRN_CustomerDocument WHERE CustomerId IN (SELECT id FROM @u);
        DECLARE @c TABLE (id bigint); INSERT INTO @c SELECT CompanyDocumentId FROM MST_CompanyDocument WHERE Name LIKE 'DocT%';
        DELETE FROM TRN_DocumentAccessLog WHERE CustomerDocumentId IN (SELECT id FROM @d) OR CompanyDocumentId IN (SELECT id FROM @c) OR UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_DocumentEvent WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c) OR Text LIKE '%DocT%';
        DELETE FROM TRN_DocumentReminder WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c);
        UPDATE TRN_CustomerDocument SET CurrentVersionId = NULL, AcceptedVersionId = NULL, ReturnForDocumentId = NULL, CompanyDocumentId = NULL WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_DocumentVersion WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_CustomerDocument WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM MST_DocCustomerPref WHERE CustomerId IN (SELECT id FROM @u);
        UPDATE MST_CompanyDocument SET CurrentVersionId = NULL WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_CompanyDocumentVersion WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM MST_CompanyDocument WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM MST_DocRequiredItem WHERE Name LIKE 'DocT%';
        DELETE FROM MST_DocTemplate WHERE Name LIKE 'DocT%';
        DELETE FROM MST_CompanyDocCategory WHERE Name LIKE 'DocT%';
        DELETE FROM MST_DocumentSetting WHERE SettingKey LIKE 'team.DocT%';
        DELETE FROM TRN_Notification WHERE UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_CustomerPass WHERE CustomerId IN (SELECT id FROM @u) AND PassNumber LIKE 'DOCT-%';
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")
    if UPLOAD_ROOT:
        for (cid,) in rows:
            shutil.rmtree(os.path.join(UPLOAD_ROOT, "documents", "customers", cid), ignore_errors=True)
            for f in glob.glob(os.path.join(UPLOAD_ROOT, "documents", "drafts", f"{cid}_*.pdf")):
                os.remove(f)
        for f in company_files:
            for p in (f, os.path.splitext(f)[0] + "_t.jpg"):
                try:
                    os.remove(os.path.join(UPLOAD_ROOT, "documents", "company", p))
                except OSError:
                    pass


admin = Who(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"], "admin", "admin")
ADMIN_ID = int(one(f"SELECT UserId FROM MST_User WHERE Email = '{os.environ['REGALIS_ADMIN_EMAIL']}'"))
USERS = {}


def make_user(tag, name, utype, role_code, company=None, mobile=None):
    pw = "DocT#" + RUN + "x"
    role = one(f"SELECT RoleId FROM MST_Role WHERE RoleCode='{role_code}'")
    em = f"doct-{tag}{RUN}@example.test"
    body = {"fullName": name, "email": em, "mobileNumber": mobile or f"+9179{RUN}{random.randint(100, 999)}", "password": pw, "userType": utype,
            "roleIds": [int(role)], "companyName": company, "defaultLocationId": 2}
    s, b = admin.call("POST", "/users", body)
    if s not in (200, 201):
        raise RuntimeError(f"create user {tag}: {s} {b}")
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', AddressLine2='Block A', Gender=2, "
        f"City='Bengaluru', State='Karnataka', Country='India', PostalCode='560098' WHERE UserId={uid}")
    if one("SELECT COUNT(*) FROM sys.columns WHERE object_id = OBJECT_ID('MST_User') AND name = 'WelcomeShown'") == "1":
        sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId={uid}")
    USERS[tag] = (uid, em, pw)
    return uid, em, pw


def add_pass(uid, prefix, tag, frm="DATEADD(day,-3,CAST(SYSUTCDATETIME() AS date))", to="DATEADD(month,1,CAST(SYSUTCDATETIME() AS date))"):
    plan = one(f"SELECT TOP 1 PassPlanId FROM MST_PassPlan WHERE PlanCode LIKE '{prefix}%' ORDER BY PassPlanId")
    sql(f"""INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount, Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)
        VALUES ('DOCT-{RUN}-{tag}', {uid}, {plan}, 2, 2, SYSUTCDATETIME(), {frm}, {to}, 0, 0, 0, 0, 1, SYSUTCDATETIME(), 1, 0, 0, 0)""")


def ov(who):
    s, b = who.call("GET", "/portal/documents")
    if s != 200:
        raise RuntimeError(f"overview {who.label}: {s} {b}")
    return b["data"]


def line_of(o, item_id):
    return next((l for l in o["needed"] if l["requiredItemId"] == item_id), None)


def adm_customer(cid, who=None):
    s, b = (who or admin).call("GET", f"/admin/documents/customers/{cid}")
    return b.get("data") if s == 200 else None


def adm_line(cid, item_id, who=None):
    c = adm_customer(cid, who)
    return next((l for l in c["lines"] if l["requiredItemId"] == item_id), None)


def set_setting(key, value):
    if key not in CHANGED_SETTINGS:
        CHANGED_SETTINGS[key] = one(f"SELECT SettingValue FROM MST_DocumentSetting WHERE SettingKey='{key}'")
    return admin.call("PUT", "/admin/documents/settings", {"settings": [{"key": key, "value": value}]})


def restore_settings():
    for k, v in CHANGED_SETTINGS.items():
        if v is None:
            sql(f"DELETE FROM MST_DocumentSetting WHERE SettingKey='{k}'")
        else:
            s, b = admin.call("PUT", "/admin/documents/settings", {"settings": [{"key": k, "value": v}]})
            if s != 200:
                sql(f"UPDATE MST_DocumentSetting SET SettingValue=N'{v}' WHERE SettingKey='{k}'")


def tamper(url, payload_fn=None, sig_fn=None):
    tok = url.rsplit("/", 1)[1]
    p, sgn = tok.split(".")
    raw = base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode()
    if payload_fn:
        raw = payload_fn(raw)
    p2 = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    if sig_fn:
        sgn = sig_fn(sgn)
    return url.rsplit("/", 1)[0] + "/" + p2 + "." + sgn


def link_claims(url):
    tok = url.rsplit("/", 1)[1].split(".")[0]
    return base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4)).decode().split("|")


IT = {"cab_inc": 1, "cab_deed": 2, "cab_pan": 3, "cab_gst": 4, "cab_aadhaar": 5, "cab_span": 6, "cab_addr": 7, "cab_people": 8, "cab_sign": 9,
      "desk_id": 10, "desk_pan": 11, "desk_photo": 12, "desk_sign": 13, "pass_id": 14, "pass_photo": 15, "pass_sign": 16,
      "vo_inc": 17, "vo_moa": 18, "vo_pan": 19, "vo_aadhaar": 20, "vo_dpan": 21, "vo_photo": 22, "vo_board": 23, "vo_spec": 24, "vo_sign": 25, "vo_use": 26}
GIVE = {"cab_agree": 27, "vo_noc": 36, "vo_rent": 37, "vo_bill": 38, "vo_agree": 39}

purge()
sql("DELETE FROM MST_DocumentSetting WHERE SettingKey LIKE 'team.DocT%'")
ladder = {}
long_link = None
try:
    section("setup")
    cab = make_user("cab", f"{T} Ravi Cabin", 1, "CUSTOMER", f"{T} Cabin Pvt Ltd", "+919876500011")
    vo = make_user("vo", f"{T} Meera VO", 1, "CUSTOMER", f"{T} Halcyon LLP", "+919876500022")
    mix = make_user("mix", f"{T} Arun Both", 1, "CUSTOMER", f"{T} Both Pvt Ltd")
    desk = make_user("desk", f"{T} Desk Person", 1, "CUSTOMER")
    hot = make_user("hot", f"{T} Hot Desk", 1, "CUSTOMER")
    none_ = make_user("none", f"{T} Day Pass Only", 1, "CUSTOMER")
    early = make_user("early", f"{T} Early VO", 1, "CUSTOMER", f"{T} Early LLP", "+919876500033")
    ret = make_user("ret", f"{T} Former Member", 1, "CUSTOMER", f"{T} Former Pvt Ltd")
    mgr = make_user("mgr", f"{T} Ops Manager", 2, "MANAGER")
    sal = make_user("sal", f"{T} Front Desk", 2, "SALES")
    fin = make_user("fin", f"{T} Finance", 2, "FINANCE")
    add_pass(cab[0], "MEM-CABIN", "cab")
    add_pass(vo[0], "MEM-VIRTUAL", "vo")
    add_pass(mix[0], "MEM-CABIN", "mix1")
    add_pass(mix[0], "MEM-VIRTUAL", "mix2")
    add_pass(desk[0], "MEM-DEDICATED", "desk")
    add_pass(hot[0], "MEM-HOT", "hot")
    add_pass(early[0], "MEM-VIRTUAL", "early")
    add_pass(ret[0], "MEM-CABIN", "ret")
    C = Who(cab[1], cab[2], "customer", "cabin customer")
    V = Who(vo[1], vo[2], "customer", "VO customer")
    M = Who(mix[1], mix[2], "customer", "cabin+VO customer")
    D = Who(desk[1], desk[2], "customer", "desk customer")
    H = Who(hot[1], hot[2], "customer", "hot desk customer")
    N = Who(none_[1], none_[2], "customer", "no membership")
    E = Who(early[1], early[2], "customer", "early-release VO")
    R = Who(ret[1], ret[2], "customer", "former customer")
    MG = Who(mgr[1], mgr[2], "admin", "manager")
    SA = Who(sal[1], sal[2], "admin", "front desk")
    FI = Who(fin[1], fin[2], "admin", "finance")
    print(f"run {RUN}: cab={cab[0]} vo={vo[0]} mix={mix[0]} early={early[0]} mgr={mgr[0]} sales={sal[0]}")

    # A real 11-minute link: minted now, opened again at the end.
    s, b = C.upload(f"/portal/documents/lines/i{IT['cab_inc']}/upload", "incorporation.pdf", PDF)
    cab_inc_doc = b["data"]["documentId"]
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    long_link = (time.time(), b["data"]["url"])

    # ---- the reminder ladder: documents set up now, checked after the API's own 5-minute job has run -------------
    today = dt.date.today()

    def own_create(who, cat, name, days=None, file=True, extra=None):
        data = {"categoryId": cat, "name": name}
        if days is not None:
            data["expiresOn"] = (today + dt.timedelta(days=days)).isoformat()
        data.update(extra or {})
        return who.upload("/admin/documents/own", "doc.pdf" if file else None, PDF if file else None, fields={"data": json.dumps(data)})

    for key, cat, days in [("L100", 3, 100), ("L91", 3, 91), ("L90", 3, 90), ("L45", 3, 45), ("L7", 3, 7), ("L0", 3, 0), ("LX", 3, -39), ("P150", 4, 150), ("PAY20", 6, 20), ("NE", 1, 5), ("ARC", 3, 5)]:
        s, b = own_create(admin, cat, f"{T} ladder {key}", days)
        if s != 200:
            raise RuntimeError(f"ladder doc {key}: {s} {b}")
        ladder[key] = b["data"]["doc"]["companyDocumentId"]
    admin.call("POST", f"/admin/documents/own/{ladder['ARC']}/archive", {"reason": "DocT archived ladder test"})
    LADDER_T0 = time.time()

    # ================================================================================================
    section("1. roles and menus (14.3)")
    s, b = admin.call("GET", "/menus/my")
    check("admin sidebar has Documents (ADM_DOCUMENTS)", "ADM_DOCUMENTS" in json.dumps(b), s)
    s, b = C.call("GET", "/menus/my")
    check("customer sidebar has Documents (CUST_DOCUMENTS)", "CUST_DOCUMENTS" in json.dumps(b), s)
    s, b = FI.call("GET", "/menus/my")
    check("finance (DOC.VIEW) sidebar has Documents", "ADM_DOCUMENTS" in json.dumps(b), s)
    matrix = [
        # (label, method, path, body, {who: expected})
        ("GET customers", "GET", "/admin/documents/customers", None, {"admin": 200, "mgr": 200, "sal": 200, "fin": 200, "cust": 403}),
        ("GET one customer", "GET", f"/admin/documents/customers/{cab[0]}", None, {"admin": 200, "mgr": 200, "sal": 200, "fin": 200, "cust": 403}),
        ("GET chips (DOC.CHECK)", "GET", "/admin/documents/chips", None, {"admin": 200, "mgr": 200, "sal": 200, "fin": 403, "cust": 403}),
        ("GET send context (DOC.SEND)", "GET", f"/admin/documents/customers/{cab[0]}/send", None, {"admin": 200, "mgr": 200, "sal": 403, "fin": 403, "cust": 403}),
        ("GET own register (DOC.OWN)", "GET", "/admin/documents/own", None, {"admin": 200, "mgr": 200, "sal": 403, "fin": 403, "cust": 403}),
        ("GET settings (DOC.SETTINGS)", "GET", "/admin/documents/settings", None, {"admin": 200, "mgr": 403, "sal": 403, "fin": 403, "cust": 403}),
        ("POST lists (DOC.SETTINGS)", "POST", "/admin/documents/lists", {"membershipType": 1, "side": 1, "name": ""}, {"mgr": 403, "sal": 403, "fin": 403, "cust": 403}),
        ("PUT settings (DOC.SETTINGS)", "PUT", "/admin/documents/settings", {"settings": []}, {"mgr": 403, "sal": 403, "fin": 403, "cust": 403}),
        ("POST release (DOC.RELEASE)", "POST", f"/admin/documents/customers/{vo[0]}/release", {"reason": "x"}, {"sal": 403, "fin": 403, "cust": 403}),
        ("POST email-list (DOC.OWN)", "POST", "/admin/documents/own/email-list", None, {"sal": 403, "fin": 403, "cust": 403}),
        ("POST not-applicable (DOC.CHECK)", "POST", f"/admin/documents/customers/{cab[0]}/lines/i{IT['cab_deed']}/not-applicable", {"reason": ""}, {"fin": 403, "cust": 403}),
        ("POST own delete (owner)", "POST", f"/admin/documents/own/{ladder['L100']}/delete", {"reason": "x"}, {"mgr": 403, "sal": 403, "fin": 403, "cust": 403}),
    ]
    whos = {"admin": admin, "mgr": MG, "sal": SA, "fin": FI, "cust": C}
    for label, method, path, body, exp in matrix:
        for w, want in exp.items():
            st = whos[w].call(method, path, body)[0]
            check(f"{label}: {w} -> {want}", st == want, st)
    s, b = SA.call("GET", "/admin/documents/lists")
    check("Required lists GET: front desk refused (spec 17.2: GET/PUT lists need DOC.SETTINGS; 2.2: owner)", s == 403, f"front desk got {s}")
    s, b = admin.call("GET", "/admin/documents/settings")
    perms = {p["code"]: p["roles"] for p in b["data"]["permissions"]}
    check("Settings shows who holds each DOC permission (SENSITIVE: admin+manager only)",
          sorted(perms.get("DOC.SENSITIVE", [])) == ["Administrator", "Operations Manager"] and "Sales / Front desk" in perms.get("DOC.CHECK", []), perms)
    s, b = C.call("GET", "/portal/documents/badge")
    check("staff token on a customer endpoint is refused", MG.call("GET", "/portal/documents")[0] == 403, MG.call("GET", "/portal/documents")[0])

    # ================================================================================================
    section("2. each customer sees their own list (2.3, 9, 21.1 #1)")
    oc, ovv, om, od, oh, on = ov(C), ov(V), ov(M), ov(D), ov(H), ov(N)
    cab_ids = sorted(l["requiredItemId"] for l in oc["needed"])
    vo_ids = sorted(l["requiredItemId"] for l in ovv["needed"])
    check("cabin customer: the 9 cabin lines exactly", cab_ids == list(range(1, 10)), cab_ids)
    check("VO customer: the 9 VO lines + the declaration (10)", vo_ids == list(range(17, 27)), vo_ids)
    check("cabin sees nothing of the VO list, VO nothing of the cabin list", not set(cab_ids) & set(range(17, 27)) and not set(vo_ids) & set(range(1, 10)))
    check("cabin: not a virtual office, nothing held", not oc["isVirtualOffice"] and not oc["holdActive"] and not any(x["isHeldLine"] for x in oc["sent"]), (oc["isVirtualOffice"], oc["holdActive"]))
    check("VO: virtual office, held, three held rows in 'what we have sent you'", ovv["isVirtualOffice"] and ovv["holdActive"] and sum(1 for x in ovv["sent"] if x["isHeldLine"] and x["state"] == 6) == 3,
          [(x["name"], x["state"]) for x in ovv["sent"]])
    check("cabin overview names the customer and the membership", oc["companyName"] == f"{T} Cabin Pvt Ltd" and oc["memberships"] and oc["memberships"][0]["type"] == 1, oc["memberships"])
    check("cabin progress counts its own list: 1 being checked, 0 of 9 done, 8 outstanding", oc["doneCount"] == 0 and oc["totalCount"] == 9 and oc["outstanding"] == 8, (oc["doneCount"], oc["totalCount"], oc["outstanding"]))
    check("amber card names the items, not a count", len(oc["outstandingNames"]) == 8 and "Company PAN" in oc["outstandingNames"], oc["outstandingNames"])
    check("desk customer: the 4 desk lines", sorted(l["requiredItemId"] for l in od["needed"]) == [10, 11, 12, 13], [l["name"] for l in od["needed"]])
    check("hot desk / monthly pass: the 3 lines", sorted(l["requiredItemId"] for l in oh["needed"]) == [14, 15, 16], [l["name"] for l in oh["needed"]])
    check("no membership (day pass): no list, nothing sent", not on["hasList"] and not on["needed"] and not on["sent"], on)
    mnames = [l["name"] for l in om["needed"]]
    check("cabin + VO: the union, 'Company PAN' asked once (9.5)", mnames.count("Company PAN") == 1 and len(mnames) == 18, (len(mnames), mnames))
    check("cabin + VO: virtual office hold applies to the merged list", om["isVirtualOffice"] and om["holdActive"] and om["totalCount"] == 18, (om["holdActive"], om["totalCount"]))
    inc_like = [n for n in mnames if "incorporation" in n.lower()]
    check("cabin + VO: incorporation certificate asked once (9.5 'anything on both lists is asked for once')", len(inc_like) == 1, inc_like)
    sens = {l["requiredItemId"] for l in ovv["needed"] if l["isSensitive"]}
    check("sensitive lines are set on the list (Aadhaar, PAN, passport photo) (16.4)", {19, 20, 21, 22} <= sens and 24 not in sens and 23 not in sens, sens)
    s, b = C.call("GET", "/portal/documents/badge")
    check("badge = outstanding count (8)", s == 200 and b.get("data") == 8, b)
    s, b = N.call("GET", "/portal/documents/badge")
    check("badge 0 for a customer with no list", b.get("data") == 0, b)

    # ================================================================================================
    section("3. files: types, sizes, HEIC (15, 18, 21.1 #2)")
    pan_key = f"i{IT['cab_addr']}"
    refused = [("virus.exe", b"MZ\x90\x00" + b"\x00" * 300, "application/octet-stream", 415, "an .exe"),
               ("notes.txt", b"just some text, not a document at all", "text/plain", 415, "a .txt"),
               ("page.html", b"<html><script>alert(1)</script></html>" + b" " * 50, "text/html", 415, "an .html"),
               ("pic.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>" + b" " * 40, "image/svg+xml", 415, "an .svg"),
               ("fake.pdf", b"MZ\x90\x00 this is an exe renamed" + b"\x00" * 100, "application/pdf", 415, "a .pdf whose bytes are not a PDF"),
               ("photo.jpg", PNG, "image/jpeg", 415, "a PNG renamed .jpg"),
               ("report.pdf.exe", b"MZ" + b"\x00" * 300, "application/octet-stream", 415, "a double extension .pdf.exe"),
               ("noextension", PDF, "application/pdf", 415, "a file with no extension"),
               ("tiny.pdf", b"%PDF", "application/pdf", 415, "a 4-byte 'PDF'"),
               ("movie.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 300, "video/mp4", 415, "a video")]
    for name, content, ctype, want, what in refused:
        s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", name, content, ctype)
        check(f"refused: {what} -> {want} with the sentence", s == want and b.get("message") == "That format cannot be stored. PDF, JPG, PNG, Word or Excel.", (s, b.get("message")))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "empty.pdf", b"", "application/pdf")
    check("empty file refused (not stored)", s in (400, 422) and one(f"SELECT COUNT(*) FROM TRN_CustomerDocument WHERE CustomerId={cab[0]} AND RequiredItemId={IT['cab_addr']}") == "0", (s, b))
    check("empty file: the spec 18 sentence ('Choose a file first - a photograph taken on your phone is fine.')", "photograph taken on your phone is fine" in (b.get("message") or ""), b.get("message"))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", None, None)
    check("upload with nothing attached refused", s in (400, 422), (s, b))
    big = b"%PDF-1.4\n" + b"0" * (25 * MB - 9)
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "exactly-25mb.pdf", big)
    check("exactly 25 MB is accepted (limit is inclusive)", s == 200 and b["data"]["sizeBytes"] == 25 * MB, (s, b.get("message")))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "too-big.pdf", big + b"0")
    check("25 MB + 1 byte refused 413 'That file is 26 MB and the limit is 25.'", s == 413 and (b.get("message") or "").startswith("That file is 26 MB and the limit is 25."), (s, b.get("message")))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "thirty.pdf", b"%PDF-1.4\n" + b"0" * (31 * MB - 9))
    check("31 MB refused 413 with the spec sentence", s == 413 and "31 MB and the limit is 25" in (b.get("message") or ""), (s, b.get("message")))
    for name, content, ctype in [("Upper.PDF", PDF, "application/pdf"), ("scan.docx", DOCX, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                                 ("old.doc", DOC_OLE, "application/msword"), ("sheet.xlsx", DOCX, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
                                 ("photo.png", PNG, "image/png")]:
        s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", name, content, ctype)
        check(f"accepted: {name}", s == 200, (s, b.get("message")))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "../../..\\windows\\evil.pdf", PDF)
    stored = one(f"SELECT TOP 1 StoredName FROM TRN_DocumentVersion v JOIN TRN_CustomerDocument d ON d.CustomerDocumentId=v.CustomerDocumentId WHERE d.CustomerId={cab[0]} ORDER BY v.VersionId DESC")
    check("a path in the file name is not used on disk (GUID name, folder outside wwwroot)", s == 200 and ".." not in (b["data"]["fileName"] or "") and "\\" not in b["data"]["fileName"] and len(stored) == 36 and stored.endswith(".pdf"), (b.get("data", {}).get("fileName"), stored))
    if UPLOAD_ROOT:
        check("the stored file is under the private upload root, not wwwroot", os.path.exists(os.path.join(UPLOAD_ROOT, "documents", "customers", str(cab[0]), stored)) and "wwwroot" not in UPLOAD_ROOT.lower(), UPLOAD_ROOT)
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", ("n" * 300) + ".pdf", PDF)
    check("a 300-character file name is accepted and clipped to 260", s == 200 and len(b["data"]["fileName"]) <= 260, (s, len((b.get("data") or {}).get("fileName") or "")))
    s, b = C.upload(f"/portal/documents/lines/{pan_key}/upload", "three-pages.pdf", PDF3)
    check("PDF page count is recorded (3)", s == 200 and b["data"]["pageCount"] == 3, (s, (b.get("data") or {}).get("pageCount")))
    # HEIC: original stored, a browser-made JPEG becomes the preview, download is the original.
    heic_key = f"i{IT['cab_people']}"
    s, b = C.upload(f"/portal/documents/lines/{heic_key}/upload", "IMG_4821.HEIC", HEIC, "image/heic", preview=JPG)
    hl = b.get("data") or {}
    check("HEIC from an iPhone accepted (being checked)", s == 200 and hl.get("state") == 2 and hl.get("contentType") == "image/heic", (s, b.get("message"), hl.get("contentType")))
    heic_doc = hl.get("documentId")
    s, b = C.call("GET", f"/portal/documents/lines/d{heic_doc}")
    vers = (b.get("data") or {}).get("versions") or []
    check("HEIC has a preview (hasThumb)", s == 200 and vers and vers[0]["hasThumb"], vers)
    s, b = C.call("POST", f"/portal/documents/{heic_doc}/link?mode=thumb")
    ts, tb, th = fetch(b["data"]["url"]) if s == 200 else (s, b"", {})
    check("HEIC preview opens as a JPEG", ts == 200 and tb[:3] == b"\xff\xd8\xff" and th.get("Content-Type", "").startswith("image/jpeg"), (s, ts, th.get("Content-Type") if th else None))
    s, b = C.call("POST", f"/portal/documents/{heic_doc}/link?mode=download")
    ds, db_, dh = fetch(b["data"]["url"])
    check("HEIC downloads as the original, byte for byte, as an attachment named .HEIC", ds == 200 and db_ == HEIC and "attachment" in (dh.get("Content-Disposition") or "") and "IMG_4821.HEIC" in (dh.get("Content-Disposition") or ""),
          (ds, len(db_), dh.get("Content-Disposition")))
    s, b = admin.call("POST", f"/admin/documents/{heic_doc}/link?mode=download")
    check("staff download of the HEIC is the original too", s == 200 and fetch(b["data"]["url"])[1] == HEIC, s)
    s, b = D.upload(f"/portal/documents/lines/i{IT['desk_id']}/upload", "IMG_0001.heic", HEIC, "image/heic")
    s2, b2 = D.call("GET", f"/portal/documents/lines/d{b['data']['documentId']}")
    check("HEIC uploaded from a browser that cannot draw it (Chrome/Windows) gets a preview (15: 'convert a copy to JPG for the preview')",
          s == 200 and b2["data"]["versions"][0]["hasThumb"], "no preview: the server never converts HEIC (README decision 10)")
    s, b = D.upload(f"/portal/documents/lines/i{IT['desk_photo']}/upload", "face.jpg", JPG, "image/jpeg")
    s2, b2 = D.call("GET", f"/portal/documents/lines/d{b['data']['documentId']}")
    check("a JPEG gets a thumbnail made on upload", s == 200 and b2["data"]["versions"][0]["hasThumb"], b2.get("data", {}).get("versions"))
    s, b = D.upload(f"/portal/documents/lines/i{IT['desk_sign']}/upload", "agreement.pdf", PDF)
    s2, b2 = D.call("GET", f"/portal/documents/lines/d{b['data']['documentId']}")
    check("scan state recorded on every version", s2 == 200 and b2["data"]["versions"][0]["scanLabel"] in ("Virus-checked", "Not virus-checked (no scanner on the server)"), b2.get("data", {}).get("versions"))
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    hs, hb, hh = fetch(b["data"]["url"])
    check("signed link: not cached, nosniff, no referrer", "no-store" in (hh.get("Cache-Control") or "") and hh.get("X-Content-Type-Options") == "nosniff" and hh.get("Referrer-Policy") == "no-referrer", dict(hh) if hh else None)

    # ================================================================================================
    section("4. check, send back, accept (6.1, 12, 21.1 #3)")
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/reject", {"reason": ""})
    check("send back with no reason: 422 and the spec 18 sentence", s == 422 and "Say what was wrong in a sentence" in (b.get("message") or ""), (s, b.get("message")))
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/reject", {"reason": "    "})
    check("send back with only spaces: 422", s == 422, s)
    s, b = SA.call("GET", "/admin/documents/chips")
    chips = b.get("data") or []
    check("six reason chips, each a full sentence", [c["label"] for c in chips] == ["Not readable", "Wrong document", "Expired", "Name does not match", "Page missing", "Not signed"] and all(len(c["sentence"]) > 40 for c in chips), chips)
    long_reason = ("The scan is unreadable. " * 30)[:600]
    reason = "The certificate you uploaded is for a different GSTIN from the one on your invoices. Please send the one ending 1ZV, or tell us which is right & we will change our records — “thanks”."
    t1 = time.time() - 1
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/reject", {"reason": reason})
    check("front desk sends it back", s == 200 and "wa.me/91" in (b["data"].get("whatsAppLink") or ""), (s, b))
    o = ov(C)
    top = o["needed"][0]
    check("customer list: the sent-back line is at the top, state 4, with the reason word for word", top["requiredItemId"] == IT["cab_inc"] and top["state"] == 4 and top["rejectionReason"] == reason, (top["name"], top["state"], top.get("rejectionReason")))
    check("database holds the reason word for word", one(f"SELECT RejectionReason FROM TRN_CustomerDocument WHERE CustomerDocumentId={cab_inc_doc}") == reason, "")
    check("sent back counts as outstanding (badge 8 -> stays 8: 7 not sent + 1 sent back)", C.call("GET", "/portal/documents/badge")[1]["data"] == o["outstanding"] and "Certificate of Incorporation" in o["outstandingNames"], o["outstandingNames"])
    m = wait_mails(cab[1], t1)
    check("customer emailed once about the send-back, reason in the mail, a link not an attachment",
          len(m) == 1 and "sent back" in m[0]["subject"].lower() and "different GSTIN" in m[0]["body"] and "attachment" not in m[0]["raw"].lower(), [x["subject"] for x in m])
    check("in-app notice for the send-back", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={cab[0]} AND Title LIKE 'A document was sent back%'") == "1", "")
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/reject", {"reason": reason})
    check("cannot send back twice (only an upload waiting can be checked)", s == 422, s)
    s, b = C.upload(f"/portal/documents/lines/d{cab_inc_doc}/upload", "incorporation-v2.pdf", PDF)
    check("upload again after a send-back: being checked, reason cleared", s == 200 and b["data"]["state"] == 2 and not b["data"]["rejectionReason"], (s, b.get("data", {}).get("state")))
    s, b = C.call("GET", f"/portal/documents/lines/d{cab_inc_doc}")
    check("the file sent back is kept (2 versions), visible as what you sent (12.3)", s == 200 and len(b["data"]["versions"]) == 2, b.get("data", {}).get("versions"))
    old_vid = min(v["versionId"] for v in b["data"]["versions"])
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link?versionId={old_vid}")
    check("the old version still opens for the customer", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    # two front-desk people press Accept at the same moment
    res = []
    th = [threading.Thread(target=lambda w=w: res.append(w.call("POST", f"/admin/documents/{cab_inc_doc}/accept")[0])) for w in (SA, MG)]
    [t.start() for t in th]
    [t.join() for t in th]
    check("two accepts at once: exactly one succeeds", sorted(res) == [200, 422], res)
    l = adm_line(cab[0], IT["cab_inc"])
    check("accepted: state 3, date, who accepted (short name)", l["state"] == 3 and l["acceptedUtc"] and l["acceptedByName"], l)
    events = [h["kind"] for h in adm_customer(cab[0])["history"]]
    check("history: uploaded, sent back, uploaded, accepted (one accept)", events.count("accepted") == 1 and "sent_back" in events and events.count("uploaded") >= 2, events[:8])
    s, b = admin.call("POST", f"/admin/documents/customers/{cab[0]}/lines/i{IT['cab_deed']}/not-applicable", {"reason": ""})
    check("does not apply needs a reason (422)", s == 422, s)
    s, b = SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/i{IT['cab_deed']}/not-applicable", {"reason": "Private limited company, not a partnership"})
    l = line_of(ov(C), IT["cab_deed"])
    check("does not apply: grey state 5, reason shown to the customer, counted as done", s == 200 and l["state"] == 5 and l["notApplicableReason"] == "Private limited company, not a partnership" and l["done"], l)
    s, b = C.upload(f"/portal/documents/lines/{l['key']}/upload", "deed.pdf", PDF)
    check("customer cannot upload to a line that does not apply", s == 422, s)
    s, b = SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/{l['key']}/applies-again")
    check("applies after all: back to not sent", s == 200 and line_of(ov(C), IT["cab_deed"])["state"] == 1, s)
    SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/{l['key']}/not-applicable", {"reason": "Private limited company, not a partnership"})
    na_reason = ("Not registered for GST because turnover is below the threshold for this year. " * 4)[:300]
    s, b = SA.call("POST", f"/admin/documents/customers/{desk[0]}/lines/i{IT['desk_pan']}/not-applicable", {"reason": na_reason})
    got = (line_of(ov(D), IT["desk_pan"]) or {}).get("notApplicableReason") or ""
    check("a 300-character 'does not apply' reason (the box allows 1000) is not silently cut", s == 422 or got == na_reason, f"status {s}, the customer sees {len(got)} of {len(na_reason)} characters")
    s, b = SA.upload(f"/admin/documents/customers/{cab[0]}/lines/i{IT['cab_gst']}/upload", "gst-paper.jpg", JPG, "image/jpeg")
    check("upload for them (paper at the desk): marked uploaded by Regalis", s == 200 and b["data"]["uploadedByStaff"], (s, b))
    l = line_of(ov(C), IT["cab_gst"])
    check("the customer sees 'uploaded by Regalis on their behalf'", l["uploadedByStaff"] and l["state"] == 2, l)
    gst_doc = l["documentId"]
    s, b = SA.call("POST", f"/admin/documents/{gst_doc}/reject", {"reason": long_reason})
    stored_len = one(f"SELECT LEN(RejectionReason) FROM TRN_CustomerDocument WHERE CustomerDocumentId={gst_doc}")
    check("a 600-character reason (the send-back box allows 1000) is not silently cut: refused or kept whole", s == 422 or stored_len == "600", f"status {s}, stored length {stored_len}")
    if s == 200:
        SA.upload(f"/admin/documents/customers/{cab[0]}/lines/d{gst_doc}/upload", "gst-paper.jpg", JPG, "image/jpeg")

    # ================================================================================================
    section("5. replacing an accepted document: the count never dips (12.3, 21.1 #4)")
    before = ov(C)
    done0 = before["doneCount"]
    acc_vid = adm_line(cab[0], IT["cab_inc"])["acceptedVersionId"]
    s, b = C.upload(f"/portal/documents/lines/d{cab_inc_doc}/upload", "incorporation-renamed.pdf", PDF3)
    o1 = ov(C)
    l1 = line_of(o1, IT["cab_inc"])
    check("replace an accepted copy: new one being checked", s == 200 and l1["state"] == 2, l1["state"])
    check("count does not dip after the replace upload", o1["doneCount"] == done0 and l1["done"], (done0, o1["doneCount"]))
    check("the accepted version is still the accepted one", l1["acceptedVersionId"] == acc_vid and l1["currentVersionId"] != acc_vid, (l1["acceptedVersionId"], acc_vid, l1["currentVersionId"]))
    check("badge does not go up for a replacement waiting", C.call("GET", "/portal/documents/badge")[1]["data"] == before["outstanding"], "")
    row = next(r for r in admin.call("GET", "/admin/documents/customers")[1]["data"]["rows"] if r["customerId"] == cab[0])
    check("admin list: 'given us' count unchanged, 1 to check", row["givenDone"] == done0 and row["toCheck"] >= 1, row)
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link?versionId={acc_vid}&mode=download")
    check("the accepted copy still opens while the new one is checked", s == 200 and fetch(b["data"]["url"])[1] == PDF, s)
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/reject", {"reason": "This copy is cut off at the bottom. Please send the full page."})
    o2 = ov(C)
    l2 = line_of(o2, IT["cab_inc"])
    check("sending the replacement back keeps the accepted copy and the count", s == 200 and o2["doneCount"] == done0 and l2["acceptedVersionId"] == acc_vid and l2["done"], (o2["doneCount"], l2["state"], l2["acceptedVersionId"]))
    s, b = C.upload(f"/portal/documents/lines/d{cab_inc_doc}/upload", "incorporation-final.pdf", PDF)
    new_vid = b["data"]["currentVersionId"]
    s, b = MG.call("POST", f"/admin/documents/{cab_inc_doc}/accept")
    o3 = ov(C)
    l3 = line_of(o3, IT["cab_inc"])
    check("accepting the new one: accepted version moves to it, count unchanged", s == 200 and l3["acceptedVersionId"] == new_vid and o3["doneCount"] == done0, (l3["acceptedVersionId"], new_vid, o3["doneCount"]))
    check("only one version is not superseded (16.4)", one(f"SELECT COUNT(*) FROM TRN_DocumentVersion WHERE CustomerDocumentId={cab_inc_doc} AND IsSuperseded=0") == "1"
          and int(one(f"SELECT COUNT(*) FROM TRN_DocumentVersion WHERE CustomerDocumentId={cab_inc_doc}")) == 4, "")
    check("history says it replaces the earlier file", any("replaces" in h["text"] for h in adm_customer(cab[0])["history"] if h["kind"] == "accepted"), "")

    # ================================================================================================
    section("6. sensitive lines and the front desk (14.1, 21.1 #5)")
    s, b = V.upload(f"/portal/documents/lines/i{IT['vo_aadhaar']}/upload", "aadhaar.jpg", JPG, "image/jpeg")
    aad = b["data"]["documentId"]
    s, b = SA.call("POST", f"/admin/documents/{aad}/accept")
    check("front desk cannot accept an Aadhaar (403: accept = open, 12.3)", s == 403, s)
    s, b = SA.call("POST", f"/admin/documents/{aad}/reject", {"reason": "Blurred"})
    check("front desk cannot send an Aadhaar back either (403)", s == 403, s)
    check("manager accepts the Aadhaar", MG.call("POST", f"/admin/documents/{aad}/accept")[0] == 200)
    l = adm_line(vo[0], IT["vo_aadhaar"], SA)
    check("front desk: the accepted Aadhaar row shows (state 3, accepted by), canOpen false", l and l["state"] == 3 and l["acceptedByName"] and not l["canOpen"], l)
    for mode in ("view", "download", "thumb"):
        s, b = SA.call("POST", f"/admin/documents/{aad}/link?mode={mode}")
        check(f"front desk cannot mint a {mode} link to the Aadhaar (403)", s == 403, (s, b.get("message")))
    s, b = SA.call("GET", f"/admin/documents/customers/{vo[0]}/lines/{l['key']}")
    check("front desk line detail: versions listed without a preview", s == 200 and all(not v["hasThumb"] for v in b["data"]["versions"]), b.get("data", {}).get("versions"))
    s, b = FI.call("POST", f"/admin/documents/{aad}/link")
    check("finance (DOC.VIEW only) cannot open the Aadhaar (403)", s == 403, s)
    s, b = MG.call("POST", f"/admin/documents/{aad}/link")
    check("manager opens the Aadhaar", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    s, b = FI.call("POST", f"/admin/documents/{cab_inc_doc}/link")
    check("finance opens an ordinary document (incorporation)", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/link")
    sales_link = b["data"]["url"]
    check("front desk opens an ordinary document", s == 200 and fetch(sales_link)[0] == 200, s)
    s, b = V.call("POST", f"/portal/documents/{aad}/link")
    check("the customer opens their own Aadhaar", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    s, b = V.call("GET", "/portal/documents")
    check("the customer never sees who inside Regalis opened their file (14.2)", "staff_opened" not in json.dumps(b) and f"{T} Ops Manager" not in json.dumps(b) and "Ops M" not in json.dumps(b), "")
    acc_log = one(f"SELECT COUNT(*) FROM TRN_DocumentAccessLog WHERE CustomerDocumentId={aad} AND UserId={mgr[0]}")
    check("the access log records the manager's opening (minted + viewed)", int(acc_log) >= 2, acc_log)

    # ================================================================================================
    section("7. another customer's id everywhere (14.2, 17.1, 21.1 #6)")
    vo_doc = aad
    vo_ver = int(one(f"SELECT CurrentVersionId FROM TRN_CustomerDocument WHERE CustomerDocumentId={vo_doc}"))
    cab_ver = int(one(f"SELECT CurrentVersionId FROM TRN_CustomerDocument WHERE CustomerDocumentId={cab_inc_doc}"))
    probes = [
        ("path: link to the other's document", "POST", f"/portal/documents/{vo_doc}/link", None, None),
        ("path: download link to the other's document", "POST", f"/portal/documents/{vo_doc}/link?mode=download", None, None),
        ("path: line detail by the other's document key", "GET", f"/portal/documents/lines/d{vo_doc}", None, None),
        ("query: my document, the other's version id", "POST", f"/portal/documents/{cab_inc_doc}/link?versionId={vo_ver}", None, None),
        ("path: declare on the other's line key", "POST", f"/portal/documents/lines/d{vo_doc}/declare", {"text": "hijack"}, None),
    ]
    for label, method, path, body, hdr in probes:
        s, b = C.call(method, path, body, hdr)
        check(f"cabin customer, {label}: refused (404, nothing leaked)", s in (403, 404) and "aadhaar" not in json.dumps(b).lower(), (s, str(b)[:200]))
    s, b = C.upload(f"/portal/documents/lines/d{vo_doc}/upload", "hijack.pdf", PDF)
    check("path: upload onto the other's document: refused", s in (403, 404) and one(f"SELECT COUNT(*) FROM TRN_DocumentVersion WHERE CustomerDocumentId={vo_doc}") == "1", s)
    for label, path, hdr in [("query ?customerId=", f"/portal/documents?customerId={vo[0]}", None), ("query ?userId=", f"/portal/documents?userId={vo[0]}", None),
                             ("header X-Customer-Id", "/portal/documents", {"X-Customer-Id": str(vo[0])}), ("header X-User-Id", "/portal/documents", {"X-User-Id": str(vo[0])}),
                             ("header X-Impersonate", "/portal/documents", {"X-Impersonate-User": str(vo[0])})]:
        s, b = C.call("GET", path, None, hdr)
        check(f"{label} with the other's id: still only my own list", s == 200 and b["data"]["companyName"] == f"{T} Cabin Pvt Ltd" and not b["data"]["isVirtualOffice"], (s, b.get("data", {}).get("companyName")))
    s, b = C.call("GET", f"/portal/documents/badge?customerId={vo[0]}", None, {"X-Customer-Id": str(vo[0])})
    check("badge with the other's id in query and header: my own count", b.get("data") == ov(C)["outstanding"], b)
    s, b = C.call("PUT", "/portal/documents/reminders", {"off": True, "customerId": vo[0], "userId": vo[0]})
    check("body: reminders off with the other's id switches only my own", s == 200 and one(f"SELECT COUNT(*) FROM MST_DocCustomerPref WHERE CustomerId={vo[0]} AND RemindersOff=1") == "0" and ov(C)["remindersOff"], s)
    C.call("PUT", "/portal/documents/reminders", {"off": False})
    s, b = V.call("POST", f"/portal/documents/lines/i{IT['vo_use']}/declare", {"text": "GST registration and mail handling", "customerId": cab[0]})
    check("body: a declaration with the other's id is saved to me only", s == 200 and one(f"SELECT COUNT(*) FROM TRN_CustomerDocument WHERE CustomerId={cab[0]} AND RequiredItemId={IT['vo_use']}") == "0", s)
    s, body, _ = C.raw("GET", f"/portal/documents/zip?customerId={vo[0]}")
    z = zipfile.ZipFile(io.BytesIO(body)) if s == 200 else None
    names = z.namelist() if z else []
    check("zip with the other's id: my own files only", s == 200 and names and not any("aadhaar" in n.lower() for n in names) and any("incorporation" in n.lower() for n in names), names[:10])
    check("zip: every file named by the line, both sections", all(n.startswith("What we need from you/") or n.startswith("What we have sent you/") for n in names), names[:10])
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    mine = b["data"]["url"]
    forged = tamper(mine, lambda p: p.replace(f"|c|{cab_ver}|", f"|c|{vo_ver}|"))
    check("signed link edited to the other's version id: 410 (signature)", fetch(forged)[0] == 410, link_claims(mine))
    forged2 = tamper(mine, lambda p: "|".join(p.split("|")[:3] + [str(vo[0])] + p.split("|")[4:]))
    check("signed link edited to the other's user id: 410", fetch(forged2)[0] == 410, "")
    check("customer token on admin endpoints with the other's id: 403", all(C.call("GET", p)[0] == 403 for p in [f"/admin/documents/customers/{vo[0]}", f"/admin/documents/customers/{vo[0]}/lines/d{vo_doc}"])
          and C.call("POST", f"/admin/documents/{vo_doc}/link")[0] == 403, "")
    s, b = V.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    check("VO customer cannot reach the cabin customer's document either", s in (403, 404), s)
    s, b = C.call("GET", "/portal/documents/lines/d999999999")
    s2, b2 = C.call("GET", f"/portal/documents/lines/d{vo_doc}")
    check("another customer's document and one that does not exist answer the same (no existence leak)", s == s2 == 404 and (b.get("message") or "").replace("d999999999", "X") == (b2.get("message") or "").replace(f"d{vo_doc}", "X"), (s, b.get("message"), s2, b2.get("message")))

    # ================================================================================================
    section("8. signed links (15, 21.1 #7)")
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    exp = dt.datetime.fromisoformat(b["data"]["expiresUtc"].replace("Z", "+00:00"))
    secs = (exp - dt.datetime.now(dt.timezone.utc)).total_seconds()
    check("a link lasts ten minutes (580-605 s left at minting)", 580 <= secs <= 605, secs)
    url = b["data"]["url"]
    check("tampered signature: 410 with the short page", fetch(url[:-3] + ("AAA" if not url.endswith("AAA") else "BBB"))[0] == 410)
    st, body, hd = fetch(tamper(url, lambda p: "|".join(p.split("|")[:6] + [str(int(p.split("|")[6]) + 3600)])))
    check("expiry pushed an hour later in the token: 410", st == 410 and "text/html" in (hd.get("Content-Type") or ""), st)
    check("garbage token: 410", fetch("/api/documents/file/not-a-token")[0] == 410)
    st, body, hd = fetch(url, {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1", "Cookie": ""})
    check("INFO the same link opened in a different session within 10 minutes opens (the token is the permission)", st == 200, st)
    # expiry proved by setting link.minutes to 1
    s, b = set_setting("link.minutes", "1")
    check("link.minutes can be set to 1 on Settings", s == 200, (s, b))
    s, b = C.call("POST", f"/portal/documents/{cab_inc_doc}/link")
    short = b["data"]["url"]
    exp = dt.datetime.fromisoformat(b["data"]["expiresUtc"].replace("Z", "+00:00"))
    check("with link.minutes=1 the link expires in 60 s", 50 <= (exp - dt.datetime.now(dt.timezone.utc)).total_seconds() <= 62, exp)
    check("the 1-minute link opens at once", fetch(short)[0] == 200)
    s, b = MG.call("POST", f"/admin/documents/{aad}/link")
    short_staff = b["data"]["url"]
    restore_settings()
    CHANGED_SETTINGS.clear()
    time.sleep(64)
    st, body, hd = fetch(short)
    check("after 64 s the 1-minute link is refused: 410 'That link has expired. Open the document again.'", st == 410 and b"That link has expired. Open the document again." in body, (st, body[:200]))
    check("after 64 s a staff link has expired too (410)", fetch(short_staff)[0] == 410)
    # re-checked when used: the user it was minted for loses access
    s, b = SA.call("POST", f"/admin/documents/{cab_inc_doc}/link")
    desk_link = b["data"]["url"]
    sql(f"UPDATE MST_User SET Status = 2 WHERE UserId = {sal[0]}")
    check("a link minted by a front desk user stops working when that user is deactivated (checked again when used)", fetch(desk_link)[0] == 410)
    sql(f"UPDATE MST_User SET Status = 1 WHERE UserId = {sal[0]}")
    check("and works again when the user is active", fetch(desk_link)[0] == 200)

    # ================================================================================================
    section("9. Send a document and templates (7, 10)")
    s, b = MG.call("GET", f"/admin/documents/customers/{cab[0]}/send")
    ctx = b.get("data") or {}
    check("send context: 4 templates, customer email and mobile, cabin issue lines", s == 200 and len(ctx["templates"]) >= 4 and ctx["email"] == cab[1] and len(ctx["issueLines"]) == 4, (s, len(ctx.get("templates", [])), len(ctx.get("issueLines", []))))
    s, b = MG.upload("/admin/documents/send", "x.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 0})})
    check("send with no kind: 'Pick what kind of document this is first.'", s == 422 and b.get("message") == "Pick what kind of document this is first.", (s, b.get("message")))
    s, b = MG.upload("/admin/documents/send", "x.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 9})})
    check("send with kind 9: refused", s == 422, s)
    s, b = MG.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": cab[0], "kind": 6})})
    check("send with no file / template / own document: refused", s in (400, 422), (s, b.get("message")))
    s, b = MG.upload("/admin/documents/send", "x.pdf", PDF, fields={"data": "{not json"})
    check("send with an unreadable form: 422", s == 422, s)
    s, b = MG.upload("/admin/documents/send", "x.pdf", PDF, fields={"data": json.dumps({"customerId": mgr[0], "kind": 6})})
    check("send to a staff user id: 404", s == 404, s)
    t2 = time.time() - 1
    note = "Your agreement for cabin C-204. Sign page 3 and upload it back."
    s, b = MG.upload("/admin/documents/send", "service-agreement.pdf", PDF3, fields={"data": json.dumps({"customerId": cab[0], "kind": 1, "requiredItemId": GIVE["cab_agree"], "note": note,
                                                                                                         "expectsReturn": True, "tellByEmail": True, "tellByWhatsApp": True})})
    r = b.get("data") or {}
    agree = r.get("documentId")
    check("send an agreement to sign: Sent, emailed, WhatsApp link, return line", s == 200 and r["state"] == 7 and r["emailed"] and "wa.me/919876500011" in (r.get("whatsAppLink") or "") and r.get("returnLineDocumentId"), (s, r))
    o = ov(C)
    sent_row = next((x for x in o["sent"] if x["documentId"] == agree), None)
    sign = line_of(o, IT["cab_sign"])
    check("customer: the agreement in 'what we have sent you' with the note and 'waiting for it back'", sent_row and sent_row["customerNote"] == note and sent_row["awaitingSignature"] and sent_row["pageCount"] == 3, sent_row)
    check("customer: the signed-copy line points at the agreement we sent (both halves, 7.3)", sign and sign["sentDocumentId"] == agree and sign["documentId"] == r.get("returnLineDocumentId"), sign)
    check("no extra line added to the list for the return (still 9)", o["totalCount"] == 9, o["totalCount"])
    m = wait_mails(cab[1], t2)
    check("one email 'We have sent you a document', with the note, a link and no attachment",
          len(m) == 1 and m[0]["subject"].endswith("We have sent you a document") and "Sign page 3" in m[0]["body"] and "/documents" in m[0]["body"] and "attachment" not in m[0]["raw"].lower(), [x["subject"] for x in m])
    s, b = C.call("POST", f"/portal/documents/{agree}/link")
    check("customer opens the agreement we sent", s == 200 and fetch(b["data"]["url"])[1] == PDF3, s)
    given = next(g for g in adm_customer(cab[0])["given"] if g["documentId"] == agree)
    check("admin: first opened is recorded", given["firstOpenedUtc"], given)
    s, b = C.upload(f"/portal/documents/lines/{sign['key']}/upload", "signed.pdf", PDF)
    s, b = MG.call("POST", f"/admin/documents/{b['data']['documentId']}/accept")
    sent_row = next((x for x in ov(C)["sent"] if x["documentId"] == agree), None)
    check("once the signed copy is accepted the agreement is no longer 'waiting for it back'", s == 200 and not sent_row["awaitingSignature"], sent_row)
    long_note = ("Please read clause 4 on notice periods before signing, and initial every page. " * 6)[:450]
    long_title = ("Service agreement for cabin C-204, first floor, west wing, with the annexures " * 3)[:190]
    s, b = MG.upload("/admin/documents/send", "annex.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 8, "title": long_title, "note": long_note, "tellByEmail": False})})
    row_ = next((x for x in ov(C)["sent"] if x["documentId"] == (b.get("data") or {}).get("documentId")), {})
    check("a 450-character line for the customer (the box allows 500) is not silently cut", s == 422 or (row_.get("customerNote") or "") == long_note, f"status {s}, kept {len(row_.get('customerNote') or '')} of {len(long_note)}")
    check("a 190-character title (the box allows 200) is not silently cut", s == 422 or row_.get("name") == long_title, f"status {s}, kept {len(row_.get('name') or '')} of {len(long_title)}")
    total_before = ov(C)["totalCount"]
    s, b = MG.upload("/admin/documents/send", "receipt.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 6, "expectsReturn": False, "tellByEmail": False})})
    check("theirs to keep (a receipt, no email): sent, nothing added to their list, told in the app only", s == 200 and b["data"]["state"] == 7 and not b["data"]["emailed"] and ov(C)["totalCount"] == total_before and "in the app" in b["data"]["message"], (s, b))
    s, b = MG.upload("/admin/documents/send", "pack.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 7, "keepCopy": True})})
    check("keep a copy without a category: 422", s == 422, s)
    s, b = MG.upload("/admin/documents/send", "countersigned.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 1, "title": f"{T} countersigned agreement", "keepCopy": True, "keepCopyCategoryId": 7})})
    check("keep a copy in our own documents: a register entry is made", s == 200 and one(f"SELECT COUNT(*) FROM MST_CompanyDocument WHERE Name LIKE '{T} countersigned agreement%' AND CategoryId=7") == "1", (s, b.get("message")))
    s, b = MG.call("POST", f"/admin/documents/{agree}/resend")
    check("send again: emailed and a WhatsApp link", s == 200 and "email" in b["data"]["message"] and "wa.me" in (b["data"].get("whatsAppLink") or ""), (s, b))
    s, b = SA.call("POST", f"/admin/documents/{agree}/resend")
    check("front desk cannot send again (DOC.SEND)", s == 403, s)
    noem = make_user("noemail", f"{T} No Email", 1, "CUSTOMER")
    add_pass(noem[0], "MEM-CABIN", "noem")
    sql(f"UPDATE MST_User SET Email = 'doct-noemail{RUN}@example.invalid' WHERE UserId = {noem[0]}")
    s, b = MG.upload("/admin/documents/send", "x.pdf", PDF, fields={"data": json.dumps({"customerId": noem[0], "kind": 6, "tellByEmail": True})})
    check("no email on file: the spec 18 sentence", s == 422 and (b.get("message") or "").startswith("There is no email address for this customer, so they cannot be told."), (s, b.get("message")))
    # templates
    s, b = SA.call("POST", "/admin/documents/templates/4/draft", {"customerId": cab[0]})
    check("front desk cannot make a template draft (403)", s == 403, s)
    s, b = MG.call("POST", "/admin/documents/templates/4/draft", {"customerId": cab[0]})
    draft = b.get("data") or {}
    st, pdfb, hd = fetch(draft.get("url", "/x"))
    check("address proof letter from the template: a PDF to check before sending", s == 200 and st == 200 and pdfb.startswith(b"%PDF") and "Address proof letter" in draft.get("fileName", "") and f"{T} Cabin Pvt Ltd" in draft.get("fileName", ""), (s, st, draft.get("fileName")))
    s, b = admin.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": cab[0], "kind": 5, "draftToken": draft["draftToken"]})})
    check("another user cannot send my draft (DOC_DRAFT_GONE)", s == 422 and "draft" in (b.get("message") or "").lower(), (s, b.get("message")))
    s, b = MG.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": cab[0], "kind": 5, "draftToken": "..\\..\\secret"})})
    check("a draft token that is a path is refused", s == 422, s)
    s, b = MG.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": cab[0], "kind": 5, "draftToken": draft["draftToken"], "tellByEmail": False})})
    letter = (b.get("data") or {}).get("documentId")
    check("send the checked draft: the customer has the address proof letter (a PDF)", s == 200 and b["data"]["state"] == 7, (s, b))
    s, b = C.call("POST", f"/portal/documents/{letter}/link?mode=download")
    check("customer downloads the letter: a PDF", s == 200 and fetch(b["data"]["url"])[1].startswith(b"%PDF"), s)
    s, b = MG.call("POST", "/admin/documents/templates/999/draft", {"customerId": cab[0]})
    check("draft from a template that does not exist: 404", s == 404, s)

    # ================================================================================================
    section("10. virtual office hold: automatic release, one message (11, 21.1 #8)")
    s, b = own_create(MG, 4, f"{T} Electricity bill Nov", 300)
    bill_id = b["data"]["doc"]["companyDocumentId"]
    s, b = MG.upload("/admin/documents/send", "noc.pdf", PDF, fields={"data": json.dumps({"customerId": vo[0], "kind": 2, "tellByEmail": True})})
    noc = b["data"]["documentId"]
    check("NOC before the list is complete: Held (6), not emailed", s == 200 and b["data"]["state"] == 6 and not b["data"]["emailed"], (s, b))
    s, b = MG.call("POST", "/admin/documents/templates/2/draft", {"customerId": vo[0]})
    s, b = MG.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": vo[0], "kind": 3, "draftToken": b["data"]["draftToken"]})})
    rent = b["data"]["documentId"]
    check("rent agreement from the template: Held", s == 200 and b["data"]["state"] == 6, (s, b))
    s, b = MG.upload("/admin/documents/send", None, None, fields={"data": json.dumps({"customerId": vo[0], "kind": 4, "companyDocumentId": bill_id})})
    bill = b["data"]["documentId"]
    check("electricity bill referenced from our own documents (not copied): Held", s == 200 and b["data"]["state"] == 6 and one(f"SELECT COUNT(*) FROM TRN_DocumentVersion WHERE CustomerDocumentId={bill}") == "0", (s, b))
    s, b = MG.upload("/admin/documents/send", "vo-agreement.pdf", PDF, fields={"data": json.dumps({"customerId": vo[0], "kind": 1, "requiredItemId": GIVE["vo_agree"], "tellByEmail": False})})
    check("the hold is not extended: a VO agreement goes out at once (11.2)", s == 200 and b["data"]["state"] == 7, (s, b))
    s, b = MG.upload("/admin/documents/send", "mail.pdf", PDF, fields={"data": json.dumps({"customerId": vo[0], "kind": 8, "tellByEmail": False})})
    check("mail handling instructions go out at once", s == 200 and b["data"]["state"] == 7, s)
    s, b = MG.upload("/admin/documents/send", "noc.pdf", PDF, fields={"data": json.dumps({"customerId": cab[0], "kind": 2, "tellByEmail": False})})
    check("a NOC to a cabin customer is never held", s == 200 and b["data"]["state"] == 7, s)
    o = ov(V)
    held_rows = [x for x in o["sent"] if x["state"] == 6]
    check("VO portal: exactly the three held rows, named, NOC first", len(held_rows) == 3 and {x["documentId"] for x in held_rows} == {noc, rent, bill}, [(x["name"], x["state"], x["documentId"]) for x in o["sent"]])
    for d_, nm in [(noc, "NOC"), (rent, "rent agreement"), (bill, "electricity bill")]:
        check(f"customer cannot open the held {nm} (portal link 404)", V.call("POST", f"/portal/documents/{d_}/link")[0] == 404)
    s, b = MG.call("POST", f"/admin/documents/{noc}/link")
    check("staff can open a held NOC to check it", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    s, b = MG.call("GET", f"/admin/documents/customers/{vo[0]}/send")
    check("send screen: the blue card says 3 held back and the manager may release", b["data"]["heldCount"] == 3 and b["data"]["holdActive"] and b["data"]["canRelease"], (b["data"]["heldCount"], b["data"]["canRelease"]))
    s, b = SA.call("GET", f"/admin/documents/customers")
    row = next(r for r in b["data"]["rows"] if r["customerId"] == vo[0])
    check("admin list: VO row shows the hold", row["holdActive"] and row["isVirtualOffice"], row)
    s, b = V.call("POST", f"/portal/documents/lines/i{IT['vo_use']}/declare", {"text": "ab"})
    check("declaration needs a real sentence (2 characters refused)", s == 422, s)
    V.call("POST", f"/portal/documents/lines/i{IT['vo_use']}/declare", {"text": "GST registration and mail handling"})
    # upload and accept everything except one line
    c = adm_customer(vo[0])
    todo = [l for l in c["lines"] if l["counted"] and not l["done"]]
    last = next(l for l in todo if l["requiredItemId"] == IT["vo_spec"])
    for l in todo:
        if l["requiredItemId"] == IT["vo_spec"]:
            continue
        if l["isDeclaration"]:
            d_ = l["documentId"]
        elif l["state"] == 2:
            d_ = l["documentId"]
        else:
            s, b = V.upload(f"/portal/documents/lines/{l['key']}/upload", "doc.pdf", PDF)
            d_ = b["data"]["documentId"]
        s, b = MG.call("POST", f"/admin/documents/{d_}/accept")
        if s != 200:
            check(f"accept {l['name']}", False, (s, b))
    o = ov(V)
    check("one item left: still held, 9 of 10", o["holdActive"] and o["doneCount"] == 9 and o["totalCount"] == 10 and sum(1 for x in o["sent"] if x["state"] == 6) == 3, (o["holdActive"], o["doneCount"], o["totalCount"]))
    s, b = V.upload(f"/portal/documents/lines/{last['key']}/upload", "specimen-signature.jpg", JPG, "image/jpeg")
    spec_doc = b["data"]["documentId"]
    check("uploading the last item does not release (accepted, not merely uploaded, 11.1)", ov(V)["holdActive"], "")
    n_before = int(one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={vo[0]}"))
    t3 = time.time() - 1
    s, b = SA.call("POST", f"/admin/documents/{spec_doc}/accept")
    t_acc = time.time()
    check("front desk accepts the last (ordinary) item; the reply says the held documents were released", s == 200 and "released" in b["data"]["message"], (s, b))
    o = ov(V)
    rows = {x["documentId"]: x for x in o["sent"]}
    check("all three held documents are now Sent in the portal, at once", all(rows.get(d_, {}).get("state") == 7 for d_ in (noc, rent, bill)) and time.time() - t_acc < 5, [(x["name"], x["state"]) for x in o["sent"]])
    check("list complete, hold lifted, amber card gone (outstanding 0)", o["complete"] and not o["holdActive"] and o["outstanding"] == 0, (o["complete"], o["holdActive"], o["outstanding"]))
    for d_, nm, want in [(noc, "NOC", PDF), (rent, "rent agreement", None), (bill, "electricity bill", PDF)]:
        s, b = V.call("POST", f"/portal/documents/{d_}/link?mode=download")
        body = fetch(b["data"]["url"])[1] if s == 200 else b""
        check(f"customer opens the released {nm}", s == 200 and body.startswith(b"%PDF") and (want is None or body == want), s)
    m = wait_mails(vo[1], t3, 2, 6)
    n_after = int(one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={vo[0]}"))
    check("completing the last item sends exactly one message (21.1 #8): one email", len(m) == 1, [x["subject"] for x in m])
    check("... and one in-app notice", n_after - n_before == 1, f"{n_after - n_before} notices: " + str(sql(f"SELECT Title FROM TRN_Notification WHERE UserId={vo[0]} ORDER BY NotificationId DESC")[:3]))
    check("the release message names the three documents (18)", any("no-objection certificate, rent agreement and electricity bill are now in your documents" in x["body"] for x in m), [x["subject"] for x in m])
    hist = adm_customer(vo[0])["history"]
    check("history: released automatically, 3 documents, by Regalis", any(h["kind"] == "released" and "3 held documents were released automatically" in h["text"] and h["by"] == "Regalis" for h in hist), [h["text"] for h in hist[:4]])
    # the electricity bill is one file, referenced: renewing it in our own documents changes what the customer opens
    NEWBILL = PDF.replace(b"MediaBox[0 0 200 200]", b"MediaBox[0 0 300 300]")
    s, b = MG.upload(f"/admin/documents/own/{bill_id}/renew", "bill-dec.pdf", NEWBILL, fields={"data": json.dumps({"expiresOn": (today + dt.timedelta(days=330)).isoformat()})})
    s, b = V.call("POST", f"/portal/documents/{bill}/link?mode=download")
    check("the referenced bill follows the renewal: the customer now opens December's bill (10.2)", fetch(b["data"]["url"])[1] == NEWBILL, s)
    s, b = MG.call("GET", f"/admin/documents/own/{bill_id}")
    check("own document detail: shared with 1 customer", b["data"]["sharedWithCustomers"] == 1, b["data"].get("sharedWithCustomers"))
    s, b = admin.call("POST", f"/admin/documents/own/{bill_id}/delete", {"reason": "DocT test delete of a shared bill"})
    check("a bill sent to customers cannot be deleted permanently (archive instead)", s == 422 and "Archive it instead" in (b.get("message") or ""), (s, b.get("message")))
    s, b = admin.call("POST", f"/admin/documents/own/{bill_id}/archive", {"reason": "DocT superseded by a new account"})
    s, b = V.call("POST", f"/portal/documents/{bill}/link")
    check("an archived bill a customer was sent still opens for them", s == 200 and fetch(b["data"]["url"])[0] == 200, s)
    admin.call("POST", f"/admin/documents/own/{bill_id}/restore")
    s, b = V.call("GET", "/portal/documents")
    check("the customer sees nothing of our own register besides the bill they were sent", f"{T} ladder" not in json.dumps(b), "")

    # ================================================================================================
    section("11. release early (11.2)")
    s, b = MG.upload("/admin/documents/send", "noc.pdf", PDF, fields={"data": json.dumps({"customerId": early[0], "kind": 2, "tellByEmail": False})})
    e_noc = b["data"]["documentId"]
    check("early VO: NOC held", b["data"]["state"] == 6, b)
    s, b = SA.call("POST", f"/admin/documents/customers/{early[0]}/release", {"reason": "Filing deadline"})
    check("front desk cannot release early (403)", s == 403, s)
    s, b = MG.call("POST", f"/admin/documents/customers/{early[0]}/release", {"reason": "  "})
    check("release early without a reason: 422, the sentence names the customer", s == 422 and f"Releasing the NOC before {T} Early LLP" in (b.get("message") or ""), (s, b.get("message")))
    t4 = time.time() - 1
    why = "GST filing on Monday; incorporation certificate promised by Friday."
    s, b = MG.call("POST", f"/admin/documents/customers/{early[0]}/release", {"reason": why})
    check("manager releases early", s == 200 and "Released 1" in b["data"]["message"], (s, b))
    row = sql(f"SELECT State, ReleasedEarlyBy, ReleasedEarlyReason, CASE WHEN ReleasedEarlyUtc IS NULL THEN 0 ELSE 1 END FROM TRN_CustomerDocument WHERE CustomerDocumentId={e_noc}")[0]
    check("the NOC row: Sent, released early by the manager, reason, time (all three)", row == ["7", str(mgr[0]), why, "1"], row)
    hist = adm_customer(early[0])["history"]
    check("history: 'Released early by <manager>: <reason>'", any(h["kind"] == "released_early" and why in h["text"] and f"{T} M." in h["text"] for h in hist), [h["text"] for h in hist[:3]])
    o = ov(E)
    check("customer: hold lifted although the list is not complete, NOC opens", not o["holdActive"] and not o["complete"] and E.call("POST", f"/portal/documents/{e_noc}/link")[0] == 200, (o["holdActive"], o["complete"]))
    m = wait_mails(early[1], t4)
    check("customer told once that the NOC is ready", len(m) == 1 and "no-objection certificate is ready" in m[0]["subject"].lower(), [x["subject"] for x in m])
    g = next(x for x in adm_customer(early[0])["given"] if x["documentId"] == e_noc)
    check("admin row shows released early, by whom and why", g["releasedEarlyUtc"] and g["releasedEarlyReason"] == why and g["releasedEarlyByName"], g)
    s, b = MG.call("POST", f"/admin/documents/customers/{early[0]}/release", {"reason": why})
    check("release again: nothing is held (422)", s == 422, s)
    s, b = MG.upload("/admin/documents/send", "rent.pdf", PDF, fields={"data": json.dumps({"customerId": early[0], "kind": 3, "tellByEmail": False})})
    check("after an early release the rent agreement goes straight out", b["data"]["state"] == 7, b)
    # send with a release reason (the send screen path)
    s, b = MG.upload("/admin/documents/send", "noc.pdf", PDF, fields={"data": json.dumps({"customerId": mix[0], "kind": 2, "releaseReason": "Bank account opening this week", "tellByEmail": False})})
    check("cabin+VO: sending the NOC with a release reason releases early and sends it", s == 200 and b["data"]["state"] == 7 and one(f"SELECT ReleasedEarlyReason FROM TRN_CustomerDocument WHERE CustomerDocumentId={b['data']['documentId']}") == "Bank account opening this week", (s, b))
    check("cabin+VO: the hold is lifted for good after that", not ov(M)["holdActive"], "")

    # ================================================================================================
    section("12. our own documents (8)")
    s, b = MG.call("GET", "/admin/documents/own")
    f0 = b["data"]["figures"]
    made = {}
    for key, cat, days, file in [("in", 3, 400, True), ("soon", 3, 20, True), ("late", 5, -39, True), ("never", 1, None, True), ("notheld", 3, None, False), ("late2", 3, -2, True)]:
        s, b = own_create(MG, cat, f"{T} own {key}", days, file)
        made[key] = b["data"]["doc"]["companyDocumentId"] if s == 200 else None
        check(f"own document '{key}' added", s == 200, (s, b.get("message")))
    s, b = MG.call("GET", "/admin/documents/own")
    f1 = b["data"]["figures"]
    status = {r["companyDocumentId"]: r["status"] for r in b["data"]["rows"]}
    check("statuses: In date / Expiring / Expired / Never expires / Not held", [status.get(made[k]) for k in ("in", "soon", "late", "never", "notheld")] == ["In date", "Expiring", "Expired", "Never expires", "Not held"],
          [status.get(made[k]) for k in made])
    delta = {k: f1[k] - f0[k] for k in ("heldInDate", "expiring", "expired", "neverExpires", "notHeld")}
    check("figures move by hand-worked amounts: held+in date +3 (in, soon, never), expiring +1, expired +2, never +1, not held +1",
          delta == {"heldInDate": 3, "expiring": 1, "expired": 2, "neverExpires": 1, "notHeld": 1}, delta)
    att = [r["companyDocumentId"] for r in b["data"]["attention"]]
    check("attention list: expired first, then expiring, in date order", att.index(made["late"]) < att.index(made["late2"]) < att.index(made["soon"]), [r["name"] for r in b["data"]["attention"]][:8])
    s, b = MG.upload("/admin/documents/own", None, None, fields={"data": json.dumps({"categoryId": 3, "name": " "})})
    check("own document with no name: 422", s == 422, s)
    s, b = MG.upload("/admin/documents/own", None, None, fields={"data": json.dumps({"categoryId": 3, "name": f"{T} bad offsets", "reminderOffsets": "ninety"})})
    check("reminder offsets that are not numbers: 422", s == 422, s)
    s, b = MG.upload("/admin/documents/own", None, None, fields={"data": json.dumps({"categoryId": 3, "name": f"{T} offsets", "reminderOffsets": "7, 90 ,30,30"})})
    check("offsets normalised to 90,30,7", s == 200 and b["data"]["reminderOffsets"] == "90,30,7", (s, b.get("data", {}).get("reminderOffsets")))
    s, b = MG.upload("/admin/documents/own", "x.exe", b"MZ" + b"\x00" * 100, "application/octet-stream", fields={"data": json.dumps({"categoryId": 3, "name": f"{T} exe"})})
    check("own documents refuse an .exe too (415)", s == 415, s)
    # renew: one register row for ever, versions superseded and kept
    s, b = MG.upload(f"/admin/documents/own/{made['late']}/renew", "insurance-2027.pdf", PDF3, fields={"data": json.dumps({"expiresOn": (today + dt.timedelta(days=365)).isoformat(), "docNumber": "POL-2027"})})
    d = b.get("data") or {}
    check("renew an expired policy: one row, now In date, 2 versions, the old one superseded and kept", s == 200 and d["doc"]["status"] == "In date" and len(d["versions"]) == 2 and sum(v["isSuperseded"] for v in d["versions"]) == 1, (s, d.get("doc", {}).get("status")))
    old = next(v for v in d["versions"] if v["isSuperseded"])
    s, b = MG.call("POST", f"/admin/documents/own/{made['late']}/link?versionId={old['companyVersionId']}&mode=download")
    check("the superseded file still opens (a question about last March needs last March's paper)", s == 200 and fetch(b["data"]["url"])[1] == PDF, s)
    s, b = MG.upload(f"/admin/documents/own/{made['late']}/renew", None, None, fields={"data": json.dumps({})})
    check("renew needs a file", s in (400, 422), s)
    s, b = MG.call("GET", "/admin/documents/own")
    check("register still has one row for it", sum(1 for r in b["data"]["rows"] if r["companyDocumentId"] == made["late"]) == 1, "")
    # archive / restore
    s, b = MG.call("POST", f"/admin/documents/own/{made['soon']}/archive", {"reason": ""})
    check("archive needs a reason (422)", s == 422, s)
    s, b = MG.call("POST", f"/admin/documents/own/{made['soon']}/archive", {"reason": "DocT licence surrendered"})
    check("archive: who and why kept", s == 200 and b["data"]["archiveReason"] == "DocT licence surrendered" and b["data"]["archivedByName"], (s, b.get("data", {}).get("archivedByName")))
    s, b = MG.call("GET", "/admin/documents/own")
    check("archived: out of every count and out of the list", b["data"]["figures"]["expiring"] == f1["expiring"] - 1 and all(r["companyDocumentId"] != made["soon"] for r in b["data"]["rows"]), b["data"]["figures"])
    s, b = MG.call("GET", "/admin/documents/own?archived=true")
    check("archived: still reachable with archived=true", any(r["companyDocumentId"] == made["soon"] and r["status"] == "Archived" for r in b["data"]["rows"]), "")
    s, b = MG.upload(f"/admin/documents/own/{made['soon']}/renew", "x.pdf", PDF, fields={"data": json.dumps({})})
    check("an archived document cannot be renewed until restored", s == 422, s)
    s, b = MG.call("POST", f"/admin/documents/own/{made['soon']}/restore")
    check("restore: back in the list", s == 200 and b["data"]["doc"]["archivedUtc"] is None, s)
    # permanent delete
    s, b = MG.call("POST", f"/admin/documents/own/{made['notheld']}/delete", {"reason": "DocT duplicate"})
    check("manager cannot delete permanently (403)", s == 403, s)
    s, b = admin.call("POST", f"/admin/documents/own/{made['notheld']}/delete", {"reason": ""})
    check("owner delete needs a typed reason (422)", s == 422, s)
    s, b = admin.call("POST", f"/admin/documents/own/{made['in']}/delete", {"reason": "DocT entered twice by mistake"})
    check("owner deletes permanently with a reason", s == 200, (s, b))
    check("the row and its versions are gone, the recorded event stays", one(f"SELECT COUNT(*) FROM MST_CompanyDocument WHERE CompanyDocumentId={made['in']}") == "0"
          and one(f"SELECT COUNT(*) FROM TRN_CompanyDocumentVersion WHERE CompanyDocumentId={made['in']}") == "0"
          and one(f"SELECT COUNT(*) FROM TRN_DocumentEvent WHERE CompanyDocumentId={made['in']} AND Kind='deleted' AND Text LIKE '%entered twice by mistake%'") == "1", "")
    # owner-only rows are absent for everybody else (14.1)
    s, b = MG.upload("/admin/documents/own", "payroll.pdf", PDF, fields={"data": json.dumps({"categoryId": 6, "name": f"{T} payroll register"})})
    check("manager cannot file in an owner-only category (403)", s == 403, s)
    s, b = MG.upload("/admin/documents/own", "x.pdf", PDF, fields={"data": json.dumps({"categoryId": 3, "name": f"{T} made owner-only", "visibility": 3})})
    check("manager cannot make a document owner-only (403)", s == 403, s)
    s, b = own_create(admin, 6, f"{T} payroll register", 200)
    pay = b["data"]["doc"]["companyDocumentId"]
    s, b = MG.call("GET", "/admin/documents/own")
    check("owner-only row is absent for the manager (not even its existence)", f"{T} payroll register" not in json.dumps(b) and all(c["visibility"] < 3 for c in b["data"]["categories"]), "")
    check("manager: detail and link of the owner-only row answer 404", MG.call("GET", f"/admin/documents/own/{pay}")[0] == 404 and MG.call("POST", f"/admin/documents/own/{pay}/link")[0] == 404, "")
    s, b = MG.call("GET", f"/admin/documents/customers/{cab[0]}/send")
    check("manager's send screen does not offer the owner-only document", all(o_["companyDocumentId"] != pay for o_ in b["data"]["ownDocuments"]), "")
    s, b = admin.call("GET", "/admin/documents/own")
    check("owner sees the owner-only row", any(r["companyDocumentId"] == pay for r in b["data"]["rows"]), "")
    s, b = admin.call("POST", f"/admin/documents/own/{pay}/link")
    owner_link = b["data"]["url"]
    check("owner's link to it opens", fetch(owner_link)[0] == 200)
    t5 = time.time() - 1
    s, b = MG.call("POST", "/admin/documents/own/email-list")
    m = wait_mails(mgr[1], t5)
    check("Email this list: sent to the manager, lists expired items, no owner-only row", s == 200 and len(m) == 1 and f"{T} own late2" in m[0]["body"] and "payroll register" not in m[0]["body"], (s, [x["subject"] for x in m]))
    s, b = SA.call("GET", f"/admin/documents/own/{made['never']}")
    check("front desk cannot read one company document (403)", s == 403, s)

    # ================================================================================================
    section("13. Required lists tab (9, 9.5)")
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 1, "side": 1, "name": "", "sortOrder": 50, "isActive": True})
    check("a line needs a name (422)", s == 422, s)
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 5, "side": 1, "name": f"{T} x", "sortOrder": 50, "isActive": True})
    check("membership type 5: 422", s == 422, s)
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 1, "side": 2, "name": f"{T} y", "sortOrder": 50, "isActive": True})
    check("a 'we give' line needs a kind (422)", s == 422, s)
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 1, "side": 2, "name": f"{T} welcome pack held", "kind": 7, "isHeld": True, "sortOrder": 60, "isActive": True})
    check("the hold cannot be extended to a cabin welcome pack (IsHeld forced off, 11.2)", s == 200 and b["data"]["isHeld"] is False, (s, b.get("data")))
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 4, "side": 2, "name": f"{T} VO welcome pack held", "kind": 7, "isHeld": True, "sortOrder": 61, "isActive": True})
    check("nor to a VO welcome pack (only NOC, rent agreement, utility bill)", s == 200 and b["data"]["isHeld"] is False, (s, b.get("data")))
    s, b = admin.call("POST", "/admin/documents/lists", {"membershipType": 1, "side": 1, "name": f"{T} Fire safety undertaking", "helpText": "One page, signed.", "sortOrder": 55, "isActive": True})
    new_item = b["data"]["requiredItemId"]
    check("owner adds a tenth cabin line", s == 200, (s, b))
    o = ov(C)
    check("existing cabin customer: no sudden new row in their portal, count unchanged (9.5)", line_of(o, new_item) is None and o["totalCount"] == 9, o["totalCount"])
    l = adm_line(cab[0], new_item)
    check("existing cabin customer: admin sees it as a note (added later, not counted)", l and l["addedLater"] and not l["counted"], l)
    s, b = SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/{l['key']}/not-applicable", {"reason": "x"})
    check("a line not asked yet cannot be marked does not apply", s == 422, s)
    joined = make_user("joined", f"{T} Joined Today", 1, "CUSTOMER", f"{T} New Cabin Co")
    add_pass(joined[0], "MEM-CABIN", "joined", frm="CAST(SYSUTCDATETIME() AS date)")
    J = Who(joined[1], joined[2], "customer", "joined today")
    oj = ov(J)
    check("a cabin customer who joins after the line was added (same day) is asked for it (9.5 'new customers immediately')", line_of(oj, new_item) is not None and oj["totalCount"] == 10,
          f"totalCount {oj['totalCount']}; joined today, the line was added earlier today")
    later = make_user("later", f"{T} Joins Tomorrow", 1, "CUSTOMER", f"{T} Tomorrow Co")
    add_pass(later[0], "MEM-CABIN", "later", frm="DATEADD(day,1,CAST(SYSUTCDATETIME() AS date))")
    oL = ov(Who(later[1], later[2], "customer", "joins tomorrow"))
    check("a cabin customer starting tomorrow is asked for the new line", line_of(oL, new_item) is not None and oL["totalCount"] == 10, oL["totalCount"])
    s, b = SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/{l['key']}/ask")
    o = ov(C)
    check("Ask for it: now on the existing customer's list and counted (10)", s == 200 and line_of(o, new_item) is not None and o["totalCount"] == 10, (s, o["totalCount"]))
    s, b = SA.call("POST", f"/admin/documents/customers/{cab[0]}/lines/i{IT['cab_inc']}/ask")
    check("Ask for a line already asked: 422", s == 422, s)
    s, b = admin.call("PUT", f"/admin/documents/lists/{new_item}", {"membershipType": 1, "side": 1, "name": f"{T} Fire safety undertaking", "sortOrder": 55, "isActive": False})
    check("take the line off (inactive)", s == 200 and b["data"]["isActive"] is False, s)
    check("taken off: gone from the next customer's list", line_of(oL := ov(Who(later[1], later[2], "customer", "joins tomorrow")), new_item) is None and oL["totalCount"] == 9, oL["totalCount"])
    s, b = admin.call("PUT", "/admin/documents/lists/999999", {"membershipType": 1, "side": 1, "name": "x", "isActive": True})
    check("edit a line that does not exist: 404", s == 404, s)

    # ================================================================================================
    section("14. Settings tab (15)")
    s, b = admin.call("GET", "/admin/documents/settings")
    keys = {x["key"] for x in b["data"]["settings"]}
    check("settings: every key of the kit, chips separately, 4 templates, 9 categories", {"retention.years", "link.minutes", "file.maxMb", "remind.customer.on", "company.expiringDays", "scan.mode"} <= keys
          and len(b["data"]["chips"]) == 6 and len(b["data"]["templates"]) >= 4 and len(b["data"]["categories"]) >= 9, sorted(keys))
    check("retention period on the settings screen is 7 years", next(x["value"] for x in b["data"]["settings"] if x["key"] == "retention.years") == "7", "")
    for body, what in [({"settings": [{"key": "no.such.key", "value": "1"}]}, "an unknown key"), ({"settings": [{"key": "file.maxMb", "value": "twenty"}]}, "a word for a number"),
                       ({"settings": [{"key": "chip.1", "value": "no bar here"}]}, "a chip without label|sentence")]:
        s, b = admin.call("PUT", "/admin/documents/settings", body)
        check(f"settings refuse {what} (422)", s == 422, s)
    s, b = set_setting(f"team.DocT{RUN}", "ops-docs@example.test")
    check("a new team address can be added", s == 200 and f"DocT{RUN}" in b["data"]["teams"], s)
    s, b = set_setting("file.maxMb", "1")
    s2, b2 = C.upload(f"/portal/documents/lines/i{IT['cab_span']}/upload", "two-mb.pdf", b"%PDF-1.4\n" + b"0" * (2 * MB))
    check("file.maxMb=1: a 2 MB file is refused 'limit is 1'", s == 200 and s2 == 413 and "the limit is 1" in (b2.get("message") or ""), (s, s2, b2.get("message")))
    s, b = set_setting("file.maxMb", "0")
    s2, b2 = C.upload(f"/portal/documents/lines/i{IT['cab_span']}/upload", "small.pdf", PDF)
    check("file.maxMb=0 is clamped to 1 MB, a small file still goes", s2 == 200, (s2, b2.get("message")))
    s, b = set_setting("msg.sentBack.on", "false")
    t6 = time.time() - 1
    s2, b2 = MG.call("POST", f"/admin/documents/{b2['data']['documentId']}/reject", {"reason": "The PAN card is cut off on the right. Please photograph all of it."})
    check("msg.sentBack.on=false: sent back without an email", s2 == 200 and not wait_mails(cab[1], t6, 1, 2), s2)
    restore_settings()
    CHANGED_SETTINGS.clear()
    s, b = admin.call("PUT", "/admin/documents/templates/4?kind=5", {"name": "", "title": "x", "body": "y", "isActive": True})
    check("a template needs a name, title and text (422)", s == 422, s)
    s, b = admin.call("POST", "/admin/documents/templates?kind=5", {"name": f"{T} letter", "title": "Address proof", "body": "This is to confirm that {company} operates from {address}.", "isActive": True})
    check("owner adds a template", s == 200 and b["data"]["kind"] == 5, s)
    s, b = MG.call("POST", "/admin/documents/templates?kind=5", {"name": f"{T} letter 2", "title": "x", "body": "y", "isActive": True})
    check("manager cannot add a template (403)", s == 403, s)
    s, b = admin.call("POST", "/admin/documents/categories", {"name": f"{T} category", "visibility": 4, "sortOrder": 99})
    check("category visibility 4: 422", s == 422, s)
    s, b = admin.call("POST", "/admin/documents/categories", {"name": f"{T} category", "visibility": 2, "reminderOffsets": "30, 14", "weeklyAfter": True, "sortOrder": 99})
    check("owner adds a category with its own reminder schedule", s == 200 and b["data"]["reminderOffsets"] == "30,14", (s, b.get("data")))

    # ================================================================================================
    section("15. reminders switch and the admin list (5, 13)")
    s, b = C.call("PUT", "/portal/documents/reminders", {"off": True})
    o = ov(C)
    check("customer switches reminders off: saved, the list still shows", s == 200 and o["remindersOff"] and len(o["needed"]) == o["totalCount"] >= 9, (s, len(o["needed"]), o["totalCount"]))
    C.call("PUT", "/portal/documents/reminders", {"off": False})
    check("history records it", any(h["kind"] == "reminders" for h in adm_customer(cab[0])["history"]), "")
    s, b = admin.call("GET", "/admin/documents/customers")
    rows = b["data"]["rows"]
    groups = [r["group"] for r in rows]
    check("admin list: ordered waiting on us, then on the customer, then complete (never alphabetical)", groups == sorted(groups), groups[:40])
    g0 = [r for r in rows if r["group"] == 0]
    check("within 'waiting on us', oldest upload first", [r["oldestUploadUtc"] for r in g0] == sorted(r["oldestUploadUtc"] for r in g0), [(r["name"], r["oldestUploadUtc"]) for r in g0][:6])
    mine = {r["customerId"]: r for r in rows}
    check("VO customer (complete) is in the complete group with 10 of 10", mine[vo[0]]["group"] == 2 and mine[vo[0]]["givenDone"] == mine[vo[0]]["givenTotal"] == 10, mine.get(vo[0]))
    check("row: account holder and mobile under the company", mine[cab[0]]["accountHolder"] == f"{T} Ravi Cabin" and mine[cab[0]]["mobile"], mine.get(cab[0]))
    check("a day-pass customer with nothing is not on the list", none_[0] not in mine, "")
    f = b["data"]["figures"]
    waiting_now = sum(1 for _ in sql("SELECT 1 FROM TRN_CustomerDocument WHERE Direction=1 AND State=2"))
    check("'Waiting on us' = uploads being checked across customers", f["waitingOnUs"] == waiting_now, (f, waiting_now))
    # backdate one waiting upload: it becomes 'older than three days', and the daily admin notice picks it up
    old_doc = line_of(ov(C), IT["cab_gst"])["documentId"]
    sql(f"UPDATE v SET UploadedUtc = DATEADD(day,-4,SYSUTCDATETIME()) FROM TRN_DocumentVersion v JOIN TRN_CustomerDocument d ON d.CurrentVersionId=v.VersionId WHERE d.CustomerDocumentId={old_doc}")
    f2 = admin.call("GET", "/admin/documents/customers")[1]["data"]["figures"]
    check("'Waiting on us' second line counts the one older than three days (+1)", f2["waitingOnUsOld"] == f["waitingOnUsOld"] + 1, (f["waitingOnUsOld"], f2["waitingOnUsOld"]))
    WAIT_T0 = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    # ================================================================================================
    section("16. retention (15.1): a former customer's identity papers")
    s, b = R.upload(f"/portal/documents/lines/i{IT['cab_aadhaar']}/upload", "aadhaar.jpg", JPG, "image/jpeg")
    r_sens = b["data"]["documentId"]
    s, b = R.upload(f"/portal/documents/lines/i{IT['cab_inc']}/upload", "inc.pdf", PDF)
    r_plain = b["data"]["documentId"]
    sql(f"UPDATE TRN_CustomerPass SET ValidFrom='2017-01-01', ValidTo='2018-12-31' WHERE CustomerId={ret[0]} AND PassNumber LIKE 'DOCT-%'")
    others = one(f"""SELECT COUNT(*) FROM TRN_DocumentVersion v JOIN TRN_CustomerDocument d ON d.CustomerDocumentId=v.CustomerDocumentId JOIN MST_DocRequiredItem i ON i.RequiredItemId=d.RequiredItemId
        WHERE i.IsSensitive=1 AND v.DestroyedUtc IS NULL AND d.CustomerId NOT IN (SELECT UserId FROM MST_User WHERE {TEST_USERS})""")
    RET_ARMED = others == "0"
    if RET_ARMED:
        # the job ran retention once today; drop today's marker so the next pass runs it again (it writes it back)
        sql("DELETE FROM TRN_DocumentReminder WHERE Scope=8 AND DueDate=CAST(SWITCHOFFSET(SYSUTCDATETIME(),'+05:30') AS date)")
    else:
        print(f"SKIP retention run: {others} identity files of non-test customers exist; not risking them")

    # ================================================================================================
    section("17. the timed jobs (13, 8.3): waiting for the API's own 5-minute pass")

    def rems(cid):
        return sql(f"SELECT Scope, ISNULL(CAST(OffsetDays AS varchar),'-'), CompanyVersionId, ISNULL(Recipients,'') FROM TRN_DocumentReminder WHERE CompanyDocumentId={cid}")

    end = time.time() + 400
    while time.time() < end:
        if rems(ladder["L90"]) and (not RET_ARMED or one("SELECT COUNT(*) FROM TRN_DocumentReminder WHERE Scope=8 AND DueDate=CAST(SWITCHOFFSET(SYSUTCDATETIME(),'+05:30') AS date)") != "0") \
                and one(f"SELECT COUNT(*) FROM TRN_DocumentReminder WHERE Scope=4 AND SentUtc >= '{WAIT_T0.isoformat(sep=' ')}'") != "0":
            break
        time.sleep(10)
    time.sleep(5)
    print(f"job pass seen after {int(time.time() - LADDER_T0)} s")
    exp_rung = {"L100": None, "L91": None, "L90": "90", "L45": "60", "L7": "7", "L0": "7", "LX": None, "P150": "180", "PAY20": "30", "NE": None, "ARC": None}
    for k, want in exp_rung.items():
        r = rems(ladder[k])
        got = [x[1] for x in r if x[0] == "5"]
        check(f"ladder {k}: {'one reminder at the ' + want + '-day rung' if want else 'no reminder'}", got == ([want] if want else []), (got, r))
    check("ladder: an expired document gets nothing on a Friday (weekly reminders are Monday only)", dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).weekday() == 0 or not rems(ladder["LX"]), rems(ladder["LX"]))
    L90r = rems(ladder["L90"])
    check("ladder recipients: the team, which falls back to everyone with DOC.OWN (includes the manager)", L90r and mgr[1].lower() in L90r[0][3].lower(), L90r)
    P = rems(ladder["PAY20"])
    check("owner-only document: the reminder goes to the owner only (not the manager)", P and mgr[1].lower() not in P[0][3].lower() and os.environ["REGALIS_ADMIN_EMAIL"].lower() in P[0][3].lower(), P)
    m = [x for x in mails_to(mgr[1], LADDER_T0) if f"{T} ladder L90" in x["subject"]]
    check("ladder email: 'expires in 90 days', reached the sink", len(m) == 1 and "expires in 90 days" in m[0]["subject"], [x["subject"] for x in mails_to(mgr[1], LADDER_T0)][:6])
    m0 = [x for x in mails_to(mgr[1], LADDER_T0) if f"{T} ladder L0" in x["subject"]]
    check("a document expiring today says so sensibly (not 'expires in 0 days')", m0 and "0 days" not in m0[0]["subject"], [x["subject"] for x in m0])
    n_weekly = one(f"SELECT COUNT(*) FROM TRN_DocumentReminder WHERE Scope=1 AND CustomerId IN (SELECT UserId FROM MST_User WHERE {TEST_USERS})")
    check("customer weekly reminder: none on a Friday (Monday only, 13.1)", dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).weekday() == 0 or n_weekly == "0", n_weekly)
    aw = sql(f"SELECT Note FROM TRN_DocumentReminder WHERE Scope=4 AND SentUtc >= '{WAIT_T0.isoformat(sep=' ')}'")
    an = sql(f"SELECT Title FROM TRN_AdminNotification WHERE EventCode='documents.waiting' AND CreatedUtc >= '{WAIT_T0.isoformat(sep=' ')}'")
    check("admin 'uploads waiting' notice raised for an upload older than one working day", aw and an and "Uploads waiting to be checked" in an[0][0], (aw, an))
    if RET_ARMED:
        rs = sql(f"SELECT CASE WHEN DestroyedUtc IS NULL THEN 0 ELSE 1 END FROM TRN_DocumentVersion WHERE CustomerDocumentId={r_sens}")
        rp = sql(f"SELECT CASE WHEN DestroyedUtc IS NULL THEN 0 ELSE 1 END FROM TRN_DocumentVersion WHERE CustomerDocumentId={r_plain}")
        check("retention: a former customer's Aadhaar is destroyed 7 years after they left", rs == [["1"]], rs)
        check("retention: their incorporation certificate is kept", rp == [["0"]], rp)
        check("retention: the row and the history stay, a destroyed event recorded", one(f"SELECT COUNT(*) FROM TRN_CustomerDocument WHERE CustomerDocumentId={r_sens}") == "1"
              and one(f"SELECT COUNT(*) FROM TRN_DocumentEvent WHERE CustomerId={ret[0]} AND Kind='destroyed'") == "1", "")
        s, b = admin.call("POST", f"/admin/documents/{r_sens}/link")
        check("retention: a destroyed file cannot be opened (422 DOC_DESTROYED)", s == 422, s)
        if UPLOAD_ROOT:
            vn = one(f"SELECT StoredName FROM TRN_DocumentVersion WHERE CustomerDocumentId={r_sens}")
            check("retention: the file is gone from disk", not os.path.exists(os.path.join(UPLOAD_ROOT, "documents", "customers", str(ret[0]), vn)), vn)
    # renewals restart the ladder: L7 renewed far out (nothing new), L45 renewed to 20 days (the 30 rung fires again)
    MG.upload(f"/admin/documents/own/{ladder['L7']}/renew", "r.pdf", PDF, fields={"data": json.dumps({"expiresOn": (today + dt.timedelta(days=400)).isoformat()})})
    MG.upload(f"/admin/documents/own/{ladder['L45']}/renew", "r.pdf", PDF, fields={"data": json.dumps({"expiresOn": (today + dt.timedelta(days=20)).isoformat()})})
    new45 = int(one(f"SELECT CurrentVersionId FROM MST_CompanyDocument WHERE CompanyDocumentId={ladder['L45']}"))
    end = time.time() + 400
    while time.time() < end and not any(int(x[2]) == new45 for x in rems(ladder["L45"])):
        time.sleep(10)
    r45 = rems(ladder["L45"])
    check("a renewal starts the ladder again: the new version gets its own 30-day reminder", any(int(x[2]) == new45 and x[1] == "30" for x in r45), r45)
    check("renewed far out: no new reminder for the new version, the old one is history", len(rems(ladder["L7"])) == 1, rems(ladder["L7"]))
    check("a second job pass does not repeat a rung (one per version)", len(rems(ladder["L90"])) == 1 and len(rems(ladder["P150"])) == 1, (rems(ladder["L90"]), rems(ladder["P150"])))

    # ================================================================================================
    section("18. the 11-minute link (21.1 #7, real wait)")
    if LONG_WAIT and long_link:
        left = 11 * 60 + 5 - (time.time() - long_link[0])
        if left > 0:
            print(f"waiting {int(left)} s more for the 11-minute mark")
            time.sleep(left)
        st, body, _ = fetch(long_link[1], {"User-Agent": "Mozilla/5.0 (Macintosh) Firefox/130.0"})
        check(f"a link copied {int((time.time() - long_link[0]) / 60)} minutes ago, opened in a different browser: 410 'That link has expired'", st == 410 and b"That link has expired" in body, st)
    else:
        print("SKIP the real 11-minute wait (DOC_LONG_WAIT=0)")
except Exception as ex:
    import traceback
    traceback.print_exc()
    check("the run finished without an unexpected error", False, repr(ex))
finally:
    try:
        restore_settings()
    except Exception as ex:
        print("could not restore settings:", ex)
    try:
        if "WAIT_T0" in dir() or True:
            sql("""DELETE r FROM TRN_AdminNotificationRead r JOIN TRN_AdminNotification n ON n.AdminNotificationId=r.AdminNotificationId
                   WHERE n.EventCode='documents.waiting' AND n.CreatedUtc >= DATEADD(second, -%d, SYSUTCDATETIME());
                   DELETE FROM TRN_AdminNotification WHERE EventCode='documents.waiting' AND CreatedUtc >= DATEADD(second, -%d, SYSUTCDATETIME());
                   DELETE FROM TRN_DocumentReminder WHERE Scope=4 AND SentUtc >= DATEADD(second, -%d, SYSUTCDATETIME());
                   DELETE FROM TRN_DocumentReminder WHERE Scope=7 AND SentUtc >= DATEADD(second, -%d, SYSUTCDATETIME());""" % ((int(time.time() - START) + 60,) * 4))
        purge()
    except Exception as ex:
        print("CLEANUP FAILED:", ex)

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed  ({int(time.time() - START)} s)")
for n in failed:
    print("  FAILED:", n)
sys.exit(1 if failed else 0)
