-- Visitor Management: "Who is coming" step in the meeting room booking wizard (kit deploy/visitors, 15 Dec 2026).
-- Adds the setting rooms.attendeesRequiredToPay (attendees_required_to_pay: off / soft / hard, default soft) and
-- documents attendee kind 3 ("name to follow"). The names typed in the wizard are saved in TRN_BookingAttendee on the
-- pending booking with no VisitId; visits are created only when the booking is confirmed. No table or column changes,
-- nothing existing renamed or moved. No triggers.
--
-- Idempotent; one transaction. ASCII only.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261215120000_VisitorsWhoIsComing.sql
-- Needs 20261214120000_Visitors.sql first. Rollback: 20261215120000_VisitorsWhoIsComing_Rollback.sql
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.MST_VisitorSetting', N'U') IS NULL
    THROW 50001, 'Run 20261214120000_Visitors.sql first.', 1;

INSERT INTO dbo.MST_VisitorSetting (SettingKey, SettingValue, UpdatedBy, UpdatedUtc)
SELECT N'rooms.attendeesRequiredToPay', N'soft', NULL, SYSUTCDATETIME()
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_VisitorSetting x WHERE x.SettingKey = N'rooms.attendeesRequiredToPay');

-- Kind: 1 Member, 2 Guest, 3 Name to follow (documentation only; the column has no check constraint).
IF NOT EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(N'dbo.TRN_BookingAttendee') AND name = N'MS_Description'
               AND minor_id = COLUMNPROPERTY(OBJECT_ID(N'dbo.TRN_BookingAttendee'), N'Kind', 'ColumnId'))
    EXEC sys.sp_addextendedproperty @name = N'MS_Description', @value = N'1 Member, 2 Guest, 3 Name to follow',
        @level0type = N'SCHEMA', @level0name = N'dbo', @level1type = N'TABLE', @level1name = N'TRN_BookingAttendee', @level2type = N'COLUMN', @level2name = N'Kind';

COMMIT TRANSACTION;
GO
