# Tax invoice PDF: HSN/SAC, invoice terms, payment mode and reference, reverse charge (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** the `invoice-pdf-layout` kit first (this kit's `existing-files.diff` is written against the source
after that kit), and every earlier kit the local Dev API carries. This kit changes only the tax invoice PDF.

## What was asked

Four items, approved by the user, on the tax invoice PDF only. Keep the design (fonts, colours, tables,
layout). Do not change any calculation, GST split, total, invoice status, or how invoices and payments are
created or stored. Everything is worked out when the PDF is made, plus two settings.

1. **HSN/SAC**: a new setting `Invoice.DefaultSacCode` = `997212`. Each line prints its own code when it has
   one, else the setting.
2. **Invoice terms instead of quotation terms** for an invoice raised from a quotation.
3. **Payment Mode** and **Reference** rows in the facts table.
4. **Reverse Charge: No** on the place of supply line.

## What the PDF prints now

### 1. HSN/SAC

The HSN/SAC column prints the line's own `HsnSacCode` when it is not blank, else the `Invoice.DefaultSacCode`
setting (blank setting = blank cell, as before). Nothing is written into `TRN_InvoiceLine`. On Dev 472 lines
have no code and 3 lines already carry `997212`.

### 2. Terms and conditions

| Invoice | Prints |
|---|---|
| raised from a quotation (`QuotationId` set) and `Invoice.TermsAndConditions` is not empty | the `Invoice.TermsAndConditions` setting |
| raised from a quotation, setting empty | as before: the invoice's own terms, else the setting |
| any other invoice | as before: the invoice's own terms, else the setting |

`TRN_Invoice.TermsAndConditions` is not changed; the quotation's terms stay on the invoice row.

Dev's `Invoice.TermsAndConditions` was empty, so `db/invoice-terms.sql` sets it (only when it is empty) to the
user's 10 invoice terms. **The text was confirmed by the user on 1 Dec 2026**; online payments print the gateway name (Razorpay), also confirmed:

```
1. Payment must be made within the due date mentioned on the invoice.
2. All prices are in Indian Rupees (INR).
3. Applicable GST and taxes are charged as per government regulations.
4. Payments once made are subject to the agreed refund policy.
5. Any outstanding amount must be cleared within the specified payment period.
6. Late payments may attract additional charges, if applicable.
7. Any billing discrepancies must be reported within 7 days of receiving the invoice.
8. Services will be provided as per the agreed terms and conditions.
9. This invoice is valid only against the specified services.
10. All disputes are subject to the jurisdiction of Bengaluru, Karnataka.
```

Note: by the existing rule ("own terms, else the setting"), every invoice with no terms of its own now prints
these 10 lines too. On Dev that is every non-quotation invoice (none has its own terms). That comes from the
setting, not from a code change.

### 3. Payment Mode and Reference

Two rows after "Paid On" in the facts table, same `Fact()` style. A row is left out when it has nothing to
print. An invoice with `PaidAmount` 0 prints neither.

Where they come from (each a single-table, read-only query):

- **Receipts** (`TRN_InvoicePayment`) of the invoice that are live: not a reversal row (`ReversalOfId` null),
  not reversed, amount above 0. Mode from `Mode`, reference from `Reference` (UTR, UPI id, cheque number).
- **Payments** (`TRN_Payment`) with `InvoiceId` = the invoice, or the invoice's own `PaymentId`, and status
  Success, that no receipt wrote (every receipt also writes a PAY- payment, so it is counted once). Pending,
  failed, cancelled and refunded payments are left out.
  - online gateway payment (`Gateway` not blank and not `Offline` / `Desk`): mode = the gateway name
    (`Razorpay`; `Sandbox` on Dev), reference = `GatewayPaymentId`;
  - any other (wallet, cash at booking or pass sale): mode = the payment method, no reference.

Mode names: Cash, UPI, Bank Transfer, Cheque, Card, Wallet, TDS Credit, Write-off (receipts); Wallet, UPI,
Credit Card, Debit Card, Net Banking, Cash, Other (payments). Several payments: distinct modes joined with ", "
and distinct references joined with ", ", oldest first; more than 3 references print the first 3 and
" +N more".

### 4. Reverse charge

