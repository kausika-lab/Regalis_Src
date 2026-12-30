-- Production data fix, 16 Dec 2026 (requested by the owner).
--   Quotation 14 REG/QTN/2026-27/00014 -> REG/QTN/2026-27/00004 (PdfPath cleared so the PDF re-renders)
--   The number was held by quotation 4 (a deleted test quote, "Test"); it becomes REG/QTN/2026-27/00004-DEL.
SET XACT_ABORT ON; SET NOCOUNT ON;
BEGIN TRAN;
DECLARE @now datetime2 = SYSUTCDATETIME();
IF NOT EXISTS (SELECT 1 FROM TRN_Quotation WHERE QuotationId=14 AND QuotationNumber='REG/QTN/2026-27/00014')
 OR EXISTS (SELECT 1 FROM TRN_Quotation WHERE QuotationNumber='REG/QTN/2026-27/00004' AND NOT (QuotationId=4 AND IsDeleted=1))
BEGIN ROLLBACK; THROW 50000, 'Rows not in the expected state; nothing changed.', 1; END

UPDATE TRN_Quotation SET QuotationNumber='REG/QTN/2026-27/00004-DEL', ModifiedDate=@now WHERE QuotationId=4 AND IsDeleted=1;
UPDATE TRN_Quotation SET QuotationNumber='REG/QTN/2026-27/00004', PdfPath=NULL, ModifiedDate=@now WHERE QuotationId=14;

INSERT TRN_AuditLog (UserName, Action, ModuleName, EntityName, EntityId, OldValue, NewValue, TimestampUtc, Result)
VALUES ('Data fix (owner request)','UPDATE','Finance','Quotation','4','{"QuotationNumber":"REG/QTN/2026-27/00004"}','{"QuotationNumber":"REG/QTN/2026-27/00004-DEL"}',@now,'Success'),
       ('Data fix (owner request)','UPDATE','Finance','Quotation','14','{"QuotationNumber":"REG/QTN/2026-27/00014"}','{"QuotationNumber":"REG/QTN/2026-27/00004"}',@now,'Success');
COMMIT;
