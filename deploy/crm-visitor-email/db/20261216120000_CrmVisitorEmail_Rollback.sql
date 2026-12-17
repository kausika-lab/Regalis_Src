/* 20261216120000_CrmVisitorEmail_Rollback.sql
   Undoes 20261216120000_CrmVisitorEmail.sql: drops IX_CrmVisitor_User and the TRN_CrmVisitor.UserId /
   IdentifiedUtc columns. Put the previous API back FIRST: the crm-visitor-email API reads both columns
   on every visitor query and fails with SQL error 207 without them. The links between visitors and
   signed-in customers are lost; lead links are untouched. Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.TRN_CrmVisitor') AND name = N'IX_CrmVisitor_User')
    EXEC (N'DROP INDEX IX_CrmVisitor_User ON dbo.TRN_CrmVisitor;');
IF COL_LENGTH(N'dbo.TRN_CrmVisitor', N'IdentifiedUtc') IS NOT NULL
    EXEC (N'ALTER TABLE dbo.TRN_CrmVisitor DROP COLUMN IdentifiedUtc;');
IF COL_LENGTH(N'dbo.TRN_CrmVisitor', N'UserId') IS NOT NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.TRN_CrmVisitor DROP COLUMN UserId;');
    PRINT 'TRN_CrmVisitor.UserId and IdentifiedUtc dropped';
END
ELSE
    PRINT 'TRN_CrmVisitor.UserId not present; nothing changed';

COMMIT TRANSACTION;
