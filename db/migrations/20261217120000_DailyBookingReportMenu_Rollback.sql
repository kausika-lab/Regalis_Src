/* 20261217120000_DailyBookingReportMenu_Rollback.sql
   daily-booking-report kit: removes the Admin -> Reports & Analysis -> "Daily Booking Report" menu row and its role
   mappings. Run after the frontend and the DLLs are rolled back. Idempotent, one transaction, ASCII only.
   The row is deleted (not soft-deleted) because UX_Menu_Code is unique over every row, soft-deleted ones included,
   so a soft-deleted row would stop the migration from being applied again. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE rm FROM dbo.MAP_RoleMenu rm
JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId
WHERE m.MenuCode = N'ADM_REPORTS_DAILY_BOOKINGS';

DELETE FROM dbo.MST_Menu WHERE MenuCode = N'ADM_REPORTS_DAILY_BOOKINGS';

COMMIT TRANSACTION;
PRINT 'DailyBookingReportMenu rollback applied.';
