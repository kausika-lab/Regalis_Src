"""invoice-edit kit (16 Dec 2026): end-to-end API checks. LOCAL Dev only.
API: INVOICE_API (default http://127.0.0.1:83/api, the kit's test API) on RegalisWorkSpace_Dev with
db/migrations/20261216160000_InvoicePlaceOfSupply.sql applied.

  A  options + customer defaults
  B  new person -> customer account created once (audit row); same email again reuses it; staff email
     refused; unknown email without mobile refused
  C  manual invoice for an existing customer: number REG/INV/..., figures recomputed here independently
     (line discount, discount on total, CGST/SGST split, round off), lines, Due status, in-app notice,
     INVOICE_CREATED_MANUAL audit row, PDF
  D  inter-state (place 27): IGST only, column stored, PDF made
  E  validation: no lines, negative qty, discount > line, due before date, zero total, bad state, bad TDS
  F  edit a manual invoice: number kept, lines replaced, totals, INVOICE_EDITED audit with old/new; no notice
  G  quotation invoice (own quotation, approved): round trip without change keeps every figure; edit
     changes them; the quotation gets an event; customer cannot be switched
  H  lock: after a recorded payment GET edit says not editable and PUT is refused, even after the payment
     is reversed; cancelled invoice locked; a booking invoice is locked
  I  preview = what is saved
Leaves its invoices on Dev (cancelled where nothing was paid). Env: REGALIS_ADMIN_EMAIL / _PASSWORD."""
import datetime as dt, json, os, random, subprocess, sys, time, urllib.error, urllib.request
from decimal import Decimal as D, ROUND_HALF_UP
sys.stdout.reconfigure(encoding="utf-8")

