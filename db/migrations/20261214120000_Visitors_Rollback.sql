-- Rollback of 20261214120000_Visitors.sql. Run it together with going back to an API without the visitors kit.
-- WARNING: drops the visitor tables, so every visit, timeline, invitation, attendee list and the do-not-admit list
-- are lost. Back the database up first if any of it is real. In-app notices already sent to members stay.
-- Idempotent; one transaction. ASCII only.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE rm FROM dbo.MAP_RoleMenu rm JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId WHERE m.MenuCode IN (N'ADM_VISITORS', N'ADM_VISITOR_LOG', N'CUST_VISITORS');
DELETE FROM dbo.MST_Menu WHERE MenuCode IN (N'ADM_VISITORS', N'ADM_VISITOR_LOG', N'CUST_VISITORS');
-- The Operations band was given to Sales / Front desk only for Visitors: take it back from every staff role that
-- has no other Operations row.
DELETE rm FROM dbo.MAP_RoleMenu rm
JOIN dbo.MST_Menu band ON band.MenuId = rm.MenuId AND band.MenuCode = N'ADM_SEC_OPERATIONS'
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x JOIN dbo.MST_Menu c ON c.MenuId = x.MenuId
                  WHERE x.RoleId = rm.RoleId AND c.ParentMenuId = band.MenuId);

DELETE rp FROM dbo.MAP_RolePermission rp JOIN dbo.MST_Permission p ON p.PermissionId = rp.PermissionId WHERE p.PermissionCode LIKE N'VISITOR.%';
DELETE FROM dbo.MST_Permission WHERE PermissionCode LIKE N'VISITOR.%';

IF OBJECT_ID(N'dbo.MST_VisitorSetting', N'U') IS NOT NULL DROP TABLE dbo.MST_VisitorSetting;
IF OBJECT_ID(N'dbo.TRN_VisitorContactHidden', N'U') IS NOT NULL DROP TABLE dbo.TRN_VisitorContactHidden;
IF OBJECT_ID(N'dbo.TRN_BookingAttendeeStatus', N'U') IS NOT NULL DROP TABLE dbo.TRN_BookingAttendeeStatus;
IF OBJECT_ID(N'dbo.TRN_BookingAttendee', N'U') IS NOT NULL DROP TABLE dbo.TRN_BookingAttendee;
IF OBJECT_ID(N'dbo.MST_VisitorDoNotAdmit', N'U') IS NOT NULL DROP TABLE dbo.MST_VisitorDoNotAdmit;
IF OBJECT_ID(N'dbo.TRN_VisitorReceptionToken', N'U') IS NOT NULL DROP TABLE dbo.TRN_VisitorReceptionToken;
IF OBJECT_ID(N'dbo.TRN_VisitorInvitation', N'U') IS NOT NULL DROP TABLE dbo.TRN_VisitorInvitation;
IF OBJECT_ID(N'dbo.TRN_VisitorEvent', N'U') IS NOT NULL DROP TABLE dbo.TRN_VisitorEvent;
IF OBJECT_ID(N'dbo.TRN_VisitorVisit', N'U') IS NOT NULL DROP TABLE dbo.TRN_VisitorVisit;
IF OBJECT_ID(N'dbo.MST_Visitor', N'U') IS NOT NULL DROP TABLE dbo.MST_Visitor;

COMMIT TRANSACTION;
PRINT 'Visitors rolled back.';
