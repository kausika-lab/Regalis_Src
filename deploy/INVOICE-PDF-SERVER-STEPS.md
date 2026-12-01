# Invoice PDF changes: server deploy steps (UAT first, then live)

These steps put three kits on the server. They have not been run anywhere except local Dev. Do UAT first,
check it, and go to live only after the owner approves.

| Order | Kit | What it changes on the invoice PDF |
|---|---|---|
| 1 | `deploy/invoice-pdf-layout` | Regalis header (address, GSTIN, phone, email, website); Bill To + Ship To; signatures after Terms & Conditions |
| 2 | `deploy/invoice-pdf-gst-details` | SAC 997212 when a line has none; invoice terms on quotation invoices; "Reverse Charge: No" (its Payment Mode + Reference rows are removed again by kit 4) |
| 3 | `deploy/invoice-pdf-more-details` | Bank details beside the totals; RR Nagar centre address; customer State line; unit under Qty; service period on quotation lines (only when the quotation line stores dates); tighter spacing |
| 4 | `deploy/invoice-pdf-no-payment-rows` | Removes the Payment Mode and Reference rows (code only, no database step) |

All three change only what the PDF prints. Calculations, GST, totals and stored invoices are not touched.
Git: branch `RSK/Bugs`, commits 5125d6f, 3681736, bd546ec, plus the no-payment-rows commit.

## What you need

- An elevated command prompt on the server.
- The server source tree `C:\Users\Administrator\Downloads\Regalis-live\backend`. The deployed DLLs are built
  from this tree, not from `Downloads\Regalis`.
- This repo, at RSK/Bugs or later, copied to the server.
- sqlcmd: `"C:\Program Files\Microsoft SQL Server\Client SDK\ODBC\180\Tools\Binn\sqlcmd.exe"`.
- Target database: `RegalisWorkSpace_UAT` for UAT. For live, use the live database name; confirm it before
  running anything.
- IIS app pool `regalis-api`.

## Step 0: Before you start

1. **Back up the database** (full `.bak`) and the API folder, as the other `deploy-*.cmd` scripts do with
   robocopy into `C:\inetpub\wwwroot\Regalis_backup_<date>_invoice_pdf`.
2. **Read the current values** and save the output. The rollback needs it.
   ```sql
   SELECT SettingKey, SettingValue FROM MST_AppSetting
   WHERE SettingKey IN ('Company.Name','Company.Address','Company.Gstin','Company.Phone','Company.Email',
     'Company.Website','Company.LogoPath','Company.BankAccountName','Company.BankAccountNumber',
     'Company.BankIfsc','Company.BankBranch','Company.BankAccountType','Invoice.TermsAndConditions',
     'Invoice.DefaultSacCode');
   SELECT LocationId, LocationName, AddressLine1, AddressLine2, City, State, PostalCode FROM MST_Location;
   ```
3. **Check two things in that output:**
   - `Invoice.TermsAndConditions`: the terms script fills it only when it is empty. If the server already has
     terms, those stay, and every invoice prints them. Compare them with the 10 approved terms in
     `deploy/invoice-pdf-gst-details/db/invoice-terms.sql`, and tell the owner if they differ.
   - `Company.LogoPath` must point at the logo file on this server. If it doesn't, the PDF has no logo.

## Step 1: Database (in this order)

Run each script with `sqlcmd -S localhost -d <database> -E -C -I -b -W -i <file>`. Each script is idempotent:
a second run changes nothing. Keep the "OldValue" lines each one prints.

