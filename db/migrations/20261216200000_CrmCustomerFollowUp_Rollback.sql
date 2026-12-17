/* 20261216200000_CrmCustomerFollowUp_Rollback.sql - undoes 20261216200000_CrmCustomerFollowUp.sql.
   DROPS TRN_CrmCustomerFollowUp with every customer follow-up in it. Their CRM reminders (TRN_CrmNotification,
   Kind customer.followup.due) stay. Idempotent. */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;
IF OBJECT_ID(N'dbo.TRN_CrmCustomerFollowUp', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.TRN_CrmCustomerFollowUp;
    PRINT 'TRN_CrmCustomerFollowUp dropped';
END
ELSE PRINT 'TRN_CrmCustomerFollowUp not there';
COMMIT TRANSACTION;
