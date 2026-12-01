"""invoice-pdf-gst-details kit: API + PDF checks against the local Dev stack.

  API  http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api)
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev (read only: the expected values are worked out
       from the invoice, line, receipt and payment rows, then compared with the PDF text)

What it checks:
  - the settings Invoice.DefaultSacCode (997212) and Invoice.TermsAndConditions exist
  - no token 401, unknown invoice 404
  - for each sample invoice (picked from the data, one per kind; INVOICE_IDS adds more):
      HSN/SAC: every line prints its own code, else the setting
      terms: a quotation invoice prints the setting's terms (when set), any other invoice its own
             terms, else the setting; no "This quotation is valid" text on a quotation invoice
      payment: "Payment Mode" / "Reference" rows exactly as the live payment records give them,
               after "Paid On"; none on an unpaid invoice
      "Place Of Supply: ... | Reverse Charge: No"
      with BEFORE_DIR: every amount, percentage and amount in words equals the copy made before the kit

Reads only. Sends no mail and changes no row.
env: REGALIS_ADMIN_EMAIL, REGALIS_ADMIN_PASSWORD, PDFLIB (folder with pymupdf),
     optional BEFORE_DIR (folder with <id>-before.txt), INVOICE_IDS (comma list, added to the samples)
run: python -I deploy\\invoice-pdf-gst-details\\tests\\e2e_invoice_pdf_gst_details.py
"""
import json, os, re, subprocess, sys, urllib.request, urllib.error
from collections import Counter

sys.path.insert(0, os.environ["PDFLIB"])
import pymupdf  # noqa: E402

API = "http://127.0.0.1:81/api"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|"]
AMOUNT = re.compile(r"\(-\) [\d,]+\.\d\d|₹[\d,]+\.\d\d|[\d,]+\.\d\d|\d+(?:\.\d+)?%|Rupees [A-Z][^\n]+")
SAC = "997212"
MODE = {1: "Cash", 2: "UPI", 3: "Bank Transfer", 4: "Cheque", 5: "Card", 6: "Wallet", 7: "TDS Credit", 8: "Write-off"}
METHOD = {1: "Wallet", 2: "UPI", 3: "Credit Card", 4: "Debit Card", 5: "Net Banking", 6: "Cash", 7: "Other"}

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name, detail)


