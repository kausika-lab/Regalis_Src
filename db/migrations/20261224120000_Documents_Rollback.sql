-- Rollback of 20261224120000_Documents.sql. Run it together with going back to an API without the documents kit.
-- WARNING: drops the document tables, so every customer document record, version row, access log, company register
-- entry, template and setting is lost. The files under <UploadRoot>\documents stay on disk; delete that folder by
-- hand if they should go too. Back the database AND that folder up first if any of it is real.
-- In-app notices already sent to customers stay. Idempotent; one transaction. ASCII only.
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DELETE rm FROM dbo.MAP_RoleMenu rm JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId WHERE m.MenuCode IN (N'ADM_DOCUMENTS', N'CUST_DOCUMENTS');
DELETE FROM dbo.MST_Menu WHERE MenuCode IN (N'ADM_DOCUMENTS', N'CUST_DOCUMENTS');
-- The Operations band may have been given to a role only for Documents: take it back from every staff role that
-- has no other Operations row.
DELETE rm FROM dbo.MAP_RoleMenu rm
JOIN dbo.MST_Menu band ON band.MenuId = rm.MenuId AND band.MenuCode = N'ADM_SEC_OPERATIONS'
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x JOIN dbo.MST_Menu c ON c.MenuId = x.MenuId
                  WHERE x.RoleId = rm.RoleId AND c.ParentMenuId = band.MenuId);

DELETE rp FROM dbo.MAP_RolePermission rp JOIN dbo.MST_Permission p ON p.PermissionId = rp.PermissionId WHERE p.PermissionCode LIKE N'DOC.%';
DELETE FROM dbo.MST_Permission WHERE PermissionCode LIKE N'DOC.%';

IF OBJECT_ID(N'dbo.MST_DocumentSetting', N'U') IS NOT NULL DROP TABLE dbo.MST_DocumentSetting;
IF OBJECT_ID(N'dbo.MST_DocTemplate', N'U') IS NOT NULL DROP TABLE dbo.MST_DocTemplate;
IF OBJECT_ID(N'dbo.MST_DocCustomerPref', N'U') IS NOT NULL DROP TABLE dbo.MST_DocCustomerPref;
IF OBJECT_ID(N'dbo.TRN_DocumentEvent', N'U') IS NOT NULL DROP TABLE dbo.TRN_DocumentEvent;
IF OBJECT_ID(N'dbo.TRN_DocumentReminder', N'U') IS NOT NULL DROP TABLE dbo.TRN_DocumentReminder;
IF OBJECT_ID(N'dbo.TRN_CompanyDocumentVersion', N'U') IS NOT NULL DROP TABLE dbo.TRN_CompanyDocumentVersion;
IF OBJECT_ID(N'dbo.MST_CompanyDocument', N'U') IS NOT NULL DROP TABLE dbo.MST_CompanyDocument;
IF OBJECT_ID(N'dbo.MST_CompanyDocCategory', N'U') IS NOT NULL DROP TABLE dbo.MST_CompanyDocCategory;
IF OBJECT_ID(N'dbo.TRN_DocumentAccessLog', N'U') IS NOT NULL DROP TABLE dbo.TRN_DocumentAccessLog;
IF OBJECT_ID(N'dbo.TRN_DocumentVersion', N'U') IS NOT NULL DROP TABLE dbo.TRN_DocumentVersion;
IF OBJECT_ID(N'dbo.TRN_CustomerDocument', N'U') IS NOT NULL DROP TABLE dbo.TRN_CustomerDocument;
IF OBJECT_ID(N'dbo.MST_DocRequiredItem', N'U') IS NOT NULL DROP TABLE dbo.MST_DocRequiredItem;

COMMIT TRANSACTION;
PRINT 'Documents rolled back.';
