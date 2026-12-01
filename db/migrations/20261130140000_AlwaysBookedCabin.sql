/* 20261130140000_AlwaysBookedCabin.sql
   "The Throne" (1-seater cabin, workspace code CAB-C-03) is always booked (30 Nov 2026).

   Adds one workspace block on CAB-C-03 from now until 31 Dec 2099 (BlockReason 2 = InternalUse,
   note 'Always booked'). The API already treats an active block as occupied, so the cabin cannot
   be picked or booked for any date, hour or monthly term, in the customer portal and in
   Admin > Bookings > New booking. The front-end part of kit deploy/always-booked-cabin makes the
   monthly list read "Booked" for blocked workspaces (was "Not available").

   Existing bookings on CAB-C-03 are NOT cancelled; the script lists any that end in the future.
   An admin can release the block later from Admin > Calendar, or run the rollback.

   Idempotent: re-running adds nothing when an active 'Always booked' block exists.
   Rollback: 20261130140000_AlwaysBookedCabin_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;

DECLARE @code nvarchar(50) = N'CAB-C-03';
DECLARE @wsId int, @locId int, @by bigint;

SELECT @wsId = WorkspaceId, @locId = LocationId
  FROM MST_Workspace
 WHERE WorkspaceCode = @code AND IsDeleted = 0;

IF @wsId IS NULL
BEGIN
    PRINT CONCAT('WARNING: workspace ', @code, ' not found; nothing changed.');
    RETURN;
END

/* Who the block is recorded against: the first active admin user. */
SELECT TOP 1 @by = u.UserId
  FROM MST_User u
 WHERE u.IsDeleted = 0 AND u.IsActive = 1
   AND EXISTS (SELECT 1 FROM MAP_UserRole ur JOIN MST_Role r ON r.RoleId = ur.RoleId
                WHERE ur.UserId = u.UserId AND r.RoleName LIKE N'%Admin%')
 ORDER BY u.UserId;
IF @by IS NULL SELECT @by = MIN(UserId) FROM MST_User;

BEGIN TRAN;

IF NOT EXISTS (SELECT 1 FROM TRN_WorkspaceBlock
                WHERE WorkspaceId = @wsId AND IsActive = 1 AND IsDeleted = 0
                  AND ReasonNotes = N'Always booked' AND EndUtc >= '2099-12-31')
BEGIN
    INSERT INTO TRN_WorkspaceBlock
        (WorkspaceId, LocationId, StartUtc, EndUtc, BlockReason, ReasonNotes,
         BlockedByUserId, CreatedBy, CreatedDate, IsActive, IsDeleted)
    VALUES
        (@wsId, @locId, DATEADD(MINUTE, -1, SYSUTCDATETIME()), '2099-12-31T18:29:59', 2, N'Always booked',
         @by, @by, SYSUTCDATETIME(), 1, 0);
    PRINT CONCAT('Always-booked block added on ', @code, ': ', @@ROWCOUNT);
END
ELSE
    PRINT CONCAT('Always-booked block already present on ', @code, '; nothing changed.');

COMMIT;

SELECT WorkspaceBlockId, WorkspaceId, StartUtc, EndUtc, BlockReason, ReasonNotes, IsActive
  FROM TRN_WorkspaceBlock
 WHERE WorkspaceId = @wsId AND ReasonNotes = N'Always booked';

/* Bookings on this cabin that still run into the future (kept; review them by hand). */
SELECT BookingId, StartUtc, EndUtc, Status
  FROM TRN_Booking
 WHERE WorkspaceId = @wsId AND EndUtc > SYSUTCDATETIME();
