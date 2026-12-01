/* 20261201090000_CompanyWebsiteSetting.sql
   invoice-pdf-layout kit (1 Dec 2026): the optional Company.Website setting.

   The tax invoice PDF header prints one muted contact line under the company
   GSTIN: "Company.Phone  |  Company.Email  |  Company.Website", each part only
   when it is set. Company.Website is new; it is inserted EMPTY (nothing printed)
   and the value is set from Admin > Settings or by
   deploy/invoice-pdf-layout/db/company-details.sql.

   Idempotent: the row is inserted only when the key is missing. ASCII only.
   Rollback: 20261201090000_CompanyWebsiteSetting_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261201090000_CompanyWebsiteSetting.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Company.Website', N'', N'Company', N'string',
       N'Company website, printed on the tax invoice header contact line; blank = not printed',
       1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Company.Website');
PRINT CONCAT('Company.Website inserted: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue, SettingGroup, DataType FROM MST_AppSetting WHERE SettingKey = N'Company.Website';
