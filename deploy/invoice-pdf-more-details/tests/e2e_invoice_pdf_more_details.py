"""invoice-pdf-more-details kit: API + PDF checks against the local Dev stack.

  API  http://127.0.0.1:81 (D:\\Regalis\\local-dev\\api)
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev (the expected values are worked out from the
       invoice, line, booking, pass, quotation, customer and location rows, then compared with the PDF)

What it checks:
  - settings: Company.BankAccountType = Current and the four bank settings; the RR Nagar location has
    the confirmed address; location "Regalis WorkSpace" still has no street address
  - no token 401, unknown invoice 404
  - for each sample invoice (picked from the data, one per kind; INVOICE_IDS adds more):
      State line under Bill To: from the invoice GSTIN, else the profile GSTIN, else the profile state;
                 no line when none resolves
      unit under each quantity (booking: Month / Hour; pass: Day / Week / Month / Year; quotation line:
                 its own Unit, else Nos, nothing for a header line; anything else: Nos), singular for 1
      no "Period:" line when the quotation line has no dates
      bank details, one item per line ("Current Account No: ..."), left of the totals and above Terms &
                 Conditions; no full-width strip; with BEFORE_DIR: no more pages than before, signatures on
                 page 1 when the invoice was one page before
      Ship To address = the centre's own address in the header's format, "India" at most once
      with BEFORE_DIR: every amount, percentage and amount in words equals the copy made before the kit
  - period: stores a start and end date on one quotation line for a moment (both were empty), checks
    "Period: 01 Dec 2026 to 31 Dec 2026" under the item, then empties them again (always, in finally).
    Set PERIOD_CHECK=0 to skip this step.

Sends no mail. The only write is the period step above, which puts the row back.
env: REGALIS_ADMIN_EMAIL, REGALIS_ADMIN_PASSWORD, PDFLIB (folder with pymupdf),
     optional BEFORE_DIR (folder with <id>-before.txt), INVOICE_IDS (comma list), PERIOD_CHECK
run: python -I deploy\\invoice-pdf-more-details\\tests\\e2e_invoice_pdf_more_details.py
"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
from collections import Counter

sys.path.insert(0, os.environ["PDFLIB"])
import pymupdf  # noqa: E402

API = "http://127.0.0.1:81/api"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-h", "-1", "-W", "-s", "|"]
AMOUNT = re.compile(r"\(-\) [\d,]+\.\d\d|₹[\d,]+\.\d\d|[\d,]+\.\d\d|\d+(?:\.\d+)?%|Rupees [A-Z][^\n]+")
GSTIN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
STATES = {"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
          "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
          "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura",
          "17": "Meghalaya", "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha",
          "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
          "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
          "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
          "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
          "97": "Other Territory"}
PASS_UNIT = {"1": "Day", "2": "Month", "3": "Week", "4": "Year"}
RR = ("1164, II Floor, Jawaharlal Nehru Road", "BEML Layout 3rd Stage, Rajarajeshwari Nagar", "Bengaluru", "Karnataka", "560098")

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


def nb(v):
    return None if v is None or v.strip() in ("", "NULL") else v.strip()


def setting(key):
    v = sql(f"SELECT SettingValue FROM MST_AppSetting WHERE SettingKey = N'{key}'")
    return nb(v[0][0]) if v else None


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


def login():
    for _ in range(6):
        status, raw = call("/auth/login", body={"email": os.environ["REGALIS_ADMIN_EMAIL"],
                                                "password": os.environ["REGALIS_ADMIN_PASSWORD"], "portal": "admin"})
        if status == 200:
            return json.loads(raw)["data"]["accessToken"]
        time.sleep(10)
    raise SystemExit("login failed: %s" % status)


def norm(text):
    return re.sub(r"\s+", " ", text).strip()


def join(sep, *parts):
    return sep.join(p.strip() for p in parts if nb(p))


def plural(word, qty):
    return word if float(qty) == 1.0 else word + "s"


def state_of_gstin(g):
    g = (nb(g) or "").upper()
    if GSTIN.match(g) and g[:2] in STATES:
        return f"{STATES[g[:2]]} ({g[:2]})"
    return None


def state_of_name(s):
    s = nb(s)
    if not s:
        return None
    for code, name in STATES.items():
        if name.lower() == s.lower() or code == s:
            return f"{name} ({code})"
    return None


def expected_units(inv):
    """The unit under each quantity, in line order (None = nothing printed)."""
    lines = sql(f"SELECT LineNumber, Quantity, Description FROM TRN_InvoiceLine WHERE InvoiceId = {inv['id']} ORDER BY LineNumber")
    out = []
    if inv["quotation"]:
        q = {r[0]: r for r in sql(f"SELECT LineNumber, LineType, ISNULL(Unit,''), LEFT(Description, 50) FROM TRN_QuotationLine WHERE QuotationId = {inv['quotation']}")}
        for n, qty, desc in lines:
            ql = q.get(n)
            if ql and not desc.strip().startswith(ql[3].strip()):
                ql = None
            if ql and ql[1] == "3":
                out.append(None)
            else:
                out.append(nb(ql[2]) if ql and nb(ql[2]) else "Nos")
        return out
    if inv["booking"]:
        months = one(f"SELECT ISNULL(CAST(BillingMonths AS varchar(5)),'') FROM TRN_Booking WHERE BookingId = {inv['booking']}")
        return [plural("Month" if nb(months) else "Hour", qty) for _, qty, _ in lines]
    if inv["pass"]:
        pt = one(f"SELECT PassType FROM TRN_CustomerPass WHERE CustomerPassId = {inv['pass']}")
        return [plural(PASS_UNIT[pt], qty) if pt in PASS_UNIT else "Nos" for _, qty, _ in lines]
    return ["Nos" for _ in lines]


def printed_units(doc):
    """Small grey words in the Qty column of the item table, page by page, top to bottom."""
    found = []
    for page in doc:
        words = page.get_text("words")
        hsn = [w for w in words if w[4] == "HSN/SAC"]
        rate = [w for w in words if w[4] == "Rate"]
        if not hsn or not rate:
            continue
        x_lo, x_hi, y_top = hsn[0][2], rate[0][0], hsn[0][3]
        spans = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for s in line["spans"]:
                    x0, y0, x1, _ = s["bbox"]
                    if s["size"] < 8 and y0 > y_top and x0 >= x_lo and x1 <= x_hi + 30 and re.match(r"^[A-Za-z]", s["text"].strip() or "0"):
                        spans.append((y0, s["text"].strip()))
        found += [t for _, t in sorted(spans)]
    return found


def sample_ids():
    picks = {
        "hourly booking": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Booking b ON b.BookingId = i.BookingId
            WHERE b.BillingMonths IS NULL ORDER BY i.InvoiceId DESC""",
        "hourly booking, quantity 1": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Booking b ON b.BookingId = i.BookingId
            JOIN TRN_InvoiceLine l ON l.InvoiceId = i.InvoiceId WHERE b.BillingMonths IS NULL AND l.Quantity = 1 ORDER BY i.InvoiceId DESC""",
        "monthly booking, 1 month": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Booking b ON b.BookingId = i.BookingId
            WHERE b.BillingMonths = 1 ORDER BY i.InvoiceId DESC""",
        "monthly booking, several months": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_Booking b ON b.BookingId = i.BookingId
            WHERE b.BillingMonths > 1 ORDER BY i.InvoiceId DESC""",
        "day pass": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_CustomerPass p ON p.CustomerPassId = i.CustomerPassId
            WHERE p.PassType = 1 ORDER BY i.InvoiceId DESC""",
        "virtual office pass": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_CustomerPass p ON p.CustomerPassId = i.CustomerPassId
            JOIN MST_PassPlan pp ON pp.PassPlanId = p.PassPlanId WHERE pp.PlanName LIKE 'Virtual Office%' ORDER BY i.InvoiceId DESC""",
        "quotation invoice with a term": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_QuotationLine l ON l.QuotationId = i.QuotationId
            WHERE l.DurationValue IS NOT NULL ORDER BY i.InvoiceId DESC""",
        "quotation invoice with a header line": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN TRN_QuotationLine l ON l.QuotationId = i.QuotationId
            WHERE l.LineType = 3 ORDER BY i.InvoiceId DESC""",
        "other invoice (no booking, pass or quotation)": """SELECT TOP 1 InvoiceId FROM TRN_Invoice
            WHERE BookingId IS NULL AND CustomerPassId IS NULL AND QuotationId IS NULL
              AND NOT EXISTS (SELECT 1 FROM TRN_CustomerPass p WHERE p.InvoiceId = TRN_Invoice.InvoiceId) ORDER BY InvoiceId DESC""",
        "GSTIN on the invoice": "SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE LEN(ISNULL(CustomerGstin,'')) > 0 ORDER BY InvoiceId DESC",
        "GSTIN on the profile only": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN MST_User u ON u.UserId = i.CustomerId
            WHERE LEN(ISNULL(i.CustomerGstin,'')) = 0 AND LEN(ISNULL(u.Gstin,'')) > 0 ORDER BY i.InvoiceId DESC""",
        "profile state only": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN MST_User u ON u.UserId = i.CustomerId
            WHERE LEN(ISNULL(i.CustomerGstin,'')) = 0 AND LEN(ISNULL(u.Gstin,'')) = 0 AND LEN(ISNULL(u.State,'')) > 0 ORDER BY i.InvoiceId DESC""",
        "profile state outside Karnataka": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN MST_User u ON u.UserId = i.CustomerId
            WHERE LEN(ISNULL(i.CustomerGstin,'')) = 0 AND LEN(ISNULL(u.Gstin,'')) = 0 AND u.State <> 'Karnataka' ORDER BY i.InvoiceId DESC""",
        "no GSTIN and no state": """SELECT TOP 1 i.InvoiceId FROM TRN_Invoice i JOIN MST_User u ON u.UserId = i.CustomerId
            WHERE LEN(ISNULL(i.CustomerGstin,'')) = 0 AND LEN(ISNULL(u.Gstin,'')) = 0 AND LEN(ISNULL(u.State,'')) = 0 ORDER BY i.InvoiceId DESC""",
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


