/* deploy/invoice-pdf-layout/db/company-details.sql  (1 Dec 2026)
   Company details printed on the tax invoice header.

   Values CONFIRMED BY THE USER ON 1 DEC 2026: name "Regalis WorkSpace"
   (unchanged), the address, GSTIN, phone and website below, email
   accounts@regalis.co.in (unchanged).
   Company.Name and Company.Email are NOT changed. No invoice row and no
   MST_Location row is touched: issued invoices keep their (empty) company
   snapshot and the PDF falls back to these settings when the snapshot is empty.

   Run AFTER db/migrations/20261201090000_CompanyWebsiteSetting.sql.
   Prints the old values first: note them, the rollback restores EMPTY values
   (what Dev had). Idempotent: re-running changes nothing. ASCII only.
   Settings are cached for 60 s by the API.
     sqlcmd -S <server> -d <database> -E -C -I -b -i company-details.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;

SELECT SettingKey, SettingValue AS OldValue FROM MST_AppSetting
 WHERE SettingKey IN (N'Company.Address', N'Company.Gstin', N'Company.Phone', N'Company.Website');

IF NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Company.Website')
BEGIN
    RAISERROR('Company.Website is missing: run 20261201090000_CompanyWebsiteSetting.sql first.', 16, 1);
    RETURN;
END

BEGIN TRANSACTION;

DECLARE @v TABLE (SettingKey nvarchar(100) PRIMARY KEY, SettingValue nvarchar(500));
INSERT INTO @v VALUES
    (N'Company.Address', N'1164, II Floor, Jawaharlal Nehru Road, BEML Layout 3rd Stage, Rajarajeshwari Nagar, Bengaluru, Karnataka 560098, India'),
    (N'Company.Gstin',   N'29ABOFR7707E1ZR'),
    (N'Company.Phone',   N'+91 74833 37555'),
    (N'Company.Website', N'regalis.co.in');

UPDATE s SET SettingValue = v.SettingValue, ModifiedDate = GETUTCDATE()
  FROM MST_AppSetting s JOIN @v v ON v.SettingKey = s.SettingKey
 WHERE ISNULL(s.SettingValue, N'') <> v.SettingValue;
PRINT CONCAT('Company settings changed: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue FROM MST_AppSetting
 WHERE SettingKey IN (N'Company.Name', N'Company.Address', N'Company.Gstin', N'Company.Phone', N'Company.Email', N'Company.Website');
