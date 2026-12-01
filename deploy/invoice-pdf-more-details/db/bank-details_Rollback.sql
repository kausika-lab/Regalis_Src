/* deploy/invoice-pdf-more-details/db/bank-details_Rollback.sql
   Undoes bank-details.sql: puts back the bank settings as they were before it.

   The OldValue column below is what Dev had (all four empty). On a server whose bank-details.sql
   run printed other OldValues, put those here first.

   A key is put back only while it still holds the value bank-details.sql wrote, so a change made
   later in Settings is not undone. The rows are kept (an empty value prints no bank strip).
   Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @v TABLE (SettingKey nvarchar(100) PRIMARY KEY, KitValue nvarchar(200), OldValue nvarchar(200));
INSERT INTO @v VALUES
    (N'Company.BankAccountName',   N'Regalis Workspace', N''),
    (N'Company.BankAccountNumber', N'059963200001877',   N''),
    (N'Company.BankIfsc',          N'YESB0000599',       N''),
    (N'Company.BankBranch',        N'Yes Bank',          N'');

BEGIN TRANSACTION;

UPDATE s
SET s.SettingValue = v.OldValue, s.ModifiedDate = SYSUTCDATETIME()
FROM MST_AppSetting s
JOIN @v v ON v.SettingKey = s.SettingKey
WHERE s.SettingValue = v.KitValue;
PRINT CONCAT('Bank settings restored: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue FROM MST_AppSetting
WHERE SettingKey IN (N'Company.BankAccountName', N'Company.BankAccountNumber', N'Company.BankIfsc', N'Company.BankBranch')
ORDER BY SettingKey;
