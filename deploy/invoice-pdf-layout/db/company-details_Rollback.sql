/* deploy/invoice-pdf-layout/db/company-details_Rollback.sql  (1 Dec 2026)
   Undoes company-details.sql: Company.Address, Company.Gstin, Company.Phone and
   Company.Website go back to EMPTY, which is what Dev had before the kit.
   On a server where some of them had a value before, put those values back
   instead (company-details.sql prints them as OldValue).
   Company.Name and Company.Email are not touched. Idempotent. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

UPDATE MST_AppSetting SET SettingValue = N'', ModifiedDate = GETUTCDATE()
 WHERE SettingKey IN (N'Company.Address', N'Company.Gstin', N'Company.Phone', N'Company.Website')
   AND ISNULL(SettingValue, N'') <> N'';
PRINT CONCAT('Company settings emptied: ', @@ROWCOUNT);

COMMIT TRANSACTION;
