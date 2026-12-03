/* 20261203120000_PurchaseWorkflow_Rollback.sql
   Undoes 20261203120000_PurchaseWorkflow.sql (purchase-workflow kit). Take the API part out first:
   the purchase-workflow service and interceptor are the only readers and writers of these tables.
   Drops TRN_PurchaseWorkflowEvent (the purchase history it recorded), TRN_VendorPaymentRequest and
   TRN_ExpenseDetail (vendor typed by hand, GST and payment reference of expenses: that data is lost),
   removes the Purchase.DuplicatePaymentWindowSeconds setting and the Purchase Dashboard menu row, and moves
   Suppliers, Purchase Orders, Purchase Bills, Vendor Payments and Expenses back under Billing & Finance (MONEY OUT)
   in their old order before removing the Purchase Management group.
   The PURCHASE.APPROVE grants are left alone: they cannot be told apart from grants made before.
   Purchase orders, bills, payments and expenses themselves are not touched.
   Idempotent, one transaction, ASCII only. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.TRN_PurchaseWorkflowEvent', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.TRN_PurchaseWorkflowEvent;
    PRINT 'TRN_PurchaseWorkflowEvent dropped';
END
ELSE PRINT 'TRN_PurchaseWorkflowEvent not there';

IF OBJECT_ID(N'dbo.TRN_VendorPaymentRequest', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.TRN_VendorPaymentRequest;
    PRINT 'TRN_VendorPaymentRequest dropped';
END
ELSE PRINT 'TRN_VendorPaymentRequest not there';

IF OBJECT_ID(N'dbo.TRN_ExpenseDetail', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.TRN_ExpenseDetail;
    PRINT 'TRN_ExpenseDetail dropped';
END
ELSE PRINT 'TRN_ExpenseDetail not there';

DELETE FROM dbo.MST_AppSetting WHERE SettingKey = N'Purchase.DuplicatePaymentWindowSeconds';
PRINT CONCAT('MST_AppSetting Purchase.DuplicatePaymentWindowSeconds rows removed: ', @@ROWCOUNT);

-- The five pages go back under Billing & Finance (MONEY OUT) in their old order, then the group goes.
DECLARE @finance int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_FINANCE' AND IsDeleted = 0);
DECLARE @back TABLE (Code nvarchar(100), DisplayOrder int);
INSERT INTO @back VALUES (N'ADM_FINANCE_PO', 50), (N'ADM_FINANCE_BILLS', 52), (N'ADM_FINANCE_VENDOR_PAYMENTS', 54),
                         (N'ADM_FINANCE_EXPENSES', 56), (N'ADM_FINANCE_SUPPLIERS', 58);
IF @finance IS NOT NULL
BEGIN
    UPDATE m SET ParentMenuId = @finance, DisplayOrder = b.DisplayOrder, MenuLevel = 2, ModifiedDate = SYSUTCDATETIME()
    FROM dbo.MST_Menu m JOIN @back b ON b.Code = m.MenuCode;
    PRINT CONCAT('Menu rows moved back to Billing & Finance: ', @@ROWCOUNT);
END;
-- The Dashboard row is a child of the group, so it goes first.
DELETE rm FROM dbo.MAP_RoleMenu rm JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId WHERE m.MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD';
DELETE FROM dbo.MST_Menu WHERE MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD';
PRINT CONCAT('Purchase Dashboard menu row removed: ', @@ROWCOUNT);
DELETE rm FROM dbo.MAP_RoleMenu rm JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId WHERE m.MenuCode = N'ADM_PURCHASE';
DELETE FROM dbo.MST_Menu WHERE MenuCode = N'ADM_PURCHASE';
PRINT CONCAT('Purchase Management group removed: ', @@ROWCOUNT);

DELETE rm FROM dbo.MAP_RoleMenu rm JOIN dbo.MST_Menu m ON m.MenuId = rm.MenuId WHERE m.MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD';
PRINT CONCAT('MAP_RoleMenu rows removed: ', @@ROWCOUNT);
DELETE FROM dbo.MST_Menu WHERE MenuCode = N'ADM_FINANCE_PURCHASE_DASHBOARD';
PRINT CONCAT('MST_Menu rows removed: ', @@ROWCOUNT);

COMMIT TRANSACTION;
PRINT '20261203120000_PurchaseWorkflow rolled back';