API = os.environ.get("INVOICE_API", "http://127.0.0.1:83/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))
TAG = f"QA-IE {RUN}"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.datetime.now(IST).date()
ADMIN = (os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD"))
if not all(ADMIN): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:700]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
TOK = {}
def call(method, path, body=None, raw=False, tok=None):
    for k in range(12):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", "Bearer " + (tok or TOK["t"]))
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                data = r.read()
                return r.status, (data if raw else json.loads(data or b"{}"))
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(5 + 3 * k); continue
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {}
    raise SystemExit("rate limited")
def login():
    for k in range(8):
        req = urllib.request.Request(API + "/auth/login", data=json.dumps({"email": ADMIN[0], "password": ADMIN[1], "portal": "admin"}).encode(), method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())["data"]["accessToken"]
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(10 + 5 * k); continue
            raise
    raise SystemExit("login rate limited")
def msg(b): return " ".join([b.get("message") or ""] + [e.get("message", "") for e in (b.get("errors") or [])])
q2 = lambda x: D(str(x)).quantize(D("0.01"), ROUND_HALF_UP)

def expected(lines, header_discount=D(0), intra=True, tds_pct=D(0), adjustment=D(0)):
    """Independent re-computation of the rules (quotation maths)."""
    amounts = []
    for l in lines:
        gross = q2(D(str(l["quantity"])) * D(str(l.get("period") or 1)) * D(str(l["unitPrice"])))
        amounts.append((q2(gross - D(str(l.get("discountAmount") or 0))), D(str(l["taxPercent"]))))
    sub = q2(sum(a for a, _ in amounts))
    shared = D(0); taxable = cg = sg = ig = D(0)
    for i, (a, t) in enumerate(amounts):
        share = header_discount - shared if i == len(amounts) - 1 else (q2(header_discount * a / sub) if sub else D(0))
        shared += share
        lt = q2(a - share); tax = q2(lt * t / 100)
        taxable += lt
        if intra:
            c = q2(tax / 2); cg += c; sg += tax - c
        else: ig += tax
    tds = q2(taxable * tds_pct / 100)
    raw = taxable + cg + sg + ig - tds + adjustment
    total = q2(raw.quantize(D("1"), ROUND_HALF_UP))
    return {"subTotal": sub, "taxableAmount": taxable, "cgstAmount": cg, "sgstAmount": sg, "igstAmount": ig, "tdsAmount": tds, "totalAmount": total,
            "roundOffAmount": total - raw}
def same_money(a, b): return q2(a) == q2(b)

TOK["t"] = login()
created = []

# ── A options ──
s, b = call("GET", "/invoices/edit-options"); o = b.get("data") or {}
check("A1 options: states, home state, TDS, defaults", s == 200 and len(o.get("states", [])) >= 36 and o.get("homeStateCode") == "29"
      and o.get("dueDays", 0) > 0 and o.get("defaultGstPercent") == 18 and len(o.get("locations", [])) > 0, (s, {k: o.get(k) for k in ("homeStateCode", "dueDays", "defaultGstPercent", "defaultSacCode")}))
TDS = o.get("tdsOptions") or []

# ── B new person ──
email = f"qa-ie-{RUN}@example.test"; mobile = "+9188" + RUN + str(random.randint(100, 999))
base_line = {"description": f"{TAG} Hot desk day pass", "hsnSacCode": "997212", "quantity": 2, "unitPrice": 750, "taxPercent": 18}
body = {"customerName": f"QA IE {RUN}", "customerEmail": email, "customerMobile": mobile, "customerCompanyName": "QA IE Co",
        "customerGstin": "29abcde1234f1z5", "billingAddress": "1 Test Street, Bengaluru", "lines": [base_line]}
s, b = call("POST", "/invoices/manual", body)
inv_new = (b.get("data") or {})
check("B1 new person: invoice created", s == 201 and inv_new.get("invoiceNumber", "").startswith("REG/INV/"), (s, msg(b)))
if s == 201: created.append(inv_new["invoiceId"])
cust = sql(f"SELECT u.UserId, u.UserType, u.Gstin, u.Address, (SELECT COUNT(*) FROM MAP_UserRole ur JOIN MST_Role r ON r.RoleId=ur.RoleId WHERE ur.UserId=u.UserId AND r.RoleCode='CUSTOMER') FROM MST_User u WHERE u.Email='{email}'")
check("B2 one customer account with the CUSTOMER role, GSTIN + address from the form", len(cust) == 1 and cust[0][1] == "1" and cust[0][2] == "29ABCDE1234F1Z5" and cust[0][3].startswith("1 Test Street") and cust[0][4] == "1", cust)
CID = int(cust[0][0]) if cust else None
check("B3 invoice billed to that account", inv_new.get("customerId") == CID, inv_new.get("customerId"))
check("B4 INVOICE_CUSTOMER_CREATED audit row", one(f"SELECT COUNT(*) FROM TRN_AuditLog WHERE Action='INVOICE_CUSTOMER_CREATED' AND EntityId='{CID}'") == "1")
s, b = call("POST", "/invoices/manual", dict(body, customerName="Another Name"))
if s == 201: created.append(b["data"]["invoiceId"])
check("B5 same email again reuses the account (no second user)", s == 201 and b["data"]["customerId"] == CID and one(f"SELECT COUNT(*) FROM MST_User WHERE Email='{email}'") == "1", (s, msg(b)))
staff_email = one("SELECT TOP 1 Email FROM MST_User WHERE UserType<>1 AND IsDeleted=0")
s, b = call("POST", "/invoices/manual", dict(body, customerEmail=staff_email))
check("B6 a staff email is refused", s in (400, 409, 422) and "staff" in msg(b).lower(), (s, msg(b)))
s, b = call("POST", "/invoices/manual", dict(body, customerEmail=f"qa-ie-x-{RUN}@example.test", customerMobile=None))
check("B7 unknown email without mobile asks for the mobile", s == 400 and "mobile" in msg(b).lower(), (s, msg(b)))

# ── C manual invoice, existing customer ──
s, b = call("GET", f"/invoices/customer-defaults/{CID}")
check("A2 customer defaults from the profile", s == 200 and b["data"]["email"] == email and b["data"]["gstin"] == "29ABCDE1234F1Z5", (s, b.get("data")))
lines = [{"description": f"{TAG} Private cabin", "hsnSacCode": "997212", "quantity": 1, "unitPrice": 12345.67, "period": 3, "discountAmount": 1000, "taxPercent": 18},
         {"description": f"{TAG} Printing", "hsnSacCode": None, "quantity": 7, "unitPrice": 33.33, "taxPercent": 12},
         {"description": f"{TAG} Section heading", "quantity": 0, "unitPrice": 0}]
body = {"customerId": CID, "invoiceDate": TODAY.isoformat(), "dueDate": (TODAY + dt.timedelta(days=10)).isoformat(), "discountAmount": 500,
        "adjustmentLabel": "Courier", "adjustmentAmount": 40, "notes": f"{TAG} manual", "lines": lines}
s, pv = call("POST", "/invoices/edit-preview", body)
s, b = call("POST", "/invoices/manual", body)
inv = b.get("data") or {}
check("C1 created 201, number REG/INV/, Due (status 1), paid 0", s == 201 and inv.get("invoiceNumber", "").startswith("REG/INV/") and inv.get("status") == 1 and inv.get("paidAmount") == 0, (s, msg(b)))
IID = inv.get("invoiceId"); created.append(IID)
exp = expected([lines[0], lines[1]], D(500), True, D(0), D(40))
check("C2 figures match an independent calculation", all(same_money(inv[k], exp[k]) for k in ("subTotal", "taxableAmount", "cgstAmount", "sgstAmount", "igstAmount", "totalAmount")),
      {k: (inv.get(k), str(exp[k])) for k in ("subTotal", "taxableAmount", "cgstAmount", "sgstAmount", "totalAmount")})
check("C3 preview gave the same total", s == 201 and same_money(pv["data"]["totalAmount"], inv["totalAmount"]), (pv.get("data") or {}).get("totalAmount"))
dbl = sql(f"SELECT LineNumber, Description, Quantity, UnitPrice, LineAmount, TaxPercent FROM TRN_InvoiceLine WHERE InvoiceId={IID} ORDER BY LineNumber")
check("C4 3 lines; discount text on line 1; amount = 1 x 3 x 12345.67 - 1000; heading has no amount",
      len(dbl) == 3 and dbl[0][1].endswith("(less discount Rs 1,000.00)") and D(dbl[0][4]) == D("36037.01") and dbl[2][4] in ("0.00", ".00", "0") and D(dbl[2][5]) == 0, dbl)
check("C5 in-app notice 'Your invoice is ready' for the customer", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID} AND ReferenceType='Invoice' AND ReferenceId={IID} AND Title='Your invoice is ready'") == "1")
check("C6 INVOICE_CREATED_MANUAL audit row", one(f"SELECT COUNT(*) FROM TRN_AuditLog WHERE Action='INVOICE_CREATED_MANUAL' AND EntityId='{IID}'") == "1")
s, pdf = call("GET", f"/invoices/{IID}/pdf", raw=True)
check("C7 PDF downloads", s == 200 and pdf[:4] == b"%PDF", (s, pdf[:40] if isinstance(pdf, bytes) else pdf))
s, b = call("GET", f"/invoices?search={RUN}&pageSize=50")
check("C8 shows in the admin list", s == 200 and any(i["invoiceId"] == IID for i in b["data"]["items"]), s)
check("C9 snapshot: customer GSTIN + address from the profile", one(f"SELECT CustomerGstin + ' / ' + LEFT(BillingAddress, 13) FROM TRN_Invoice WHERE InvoiceId={IID}") == "29ABCDE1234F1Z5 / 1 Test Street")

# ── D inter-state ──
body_d = {"customerId": CID, "placeOfSupplyStateCode": "27", "lines": [dict(base_line, unitPrice=1001)]}
s, b = call("POST", "/invoices/manual", body_d)
d = b.get("data") or {}
if s == 201: created.append(d["invoiceId"])
exp = expected(body_d["lines"], intra=False)
check("D1 inter-state: IGST only, matches calculation", s == 201 and d["cgstAmount"] == 0 and d["sgstAmount"] == 0 and same_money(d["igstAmount"], exp["igstAmount"]) and d["igstPercent"] == 18, (s, msg(b), d.get("igstAmount")))
check("D2 place of supply stored", s == 201 and one(f"SELECT PlaceOfSupplyStateCode FROM TRN_Invoice WHERE InvoiceId={d['invoiceId']}") == "27")
s, pdf = call("GET", f"/invoices/{d.get('invoiceId')}/pdf", raw=True)
check("D3 inter-state PDF downloads", s == 200 and pdf[:4] == b"%PDF", s)

# ── E validation ──
def refused(name, patch, needle):
    bb = dict({"customerId": CID, "lines": [base_line]}, **patch)
    s, b = call("POST", "/invoices/manual", bb)
    if s == 201: created.append(b["data"]["invoiceId"])
    check(name, s == 400 and needle.lower() in msg(b).lower(), (s, msg(b)))
before = one("SELECT COUNT(*) FROM TRN_Invoice")
refused("E1 no lines", {"lines": []}, "at least one line")
refused("E2 negative quantity", {"lines": [dict(base_line, quantity=-1)]}, "negative")
refused("E3 discount more than the line", {"lines": [dict(base_line, discountAmount=99999)]}, "discount cannot be more")
refused("E4 due date before invoice date", {"invoiceDate": TODAY.isoformat(), "dueDate": (TODAY - dt.timedelta(days=1)).isoformat()}, "due date")
refused("E5 zero total", {"lines": [dict(base_line, unitPrice=0, quantity=1)]}, "more than zero")
refused("E6 unknown state", {"placeOfSupplyStateCode": "99"}, "not a GST state")
refused("E7 unknown TDS", {"tdsCode": "NOPE"}, "TDS")
refused("E8 blank description", {"lines": [dict(base_line, description="  ")]}, "description")
check("E9 nothing saved by refused requests", one("SELECT COUNT(*) FROM TRN_Invoice") == before)

# ── F edit manual ──
s, ed = call("GET", f"/invoices/{IID}/edit"); ed = ed.get("data") or {}
check("F1 edit form: Manual, editable, discount + period read back", s == 200 and ed["source"] == "Manual" and ed["editable"] and ed["totals"]["lines"][0]["discountAmount"] == 1000
      and ed["totals"]["lines"][0]["period"] == 3 and ed["totals"]["lines"][0]["description"] == f"{TAG} Private cabin", (s, ed.get("totals", {}).get("lines", [None])[0]))
new_lines = [dict(lines[0], unitPrice=15000, discountAmount=0), {"description": f"{TAG} Meeting room", "quantity": 4, "unitPrice": 600, "taxPercent": 18}]
tds = TDS[0] if TDS else None
edit_body = {"customerId": CID, "invoiceDate": TODAY.isoformat(), "dueDate": (TODAY + dt.timedelta(days=20)).isoformat(), "discountAmount": 0,
             "tdsCode": tds["code"] if tds else None, "notes": f"{TAG} edited", "customerCompanyName": "QA IE Renamed Co", "lines": new_lines}
notices = one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID}")
s, b = call("PUT", f"/invoices/{IID}/edit", edit_body); e2 = b.get("data") or {}
exp = expected(new_lines, D(0), True, D(str(tds["percent"])) if tds else D(0))
check("F2 saved: same number, new figures match", s == 200 and e2["invoiceNumber"] == inv["invoiceNumber"] and all(same_money(e2[k], exp[k]) for k in ("taxableAmount", "cgstAmount", "sgstAmount", "totalAmount")),
      (s, msg(b), {k: (e2.get(k), str(exp[k])) for k in ("taxableAmount", "totalAmount")}))
