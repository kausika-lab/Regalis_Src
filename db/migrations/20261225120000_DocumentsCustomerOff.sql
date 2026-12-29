/* 20261225120000_DocumentsCustomerOff.sql
   documents kit (25 Dec 2026): Customer documents switched off (user request). Run after 20261224120000_Documents.sql.

   1. MST_Menu CUST_DOCUMENTS        hidden (IsVisible = 0, IsActive = 0): customers no longer see Documents.
   2. MST_DocumentSetting            remind.customer.on = false (no weekly "documents outstanding" email) and
                                     remind.admin.on = false (no daily "uploads waiting to be checked" email).
   Nothing is deleted: tables, rows, the admin menu, Our own documents, Required lists and Settings are untouched.
   With no customer screens there is nothing to send, so the virtual office hold never starts.

   Idempotent, one transaction, ASCII only. Rollback: 20261225120000_DocumentsCustomerOff_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

UPDATE dbo.MST_Menu SET IsVisible = 0, IsActive = 0
WHERE MenuCode = N'CUST_DOCUMENTS' AND IsDeleted = 0 AND (IsVisible <> 0 OR IsActive <> 0);

UPDATE dbo.MST_DocumentSetting SET SettingValue = N'false', UpdatedUtc = SYSUTCDATETIME()
WHERE SettingKey IN (N'remind.customer.on', N'remind.admin.on') AND ISNULL(SettingValue, N'') <> N'false';

COMMIT TRANSACTION;
