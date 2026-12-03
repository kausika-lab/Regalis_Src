"""Shared helpers for the purchase-workflow tests (LOCAL Dev stack only: API :81, website :8080, Dev DB on
localhost\\SQLEXPRESS2025). Mail must go to the local SMTP sink (127.0.0.1:2525) - the tests refuse to run the
email check otherwise.

Env:
  REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD   an admin sign-in (required)
  SMTP_SINK_DIR                                  the folder the SMTP sink writes .eml files to (required for the
                                                 PO email check)
  PDFLIB                                         a folder with pypdf (optional: without it a PDF is checked by its
                                                 header and trailer only)

Test data is made per run and named with RUN: a supplier "ABC Technologies PW<run>", a bank account PW<run>,
purchase orders, bills, payments and one expense, plus a temporary Finance user pw-approver-<run>@example.test
(the bill approver: a bill above Bill.ApprovalLimit cannot be approved by the person who entered it). The
password of that user is random, never printed or written anywhere, and hashed the way the API's PasswordHasher
does. cleanup() reverses the live payments, cancels the bills and POs and soft-deletes everything it made.
"""
import base64, glob, hashlib, json, os, random, secrets, subprocess, sys, time, urllib.error, urllib.request

API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b"]
RUN = str(random.randint(10000, 99999))
sys.stdout.reconfigure(encoding="utf-8")

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  -> " + str(detail)[:500]), flush=True)
    return bool(ok)


def summary(label):
    passed = sum(results)
    print(f"\n{label}: {passed}/{len(results)} passed", flush=True)
    return 0 if passed == len(results) else 1


