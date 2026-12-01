/* deploy/invoice-pdf-more-details/db/bank-details.sql
   invoice-pdf-more-details kit (1 Dec 2026): Regalis's bank account for the tax invoice bank strip.

   Values supplied and confirmed by the user on 1 Dec 2026 (a Current account):
     Company.BankAccountName   = Regalis Workspace
     Company.BankAccountNumber = 059963200001877
     Company.BankIfsc          = YESB0000599
     Company.BankBranch        = Yes Bank   (the user gave no branch name; YESB = Yes Bank.
                                             Put the branch name here when it is known.)

   The existing bank strip of the invoice PDF prints these (it is left out while the account
   number is blank). Run 20261201120000_CompanyBankAccountType.sql too, for "Current Account No".

   Prints the old values first: KEEP THAT OUTPUT. The rollback puts back the values written in
   its own DECLARE block (empty, as on Dev); on a server that had other values, copy the printed
   OldValue into the rollback before running it.

   A key that is missing is inserted; a key that exists is set to the new value. Running it again
   changes nothing. ASCII only.
   Rollback: bank-details_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i bank-details.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;

DECLARE @v TABLE (SettingKey nvarchar(100) PRIMARY KEY, NewValue nvarchar(200), Description nvarchar(300));
INSERT INTO @v VALUES
    (N'Company.BankAccountName',   N'Regalis Workspace', N'Bank account name printed on tax invoices'),
    (N'Company.BankAccountNumber', N'059963200001877',   N'Bank account number printed on tax invoices; blank = no bank details'),
    (N'Company.BankIfsc',          N'YESB0000599',       N'Bank IFSC code printed on tax invoices'),
    (N'Company.BankBranch',        N'Yes Bank',          N'Bank branch printed on tax invoices');

SELECT v.SettingKey, s.SettingValue AS OldValue, v.NewValue
FROM @v v LEFT JOIN MST_AppSetting s ON s.SettingKey = v.SettingKey
ORDER BY v.SettingKey;

BEGIN TRANSACTION;

UPDATE s
SET s.SettingValue = v.NewValue, s.ModifiedDate = SYSUTCDATETIME()
FROM MST_AppSetting s
JOIN @v v ON v.SettingKey = s.SettingKey
WHERE ISNULL(s.SettingValue, N'') <> v.NewValue;
PRINT CONCAT('Bank settings updated: ', @@ROWCOUNT);

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT v.SettingKey, v.NewValue, N'Company', N'string', v.Description, 1, 0, SYSUTCDATETIME(), 1, 0
FROM @v v
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting s WHERE s.SettingKey = v.SettingKey);
PRINT CONCAT('Bank settings inserted: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue FROM MST_AppSetting
WHERE SettingKey IN (N'Company.BankAccountName', N'Company.BankAccountNumber', N'Company.BankIfsc', N'Company.BankBranch')
ORDER BY SettingKey;
