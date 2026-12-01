/* deploy/invoice-pdf-gst-details/db/invoice-terms.sql
   invoice-pdf-gst-details kit (1 Dec 2026): the invoice terms and conditions.

   Sets the Invoice.TermsAndConditions setting to the user's 10 invoice terms ONLY when it is
   empty now (a value somebody already set is never overwritten). Lines are separated by LF,
   like Purchase.TermsAndConditions. The text was confirmed by the user on 1 Dec 2026.

   What prints them: the tax invoice PDF of an invoice raised from a quotation (instead of the
   quotation's own terms), and, as before this kit, any other invoice that has no terms of its own.

   Prints the old value first. Idempotent. ASCII only. Run after 20261201110000_InvoiceDefaultSacCode.sql.
   Rollback: invoice-terms_Rollback.sql (empties the value again; Dev had it empty).
     sqlcmd -S <server> -d <database> -E -C -I -b -i invoice-terms.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;

SELECT SettingKey, LEN(SettingValue) AS OldLength, SettingValue AS OldValue
FROM MST_AppSetting WHERE SettingKey = N'Invoice.TermsAndConditions';

DECLARE @lf nchar(1) = NCHAR(10);
DECLARE @terms nvarchar(max) =
      N'1. Payment must be made within the due date mentioned on the invoice.' + @lf
    + N'2. All prices are in Indian Rupees (INR).' + @lf
    + N'3. Applicable GST and taxes are charged as per government regulations.' + @lf
    + N'4. Payments once made are subject to the agreed refund policy.' + @lf
    + N'5. Any outstanding amount must be cleared within the specified payment period.' + @lf
    + N'6. Late payments may attract additional charges, if applicable.' + @lf
    + N'7. Any billing discrepancies must be reported within 7 days of receiving the invoice.' + @lf
    + N'8. Services will be provided as per the agreed terms and conditions.' + @lf
    + N'9. This invoice is valid only against the specified services.' + @lf
    + N'10. All disputes are subject to the jurisdiction of Bengaluru, Karnataka.';

BEGIN TRANSACTION;

UPDATE MST_AppSetting
SET SettingValue = @terms, ModifiedDate = SYSUTCDATETIME()
WHERE SettingKey = N'Invoice.TermsAndConditions'
  AND LTRIM(RTRIM(ISNULL(SettingValue, N''))) = N'';
PRINT CONCAT('Invoice.TermsAndConditions set: ', @@ROWCOUNT);

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Invoice.TermsAndConditions', @terms, N'Invoice', N'string',
       N'Terms and conditions printed on tax invoices', 1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Invoice.TermsAndConditions');
PRINT CONCAT('Invoice.TermsAndConditions inserted: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, LEN(SettingValue) AS NewLength FROM MST_AppSetting WHERE SettingKey = N'Invoice.TermsAndConditions';