dbl = sql(f"SELECT LineNumber, Description FROM TRN_InvoiceLine WHERE InvoiceId={IID} ORDER BY LineNumber")
check("F3 lines replaced (2 now, no discount text)", [r[1] for r in dbl] == [f"{TAG} Private cabin", f"{TAG} Meeting room"], dbl)
row = sql(f"SELECT CONVERT(char(10), DueDate, 120), CustomerCompanyName, Notes, TdsLabel FROM TRN_Invoice WHERE InvoiceId={IID}")[0]
check("F4 header saved (due date, company, notes, TDS label)", row[0] == (TODAY + dt.timedelta(days=20)).isoformat() and row[1] == "QA IE Renamed Co" and row[2] == f"{TAG} edited" and (not tds or row[3] == tds["label"]), row)
aud = sql(f"SELECT TOP 1 JSON_VALUE(OldValue, '$.TotalAmount'), JSON_VALUE(NewValue, '$.TotalAmount'), (SELECT COUNT(*) FROM OPENJSON(OldValue, '$.Lines')), (SELECT COUNT(*) FROM OPENJSON(NewValue, '$.Lines')) FROM TRN_AuditLog WHERE Action='INVOICE_EDITED' AND EntityId='{IID}' ORDER BY AuditLogId DESC")
ok = bool(aud) and same_money(aud[0][0], inv["totalAmount"]) and same_money(aud[0][1], e2["totalAmount"]) and aud[0][2] == "3" and aud[0][3] == "2"
check("F5 INVOICE_EDITED audit row with old and new total and lines", ok, aud[:1])
check("F6 no notice on edit", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID}") == notices)
check("F7 status unchanged (Due)", e2.get("status") == 1, e2.get("status"))

