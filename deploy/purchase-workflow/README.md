# Purchase Management: the connected purchase workflow (3 Dec 2026)

Local Dev only. Not on UAT or production. Not committed.

Supplier → purchase order → PDF + email → bills against the PO (by amount) → bill approval → vendor payments
(full, partial, several) → receipts, plus a purchase dashboard and the expense extras. It builds on
deploy/billing-finance (bills, vendor payments, supplier tax profile), deploy/purchase-orders,
po-last-used-defaults and po-shipping-label (PO form, PDF), and the Billing & Finance expense screen (EX3).

## Gap list: what the audit found before building (Dev, 3 Dec 2026)

Found by clicking through every page in headless Chrome as the admin, calling every API, and decompiling
`D:\Regalis\local-dev\api` (marked *decompiled*).

| # | Area | What was there | Gap |
|---|---|---|---|
| 1 | Menu | Dev has no "Purchase Management" section. The five pages are under Billing & Finance → MONEY OUT: Purchase Orders, Purchase Bills, Vendor Payments, Expenses, Suppliers. Every route renders; every API answers 200; no 404s; no JavaScript errors. | No purchase dashboard. |
| 2 | PO email | "Send to supplier" only sets the status to Sent and tells the user to download the PDF (`POST /purchase-orders/{id}/send` changes the status and nothing else, *decompiled*). | **Emailing the PO to the supplier did not exist.** |
| 3 | PO status | Draft, Pending approval, Approved, Sent, Partially received, Received, Cancelled. | No Partially / Fully Billed; a PO never reflected its bills. |
| 4 | Bills vs PO | `PurchaseBillService.SaveAsync` checks only that the PO exists and has the same supplier (*decompiled*). | Nothing stopped bills adding up to more than the PO; a bill could be saved against a Draft or Pending PO through the API. |
| 5 | PO cancel | Refused only after goods were received. | A PO with bills could be cancelled. |
| 6 | Bill prefill | `GET /purchase-bills/from-po/{id}` copies quantity × rate (*decompiled*). | Line discounts, the PO discount and adjustments were lost, so a discounted PO's bill did not match the PO. |
| 7 | PO edit | Draft only. | The brief wants Draft **and** Pending approval editable. |
| 8 | PDFs | PO PDF only. A bill only has the supplier's uploaded file. | No purchase bill PDF, no payment receipt PDF. |
| 9 | Payment status | Bill statuses Approved / Part paid / Paid; when overdue the badge showed only "Overdue". | Not shown as Unpaid / Partially paid / Fully paid with an overdue flag. |
| 10 | Vendor payments on Dev | Every payment needs a "Pay from" bank account (or petty cash in cash mode). **Dev has no bank account** (MST_BankAccount empty). | Payments could not be recorded on Dev at all - a data gap, not a code gap. The dialog now says so. |
| 11 | Double submission | Overpaying a bill was already refused. | No guard against the same payment being posted twice. |
| 12 | Bill approval | A bill above `Bill.ApprovalLimit` (25,000) waits for BILL.APPROVE by someone **other than the person who entered it**; at or below it is approved automatically. | Kept (brief: keep the approval step). A single admin cannot finish the ₹50,000 example alone. |
| 13 | HSN | A bill line with GST needs an HSN/SAC code; PO lines often have none. | Kept; the user types it on the bill. |
| 14 | Suppliers | Add / edit / delete, PAN in the supplier dialog, delete refused with POs (service) or bills / payments (billing-finance interceptor). | No supplier detail view with its POs, bills, payments and totals. |
| 15 | Expenses | Add / edit / delete, receipts, approval, date and category filters, charts, CSV. | No GST, no vendor typed by hand, no payment reference, no vendor filter or report. (The category list is empty on Dev only because Dev has no expenses.) |
| 16 | History | PO status history and bill events existed. | No history of a payment of its own; no record of a PO being billed or emailed. |

## Decisions (from the brief, plus mine where it was silent)

- **PO approval (user decision):** anyone who can edit POs may approve. On Dev every role with PURCHASE.EDIT
  already has PURCHASE.APPROVE; the migration grants it where missing. No new permission.
