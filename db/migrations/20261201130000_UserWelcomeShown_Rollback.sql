/* 20261201130000_UserWelcomeShown_Rollback.sql
   Undoes 20261201130000_UserWelcomeShown.sql: drops the default constraint and the
   MST_User.WelcomeShown column. Take the welcome-popup API (WelcomePopupController) out first:
   with the column gone its two endpoints fail with SQL error 207. Nothing else reads the column.
   Safe to run more than once. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.DF_User_WelcomeShown', N'D') IS NOT NULL
    EXEC (N'ALTER TABLE dbo.MST_User DROP CONSTRAINT DF_User_WelcomeShown;');
IF OBJECT_ID(N'dbo.DF_User_WelcomeShown_Existing', N'D') IS NOT NULL
    EXEC (N'ALTER TABLE dbo.MST_User DROP CONSTRAINT DF_User_WelcomeShown_Existing;');
IF COL_LENGTH(N'dbo.MST_User', N'WelcomeShown') IS NOT NULL
BEGIN
    EXEC (N'ALTER TABLE dbo.MST_User DROP COLUMN WelcomeShown;');
    PRINT 'MST_User.WelcomeShown dropped';
END
ELSE
    PRINT 'MST_User.WelcomeShown not present; nothing changed';

COMMIT TRANSACTION;