def invoice_row(i):
    r = sql(f"""SELECT i.InvoiceNumber, ISNULL(CAST(i.QuotationId AS varchar(20)),''), ISNULL(CAST(i.BookingId AS varchar(20)),''),
        ISNULL(CAST(ISNULL(i.CustomerPassId, (SELECT TOP 1 p.CustomerPassId FROM TRN_CustomerPass p WHERE p.InvoiceId = i.InvoiceId)) AS varchar(20)),''),
        ISNULL(i.CustomerGstin,''), ISNULL(u.Gstin,''), ISNULL(u.State,''), i.LocationId
        FROM TRN_Invoice i LEFT JOIN MST_User u ON u.UserId = i.CustomerId WHERE i.InvoiceId = {i}""")[0]
    return {"id": i, "number": r[0], "quotation": nb(r[1]), "booking": nb(r[2]), "pass": nb(r[3]),
            "gstin": r[4], "profile_gstin": r[5], "state": r[6], "location": r[7]}


def expected_ship_to(inv, company_address):
    loc = inv["location"]
    if inv["booking"]:
        loc = one(f"SELECT LocationId FROM TRN_Booking WHERE BookingId = {inv['booking']}") or loc
    elif inv["pass"]:
        loc = one(f"SELECT LocationId FROM TRN_CustomerPass WHERE CustomerPassId = {inv['pass']}") or loc
    r = sql(f"SELECT ISNULL(AddressLine1,''), ISNULL(AddressLine2,''), ISNULL(City,''), ISNULL(State,''), ISNULL(PostalCode,'') FROM MST_Location WHERE LocationId = {loc}")[0]
    if nb(r[0]):
        country = "India" if state_of_name(r[3]) else ""
        return join(", ", r[0], r[1], r[2], join(" ", r[3], r[4]), country)
    return company_address