def sql(q):
    out = subprocess.run(SQL + ["-h", "-1", "-W", "-s", "|", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


TOKENS = {}


def raw(method, path, token=None, body=None, timeout=120, accept=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if accept:
        req.add_header("Accept", accept)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type", "")


def login(email, password, portal="admin"):
    for _ in range(8):
        s, b, _ = raw("POST", "/auth/login", None, {"email": email, "password": password, "portal": portal})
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
        s, b, _ = raw(method, path, token, body)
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
        return s, {"_raw": b[:300]}


def data(resp):
    return (resp[1] or {}).get("data")


def err_code(resp):
    errs = (resp[1] or {}).get("errors") or []
    return errs[0].get("code") if errs else None


def message(resp):
    return (resp[1] or {}).get("message") or ""


def pdf_ok(blob):
    """A real PDF: header, trailer, and (with pypdf) at least one page with text."""
    if not blob.startswith(b"%PDF-") or b"%%EOF" not in blob[-1024:]:
        return False, "not a PDF"
    lib = os.environ.get("PDFLIB")
    if lib:
        sys.path.insert(0, lib)
        try:
            import io
            from pypdf import PdfReader
            r = PdfReader(io.BytesIO(blob))
            text = "".join(p.extract_text() or "" for p in r.pages)
            return len(r.pages) >= 1 and len(text) > 20, text
        except Exception as ex:  # noqa: BLE001
            return False, f"pypdf: {ex}"
    return True, ""


def get_pdf(path, token):
    s, b, ct = raw("GET", path, token, accept="application/pdf")
    ok, text = pdf_ok(b) if s == 200 else (False, f"HTTP {s} {b[:200]!r}")
    return s, ct, ok, text


# ------------------------------------------------------------------ users
def _hash(password):
    salt = secrets.token_bytes(16)
    sub = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 210000, 32)
    return f"v1.210000.{base64.b64encode(salt).decode()}.{base64.b64encode(sub).decode()}"


def create_user(tag, role="FINANCE"):
    """Creates pw-<tag>-<run>@example.test with the given role; returns (userId, email, password)."""
    email = f"pw-{tag}-{RUN}@example.test"
    password = "Pw#" + secrets.token_urlsafe(18)
    mobile = "9" + "".join(random.choice("0123456789") for _ in range(9))
    uid = one(
        "INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status,"
        " FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, WelcomeShown, DefaultLocationId)"
        f" OUTPUT inserted.UserId VALUES (2, N'PW test {tag} {RUN}', N'{email}', N'{mobile}', N'{_hash(password)}', 1, 0, 1,"
        " 0, 0, SYSUTCDATETIME(), 1, 0, 1, (SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted = 0 ORDER BY LocationId))")
    sql(f"INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT {uid}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = '{role}'")
    return int(uid), email, password


def remove_user(uid):
    sql(f"UPDATE MST_User SET IsDeleted = 1, IsActive = 0, DeletedDate = SYSUTCDATETIME() WHERE UserId = {int(uid)}")


# ------------------------------------------------------------------ test data
LOCATION_ID = None


def location_id():
    global LOCATION_ID
    if LOCATION_ID is None:
        LOCATION_ID = int(one("SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted = 0 ORDER BY IsDefault DESC, LocationId"))
    return LOCATION_ID


def gstin():
    # 29 + PAN-shaped + entity + Z + check: matches the supplier validator's pattern. Fictional.
    letters = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(4))
    return f"29A{letters}{RUN[:4]}A1Z{random.choice('0123456789')}"


def create_supplier(token, tag=""):
    body = {"supplierCode": f"PW{RUN}{tag}", "supplierName": f"ABC Technologies PW{RUN}{tag}", "contactPerson": "Test Contact",
            "email": f"abc-{RUN}{tag.lower()}@example.test", "mobileNumber": "9000000000", "gstin": gstin(), "addressLine": "1 Test Street",
            "city": "Bengaluru", "state": "Karnataka", "pincode": "560001", "paymentTerms": "Net 15", "locationId": None, "notes": "purchase-workflow test"}
    r = call("POST", "/suppliers", token, body)
    if r[0] not in (200, 201):
        raise SystemExit(f"create supplier: {r}")
    return data(r)


def create_bank_account(token):
    body = {"accountCode": f"PW{RUN}", "bankName": "Test Bank PW", "accountName": f"Regalis test {RUN}", "accountNumberMasked": "XXXX" + RUN[:4],
            "ifsc": "TEST0" + RUN + "0", "branch": None, "accountType": "Current", "openingBalance": 0, "openingBalanceAsOn": None,
            "locationId": None, "notes": "purchase-workflow test"}
    r = call("POST", "/bank/accounts", token, body)
    if r[0] not in (200, 201):
        raise SystemExit(f"create bank account: {r}")
    d = data(r)
    return d["bankAccountId"] if isinstance(d, dict) else int(one(f"SELECT BankAccountId FROM MST_BankAccount WHERE AccountCode = 'PW{RUN}'"))


def po_body(supplier_id, lines, remarks="purchase-workflow test"):
    import datetime
    deliver = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
    return {"poDate": None, "supplierId": supplier_id, "locationId": location_id(), "expectedDeliveryDate": deliver, "remarks": remarks,
            "lines": [{"inventoryItemId": None, "itemName": n, "hsnSacCode": hsn, "unit": "Nos", "quantity": q, "rate": r,
                       "discountAmount": 0, "taxPercent": g, "remarks": None, "accountCategory": "IT & electronics"} for (n, hsn, q, r, g) in lines],
            "referenceNumber": f"PW-{RUN}", "shipmentPreference": None, "isReverseCharge": False, "deliveryAddress": None,
            "discountType": None, "discountValue": None, "tdsCode": None, "adjustmentLabel": None, "adjustmentAmount": None, "termsAndConditions": None}


# The worked example: a PO for exactly Rs 50,000 (taxable 42,372.88 + 18% GST 7,627.12).
PO_50K = [("Wireless router (test)", "8517", 4, 5000.00, 18), ("Network switch 24-port (test)", "8517", 2, 11186.44, 18)]


def create_approved_po(token, supplier_id, lines, approve_token=None):
    r = call("POST", "/purchase-orders", token, po_body(supplier_id, lines))
    if r[0] not in (200, 201):
        raise SystemExit(f"create PO: {r}")
    po = data(r)
    pid = po["purchaseOrderId"]
    s = call("POST", f"/purchase-orders/{pid}/submit", token)
    if s[0] != 200:
        raise SystemExit(f"submit PO: {s}")
    a = call("POST", f"/purchase-orders/{pid}/approve", approve_token or token, {"comment": None})
    if a[0] != 200:
        raise SystemExit(f"approve PO: {a}")
    return data(a)


def bill_body(supplier_id, po_id, bill_no, lines, submit=True, bill_date=None, due_days=15):
    import datetime
    d = bill_date or datetime.date.today().isoformat()
    due = (datetime.date.fromisoformat(d) + datetime.timedelta(days=due_days)).isoformat()
    return {"supplierId": supplier_id, "purchaseOrderId": po_id, "supplierBillNo": bill_no, "billDate": d, "paymentTermsDays": due_days,
            "dueDate": due, "locationId": None, "tdsSection": None, "notes": "purchase-workflow test", "lines": lines,
            "submit": submit, "acknowledgeNoGstin": True}


def payment_body(supplier_id, bank_id, bill_id, amount, reference, key=None, note="purchase-workflow test"):
    import datetime
    return {"idempotencyKey": key, "supplierId": supplier_id, "paidOn": datetime.date.today().isoformat(), "bankAccountId": bank_id,
            "fromPettyCash": False, "mode": 1, "reference": reference, "note": note, "amount": amount, "advanceToAdjust": 0,
            "allocations": [{"purchaseBillId": bill_id, "amount": amount, "tdsAmount": 0}]}


def sink_files():
    d = os.environ.get("SMTP_SINK_DIR")
    return set(glob.glob(os.path.join(d, "*.eml"))) if d else None


def cleanup(token, supplier_ids, bank_ids, expense_ids, user_ids, log=print):
    """Reverse live payments, cancel bills and POs, soft-delete what the run made. Best effort, reported."""
    for sid in supplier_ids:
        for (vid,) in sql(f"SELECT VendorPaymentId FROM TRN_VendorPayment WHERE SupplierId = {sid} AND IsReversed = 0"):
            r = call("POST", f"/vendor-payments/{vid}/reverse", token, {"reason": "purchase-workflow test clean-up"})
            log(f"clean-up: reverse payment {vid}: {r[0]}")
        for (bid,) in sql(f"SELECT PurchaseBillId FROM TRN_PurchaseBill WHERE SupplierId = {sid} AND Status <> 8"):
            r = call("POST", f"/purchase-bills/{bid}/cancel", token, {"comment": "purchase-workflow test clean-up"})
            log(f"clean-up: cancel bill {bid}: {r[0]}")
        for (pid,) in sql(f"SELECT PurchaseOrderId FROM TRN_PurchaseOrder WHERE SupplierId = {sid} AND Status <> 5"):
            r = call("POST", f"/purchase-orders/{pid}/cancel", token, {"reason": "purchase-workflow test clean-up"})
            log(f"clean-up: cancel PO {pid}: {r[0]}")
        sql(f"UPDATE TRN_PurchaseBill SET IsDeleted = 1, DeletedDate = SYSUTCDATETIME() WHERE SupplierId = {sid}")
        sql(f"UPDATE TRN_VendorPayment SET IsDeleted = 1, DeletedDate = SYSUTCDATETIME() WHERE SupplierId = {sid}")
        sql(f"UPDATE TRN_PurchaseOrder SET IsDeleted = 1, DeletedDate = SYSUTCDATETIME() WHERE SupplierId = {sid}")
        sql(f"UPDATE MST_Supplier SET IsDeleted = 1, IsActive = 0, DeletedDate = SYSUTCDATETIME() WHERE SupplierId = {sid}")
    for b in bank_ids:
        sql(f"UPDATE MST_BankAccount SET IsDeleted = 1, IsActive = 0, DeletedDate = SYSUTCDATETIME() WHERE BankAccountId = {b}")
    for x in expense_ids:
        call("DELETE", f"/expenses/{x}", token)
        sql(f"UPDATE TRN_ExpenseDetail SET IsDeleted = 1, DeletedDate = SYSUTCDATETIME() WHERE ExpenseId = {x}")
    for u in user_ids:
        remove_user(u)
