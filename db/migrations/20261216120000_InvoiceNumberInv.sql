/* 20261216120000_InvoiceNumberInv.sql
   invoice-number-inv kit (16 Dec 2026): invoice numbers become one running series INV-000005,
   INV-000006, ... instead of REG/INV/{FY}/{00001}.

   The Invoice row of MST_NumberSequence (the latest one, which NumberSequenceService uses) gets
   Prefix 'INV-' and no financial year, so the service formats it as {Prefix}{n:D6}. Its counter is
   set to the highest number already on an INV- invoice (deleted invoices included, because
   UX_Invoice_Number still holds their numbers); on production that is INV-000004, so the next
   invoice is INV-000005. Nothing is hard-coded: the counter is read from TRN_Invoice.
   The API (same kit) also takes the higher of the counter and the highest INV- invoice on every
   new invoice, so a number typed in by hand is never issued twice.

   Existing invoices are not touched. Older Invoice rows for other financial years (none on
   production) are left as they are; the service only ever uses the latest row.

   Apply with the API stopped: the old API's seeder would otherwise add a new REG/INV row for
   the current financial year at its next start.
   Idempotent. One transaction. ASCII only.
   Rollback: 20261216120000_InvoiceNumberInv_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261216120000_InvoiceNumberInv.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @id int = (SELECT TOP 1 NumberSequenceId FROM dbo.MST_NumberSequence WITH (UPDLOCK, HOLDLOCK)
                    WHERE SequenceKey = N'Invoice' ORDER BY NumberSequenceId DESC);
IF @id IS NULL
    THROW 50000, 'MST_NumberSequence has no Invoice row; nothing changed.', 1;

DECLARE @max bigint = (SELECT ISNULL(MAX(TRY_CAST(SUBSTRING(InvoiceNumber, 5, 40) AS bigint)), 0)
                         FROM dbo.TRN_Invoice
                        WHERE LEFT(InvoiceNumber, 4) = N'INV-');

-- Keep the values being replaced, for the rollback.
IF NOT EXISTS (SELECT 1 FROM dbo.MST_AppSetting WHERE SettingKey = N'Invoice.NumberSequenceBefore')
    INSERT dbo.MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                               IsEditableByAdmin, IsSecret, CreatedBy, CreatedDate, IsActive, IsDeleted)
    SELECT N'Invoice.NumberSequenceBefore',
           CONCAT(Prefix, N'|', FinancialYear, N'|', CurrentValue),
           N'Invoice', N'string',
           N'Invoice number sequence before INV- numbering (Prefix|FinancialYear|CurrentValue); used by the rollback only',
           0, 0, NULL, SYSUTCDATETIME(), 1, 0
      FROM dbo.MST_NumberSequence WHERE NumberSequenceId = @id AND Prefix <> N'INV-';

UPDATE dbo.MST_NumberSequence
   SET Prefix = N'INV-',
       FinancialYear = NULL,
       CurrentValue = CASE WHEN Prefix = N'INV-' AND CurrentValue > @max THEN CurrentValue ELSE @max END
 WHERE NumberSequenceId = @id;

SELECT NumberSequenceId, SequenceKey, Prefix, FinancialYear, CurrentValue,
       NextInvoiceNumber = CONCAT(Prefix, RIGHT(CONCAT(N'000000', CurrentValue + 1), 6))
  FROM dbo.MST_NumberSequence WHERE NumberSequenceId = @id;

COMMIT;
