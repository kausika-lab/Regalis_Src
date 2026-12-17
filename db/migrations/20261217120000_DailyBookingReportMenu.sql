/* 20261217120000_DailyBookingReportMenu.sql
   daily-booking-report kit (17 Dec 2026): Admin -> Reports & Analysis -> "Daily Booking Report".

   A screen is an MST_Menu row, so this is the only database change: no table, column, permission or setting.
   1. MST_Menu ADM_REPORTS_DAILY_BOOKINGS   child of ADM_REPORTS, route /admin/reports/daily-bookings, after
                                           "Occupancy" (30) and before "Customers" (40), permission REPORT.VIEW
                                           (the permission of the Reports & Analysis menu and of the new endpoint).
   2. MAP_RoleMenu                          the same roles that have the parent ADM_REPORTS menu (Dev: ADMIN,
                                           MANAGER, FINANCE), so the new row shows exactly where Reports shows.

   Idempotent, one transaction, ASCII only. Rollback: 20261217120000_DailyBookingReportMenu_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @now datetime2(7) = SYSUTCDATETIME();
DECLARE @reports int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_REPORTS' AND IsDeleted = 0);
DECLARE @perm int = (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'REPORT.VIEW');
IF @reports IS NULL OR @perm IS NULL
BEGIN
    ROLLBACK TRANSACTION;
    RAISERROR(N'ADM_REPORTS menu or REPORT.VIEW permission not found; nothing changed.', 16, 1);
    RETURN;
END

INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT @reports, N'ADM_REPORTS_DAILY_BOOKINGS', N'Daily Booking Report', N'Daily Booking Report', N'/admin/reports/daily-bookings', N'CalendarDays', 35,
       @perm, 2, 2, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_REPORTS_DAILY_BOOKINGS');

INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT rm.RoleId, m.MenuId
FROM dbo.MAP_RoleMenu rm
JOIN dbo.MST_Menu m ON m.MenuCode = N'ADM_REPORTS_DAILY_BOOKINGS' AND m.IsDeleted = 0
WHERE rm.MenuId = @reports
  AND NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = rm.RoleId AND x.MenuId = m.MenuId);

COMMIT TRANSACTION;
PRINT 'DailyBookingReportMenu migration applied.';
