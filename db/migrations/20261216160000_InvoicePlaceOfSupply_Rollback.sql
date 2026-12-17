/* 20261216160000_InvoicePlaceOfSupply_Rollback.sql
   Undoes 20261216160000_InvoicePlaceOfSupply.sql: drops TRN_Invoice.PlaceOfSupplyStateCode.
   Put back the API without the invoice-edit kit FIRST (that API does not map the column).
   An inter-state manual invoice then prints the home state as its place of supply (its IGST stays).
   Idempotent. One transaction. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF COL_LENGTH(N'dbo.TRN_Invoice', N'PlaceOfSupplyStateCode') IS NOT NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.TRN_Invoice DROP COLUMN PlaceOfSupplyStateCode;');
    PRINT 'TRN_Invoice.PlaceOfSupplyStateCode dropped';
END
ELSE
    PRINT 'TRN_Invoice.PlaceOfSupplyStateCode does not exist; nothing changed';

COMMIT TRANSACTION;
