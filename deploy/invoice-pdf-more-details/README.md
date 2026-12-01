# Tax invoice PDF: bank details, centre address, customer state, units and service period (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** the `invoice-pdf-layout` and `invoice-pdf-gst-details` kits first (this kit's `existing-files.diff` is
written against the source after both), and every earlier kit the local Dev API carries. This kit changes only
the tax invoice PDF, plus four settings and one location row.

## What was asked

Four items, approved by the user, on the tax invoice PDF. Keep the design (fonts, colours, tables, layout). Do
not change any calculation, GST split, total, status, or how invoices are created or stored. Everything is worked
out when the PDF is made, from settings and data. When a value is not known, nothing is printed.

1. **Bank details** (supplied by the user on 1 Dec 2026; a Current account).
2. **Centre address**: the RR Nagar centre's address is the company address (confirmed by the user).
3. **Customer state** under Bill To: `State: Karnataka (29)`.
4. **Unit** under each quantity, and the **service period** of quotation lines when it is stored.

## What the PDF prints now

### 1. Bank details

The generator already had a full-width bank strip below the totals. It is left out while
`Company.BankAccountNumber` is blank, which it was on Dev. `db/bank-details.sql` sets the four values.

**Where it prints (the user's choice, 1 Dec 2026):** the full-width strip is removed. The bank details now sit in
the empty left column beside the totals, under the note ("Thank you for the payment." / "Raised from quotation
..."), 8 pt below it. One item per line, same fonts and colours as the old strip ("BANK DETAILS"
SemiBold; the other lines 8.5 pt):

```
BANK DETAILS
Regalis Workspace
Current Account No: 059963200001877
IFSC Code: YESB0000599
Branch: Yes Bank
```

Each line is printed only when its setting is not blank; the block is left out while the account number is
blank. "Current" comes from the new optional setting `Company.BankAccountType`. When it is blank or missing,
the line reads "Account No:" as before.

Why it moved: as a full-width strip it made the signature row (kept whole) move alone to page 2 on most
one-item invoices. Beside the totals it uses no extra height.

### Smaller vertical gaps (the user's choice, 1 Dec 2026)

Even with the bank details beside the totals, the extra State line pushed the signatures of some invoices alone
onto page 2. The user chose to tighten the vertical gaps a little. Fonts, colours, sizes and layout are
unchanged; only these gaps (in points) changed in `InvoicePdfGenerator`:

| Gap | Before | Now |
|---|---|---|
| "TAX INVOICE" row, top | 10 | 6 |
| content, top | 14 | 8 |
| content column spacing (between blocks) | 14 | 9 |
| Bill To to Ship To | 8 | 6 |
| item table body cells, top and bottom | 8 | 6 |
| item table head cells, top and bottom | 7 | 5 |
| invoice facts cells, all sides | 6 | 5 |
| Terms & Conditions, top | 10 | 6 |
| signature row, top | 18 | 10 |
| signature label to line | 26 | 20 |

The signature row is still kept whole (`ShowEntire`). All 13 samples are now one page with the signatures on
page 1, including 30342 and 30405, which were two pages before this kit.

**The branch name is missing.** The user gave none; `Company.BankBranch` is "Yes Bank" (the IFSC prefix YESB is
Yes Bank). Put the branch name into the setting (Admin > Settings, or SQL) when it is known.

### 2. Centre address

`db/centre-address.sql` gives the `MST_Location` row named **RR Nagar** (matched by name, not id) the confirmed
address, only while its `AddressLine1` is empty:

| Field | Before (Dev) | After |
|---|---|---|
| AddressLine1 | NULL | 1164, II Floor, Jawaharlal Nehru Road |
| AddressLine2 | NULL | BEML Layout 3rd Stage, Rajarajeshwari Nagar |
| City | Bangalore | Bengaluru |
| State | Karnataka | Karnataka |
| PostalCode | NULL | 560098 |

Location "Regalis WorkSpace" is not touched.

Ship To now reads the location's own address. It is printed in the header's format, `line 1, line 2, city,
state PIN, India`, so for RR Nagar it is exactly the header address:
`1164, II Floor, Jawaharlal Nehru Road, BEML Layout 3rd Stage, Rajarajeshwari Nagar, Bengaluru, Karnataka 560098, India`.
"India" is added only when the location's state is a GST state; it is never printed twice. A location with no
`AddressLine1` keeps the invoice-pdf-layout rule (company address, else city / state / PIN).

**Other screens that show the location address or city** (the change shows there too):

| Where | What changes |
|---|---|
| Admin > Locations | the list's City column (Bangalore -> Bengaluru) and the edit form |
| Location picker in the app header | the city beside "RR Nagar" (Bangalore -> Bengaluru) |
| Customer > Passes, Virtual Office card | the office address (was "Bangalore, Karnataka"; now the full address) |
| Admin > Purchase orders, new PO | the default delivery address for RR Nagar, used only when there is no last-used address (po-last-used-defaults); saved POs keep their own address |

No email, quotation PDF or other PDF reads the location address (checked in the decompiled source and the
bundles).

### 3. Customer state under Bill To

One line after the Bill To address, label muted like the "GSTIN " label: `State: Karnataka (29)`.

The state comes from, in this order:

1. the invoice's GSTIN snapshot (`TRN_Invoice.CustomerGstin`) when it is a well-formed GSTIN whose first two
   digits are a GST state code;
2. else the customer's profile GSTIN (`MST_User.Gstin`), same test;
3. else the customer's profile state (`MST_User.State`), matched by name (or a 2-digit code) to the GST state list
   (`GstStates`, the list the quotation place of supply uses).

If none resolves, no line is printed. Note that 2 and 3 are the customer's **current** profile, not a snapshot.

### 4a. Unit under the quantity

Under the quantity number, 7.5 pt muted (the style of the % under the tax amounts). Singular when the quantity is
exactly 1, else plural.

| Invoice | Unit | Why (decompiled) |
|---|---|---|
| booking with `BillingMonths` (monthly desk / cabin) | Month / Months | `BookingService` sets the quantity to `BillingMonths` |
| any other booking (meeting room, hot desk, extension) | Hour / Hours | the quantity is the hours (`DurationMinutes / 60`); a daily desk booking is billed in hours too, so it prints Hours, not Day |
| pass | Day, Week, Month or Year | `TRN_CustomerPass.PassType` (DayPass, WeeklyPass, MonthlyPass incl. Virtual Office, YearlyPass); quantity is always 1 |
| quotation invoice line | the quotation line's own `Unit` when set, else Nos; nothing for a header line | see below |
| anything else (security deposit, other invoices) | Nos | |

**Quotation lines print "Nos", not "Month".** A quotation line's amount is `Quantity x DurationValue x Rate`
(`QuotationService`): the quantity counts cabins, desks, passes or items, and the term ("(1 Month)") is a separate
multiplier already in the description. Printing "Month" under a quantity of 2 desks would be wrong, so the
structured fields (`LineType`, `Unit`) are used and the "(1 Month)" text is not.

### 4b. Service period of quotation lines

`TRN_QuotationLine` has `StartUtc` and `EndUtc`. When both are stored, the invoice line raised from it prints a grey
line under the item (the style of the existing detail line):
`Period: 01 Dec 2026 to 31 Dec 2026` (both dates in IST, as stored; nothing is added or taken off).

The invoice line is matched to the quotation line by line number (the conversion copies it) and by the start of
the description. Booking and pass lines keep their period in the description, as before.

**Nothing writes these dates today**: the save request (`SaveQuotationLineRequest`) has no date fields and `ApplyLinesAndTotalsAsync` does not set them; only `CopyOf` (a revision) copies them
(decompiled), and every Dev quotation line has them empty. So no invoice prints a period yet; it will when the
quotation form stores them. The check below stored dates on one line for a moment to prove the print.

## Judgement calls

- `Company.BankAccountType` is a setting, not a constant, so the word can change without a build.
- `Company.BankBranch` = "Yes Bank" as the caller asked; the PDF therefore prints "Branch: Yes Bank".
- Ship To adds "India" from the state, so the centre address reads like the header. The header itself is the
  `Company.Address` setting and is unchanged.
- The bill-to state uses the profile GSTIN before the profile state, as asked. A quotation's own
  `PlaceOfSupplyStateCode` is not used for the Bill To state (not in the brief).
- Units: see 4a; quotation lines use the structured fields, not the description text.
- **Page count**: all 13 samples are one page with the signatures on page 1 (see "Smaller vertical gaps").

## Rules (unchanged)

Items, quantities, rates, CGST/SGST/IGST split, totals, amount in words, status stamp, notes, header, facts,
payment rows, place of supply, terms and signatures are the same code as before (apart from the vertical gaps above). No invoice, line, booking,
pass, quotation or payment row is written.

## Database

- `db/migrations/20261201120000_CompanyBankAccountType.sql` (+ `_Rollback.sql`): inserts `Company.BankAccountType`
  = `Current` (group Company, string, editable by admin) only if missing. Idempotent.
- `deploy/invoice-pdf-more-details/db/bank-details.sql` (+ `bank-details_Rollback.sql`): prints the old values,
  then sets `Company.BankAccountName`, `Company.BankAccountNumber`, `Company.BankIfsc`, `Company.BankBranch`
  (inserts a key if missing). The rollback puts back the old values written in its DECLARE block (empty, as on
  Dev), only while a key still holds the kit's value.
- `deploy/invoice-pdf-more-details/db/centre-address.sql` (+ `centre-address_Rollback.sql`): see 2. The rollback
  puts back NULL / NULL / Bangalore / Karnataka / NULL (Dev's values), only while the row still holds exactly the
  kit's address.

On a server, keep the output of the two data scripts: if the old values differ from Dev's, copy them into the
rollback scripts' DECLARE blocks before using them. The API caches settings for 60 s.

## API

No new endpoint and no changed contract. `GET /api/invoices/{id}/pdf` (`INVOICE.PRINT`) is the only path that
makes the tax invoice PDF (see the invoice-pdf-layout README).

## Files

- Backend new (`backend/src`, copy as is):
  - `Regalis.Infrastructure/Reporting/InvoicePdfMoreDetails.cs`: records `InvoicePdfMoreDetails`, `InvoicePdfLineDetail`
  - `Regalis.Infrastructure/Services/InvoicePdfLayout/InvoicePdfMoreDetailsLoader.cs`: account type, bill-to
    state, units, periods, Ship To address (static, read-only; no DI registration)
- Backend existing, `backend/existing-files.diff` (apply by hand after the two earlier kits' diffs):
  - `Reporting/InvoicePdfExtras.cs`: one optional parameter `InvoicePdfMoreDetails? MoreDetails = null`
  - `Services/InvoiceService.cs`: `GetInvoicePdfAsync` adds the details to the extras (2 lines)
  - `Reporting/InvoicePdfGenerator.cs`: State line, Ship To address, period line, unit under Qty, bank details moved beside the totals (old strip removed)
- SQL: see Database.
- Tests: `tests/e2e_invoice_pdf_more_details.py`.
- No front-end change.

## Tests (local Dev, 1 Dec 2026)

| Script | Result |
|---|---|
| `tests/e2e_invoice_pdf_more_details.py` | **181 / 181**: settings, RR Nagar address, other location untouched; no token 401; unknown invoice 404; 13 invoices picked from the data (hourly booking, hourly booking qty 1, monthly booking 1 and 3 months, day pass, Virtual Office pass, quotation with a term, quotation with a header line, deposit invoice, GSTIN on the invoice, profile state only, profile state Tamil Nadu, no GSTIN and no state) plus 13 samples: PDF 200; State line as worked out again in the test; units in the Qty column; no Period line without dates; bank details one item per line with "Current Account No", left of the totals and above the terms, no full-width strip; with BEFORE_DIR, no more pages than before and the signatures on page 1 of a one-page invoice; Ship To address and "India" once; every amount, percentage and amount in words identical to the PDF from the build before the kit; then the period check (dates stored on one quotation line and emptied again) |
| `deploy/invoice-pdf-gst-details/tests/e2e_invoice_pdf_gst_details.py` | **100 / 100** (with its own before copies and samples) |
| `deploy/invoice-pdf-layout/tests/e2e_invoice_pdf_layout.py` | **71 / 71** |

Checked by eye as well (PNG renders at 110 dpi, before and after). Not covered by Dev data: a GSTIN on the
profile only (no Dev invoice has it), a quotation line with its own `Unit`, a weekly or yearly pass, a location
outside India.

```
set PDFLIB=<folder with pymupdf>& set BEFORE_DIR=<folder with <id>-before.txt, optional>
python -I deploy\invoice-pdf-more-details\tests\e2e_invoice_pdf_more_details.py
```

(`REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` must be set. The test sends no mail; its only write is the
period step, which empties the two dates again. `PERIOD_CHECK=0` skips it.)

## Local Dev install (done 1 Dec 2026)

- Backup `RegalisWorkSpace_Dev_20261201_before_invoice_pdf_more_details.bak` (SQL Server backup folder).
- Compile tree in the session scratchpad (not in the repo): the invoice-pdf-gst-details tree plus this kit. Before
  installing, the five installed `Regalis.*.dll` were confirmed byte-identical to that tree's previous build.
- `Regalis.API.dll` and `Regalis.Infrastructure.dll` (+ PDBs) copied to `D:\Regalis\local-dev\api` (the replaced
  ones kept in the scratchpad), API restarted from `D:\Regalis\local-dev\api\Regalis.API.exe`, `/health` Healthy. Installed three times (each time the installed DLLs were first confirmed byte-identical to the previous build): full-width strip, then bank details beside the totals, then the smaller gaps.
- `20261201120000_CompanyBankAccountType.sql`, then `db\bank-details.sql`, then `db\centre-address.sql` (each run
  twice; the second run changes nothing). The three rollback scripts were then run once (Dev back to empty bank
  settings, no account type, RR Nagar "Bangalore" with no street) and the three scripts applied again.

## Server deploy order (when asked; not done)

1. The invoice-pdf-layout kit, then the invoice-pdf-gst-details kit, must be deployed first.
2. Database: `db/migrations/20261201120000_CompanyBankAccountType.sql`, then
   `deploy/invoice-pdf-more-details/db/bank-details.sql` and `deploy/invoice-pdf-more-details/db/centre-address.sql`
   (keep the old values they print).
3. In `Regalis-live\backend`: add the two files under `backend/src`, apply `backend/existing-files.diff` by hand
   (3 files). Build and publish the API.
4. Download a booking, a pass and a quotation invoice PDF and check the State line, units, bank details beside the totals, Ship To, and that a one-item invoice is one page.
   Tell the user about the screens listed in 2.

## Rollback

- API: put back the previous `InvoicePdfGenerator.cs`, `InvoicePdfExtras.cs` and `InvoiceService.cs` and remove
  the two new files, then publish (or put back the previous DLLs).
- Data: `deploy/invoice-pdf-more-details/db/centre-address_Rollback.sql`,
  `deploy/invoice-pdf-more-details/db/bank-details_Rollback.sql`, then
  `db/migrations/20261201120000_CompanyBankAccountType_Rollback.sql`.
- Dev: restore `RegalisWorkSpace_Dev_20261201_before_invoice_pdf_more_details.bak` if needed.
