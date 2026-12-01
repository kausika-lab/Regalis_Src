/* 20261201090000_CompanyWebsiteSetting_Rollback.sql
   Undoes 20261201090000_CompanyWebsiteSetting.sql: removes the Company.Website setting.
   The invoice PDF then prints the contact line without a website (the code reads the key
   with an empty default). Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE FROM MST_AppSetting WHERE SettingKey = N'Company.Website';
PRINT CONCAT('Company.Website removed: ', @@ROWCOUNT);

COMMIT TRANSACTION;
