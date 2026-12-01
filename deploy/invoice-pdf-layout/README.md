# Tax invoice PDF: header, Bill To + Ship To, signatures after the terms (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit the local Dev API carries. The compile tree links billing-finance, profile-email,
customer-portal, admin-customer, customer-10, crm, wifi, offers, coupons, quotation-invoice, admin-booking,
quotation-account, quotation-payment, po-last-used-defaults, meeting-room-slots, admin-add-customer and
expiring-bookings. This kit changes only the tax invoice PDF.

## What was asked

Change only the tax invoice PDF (`InvoicePdfGenerator`, `InvoicePdfExtras` and the part of `InvoiceService`
that builds the extras). Keep the design as it is: fonts, colours (#2E75B6 accent, #EAF4FB head fill, #D9DEE3
rules, #6B7280 muted), tables, watermark, totals and stamp. Do not change any calculation, GST split, total,
status, terms choice, note or business rule. Add no other fields. Only three changes:

1. **Header**: logo | company block | PAID/DUE stamp.
2. **Signatures** come after the Terms & Conditions.
3. **Bill To + Ship To** stacked on the left, beside the invoice facts table.

## What the PDF prints now

### 1. Header

One row:

- **Logo** on the left, 68 pt high as before. Its width comes from the image's own proportions (PNG or JPG
  header), at most 200 pt.
