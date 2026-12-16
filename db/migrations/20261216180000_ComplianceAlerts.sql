/* 20261216180000_ComplianceAlerts.sql
   compliance-alerts kit (16 Dec 2026): Compliance Calendar tasks raise reminders on the admin Notifications page
   (type 9 Compliance, no schema change: TRN_AdminNotification.Type is a tinyint) on their due date, and a new
   overdue reminder every day after it until the task is marked Filed (user decisions, 16 Dec 2026).

   1. MST_AppSetting Reminders.ComplianceInApp.Enabled = true   in-app compliance reminders on / off
   2. MST_AppSetting Reminders.ComplianceInApp.StartDate = the IST date this script runs: only tasks due on or after
      it are reminded, so the old, never-marked backlog does not flood the panel (user decision). Move it back
      in Settings to include older overdue tasks.

   Idempotent (an existing row is left as it is), one transaction, ASCII only.
   Rollback: 20261216180000_ComplianceAlerts_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @now datetime2(3) = SYSUTCDATETIME();
DECLARE @today nvarchar(10) = CONVERT(nvarchar(10), CAST(DATEADD(MINUTE, 330, SYSUTCDATETIME()) AS date), 23);

IF NOT EXISTS (SELECT 1 FROM dbo.MST_AppSetting WHERE SettingKey = N'Reminders.ComplianceInApp.Enabled')
BEGIN
    INSERT INTO dbo.MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description, IsEditableByAdmin, IsSecret,
                                    CreatedDate, IsActive, IsDeleted)
    VALUES (N'Reminders.ComplianceInApp.Enabled', N'true', N'Reminders', N'bool',
            N'Compliance Calendar tasks show on the admin Notifications page on their due date, and every day after it until they are marked Filed. In-app only; does not depend on Reminders.Enabled.',
            1, 0, @now, 1, 0);
    PRINT 'MST_AppSetting Reminders.ComplianceInApp.Enabled = true added';
END
ELSE PRINT 'MST_AppSetting Reminders.ComplianceInApp.Enabled already there';

IF NOT EXISTS (SELECT 1 FROM dbo.MST_AppSetting WHERE SettingKey = N'Reminders.ComplianceInApp.StartDate')
BEGIN
    INSERT INTO dbo.MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description, IsEditableByAdmin, IsSecret,
                                    CreatedDate, IsActive, IsDeleted)
    VALUES (N'Reminders.ComplianceInApp.StartDate', @today, N'Reminders', N'string',
            N'Compliance reminders cover tasks due on or after this date (yyyy-MM-dd). Older overdue tasks are not reminded.',
            1, 0, @now, 1, 0);
    PRINT CONCAT('MST_AppSetting Reminders.ComplianceInApp.StartDate = ', @today, ' added');
END
ELSE PRINT 'MST_AppSetting Reminders.ComplianceInApp.StartDate already there';

COMMIT TRANSACTION;
