/* 20261201120000_CompanyBankAccountType.sql
   invoice-pdf-more-details kit (1 Dec 2026): the optional Company.BankAccountType setting.

   The bank strip of the tax invoice PDF prints "<type> Account No: <number>" when this setting
   is not blank, else "Account No: <number>" as before. The user said Regalis's account is a
   Current account (confirmed 1 Dec 2026), so the value is "Current".

   Idempotent: the row is inserted only when the key is missing; a value somebody already set is
   never overwritten. ASCII only.
   Rollback: 20261201120000_CompanyBankAccountType_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261201120000_CompanyBankAccountType.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Company.BankAccountType', N'Current', N'Company', N'string',
       N'Bank account type printed before "Account No" in the tax invoice bank details (e.g. Current); blank = "Account No" only',
       1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Company.BankAccountType');
PRINT CONCAT('Company.BankAccountType inserted: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue, SettingGroup, DataType FROM MST_AppSetting WHERE SettingKey = N'Company.BankAccountType';
