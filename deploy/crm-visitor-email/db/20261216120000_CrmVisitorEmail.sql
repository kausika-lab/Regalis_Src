/* 20261216120000_CrmVisitorEmail.sql
   crm-visitor-email kit (16 Dec 2026): Admin -> CRM -> Website Visitors shows the visitor's email.

     TRN_CrmVisitor.UserId         bigint NULL   the customer account last signed in on this browser
     TRN_CrmVisitor.IdentifiedUtc  datetime2 NULL when UserId was last set
     IX_CrmVisitor_User            on UserId (filtered: UserId IS NOT NULL)

   No foreign key to MST_User: users are soft-deleted, never removed, and a visitor row is deleted by
   the CRM retention job on its own schedule. Existing rows stay NULL (they were anonymous); emails from
   enquiries / callbacks need no column (they come from the linked lead).

   Run BEFORE the new API goes live: the new API maps both columns and every visitor query reads them.
   Idempotent. One transaction. ASCII only.
   Rollback: 20261216120000_CrmVisitorEmail_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261216120000_CrmVisitorEmail.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF COL_LENGTH(N'dbo.TRN_CrmVisitor', N'UserId') IS NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.TRN_CrmVisitor ADD UserId bigint NULL;');
    PRINT 'TRN_CrmVisitor.UserId added';
END
ELSE
    PRINT 'TRN_CrmVisitor.UserId already exists';

IF COL_LENGTH(N'dbo.TRN_CrmVisitor', N'IdentifiedUtc') IS NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.TRN_CrmVisitor ADD IdentifiedUtc datetime2 NULL;');
    PRINT 'TRN_CrmVisitor.IdentifiedUtc added';
END
ELSE
    PRINT 'TRN_CrmVisitor.IdentifiedUtc already exists';

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.TRN_CrmVisitor') AND name = N'IX_CrmVisitor_User')
BEGIN
    EXEC (N'CREATE INDEX IX_CrmVisitor_User ON dbo.TRN_CrmVisitor (UserId) WHERE UserId IS NOT NULL;');
    PRINT 'IX_CrmVisitor_User created';
END

COMMIT TRANSACTION;

SELECT c.name AS ColumnName, t.name AS TypeName, c.is_nullable
FROM sys.columns c JOIN sys.types t ON t.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID(N'dbo.TRN_CrmVisitor') AND c.name IN (N'UserId', N'IdentifiedUtc');
