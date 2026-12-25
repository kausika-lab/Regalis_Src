"""Smoke test of the Documents kit's main loop (24 Dec 2026), against the LOCAL Dev stack only.

  API  REGALIS_API (default http://127.0.0.1:81/api) with the documents kit DLLs
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev, migration 20261224120000_Documents applied
  Mail the API must send to a local SMTP sink on 127.0.0.1:2525; DOC_MAIL_DIR is the folder the sink writes .eml to.

Creates a virtual office customer doc-e2e-c*@example.test (a VO pass inserted by SQL), a second customer, and a
Sales user (front desk). Walks: list -> upload -> sent back with a reason -> upload again -> accepted; a restricted
line the front desk cannot open or accept; a refused file type; a held NOC that the customer cannot open; signed links
(own file opens, another customer's does not, a tampered token is refused); finishing the list releases the NOC
automatically and tells the customer; our own documents: add, renew, archive. Everything the run created is removed
at the end (rows deleted, files deleted, users soft-deleted).

Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, DOC_MAIL_DIR.  usage: python -I smoke_documents.py
"""
import glob, json, os, random, subprocess, sys, time, urllib.error, urllib.request, uuid

API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
ROOT = API[:-4] if API.endswith("/api") else API
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|"]
MAIL = os.environ["DOC_MAIL_DIR"]
RUN = str(random.randint(10000, 99999))
results = []
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {str(detail)[:400]}" if detail and not ok else ""), flush=True)


