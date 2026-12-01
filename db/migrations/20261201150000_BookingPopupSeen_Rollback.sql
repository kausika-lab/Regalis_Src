/* 20261201150000_BookingPopupSeen_Rollback.sql
   Undoes 20261201150000_BookingPopupSeen.sql (booking-start-end-popup kit). Take the API part out first:
   the booking pop-up service is the only reader and writer of this table and setting.
   Drops TRN_BookingPopupSeen (the record of which pop-ups each customer has seen) and removes the
   Booking.PopupEndedShowDays setting. Idempotent, one transaction. ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.TRN_BookingPopupSeen', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.TRN_BookingPopupSeen;
    PRINT 'TRN_BookingPopupSeen dropped';
END
ELSE
    PRINT 'TRN_BookingPopupSeen not there; nothing to drop';

DELETE FROM dbo.MST_AppSetting WHERE SettingKey = N'Booking.PopupEndedShowDays';
PRINT CONCAT('MST_AppSetting Booking.PopupEndedShowDays rows removed: ', @@ROWCOUNT);

COMMIT TRANSACTION;
