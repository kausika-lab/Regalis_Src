/* 20261216200000_CrmCustomerFollowUp.sql
   customer-followups kit (16 Dec 2026): Admin -> Customers -> "Follow-ups" opens CRM -> Follow-ups with the customer
   selected. A customer's follow-ups are kept in their own table, not as CRM leads (user decision, 16 Dec 2026), so
   customers never appear in Leads, Pipeline or the CRM reports.

   1. TRN_CrmCustomerFollowUp   one follow-up for a customer (MST_User, UserType 1): when, what, call or email, owner,
                                done with the outcome, and when the owner was reminded. Same shape as TRN_CrmFollowUp.

   Idempotent, one transaction, ASCII only. Rollback: 20261216200000_CrmCustomerFollowUp_Rollback.sql */
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dbo.TRN_CrmCustomerFollowUp', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.TRN_CrmCustomerFollowUp (
        CustomerFollowUpId bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_CrmCustomerFollowUp PRIMARY KEY,
        CustomerId   bigint        NOT NULL CONSTRAINT FK_CrmCustomerFollowUp_Customer REFERENCES dbo.MST_User(UserId),
        DueUtc       datetime2(7)  NOT NULL,
        WhatToDo     nvarchar(500) NOT NULL,
        Kind         nvarchar(10)  NOT NULL CONSTRAINT DF_CrmCustomerFollowUp_Kind DEFAULT (N'call'),
        OwnerUserId  bigint        NULL CONSTRAINT FK_CrmCustomerFollowUp_Owner REFERENCES dbo.MST_User(UserId),
        IsDone       bit           NOT NULL CONSTRAINT DF_CrmCustomerFollowUp_IsDone DEFAULT (0),
        Outcome      nvarchar(500) NULL,
        DoneUtc      datetime2(7)  NULL,
        DoneByUserId bigint        NULL,
        RemindedUtc  datetime2(7)  NULL,
        CreatedBy    bigint        NULL,
        CreatedDate  datetime2(7)  NOT NULL CONSTRAINT DF_CrmCustomerFollowUp_Created DEFAULT (SYSUTCDATETIME()),
        ModifiedBy   bigint        NULL,
        ModifiedDate datetime2(7)  NULL
    );
    CREATE INDEX IX_CrmCustomerFollowUp_Due ON dbo.TRN_CrmCustomerFollowUp (IsDone, DueUtc);
    CREATE INDEX IX_CrmCustomerFollowUp_Customer ON dbo.TRN_CrmCustomerFollowUp (CustomerId);
    PRINT 'TRN_CrmCustomerFollowUp created';
END
ELSE PRINT 'TRN_CrmCustomerFollowUp already there';

COMMIT TRANSACTION;
