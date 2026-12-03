"""purchase-workflow kit (3 Dec 2026): API checks against the LOCAL Dev stack (see pw_common.py for env and data).

  A  worked example: supplier ABC Technologies -> PO Rs 50,000 -> PDF + email (SMTP sink) -> bill against the PO
     -> approval (second person) -> pay 30,000 (Partially paid, 20,000 outstanding) -> pay 20,000 (Fully paid),
     PO Fully billed; numbers checked in the database
  B  double submission (same key replayed, identical payment refused), overpayment refused, receipts, reversal
  C  several bills on one PO by amount, over-billing refused, cancelling a bill recomputes the PO, a PO with live
     bills cannot be cancelled, no bill on a draft PO, a pending PO can be edited and stays pending
  D  supplier overview, delete refused, purchase dashboard with filters
  E  expenses: vendor typed by hand, GST, payment reference, report by vendor
  F  existing behaviour: old endpoints unchanged (bill without PO, old PO edit refuses a pending PO, lists)

Run: python -I deploy/purchase-workflow/tests/e2e_purchase_workflow.py"""
import datetime, os, sys, time
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
from pw_common import (PO_50K, RUN, bill_body, call, check, cleanup, create_approved_po, create_bank_account, create_supplier,  # noqa: E402
                       create_user, data, err_code, get_pdf, login, message, one, payment_body, po_body, sink_files, sql, summary)

ADMIN_EMAIL = os.environ.get("REGALIS_ADMIN_EMAIL")
ADMIN_PW = os.environ.get("REGALIS_ADMIN_PASSWORD")
if not ADMIN_EMAIL or not ADMIN_PW:
    raise SystemExit("set REGALIS_ADMIN_EMAIL and REGALIS_ADMIN_PASSWORD")
if not os.environ.get("SMTP_SINK_DIR"):
    raise SystemExit("set SMTP_SINK_DIR to the SMTP sink's folder (mail must go to the local sink, not out)")

admin = login(ADMIN_EMAIL, ADMIN_PW)
suppliers, banks, expenses, users = [], [], [], []
today = datetime.date.today().isoformat()


def bill_db(bid):
    r = sql(f"SELECT Status, BillTotal FROM TRN_PurchaseBill WHERE PurchaseBillId = {bid}")[0]
    paid = one(f"SELECT ISNULL(SUM(a.Amount), 0) FROM TRN_VendorPaymentAllocation a JOIN TRN_VendorPayment v ON v.VendorPaymentId = a.VendorPaymentId"
               f" WHERE a.PurchaseBillId = {bid} AND v.IsReversed = 0")
    return int(r[0]), float(r[1]), float(paid)