# ── G quotation invoice ──
qb = {"customerId": CID, "locationId": o["defaultLocationId"], "quotationDate": TODAY.isoformat(), "validUntil": (TODAY + dt.timedelta(days=15)).isoformat(),
      "subject": f"{TAG} quote", "placeOfSupplyStateCode": "29", "discountType": 2, "discountValue": 250, "adjustmentLabel": "Misc", "adjustmentAmount": 12.5,
      "lines": [{"lineType": 2, "serviceType": 5, "description": f"{TAG} cabin", "quantity": 1, "durationValue": 2, "durationUnit": "Months", "unitPrice": 9999, "discountAmount": 300, "taxPercent": 18},
                {"lineType": 1, "serviceType": 5, "description": f"{TAG} extras", "quantity": 1, "unitPrice": 0, "discountAmount": 0},
                {"lineType": 2, "serviceType": 5, "description": f"{TAG} locker", "quantity": 3, "unitPrice": 333, "discountAmount": 0, "taxPercent": 5}]}
s, b = call("POST", "/quotations", qb)
qid = (b.get("data") or {}).get("quotationId")
if qid:
    call("POST", f"/quotations/{qid}/send", {"sendEmail": False, "sendWhatsApp": True, "whatsAppTo": mobile, "emailTo": email, "bccMe": False})
    s, b = call("POST", f"/quotations/{qid}/record-decision", {"approved": True, "mode": 2, "confirmedBy": "QA", "note": TAG, "reasonCode": None})
