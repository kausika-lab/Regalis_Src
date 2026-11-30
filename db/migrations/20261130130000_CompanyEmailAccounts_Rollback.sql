/* 20261130130000_CompanyEmailAccounts_Rollback.sql
   Undoes 20261130130000_CompanyEmailAccounts.sql: Company.Email goes back to info@regalis.co.in. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRAN;

UPDATE MST_AppSetting
   SET SettingValue = N'info@regalis.co.in', ModifiedDate = GETUTCDATE()
 WHERE SettingKey = N'Company.Email'
   AND ISNULL(SettingValue, N'') <> N'info@regalis.co.in';
PRINT CONCAT('Company.Email restored: ', @@ROWCOUNT);

COMMIT;
