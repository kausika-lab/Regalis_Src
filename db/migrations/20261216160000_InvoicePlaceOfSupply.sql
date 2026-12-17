/* 20261216160000_InvoicePlaceOfSupply.sql
   invoice-edit kit (16 Dec 2026): TRN_Invoice.PlaceOfSupplyStateCode, the GST state code of the place
   of supply that a manual invoice or an edited invoice carries.

     PlaceOfSupplyStateCode nvarchar(2) NULL

   Existing invoices keep NULL: the PDF then uses the linked quotation's place of supply, else the
   home state, exactly as before. The API maps this column, so run this BEFORE installing the
   invoice-edit API, or every invoice query fails.

   Idempotent: when the column already exists nothing changes. One transaction. ASCII only.
   Rollback: 20261216160000_InvoicePlaceOfSupply_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261216160000_InvoicePlaceOfSupply.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF COL_LENGTH(N'dbo.TRN_Invoice', N'PlaceOfSupplyStateCode') IS NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.TRN_Invoice ADD PlaceOfSupplyStateCode nvarchar(2) NULL;');
    PRINT 'TRN_Invoice.PlaceOfSupplyStateCode added (NULL on every existing invoice)';
END
ELSE
    PRINT 'TRN_Invoice.PlaceOfSupplyStateCode already exists; nothing changed';

COMMIT TRANSACTION;