The place of supply line reads `Place Of Supply: Karnataka (29)     |     Reverse Charge: No` (8.5 pt as
before). With no place of supply it reads `Reverse Charge: No` alone (before, the line was left out).

## What the samples print (Dev, after)

| Invoice | Kind | HSN/SAC | Terms, first line | Payment Mode | Reference |
|---|---|---|---|---|---|
| 30337 REG/INV/2026-27/00376 | booking, paid | 997212 | 1. Payment must be made within the due date ... | UPI | UTR71079 |
| 30404 REG/INV/2026-27/00443 | booking, paid from wallet | 997212 | same | Wallet | (no row) |
| 30252 REG/INV/2026-27/00291 | pass (virtual office), paid | 997212 | same | UPI | UPI-VO-65433 |
| 20022 REG/INV/2026-27/00028 | pass, two cash payments | 997212 | same | Cash | (no row) |
| 30416 REG/INV/2026-27/00455 | quotation, paid | 997212 | same (its own "Terms and Condition" no longer prints) | Cash | (no row) |
| 30196 REG/INV/2026-27/00235 | quotation, paid online | 997212 | same | Sandbox | pay_SBXB31AE9877A5A7F |
| 30193 REG/INV/2026-27/00232 | quotation, partially paid (a refunded 500 receipt is left out) | 997212 | same | Sandbox | pay_SBX176B1A53B60369 |
| 30334 REG/INV/2026-27/00373 | pass, two cash receipts | 997212 | same | Cash | (no row) |
| 30369 REG/INV/2026-27/00408 | booking, cancelled, unpaid | 997212 | same | (no row) | (no row) |
| 30344 REG/INV/2026-27/00383 | quotation, unpaid | 997212 | same | (no row) | (no row) |

All ten print `Place Of Supply: Karnataka (29)     |     Reverse Charge: No`. Dev has no invoice whose terms
start "This quotation is valid", and no invoice with more than one reference.

## Judgement calls

- **Gateway payments print the gateway name** as the mode, because the code that creates them always stores
  `PaymentMethod = Upi` before the customer picks a method in the gateway (decompiled `PaymentService`,
  `PassService`); printing "UPI" would be a guess. On Dev that name is "Sandbox"; on the server "Razorpay".
- **TDS Credit and Write-off receipts** count as payment modes: they are how part of the invoice was settled.
- **Gate on `PaidAmount > 0`**: an invoice that shows nothing paid never prints the rows, even if a stray
  payment row points at it.
- The rows appear on any invoice with something paid, whatever its status (paid, partially paid, or a paid
  invoice cancelled later).

## Rules (unchanged)

Items, quantities, rates, CGST/SGST/IGST split, totals, amount in words, status stamp, notes, header, Bill To,
Ship To, bank details and signatures are the same code as before. No invoice, line, receipt or payment row is
written. The check below compares every amount and percentage on each sample, before and after.

## Database

- `db/migrations/20261201110000_InvoiceDefaultSacCode.sql` (+ `_Rollback.sql`): inserts `Invoice.DefaultSacCode`
  = `997212` (group Invoice, string, editable by admin) only if missing. Idempotent.
- `deploy/invoice-pdf-gst-details/db/invoice-terms.sql` (+ `invoice-terms_Rollback.sql`): prints the old value,
  then sets `Invoice.TermsAndConditions` to the 10 lines above (LF between lines) only when it is empty; inserts
  the key if missing. The rollback empties it again only while it still holds exactly these 10 lines.

The API caches settings for 60 s.

## API

No new endpoint and no changed contract. `GET /api/invoices/{id}/pdf` (`INVOICE.PRINT`) is the only path that
makes the tax invoice PDF (see the invoice-pdf-layout README).

## Files

- Backend new (`backend/src`, copy as is):
  - `Regalis.Infrastructure/Reporting/InvoicePdfGstDetails.cs`: record `InvoicePdfGstDetails`
  - `Regalis.Infrastructure/Services/InvoicePdfLayout/InvoicePdfGstDetailsLoader.cs`: default SAC, terms
    override, payment mode and reference (static, read-only; no DI registration)
