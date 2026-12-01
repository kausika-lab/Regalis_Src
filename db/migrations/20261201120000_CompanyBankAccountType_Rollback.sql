/* 20261201120000_CompanyBankAccountType_Rollback.sql
   Undoes 20261201120000_CompanyBankAccountType.sql: removes the Company.BankAccountType setting.
   The invoice bank strip then prints "Account No:" again (the code reads the key with an empty
   default). Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE FROM MST_AppSetting WHERE SettingKey = N'Company.BankAccountType';
PRINT CONCAT('Company.BankAccountType removed: ', @@ROWCOUNT);

COMMIT TRANSACTION;