def pdf_text(token, i):
    status, pdf = call(f"/invoices/{i}/pdf", token)
    doc = pymupdf.open(stream=pdf, filetype="pdf") if status == 200 and pdf[:4] == b"%PDF" else None
    return status, doc, ("\n".join(p.get_text() for p in doc) if doc else "")


def main():
    acct_type = setting("Company.BankAccountType")
    check("setting Company.BankAccountType = Current", acct_type == "Current", acct_type)
    bank = {k: setting("Company." + k) for k in ("BankAccountName", "BankAccountNumber", "BankIfsc", "BankBranch")}
    check("bank settings as confirmed", bank == {"BankAccountName": "Regalis Workspace", "BankAccountNumber": "059963200001877",
                                                 "BankIfsc": "YESB0000599", "BankBranch": "Yes Bank"}, bank)
    rr = sql("SELECT AddressLine1, AddressLine2, City, State, PostalCode FROM MST_Location WHERE LocationName = N'RR Nagar'")
    check("RR Nagar has the confirmed address", len(rr) == 1 and tuple(rr[0]) == RR, rr)
    hq = one("SELECT ISNULL(AddressLine1,'(none)') FROM MST_Location WHERE LocationName = N'Regalis WorkSpace'")
    check("location 'Regalis WorkSpace' untouched (no street address)", hq == "(none)", hq)
    company_address = setting("Company.Address")

    token = login()
    ids = sample_ids()
    first = next(iter(ids))
    check("no token -> 401", call(f"/invoices/{first}/pdf")[0] == 401)
    check("unknown invoice -> 404", call("/invoices/999999999/pdf", token)[0] == 404)

    for i, kind in ids.items():
        inv = invoice_row(i)
        name = f"{i} {inv['number']} ({kind})"
        status, doc, text = pdf_text(token, i)
        check(f"{name}: 200 application/pdf", doc is not None, status)
        if doc is None:
            continue
        flat = norm(text)

        # 3. State line under Bill To
        want_state = state_of_gstin(inv["gstin"]) or state_of_gstin(inv["profile_gstin"]) or state_of_name(inv["state"])
        bill_to = flat[flat.find("Bill To"):flat.find("Ship To")]
        if want_state:
            check(f"{name}: Bill To 'State: {want_state}'", f"State: {want_state}" in bill_to, bill_to[:200])
        else:
            check(f"{name}: no State line (nothing resolves)", "State:" not in bill_to, bill_to[:200])

        # 4a. units under the quantities
        want_units = [u for u in expected_units(inv) if u]
        got_units = printed_units(doc)
        check(f"{name}: units {want_units}", got_units == want_units, got_units)

        # 4b. no period without stored dates
        if inv["quotation"]:
            dated = one(f"SELECT COUNT(*) FROM TRN_QuotationLine WHERE QuotationId = {inv['quotation']} AND StartUtc IS NOT NULL AND EndUtc IS NOT NULL")
            if dated == "0":
                check(f"{name}: no Period line (no dates stored)", "Period:" not in flat)
        else:
            check(f"{name}: no Period line (not a quotation invoice)", "Period:" not in flat)

        # 1. bank details: one item per line, in the left column beside the totals
        block = (f"BANK DETAILS\n{bank['BankAccountName']}\nCurrent Account No: {bank['BankAccountNumber']}\n"
                 f"IFSC Code: {bank['BankIfsc']}\nBranch: {bank['BankBranch']}")
        check(f"{name}: bank details, one item per line, 'Current Account No'", block in text)
        check(f"{name}: no full-width bank strip ('|' separators)", "BANK DETAILS |" not in flat and "Account No: " + bank["BankAccountNumber"] + " |" not in flat)
        placed = False
        for page in doc:
            bd, sub, terms = page.search_for("BANK DETAILS"), page.search_for("Sub Total"), page.search_for("Terms & Cond")
            words = page.search_for("Total In Words")
            if bd and sub:
                b, s = bd[0], sub[0]
                placed = (b.x1 < s.x0 and b.y0 >= s.y0 - 1 and (not words or b.y0 < words[0].y1)
                          and (not terms or b.y1 < terms[0].y0))
        check(f"{name}: bank details left of the totals, above Terms & Conditions", placed)
        before_dir = os.environ.get("BEFORE_DIR")
        before = os.path.join(before_dir, f"{i}-before.txt") if before_dir else None
        if before and os.path.exists(before):
            pages_before = open(before, encoding="utf-8").read().count("--- page ")
            check(f"{name}: no more pages than before the kit ({pages_before} -> {len(doc)})", len(doc) <= pages_before)
            if pages_before == 1:
                check(f"{name}: signatures on page 1", "Authorized Signature" in doc[0].get_text())

        # 2. Ship To address
        ship = flat[flat.find("Ship To"):]
        ship = ship[:ship.find("Place Of Supply")] if "Place Of Supply" in ship else ship[:600]
        want_ship = expected_ship_to(inv, company_address)
        check(f"{name}: Ship To address {want_ship[:50]!r}...", norm(want_ship) in ship, ship[:250])
        check(f"{name}: 'India' at most once in Ship To", ship.count("India") <= 1, ship.count("India"))

        before_dir = os.environ.get("BEFORE_DIR")
        before = os.path.join(before_dir, f"{i}-before.txt") if before_dir else None
        if before and os.path.exists(before):
            old = open(before, encoding="utf-8").read()
            check(f"{name}: amounts, GST and totals identical to before",
                  Counter(AMOUNT.findall(old)) == Counter(AMOUNT.findall(text)))

    # 4b. period, with dates stored for a moment on one quotation line that has none
    if os.environ.get("PERIOD_CHECK", "1") != "0":
        row = sql("""SELECT TOP 1 i.InvoiceId, l.QuotationLineId FROM TRN_Invoice i
            JOIN TRN_QuotationLine l ON l.QuotationId = i.QuotationId
            JOIN TRN_InvoiceLine il ON il.InvoiceId = i.InvoiceId AND il.LineNumber = l.LineNumber
            WHERE l.LineType <> 3 AND l.StartUtc IS NULL AND l.EndUtc IS NULL ORDER BY i.InvoiceId DESC""")
        if not row:
            print("SKIP no quotation invoice line for the period check")
        else:
            inv_id, line_id = row[0]
            try:
                sql(f"UPDATE TRN_QuotationLine SET StartUtc = '2026-11-30T18:30:00', EndUtc = '2026-12-30T18:30:00' WHERE QuotationLineId = {line_id} AND StartUtc IS NULL AND EndUtc IS NULL")
                _, doc, text = pdf_text(token, inv_id)
                check(f"{inv_id}: 'Period: 01 Dec 2026 to 31 Dec 2026' under the item", "Period: 01 Dec 2026 to 31 Dec 2026" in norm(text))
                check(f"{inv_id}: period line comes before the totals", 0 <= norm(text).find("Period:") < norm(text).find("Sub Total"))
            finally:
                sql(f"UPDATE TRN_QuotationLine SET StartUtc = NULL, EndUtc = NULL WHERE QuotationLineId = {line_id} AND StartUtc = '2026-11-30T18:30:00' AND EndUtc = '2026-12-30T18:30:00'")
            check(f"{inv_id}: quotation line dates emptied again",
                  one(f"SELECT COUNT(*) FROM TRN_QuotationLine WHERE QuotationLineId = {line_id} AND StartUtc IS NULL AND EndUtc IS NULL") == "1")

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


main()
