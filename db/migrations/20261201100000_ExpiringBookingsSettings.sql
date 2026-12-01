-- expiring-bookings kit (1 Dec 2026): settings for the admin dashboard's "Expiring Bookings" card.
--   Dashboard.ExpiringBookingsWindowDays  30  terms whose last day is today .. today + N days (IST) are listed
--   Dashboard.ExpiringBookingsWarnDays     7  N days left or fewer: amber badge
--   Dashboard.ExpiringBookingsUrgentDays   2  N days left or fewer (and "Ends today"): red badge
-- With a row missing the API uses the same built-in numbers. No table, column, permission or menu change.
-- Safe to run more than once: a row is inserted only when its key is missing. ASCII only on purpose.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261201100000_ExpiringBookingsSettings.sql

SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT v.SettingKey, v.SettingValue, N'Dashboard', N'int', v.Description, 1, 0, SYSUTCDATETIME(), 1, 0
FROM (VALUES
  (N'Dashboard.ExpiringBookingsWindowDays', N'30', N'Admin dashboard, Expiring Bookings: list monthly desk / cabin bookings and Virtual Office terms whose last day is within this many days (1-366)'),
  (N'Dashboard.ExpiringBookingsWarnDays',   N'7',  N'Admin dashboard, Expiring Bookings: amber badge at this many days left or fewer'),
  (N'Dashboard.ExpiringBookingsUrgentDays', N'2',  N'Admin dashboard, Expiring Bookings: red badge at this many days left or fewer (and on the last day)')
) AS v(SettingKey, SettingValue, Description)
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting s WHERE s.SettingKey = v.SettingKey);

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue, SettingGroup, DataType FROM MST_AppSetting WHERE SettingKey LIKE N'Dashboard.ExpiringBookings%' ORDER BY SettingKey;
