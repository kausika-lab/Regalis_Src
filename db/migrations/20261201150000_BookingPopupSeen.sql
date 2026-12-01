/* 20261201150000_BookingPopupSeen.sql
   booking-start-end-popup kit (1 Dec 2026): the Customer Portal's "Your Booking Has Started!" and
   "Your Booking Has Ended!" pop-ups.

   1. TRN_BookingPopupSeen: one row per booking (or pass) and kind once the customer has seen that
      pop-up, so each one shows only once per booking, across sign-ins and devices.
        SourceType  1 = TRN_Booking (desk, cabin, meeting room, virtual office workspace booking)
                    2 = TRN_CustomerPass (day pass, monthly membership, virtual office plan)
        SourceId    BookingId or CustomerPassId
        Kind        1 = Started, 2 = Ended
        Origin      1 = the customer closed it (OK, close button, Escape, outside click)
                    2 = settled at release by this migration (never shown)
      Unique (SourceType, SourceId, Kind). Insert-only: the API never updates or deletes a row.
      No foreign key: SourceId points at one of two tables, chosen by SourceType.

   2. Release settling (runs only in the run that creates the table): for every booking and pass whose
      start time (or end time) has already been reached, the Started (or Ended) pop-up is recorded as
      Origin 2, so nobody is flooded with old messages when this goes live (user decision, 1 Dec 2026).
      The times are worked out exactly as the API does (see the kit README):
        booking  StartUtc / EndUtc as stored
        pass     ValidFrom at the centre's opening time (IST), ValidTo at its closing time (IST);
                 no opening time -> 00:00, no closing time after the opening time -> end of the day
      Every status is settled (cancelled ones too): harmless, and it keeps this rule simple.

   3. MST_AppSetting Booking.PopupEndedShowDays = 7: how many days after the end a missed "Ended"
      pop-up is still shown on the customer's next visit. Inserted only when missing.

   Idempotent: when the table exists nothing is created or settled again (a second run can never mark
   a pop-up that became due after release as shown). One transaction. ASCII only. No trigger.
   Rollback: 20261201150000_BookingPopupSeen_Rollback.sql
     sqlcmd -S <server> -d <database> -E -C -I -b -i 20261201150000_BookingPopupSeen.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.TRN_BookingPopupSeen', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TRN_BookingPopupSeen
    (
        BookingPopupSeenId bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_BookingPopupSeen PRIMARY KEY,
        CustomerId bigint NOT NULL,
        SourceType tinyint NOT NULL CONSTRAINT CK_BookingPopupSeen_SourceType CHECK (SourceType IN (1, 2)),
        SourceId bigint NOT NULL,
        Kind tinyint NOT NULL CONSTRAINT CK_BookingPopupSeen_Kind CHECK (Kind IN (1, 2)),
        Origin tinyint NOT NULL CONSTRAINT CK_BookingPopupSeen_Origin CHECK (Origin IN (1, 2)),
        SeenUtc datetime2(7) NOT NULL CONSTRAINT DF_BookingPopupSeen_SeenUtc DEFAULT (SYSUTCDATETIME())
    );
    CREATE UNIQUE INDEX UX_BookingPopupSeen_Source_Kind ON dbo.TRN_BookingPopupSeen (SourceType, SourceId, Kind);
    CREATE INDEX IX_BookingPopupSeen_Customer ON dbo.TRN_BookingPopupSeen (CustomerId);
    PRINT 'TRN_BookingPopupSeen created';

    DECLARE @now datetime2(7) = SYSUTCDATETIME();

    -- Bookings: start / end as stored.
    INSERT INTO dbo.TRN_BookingPopupSeen (CustomerId, SourceType, SourceId, Kind, Origin, SeenUtc)
    SELECT b.CustomerId, 1, b.BookingId, 1, 2, @now FROM dbo.TRN_Booking b WHERE b.StartUtc <= @now;
    INSERT INTO dbo.TRN_BookingPopupSeen (CustomerId, SourceType, SourceId, Kind, Origin, SeenUtc)
    SELECT b.CustomerId, 1, b.BookingId, 2, 2, @now FROM dbo.TRN_Booking b WHERE b.EndUtc <= @now;

    -- Passes: the centre's opening / closing time in IST (UTC+05:30, no daylight saving) -> UTC.
    ;WITH w AS
    (
        SELECT p.CustomerPassId, p.CustomerId,
               DATEADD(MINUTE, -330, DATEADD(SECOND, ISNULL(DATEDIFF(SECOND, CAST('00:00' AS time), l.WorkingHoursStart), 0),
                                     CAST(p.ValidFrom AS datetime2(7)))) AS StartUtc,
               DATEADD(MINUTE, -330,
                   CASE WHEN l.WorkingHoursEnd IS NOT NULL AND l.WorkingHoursEnd > ISNULL(l.WorkingHoursStart, CAST('00:00' AS time))
                        THEN DATEADD(SECOND, DATEDIFF(SECOND, CAST('00:00' AS time), l.WorkingHoursEnd), CAST(p.ValidTo AS datetime2(7)))
                        ELSE DATEADD(DAY, 1, CAST(p.ValidTo AS datetime2(7))) END) AS EndUtc
        FROM dbo.TRN_CustomerPass p
        LEFT JOIN dbo.MST_Location l ON l.LocationId = p.LocationId
    )
    INSERT INTO dbo.TRN_BookingPopupSeen (CustomerId, SourceType, SourceId, Kind, Origin, SeenUtc)
    SELECT w.CustomerId, 2, w.CustomerPassId, k.Kind, 2, @now
    FROM w
    CROSS JOIN (VALUES (1), (2)) k(Kind)
    WHERE (k.Kind = 1 AND w.StartUtc <= @now) OR (k.Kind = 2 AND w.EndUtc <= @now);

    PRINT 'existing bookings and passes settled (Origin 2)';
END
ELSE
    PRINT 'TRN_BookingPopupSeen already exists; nothing created or settled';

IF NOT EXISTS (SELECT 1 FROM dbo.MST_AppSetting WHERE SettingKey = N'Booking.PopupEndedShowDays')
BEGIN
    INSERT INTO dbo.MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description, IsEditableByAdmin, IsSecret,
                                    CreatedDate, IsActive, IsDeleted)
    VALUES (N'Booking.PopupEndedShowDays', N'7', N'Booking', N'int',
            N'Customer Portal: a missed "Your Booking Has Ended!" pop-up is still shown on the next visit for this many days after the end',
            1, 0, SYSUTCDATETIME(), 1, 0);
    PRINT 'MST_AppSetting Booking.PopupEndedShowDays = 7 added';
END
ELSE
    PRINT 'MST_AppSetting Booking.PopupEndedShowDays already exists; left as it is';

COMMIT TRANSACTION;

SELECT SourceType, Kind, Origin, COUNT(*) AS Rows FROM dbo.TRN_BookingPopupSeen GROUP BY SourceType, Kind, Origin ORDER BY 1, 2, 3;
SELECT SettingKey, SettingValue FROM dbo.MST_AppSetting WHERE SettingKey = N'Booking.PopupEndedShowDays';