QIID = (b.get("data") or {}).get("invoiceId")
check("G1 approved quotation raised its invoice", bool(QIID), (s, msg(b)))
if QIID:
    created.append(QIID)
    s, ed = call("GET", f"/invoices/{QIID}/edit"); ed = ed["data"]
    check("G2 edit form: Quotation, editable, period 2 and discount 300 read back", ed["source"] == "Quotation" and ed["editable"] and ed["termsPrintedFromSettings"]
          and ed["totals"]["lines"][0]["period"] == 2 and ed["totals"]["lines"][0]["discountAmount"] == 300, ed["totals"]["lines"][0])
    form = {"customerId": ed["customerId"], "customerName": ed["customerName"], "customerEmail": ed["customerEmail"], "customerMobile": ed["customerMobile"],
            "customerCompanyName": ed["customerCompanyName"], "customerGstin": ed["customerGstin"], "billingAddress": ed["billingAddress"], "locationId": ed["locationId"],
            "invoiceDate": ed["invoiceDate"], "dueDate": ed["dueDate"], "placeOfSupplyStateCode": ed["placeOfSupplyStateCode"], "discountAmount": ed["discountAmount"],
            "tdsCode": ed["tdsCode"], "adjustmentLabel": ed["adjustmentLabel"], "adjustmentAmount": ed["adjustmentAmount"], "notes": ed["notes"],
            "lines": [{k: l[k] for k in ("description", "hsnSacCode", "quantity", "unitPrice", "period", "discountAmount", "taxPercent")} for l in ed["totals"]["lines"]]}
    beforeq = sql(f"SELECT SubTotal, DiscountAmount, TaxableAmount, CgstAmount, SgstAmount, IgstAmount, AdjustmentAmount, RoundOffAmount, TotalAmount FROM TRN_Invoice WHERE InvoiceId={QIID}")
    beforel = sql(f"SELECT LineNumber, Description, Quantity, UnitPrice, LineAmount, TaxPercent, TaxAmount, TotalAmount FROM TRN_InvoiceLine WHERE InvoiceId={QIID} ORDER BY LineNumber")
    s, b = call("PUT", f"/invoices/{QIID}/edit", form)
    afterq = sql(f"SELECT SubTotal, DiscountAmount, TaxableAmount, CgstAmount, SgstAmount, IgstAmount, AdjustmentAmount, RoundOffAmount, TotalAmount FROM TRN_Invoice WHERE InvoiceId={QIID}")
    afterl = sql(f"SELECT LineNumber, Description, Quantity, UnitPrice, LineAmount, TaxPercent, TaxAmount, TotalAmount FROM TRN_InvoiceLine WHERE InvoiceId={QIID} ORDER BY LineNumber")
    check("G3 saved without change: every figure and line identical (incl. discount text)", s == 200 and beforeq == afterq and beforel == afterl, (s, msg(b), beforeq, afterq, beforel[:1], afterl[:1]))
    form2 = dict(form, lines=[dict(form["lines"][0], unitPrice=11000)] + form["lines"][1:])
    s, b = call("PUT", f"/invoices/{QIID}/edit", form2)
    check("G4 edit changes the total", s == 200 and b["data"]["totalAmount"] > float(beforeq[0][8]), (s, msg(b)))
    check("G5 quotation gets an 'edited' event", one(f"SELECT COUNT(*) FROM TRN_QuotationEvent WHERE QuotationId={qid} AND Summary LIKE '%edited%'") == "2")  # G3 no-change save + G4
    other = one(f"SELECT TOP 1 UserId FROM MST_User WHERE UserType=1 AND IsDeleted=0 AND UserId<>{CID}")
    s, b = call("PUT", f"/invoices/{QIID}/edit", dict(form2, customerId=int(other)))
    check("G6 quotation invoice cannot move to another customer", s in (400, 409, 422) and "quotation" in msg(b).lower(), (s, msg(b)))
    s, b = call("GET", f"/invoices/{QIID}/pdf", raw=True)
    check("G7 PDF after edit", s == 200 and b[:4] == b"%PDF", s)

