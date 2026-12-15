-- Rollback of 20261215120000_VisitorsWhoIsComing.sql. Run it together with going back to the visitors kit API without
-- the "Who is coming" step. "Name to follow" rows (Kind 3) are removed from the attendee lists; named rows stay.
-- Idempotent; one transaction. ASCII only.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.MST_VisitorSetting', N'U') IS NOT NULL
    DELETE FROM dbo.MST_VisitorSetting WHERE SettingKey = N'rooms.attendeesRequiredToPay';
IF OBJECT_ID(N'dbo.TRN_BookingAttendee', N'U') IS NOT NULL
    DELETE FROM dbo.TRN_BookingAttendee WHERE Kind = 3;
IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(N'dbo.TRN_BookingAttendee') AND name = N'MS_Description'
           AND minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.TRN_BookingAttendee'), N'Kind', 'ColumnId'))
    EXEC sys.sp_dropextendedproperty @name = N'MS_Description',
        @level0type = N'SCHEMA', @level0name = N'dbo', @level1type = N'TABLE', @level1name = N'TRN_BookingAttendee', @level2type = N'COLUMN', @level2name = N'Kind';

COMMIT TRANSACTION;
GO
