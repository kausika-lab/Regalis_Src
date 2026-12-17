-- Production data fix, 16 Dec 2026 (requested by the owner).
--   Invoice 48  REG/INV/2026-27/00048 -> INV-000003
--   Invoice 52  REG/INV/2026-27/00051 -> deleted (soft delete, unpaid; from quotation 13)
--   Invoice 53  REG/INV/2026-27/00052 -> INV-000004
--   Quotation 10 REG/QTN/2026-27/00010 -> REG/QTN/2026-27/00003 (PdfPath cleared so the PDF re-renders)
--   Quotation 13 REG/QTN/2026-27/00013 -> deleted (soft delete)
-- Backup taken first: RegalisWorkSpace_PROD_20261216_before_inv_qtn_fix.bak
SET XACT_ABORT ON; SET NOCOUNT ON;
BEGIN TRAN;
DECLARE @now datetime2 = SYSUTCDATETIME();

IF NOT EXISTS (SELECT 1 FROM TRN_Invoice WHERE InvoiceId=48 AND InvoiceNumber='REG/INV/2026-27/00048')
 OR NOT EXISTS (SELECT 1 FROM TRN_Invoice WHERE InvoiceId=52 AND InvoiceNumber='REG/INV/2026-27/00051' AND PaidAmount=0)
 OR NOT EXISTS (SELECT 1 FROM TRN_Invoice WHERE InvoiceId=53 AND InvoiceNumber='REG/INV/2026-27/00052')
 OR NOT EXISTS (SELECT 1 FROM TRN_Quotation WHERE QuotationId=10 AND QuotationNumber='REG/QTN/2026-27/00010')
 OR NOT EXISTS (SELECT 1 FROM TRN_Quotation WHERE QuotationId=13 AND QuotationNumber='REG/QTN/2026-27/00013')
 OR EXISTS (SELECT 1 FROM TRN_Invoice WHERE InvoiceNumber IN ('INV-000003','INV-000004'))
 OR EXISTS (SELECT 1 FROM TRN_Quotation WHERE QuotationNumber='REG/QTN/2026-27/00003')
BEGIN ROLLBACK; THROW 50000, 'Rows not in the expected state; nothing changed.', 1; END

UPDATE TRN_Invoice SET InvoiceNumber='INV-000003', ModifiedDate=@now WHERE InvoiceId=48;
UPDATE TRN_Invoice SET InvoiceNumber='INV-000004', ModifiedDate=@now WHERE InvoiceId=53;
UPDATE TRN_Invoice SET IsDeleted=1, IsActive=0, DeletedDate=@now, ModifiedDate=@now WHERE InvoiceId=52;

UPDATE TRN_Quotation SET QuotationNumber='REG/QTN/2026-27/00003', PdfPath=NULL, ModifiedDate=@now WHERE QuotationId=10;
UPDATE TRN_Quotation SET IsDeleted=1, IsActive=0, DeletedDate=@now, ModifiedDate=@now WHERE QuotationId=13;

INSERT TRN_AuditLog (UserName, Action, ModuleName, EntityName, EntityId, OldValue, NewValue, TimestampUtc, Result)
VALUES ('Data fix (owner request)','UPDATE','Finance','Invoice','48','{"InvoiceNumber":"REG/INV/2026-27/00048"}','{"InvoiceNumber":"INV-000003"}',@now,'Success'),
       ('Data fix (owner request)','UPDATE','Finance','Invoice','53','{"InvoiceNumber":"REG/INV/2026-27/00052"}','{"InvoiceNumber":"INV-000004"}',@now,'Success'),
       ('Data fix (owner request)','DELETE','Finance','Invoice','52','{"InvoiceNumber":"REG/INV/2026-27/00051"}',NULL,@now,'Success'),
       ('Data fix (owner request)','UPDATE','Finance','Quotation','10','{"QuotationNumber":"REG/QTN/2026-27/00010"}','{"QuotationNumber":"REG/QTN/2026-27/00003"}',@now,'Success'),
       ('Data fix (owner request)','DELETE','Finance','Quotation','13','{"QuotationNumber":"REG/QTN/2026-27/00013"}',NULL,@now,'Success');
COMMIT;
