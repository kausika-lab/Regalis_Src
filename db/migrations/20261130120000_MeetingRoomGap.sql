-- meeting-room-slots kit (30 Nov 2026): Booking.MeetingRoomGapMinutes.
-- The gap kept free before and after every Meeting Room booking (workspace type code
-- MEETING_ROOM). Meeting Room start times are the location's opening time, then every
-- (60 + gap) minutes: 08:00, 09:10, 10:20 ... with the default 10. No other workspace type
-- reads this key. 0 = no gap and an hourly grid.
-- Safe to run more than once: the row is inserted only when the key is missing.
-- ASCII only on purpose (see sqlcmd notes).
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261130120000_MeetingRoomGap.sql

SET XACT_ABORT ON;
BEGIN TRANSACTION;

INSERT INTO MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description,
                            IsEditableByAdmin, IsSecret, CreatedDate, IsActive, IsDeleted)
SELECT N'Booking.MeetingRoomGapMinutes', N'10', N'Booking', N'int',
       N'Meeting rooms: minutes kept free before and after every booking; start times are opening time + every (60 + gap) minutes',
       1, 0, SYSUTCDATETIME(), 1, 0
WHERE NOT EXISTS (SELECT 1 FROM MST_AppSetting WHERE SettingKey = N'Booking.MeetingRoomGapMinutes');

COMMIT TRANSACTION;

SELECT SettingKey, SettingValue, SettingGroup, DataType FROM MST_AppSetting WHERE SettingKey = N'Booking.MeetingRoomGapMinutes';
