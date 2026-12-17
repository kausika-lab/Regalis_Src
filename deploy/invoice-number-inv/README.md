# Invoice numbers: INV-000005, INV-000006, ... (16 Dec 2026)

Deployed straight to production on 16 Dec 2026 (UAT skipped, on request). Tested on a copy of production first.

## What was asked

New invoices get the next number after the latest `INV-` invoice (INV-000004 at the time): INV-000005, INV-000006, ...
Read from the database, not hard-coded; no duplicates; works when invoices are deleted; existing invoices untouched.

## How numbers were made before

Every invoice (bookings, passes, quotation conversion, advance / deposit invoices from the Invoices screen) takes its
number from `NumberSequenceService.NextAsync("Invoice")`: one atomic `UPDATE MST_NumberSequence ... OUTPUT` on the
latest Invoice row, formatted `{Prefix}/{FinancialYear}/{n:D5}` = `REG/INV/2026-27/00052`. A row without a financial
year is formatted `{Prefix}{n:D6}`. The `INV-` numbers on production were set by hand.

## The change

- **Database** (`db/migrations/20261216120000_InvoiceNumberInv.sql`): the Invoice sequence row gets Prefix `INV-`, no
  financial year, and its counter set to the highest `INV-` number already on an invoice (deleted invoices included).
  The old values are kept in `MST_AppSetting` `Invoice.NumberSequenceBefore` for the rollback.
- **API** (`backend.diff`, `NumberSequenceService` + `SeedCatalogue`): for the Invoice key, the sequence row is locked
  (`UPDLOCK, HOLDLOCK`), then the next number is `max(counter, highest INV- number on any invoice) + 1`. So a number
  typed onto an invoice by hand is continued from, never issued twice, and a deleted invoice's number is never reused.
  The seed catalogue now seeds the Invoice sequence as `INV-` without a year, so the seeder (off on production) does
  not add a `REG/INV/{FY}` row, and no new series starts on 1 April.
- Unchanged: existing invoices, receipts, quotation / PO / other numbers, the Invoices screen and PDFs.
- `UX_Invoice_Number` (unique, all rows) remains the last guard against a duplicate.

## Tests (`tests/invoice-number.mjs`, on `RegalisWorkSpace_PRODTEST_INV`, a copy of production, API on :5099)

12/12: next is INV-000005 then INV-000006; after deleting INV-000006 the next is INV-000007; after a hand-set
INV-000020 the next is INV-000021; 5 invoices raised in parallel get INV-000022..26 with no duplicates; existing
invoices keep their numbers; Invoices screen search finds the new number; the invoice PDF renders; quotation
numbers keep their format. On the copy, customer emails were replaced and customer email was switched off.

## Rollback

Restore `Regalis_Prod_backup_20261216_1302_invoice_number\api` over `Regalis_Prod\api`, run
`20261216120000_InvoiceNumberInv_Rollback.sql`, restart the pool. INV- invoices issued meanwhile keep their numbers.