def sql(q):
    out = subprocess.run(SQL + ["-b", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


def _req(method, url, token=None, data=None, ctype="application/json"):
    req = urllib.request.Request(url, data=data, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    req.add_header("User-Agent", "documents-smoke")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def call(method, path, token=None, body=None):
    s, b, _ = _req(method, API + path, token, json.dumps(body).encode() if body is not None else (b"{}" if method in ("POST", "PUT") else None))
    try:
        return s, json.loads(b) if b else {}
    except ValueError:
        return s, {"raw": b[:200]}


def upload(path, token, name, content, fields=None, ctype="application/pdf"):
    bnd = uuid.uuid4().hex
    parts = []
    for k, v in (fields or {}).items():
        parts.append(f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    if content is not None:
        parts.append(f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    s, b, _ = _req("POST", API + path, token, b"".join(parts), f"multipart/form-data; boundary={bnd}")
    try:
        return s, json.loads(b) if b else {}
    except ValueError:
        return s, {"raw": b[:200]}


def login(email_, password, portal="admin"):
    for _ in range(6):
        s, b = call("POST", "/auth/login", body={"email": email_, "password": password, "portal": portal})
        if s == 200:
            return b["data"]["accessToken"]
        if s == 429:
            time.sleep(20)
            continue
        raise SystemExit(f"login {email_} failed: {s} {b}")
    raise SystemExit("login rate limited")


def mails_to(addr, since):
    out = []
    for f in sorted(glob.glob(os.path.join(MAIL, "*.eml"))):
        if os.path.getmtime(f) < since:
            continue
        raw = open(f, "rb").read()
        if addr.lower().encode() in raw.split(b"\r\n", 1)[0].lower():
            out.append(raw.decode("utf-8", "replace"))
    return out


TEST_USERS = "Email LIKE 'doc-e2e-%@example.test'"


def purge():
    rows = sql(f"SELECT UserId FROM MST_User WHERE {TEST_USERS}")
    company_files = [r[0] for r in sql("SELECT v.StoredName FROM TRN_CompanyDocumentVersion v JOIN MST_CompanyDocument c ON c.CompanyDocumentId = v.CompanyDocumentId WHERE c.Name LIKE 'DocE2E%'")]
    sql(f"""DECLARE @u TABLE (id bigint); INSERT INTO @u SELECT UserId FROM MST_User WHERE {TEST_USERS};
        DECLARE @d TABLE (id bigint); INSERT INTO @d SELECT CustomerDocumentId FROM TRN_CustomerDocument WHERE CustomerId IN (SELECT id FROM @u);
        DECLARE @c TABLE (id bigint); INSERT INTO @c SELECT CompanyDocumentId FROM MST_CompanyDocument WHERE Name LIKE 'DocE2E%';
        DELETE FROM TRN_DocumentAccessLog WHERE CustomerDocumentId IN (SELECT id FROM @d) OR CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_DocumentEvent WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_DocumentReminder WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c);
        UPDATE TRN_CustomerDocument SET CurrentVersionId = NULL, AcceptedVersionId = NULL, ReturnForDocumentId = NULL, CompanyDocumentId = NULL WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_DocumentVersion WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_CustomerDocument WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM MST_DocCustomerPref WHERE CustomerId IN (SELECT id FROM @u);
        UPDATE MST_CompanyDocument SET CurrentVersionId = NULL WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_CompanyDocumentVersion WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM MST_CompanyDocument WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_Notification WHERE UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_CustomerPass WHERE CustomerId IN (SELECT id FROM @u) AND PassNumber LIKE 'DOCE2E-%';
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")
    # files: the API's upload root (side-by-side copy or local-dev\api)
    root = os.environ.get("DOC_UPLOAD_ROOT")
    if root:
        import shutil
        for cid in {r[0] for r in rows}:
            shutil.rmtree(os.path.join(root, "documents", "customers", cid), ignore_errors=True)
        for f in company_files:
            try:
                os.remove(os.path.join(root, "documents", "company", f))
            except OSError:
                pass


purge()
admin = login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])


def make_user(tag, name, utype, role_code, company=None):
    pw = "DocE2e#" + RUN + "x"
    role = one(f"SELECT RoleId FROM MST_Role WHERE RoleCode='{role_code}'")
    em = f"doc-e2e-{tag}{RUN}@example.test"
    s, b = call("POST", "/users", admin, {"fullName": name, "email": em, "mobileNumber": f"+9177{RUN}{random.randint(100, 999)}", "password": pw, "userType": utype,
                                          "roleIds": [int(role)], "companyName": company, "defaultLocationId": 2})
    if s not in (200, 201):
        raise SystemExit(f"create user {tag}: {s} {b}")
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', City='Bengaluru', State='Karnataka', Country='India', PostalCode='560098' WHERE UserId={uid}")
    return uid, em, pw


try:
    c1, c1_email, c1_pw = make_user("c1", "DocE2E Meera Owner", 1, "CUSTOMER", "DocE2E Labs Pvt Ltd")
    c2, c2_email, c2_pw = make_user("c2", "DocE2E Other", 1, "CUSTOMER")
    sa, sa_email, sa_pw = make_user("sales", "DocE2E Front Desk", 3, "SALES")
    plan = one("SELECT TOP 1 PassPlanId FROM MST_PassPlan WHERE PlanCode LIKE 'MEM-VIRTUAL%' ORDER BY PassPlanId")
    sql(f"""INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount, Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)
        VALUES ('DOCE2E-{RUN}', {c1}, {plan}, 2, 2, SYSUTCDATETIME(), DATEADD(day,-3,CAST(SYSUTCDATETIME() AS date)), DATEADD(month,1,CAST(SYSUTCDATETIME() AS date)), 0, 0, 0, 0, 1, SYSUTCDATETIME(), 1, 0, 0, 0)""")
    cust = login(c1_email, c1_pw, "customer")
    other = login(c2_email, c2_pw, "customer")
    desk = login(sa_email, sa_pw)
    t0 = time.time() - 2

    # ---- permissions and menus ----------------------------------------------------------------
    s, b = call("GET", "/menus/my", admin)
    check("admin sidebar has Documents (ADM_DOCUMENTS)", "ADM_DOCUMENTS" in json.dumps(b), s)
    s, b = call("GET", "/menus/my", cust)
    check("customer sidebar has Documents (/documents)", "CUST_DOCUMENTS" in json.dumps(b), s)
    check("customer cannot open the admin list (403)", call("GET", "/admin/documents/customers", cust)[0] == 403)
    check("front desk sees the admin list", call("GET", "/admin/documents/customers", desk)[0] == 200)
    check("front desk cannot send (403, DOC.SEND)", upload("/admin/documents/send", desk, "x.pdf", PDF, {"data": json.dumps({"customerId": c1, "kind": 6})})[0] == 403)
    check("front desk cannot open our own documents (403)", call("GET", "/admin/documents/own", desk)[0] == 403)

    # ---- the customer's list -------------------------------------------------------------------
    s, b = call("GET", "/portal/documents", cust)
    o = b.get("data") or {}
    needed = o.get("needed") or []
    check("VO customer: list shown, held back, nothing done", s == 200 and o.get("isVirtualOffice") and o.get("holdActive") and o.get("doneCount") == 0 and o.get("totalCount", 0) >= 9, (s, {k: o.get(k) for k in ("isVirtualOffice", "holdActive", "doneCount", "totalCount")}))
    check("VO customer: three held placeholders in what we have sent", sum(1 for x in o.get("sent") or [] if x.get("isHeldLine")) >= 3, o.get("sent"))
    s, b = call("GET", "/portal/documents/badge", cust)
    check("badge = outstanding count", s == 200 and b.get("data") == o.get("outstanding"), (b, o.get("outstanding")))
    s, b = call("GET", "/portal/documents", other)
    check("customer without a membership: no list", s == 200 and not b["data"]["hasList"] and not b["data"]["needed"], b)

    plain = [l for l in needed if not l["isSensitive"] and not l["isDeclaration"] and l["counted"]]
    sens = [l for l in needed if l["isSensitive"] and l["counted"]]
    line = plain[0]

    # ---- a held NOC sent before the list is complete ------------------------------------------
    s, b = upload("/admin/documents/send", admin, "noc.pdf", PDF, {"data": json.dumps({"customerId": c1, "kind": 2, "tellByEmail": True, "expectsReturn": False})})
    noc = (b.get("data") or {}).get("documentId")
    check("send NOC before the list is complete: held (state 6)", s == 200 and (b.get("data") or {}).get("state") == 6, (s, b))
    check("customer cannot open a held NOC", noc and call("POST", f"/portal/documents/{noc}/link", cust)[0] in (403, 404, 422))

    # ---- refused file --------------------------------------------------------------------------
    s, b = upload(f"/portal/documents/lines/{line['key']}/upload", cust, "virus.exe", b"MZ\x90\x00" + b"\x00" * 200, ctype="application/octet-stream")
    check("an .exe is refused with 415 and a sentence", s == 415 and b.get("message"), (s, b))

    # ---- upload, send back, upload again, accept -------------------------------------------------
    s, b = upload(f"/portal/documents/lines/{line['key']}/upload", cust, "incorporation.pdf", PDF)
    doc = (b.get("data") or {}).get("documentId")
    check("customer upload: being checked", s == 200 and (b.get("data") or {}).get("state") == 2, (s, b))
    s, b = call("POST", f"/admin/documents/{doc}/reject", desk, {"reason": ""})
    check("send back needs a reason", s in (400, 422), (s, b))
    reason = "The certificate is for a different company. Please send the one for DocE2E Labs Pvt Ltd."
    s, b = call("POST", f"/admin/documents/{doc}/reject", desk, {"reason": reason})
    check("front desk sends it back", s == 200, (s, b))
    s, b = call("GET", "/portal/documents", cust)
    same = lambda x, y: x["requiredItemId"] == y["requiredItemId"] if y["requiredItemId"] else x["key"] == y["key"]
    l2 = next(x for x in b["data"]["needed"] if same(x, line))
    check("customer sees the reason word for word", l2["state"] == 4 and l2["rejectionReason"] == reason, l2)
    time.sleep(2)
    check("customer was emailed about the send-back (link, no attachment)", any("sent back" in m.lower() and "Content-Disposition: attachment" not in m for m in mails_to(c1_email, t0)), len(mails_to(c1_email, t0)))
    s, b = upload(f"/portal/documents/lines/{line['key']}/upload", cust, "incorporation-2.pdf", PDF)
    check("upload again", s == 200 and b["data"]["state"] == 2, (s, b))
    s, b = call("POST", f"/admin/documents/{doc}/accept", desk)
    check("front desk accepts", s == 200, (s, b))
    s, b = call("GET", f"/admin/documents/customers/{c1}", admin)
    l3 = next(x for x in b["data"]["lines"] if same(x, line))
    check("accepted, with who accepted it", l3["state"] == 3 and l3["acceptedByName"], l3)
    check("history records the sent back and the accept", sum(1 for h in b["data"]["history"] if h["kind"] in ("sent_back", "accepted", "rejected")) >= 2, [h["kind"] for h in b["data"]["history"]][:10])

    # ---- signed links ----------------------------------------------------------------------------
    s, b = call("POST", f"/portal/documents/{doc}/link", cust)
    url = (b.get("data") or {}).get("url", "")
    s2, body, hdr = _req("GET", ROOT + url, None, None, None)
    check("customer's own file opens through the signed link", s == 200 and s2 == 200 and body.startswith(b"%PDF"), (s, s2))
    check("signed link is not cached", "no-store" in (hdr.get("Cache-Control") or ""), hdr.get("Cache-Control"))
    check("another customer cannot mint a link to it", call("POST", f"/portal/documents/{doc}/link", other)[0] in (403, 404))
    bad = (url or "/api/documents/file/x")[:-3] + ("AAA" if not url.endswith("AAA") else "BBB")
    check("a tampered link is refused (410)", _req("GET", ROOT + bad, None, None, None)[0] == 410)

    # ---- restricted line: the front desk cannot open or accept -----------------------------------
    if sens:
        s, b = upload(f"/portal/documents/lines/{sens[0]['key']}/upload", cust, "pan.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 300 + b"\xff\xd9", ctype="image/jpeg")
        sdoc = (b.get("data") or {}).get("documentId")
        check("restricted upload accepted for checking", s == 200, (s, b))
        check("front desk cannot open a restricted file (403)", call("POST", f"/admin/documents/{sdoc}/link", desk)[0] == 403)
        check("front desk cannot accept a restricted file (403)", call("POST", f"/admin/documents/{sdoc}/accept", desk)[0] == 403)
        s, b = call("GET", f"/admin/documents/customers/{c1}", desk)
        check("front desk still sees the restricted row, without Open", any(same(x, sens[0]) and not x["canOpen"] for x in b["data"]["lines"]), "")
        check("admin accepts the restricted file", call("POST", f"/admin/documents/{sdoc}/accept", admin)[0] == 200)

    # ---- finish the list: the NOC is released automatically --------------------------------------
    s, b = call("GET", f"/admin/documents/customers/{c1}", admin)
    rest = sorted([x for x in b["data"]["lines"] if x["counted"] and not x["done"]], key=lambda x: not x["isDeclaration"])  # the last one is a file
    for x in rest[:-1]:
        if x["isDeclaration"]:
            s1, _ = call("POST", f"/portal/documents/lines/{x['key']}/declare", cust, {"text": "Registered office of DocE2E Labs Pvt Ltd for GST."})
            d1 = next(y for y in call("GET", f"/admin/documents/customers/{c1}", admin)[1]["data"]["lines"] if same(y, x))["documentId"]
            call("POST", f"/admin/documents/{d1}/accept", admin)
        else:
            call("POST", f"/admin/documents/customers/{c1}/lines/{x['key']}/not-applicable", admin, {"reason": "Not needed for a private limited company."})
    s, b = call("GET", "/portal/documents", cust)
    check("one item left: still held", b["data"]["holdActive"] and b["data"]["doneCount"] == b["data"]["totalCount"] - 1, {k: b["data"][k] for k in ("holdActive", "doneCount", "totalCount")})
    last = rest[-1]
    t1 = time.time() - 1
    s, b = upload(f"/admin/documents/customers/{c1}/lines/{last['key']}/upload", admin, "last.pdf", PDF)
    check("desk uploads the last item on their behalf", s == 200 and b["data"]["uploadedByStaff"], (s, b))
    call("POST", f"/admin/documents/{b['data']['documentId']}/accept", admin)
    s, b = call("GET", "/portal/documents", cust)
    o = b["data"]
    n = next((x for x in o["sent"] if x.get("documentId") == noc), None)
    check("last item accepted: list complete, hold lifted", o["complete"] and not o["holdActive"], {k: o[k] for k in ("complete", "holdActive", "doneCount", "totalCount")})
    check("the NOC is released (Sent) and opens for the customer", n and n["state"] == 7 and call("POST", f"/portal/documents/{noc}/link", cust)[0] == 200, n)
    time.sleep(2)
    msgs = mails_to(c1_email, t1)
    check("customer told: NOC ready, and documents complete", any("no-objection certificate is ready" in m.lower() for m in msgs) and any("documents are complete" in m.lower() for m in msgs), len(msgs))
    check("badge is 0", call("GET", "/portal/documents/badge", cust)[1].get("data") == 0)

    # ---- our own documents -----------------------------------------------------------------------
    cat = one("SELECT TOP 1 CategoryId FROM MST_CompanyDocCategory WHERE Visibility < 3 AND NeverExpires = 0 ORDER BY SortOrder")
    import datetime as dt
    exp = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    s, b = upload("/admin/documents/own", admin, "fire-noc.pdf", PDF, {"data": json.dumps({"categoryId": int(cat), "name": "DocE2E Fire NOC", "expiresOn": exp, "docNumber": "F-1"})})
    oid = ((b.get("data") or {}).get("doc") or {}).get("companyDocumentId")
    check("own document added, expiring", s == 200 and b["data"]["doc"]["status"] == "Expiring", (s, b))
    s, b = call("GET", "/admin/documents/own", admin)
    check("register lists it under attention", any(r["companyDocumentId"] == oid for r in b["data"]["attention"]), "")
    s, b = upload(f"/admin/documents/own/{oid}/renew", admin, "fire-noc-2027.pdf", PDF, {"data": json.dumps({"expiresOn": (dt.date.today() + dt.timedelta(days=400)).isoformat(), "docNumber": "F-2"})})
    check("renew: new version, old superseded, in date", s == 200 and b["data"]["doc"]["status"] == "In date" and sum(1 for v in b["data"]["versions"] if v["isSuperseded"]) == 1, (s, b))
    s, b = call("POST", f"/admin/documents/own/{oid}/link", admin)
    check("own document opens through a signed link", s == 200 and _req("GET", ROOT + b["data"]["url"], None, None, None)[0] == 200, (s, b))
    check("front desk cannot mint a link to it", call("POST", f"/admin/documents/own/{oid}/link", desk)[0] == 403)
    s, b = call("POST", f"/admin/documents/own/{oid}/archive", admin, {"reason": "DocE2E test"})
    check("archive", s == 200 and b["data"]["doc"]["archivedUtc"], (s, b))
finally:
    purge()

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
