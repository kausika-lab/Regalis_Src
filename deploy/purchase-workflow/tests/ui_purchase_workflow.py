"""purchase-workflow kit (3 Dec 2026): headless Chrome checks of the worked example in the real Admin Portal UI,
LOCAL stack only (website :8080 serving the repo frontend\\ with apply.mjs applied, API :81, Dev DB).

  U  supplier ABC Technologies created on Suppliers -> New supplier; PO of Rs 50,000 built in the PO form (two
     lines), submitted, approved, emailed to the supplier (SMTP sink) and marked Sent; PO PDF downloaded
  B  Create bill from the PO: lines prefilled, the PO note shows Rs 50,000 left; HSN typed; saved and sent for
     approval; approved by a second person (temporary Finance user); bill PDF downloaded
  P  Pay this bill: Rs 30,000 -> "Partially paid", Rs 20,000 still to pay; Rs 20,000 with a double click -> one
     payment only, "Fully paid"; receipt downloaded; PO shows Fully billed and no Create bill
  S  supplier detail page and purchase dashboard show the numbers; expense with vendor / GST / reference and the
     expense report; 1366 px and 390 px without page-wide horizontal scroll; no JavaScript errors

Setup through the API: a bank account (a vendor payment needs a "Pay from" account; Dev has none) and the Finance
approver (see pw_common.py). Everything is cleaned up at the end. Env as pw_common.py, plus PYLIB (websocket-client),
SHOTS_DIR (optional) and RG_CHROME_PROFILES (optional)."""
import datetime, glob, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
from pw_common import (RUN, check, cleanup, create_bank_account, create_user, gstin, login, one, pdf_ok, sink_files, sql, summary)  # noqa: E402
from pw_browser import Browser  # noqa: E402

ADMIN_EMAIL = os.environ.get("REGALIS_ADMIN_EMAIL")
ADMIN_PW = os.environ.get("REGALIS_ADMIN_PASSWORD")
if not ADMIN_EMAIL or not ADMIN_PW:
    raise SystemExit("set REGALIS_ADMIN_EMAIL and REGALIS_ADMIN_PASSWORD")
if not os.environ.get("SMTP_SINK_DIR"):
    raise SystemExit("set SMTP_SINK_DIR to the SMTP sink's folder (mail must go to the local sink, not out)")
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence"))
DL = os.path.join(SHOTS, f"downloads-{RUN}")

admin = login(ADMIN_EMAIL, ADMIN_PW)
suppliers, banks, expenses, users = [], [], [], []
NAME = f"ABC Technologies PWUI{RUN}"
EMAIL = f"abc-ui-{RUN}@example.test"
MODAL = "[...document.querySelectorAll('.modal')].pop()"
b = None


def wait_download(before, s=30):
    end = time.time() + s
    while time.time() < end:
        now = set(glob.glob(os.path.join(DL, "*.pdf")))
        done = [f for f in now - before if not f.endswith(".crdownload")]
        if done:
            time.sleep(0.5)
            return done[0]
        time.sleep(0.4)
    return None


def pdf_file_ok(path):
    if not path:
        return False, "no file"
    return pdf_ok(open(path, "rb").read())


def toast_or_text(t):
    return b.wait_for(f"document.body.innerText.includes({json.dumps(t)})", 25)


def no_hscroll():
    return b.js("document.documentElement.scrollWidth <= window.innerWidth + 1")


def bill_state(bid):
    r = sql(f"SELECT Status, BillTotal FROM TRN_PurchaseBill WHERE PurchaseBillId = {bid}")[0]
    paid = one(f"SELECT ISNULL(SUM(a.Amount), 0) FROM TRN_VendorPaymentAllocation a JOIN TRN_VendorPayment v ON v.VendorPaymentId = a.VendorPaymentId"
               f" WHERE a.PurchaseBillId = {bid} AND v.IsReversed = 0")
    return int(r[0]), float(r[1]), float(paid)


