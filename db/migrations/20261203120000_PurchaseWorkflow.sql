/* 20261203120000_PurchaseWorkflow.sql
   purchase-workflow kit (3 Dec 2026): the connected Purchase Management workflow
   (supplier -> PO -> bills against the PO by amount -> approval -> vendor payments -> PDFs,
   purchase dashboard, expense extras). Needs the Billing & Finance migrations first
   (20261101165945_BillingFinance, 20261101170000_BillingFinanceAccess).

   1. TRN_PurchaseWorkflowEvent  append-only history: a PO becoming Partially / Fully Billed (and back
                                 when a bill is cancelled), a PO emailed to the supplier or edited while
                                 awaiting approval, a vendor payment recorded or reversed.
                                 EntityType 1 PO, 2 bill, 3 vendor payment, 4 supplier, 5 expense.
                                 No foreign key: EntityId points at one of several tables.
   2. TRN_VendorPaymentRequest   one row per idempotency key sent by the vendor-payment screen, so a
                                 double click or a retry returns the first payment instead of paying twice.
   3. TRN_ExpenseDetail          1:1 side table of TRN_Expense: vendor typed by hand, GST rate and amount,
                                 payment reference. (No new column on TRN_Expense.)
   4. MST_AppSetting Purchase.DuplicatePaymentWindowSeconds = 60: the same vendor payment (supplier,
      date, amount, mode, reference, bills) by the same person within this many seconds is refused.
   5. Sidebar (user decision, 3 Dec 2026): a separate "Purchase Management" group in the Finance section, after
      Billing & Finance, holding Dashboard (new, /admin/billing/purchase-dashboard, BILL.VIEW), Suppliers, Purchase
      Orders, Purchase Bills, Vendor Payments and Expenses. The five existing rows are MOVED out of Billing & Finance
      (MONEY OUT), not copied, so nothing shows twice; their routes and permissions do not change. The group row
      (ADM_PURCHASE, permission PURCHASE.VIEW) goes to every role that sees any of its pages.
   6. User decision (3 Dec 2026): anyone who can edit purchase orders may approve them; no separate
      permission. PURCHASE.APPROVE is granted to every role that holds PURCHASE.EDIT (on Dev they all
      have it already, so this inserts nothing there).

   Idempotent, one transaction, ASCII only, no trigger.
   Rollback: 20261203120000_PurchaseWorkflow_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @now datetime2(3) = SYSUTCDATETIME();

IF OBJECT_ID(N'dbo.TRN_Expense', N'U') IS NULL OR OBJECT_ID(N'dbo.TRN_PurchaseBill', N'U') IS NULL
BEGIN
    RAISERROR('TRN_Expense or TRN_PurchaseBill is missing: run the Billing & Finance migrations first. Nothing changed.', 16, 1);
    ROLLBACK TRANSACTION;
    RETURN;
END;

-- 1 -------------------------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.TRN_PurchaseWorkflowEvent', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TRN_PurchaseWorkflowEvent (
        PurchaseWorkflowEventId bigint IDENTITY(1,1) NOT NULL,
        EntityType tinyint NOT NULL,
        EntityId bigint NOT NULL,
        EventType nvarchar(60) NOT NULL,
        Detail nvarchar(1000) NULL,
        Amount decimal(18,2) NULL,
        UserId bigint NULL,
        EventUtc datetime2(3) NOT NULL,
        CONSTRAINT PK_TRN_PurchaseWorkflowEvent PRIMARY KEY (PurchaseWorkflowEventId),
        CONSTRAINT CK_PurchaseWorkflowEvent_Entity CHECK (EntityType BETWEEN 1 AND 5)
    );
    CREATE INDEX IX_PurchaseWorkflowEvent_Entity ON dbo.TRN_PurchaseWorkflowEvent (EntityType, EntityId);
    PRINT 'TRN_PurchaseWorkflowEvent created';
END
ELSE PRINT 'TRN_PurchaseWorkflowEvent already there';

-- 2 -------------------------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.TRN_VendorPaymentRequest', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TRN_VendorPaymentRequest (
        VendorPaymentRequestId bigint IDENTITY(1,1) NOT NULL,
        IdempotencyKey nvarchar(64) NOT NULL,
        SupplierId int NOT NULL,
        VendorPaymentId bigint NULL,
        RequestHash nvarchar(64) NULL,
        UserId bigint NOT NULL,
        CreatedUtc datetime2(3) NOT NULL,
        CONSTRAINT PK_TRN_VendorPaymentRequest PRIMARY KEY (VendorPaymentRequestId)
    );
    CREATE UNIQUE INDEX UX_VendorPaymentRequest_Key ON dbo.TRN_VendorPaymentRequest (IdempotencyKey);
    PRINT 'TRN_VendorPaymentRequest created';
END
ELSE PRINT 'TRN_VendorPaymentRequest already there';
IF COL_LENGTH(N'dbo.TRN_VendorPaymentRequest', N'RequestHash') IS NULL
BEGIN
    ALTER TABLE dbo.TRN_VendorPaymentRequest ADD RequestHash nvarchar(64) NULL;
    PRINT 'TRN_VendorPaymentRequest.RequestHash added';
END;

-- 3 -------------------------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.TRN_ExpenseDetail', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TRN_ExpenseDetail (
        ExpenseId bigint NOT NULL,
        VendorName nvarchar(200) NULL,
        GstRate decimal(5,2) NULL,
        GstAmount decimal(18,2) NOT NULL,
        PaymentReference nvarchar(100) NULL,
        CreatedBy bigint NULL,
        CreatedDate datetime2(3) NOT NULL,
        ModifiedBy bigint NULL,
        ModifiedDate datetime2(3) NULL,
        IsActive bit NOT NULL,
        IsDeleted bit NOT NULL,
        DeletedBy bigint NULL,
        DeletedDate datetime2(3) NULL,
        CONSTRAINT PK_TRN_ExpenseDetail PRIMARY KEY (ExpenseId),
        CONSTRAINT CK_ExpenseDetail_Gst CHECK (GstAmount >= 0 AND (GstRate IS NULL OR (GstRate >= 0 AND GstRate <= 28))),
        CONSTRAINT FK_TRN_ExpenseDetail_TRN_Expense_ExpenseId FOREIGN KEY (ExpenseId) REFERENCES dbo.TRN_Expense (ExpenseId) ON DELETE NO ACTION
    );
    PRINT 'TRN_ExpenseDetail created';
END
ELSE PRINT 'TRN_ExpenseDetail already there';

-- 4 -------------------------------------------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM dbo.MST_AppSetting WHERE SettingKey = N'Purchase.DuplicatePaymentWindowSeconds')
BEGIN
    INSERT INTO dbo.MST_AppSetting (SettingKey, SettingValue, SettingGroup, DataType, Description, IsEditableByAdmin, IsSecret,
                                    CreatedDate, IsActive, IsDeleted)
    VALUES (N'Purchase.DuplicatePaymentWindowSeconds', N'60', N'Bill', N'int',
            N'A vendor payment identical to one the same person recorded this many seconds earlier (supplier, date, amount, mode, reference, bills) is refused as a double submission. 0 turns the check off.',
            1, 0, @now, 1, 0);
    PRINT 'MST_AppSetting Purchase.DuplicatePaymentWindowSeconds = 60 added';
END
ELSE PRINT 'MST_AppSetting Purchase.DuplicatePaymentWindowSeconds already there';

-- 5 -------------------------------------------------------------------------------------------
DECLARE @finance int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_FINANCE' AND IsDeleted = 0);
DECLARE @billView int = (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'BILL.VIEW' AND IsDeleted = 0);
IF @finance IS NULL OR @billView IS NULL
BEGIN
    RAISERROR('ADM_FINANCE menu row or BILL.VIEW permission not found - nothing changed.', 16, 1);
    ROLLBACK TRANSACTION;
    RETURN;
END;

IF NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD' AND IsDeleted = 0)
BEGIN
    INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible,
                              CreatedDate, IsActive, IsDeleted)
    VALUES (@finance, N'ADM_FINANCE_PURCHASE_DASHBOARD', N'Purchase Dashboard', N'Purchase Dashboard', N'/admin/billing/purchase-dashboard',
            N'LayoutDashboard', 48, @billView, 2, 2, 1, @now, 1, 0);
    PRINT 'MST_Menu ADM_FINANCE_PURCHASE_DASHBOARD added';
END
ELSE PRINT 'MST_Menu ADM_FINANCE_PURCHASE_DASHBOARD already there';

INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT DISTINCT rp.RoleId, m.MenuId
FROM dbo.MST_Menu m
JOIN dbo.MAP_RolePermission rp ON rp.PermissionId = m.PermissionId
JOIN dbo.MST_Role r ON r.RoleId = rp.RoleId AND r.RoleCode <> N'CUSTOMER'
WHERE m.MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD' AND m.IsDeleted = 0
  AND NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = rp.RoleId AND x.MenuId = m.MenuId);
PRINT CONCAT('MAP_RoleMenu rows added for the Purchase Dashboard: ', @@ROWCOUNT);

-- 5b. The Purchase Management group, and the pages moved into it.
DECLARE @section int = (SELECT ParentMenuId FROM dbo.MST_Menu WHERE MenuId = @finance);
IF NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_PURCHASE' AND IsDeleted = 0)
BEGIN
    INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible,
                              CreatedDate, IsActive, IsDeleted)
    VALUES (@section, N'ADM_PURCHASE', N'Purchase Management', N'Purchase Management', N'/admin/billing/purchase-dashboard', N'ShoppingCart',
            (SELECT DisplayOrder FROM dbo.MST_Menu WHERE MenuId = @finance) + 5,
            (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'PURCHASE.VIEW' AND IsDeleted = 0), 2, 1, 1, @now, 1, 0);
    PRINT 'MST_Menu ADM_PURCHASE (Purchase Management) added';
END
ELSE PRINT 'MST_Menu ADM_PURCHASE already there';
DECLARE @purchase int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_PURCHASE' AND IsDeleted = 0);

DECLARE @move TABLE (Code nvarchar(100), DisplayOrder int, Display nvarchar(100) NULL);
INSERT INTO @move VALUES
    (N'ADM_FINANCE_PURCHASE_DASHBOARD', 10, N'Dashboard'),
    (N'ADM_FINANCE_SUPPLIERS',          20, NULL),
    (N'ADM_FINANCE_PO',                 30, NULL),
    (N'ADM_FINANCE_BILLS',              40, NULL),
    (N'ADM_FINANCE_VENDOR_PAYMENTS',    50, NULL),
    (N'ADM_FINANCE_EXPENSES',           60, NULL);
UPDATE m SET ParentMenuId = @purchase, DisplayOrder = mv.DisplayOrder, MenuLevel = 2,
             MenuName = ISNULL(mv.Display, m.MenuName), DisplayName = ISNULL(mv.Display, m.DisplayName), ModifiedDate = @now
FROM dbo.MST_Menu m JOIN @move mv ON mv.Code = m.MenuCode
WHERE m.IsDeleted = 0 AND (m.ParentMenuId <> @purchase OR m.DisplayOrder <> mv.DisplayOrder OR (mv.Display IS NOT NULL AND m.DisplayName <> mv.Display));
PRINT CONCAT('Menu rows moved into Purchase Management: ', @@ROWCOUNT);

INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT DISTINCT rm.RoleId, @purchase
FROM dbo.MAP_RoleMenu rm
JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId AND m.ParentMenuId = @purchase AND m.IsDeleted = 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = rm.RoleId AND x.MenuId = @purchase);
PRINT CONCAT('MAP_RoleMenu rows added for Purchase Management: ', @@ROWCOUNT);

-- 6 -------------------------------------------------------------------------------------------
INSERT INTO dbo.MAP_RolePermission (RoleId, PermissionId)
SELECT DISTINCT rp.RoleId, approve.PermissionId
FROM dbo.MAP_RolePermission rp
JOIN dbo.MST_Permission edit ON edit.PermissionId = rp.PermissionId AND edit.PermissionCode = N'PURCHASE.EDIT'
CROSS JOIN (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'PURCHASE.APPROVE' AND IsDeleted = 0) approve
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RolePermission x WHERE x.RoleId = rp.RoleId AND x.PermissionId = approve.PermissionId);
PRINT CONCAT('PURCHASE.APPROVE granted to roles that can edit purchase orders: ', @@ROWCOUNT);

COMMIT TRANSACTION;
PRINT '20261203120000_PurchaseWorkflow applied';
