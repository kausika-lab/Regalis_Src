/* Rollback of 20261225120000_DocumentsCustomerOff.sql: shows the customer Documents menu again and turns the two
   reminders back on (their built-as defaults). Idempotent, one transaction. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

UPDATE dbo.MST_Menu SET IsVisible = 1, IsActive = 1
WHERE MenuCode = N'CUST_DOCUMENTS' AND IsDeleted = 0;

UPDATE dbo.MST_DocumentSetting SET SettingValue = N'true', UpdatedUtc = SYSUTCDATETIME()
WHERE SettingKey IN (N'remind.customer.on', N'remind.admin.on');

COMMIT TRANSACTION;