- Backend existing, `backend/existing-files.diff` (apply by hand after invoice-pdf-layout's diff):
  - `Reporting/InvoicePdfExtras.cs`: one optional parameter `InvoicePdfGstDetails? GstDetails = null`
  - `Services/InvoiceService.cs`: `GetInvoicePdfAsync` adds the details to the extras (2 lines)
  - `Reporting/InvoicePdfGenerator.cs`: terms choice, HSN/SAC cell, two facts rows, place of supply line
- SQL: see Database.
- Tests: `tests/e2e_invoice_pdf_gst_details.py`.
- `deploy/invoice-pdf-layout/tests/e2e_invoice_pdf_layout.py`: its amount pattern `Rupees [^\n]+` also caught
  the new terms line "... Indian Rupees (INR)."; it now matches only the amount in words (`Rupees [A-Z]...`).
- No front-end change.

## Tests (local Dev, 1 Dec 2026)

| Script | Result |
|---|---|
| `tests/e2e_invoice_pdf_gst_details.py` | **100 / 100**: both settings; no token 401; unknown invoice 404; 12 invoices picked from the data (booking paid by UPI receipt, booking paid from wallet, pass paid, quotation paid, quotation paid online, partially paid, two payments, unpaid, unpaid quotation, quotation with its own terms) plus the samples above: PDF 200; SAC on every line without its own code; terms first line by the rule; no quotation terms on a quotation invoice; Payment Mode and Reference equal to what the receipt and payment rows give (worked out again in the test), after Paid On; no rows when unpaid; Reverse Charge on the place of supply line; every amount, percentage and amount in words identical to the PDF from the build before the kit |
| `deploy/invoice-pdf-layout/tests/e2e_invoice_pdf_layout.py` | **71 / 71** (after the pattern fix above; before the fix the 8 amount checks failed only on the extra "Rupees (INR)." terms line) |

Checked by eye as well (PNG renders at 110 dpi, before and after, for the ten samples). Not covered by Dev data:
an invoice with more than 3 references ("+N more"), a Razorpay payment, a line with a code other than 997212,
an invoice with no place of supply.

The tests only read data and send no mail.

```
set PDFLIB=<folder with pymupdf>& set BEFORE_DIR=<folder with <id>-before.txt, optional>
python -I deploy\invoice-pdf-gst-details\tests\e2e_invoice_pdf_gst_details.py
```

(`REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` must be set.)

## Local Dev install (done 1 Dec 2026)

- Backup `RegalisWorkSpace_Dev_20261201_before_invoice_pdf_gst_details.bak` (SQL Server backup folder).
- Compile tree in the session scratchpad (not in the repo): the invoice-pdf-layout tree plus this kit. Before
  installing, the five installed `Regalis.*.dll` were confirmed byte-identical to that tree's previous build.
- DLLs + PDBs copied to `D:\Regalis\local-dev\api` (the replaced ones kept in the scratchpad), API restarted
  from `D:\Regalis\local-dev\api\Regalis.API.exe`, `/health` Healthy.
- `20261201110000_InvoiceDefaultSacCode.sql`, then `deploy\invoice-pdf-gst-details\db\invoice-terms.sql` (each
  run twice; the second run changes nothing).

## Server deploy order (when asked; not done)

1. The invoice-pdf-layout kit must be deployed first.
2. Database: `db/migrations/20261201110000_InvoiceDefaultSacCode.sql`, then, once the user confirms the text,
   `deploy/invoice-pdf-gst-details/db/invoice-terms.sql` (note the OldValue it prints; it changes nothing when
   the server already has invoice terms).
3. In `Regalis-live\backend`: add the two files under `backend/src`, apply `backend/existing-files.diff` by hand
   (3 files). Build and publish the API.
4. Download a paid booking invoice and a quotation invoice PDF and check HSN/SAC, terms, Payment Mode,
   Reference and Reverse Charge.

## Rollback

- API: put back the previous `InvoicePdfGenerator.cs`, `InvoicePdfExtras.cs` and `InvoiceService.cs` and remove
  the two new files, then publish (or put back the previous DLLs).
- Data: `deploy/invoice-pdf-gst-details/db/invoice-terms_Rollback.sql`, then
  `db/migrations/20261201110000_InvoiceDefaultSacCode_Rollback.sql`.
- Dev: restore `RegalisWorkSpace_Dev_20261201_before_invoice_pdf_gst_details.bak` if needed.