- **Partial billing by amount (user decision):** a PO is billed against its value **before TDS** = taxable value + GST
  + adjustment (TDS is held back when the bill is paid, so a bill total never includes it; user confirmed 3 Dec).
  Every bill that is not cancelled or **rejected** counts, drafts and bills awaiting approval included (user decision,
  3 Dec: a rejected bill stops counting; re-submitting it checks the cap again). Not billed → Partially billed (> 0) → Fully billed
  (= value), recomputed on every bill save, cancel, reject and re-submit.
- **PO status:** the PO's own status is unchanged (receiving goods depends on it). The billing status is worked out
  from the bills, never stored, and shown in place of Approved / Sent once anything is billed; Cancelled always wins.
  Partially received / Received stay (they were already there).
- **Bill approval (user decision, confirmed 3 Dec):** kept exactly as it was (₹25,000 limit + second person). Payment status reads Unpaid /
  Partially paid / Fully paid from approval on, with the overdue flag next to it. Only approved bills are payable
  (existing rule).
- **Paid** = cash + TDS allocated to the bill by payments that were not reversed (existing definition).
- **Email:** through the existing mail dispatcher (Microsoft Graph, else SMTP; it fails loudly). The PO PDF is
  attached; an approved PO is then marked Sent (a checkbox, on by default).
- **Double submission:** the payment dialog sends one idempotency key per payment, and makes a new one whenever
  supplier, date, mode, account, reference, amount or bills change; a repeated key with the same payment returns the
  first payment, the same key with a different payment is refused (409 `IDEMPOTENCY_KEY_REUSED`). Independently, the same payment (supplier, date, amount, mode, reference, bills) by the same person within
  `Purchase.DuplicatePaymentWindowSeconds` (60, a setting) is refused with 409, on the old endpoint too.
- **Expense GST** is the GST included in the amount; with a rate it is worked out as amount × rate / (100 + rate),
  and worked out again whenever the amount changes (any path, including the old `PUT /api/expenses/{id}`). A GST
  amount typed by hand is kept until the amount changes.
- **PO GST rates:** a PO line must carry one of `Purchase.GstRateOptions` (0, 5, 12, 18, 28 on Dev), all inside the
  0-28% a bill line accepts, so every PO line can be billed (`PO_GST_RATE`).
- **Sidebar (user decision, 3 Dec):** Finance → **Purchase Management** (group, after Billing & Finance) → Dashboard,
  Suppliers, Purchase Orders, Purchase Bills, Vendor Payments, Expenses; moved out of Billing & Finance → MONEY OUT (the
  band disappears when empty). Routes and permissions unchanged.

## Coverage, item by item

| Brief | Where | What it does |
|---|---|---|
| 1 Suppliers | Suppliers list (View), `/admin/billing/suppliers/:id` | detail: contact, email, mobile, address, GSTIN, PAN; POs, bills, payments; total purchase (PO value), billed, paid, outstanding, overdue; Delete explains why it is refused (existing server rules: POs, bills, payments) |
| 2 POs | PO list + detail + form | billing status in the list and detail; "Bills against this PO" panel (billed, left, outstanding, bills, history); **Email to supplier**; Create bill hidden when nothing is left; Pending POs editable (they stay Pending); cancelling a PO with live bills refused |
| 3 Bills | bill form + detail | PO picker shows what is left and hides fully billed POs; lines prefilled from the PO with discounts in the rate, scaled to what is left or to a typed %; note with PO value / billed / left; server refuses over-billing and bills on unapproved POs; **Download bill PDF**; payment status + overdue flag; existing attachments and duplicate check unchanged |
| 4 Payments | vendor payment dialog, Vendor Payments, bill Payments tab, supplier Payments tab | idempotency key + duplicate window; overpayment refused (existing); **Receipt** PDF per payment; reversal (existing) restores balance and status; history (Recorded / Reversed) |
| 5 Expenses | expense form + Report | vendor typed by hand (when no supplier), GST rate / amount, payment reference; Report: date, category, supplier, vendor filters; totals by category, vendor, month, with GST |
| 6 Worked example | tests A and U | see Tests |
| 7 Dashboard | `/admin/billing/purchase-dashboard` (menu: Purchase Management → Dashboard) | Total POs, PO value, bills, billed, paid, outstanding, expenses, overdue bills; date range + supplier; suppliers by outstanding; overdue list |
| 8 History, validation, permissions, theme, mail | everywhere | `TRN_PurchaseWorkflowEvent`; typed exceptions with clear messages; every action behind its existing permission; existing components and tokens; mail only to the local SMTP sink in the tests |

