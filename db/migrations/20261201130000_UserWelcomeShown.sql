/* 20261201130000_UserWelcomeShown.sql
   welcome-popup kit (1 Dec 2026): MST_User.WelcomeShown, the "Welcome to Regalis Workspace!"
   pop-up flag of the Customer Portal.

     WelcomeShown bit NOT NULL, default constraint DF_User_WelcomeShown = 0.

   Every row that exists when this runs (customers and staff) gets 1: existing customers never see
   the pop-up (user decision, 1 Dec 2026). Rows inserted afterwards get 0 from the default, because
   the EF model does not map the column and so never sends it. Customers that an administrator
   created (CreatedBy set) are settled to 1 by the API the first time they are read; see the kit
   README.

   How: the column is added with a temporary default of 1 (SQL Server fills the existing rows with
   it), then that default is replaced by DF_User_WelcomeShown = 0. No UPDATE runs, so a second run
   can never mark a newly registered customer as welcomed.

   Idempotent: when the column already exists nothing changes. One transaction. ASCII only.
   Rollback: 20261201130000_UserWelcomeShown_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261201130000_UserWelcomeShown.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF COL_LENGTH(N'dbo.MST_User', N'WelcomeShown') IS NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.MST_User ADD WelcomeShown bit NOT NULL
              CONSTRAINT DF_User_WelcomeShown_Existing DEFAULT (1);');
    EXEC (N'ALTER TABLE dbo.MST_User DROP CONSTRAINT DF_User_WelcomeShown_Existing;');
    EXEC (N'ALTER TABLE dbo.MST_User ADD CONSTRAINT DF_User_WelcomeShown DEFAULT (0) FOR WelcomeShown;');
    PRINT 'MST_User.WelcomeShown added; every existing row = 1, new rows default 0';
END
ELSE
    PRINT 'MST_User.WelcomeShown already exists; nothing changed';

COMMIT TRANSACTION;

EXEC (N'SELECT WelcomeShown, COUNT(*) AS Users FROM dbo.MST_User GROUP BY WelcomeShown;');
SELECT dc.name AS DefaultConstraint, dc.definition
FROM sys.default_constraints dc
JOIN sys.columns c ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID(N'dbo.MST_User') AND c.name = N'WelcomeShown';
