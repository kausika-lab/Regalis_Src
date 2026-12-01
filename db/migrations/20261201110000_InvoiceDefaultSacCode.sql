/* 20261201110000_InvoiceDefaultSacCode.sql
   invoice-pdf-gst-details kit (1 Dec 2026): the Invoice.DefaultSacCode setting.

   The tax invoice PDF prints each line's own HSN/SAC code when the line has one,
   else this setting. 997212 is the SAC for rental or leasing services of
   non-residential property. The code is not written into any invoice line.

   Idempotent: the row is inserted only when the key is missing. ASCII only.
   Rollback: 20261201110000_InvoiceDefaultSacCode_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261201110000_InvoiceDefaultSacCode.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Invoice.DefaultSacCode', N'997212', N'Invoice', N'string',
       N'HSN/SAC code printed on tax invoice lines that have no code of their own; blank = nothing printed',
       1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Invoice.DefaultSacCode');
PRINT CONCAT('Invoice.DefaultSacCode inserted: ', @@ROWCOUNT);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue, SettingGroup, DataType FROM MST_AppSetting WHERE SettingKey = N'Invoice.DefaultSacCode';