Dashboard figures: POs by PO date (not cancelled); bills by bill date, counted once approved (approved, part paid,
paid, on hold), bills awaiting approval shown apart; paid = live payments (cash + TDS) by payment date; expenses =
net of adjustments by expense date; outstanding and overdue as of today. The supplier filter applies to all of them.

## Where it differs from the brief

- The pages keep their `/admin/billing/...` routes; the PO, bill, payment and expense pages still say "Billing &
  Finance" in their breadcrumb (only the two new pages say "Purchase Management").
- A vendor payment still needs a "Pay from" bank account (or petty cash, cash only): an existing rule that bank
  matching depends on. The brief's field list does not mention it. Dev has no bank account; the tests add one.
- A bill above ₹25,000 must be approved by a second person (existing rule, kept by the brief's decision).
- The expense list itself has no vendor filter; vendor filtering and the totals are in the Expenses → **Report**
  dialog. The list keeps its existing filters so its charts and totals stay consistent.
- The supplier detail page has no edit form of its own; editing stays in the Suppliers list dialog.
- Editing a Pending PO is three saves (back to Draft, the existing edit, back to Pending), not one transaction,
  because the existing edit opens its own transaction. If the edit is refused, the PO is put back to Pending.

## Database

`db/migrations/20261203120000_PurchaseWorkflow.sql` (rollback `..._Rollback.sql`), idempotent, one transaction:

- `TRN_PurchaseWorkflowEvent` (append-only history), `TRN_VendorPaymentRequest` (idempotency keys, unique),
  `TRN_ExpenseDetail` (1:1 side table of TRN_Expense). No new column on an existing table, no trigger.
- `MST_AppSetting Purchase.DuplicatePaymentWindowSeconds = 60` (group Bill; 0 turns the check off).
- `TRN_VendorPaymentRequest.RequestHash` (added if missing): the fingerprint of the payment a key was used for.
- `MST_Menu ADM_PURCHASE` "Purchase Management" (Finance section, permission PURCHASE.VIEW, route = its Dashboard),
  to every role that sees one of its pages; `ADM_FINANCE_PURCHASE_DASHBOARD` "Dashboard" (BILL.VIEW, roles with
  BILL.VIEW); Suppliers, Purchase Orders, Purchase Bills, Vendor Payments, Expenses moved under it (orders 10-60).
  The rollback moves them back to Billing & Finance (orders 50-58) and removes both new rows; rollback → migration →
  migration was run on a copy of Dev and gave the same menu each time.
- PURCHASE.APPROVE for every role with PURCHASE.EDIT (0 rows on Dev).

Applied on Dev after a backup: `RegalisWorkSpace_Dev_20261203_before_purchase-workflow.bak` (SQLEXPRESS2025 Backup
folder). Run twice: the second run changes nothing.

## API (`api/purchase-workflow`, staff only)

| Verb, route | Permission | |
|---|---|---|
| GET `purchase-orders/billing?ids=` | PURCHASE.VIEW | billed / left / status of several POs |
| GET `purchase-orders/{id}/billing` | PURCHASE.VIEW | + bills and history |
| GET `purchase-orders/{id}/bill-prefill?share=` | BILL.CREATE | PO lines for a bill (discounts in the rate), scaled |
| PUT `purchase-orders/{id}` | PURCHASE.EDIT | edit a Draft or Pending PO |
| POST `purchase-orders/{id}/email` | PURCHASE.APPROVE | email the PDF; marks an approved PO Sent |
| GET `suppliers/{id}/overview` | SUPPLIER.VIEW | supplier, totals, POs, bills, payments |
| GET `purchase-bills/{id}/pdf` | BILL.VIEW | purchase bill PDF |
| POST `vendor-payments` | BILL.PAY | the existing posting + idempotency key |
| GET `vendor-payments/{id}/history`, `/receipt` | BILL.VIEW | history; receipt PDF |
| GET `dashboard?from&to&supplierId` | BILL.VIEW | purchase dashboard |
| GET `expenses/details?ids=`, `expenses/report` | EXPENSE.VIEW | expense extras; report |
| PUT `expenses/{id}/details` | EXPENSE.CREATE (+ EXPENSE.EDIT for someone else's expense) | save the extras |

The rules that must hold on every write path live in `PurchaseWorkflowInterceptor` (a save-changes interceptor,
like BillingFinanceRulesInterceptor): bills against a PO (approved PO, same supplier, never above its value), no
cancelling a PO with live bills, the duplicate-payment window, and the history rows. So the existing endpoints
(`POST/PUT /api/purchase-bills`, `POST /api/purchase-orders/{id}/cancel`, `POST /api/vendor-payments`) follow them too.
New error codes: `PO_OVERBILLED`, `PO_NOT_BILLABLE`, `PO_OTHER_SUPPLIER`, `PO_HAS_BILLS`, `PO_FULLY_BILLED`,
`PO_NOT_EDITABLE`, `PO_NOT_APPROVED`, `PO_GST_RATE`, `NO_SUPPLIER_EMAIL`, `EMAIL_FAILED`, `DUPLICATE_PAYMENT` (409),
`PAYMENT_IN_PROGRESS` / `IDEMPOTENCY_KEY_REUSED` (409), `BAD_RANGE`.

## Files

- New backend (`backend/src`, copy as they are):
  - `Regalis.Domain/Entities/Finance/PurchaseWorkflow/PurchaseWorkflowEntities.cs`
  - `Regalis.Application/Finance/PurchaseWorkflow/PurchaseWorkflowContracts.cs`
  - `Regalis.Infrastructure/Persistence/Configurations/PurchaseWorkflowConfigurations.cs`
  - `Regalis.Infrastructure/Persistence/Interceptors/PurchaseWorkflowInterceptor.cs`
  - `Regalis.Infrastructure/Services/PurchaseWorkflow/*.cs` (service in 6 partial files, rules, PDFs, registration)
  - `Regalis.API/Controllers/PurchaseWorkflowController.cs`
- **Existing file edit** (`backend/existing-files.diff`, apply by hand): `Regalis.Infrastructure/DependencyInjection.cs`,
  3 lines - one `using`, `provider.GetRequiredService<PurchaseWorkflowInterceptor>()` appended to
  `dbOptions.AddInterceptors(...)`, and `services.AddPurchaseWorkflow();` after `services.AddBillingFinance();`.
  Nothing else in the existing source changes. The code uses `QuotationMailDispatcher` (deploy/quotation-invoice) and
  the Billing & Finance entities, so both kits must be on the server first.
- Frontend (`frontend/apply.mjs`, idempotent, LF/CRLF, stops on a missing anchor; already run on the repo `frontend/`):
  copies `assets/PurchaseWorkflow-PW1.js`; patches `index-DI5X4c9f.js` (5 edits: 2 routes/loaders, 3 sidebar), `AdminPurchaseOrderPages-C1FTHC0p.js`
  (13), `BillingPayables-BF1.js` (18), `AdminExpensesPage-EX3.js` (5); sw.js revision `purchase-workflow-1` for those
  files (BillingPayables and EX3 had no precache entry; they get one). Run it after billing-finance,
  po-last-used-defaults and booking-detail-link.
- Tests: `tests/pw_common.py`, `tests/pw_browser.py`, `tests/e2e_purchase_workflow.py`, `tests/ui_purchase_workflow.py`,
  `tests/purchase-workflow.test.mjs`.

## Tests (3 Dec 2026, local Dev, mail to the SMTP sink on 127.0.0.1:2525)

| Suite | Result |
|---|---|
| `python -I tests/e2e_purchase_workflow.py` | **89/89** |
| `python -I tests/ui_purchase_workflow.py` (1366 + 390 px) | **40/40** |
| `node --test tests/purchase-workflow.test.mjs` | 5/5 |
| `node --test frontend/tests/` | 24/24 |

Env: `REGALIS_ADMIN_EMAIL`, `REGALIS_ADMIN_PASSWORD`, `SMTP_SINK_DIR` (the sink's folder; required), `PDFLIB` (pypdf,
optional), `PYLIB` (websocket-client, UI), `SHOTS_DIR`, `RG_CHROME_PROFILES` (optional).

- **e2e** - A: the worked example through the API with the numbers checked in the database (₹50,000 PO, PDF, email in
  the sink with the PDF attached, over-billing refused and nothing saved, bill → Fully billed PO, the person who entered
  it cannot approve, a second person approves, ₹30,000 → Part paid / ₹20,000 outstanding). B: same key replayed,
  identical payment refused on the new and the old endpoint, partial payments, reversal restores balance and status,
  overpayment refused and its key freed, ₹20,000 → Paid, receipts (also of a reversed payment), history, PO cancel
  refused. C: two bills on one PO by share (40% + 60%), third bill refused, editing a draft bill past the value refused,
  cancelling a bill → Partially billed again, history, cancel PO after its bills, no bill on a draft PO, Pending PO
  edited and still Pending (old edit still refuses it), approved PO not editable, list statuses. D: supplier overview
  totals, delete refused, dashboard with supplier and date filters, Finance can open it, bad range. E: expense extras,
  GST over the amount refused, report by vendor / category / date. F: a bill without a PO and nine existing list
  endpoints unchanged.
- **UI** - the worked example in the real screens: supplier created in the New supplier dialog; PO built in the PO form
  (supplier picked, two lines, ₹50,000.00), submitted, approved, PDF downloaded, emailed (To prefilled; mail in the
  sink) and Sent; Create bill (prefilled, note "₹50,000 left to bill", HSN typed, ₹50,000.00), sent for approval, bill
  PDF downloaded; a Finance user approves ("Approved · Unpaid") and pays ₹30,000 ("Partially paid", ₹20,000 still to
  pay) then ₹20,000 with a **double click on Pay** (exactly one payment, "Fully paid"); receipt downloaded; PO shows
  Fully billed, no Create bill, list says Fully billed; supplier page and dashboard numbers; expense with vendor / GST
  (₹90 of ₹590 worked out) / reference and the report; no horizontal scroll at 1366 and 390 px; no JavaScript errors.

Not changed by this kit but affected: `deploy/booking-detail-link/tests/booking-detail-link.test.mjs` now fails 2 of
its static checks because they pin the sw.js revision of `index-DI5X4c9f.js` / `index.html` (this kit bumps them),
the same known pattern as earlier kits. `booking-start-end-popup.test.mjs` already failed 1 before this kit.

**Test data.** Each run makes its own supplier `ABC Technologies PW<run>` (`PW<run>` / `PWUI<run>` codes), a bank
account `PW<run>`, POs, bills, payments, one expense and a temporary Finance user `pw-*-<run>@example.test` (random
password, never stored). Clean-up reverses the live payments, cancels the bills and POs and soft-deletes all of it.
On Dev after the runs: suppliers 28-33, bank accounts 1-6, users 40394-40399, expenses 1-5 are soft-deleted; POs
REG/PO/2026-27/00029-00038, bills REG/PB/2026-27/00002-00011 and payments REG/VP/2026-27/00001-00012 are cancelled /
reversed and soft-deleted; those numbers stay used. 49 `TRN_PurchaseWorkflowEvent` and 12 `TRN_VendorPaymentRequest`
rows stay (history).

## Deploy to UAT / production (when asked; not done)

1. Billing & Finance and quotation-invoice must already be deployed.
2. Database: back up, then run `20261203120000_PurchaseWorkflow.sql`.
3. Server source: copy `backend/src/**`, apply `backend/existing-files.diff` by hand, build, deploy the API.
4. Frontend: `node deploy/purchase-workflow/frontend/apply.mjs <site frontend>`.
5. Add a bank account under Bank Accounts if there is none, or vendor payments can only be made from petty cash.
6. Check: a PO → Email to supplier → Create bill → approve (second person) → pay part, then the rest; the PO shows
   Fully billed and the bill Fully paid; Finance → Purchase Management holds the six pages and MONEY OUT is gone.

## Rollback

API: previous build. Frontend: restore the four chunks and `sw.js` from git, delete `PurchaseWorkflow-PW1.js`, bump the
sw.js revisions. Database: `20261203120000_PurchaseWorkflow_Rollback.sql` (drops the three tables - the history and the
expense extras are lost; PURCHASE.APPROVE grants are left).
