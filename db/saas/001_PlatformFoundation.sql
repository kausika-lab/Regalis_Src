/* ---------------------------------------------------------------------------
   SaaS 001 - the platform control plane.

   Target database: RegalisWorkSpace_SaaS ONLY. Nothing in db\saas runs against
   RegalisWorkSpace, _UAT, _Dev or _Test - the single-tenant databases are left
   exactly as they are.

   This script adds the tables that describe WHO the tenants are, what they pay
   for, and who at Regalis may act on them. It adds no tenant column to the
   existing tables; that is 002.

   Three identity tiers, deliberately in three places:

     MST_PlatformUser   Regalis staff who run the platform. Separate table, so
                        "can see every tenant" can never leak into a tenant's
                        own user list, and a tenant admin can never grant it.
     MST_User           a tenant's own people - staff and customers alike,
                        scoped by TenantId from 002 onward.
     MST_Tenant         the operator company itself.

   Idempotent; ASCII only; one transaction.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 001_PlatformFoundation.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

/* 1. The tenant. --------------------------------------------------------- */
IF OBJECT_ID('dbo.MST_Tenant') IS NULL
CREATE TABLE dbo.MST_Tenant (
    TenantId        int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_Tenant PRIMARY KEY,
    TenantCode      nvarchar(32)  NOT NULL,
    LegalName       nvarchar(200) NOT NULL,
    DisplayName     nvarchar(150) NOT NULL,
    /* The subdomain IS the tenant's address: acme.regalis.app. It is resolved
       before anyone authenticates, which is what lets the login page know whose
       members it is looking at. Lower case, enforced by a CHECK. */
    Subdomain       nvarchar(63)  NOT NULL,
    /* 1 Trial, 2 Active, 3 PastDue, 4 Suspended, 5 Cancelled.
       Anything but 1 or 2 blocks every sign-in for the tenant (see 005). */
    Status          tinyint       NOT NULL CONSTRAINT DF_Tenant_Status DEFAULT (1),
    GstNumber       nvarchar(20)      NULL,
    BillingEmail    nvarchar(256) NOT NULL,
    ContactNumber   nvarchar(20)      NULL,
    ContactName     nvarchar(150)     NULL,
    TimeZone        nvarchar(64)  NOT NULL CONSTRAINT DF_Tenant_Tz DEFAULT ('India Standard Time'),
    CurrencyCode    nchar(3)      NOT NULL CONSTRAINT DF_Tenant_Ccy DEFAULT ('INR'),
    LogoPath        nvarchar(500)     NULL,
    OnboardedUtc    datetime2     NOT NULL CONSTRAINT DF_Tenant_Onboarded DEFAULT (SYSUTCDATETIME()),
    SuspendedUtc    datetime2         NULL,
    SuspendedReason nvarchar(400)     NULL,
    CreatedBy       bigint            NULL,
    CreatedDate     datetime2     NOT NULL CONSTRAINT DF_Tenant_Created DEFAULT (SYSUTCDATETIME()),
    ModifiedBy      bigint            NULL,
    ModifiedDate    datetime2         NULL,
    IsActive        bit           NOT NULL CONSTRAINT DF_Tenant_Active  DEFAULT (1),
    IsDeleted       bit           NOT NULL CONSTRAINT DF_Tenant_Deleted DEFAULT (0),
    DeletedBy       bigint            NULL,
    DeletedDate     datetime2         NULL,
    CONSTRAINT CK_Tenant_Status    CHECK (Status BETWEEN 1 AND 5),
    CONSTRAINT CK_Tenant_Subdomain CHECK (Subdomain = LOWER(Subdomain) AND LEN(Subdomain) >= 2)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_Tenant_Code')
    CREATE UNIQUE INDEX UX_Tenant_Code ON dbo.MST_Tenant (TenantCode) WHERE IsDeleted = 0;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_Tenant_Subdomain')
    CREATE UNIQUE INDEX UX_Tenant_Subdomain ON dbo.MST_Tenant (Subdomain) WHERE IsDeleted = 0;
GO

/* 2. What a tenant can buy. ---------------------------------------------- */
IF OBJECT_ID('dbo.MST_TenantPlan') IS NULL
CREATE TABLE dbo.MST_TenantPlan (
    TenantPlanId   int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_TenantPlan PRIMARY KEY,
    PlanCode       nvarchar(32)  NOT NULL,
    PlanName       nvarchar(100) NOT NULL,
    Description    nvarchar(500)     NULL,
    MonthlyPrice   decimal(18,2) NOT NULL,
    AnnualPrice    decimal(18,2)     NULL,
    TrialDays      int           NOT NULL CONSTRAINT DF_Plan_Trial DEFAULT (14),
    /* NULL means unmetered. Checked when the row is created, not nightly -
       a limit discovered a day late has already been exceeded. */
    MaxLocations   int               NULL,
    MaxWorkspaces  int               NULL,
    MaxStaffUsers  int               NULL,
    MaxMembers     int               NULL,
    FeaturesJson   nvarchar(max)     NULL,
    DisplayOrder   int           NOT NULL CONSTRAINT DF_Plan_Order DEFAULT (100),
    CreatedBy      bigint            NULL,
    CreatedDate    datetime2     NOT NULL CONSTRAINT DF_Plan_Created DEFAULT (SYSUTCDATETIME()),
    ModifiedBy     bigint            NULL,
    ModifiedDate   datetime2         NULL,
    IsActive       bit           NOT NULL CONSTRAINT DF_Plan_Active  DEFAULT (1),
    IsDeleted      bit           NOT NULL CONSTRAINT DF_Plan_Deleted DEFAULT (0),
    CONSTRAINT CK_Plan_Price CHECK (MonthlyPrice >= 0)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_TenantPlan_Code')
    CREATE UNIQUE INDEX UX_TenantPlan_Code ON dbo.MST_TenantPlan (PlanCode) WHERE IsDeleted = 0;
GO

/* 3. What a tenant is actually on. --------------------------------------- */
IF OBJECT_ID('dbo.TRN_TenantSubscription') IS NULL
CREATE TABLE dbo.TRN_TenantSubscription (
    SubscriptionId        bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_TenantSubscription PRIMARY KEY,
    TenantId              int       NOT NULL,
    TenantPlanId          int       NOT NULL,
    /* 1 Trialing, 2 Active, 3 PastDue, 4 Cancelled, 5 Expired. */
    Status                tinyint   NOT NULL CONSTRAINT DF_Sub_Status DEFAULT (1),
    BillingPeriod         tinyint   NOT NULL CONSTRAINT DF_Sub_Period DEFAULT (1),  -- 1 monthly, 2 annual
    CurrentPeriodStartUtc datetime2 NOT NULL,
    CurrentPeriodEndUtc   datetime2 NOT NULL,
    TrialEndsUtc          datetime2     NULL,
    CancelledUtc          datetime2     NULL,
    CancelAtPeriodEnd     bit       NOT NULL CONSTRAINT DF_Sub_CancelAtEnd DEFAULT (0),
    /* The gateway owns the money; we keep only its handles, never card data. */
    GatewayName           nvarchar(32)   NULL,
    GatewayCustomerId     nvarchar(128)  NULL,
    GatewaySubscriptionId nvarchar(128)  NULL,
    CreatedBy             bigint         NULL,
    CreatedDate           datetime2 NOT NULL CONSTRAINT DF_Sub_Created DEFAULT (SYSUTCDATETIME()),
    ModifiedBy            bigint         NULL,
    ModifiedDate          datetime2      NULL,
    IsActive              bit       NOT NULL CONSTRAINT DF_Sub_Active  DEFAULT (1),
    IsDeleted             bit       NOT NULL CONSTRAINT DF_Sub_Deleted DEFAULT (0),
    CONSTRAINT FK_Sub_Tenant FOREIGN KEY (TenantId)     REFERENCES dbo.MST_Tenant (TenantId),
    CONSTRAINT FK_Sub_Plan   FOREIGN KEY (TenantPlanId) REFERENCES dbo.MST_TenantPlan (TenantPlanId),
    CONSTRAINT CK_Sub_Status CHECK (Status BETWEEN 1 AND 5),
    CONSTRAINT CK_Sub_Period CHECK (CurrentPeriodEndUtc > CurrentPeriodStartUtc)
);
GO
/* One live subscription per tenant; history stays as cancelled or expired rows. */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_Subscription_LiveTenant')
    CREATE UNIQUE INDEX UX_Subscription_LiveTenant ON dbo.TRN_TenantSubscription (TenantId)
    WHERE Status IN (1, 2, 3) AND IsDeleted = 0;
GO

/* 4. The platform billing the tenant. Deliberately NOT TRN_Invoice, which is
      the tenant billing its own members - conflating the two makes both
      unreportable and would put platform revenue inside a tenant's GST books. */
IF OBJECT_ID('dbo.TRN_TenantInvoice') IS NULL
CREATE TABLE dbo.TRN_TenantInvoice (
    TenantInvoiceId  bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_TenantInvoice PRIMARY KEY,
    TenantId         int           NOT NULL,
    SubscriptionId   bigint            NULL,
    InvoiceNumber    nvarchar(32)  NOT NULL,
    /* 1 Draft, 2 Issued, 3 Paid, 4 Overdue, 5 Void. */
    Status           tinyint       NOT NULL CONSTRAINT DF_TInv_Status DEFAULT (1),
    PeriodStartUtc   datetime2     NOT NULL,
    PeriodEndUtc     datetime2     NOT NULL,
    IssuedUtc        datetime2         NULL,
    DueUtc           datetime2         NULL,
    PaidUtc          datetime2         NULL,
    SubTotal         decimal(18,2) NOT NULL CONSTRAINT DF_TInv_Sub   DEFAULT (0),
    TaxAmount        decimal(18,2) NOT NULL CONSTRAINT DF_TInv_Tax   DEFAULT (0),
    TotalAmount      decimal(18,2) NOT NULL CONSTRAINT DF_TInv_Total DEFAULT (0),
    CurrencyCode     nchar(3)      NOT NULL CONSTRAINT DF_TInv_Ccy   DEFAULT ('INR'),
    GatewayInvoiceId nvarchar(128)     NULL,
    GatewayPaymentId nvarchar(128)     NULL,
    CreatedDate      datetime2     NOT NULL CONSTRAINT DF_TInv_Created DEFAULT (SYSUTCDATETIME()),
    ModifiedDate     datetime2         NULL,
    IsDeleted        bit           NOT NULL CONSTRAINT DF_TInv_Deleted DEFAULT (0),
    CONSTRAINT FK_TInv_Tenant FOREIGN KEY (TenantId)       REFERENCES dbo.MST_Tenant (TenantId),
    CONSTRAINT FK_TInv_Sub    FOREIGN KEY (SubscriptionId) REFERENCES dbo.TRN_TenantSubscription (SubscriptionId),
    CONSTRAINT CK_TInv_Status CHECK (Status BETWEEN 1 AND 5),
    CONSTRAINT CK_TInv_Total  CHECK (TotalAmount >= 0)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_TenantInvoice_Number')
    CREATE UNIQUE INDEX UX_TenantInvoice_Number ON dbo.TRN_TenantInvoice (InvoiceNumber) WHERE IsDeleted = 0;
GO

/* 5. Metering - what each tenant actually used, one row a day. ------------ */
IF OBJECT_ID('dbo.TRN_TenantUsageDaily') IS NULL
CREATE TABLE dbo.TRN_TenantUsageDaily (
    TenantUsageId  bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_TenantUsageDaily PRIMARY KEY,
    TenantId       int   NOT NULL,
    UsageDate      date  NOT NULL,
    ActiveMembers  int   NOT NULL CONSTRAINT DF_Usage_Members DEFAULT (0),
    StaffUsers     int   NOT NULL CONSTRAINT DF_Usage_Staff   DEFAULT (0),
    Locations      int   NOT NULL CONSTRAINT DF_Usage_Loc     DEFAULT (0),
    Workspaces     int   NOT NULL CONSTRAINT DF_Usage_Ws      DEFAULT (0),
    Bookings       int   NOT NULL CONSTRAINT DF_Usage_Book    DEFAULT (0),
    StorageMb      int   NOT NULL CONSTRAINT DF_Usage_Store   DEFAULT (0),
    CapturedUtc    datetime2 NOT NULL CONSTRAINT DF_Usage_Cap DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT FK_Usage_Tenant FOREIGN KEY (TenantId) REFERENCES dbo.MST_Tenant (TenantId)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_TenantUsage_Tenant_Date')
    CREATE UNIQUE INDEX UX_TenantUsage_Tenant_Date ON dbo.TRN_TenantUsageDaily (TenantId, UsageDate);
GO

/* 6. Regalis staff who run the platform. --------------------------------- */
IF OBJECT_ID('dbo.MST_PlatformUser') IS NULL
CREATE TABLE dbo.MST_PlatformUser (
    PlatformUserId        bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_PlatformUser PRIMARY KEY,
    FullName              nvarchar(150) NOT NULL,
    Email                 nvarchar(256) NOT NULL,
    MobileNumber          nvarchar(20)      NULL,
    /* Same PBKDF2 format and column width as MST_User.PasswordHash. */
    PasswordHash          nvarchar(400)     NULL,
    /* 1 Owner, 2 Support, 3 Billing, 4 ReadOnly. Owner alone may create or
       suspend a tenant; Support may impersonate; Billing may touch money;
       ReadOnly may look. */
    PlatformRole          tinyint       NOT NULL CONSTRAINT DF_PUser_Role DEFAULT (4),
    /* Platform accounts hold every tenant's data in their hands, so MFA is not
       optional here - 005 refuses a sign-in where this is 0. */
    MfaEnabled            bit           NOT NULL CONSTRAINT DF_PUser_Mfa DEFAULT (0),
    MfaSecret             nvarchar(256)     NULL,
    Status                tinyint       NOT NULL CONSTRAINT DF_PUser_Status DEFAULT (1),
    FailedLoginCount      int           NOT NULL CONSTRAINT DF_PUser_Failed DEFAULT (0),
    LockoutEndUtc         datetime2         NULL,
    LastLoginUtc          datetime2         NULL,
    LastPasswordChangeUtc datetime2         NULL,
    MustChangePassword    bit           NOT NULL CONSTRAINT DF_PUser_MustChange DEFAULT (1),
    CreatedBy             bigint            NULL,
    CreatedDate           datetime2     NOT NULL CONSTRAINT DF_PUser_Created DEFAULT (SYSUTCDATETIME()),
    ModifiedBy            bigint            NULL,
    ModifiedDate          datetime2         NULL,
    IsActive              bit           NOT NULL CONSTRAINT DF_PUser_Active  DEFAULT (1),
    IsDeleted             bit           NOT NULL CONSTRAINT DF_PUser_Deleted DEFAULT (0),
    CONSTRAINT CK_PUser_Role CHECK (PlatformRole BETWEEN 1 AND 4)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_PlatformUser_Email')
    CREATE UNIQUE INDEX UX_PlatformUser_Email ON dbo.MST_PlatformUser (Email) WHERE IsDeleted = 0;
GO

/* 7. Support entering a tenant - time boxed, reasoned, and logged. --------
      Support will ask for this in week one. Built properly it is a row with an
      expiry; built badly it is a back door nobody can audit. Every row here is
      an answer to "who looked at our data, when, and why". */
IF OBJECT_ID('dbo.TRN_TenantImpersonation') IS NULL
CREATE TABLE dbo.TRN_TenantImpersonation (
    ImpersonationId bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_TenantImpersonation PRIMARY KEY,
    PlatformUserId  bigint        NOT NULL,
    TenantId        int           NOT NULL,
    ActingAsUserId  bigint            NULL,
    Reason          nvarchar(400) NOT NULL,
    TicketReference nvarchar(64)      NULL,
    StartedUtc      datetime2     NOT NULL CONSTRAINT DF_Imp_Started DEFAULT (SYSUTCDATETIME()),
    /* Hard stop. The token is minted for this moment and no longer. */
    ExpiresUtc      datetime2     NOT NULL,
    EndedUtc        datetime2         NULL,
    EndedReason     nvarchar(200)     NULL,
    CreatedByIp     nvarchar(64)      NULL,
    CONSTRAINT FK_Imp_PlatformUser FOREIGN KEY (PlatformUserId) REFERENCES dbo.MST_PlatformUser (PlatformUserId),
    CONSTRAINT FK_Imp_Tenant       FOREIGN KEY (TenantId)       REFERENCES dbo.MST_Tenant (TenantId),
    CONSTRAINT CK_Imp_Window       CHECK (ExpiresUtc > StartedUtc)
);
GO

/* 8. Platform-side history. Tenant-side history stays in TRN_AuditLog and
      TRN_LoginHistory, which gain a TenantId in 002. */
IF OBJECT_ID('dbo.TRN_PlatformAuditLog') IS NULL
CREATE TABLE dbo.TRN_PlatformAuditLog (
    PlatformAuditId bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_PlatformAuditLog PRIMARY KEY,
    PlatformUserId  bigint            NULL,
    TenantId        int               NULL,
    Action          nvarchar(100) NOT NULL,
    EntityName      nvarchar(100)     NULL,
    EntityId        nvarchar(64)      NULL,
    Detail          nvarchar(max)     NULL,
    IpAddress       nvarchar(64)      NULL,
    CreatedUtc      datetime2     NOT NULL CONSTRAINT DF_PAudit_Created DEFAULT (SYSUTCDATETIME())
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_PlatformAudit_Tenant_Date')
    CREATE INDEX IX_PlatformAudit_Tenant_Date ON dbo.TRN_PlatformAuditLog (TenantId, CreatedUtc DESC);
GO

IF OBJECT_ID('dbo.TRN_PlatformLoginHistory') IS NULL
CREATE TABLE dbo.TRN_PlatformLoginHistory (
    PlatformLoginId bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_PlatformLoginHistory PRIMARY KEY,
    PlatformUserId  bigint            NULL,
    Email           nvarchar(256) NOT NULL,
    Succeeded       bit           NOT NULL,
    FailureReason   nvarchar(100)     NULL,
    IpAddress       nvarchar(64)      NULL,
    UserAgent       nvarchar(400)     NULL,
    AttemptedUtc    datetime2     NOT NULL CONSTRAINT DF_PLogin_At DEFAULT (SYSUTCDATETIME())
);
GO

/* 9. Webhooks from the payment gateway, recorded before they are acted on.
      A webhook that is replayed must not suspend a tenant twice, so the
      gateway's own event id is unique here and the handler is a no-op on a
      repeat. */
IF OBJECT_ID('dbo.TRN_BillingWebhookEvent') IS NULL
CREATE TABLE dbo.TRN_BillingWebhookEvent (
    WebhookEventId  bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_BillingWebhookEvent PRIMARY KEY,
    GatewayName     nvarchar(32)  NOT NULL,
    GatewayEventId  nvarchar(128) NOT NULL,
    EventType       nvarchar(100) NOT NULL,
    TenantId        int               NULL,
    PayloadJson     nvarchar(max) NOT NULL,
    SignatureValid  bit           NOT NULL,
    ProcessedUtc    datetime2         NULL,
    ProcessingError nvarchar(1000)    NULL,
    ReceivedUtc     datetime2     NOT NULL CONSTRAINT DF_Hook_At DEFAULT (SYSUTCDATETIME())
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_Webhook_Gateway_Event')
    CREATE UNIQUE INDEX UX_Webhook_Gateway_Event ON dbo.TRN_BillingWebhookEvent (GatewayName, GatewayEventId);
GO

COMMIT;
PRINT 'SaaS 001 applied: platform control plane created.';
