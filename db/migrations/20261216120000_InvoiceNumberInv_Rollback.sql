/* 20261216120000_InvoiceNumberInv_Rollback.sql
   Puts the Invoice number sequence back to REG/INV/{FY}/{00001}, with the prefix, financial year
   and counter saved by the migration. Invoices already issued as INV-0000nn keep their numbers.
   Deploy the previous API build as well: the new one formats any prefix, but its seeder expects
   an Invoice row without a financial year and would add one at start.
   Idempotent. One transaction. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @before nvarchar(400) = (SELECT SettingValue FROM dbo.MST_AppSetting
                                  WHERE SettingKey = N'Invoice.NumberSequenceBefore');
IF @before IS NOT NULL
BEGIN
    DECLARE @p1 int = CHARINDEX(N'|', @before);
    DECLARE @p2 int = CHARINDEX(N'|', @before, @p1 + 1);
    DECLARE @id int = (SELECT TOP 1 NumberSequenceId FROM dbo.MST_NumberSequence
                        WHERE SequenceKey = N'Invoice' ORDER BY NumberSequenceId DESC);
    UPDATE dbo.MST_NumberSequence
       SET Prefix = LEFT(@before, @p1 - 1),
           FinancialYear = NULLIF(SUBSTRING(@before, @p1 + 1, @p2 - @p1 - 1), N''),
           CurrentValue = CAST(SUBSTRING(@before, @p2 + 1, 40) AS bigint)
     WHERE NumberSequenceId = @id AND Prefix = N'INV-';
    DELETE dbo.MST_AppSetting WHERE SettingKey = N'Invoice.NumberSequenceBefore';
END

SELECT NumberSequenceId, SequenceKey, Prefix, FinancialYear, CurrentValue
  FROM dbo.MST_NumberSequence WHERE SequenceKey = N'Invoice';
COMMIT;
