/* 20261130140000_AlwaysBookedCabin_Rollback.sql
   Undoes 20261130140000_AlwaysBookedCabin.sql: the 'Always booked' block on CAB-C-03 is released
   (IsActive = 0, ReleasedUtc set), so the cabin is bookable again. The front-end label
   change is rolled back separately (see deploy/always-booked-cabin/README.md). */
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
BEGIN TRAN;

UPDATE k
   SET IsActive = 0, ReleasedUtc = SYSUTCDATETIME(), ReleasedByUserId = k.BlockedByUserId,
       ModifiedBy = k.BlockedByUserId, ModifiedDate = SYSUTCDATETIME()
  FROM TRN_WorkspaceBlock k
  JOIN MST_Workspace w ON w.WorkspaceId = k.WorkspaceId
 WHERE w.WorkspaceCode = N'CAB-C-03' AND k.ReasonNotes = N'Always booked' AND k.IsActive = 1;
PRINT CONCAT('Always-booked block released: ', @@ROWCOUNT);

COMMIT;