- **Company block**, left-aligned, 14 pt to the right of the logo. Each line is printed only if it has a value:
  - company name, bold 12 pt
  - address (8.5 pt)
  - `GSTIN <gstin>` (8.5 pt)
  - one muted line (8.5 pt, #6B7280): `phone  |  email  |  website`, with blank parts left out
- **Status stamp** on the right, unchanged (`Stamp()`: PAID, DUE, PARTIALLY PAID, CANCELLED, REFUNDED).

The "TAX INVOICE" rule row below it is unchanged. The old right-aligned company column is gone; its content is
now in the company block. The header repeats on every page, as before.

Where the values come from:

| Line | Source |
|---|---|
| Name, address, GSTIN | the invoice snapshot (`CompanyName`, `CompanyAddress`, `CompanyGstin`) when it is not empty, else the settings `Company.Name`, `Company.Address`, `Company.Gstin` |
| Phone, email, website | the settings `Company.Phone`, `Company.Email`, `Company.Website` (new, optional) |

On Dev the header prints (all 455 invoices have an empty company address and GSTIN snapshot, so these come from
settings):

```
Regalis WorkSpace
1164, II Floor, Jawaharlal Nehru Road, BEML Layout 3rd Stage, Rajarajeshwari Nagar, Bengaluru, Karnataka 560098, India
GSTIN 29ABOFR7707E1ZR
+91 74833 37555  |  accounts@regalis.co.in  |  regalis.co.in
```

### 2. Signatures

The signature row (Authorized Signature with the company name under it, Receiver Signature) is unchanged, but it
now comes **after** the Terms & Conditions block. It is still `ShowEntire`, so it never splits across pages.
When an invoice has no terms, the row follows the bank details and totals as before.

### 3. Bill To and Ship To

The left column of the row beside the facts table (230 pt, unchanged) holds **Bill To**, then **Ship To**. Both
labels use the old "Bill To" style (9.5 pt). There is about 10 pt between the two blocks.

**Bill To**: same content as before. The only difference is the address:

- the invoice's `BillingAddress` snapshot when it has one;
- else the customer's **current** profile address: `MST_User.Address`, or if that is empty,
  `AddressLine1, AddressLine2, City, State, PostalCode` (blank parts skipped).

**Ship To**: the Regalis centre where the customer booked.

- Location: the booking's (`BookingId`), else the pass's (`CustomerPassId`, or a `TRN_CustomerPass` row whose
  `InvoiceId` is this invoice), else the invoice's `LocationId`.
- Centre name, bold 10.5 pt: `<company name> - <location name>`, or the company name alone when the location
  has the same name.
- Address: the location's `AddressLine1, AddressLine2, City, State, PostalCode` when it has an `AddressLine1`;
  otherwise the company address, because the centre is the registered address. If the company address is empty
  too, the location's `City, State, PostalCode`.
- `For: <customer company>, <contact name>`, or just the contact name (both taken from the invoice snapshot).
- Booked space, muted (#6B7280), like the "mobile | email" line:
  - booking: `Space: <workspace name> (<workspace type>)` and `Booked: 22 Dec 2026, 09:10–10:10 IST` for one
    day, or `Booked: 19 Dec 2026 to 18 Jan 2027` for longer (the same wording as the invoice lines);
  - pass / virtual office: `Plan: <plan name>` and `Valid: <from> to <to>`;
  - quotation invoices and other invoices with no booking or pass link: no space lines.

Everything is worked out when the PDF is made. No new column, no schema change, and no invoice or location row is
changed. Each lookup is a single-table query with `IgnoreQueryFilters`, so an invoice for a customer, location,
workspace or plan that was deactivated later still prints.

## Judgement calls

- **Without a logo** (`Company.LogoPath` empty or the file missing), the company block starts at the left edge.
  The old fallback printed the company name in 16 pt where the logo goes; keeping that would print the name
  twice. Dev's `Company.LogoPath` points to the production path, so Dev normally prints without a logo (see the
  check PNGs).
- **Ship To centre name** uses the header's company name (the invoice snapshot first, then `Company.Name`), so the
  header and Ship To always agree. Both are "Regalis WorkSpace" on Dev.
- **Profile address**: `MST_User.Address` comes first because it is the full composed address (it includes the
  country). The structured parts are used only when `Address` is empty.
- **"For:"** joins company and contact with ", ".
- The booking and pass lines carry the labels `Space:`, `Booked:`, `Plan:` and `Valid:`, and use the muted
  colour.
- The header row's elements are vertically centred: block and stamp line up with the middle of the logo.

## Rules (unchanged)

The items table, the CGST/SGST/IGST split, the totals (sub total, discount, taxes, TDS, adjustment, round off,
total, payment made, balance due), the amount in words, the notes ("Thank you ..." text), the terms choice
(invoice terms, else `Invoice.TermsAndConditions`), place of supply, bank details, watermark, footer and stamp
are the same code as before. The check below compares every amount and percentage on each sample, before and
after.

## Database

- `db/migrations/20261201090000_CompanyWebsiteSetting.sql` (+ `_Rollback.sql`): inserts the optional
  `Company.Website` setting (group Company, string, editable by admin) **empty**, only if it is missing.
  Idempotent.
- `deploy/invoice-pdf-layout/db/company-details.sql` (+ `company-details_Rollback.sql`): sets
  `Company.Address`, `Company.Gstin`, `Company.Phone` and `Company.Website`. It prints the old values first and is
  idempotent. The rollback empties those four keys (what Dev had). It does not change `Company.Name` or
  `Company.Email`. No invoice row and no `MST_Location` row is touched.

Values **confirmed by the user on 1 Dec 2026**:

| Key | Value |
|---|---|
| Company.Name | Regalis WorkSpace (unchanged) |
| Company.Address | 1164, II Floor, Jawaharlal Nehru Road, BEML Layout 3rd Stage, Rajarajeshwari Nagar, Bengaluru, Karnataka 560098, India |
| Company.Gstin | 29ABOFR7707E1ZR |
| Company.Phone | +91 74833 37555 |
| Company.Email | accounts@regalis.co.in (unchanged) |
| Company.Website | regalis.co.in |

The API caches settings for 60 s, so a change shows on PDFs within a minute.

Note: issued invoices whose company snapshot is empty (all of them on Dev) print the address and GSTIN from the
settings at the time the PDF is made. Invoices raised after this keep whatever the issuing code snapshots; this
kit does not change the snapshot code.

## API

No new endpoint and no changed contract. `GET /api/invoices/{id}/pdf` (`INVOICE.PRINT`) returns the new layout.
That is the only code path that makes the tax invoice PDF: `InvoicesController.GetPdf` ->
`InvoiceService.GetInvoicePdfAsync` -> `InvoicePdfGenerator.Generate` (found by decompiling). No email attaches
it, and `TRN_Invoice.PdfPath` is never written or read for invoices (only quotations cache a PDF file). So
download, customer portal and admin portal all get the same extras.

## Files

- Backend new (`backend/src`, copy as is):
  - `Regalis.Infrastructure/Reporting/InvoicePdfParties.cs`: records `InvoicePdfCompanyBlock`,
    `InvoicePdfShipTo`, `InvoicePdfParties`
  - `Regalis.Infrastructure/Services/InvoicePdfLayout/InvoicePdfPartiesLoader.cs`: works out the header block,
    Bill To address and Ship To (static, read-only; no DI registration)
- Backend existing, `backend/existing-files.diff` (apply by hand; match on context, not line numbers):
  - `Reporting/InvoicePdfExtras.cs`: one optional parameter `InvoicePdfParties? Parties = null` at the end
  - `Services/InvoiceService.cs`: `GetInvoicePdfAsync` adds the parties to the extras (2 lines)
  - `Reporting/InvoicePdfGenerator.cs`: header row, Bill To address + Ship To, signature row moved after the
    terms, `LogoWidth` helper
- SQL: see Database.
- Tests: `tests/e2e_invoice_pdf_layout.py`.
- No front-end change.

## Tests (local Dev, 1 Dec 2026)

| Script | Result |
|---|---|
| `tests/e2e_invoice_pdf_layout.py` | **71 / 71**: no token 401; unknown invoice 404; for 8 invoices (booking paid, monthly booking due, pass REG/INV/2026-27/00036 cancelled, pass paid, quotation paid with a snapshot address, quotation cancelled with 3 lines and terms, invoice with no link, pass due): PDF 200; header name, GSTIN and contact line; Bill To before Ship To; centre and "For:"; Space/Booked for bookings; Plan/Valid for passes; signatures after the terms; and every amount, percentage and "Rupees ..." text identical to the PDF from the build before the kit |

Checked by eye as well (PNG renders at 110 dpi): all 8 samples before and after, with a logo; one long-terms
invoice (40 clauses through a temporary `Invoice.TermsAndConditions` value, set back to empty afterwards).
Both versions run to 2 pages; after the change the signature row comes after clause 40 on page 2, whole. Also
checked: one PDF with the company settings still empty (the contact line shows the email only, and Ship To shows
"Bangalore, Karnataka"), and one without a logo. A sorted text diff of two samples shows only added lines (header
address, GSTIN, contact line, Ship To block).

The tests only read data and send no mail.

```
set PDFLIB=<folder with pymupdf>& set BEFORE_DIR=<folder with <id>-before.txt, optional>
python -I deploy\invoice-pdf-layout\tests\e2e_invoice_pdf_layout.py
```

(`REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` must be set.)

## Local Dev install (done 1 Dec 2026)

- Backup `RegalisWorkSpace_Dev_20261130_before_invoice_pdf_layout.bak` (SQL Server backup folder).
- Compile tree in the session scratchpad (not in the repo): a copy of the admin-add-customer tree, rebased on the
  expiring-bookings changes so that the installed DLLs of 1 Dec 07:34 were rebuilt with nothing lost, plus this
  kit. Before installing, the five installed `Regalis.*.dll` were confirmed to be byte-identical to that baseline
  build.
- `Regalis.API/Application/Domain/Infrastructure/Shared` DLLs + PDBs copied to `D:\Regalis\local-dev\api` (the
  replaced ones are kept in the scratchpad), API restarted from `D:\Regalis\local-dev\api\Regalis.API.exe`,
  `/health` Healthy.
- `20261201090000_CompanyWebsiteSetting.sql`, then `deploy\invoice-pdf-layout\db\company-details.sql` (each run
  twice; the second run changes nothing).
- During the checks, `Company.LogoPath` was pointed at the local `brand\regalis-logo.png` and
  `Invoice.TermsAndConditions` was given a long test text for a short time. Both are back to their earlier values.

## Server deploy order (when asked; not done)

1. Database: `db/migrations/20261201090000_CompanyWebsiteSetting.sql`, then
   `deploy/invoice-pdf-layout/db/company-details.sql` (note the OldValue rows it prints).
2. In `Regalis-live\backend`: add the two files under `backend/src`, apply `backend/existing-files.diff` by hand
   (3 files). Build and publish the API.
3. Download any invoice PDF (Admin > Payments / Invoices, or the customer portal) and check the header, Bill To,
   Ship To and the signatures. Check that `Company.LogoPath` points to the logo on that server.

## Rollback

- API: put back the previous `InvoicePdfGenerator.cs`, `InvoicePdfExtras.cs` and `InvoiceService.cs` and remove
  the two new files, then publish (or put back the previous DLLs). Nothing else depends on them.
- Data: `deploy/invoice-pdf-layout/db/company-details_Rollback.sql` (empties the four values; on a server where
  they had values before, restore those instead), then
  `db/migrations/20261201090000_CompanyWebsiteSetting_Rollback.sql` (deletes `Company.Website`). The old layout
  prints the company address and GSTIN only from the invoice snapshot, so the settings values have no effect on
  it.
- Dev: restore `RegalisWorkSpace_Dev_20261130_before_invoice_pdf_layout.bak` if needed (it was taken before any of
  this kit's SQL).