def sql(q):
    out = subprocess.run(SQL + ["-b", "-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        raise SystemExit("SQL failed: " + q[:200] + " :: " + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]


def one(q):
    r = sql(q)
    return r[0][0] if r else None


def call(path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method="POST" if body is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


def loose(text):
    """PDF text extraction drops or replaces the ti / tt / fi ligatures: compare without them."""
    return re.sub(r"[^A-Za-z0-9.,()]", "", re.sub(r"[tfil]", "", text))


def nonblank(v):
    return None if v is None or v.strip() in ("", "NULL") else v.strip()


def setting(key):
    v = sql(f"SELECT SettingValue FROM MST_AppSetting WHERE SettingKey = N'{key}'")
    return v[0][0] if v else None


def first_line(text):
    for line in (text or "").replace("\r", "").split("\n"):
        if line.strip():
            return line.strip()
    return None


def expected_payment(inv_id, paid_amount, payment_id):
    """The rules of InvoicePdfGstDetailsLoader, written out again from the brief."""
    if float(paid_amount) <= 0:
        return None, None
    receipts = sql(f"""SELECT InvoicePaymentId, ISNULL(CAST(PaymentId AS varchar(20)),''), Amount, Mode, ISNULL(Reference,''),
        IsReversed, ISNULL(CAST(ReversalOfId AS varchar(20)),''), CONVERT(varchar(30), RecordedUtc, 126)
        FROM TRN_InvoicePayment WHERE InvoiceId = {inv_id}""")
    receipt_pay_ids = {r[1] for r in receipts if r[1]}
    pid_clause = f" OR PaymentId = {payment_id}" if payment_id not in (None, "", "NULL") else ""
    payments = sql(f"""SELECT PaymentId, PaymentMethod, ISNULL(Gateway,''), ISNULL(GatewayPaymentId,''),
        ISNULL(CONVERT(varchar(30), PaidUtc, 126), '9999-12-31T23:59:59')
        FROM TRN_Payment WHERE (InvoiceId = {inv_id}{pid_clause}) AND Status = 2""")
    entries = []
    for r in receipts:
        if r[6] == "" and r[5] == "0" and float(r[2]) > 0:
            entries.append((r[7], 0, int(r[0]), MODE[int(r[3])], nonblank(r[4])))
    for p in payments:
        if p[0] in receipt_pay_ids:
            continue
        gw = p[2].strip()
        online = gw != "" and gw.lower() not in ("offline", "desk")
        entries.append((p[4], 1, int(p[0]), gw if online else METHOD[int(p[1])], nonblank(p[3]) if online else None))
    if not entries:
        return None, None
    entries.sort(key=lambda e: (e[0], e[1], e[2]))
    modes, refs = [], []
    for e in entries:
        if e[3].lower() not in [m.lower() for m in modes]:
            modes.append(e[3])
        if e[4] and e[4].lower() not in [x.lower() for x in refs]:
            refs.append(e[4])
    ref = ", ".join(refs[:3]) + (f" +{len(refs) - 3} more" if len(refs) > 3 else "") if refs else None
    return ", ".join(modes), ref


def samples():
    picks = {
        "booking paid by UPI receipt": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_InvoicePayment r ON r.InvoiceId = i.InvoiceId
            WHERE i.BookingId IS NOT NULL AND i.Status = 2 AND r.Mode = 2 AND r.IsReversed = 0 AND r.ReversalOfId IS NULL ORDER BY i.InvoiceId DESC""",
        "booking paid from wallet": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Payment p ON p.InvoiceId = i.InvoiceId
            WHERE i.BookingId IS NOT NULL AND i.Status = 2 AND p.PaymentMethod = 1 AND p.Status = 2 ORDER BY i.InvoiceId DESC""",
        "pass paid": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE CustomerPassId IS NOT NULL AND Status = 2 ORDER BY InvoiceId DESC",
        "quotation invoice paid": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE QuotationId IS NOT NULL AND Status = 2 ORDER BY InvoiceId DESC",
        "quotation invoice paid online": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Payment p ON p.InvoiceId = i.InvoiceId
            WHERE i.QuotationId IS NOT NULL AND p.Status = 2 AND p.Gateway NOT IN ('Offline','Desk') ORDER BY i.InvoiceId DESC""",
        "partially paid": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE Status = 3 ORDER BY InvoiceId DESC",
        "two payments": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Payment p ON p.InvoiceId = i.InvoiceId AND p.Status = 2
            WHERE i.PaidAmount > 0 GROUP BY i.InvoiceId HAVING COUNT(*) > 1 ORDER BY i.InvoiceId DESC""",
        "unpaid": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE Status IN (1, 6) AND PaidAmount = 0 ORDER BY InvoiceId DESC",
        "unpaid quotation invoice": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE QuotationId IS NOT NULL AND Status IN (1, 6) AND PaidAmount = 0 ORDER BY InvoiceId DESC",
        "quotation invoice with its own terms": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE QuotationId IS NOT NULL AND LEN(LTRIM(ISNULL(TermsAndConditions,''))) > 0 ORDER BY InvoiceId DESC",
        "other invoice with its own terms": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE QuotationId IS NULL AND LEN(LTRIM(ISNULL(TermsAndConditions,''))) > 0 ORDER BY InvoiceId DESC",
    }
    ids = {}
    for kind, q in picks.items():
        v = one(q)
        if v:
            ids.setdefault(int(v), kind)
        else:
            print("SKIP no invoice on Dev for:", kind)
    for x in filter(None, os.environ.get("INVOICE_IDS", "").split(",")):
        ids.setdefault(int(x), "from INVOICE_IDS")
    return ids


def main():
    sac = setting("Invoice.DefaultSacCode")
    check("setting Invoice.DefaultSacCode = 997212", sac == SAC, sac)
    default_terms = setting("Invoice.TermsAndConditions")
    check("setting Invoice.TermsAndConditions exists", default_terms is not None)
    default_terms = (default_terms or "").replace("\\n", "\n")
    if default_terms.strip():
        check("invoice terms start with clause 1", default_terms.startswith("1. Payment must be made within the due date"))

    status, raw = call("/auth/login", body={"email": os.environ["REGALIS_ADMIN_EMAIL"],
                                            "password": os.environ["REGALIS_ADMIN_PASSWORD"], "portal": "admin"})
    token = json.loads(raw)["data"]["accessToken"]
    ids = samples()
    first = next(iter(ids))
    check("no token -> 401", call(f"/invoices/{first}/pdf")[0] == 401)
    check("unknown invoice -> 404", call("/invoices/999999999/pdf", token)[0] == 404)

    for i, kind in ids.items():
        row = sql(f"""SELECT ISNULL(CAST(QuotationId AS varchar(20)),''), PaidAmount, ISNULL(CAST(PaymentId AS varchar(20)),''),
            CASE WHEN PaidUtc IS NULL THEN 0 ELSE 1 END, InvoiceNumber FROM TRN_Invoice WHERE InvoiceId = {i}""")[0]
        quotation_id, paid_amount, payment_id, has_paid_on, number = row
        own_terms = one(f"SELECT ISNULL(TermsAndConditions,'') FROM TRN_Invoice WHERE InvoiceId = {i}") or ""
        name = f"{i} {number} ({kind})"

        status, pdf = call(f"/invoices/{i}/pdf", token)
        check(f"{name}: 200 application/pdf", status == 200 and pdf[:4] == b"%PDF", status)
        doc = pymupdf.open(stream=pdf, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        flat = norm(text)

        # 1. HSN/SAC
        codes = [r[0] for r in sql(f"SELECT ISNULL(NULLIF(LTRIM(RTRIM(HsnSacCode)),''), '-') FROM TRN_InvoiceLine WHERE InvoiceId = {i}")]
        want_sac = sum(1 for c in codes if c in ("-", SAC))
        check(f"{name}: HSN/SAC {SAC} on {want_sac} of {len(codes)} lines", flat.count(SAC) == want_sac, flat.count(SAC))
        for c in codes:
            if c not in ("-", SAC):
                check(f"{name}: line keeps its own code {c}", c in flat)

        # 2. terms
        if quotation_id and default_terms.strip():
            want_terms = default_terms
        else:
            want_terms = own_terms if own_terms.strip() else default_terms
        want_first = first_line(want_terms)
        if want_first:
            after = text[text.find("Terms & Condi"):] if "Terms & Condi" in text else ""
            got_first = first_line(after.split("\n", 1)[1] if "\n" in after else "")
            check(f"{name}: terms first line {want_first[:40]!r}", got_first is not None and loose(got_first) == loose(want_first), got_first)
        if quotation_id and default_terms.strip():
            check(f"{name}: no quotation terms on a quotation invoice", "quotation is valid" not in flat.lower())

        # 3. payment mode and reference
        want_mode, want_ref = expected_payment(i, paid_amount, payment_id)
        if want_mode:
            check(f"{name}: Payment Mode {want_mode!r}", f"Payment Mode {want_mode}" in flat)
            if has_paid_on == "1":
                check(f"{name}: Payment Mode after Paid On", 0 <= flat.find("Paid On") < flat.find("Payment Mode"))
        else:
            check(f"{name}: no Payment Mode row", "Payment Mode" not in flat)
        if want_ref:
            check(f"{name}: Reference {want_ref!r}", norm(f"Reference {want_ref}").replace(" ", "") in flat.replace(" ", ""))
        else:
            check(f"{name}: no Reference row", re.search(r"(^| )Reference ", flat) is None)

        # 4. reverse charge
        check(f"{name}: Reverse Charge: No on the place of supply line",
              re.search(r"Place Of Supply: [^|]+ \| Reverse Charge: No", flat) is not None or ("Reverse Charge: No" in flat and "Place Of Supply" not in flat))

        before_dir = os.environ.get("BEFORE_DIR")
        before = os.path.join(before_dir, f"{i}-before.txt") if before_dir else None
        if before and os.path.exists(before):
            old = open(before, encoding="utf-8").read()
            check(f"{name}: amounts, GST and totals identical to before",
                  Counter(AMOUNT.findall(old)) == Counter(AMOUNT.findall(text)))

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


main()
