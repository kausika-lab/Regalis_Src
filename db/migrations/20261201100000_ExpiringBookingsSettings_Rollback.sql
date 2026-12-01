-- expiring-bookings kit (1 Dec 2026): rollback of 20261201100000_ExpiringBookingsSettings.sql.
-- Removes the three Dashboard.ExpiringBookings* settings. Run after the DLLs are rolled back; with the kit
-- still installed a missing row means the built-in default (30 / 7 / 2). ASCII only.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
DELETE FROM MST_AppSetting WHERE SettingKey IN (N'Dashboard.ExpiringBookingsWindowDays', N'Dashboard.ExpiringBookingsWarnDays', N'Dashboard.ExpiringBookingsUrgentDays');
COMMIT TRANSACTION;
SELECT COUNT(*) AS RemainingRows FROM MST_AppSetting WHERE SettingKey LIKE N'Dashboard.ExpiringBookings%';