1. `db\migrations\20261201090000_CompanyWebsiteSetting.sql`
2. `deploy\invoice-pdf-layout\db\company-details.sql` (address, GSTIN, phone, website; confirmed by the owner on 1 Dec 2026)
3. `db\migrations\20261201110000_InvoiceDefaultSacCode.sql`
4. `deploy\invoice-pdf-gst-details\db\invoice-terms.sql` (the 10 terms, confirmed 1 Dec 2026; only if the setting is empty)
5. `db\migrations\20261201120000_CompanyBankAccountType.sql`
6. `deploy\invoice-pdf-more-details\db\bank-details.sql` (Regalis Workspace, current account 059963200001877, IFSC YESB0000599)
7. `deploy\invoice-pdf-more-details\db\centre-address.sql` (fills RR Nagar's address only where AddressLine1 is empty)

The settings are cached for 60 seconds. The old API ignores the new settings, so step 1 is safe to run before
step 2.

## Step 2: API source

The diffs were made against a decompiled copy of the API, so they will **not** apply cleanly with `git apply`
on the real source. Apply them by hand, kit by kit, in this order. Each diff touches the same 3 files under
`backend\src`:

- `Regalis.Infrastructure\Reporting\InvoicePdfGenerator.cs`
- `Regalis.Infrastructure\Reporting\InvoicePdfExtras.cs`
- `Regalis.Infrastructure\Services\InvoiceService.cs` (2 lines in `GetInvoicePdfAsync`)

For each kit:

1. Copy its new files from `deploy\<kit>\backend\src\...` into the same folders under `Regalis-live\backend\src`:
   - layout: `Reporting\InvoicePdfParties.cs`, `Services\InvoicePdfLayout\InvoicePdfPartiesLoader.cs`
   - gst-details: `Reporting\InvoicePdfGstDetails.cs`, `Services\InvoicePdfLayout\InvoicePdfGstDetailsLoader.cs`
   - more-details: `Reporting\InvoicePdfMoreDetails.cs`, `Services\InvoicePdfLayout\InvoicePdfMoreDetailsLoader.cs`
   - no-payment-rows: no new files; its diff only removes the Payment Mode / Reference rows

   The project uses SDK-style globbing, so new `.cs` files are picked up without editing the csproj. If the
   server's csproj lists files explicitly, add them.
2. Apply `deploy\<kit>\backend\existing-files.diff` by hand. Match each hunk by its surrounding code, not by line
   number.
3. Build: `dotnet build "...\Regalis-live\backend\src\Regalis.API\Regalis.API.csproj" -c Release`. Fix any
   mismatch before moving to the next kit.

No dependency-injection registration is needed; the loaders are static.

## Step 3: Publish and swap

Same as `deploy-invoice-template.cmd`:

1. `dotnet publish ...\Regalis.API.csproj -c Release -o %TEMP%\regalis-api-invoice-pdf`, then delete
   `web.config` from the output.
2. Stop the `regalis-api` app pool, copy the output over the API folder (`/XF web.config`), and start the pool.
3. Restarting the API signs everyone out once.
4. Check `/health`.

## Step 4: Check (UAT)

Download these from Admin > Invoices: a paid booking invoice, a Virtual Office or pass invoice, a quotation
invoice, and an unpaid one. On each, check:

- [ ] Logo, then Regalis WorkSpace, the address, GSTIN 29ABOFR7707E1ZR and "+91 74833 37555 | accounts@regalis.co.in | regalis.co.in". No other branding.
- [ ] Bill To shows the customer's address and "State: … (code)".
- [ ] Ship To shows "Regalis WorkSpace - RR Nagar", the centre address, "For: <customer>", and the space and dates for bookings and passes.
- [ ] HSN/SAC 997212, and a unit under Qty.
- [ ] "Place Of Supply: Karnataka (29) | Reverse Charge: No".
- [ ] No Payment Mode or Reference rows (Paid On stays on paid invoices).
- [ ] The Regalis logo top-left, beside the company details.
- [ ] Bank details beside the totals.
- [ ] Invoice Terms & Conditions, also on quotation invoices, then Authorized and Receiver Signature, on **one page** for a one-item invoice.
- [ ] Sub Total, CGST, SGST, Total, Payment Made, Balance Due and the amount in words are the same as the PDF downloaded before the deploy.

Side effects of the RR Nagar address (step 1.7) on other screens:

- Admin > Locations and the location picker show "Bengaluru" instead of "Bangalore".
- The Virtual Office card on the customer Passes page shows the full address.
- A new RR Nagar purchase order uses it as its default delivery address, but only when there is no last-used address.

## Rollback

- **API:** copy the backed-up API folder back (stop the pool, copy, start the pool), or revert the 3 files,
  remove the 6 new files, and publish again.
- **Data:** run the rollbacks in reverse order:
  1. `deploy\invoice-pdf-more-details\db\centre-address_Rollback.sql`
  2. `deploy\invoice-pdf-more-details\db\bank-details_Rollback.sql`
  3. `db\migrations\20261201120000_CompanyBankAccountType_Rollback.sql`
  4. `deploy\invoice-pdf-gst-details\db\invoice-terms_Rollback.sql`
  5. `db\migrations\20261201110000_InvoiceDefaultSacCode_Rollback.sql`
  6. `deploy\invoice-pdf-layout\db\company-details_Rollback.sql`
  7. `db\migrations\20261201090000_CompanyWebsiteSetting_Rollback.sql`

  The rollback scripts restore **Dev's** old values (mostly empty). On a server that had values before, put
  those back from the Step 0 output instead. Rolling back the data alone is harmless: the old API ignores the
  new settings.

## Open points (not blocking)

- The bank branch name was not given. The PDF prints "Branch: Yes Bank"; to change it, update `Company.BankBranch`.
- The quotation form does not save line dates yet, so no service period prints on quotation invoices.
