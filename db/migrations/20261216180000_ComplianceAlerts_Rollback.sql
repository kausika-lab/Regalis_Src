/* 20261216180000_ComplianceAlerts_Rollback.sql - undoes 20261216180000_ComplianceAlerts.sql.
   Removes the two settings. Compliance reminders already raised stay on the Notifications page (type 9); an API
   without the kit shows them under the first type chip. Idempotent. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;
DELETE FROM dbo.MST_AppSetting WHERE SettingKey IN (N'Reminders.ComplianceInApp.Enabled', N'Reminders.ComplianceInApp.StartDate');
PRINT CONCAT('MST_AppSetting compliance reminder rows removed: ', @@ROWCOUNT);
COMMIT TRANSACTION;
