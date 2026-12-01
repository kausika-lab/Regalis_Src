# Invoice PDF: remove Payment Mode / Reference, logo on Dev (1 Dec 2026)

The user reviewed a new invoice (REG/INV/2026-27/00456) and asked for two changes:

1. **Logo:** the Regalis logo was missing. It should sit top-left, with the same placement and size as on the
   old invoice.
2. **Payment details:** remove the "Payment Mode" and "Reference" rows from every invoice PDF.

Everything else stays as built by the three earlier kits. Calculations, GST and business logic are unchanged.
Local Dev only.

## 1. Logo: Dev data only, no code change

The layout kit already prints the logo top-left at 68 pt high (the old invoice's size), with the company block
beside it. The logo was missing on Dev because Dev's `Company.LogoPath` held the live server's path
(`C:\inetpub\wwwroot\Regalis_Prod\api\brand\regalis-logo.png`), which doesn't exist on this PC. The setting
was pointed at the local copy:

```sql
UPDATE MST_AppSetting SET SettingValue = 'D:\Regalis\local-dev\api\brand\regalis-logo.png'
WHERE SettingKey = 'Company.LogoPath';   -- Dev only; old value above
```

**Do not run this on a server.** There, `Company.LogoPath` already points at the server's own logo file. Step 0
of `deploy/INVOICE-PDF-SERVER-STEPS.md` checks this.

## 2. Payment Mode / Reference: code

`backend/existing-files.diff` removes the two facts rows from `InvoicePdfGenerator.cs`, the rows added by the
invoice-pdf-gst-details kit. The gst-details loader still works out the values; it's harmless, and leaving it
keeps that kit's diff intact. "Paid On" stays.

The invoice-pdf-gst-details e2e (`deploy/invoice-pdf-gst-details/tests/e2e_invoice_pdf_gst_details.py`) now
checks that neither row appears on any invoice.

## Verified on local Dev

- Invoice 30417 (REG/INV/2026-27/00456, paid online): logo top-left, no Payment Mode or Reference, one page.
  Totals 2,000.00 / 180.00 / 180.00 / ₹2,360.00, the same as the user's copy.
- e2e: invoice-pdf-more-details 119/119, invoice-pdf-gst-details 62/62, invoice-pdf-layout 63/63 (run without
  INVOICE_IDS).
- Only `Regalis.Infrastructure.dll` and `.pdb` were replaced in `D:\Regalis\local-dev\api`. The previous copies
  are in the session scratchpad `replaced-dlls\before-no-payment-rows`.

## Server deploy (when asked; not done)

Deploy after invoice-pdf-layout, invoice-pdf-gst-details and invoice-pdf-more-details. Apply
`backend/existing-files.diff` by hand, then build and publish. There is no database step.

## Rollback

- Code: put the removed block back (see the diff).
- Dev logo: `UPDATE MST_AppSetting SET SettingValue = 'C:\inetpub\wwwroot\Regalis_Prod\api\brand\regalis-logo.png' WHERE SettingKey = 'Company.LogoPath';`
