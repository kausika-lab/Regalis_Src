/* 20261201110000_InvoiceDefaultSacCode_Rollback.sql
   Undoes 20261201110000_InvoiceDefaultSacCode.sql: removes the Invoice.DefaultSacCode setting.
   The invoice PDF then prints only each line's own HSN/SAC code (the code reads the key with
   an empty default). Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE FROM MST_AppSetting WHERE SettingKey = N'Invoice.DefaultSacCode';
PRINT CONCAT('Invoice.DefaultSacCode removed: ', @@ROWCOUNT);

COMMIT TRANSACTION;