try:
    uid, fin_email, fin_pw = create_user("approver")
    users.append(uid)
    fin = login(fin_email, fin_pw)
    sup = create_supplier(admin)
    sid = sup["supplierId"]
    suppliers.append(sid)
    bank = create_bank_account(admin)
    banks.append(bank)
    print(f"run {RUN}: supplier {sid}, bank {bank}, approver user {uid}", flush=True)

    # ── A: the worked example ─────────────────────────────────────────────────────────────────────────────────
    r = call("POST", "/purchase-orders", admin, po_body(sid, PO_50K))
    po = data(r)
    check("A1 PO created with two lines", r[0] in (200, 201) and po and len(po["lines"]) == 2, r)
    pid = po["purchaseOrderId"]
    check("A2 PO total is exactly Rs 50,000.00", abs(po["totalAmount"] - 50000.00) < 0.001, po["totalAmount"])
    check("A3 a PO line has qty, unit price, GST and line total", po["lines"][0]["quantity"] == 4 and po["lines"][0]["rate"] == 5000 and po["lines"][0]["taxPercent"] == 18, po["lines"][0])
    r = call("POST", f"/purchase-workflow/purchase-orders/{pid}/email", admin, {"to": None})
    check("A4 a draft PO cannot be emailed", r[0] == 422 and err_code(r) == "PO_NOT_APPROVED", r)
    r = call("POST", f"/purchase-orders/{pid}/submit", admin)
    check("A5 submitted: Pending approval", r[0] == 200 and data(r)["status"] == 6, r)
    r = call("POST", f"/purchase-orders/{pid}/approve", admin, {"comment": "test"})
    check("A6 approved by someone who can edit POs (admin)", r[0] == 200 and data(r)["status"] == 7, r)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid}/billing", admin)
    check("A7 PO billing: not billed, Rs 50,000 left", r[0] == 200 and data(r)["billing"]["billingStatus"] == 1 and data(r)["billing"]["remaining"] == 50000, r)
    s, ct, ok, text = get_pdf(f"/purchase-orders/{pid}/pdf", admin)
    check("A8 PO PDF downloads as a valid PDF", s == 200 and ok and "pdf" in ct, (s, ct, str(text)[:200]))
    before = sink_files()
    r = call("POST", f"/purchase-workflow/purchase-orders/{pid}/email", admin, {"to": None, "cc": None, "subject": None, "message": "Test message", "markAsSent": True})
    check("A9 PO emailed to the supplier's address on record and marked Sent", r[0] == 200 and data(r)["markedSent"] and data(r)["status"] == 2
          and data(r)["to"] == sup["email"], r)
    new_mail = []
    for _ in range(20):
        new_mail = sorted((sink_files() or set()) - (before or set()))
        if new_mail: break
        time.sleep(0.5)
    mail = open(new_mail[-1], "rb").read().decode("utf-8", "replace") if new_mail else ""
    check("A10 the email reached the SMTP sink, to the supplier, with the PO PDF attached",
          sup["email"] in mail and "application/pdf" in mail and po["poNumber"].replace("/", "-") + ".pdf" in mail, (new_mail, mail[:300]))
    check("A11 PO history: 'Emailed to supplier' event", one(f"SELECT COUNT(*) FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 1 AND EntityId = {pid} AND EventType = 'Emailed to supplier'") == "1")

    r = call("GET", f"/purchase-workflow/purchase-orders/{pid}/bill-prefill", admin)
    pre = data(r)
    check("A12 bill prefill from the PO: supplier, lines and Rs 50,000 left", r[0] == 200 and pre["supplierId"] == sid and len(pre["lines"]) == 2
          and abs(pre["linesTotal"] - 50000) < 0.001 and pre["remaining"] == 50000, r)
    over = [dict(l) for l in pre["lines"]]
    over[1]["rate"] = round(over[1]["rate"] + 0.01, 2)
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid, f"ABC-{RUN}-OVER", over))
    check("A13 a bill over the PO value is refused with a clear error", r[0] == 422 and err_code(r) == "PO_OVERBILLED" and "left to bill" in message(r), r)
    check("A14 ... and nothing was saved", one(f"SELECT COUNT(*) FROM TRN_PurchaseBill WHERE SupplierBillNo = 'ABC-{RUN}-OVER'") == "0")
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid, f"ABC-{RUN}-1", pre["lines"], submit=True))
    bill = data(r)
    check("A15 bill entered against the PO, total Rs 50,000, waiting for approval (above the approval limit)",
          r[0] in (200, 201) and bill["billTotal"] == 50000 and bill["status"] == 2 and bill["purchaseOrderId"] == pid, r)
    bid = bill["purchaseBillId"]
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid}/billing", admin)
    check("A16 PO is now Fully billed (by amount), nothing left", data(r)["billing"]["billingStatus"] == 3 and data(r)["billing"]["remaining"] == 0
          and data(r)["billing"]["workflowStatusName"] == "Fully billed", data(r)["billing"])
    check("A17 PO history: 'Fully billed' event", one(f"SELECT COUNT(*) FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 1 AND EntityId = {pid} AND EventType = 'Fully billed'") == "1")
    r = call("POST", f"/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 1000, f"UTR{RUN}X", key=f"pw-{RUN}-early"))
    check("A18 a bill waiting for approval cannot be paid", r[0] == 422 and "awaiting approval" in message(r), r)
    r = call("POST", f"/purchase-bills/{bid}/approve", admin, {"comment": None})
    check("A19 the person who entered the bill cannot approve it (existing rule kept)", r[0] == 422 and err_code(r) == "SAME_PERSON", r)
    r = call("POST", f"/purchase-bills/{bid}/approve", fin, {"comment": "approved in test"})
    check("A20 a second person (Finance) approves the bill", r[0] == 200 and data(r)["status"] == 3, r)
    s, ct, ok, text = get_pdf(f"/purchase-workflow/purchase-bills/{bid}/pdf", admin)
    check("A21 purchase bill PDF downloads as a valid PDF with the bill number and 'Unpaid'", s == 200 and ok and (not text or (bill["billNumber"] in text and "UNPAID" in text)), (s, str(text)[:300]))

    k1 = f"pw-{RUN}-pay1"
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 30000, f"UTR{RUN}A", key=k1))
    p1 = data(r)
    check("A22 pay Rs 30,000 against the bill", r[0] == 200 and p1 and not p1["replayed"] and p1["payment"]["amount"] == 30000, r)
    p1id = p1["payment"]["vendorPaymentId"]
    st, total, paid = bill_db(bid)
    check("A23 DB: bill Part paid, Rs 30,000 paid, Rs 20,000 outstanding", st == 4 and paid == 30000 and total - paid == 20000, (st, total, paid))
    r = call("GET", f"/purchase-workflow/suppliers/{sid}/overview", admin)
    brow = next(b for b in data(r)["bills"] if b["purchaseBillId"] == bid)
    check("A24 shown as Partially paid, Rs 30,000 paid / Rs 20,000 outstanding", brow["paymentStatusName"] == "Partially paid" and brow["paid"] == 30000 and brow["balance"] == 20000, brow)

    # ── B: double submission, overpayment, second payment, receipts, reversal ───────────────────────────────────
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 30000, f"UTR{RUN}A", key=k1))
    check("B1 the same request again (same key) returns the first payment, no second one", r[0] == 200 and data(r)["replayed"] and data(r)["payment"]["vendorPaymentId"] == p1id, r)
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 10000, f"UTR{RUN}B", key=f"pw-{RUN}-pay2"))
    check("B2 a second, partial payment of Rs 10,000 on the same bill", r[0] == 200 and data(r)["payment"]["amount"] == 10000, r)
    p2id = data(r)["payment"]["vendorPaymentId"]
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 10000, f"UTR{RUN}B", key=f"pw-{RUN}-pay2b"))
    check("B3 the identical payment again within the window (new key) is refused as a double submission", r[0] == 409 and err_code(r) == "DUPLICATE_PAYMENT", r)
    r = call("POST", "/vendor-payments", admin, {k: v for k, v in payment_body(sid, bank, bid, 10000, f"UTR{RUN}B").items() if k != "idempotencyKey"})
    check("B4 ... also on the old /api/vendor-payments endpoint", r[0] == 409 and err_code(r) == "DUPLICATE_PAYMENT", r)
    st, total, paid = bill_db(bid)
    check("B5 DB: two live payments, Rs 40,000 paid, Rs 10,000 outstanding, Part paid", st == 4 and paid == 40000 and total - paid == 10000
          and one(f"SELECT COUNT(*) FROM TRN_VendorPaymentAllocation a JOIN TRN_VendorPayment v ON v.VendorPaymentId = a.VendorPaymentId WHERE a.PurchaseBillId = {bid} AND v.IsReversed = 0") == "2", (st, total, paid))
    r = call("POST", f"/vendor-payments/{p2id}/reverse", admin, {"reason": "test reversal"})
    check("B6 reverse the Rs 10,000 payment", r[0] == 200 and data(r)["isReversed"], r)
    st, total, paid = bill_db(bid)
    check("B7 DB: the reversal restores the balance and status (Part paid, Rs 20,000 outstanding)", st == 4 and paid == 30000 and total - paid == 20000, (st, total, paid))
    check("B8 payment history: 'Reversed' event", one(f"SELECT COUNT(*) FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 3 AND EntityId = {p2id} AND EventType = 'Reversed'") == "1")
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 25000, f"UTR{RUN}C", key=f"pw-{RUN}-over"))
    check("B9 paying more than the balance (Rs 25,000 of Rs 20,000) is refused", r[0] == 422 and "most that can be allocated" in message(r), r)
    check("B10 the refused payment freed its key (nothing reserved)", one(f"SELECT COUNT(*) FROM TRN_VendorPaymentRequest WHERE IdempotencyKey = 'pw-{RUN}-over'") == "0")
    r = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, bid, 20000, f"UTR{RUN}D", key=f"pw-{RUN}-pay3"))
    check("B11 pay the remaining Rs 20,000", r[0] == 200 and data(r)["payment"]["amount"] == 20000, r)
    p3id = data(r)["payment"]["vendorPaymentId"]
    st, total, paid = bill_db(bid)
    check("B12 DB: bill Paid, Rs 50,000 paid, nothing outstanding", st == 5 and paid == 50000 and total == paid, (st, total, paid))
    r = call("GET", f"/purchase-bills/{bid}", admin)
    check("B13 bill API: balance 0, three payments in its history (one reversed)", data(r)["balance"] == 0 and len(data(r)["payments"]) == 3, data(r) and (data(r)["balance"], len(data(r)["payments"])))
    r = call("GET", f"/purchase-workflow/suppliers/{sid}/overview", admin)
    brow = next(b for b in data(r)["bills"] if b["purchaseBillId"] == bid)
    check("B14 shown as Fully paid", brow["paymentStatusName"] == "Fully paid", brow)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid}/billing", admin)
    check("B15 PO still Fully billed, nothing outstanding on it", data(r)["billing"]["billingStatus"] == 3 and data(r)["billing"]["outstanding"] == 0 and data(r)["billing"]["paid"] == 50000, data(r)["billing"])
    for n, vid in (("first", p1id), ("reversed", p2id), ("last", p3id)):
        s, ct, ok, text = get_pdf(f"/purchase-workflow/vendor-payments/{vid}/receipt", admin)
        check(f"B16 receipt PDF of the {n} payment is a valid PDF", s == 200 and ok and (not text or ("PAYMENT RECEIPT" in text and (n != "reversed" or "REVERSED" in text))), (s, str(text)[:200]))
    r = call("GET", f"/purchase-workflow/vendor-payments/{p1id}/history", admin)
    check("B17 payment history: 'Recorded' event", r[0] == 200 and any(ev["eventType"] == "Recorded" for ev in data(r)), r)
    r = call("POST", f"/purchase-orders/{pid}/cancel", admin, {"reason": "test"})
    check("B18 a PO with live bills cannot be cancelled", r[0] == 422 and err_code(r) == "PO_HAS_BILLS", r)

    # ── C: several bills on one PO, by amount ──────────────────────────────────────────────────────────────
    po2 = create_approved_po(admin, sid, [("Office chairs (test)", None, 10, 1000.00, 0)])
    pid2 = po2["purchaseOrderId"]
    check("C1 second PO Rs 10,000 approved", po2["totalAmount"] == 10000 and po2["status"] == 7, po2)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/bill-prefill?share=40", admin)
    check("C2 prefill scaled to 40% of the PO (Rs 4,000)", r[0] == 200 and abs(data(r)["linesTotal"] - 4000) < 0.001, r)
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid2, f"ABC-{RUN}-2A", data(r)["lines"], submit=False))
    b2a = data(r)["purchaseBillId"] if r[0] in (200, 201) else None
    check("C3 bill A Rs 4,000 saved as a draft", r[0] in (200, 201) and data(r)["status"] == 1, r)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/billing", admin)
    check("C4 a draft bill already counts: PO Partially billed, Rs 6,000 left", data(r)["billing"]["billingStatus"] == 2 and data(r)["billing"]["remaining"] == 6000, data(r)["billing"])
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/bill-prefill", admin)
    check("C5 prefill without a share takes what is left (Rs 6,000, 60%)", abs(data(r)["linesTotal"] - 6000) < 0.001 and data(r)["sharePercent"] == 60, data(r))
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid2, f"ABC-{RUN}-2B", data(r)["lines"], submit=True))
    b2b = data(r)["purchaseBillId"] if r[0] in (200, 201) else None
    check("C6 bill B Rs 6,000 submitted (approved automatically below the limit)", r[0] in (200, 201) and data(r)["status"] == 3, r)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/billing", admin)
    check("C7 two bills: PO Fully billed", data(r)["billing"]["billingStatus"] == 3 and data(r)["billing"]["billCount"] == 2, data(r)["billing"])
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid2, f"ABC-{RUN}-2C", [{"description": "Extra", "hsnSac": None, "quantity": 1, "rate": 1, "gstRate": 0}]))
    check("C8 a third bill of Rs 1 is refused: the PO is fully billed", r[0] == 422 and err_code(r) == "PO_OVERBILLED", r)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/bill-prefill", admin)
    check("C9 prefill on a fully billed PO says nothing is left", r[0] == 422 and err_code(r) == "PO_FULLY_BILLED", r)
    r = call("PUT", f"/purchase-bills/{b2a}", admin, bill_body(sid, pid2, f"ABC-{RUN}-2A", [{"description": "Office chairs (test)", "hsnSac": None, "quantity": 5, "rate": 1000, "gstRate": 0}], submit=False))
    check("C10 editing a draft bill up past the PO value is refused too", r[0] == 422 and err_code(r) == "PO_OVERBILLED", r)
    r = call("POST", f"/purchase-bills/{b2b}/cancel", admin, {"comment": "test"})
    check("C11 cancel bill B", r[0] == 200 and data(r)["status"] == 8, r)
    r = call("GET", f"/purchase-workflow/purchase-orders/{pid2}/billing", admin)
    check("C12 cancelling a bill recomputes the PO: Partially billed, Rs 6,000 left", data(r)["billing"]["billingStatus"] == 2 and data(r)["billing"]["remaining"] == 6000, data(r)["billing"])
    check("C13 PO history: Partially -> Fully -> Partially billed", [x[0] for x in sql(f"SELECT EventType FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 1 AND EntityId = {pid2} ORDER BY PurchaseWorkflowEventId")]
          == ["Partially billed", "Fully billed", "Partially billed"])
    r = call("POST", f"/purchase-orders/{pid2}/cancel", admin, {"reason": "test"})
    check("C14 PO with a live (draft) bill cannot be cancelled", r[0] == 422 and err_code(r) == "PO_HAS_BILLS", r)
    call("POST", f"/purchase-bills/{b2a}/cancel", admin, {"comment": "test"})
    r = call("POST", f"/purchase-orders/{pid2}/cancel", admin, {"reason": "test"})
    check("C15 with every bill cancelled the PO can be cancelled", r[0] == 200 and data(r)["status"] == 5, r)
    r = call("POST", "/purchase-orders", admin, po_body(sid, [("Desk lamp (test)", None, 2, 500.00, 0)]))
    pid3 = data(r)["purchaseOrderId"]
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid3, f"ABC-{RUN}-3", [{"description": "Desk lamp", "hsnSac": None, "quantity": 1, "rate": 100, "gstRate": 0}]))
    check("C16 no bill against a draft PO", r[0] == 422 and err_code(r) == "PO_NOT_BILLABLE", r)
    call("POST", f"/purchase-orders/{pid3}/submit", admin)
    r = call("PUT", f"/purchase-orders/{pid3}", admin, po_body(sid, [("Desk lamp (test)", None, 3, 500.00, 0)]))
    check("C17 the old PO edit still refuses a pending PO (unchanged)", r[0] == 422, r)
    r = call("PUT", f"/purchase-workflow/purchase-orders/{pid3}", admin, po_body(sid, [("Desk lamp (test)", None, 3, 500.00, 0)]))
    check("C18 the workflow edit changes a pending PO and it stays Pending approval", r[0] == 200 and data(r)["status"] == 6 and data(r)["totalAmount"] == 1500, r)
    check("C19 PO history: 'Edited' while awaiting approval", one(f"SELECT COUNT(*) FROM TRN_PurchaseOrderStatusHistory WHERE PurchaseOrderId = {pid3} AND Action = 'Edited'") == "1")
    r = call("POST", f"/purchase-orders/{pid3}/approve", admin, {"comment": None})
    r2 = call("PUT", f"/purchase-workflow/purchase-orders/{pid3}", admin, po_body(sid, [("Desk lamp (test)", None, 1, 500.00, 0)]))
    check("C20 an approved PO cannot be edited", r[0] == 200 and r2[0] == 422 and err_code(r2) == "PO_NOT_EDITABLE", (r[0], r2))
    r = call("GET", f"/purchase-workflow/purchase-orders/billing?ids={pid},{pid2},{pid3}", admin)
    names = {x["purchaseOrderId"]: x["workflowStatusName"] for x in data(r)}
    check("C21 list status: Fully billed / Cancelled / Approved", names == {pid: "Fully billed", pid2: "Cancelled", pid3: "Approved"}, names)

    # ── D: supplier, dashboard ───────────────────────────────────────────────────────────────────────────
    r = call("GET", f"/purchase-workflow/suppliers/{sid}/overview", admin)
    o = data(r)
    t = o["totals"]
    check("D1 supplier overview: GSTIN, POs, bills and payments listed", o["gstin"] == sup["gstin"] and len(o["purchaseOrders"]) == 3 and len(o["bills"]) == 3 and len(o["payments"]) == 3, (len(o["purchaseOrders"]), len(o["bills"]), len(o["payments"])))
    check("D2 totals: PO value Rs 51,500 (not cancelled), billed Rs 50,000, paid Rs 50,000, outstanding 0",
          t["poValue"] == 51500 and t["billed"] == 50000 and t["paid"] == 50000 and t["outstanding"] == 0, t)
    check("D3 supplier cannot be deleted: the reason names its POs, bills and payments", not o["canDelete"] and "purchase order" in (o["deleteBlockedReason"] or ""), o["deleteBlockedReason"])
    r = call("DELETE", f"/suppliers/{sid}", admin)
    check("D4 DELETE /suppliers refuses it", r[0] in (409, 422), r)
    r = call("GET", f"/purchase-workflow/dashboard?supplierId={sid}", admin)
    d = data(r)
    check("D5 dashboard for the supplier: 2 POs Rs 51,500, 1 bill Rs 50,000, paid Rs 50,000 (the reversed payment not counted), outstanding 0",
          d["totalPos"] == 2 and d["totalPoValue"] == 51500 and d["totalBills"] == 1 and d["totalBilled"] == 50000 and d["totalPaid"] == 50000 and d["totalOutstanding"] == 0, d)
    r = call("GET", f"/purchase-workflow/dashboard?supplierId={sid}&from=2000-01-01&to=2000-12-31", admin)
    check("D6 dashboard date filter: nothing in 2000", data(r)["totalPos"] == 0 and data(r)["totalBills"] == 0 and data(r)["totalPaid"] == 0, data(r))
    r = call("GET", "/purchase-workflow/dashboard", fin)
    check("D7 Finance (BILL.VIEW) can open the dashboard", r[0] == 200, r)
    r = call("GET", f"/purchase-workflow/dashboard?from=2026-12-31&to=2026-01-01", admin)
    check("D8 a reversed date range is a clear error", r[0] == 422 and err_code(r) == "BAD_RANGE", r)

    # ── E: expenses ────────────────────────────────────────────────────────────────────────────────────────
    r = call("POST", "/expenses", admin, {"expenseDate": today, "category": f"PW test {RUN}", "description": "Cables and plugs", "amount": 1180, "paymentMethod": 2,
                                           "remarks": "purchase-workflow test", "attachmentPath": None, "locationId": int(one("SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted = 0 ORDER BY IsDefault DESC, LocationId")),
                                           "supplierId": None, "purchaseOrderId": None})
    ex = data(r)
    check("E1 expense recorded (existing endpoint)", r[0] in (200, 201) and ex, r)
    exid = ex["expenseId"]
    expenses.append(exid)
    r = call("PUT", f"/purchase-workflow/expenses/{exid}/details", admin, {"vendorName": f"Local hardware PW{RUN}", "gstRate": 18, "gstAmount": None, "paymentReference": f"UPI{RUN}"})
    check("E2 vendor typed by hand, GST 18% worked out (Rs 180 of Rs 1,180), payment reference", r[0] == 200 and data(r)["gstAmount"] == 180 and data(r)["vendorName"] == f"Local hardware PW{RUN}", r)
    r = call("PUT", f"/purchase-workflow/expenses/{exid}/details", admin, {"vendorName": None, "gstRate": None, "gstAmount": 2000, "paymentReference": None})
    check("E3 GST larger than the expense is refused", r[0] == 422, r)
    r = call("GET", "/purchase-workflow/expenses/report?vendor=" + quote(f"hardware PW{RUN}"), admin)
    rep = data(r)
    check("E4 report filtered by vendor: 1 expense, Rs 1,180, GST Rs 180, grouped by category and vendor",
          rep["count"] == 1 and rep["total"] == 1180 and rep["gstTotal"] == 180 and rep["byCategory"][0]["name"] == f"PW test {RUN}" and rep["byVendor"][0]["name"] == f"Local hardware PW{RUN}", rep)
    r = call("GET", "/purchase-workflow/expenses/report?category=" + quote(f"PW test {RUN}") + f"&from={today}&to={today}", admin)
    check("E5 report filtered by category and date", data(r)["count"] == 1 and data(r)["byMonth"][0]["name"] == today[:7], data(r))
    r = call("GET", f"/purchase-workflow/expenses/details?ids={exid}", admin)
    check("E6 details read back for the expense list/form", r[0] == 200 and data(r)[0]["paymentReference"] == f"UPI{RUN}", r)
    ex_body = {"expenseDate": today, "category": f"PW test {RUN}", "description": "Cables and plugs", "amount": 2360, "paymentMethod": 2,
               "remarks": "purchase-workflow test", "attachmentPath": None, "locationId": ex["locationId"], "supplierId": None, "purchaseOrderId": None}
    r = call("PUT", f"/expenses/{exid}", admin, ex_body)
    check("E7 editing the amount to Rs 2,360 (existing endpoint) works out the GST again: Rs 360 in the database",
          r[0] == 200 and float(one(f"SELECT GstAmount FROM TRN_ExpenseDetail WHERE ExpenseId = {exid}")) == 360, (r[0], one(f"SELECT GstAmount FROM TRN_ExpenseDetail WHERE ExpenseId = {exid}")))
    r = call("GET", "/purchase-workflow/expenses/report?vendor=" + quote(f"hardware PW{RUN}"), admin)
    check("E8 the report shows Rs 2,360 with GST Rs 360", data(r)["total"] == 2360 and data(r)["gstTotal"] == 360, data(r) and (data(r)["total"], data(r)["gstTotal"]))
    r = call("PUT", f"/purchase-workflow/expenses/{exid}/details", admin, {"vendorName": f"Local hardware PW{RUN}", "gstRate": 18, "gstAmount": None, "paymentReference": f"UPI{RUN}"})
    check("E9 saving the details again (as the form does, no GST typed) keeps Rs 360", r[0] == 200 and data(r)["gstAmount"] == 360, r)

    # ── G: tester findings and user decisions (3 Dec) ─────────────────────────────────────────────────────
    bad = po_body(sid, [("Odd GST item (test)", None, 1, 100.00, 35)])
    r = call("POST", "/purchase-orders", admin, bad)
    check("G1 a PO line with GST 35% is refused (only the PO GST rates, all billable)", r[0] == 422 and err_code(r) == "PO_GST_RATE", r)
    check("G2 ... and no PO was saved", one(f"SELECT COUNT(*) FROM TRN_PurchaseOrderLine WHERE ItemName = 'Odd GST item (test)' AND TaxPercent = 35") == "0")
    po4 = create_approved_po(admin, sid, [("Workstations (test)", None, 30, 1000.00, 0)])
    pid4 = po4["purchaseOrderId"]
    line30 = [{"description": "Workstations (test)", "hsnSac": None, "quantity": 30, "rate": 1000, "gstRate": 0}]
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid4, f"ABC-{RUN}-4R", line30, submit=True))
    b4r = data(r)["purchaseBillId"]
    check("G3 a Rs 30,000 bill (awaiting approval) makes the PO Fully billed", data(r)["status"] == 2 and
          data(call("GET", f"/purchase-workflow/purchase-orders/{pid4}/billing", admin))["billing"]["billingStatus"] == 3, r)
    r = call("POST", f"/purchase-bills/{b4r}/reject", fin, {"comment": "wrong rate"})
    b = data(call("GET", f"/purchase-workflow/purchase-orders/{pid4}/billing", admin))["billing"]
    check("G4 rejecting the bill takes it off the PO: Not billed, Rs 30,000 left", r[0] == 200 and b["billingStatus"] == 1 and b["remaining"] == 30000 and b["billed"] == 0, (r[0], b))
    check("G5 PO history records 'Not billed' after the rejection", one(f"SELECT TOP 1 EventType FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 1 AND EntityId = {pid4} ORDER BY PurchaseWorkflowEventId DESC") == "Not billed")
    r = call("POST", "/purchase-bills", admin, bill_body(sid, pid4, f"ABC-{RUN}-4B", line30, submit=False))
    b4b = data(r)["purchaseBillId"] if r[0] in (200, 201) else None
    check("G6 a new bill for the full Rs 30,000 is accepted while the other is rejected", r[0] in (200, 201), r)
    r = call("POST", f"/purchase-bills/{b4r}/submit", admin)
    check("G7 re-submitting the rejected bill is checked against the cap again: refused", r[0] == 422 and err_code(r) == "PO_OVERBILLED", r)
    call("POST", f"/purchase-bills/{b4b}/cancel", admin, {"comment": "test"})
    r = call("POST", f"/purchase-bills/{b4r}/submit", admin)
    b = data(call("GET", f"/purchase-workflow/purchase-orders/{pid4}/billing", admin))["billing"]
    check("G8 with the other bill cancelled, the re-submitted bill counts again: Fully billed", r[0] == 200 and data(r)["status"] == 2 and b["billingStatus"] == 3, (r, b))
    call("POST", f"/purchase-bills/{b4r}/reject", fin, {"comment": "test"})
    r = call("POST", f"/purchase-orders/{pid4}/cancel", admin, {"reason": "test"})
    check("G9 a PO whose only bill is rejected can be cancelled", r[0] == 200 and data(r)["status"] == 5, r)
    po5 = create_approved_po(admin, sid, [("Monitor arm (test)", None, 1, 200.00, 0)])
    r = call("POST", "/purchase-bills", admin, bill_body(sid, po5["purchaseOrderId"], f"ABC-{RUN}-5", [{"description": "Monitor arm", "hsnSac": None, "quantity": 1, "rate": 200, "gstRate": 0}]))
    b5 = data(r)["purchaseBillId"]
    k = f"pw-{RUN}-reuse"
    r1 = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, b5, 50, f"UTR{RUN}R", key=k))
    r2 = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, b5, 70, f"UTR{RUN}R", key=k))
    check("G10 the same key with a different amount (Rs 50, then Rs 70) is refused with 409 IDEMPOTENCY_KEY_REUSED", r1[0] == 200 and r2[0] == 409 and err_code(r2) == "IDEMPOTENCY_KEY_REUSED", (r1[0], r2))
    body = payment_body(sid, bank, b5, 50, f"UTR{RUN}R", key=k)
    body["paidOn"] = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    r3 = call("POST", "/purchase-workflow/vendor-payments", admin, body)
    body = payment_body(sid, bank, b5, 50, f"UTR{RUN}R", key=k)
    body["mode"] = 2
    r4 = call("POST", "/purchase-workflow/vendor-payments", admin, body)
    check("G11 ... also with a different date or mode", r3[0] == 409 and r4[0] == 409 and err_code(r3) == err_code(r4) == "IDEMPOTENCY_KEY_REUSED", (r3, r4))
    r5 = call("POST", "/purchase-workflow/vendor-payments", admin, payment_body(sid, bank, b5, 50, f"UTR{RUN}R", key=k))
    check("G12 the same key with the same payment still returns the first one", r5[0] == 200 and data(r5)["replayed"], r5)
    check("G13 DB: only the Rs 50 payment exists on that bill", one(f"SELECT COUNT(*) FROM TRN_VendorPaymentAllocation a JOIN TRN_VendorPayment v ON v.VendorPaymentId = a.VendorPaymentId WHERE a.PurchaseBillId = {b5}") == "1")
    check("G14 menu: Purchase Management holds Dashboard, Suppliers, Purchase Orders, Purchase Bills, Vendor Payments, Expenses, and Billing & Finance none of them",
          [x[0] for x in sql("SELECT m.DisplayName FROM MST_Menu m JOIN MST_Menu g ON g.MenuId = m.ParentMenuId WHERE g.MenuCode = 'ADM_PURCHASE' AND m.IsDeleted = 0 ORDER BY m.DisplayOrder")]
          == ["Dashboard", "Suppliers", "Purchase Orders", "Purchase Bills", "Vendor Payments", "Expenses"]
          and one("SELECT COUNT(*) FROM MST_Menu m JOIN MST_Menu f ON f.MenuId = m.ParentMenuId WHERE f.MenuCode = 'ADM_FINANCE' AND m.IsDeleted = 0 AND m.Route IN ('/admin/billing/purchase-orders','/admin/billing/purchase-bills','/admin/billing/vendor-payments','/admin/billing/expenses','/admin/billing/suppliers','/admin/billing/purchase-dashboard')") == "0")

    # ── F: existing behaviour ───────────────────────────────────────────────────────────────────────────────
    r = call("POST", "/purchase-bills", admin, bill_body(sid, None, f"ABC-{RUN}-NOPO", [{"description": "Courier", "hsnSac": None, "quantity": 1, "rate": 250, "gstRate": 0}]))
    check("F1 a bill without a PO is saved as before", r[0] in (200, 201) and data(r)["billTotal"] == 250 and data(r)["status"] == 3, r)
    for p in ["/purchase-bills?page=1&pageSize=5", "/purchase-bills/summary", "/vendor-payments?page=1&pageSize=5", "/purchase-orders?page=1&pageSize=5",
              "/suppliers?page=1&pageSize=5", "/expenses?page=1&pageSize=5", "/expenses/summary", f"/suppliers/{sid}/outstanding-bills", f"/parties/supplier/{sid}/ledger"]:
        r = call("GET", p, admin)
        check(f"F2 existing GET {p.split('?')[0]} still answers 200", r[0] == 200, r)
finally:
    cleanup(admin, suppliers, banks, expenses, users)
    print(f"clean-up done (run {RUN}); PO / bill / payment numbers used stay used.", flush=True)

sys.exit(summary("e2e_purchase_workflow"))
