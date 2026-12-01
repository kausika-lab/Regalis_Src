/* deploy/invoice-pdf-gst-details/db/invoice-terms_Rollback.sql
   Undoes invoice-terms.sql. That script changes Invoice.TermsAndConditions only when it was
   empty, so the previous value is empty: this script empties it again, but ONLY while it still
   holds exactly the kit's 10 lines (a value edited afterwards in Admin > Settings is left alone).
   Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;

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
SET SettingValue = N'', ModifiedDate = SYSUTCDATETIME()
WHERE SettingKey = N'Invoice.TermsAndConditions' AND SettingValue = @terms;
PRINT CONCAT('Invoice.TermsAndConditions emptied: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, LEN(SettingValue) AS Length FROM MST_AppSetting WHERE SettingKey = N'Invoice.TermsAndConditions';