# ── H locks ──
s, b = call("POST", f"/invoices/{IID}/payments", {"amount": 100, "paidOn": TODAY.isoformat(), "mode": 1, "reference": TAG, "note": TAG})
check("H1 record a part payment (setup)", s in (200, 201), (s, msg(b)))
s, b = call("GET", f"/invoices/{IID}/edit")
check("H2 GET edit: not editable, says a payment was recorded", s == 200 and not b["data"]["editable"] and "payment" in (b["data"]["lockedReason"] or "").lower(), b.get("data", {}).get("lockedReason"))
s, b = call("PUT", f"/invoices/{IID}/edit", edit_body)
check("H3 PUT refused with that reason", s in (400, 409, 422) and "payment" in msg(b).lower(), (s, msg(b)))
pid = one(f"SELECT TOP 1 PaymentId FROM TRN_InvoicePayment WHERE InvoiceId={IID} AND PaymentId IS NOT NULL ORDER BY InvoicePaymentId DESC")
if pid:
    s, b = call("POST", f"/payments/{pid}/reverse", {"reason": f"{TAG} reverse"})
    s, b = call("PUT", f"/invoices/{IID}/edit", edit_body)
    check("H4 still locked after the payment is reversed (a payment was made)", s in (400, 409, 422), (s, msg(b)))
else:
    check("H4 receipt row has a PaymentId to reverse", False, "no PaymentId")
cancel_id = created[1]
s, b = call("POST", f"/invoices/{cancel_id}/cancel", {"reason": f"{TAG} cancel"})
s, b = call("GET", f"/invoices/{cancel_id}/edit")
check("H5 cancelled invoice is locked", s == 200 and not b["data"]["editable"] and "cancelled" in b["data"]["lockedReason"].lower(), b.get("data", {}).get("lockedReason"))
bid = one("SELECT TOP 1 InvoiceId FROM TRN_Invoice WHERE BookingId IS NOT NULL ORDER BY InvoiceId DESC")
if bid:
    s, b = call("GET", f"/invoices/{bid}/edit")
    check("H6 booking invoice is locked", s == 200 and not b["data"]["editable"] and "booking" in b["data"]["lockedReason"].lower(), b.get("data", {}).get("lockedReason"))
    s, b = call("PUT", f"/invoices/{bid}/edit", {"lines": [base_line]})
    check("H7 booking invoice PUT refused, unchanged", s in (400, 409, 422), (s, msg(b)))

# ── tidy: cancel what has no payment ──
for i in created:
    if one(f"SELECT CASE WHEN Status IN (1,6) AND PaidAmount=0 AND NOT EXISTS (SELECT 1 FROM TRN_InvoicePayment p WHERE p.InvoiceId={i}) THEN 1 ELSE 0 END FROM TRN_Invoice WHERE InvoiceId={i}") == "1":
        call("POST", f"/invoices/{i}/cancel", {"reason": f"{TAG} test tidy-up"})
print(f"\n{sum(results)}/{len(results)} passed  (run {RUN}, invoices {created})", flush=True)
sys.exit(0 if all(results) else 1)
