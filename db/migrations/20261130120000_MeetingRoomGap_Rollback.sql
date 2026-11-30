-- Rollback of 20261130120000_MeetingRoomGap.sql (meeting-room-slots kit).
-- Run it only after the kit's DLLs are removed: while they are installed, a missing row
-- means the built-in default of 10 minutes, not "no gap".
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261130120000_MeetingRoomGap_Rollback.sql

SET XACT_ABORT ON;
BEGIN TRANSACTION;
DELETE FROM MST_AppSetting WHERE SettingKey = N'Booking.MeetingRoomGapMinutes';
COMMIT TRANSACTION;

SELECT COUNT(*) AS RemainingRows FROM MST_AppSetting WHERE SettingKey = N'Booking.MeetingRoomGapMinutes';