try:
    uid, fin_email, fin_pw = create_user("ui-approver")
    users.append(uid)
    aud_id, aud_email, aud_pw = create_user("ui-auditor", role="AUDITOR")
    users.append(aud_id)
    bank = create_bank_account(admin)
    banks.append(bank)
    os.makedirs(SHOTS, exist_ok=True)
    b = Browser(SHOTS)
    b.downloads_to(DL)
    check("U0 admin signs in", b.login(ADMIN_EMAIL, ADMIN_PW))

    # ── U: supplier, PO, approve, email ───────────────────────────────────────────────────────────────────
    b.go("/admin/billing/suppliers", 4)
    b.click("button", "New supplier", exact=False)
    b.wait_for(f"!!{MODAL}", 10)
    gst = gstin()
    for label, value in (("Code", f"PWUI{RUN}"), ("Supplier name", NAME), ("Contact person", "Test Contact"), ("Email", EMAIL), ("Mobile", "9000000001"),
                         ("GSTIN", gst), ("Address", "2 Test Street"), ("City", "Bengaluru"), ("Pincode", "560002")):
        b.fill(label, value, MODAL)
    b.drain(0.5)
    b.click(".modal button", "Save supplier")
    created = b.wait_for(f"!document.querySelector('.modal') && document.body.innerText.includes({json.dumps(NAME)})", 20)
    sid = one(f"SELECT SupplierId FROM MST_Supplier WHERE SupplierCode = 'PWUI{RUN}' AND IsDeleted = 0")
    if sid: suppliers.append(int(sid))
    check("U1 supplier ABC Technologies created on Suppliers -> New supplier (name, contact, email, mobile, address, GSTIN)", created and sid, b.text()[:300])
    sid = int(sid)

    b.go("/admin/billing/purchase-orders/new", 5)
    b.wait_for("!!document.querySelector('#po-supplier')", 20)
    b.fill_sel("#po-supplier", NAME[:24])
    b.drain(0.6)
    picked = b.js(f"(() => {{ const o=[...document.querySelectorAll('#po-supplier-list [role=option]')].find(x=>x.textContent.includes({json.dumps(NAME)})); if(!o) return false; o.dispatchEvent(new MouseEvent('mousedown',{{bubbles:true}})); return true }})()")
    b.drain(0.6)
    deliver = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
    b.fill("Expected delivery", deliver)
    rows = [("Wireless router (test)", "4", "5000", "18"), ("Network switch 24-port (test)", "2", "11186.44", "18")]
    for i, (item, qty, rate, g) in enumerate(rows, start=1):
        if i > 1:
            b.click("button", "Add new row", exact=False)
            b.drain(0.6)
        b.fill_sel(f"input[aria-label='Item {i}']", item)
        b.drain(0.3)
        b.js("document.activeElement && document.activeElement.blur(); true")
        b.fill_sel(f"input[aria-label='Quantity for item {i}']", qty)
        b.fill_sel(f"input[aria-label='Rate for item {i}']", rate)
        b.fill_sel(f"select[aria-label='GST for item {i}']", g)
        b.drain(0.3)
    b.shot(f"pw_ui_po_form_{RUN}")
    check("U2 PO form: supplier picked from the list, two lines entered", picked and "50,000.00" in b.text(), b.text()[-600:])
    b.click("button", "Submit for approval")
    b.wait_for("/\\/admin\\/billing\\/purchase-orders\\/\\d+$/.test(location.pathname)", 25)
    pid = b.js("Number(location.pathname.split('/').pop())")
    po = sql(f"SELECT PoNumber, TotalAmount, Status FROM TRN_PurchaseOrder WHERE PurchaseOrderId = {int(pid or 0)}")
    check("U3 PO saved and submitted: Rs 50,000.00, Pending approval", po and float(po[0][1]) == 50000 and po[0][2] == "6", po)
    po_number = po[0][0] if po else ""
    b.click("button", "Approve")
    b.wait_for(f"!!{MODAL}", 10)
    b.click(".modal button", "Approve")
    check("U4 approved in the UI (anyone who can edit POs may approve)", b.wait_for(f"!document.querySelector('.modal') && document.body.innerText.includes('Email to supplier')", 20)
          and one(f"SELECT Status FROM TRN_PurchaseOrder WHERE PurchaseOrderId = {pid}") == "7")
    before = set(glob.glob(os.path.join(DL, "*.pdf")))
    b.click("button", "Download PDF")
    ok, info = pdf_file_ok(wait_download(before))
    check("U5 PO PDF downloads from the detail page and is a valid PDF", ok, str(info)[:200])
    mail_before = sink_files()
    b.click("button", "Email to supplier")
    b.wait_for(f"!!{MODAL}", 10)
    to_prefilled = b.js(f"{MODAL}.querySelector('input[type=email]').value")
    b.click(".modal button", "Send email")
    sent = toast_or_text("emailed to")
    b.drain(1.5)
    new_mail = sorted((sink_files() or set()) - (mail_before or set()))
    mail = open(new_mail[-1], "rb").read().decode("utf-8", "replace") if new_mail else ""
    check("U6 Email to supplier: To prefilled with the supplier's email, mail in the SMTP sink with the PO PDF", to_prefilled == EMAIL and sent and EMAIL in mail and "application/pdf" in mail,
          (to_prefilled, sent, new_mail))
    b.go(f"/admin/billing/purchase-orders/{pid}", 5)
    check("U7 PO now Sent", one(f"SELECT Status FROM TRN_PurchaseOrder WHERE PurchaseOrderId = {pid}") == "2" and "Sent" in b.text())

    # An Auditor (views only) sees the PO but none of the action buttons.
    check("R1 an Auditor signs in", b.login(aud_email, aud_pw))
    b.go(f"/admin/billing/purchase-orders/{pid}", 5)
    b.wait_for("!!document.querySelector('[data-testid=pw-po-billing]')", 20)
    btns = b.js("[...document.querySelectorAll('main button')].map(x=>x.textContent.trim())") or []
    check("R2 Auditor on PO detail: no Create bill, Email to supplier, Edit, Approve, Send or Cancel PO; Download PDF still there",
          "Download PDF" in btns and not any(x in btns for x in ("Create bill", "Email to supplier", "Edit", "Approve", "Send to supplier", "Cancel PO")), btns)
    b.go(f"/admin/billing/suppliers/{sid}", 5)
    b.wait_for(f"document.body.innerText.includes({json.dumps(NAME)})", 20)
    btns = b.js("[...document.querySelectorAll('main button')].map(x=>x.textContent.trim())") or []
    check("R3 Auditor on supplier detail: no New bill, Record payment or Delete", not any(x in btns for x in ("New bill", "Record payment", "Delete")), btns)
    check("R4 admin signs in again", b.login(ADMIN_EMAIL, ADMIN_PW))
    b.go(f"/admin/billing/purchase-orders/{pid}", 5)

    # ── B: bill against the PO ───────────────────────────────────────────────────────────────────────────
    b.click("button", "Create bill")
    b.wait_for("!!document.querySelector('[data-testid=pw-po-note]')", 25)
    note = b.js("document.querySelector('[data-testid=pw-po-note]').innerText") or ""
    check("B1 Create bill: lines prefilled from the PO, note says Rs 50,000 left to bill", "₹50,000" in note and "left to bill" in note
          and b.js("document.querySelectorAll('input[aria-label=Description]').length") == 2, note)
    b.fill("Their bill number", f"ABC-UI-{RUN}")
    b.js("(() => {" + b.SET + "document.querySelectorAll('input[aria-label=\"HSN or SAC\"]').forEach(el=>setv(el,'8517')); return true })()")
    b.drain(0.5)
    check("B2 bill total worked out as Rs 50,000.00", "₹50,000.00" in b.text())
    b.shot(f"pw_ui_bill_form_{RUN}")
    b.click("button", "Save & send for approval")
    b.wait_for("/\\/admin\\/billing\\/purchase-bills\\/\\d+$/.test(location.pathname)", 25)
    bid = b.js("Number(location.pathname.split('/').pop())")
    st = sql(f"SELECT Status, BillTotal, PurchaseOrderId FROM TRN_PurchaseBill WHERE PurchaseBillId = {int(bid or 0)}")
    check("B3 bill saved against the PO, waiting for approval", st and st[0][0] == "2" and float(st[0][1]) == 50000 and st[0][2] == str(pid), st)
    before = set(glob.glob(os.path.join(DL, "*.pdf")))
    b.click("button", "Download bill PDF")
    ok, info = pdf_file_ok(wait_download(before))
    check("B4 bill PDF downloads and is a valid PDF", ok, str(info)[:200])
    check("B5 PO is Fully billed once the bill exists", one(f"SELECT COUNT(*) FROM TRN_PurchaseWorkflowEvent WHERE EntityType = 1 AND EntityId = {pid} AND EventType = 'Fully billed'") == "1")

    check("B6 the Finance approver signs in", b.login(fin_email, fin_pw))
    b.go(f"/admin/billing/purchase-bills/{bid}", 5)
    b.click("button", "Approve")
    approved = b.wait_for("document.body.innerText.includes('Approved · Unpaid')", 20)
    check("B7 second person approves: shown as 'Approved · Unpaid'", approved and one(f"SELECT Status FROM TRN_PurchaseBill WHERE PurchaseBillId = {bid}") == "3")

    # ── P: payments ───────────────────────────────────────────────────────────────────────────────────────
    def pay(amount, reference, double=False):
        b.go(f"/admin/billing/purchase-bills/{bid}", 5)
        b.click("button", "Pay this bill")
        b.wait_for(f"!!{MODAL} && !!{MODAL}.querySelector('input[aria-label^=\"Allocate to\"]')", 25)
        b.fill("Pay from", str(bank), MODAL)
        b.fill("Reference / UTR", reference, MODAL)
        b.fill_sel(".modal input[aria-label^='Allocate to']", str(amount))
        b.drain(0.6)
        if double:
            b.js(f"(() => {{ const btn=[...{MODAL}.querySelectorAll('button')].find(x=>x.textContent.startsWith('Pay ')); btn.click(); btn.click(); return true }})()")
        else:
            b.js(f"(() => {{ const btn=[...{MODAL}.querySelectorAll('button')].find(x=>x.textContent.startsWith('Pay ')); btn.click(); return true }})()")
        return b.wait_for("!document.querySelector('.modal')", 25)

    closed = pay(30000, f"UTRUI{RUN}A")
    st, total, paid = bill_state(bid)
    check("P1 Pay Rs 30,000 from the bill: dialog closes, DB Part paid, Rs 30,000 paid", closed and st == 4 and paid == 30000, (closed, st, paid))
    b.go(f"/admin/billing/purchase-bills/{bid}", 5)
    t = b.text()
    check("P2 bill shows 'Partially paid' and Rs 20,000 still to pay", "Partially paid" in t and "₹20,000.00" in t, t[:500])
    closed = pay(20000, f"UTRUI{RUN}B", double=True)
    b.drain(2)
    st, total, paid = bill_state(bid)
    n_live = one(f"SELECT COUNT(*) FROM TRN_VendorPaymentAllocation a JOIN TRN_VendorPayment v ON v.VendorPaymentId = a.VendorPaymentId WHERE a.PurchaseBillId = {bid} AND v.IsReversed = 0")
    check("P3 Rs 20,000 with a double click on Pay: exactly one more payment, bill Paid", closed and st == 5 and paid == 50000 and n_live == "2", (st, paid, n_live))
    b.go(f"/admin/billing/purchase-bills/{bid}", 5)
    check("P4 bill shows 'Fully paid'", "Fully paid" in b.text())
    b.click(".bf-tab", "Payments (2)")
    b.drain(1)
    before = set(glob.glob(os.path.join(DL, "*.pdf")))
    b.click("button", "Receipt")
    ok, info = pdf_file_ok(wait_download(before))
    check("P5 payment receipt downloads from the bill's Payments tab and is a valid PDF", ok, str(info)[:200])
    b.go(f"/admin/billing/purchase-orders/{pid}", 6)
    b.wait_for("!!document.querySelector('[data-testid=pw-po-billing]')", 20)
    t = b.text()
    check("P6 PO detail: Fully billed, bills panel shows the bill paid, no Create bill", "Fully billed" in t and "Fully paid" in t and "Create bill" not in t, t[:400])
    b.shot(f"pw_ui_po_detail_{RUN}")
    b.go("/admin/billing/purchase-orders", 5)
    check("P7 PO list shows 'Fully billed'", b.wait_for(f"[...document.querySelectorAll('tr')].some(r=>r.innerText.includes({json.dumps(po_number)}) && r.innerText.includes('Fully billed'))", 20))
    b.go("/admin/billing/vendor-payments", 5)
    check("P8 Vendor Payments lists both payments with a Receipt button", b.wait_for(f"document.body.innerText.includes('UTRUI{RUN}A') && document.body.innerText.includes('UTRUI{RUN}B')", 20)
          and b.js("[...document.querySelectorAll('button')].filter(x=>x.textContent==='Receipt').length") >= 2)

    # ── S: supplier, dashboard, expenses, layout ───────────────────────────────────────────────────────────
    check("S0 admin signs in again", b.login(ADMIN_EMAIL, ADMIN_PW))
    b.go(f"/admin/billing/suppliers/{sid}", 5)
    b.wait_for(f"document.body.innerText.includes({json.dumps(NAME)}) && document.body.innerText.includes('Outstanding')", 20)
    t = b.text()
    check("S1 supplier detail: contact, GSTIN, total purchase Rs 50,000, paid Rs 50,000, outstanding Rs 0", EMAIL in t and gst in t and "₹50,000.00" in t and "₹0.00" in t, t[:600])
    b.click(".bf-tab", "Payments (2)")
    b.drain(0.8)
    check("S2 supplier detail: payment history", f"UTRUI{RUN}A" in b.text())
    b.click("button", "Delete")
    b.wait_for(f"!!{MODAL}", 10)
    check("S3 supplier delete explains why it is blocked", "cannot be deleted" in (b.js(f"{MODAL}.innerText") or ""))
    b.click(".modal button", "Keep")
    b.shot(f"pw_ui_supplier_{RUN}")
    b.go("/admin/billing/purchase-dashboard", 5)
    b.wait_for(f"!!document.querySelector('option[value=\"{sid}\"]')", 20)
    b.fill("Supplier", str(sid))
    b.wait_for(r"document.querySelector('[data-testid=pw-dashboard-cards]') && document.querySelector('[data-testid=pw-dashboard-cards]').innerText.includes('Total POs\n1\n')", 20)
    cards = b.js("document.querySelector('[data-testid=pw-dashboard-cards]').innerText") or ""
    check("S4 dashboard filtered to the supplier: 1 PO, Rs 50,000 billed and paid, nothing outstanding", "Total POs\n1" in cards and "₹50,000.00" in cards and "Outstanding payables\n₹0.00" in cards, cards)
    b.shot(f"pw_ui_dashboard_{RUN}")
    # Rapid filter changes: only the answer to the last one may stay on screen.
    b.js("(() => {" + b.SET + "const i=[...document.querySelectorAll('input[type=date]')]; setv(i[0],'2000-01-01'); setv(i[1],'2000-01-31'); setv(i[0],''); setv(i[1],''); return true })()")
    b.drain(4)
    cards = b.js("document.querySelector('[data-testid=pw-dashboard-cards]').innerText") or ""
    check("S4b after quick date changes back to no dates, the cards show the last filter (1 PO, Rs 50,000)", "Total POs" + chr(10) + "1" in cards and "₹50,000.00" in cards, cards)
    side = b.js("(document.querySelector('aside')||document.querySelector('nav')||document.body).innerText") or ""
    check("S5 sidebar: a Purchase Management group with Dashboard, Suppliers, Purchase Orders, Purchase Bills, Vendor Payments, Expenses",
          "Purchase Management" in side and all(x in side for x in ("Purchase Orders", "Purchase Bills", "Vendor Payments", "Expenses", "Suppliers")), side[:1500])
    check("S6 the pages are not listed twice and MONEY OUT is gone", side.count("Purchase Orders") == 1 and side.count("Vendor Payments") == 1 and "MONEY OUT" not in side, side[:1500])

    b.go("/admin/billing/expenses", 5)
    b.click("button", "Add expense")
    b.wait_for(f"!!{MODAL} && !!document.querySelector('[data-testid=pw-expense-extras]')", 20)
    for label, value in (("Category", f"PW UI {RUN}"), ("Amount", "590"), ("Description", "Printer paper"), ("Remarks", "purchase-workflow UI test"),
                         ("Vendor", f"Stationery shop PW{RUN}"), ("GST rate", "18"), ("Payment reference", f"UPIUI{RUN}")):
        b.fill(label, value, MODAL)
    b.drain(0.5)
    hint = b.js(f"{MODAL}.innerText") or ""
    b.click(".modal button", "Save")
    b.wait_for("!document.querySelector('.modal')", 20)
    exid = one(f"SELECT ExpenseId FROM TRN_Expense WHERE Category = N'PW UI {RUN}' AND IsDeleted = 0")
    if exid: expenses.append(int(exid))
    det = sql(f"SELECT VendorName, GstRate, GstAmount, PaymentReference FROM TRN_ExpenseDetail WHERE ExpenseId = {int(exid or 0)}")
    check("E1 expense form: vendor typed by hand, GST 18% (Rs 90 of Rs 590 worked out), payment reference saved", "₹90" in hint and det and det[0][0] == f"Stationery shop PW{RUN}"
          and float(det[0][2]) == 90 and det[0][3] == f"UPIUI{RUN}", (det, hint[-300:]))
    b.click("button", "Report")
    b.wait_for("!!document.querySelector('[data-testid=pw-expense-report]')", 20)
    b.fill("Vendor", f"Stationery shop PW{RUN}", MODAL)
    b.drain(1.5)
    b.click(".modal .bf-tab", "By vendor")
    b.drain(0.8)
    rep = b.js(f"{MODAL}.innerText") or ""
    check("E2 expense report filtered by vendor: Rs 590, GST Rs 90, grouped by vendor", "₹590" in rep and "₹90" in rep and f"Stationery shop PW{RUN}" in rep, rep[:400])
    b.shot(f"pw_ui_expense_report_{RUN}")
    b.click(".modal button", "Close")
    b.drain(0.5)
    # Edit the amount: the GST worked out from the rate follows it (Rs 1,180 at 18% -> Rs 180).
    b.go("/admin/billing/expenses", 5)
    b.wait_for(f"[...document.querySelectorAll('tr')].some(r=>r.innerText.includes('PW UI {RUN}') && [...r.querySelectorAll('button')].some(x=>x.textContent.trim()==='Edit'))", 30)
    opened = b.js(f"(() => {{ const row=[...document.querySelectorAll('tr')].find(r=>r.innerText.includes('PW UI {RUN}') && [...r.querySelectorAll('button')].some(x=>x.textContent.trim()==='Edit')); const btn=row && [...row.querySelectorAll('button')].find(x=>x.textContent.trim()==='Edit'); if(!btn) return 'no edit button'; btn.click(); return true }})()")
    b.wait_for(f"!!{MODAL} && {MODAL}.innerText.includes('Edit') && !!document.querySelector('[data-testid=pw-expense-extras]')", 20)
    b.drain(1.5)
    filled = b.fill("Amount", "1180", MODAL)
    b.drain(0.5)
    shown = b.js(f"{MODAL}.innerText") or ""
    b.click(".modal button", "Save")
    b.wait_for("!document.querySelector('.modal')", 20)
    b.drain(1)
    gst_now = one(f"SELECT GstAmount FROM TRN_ExpenseDetail WHERE ExpenseId = {int(exid or 0)}")
    check("E3 editing the expense amount to Rs 1,180 in the form works the GST out again (Rs 180)", gst_now is not None and float(gst_now) == 180, (gst_now, opened, filled, shown[:300]))

    for w in (1366, 390):
        b.viewport(w)
        for path in ("/admin/billing/purchase-dashboard", f"/admin/billing/suppliers/{sid}", f"/admin/billing/purchase-orders/{pid}", f"/admin/billing/purchase-bills/{bid}"):
            b.go(path, 4)
            check(f"L {w} px {path.split('/')[3]}: no page-wide horizontal scroll", no_hscroll(), b.js("document.documentElement.scrollWidth"))
        b.shot(f"pw_ui_{w}_{RUN}")
    b.viewport(1366)
    errors = [ev for ev in b.events if ev[0] in ("exception", "console")]
    check("J no JavaScript errors during the run", not errors, errors[:5])
finally:
    if b: b.close()
    cleanup(admin, suppliers, banks, expenses, users)
    print(f"clean-up done (run {RUN}).", flush=True)

sys.exit(summary("ui_purchase_workflow"))
