# Invoices: create a new invoice, edit an invoice (16 Dec 2026)

Status: installed on local Dev only (16 Dec, user approved): Dev database migrated, the four DLLs swapped
into D:\Regalis\local-dev\api (originals kept in local-dev\replaced-dlls\20261216-before-invoice-edit),
and apply.mjs run on the repo frontend/ that :8080 serves. Not on UAT or production.

## What was asked

Admin Portal → Invoices:

1. **Create New Invoice**: create an invoice by hand, with no quotation.
2. **Edit Existing Invoice**: an invoice raised automatically when a quotation is approved can be edited.
3. **Save Changes**: save the edited invoice.

## Decisions (user, 16 Dec)

- An invoice can be edited **only while no payment has been made**. Once any payment is recorded, the
  invoice is locked, even if that payment is later reversed. After that, a correction means cancelling the
  invoice and raising a new one.
- A new invoice can be billed to an **existing customer** or to a **new person** typed in. For a new person,
  a customer account is created automatically. If the email or mobile is already registered, that account is
  used instead; staff accounts are refused. The person signs in later with Forgot password or Google.
- The customer gets the in-app notice **"Your invoice is ready"** when an invoice is created. Nothing is sent
  when an invoice is edited.

## What the admin sees

Billing & Finance → Invoices:

- **+ New invoice** (permission INVOICE.CREATE) opens the editor at `/admin/billing/invoices?new=1`. The
  editor has these sections:
  - **Bill to**: Existing customer (search, then pick; the GSTIN, billing address and location fill in) or New person.
  - **Invoice details**: date, due date (today + the invoice due days), and place of supply. Typing a GSTIN
    sets the place of supply from it.
  - **Lines**: description, HSN/SAC, qty, period, rate, line discount, GST %.
  - **Discount on the total, TDS, adjustment, notes, terms & conditions**: the terms are pre-filled with the
    standard invoice terms.
  - **Totals**: worked out by the server as you type (`POST /api/invoices/edit-preview`), so the figures
    shown are exactly what gets saved.
- **Edit** (permission INVOICE.EDIT) appears on the list row and on the invoice page while the invoice is
  Due, nothing is paid, and it is not a booking invoice. It opens `/admin/billing/invoices/:id?edit=1`.
  - When saved, the screen shows the new total and "Was ₹…".
  - On a locked invoice, the screen shows the reason and has no Save button.
  - An invoice raised from a quotation stays with that quotation's customer. Its billing details (name,
    GSTIN, address and so on) can still be changed. It keeps printing the standard invoice terms.
- The page description no longer says "corrections are a cancellation, never an edit".

## Rules the server enforces (InvoiceEditService)

- **Maths**: the same as quotations (`QuotationService.ApplyLinesAndTotalsAsync`):
  1. Line amount = qty × period × rate − line discount.
  2. The discount on the total is shared across the lines in proportion; any rounding remainder goes on the last line.
  3. GST is worked out per line: CGST + SGST inside Karnataka (29), IGST outside it.
  4. TDS is taken off the taxable value, then the adjustment is added, then the total is rounded off.
- **Round trip**: every quotation invoice and manual invoice on Dev was put through Edit → preview, and each
  one reproduced every stored figure and line exactly.
- **Input checks**:
  - 1 to 200 lines, each with a description.
  - Qty and rate must be 0 or more; period must be more than 0.
  - GST must be between 0 and 100 %.
  - A line discount cannot be more than the line amount.
  - The state code and the TDS code must be known.
  - The total must be more than 0.
  - A line with qty 0 and rate 0 is printed as a heading.
- **Locked** when any of these is true:
  - the invoice is cancelled or refunded
  - it was raised from a booking, pass or service order
  - PaidAmount is not 0, or the status is Paid or Partially Paid
  - any invoice-payment row exists, reversed or not
  - a cash collection exists that has not been voided
  - a gateway payment exists that succeeded or was refunded
  - a gateway payment is pending and less than 30 minutes old

  The check runs again under a row lock when saving, so two admins cannot save over each other.
- **Records**:
  - Create: next invoice number, audit row `INVOICE_CREATED_MANUAL`, and `INVOICE_CUSTOMER_CREATED` when an
    account was created.
  - Edit: audit row `INVOICE_EDITED` with the before and after figures and lines. For a quotation invoice, a
    note on the quotation's timeline: "Invoice X edited by …; total Rs A -> Rs B".
- **PDF**: generated when opened, so it always shows the current figures. The place of supply comes from the
  invoice's own place of supply first, then from the quotation as before.

## Files

| Part | File |
|---|---|
| DB | `db/migrations/20261216160000_InvoicePlaceOfSupply.sql` (+ `_Rollback.sql`): `TRN_Invoice.PlaceOfSupplyStateCode nvarchar(2) NULL`; can be run more than once safely |
| Backend, new | `backend/src/Regalis.Application/Finance/InvoiceEdit/InvoiceEditContracts.cs` |
| | `backend/src/Regalis.Infrastructure/Services/InvoiceEdit/InvoiceEditService.cs` |
| | `backend/src/Regalis.API/Controllers/InvoiceEditController.cs`: `GET /api/invoices/edit-options`, `GET customer-defaults/{id}`, `GET {id}/edit`, `POST edit-preview`, `POST manual`, `PUT {id}/edit` |
| Backend, existing | `backend/existing-files.diff`: Invoice.cs, InvoiceConfiguration.cs, InvoiceService.cs (PDF), DependencyInjection.cs |
| Frontend | `frontend/apply.mjs`: copies `assets/InvoiceEditor-IE1.js`, patches `BillingMoneyIn-BF1.js`, bumps `sw.js` |
| Tests | `tests/e2e_invoice_edit.py` (API + DB, 51 checks), `tests/ui_invoice_edit.py` (headless Chrome, 28 checks) |

## Install (local Dev)

1. Back up the database, then run the migration.
2. Build the API with the new files and the diff applied: Domain, Application, Infrastructure, API.
3. Stop the API, replace the four DLLs, then start the API.
4. Run `node deploy/invoice-edit/frontend/apply.mjs <frontend dir>`. It can be run more than once safely.

## Test results (16 Dec)

The tests ran first against a test copy (API :83, website :8083), then again after install against
the shared Dev (API :81, website :8080), with the same results both times. Both use the Dev database.

- `e2e_invoice_edit.py`: **51/51**. Covers create (existing customer, new person, matching by email or
  mobile), validation, maths against an independent calculator, edit, a quotation approved → invoice →
  edit, the locks (payment, reversed payment, cancelled, booking), and the PDF.
- `ui_invoice_edit.py`: **28/28** at 1366 px and 390 px, with no script errors.
- Screenshots are in `evidence/` (not in git).

The tests leave cancelled `QA-IE` / `QA-IEUI` invoices and `qa-ie*-…@example.test` customers on Dev.

Run commands:

```
REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/invoice-edit/tests/e2e_invoice_edit.py
PYLIB=<websocket-client dir> REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/invoice-edit/tests/ui_invoice_edit.py
```
