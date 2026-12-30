/* ---------------------------------------------------------------------------
   SaaS 006 - two packages (Gold and Premium) and per-tenant branding.

   THE IDEA: the package is not a label on an invoice. It decides which screens
   a tenant's staff and members can reach, and it does so through data that
   already drives the sidebar - MST_Menu and MAP_RoleMenu - rather than through
   a feature check sprinkled across the code.

       MST_Feature          what the product can do, one row per capability
       MAP_PlanFeature      which capabilities each package includes
       MAP_FeatureMenu      which screens each capability brings with it
       MAP_TenantFeature    a grant or a revoke for ONE tenant, off-plan

   Platform.usp_ApplyPlanToTenant then recomputes a tenant's MAP_RoleMenu as
   "the template, intersected with what the package allows". Upgrading a tenant
   from Gold to Premium is one call; the new screens appear on their next
   sign-in and nothing was hard-coded.

   WHY MAP_TenantFeature EXISTS: sales promises things. Without a per-tenant
   override the only way to honour "we'll throw in inventory" is to invent a
   fourth package, and after a year there are eleven packages nobody can price.

   WHAT IS ALREADY CUSTOMISABLE, and needed nothing here: every price. Pass
   plans, workspaces, services and settings all carry TenantId from 002, so
   each operator already sets its own prices behind row-level security. This
   script adds the identity around them - name, logo, colours, contact.

   PRICES BELOW ARE PLACEHOLDERS. They are data; set them to your real ones.

   Idempotent; ASCII only.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 006_PackagesAndBranding.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
IF OBJECT_ID('dbo.MST_TenantPlan') IS NULL
    THROW 50101, 'Run 001-005 first.', 1;
GO
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
GO

/* 1. Branding on the tenant. --------------------------------------------- */
IF COL_LENGTH('dbo.MST_Tenant', 'BrandPrimaryColor') IS NULL
    ALTER TABLE dbo.MST_Tenant ADD
        BrandPrimaryColor nvarchar(9)   NULL,   -- #RRGGBB
        BrandAccentColor  nvarchar(9)   NULL,
        SupportEmail      nvarchar(256) NULL,
        SupportPhone      nvarchar(20)  NULL,
        WebsiteUrl        nvarchar(300) NULL,
        TagLine           nvarchar(200) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = 'CK_Tenant_BrandColors')
    ALTER TABLE dbo.MST_Tenant ADD CONSTRAINT CK_Tenant_BrandColors CHECK (
        (BrandPrimaryColor IS NULL OR BrandPrimaryColor LIKE '#[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]')
    AND (BrandAccentColor  IS NULL OR BrandAccentColor  LIKE '#[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]'));
GO

/* The sign-in page must be branded BEFORE anyone authenticates, so the brand
   has to travel on the one table outside row-level security. Still nothing
   sensitive: a name, a logo, two colours and the package name. */
IF COL_LENGTH('dbo.MST_TenantRoute', 'BrandPrimaryColor') IS NULL
    ALTER TABLE dbo.MST_TenantRoute ADD
        BrandPrimaryColor nvarchar(9)   NULL,
        BrandAccentColor  nvarchar(9)   NULL,
        TagLine           nvarchar(200) NULL,
        PlanCode          nvarchar(32)  NULL;
GO

/* 2. The capability catalogue. ------------------------------------------- */
IF OBJECT_ID('dbo.MST_Feature') IS NULL
CREATE TABLE dbo.MST_Feature (
    FeatureId    int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_Feature PRIMARY KEY,
    FeatureCode  nvarchar(40)  NOT NULL CONSTRAINT UX_Feature_Code UNIQUE,
    FeatureName  nvarchar(100) NOT NULL,
    Description  nvarchar(300)     NULL,
    DisplayOrder int           NOT NULL CONSTRAINT DF_Feature_Order DEFAULT (100),
    IsActive     bit           NOT NULL CONSTRAINT DF_Feature_Active DEFAULT (1)
);
GO
IF OBJECT_ID('dbo.MAP_PlanFeature') IS NULL
CREATE TABLE dbo.MAP_PlanFeature (
    PlanFeatureId int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MAP_PlanFeature PRIMARY KEY,
    TenantPlanId  int NOT NULL CONSTRAINT FK_PlanFeature_Plan    FOREIGN KEY REFERENCES dbo.MST_TenantPlan (TenantPlanId),
    FeatureId     int NOT NULL CONSTRAINT FK_PlanFeature_Feature FOREIGN KEY REFERENCES dbo.MST_Feature (FeatureId),
    CONSTRAINT UX_PlanFeature UNIQUE (TenantPlanId, FeatureId)
);
GO
IF OBJECT_ID('dbo.MAP_FeatureMenu') IS NULL
CREATE TABLE dbo.MAP_FeatureMenu (
    FeatureMenuId int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MAP_FeatureMenu PRIMARY KEY,
    FeatureId     int NOT NULL CONSTRAINT FK_FeatureMenu_Feature FOREIGN KEY REFERENCES dbo.MST_Feature (FeatureId),
    MenuId        int NOT NULL CONSTRAINT FK_FeatureMenu_Menu    FOREIGN KEY REFERENCES dbo.MST_Menu (MenuId),
    CONSTRAINT UX_FeatureMenu UNIQUE (FeatureId, MenuId)
);
GO
/* One tenant, one feature, on or off, whatever the package says. */
IF OBJECT_ID('dbo.MAP_TenantFeature') IS NULL
CREATE TABLE dbo.MAP_TenantFeature (
    TenantFeatureId int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MAP_TenantFeature PRIMARY KEY,
    TenantId        int  NOT NULL CONSTRAINT FK_TenantFeature_Tenant  FOREIGN KEY REFERENCES dbo.MST_Tenant (TenantId),
    FeatureId       int  NOT NULL CONSTRAINT FK_TenantFeature_Feature FOREIGN KEY REFERENCES dbo.MST_Feature (FeatureId),
    IsGranted       bit  NOT NULL,          -- 1 adds it, 0 takes it away
    Reason          nvarchar(300) NULL,
    GrantedUtc      datetime2 NOT NULL CONSTRAINT DF_TenantFeature_At DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT UX_TenantFeature UNIQUE (TenantId, FeatureId)
);
GO

/* 3. The capabilities. ---------------------------------------------------- */
MERGE dbo.MST_Feature AS tgt
USING (VALUES
    (N'CORE.BOOKINGS',      N'Desk and cabin bookings',   N'Booking engine, calendar, customer accounts, workspaces.', 10),
    (N'CORE.PASSES',        N'Day passes',                N'Day-pass plans, packs and the seat waiting list.',         20),
    (N'CORE.MEMBERSHIP',    N'Memberships',               N'Monthly and annual membership plans.',                     30),
    (N'CORE.WALLET',        N'Member wallet',             N'Prepaid wallet and its ledger.',                           40),
    (N'CORE.INVOICING',     N'GST invoicing',             N'Invoices, payments, quotations, GST.',                     50),
    (N'CORE.SUPPORT',       N'Support desk',              N'Member tickets and contact pages.',                        60),
    (N'CORE.SETTINGS',      N'Workspace settings',        N'Pricing, banners, location details, booking rules.',       70),
    (N'BRANDING.LOGO',      N'Your logo',                 N'Your own logo on the member portal and invoices.',         80),
    (N'MULTI_LOCATION',     N'Multiple branches',         N'More than one building under one account.',               110),
    (N'ACCESS.HARDWARE',    N'Door access and attendance',N'QR and RFID access, eSSL devices, attendance.',           120),
    (N'OPS.HOUSEKEEPING',   N'Housekeeping and services', N'Housekeeping schedules and member service orders.',       130),
    (N'OPS.INVENTORY',      N'Inventory and purchasing',  N'Stock, suppliers, purchase orders, goods movements.',     140),
    (N'OPS.ASSETS',         N'Assets and maintenance',    N'Asset register, repairs and maintenance work items.',     150),
    (N'FINANCE.ADVANCED',   N'Advanced finance',          N'Bank reconciliation, expenses, TDS, GST returns.',        160),
    (N'REPORTS.ADVANCED',   N'Advanced reporting',        N'Scheduled reports, exports and analytics.',               170),
    (N'ADMIN.ADVANCED',     N'Roles and administration',  N'Custom roles, permissions and audit trail.',              180),
    (N'BRANDING.THEME',     N'Your colours',              N'Your own colour scheme across the member portal.',        190),
    (N'SUPPORT.PRIORITY',   N'Priority support',          N'Named contact and a faster response target.',             200),
    (N'API.ACCESS',         N'API access',                N'Programmatic access for your own integrations.',          210)
) AS src (FeatureCode, FeatureName, Description, DisplayOrder)
   ON src.FeatureCode = tgt.FeatureCode
WHEN MATCHED THEN UPDATE SET FeatureName = src.FeatureName, Description = src.Description, DisplayOrder = src.DisplayOrder
WHEN NOT MATCHED BY TARGET THEN
    INSERT (FeatureCode, FeatureName, Description, DisplayOrder)
    VALUES (src.FeatureCode, src.FeatureName, src.Description, src.DisplayOrder);
GO

/* 4. The two packages. ---------------------------------------------------- */
MERGE dbo.MST_TenantPlan AS tgt
USING (VALUES
    (N'GOLD',    N'Gold',    N'Everything a single coworking location needs to run.',
     7999.00,  86389.00, 14, 1,    50,  10, 250, 10),
    (N'PREMIUM', N'Premium', N'Multiple branches, door access, inventory, assets and advanced finance.',
     19999.00, 215989.00, 30, NULL, NULL, NULL, NULL, 20)
) AS src (PlanCode, PlanName, Description, MonthlyPrice, AnnualPrice, TrialDays,
          MaxLocations, MaxWorkspaces, MaxStaffUsers, MaxMembers, DisplayOrder)
   ON src.PlanCode = tgt.PlanCode
WHEN MATCHED THEN UPDATE SET
    PlanName = src.PlanName, Description = src.Description, MonthlyPrice = src.MonthlyPrice,
    AnnualPrice = src.AnnualPrice, TrialDays = src.TrialDays, MaxLocations = src.MaxLocations,
    MaxWorkspaces = src.MaxWorkspaces, MaxStaffUsers = src.MaxStaffUsers, MaxMembers = src.MaxMembers,
    DisplayOrder = src.DisplayOrder, IsActive = 1, IsDeleted = 0, ModifiedDate = SYSUTCDATETIME()
WHEN NOT MATCHED BY TARGET THEN
    INSERT (PlanCode, PlanName, Description, MonthlyPrice, AnnualPrice, TrialDays,
            MaxLocations, MaxWorkspaces, MaxStaffUsers, MaxMembers, DisplayOrder)
    VALUES (src.PlanCode, src.PlanName, src.Description, src.MonthlyPrice, src.AnnualPrice, src.TrialDays,
            src.MaxLocations, src.MaxWorkspaces, src.MaxStaffUsers, src.MaxMembers, src.DisplayOrder);
GO

/* What each package includes. Gold is the whole core product; Premium adds
   the operational and financial modules and the branding. */
DECLARE @gold int = (SELECT TenantPlanId FROM dbo.MST_TenantPlan WHERE PlanCode = N'GOLD');
DECLARE @prem int = (SELECT TenantPlanId FROM dbo.MST_TenantPlan WHERE PlanCode = N'PREMIUM');

DELETE FROM dbo.MAP_PlanFeature WHERE TenantPlanId IN (@gold, @prem);

INSERT dbo.MAP_PlanFeature (TenantPlanId, FeatureId)
SELECT @gold, FeatureId FROM dbo.MST_Feature
 WHERE FeatureCode IN (N'CORE.BOOKINGS', N'CORE.PASSES', N'CORE.MEMBERSHIP', N'CORE.WALLET',
                       N'CORE.INVOICING', N'CORE.SUPPORT', N'CORE.SETTINGS', N'BRANDING.LOGO');

/* Premium is Gold plus everything else - expressed that way so that adding a
   core feature later cannot accidentally leave Premium without it. */
INSERT dbo.MAP_PlanFeature (TenantPlanId, FeatureId)
SELECT @prem, FeatureId FROM dbo.MST_Feature WHERE IsActive = 1;
GO

/* 5. Which screens each capability brings. -------------------------------- */
DELETE FROM dbo.MAP_FeatureMenu;
GO
INSERT dbo.MAP_FeatureMenu (FeatureId, MenuId)
SELECT f.FeatureId, m.MenuId
  FROM (VALUES
    /* Core: the member portal and the day-to-day admin screens. The ADM_SEC_*
       rows are sidebar section headings, so they ride with the core. */
    (N'CORE.BOOKINGS',    N'CUST_DASHBOARD'), (N'CORE.BOOKINGS', N'CUST_BOOK'),
    (N'CORE.BOOKINGS',    N'CUST_BOOKINGS'),  (N'CORE.BOOKINGS', N'CUST_MY_WORKSPACE'),
    (N'CORE.BOOKINGS',    N'CUST_PROFILE'),   (N'CORE.BOOKINGS', N'CUST_NOTIFICATIONS'),
    (N'CORE.BOOKINGS',    N'ADM_DASHBOARD'),  (N'CORE.BOOKINGS', N'ADM_BOOKINGS'),
    (N'CORE.BOOKINGS',    N'ADM_CALENDAR'),   (N'CORE.BOOKINGS', N'ADM_CUSTOMERS'),
    (N'CORE.BOOKINGS',    N'ADM_WORKSPACES'), (N'CORE.BOOKINGS', N'ADM_PROFILE'),
    (N'CORE.BOOKINGS',    N'ADM_NOTIFICATIONS'),
    (N'CORE.BOOKINGS',    N'ADM_SEC_OVERVIEW'),   (N'CORE.BOOKINGS', N'ADM_SEC_OPERATIONS'),
    (N'CORE.BOOKINGS',    N'ADM_SEC_ENGAGEMENT'), (N'CORE.BOOKINGS', N'ADM_SEC_SYSTEM'),

    (N'CORE.PASSES',      N'CUST_PASSES'),    (N'CORE.PASSES', N'CUST_DAYPASS'),
    (N'CORE.PASSES',      N'ADM_PASS_DAY'),   (N'CORE.PASSES', N'ADM_WAITLIST'),

    (N'CORE.MEMBERSHIP',  N'CUST_MEMBERSHIP'),(N'CORE.MEMBERSHIP', N'CUST_MONTHLYPASS'),
    (N'CORE.MEMBERSHIP',  N'ADM_PASS_MONTHLY'),

    (N'CORE.WALLET',      N'CUST_WALLET'),

    (N'CORE.INVOICING',   N'CUST_INVOICES'),  (N'CORE.INVOICING', N'CUST_PAYMENTS'),
    (N'CORE.INVOICING',   N'CUST_QUOTATIONS'),(N'CORE.INVOICING', N'ADM_SEC_FINANCE'),

    (N'CORE.SUPPORT',     N'CUST_SUPPORT'),   (N'CORE.SUPPORT', N'CUST_CONTACT'),
    (N'CORE.SUPPORT',     N'ADM_TICKETS'),    (N'CORE.SUPPORT', N'ADM_SUPPORT_CONTACT'),

    (N'CORE.SETTINGS',    N'ADM_SETTINGS'),   (N'CORE.SETTINGS', N'ADM_BANNERS'),

    /* Premium only */
    (N'MULTI_LOCATION',   N'ADM_LOCATIONS'),
    (N'ACCESS.HARDWARE',  N'CUST_QR'),        (N'ACCESS.HARDWARE', N'CUST_WORKSTATUS'),
    (N'ACCESS.HARDWARE',  N'ADM_ACCESS'),     (N'ACCESS.HARDWARE', N'ADM_ATTENDANCE'),
    (N'OPS.HOUSEKEEPING', N'ADM_HOUSEKEEPING'),(N'OPS.HOUSEKEEPING', N'CUST_SERVICES'),
    (N'OPS.HOUSEKEEPING', N'ADM_SERVICES'),
    (N'OPS.INVENTORY',    N'ADM_INVENTORY'),
    (N'FINANCE.ADVANCED', N'ADM_FINANCE'),
    (N'REPORTS.ADVANCED', N'ADM_REPORTS'),    (N'REPORTS.ADVANCED', N'ADM_SEC_ANALYTICS'),
    (N'ADMIN.ADVANCED',   N'ADM_ADMINISTRATION')
  ) AS v(FeatureCode, MenuCode)
  JOIN dbo.MST_Feature f ON f.FeatureCode = v.FeatureCode
  JOIN dbo.MST_Menu    m ON m.MenuCode    = v.MenuCode AND m.IsDeleted = 0;
PRINT CONCAT('Feature to menu links: ', @@ROWCOUNT);
GO

/* 6. Recompute a tenant's menus from its package. ------------------------- */
CREATE OR ALTER PROCEDURE Platform.usp_ApplyPlanToTenant
    @TenantId int
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @hadPlatform bit = CONVERT(bit, ISNULL(SESSION_CONTEXT(N'PlatformAccess'), 0));
    EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;

    BEGIN TRY
        DECLARE @planId int = (
            SELECT TOP (1) s.TenantPlanId FROM dbo.TRN_TenantSubscription s
             WHERE s.TenantId = @TenantId AND s.Status IN (1, 2, 3) AND s.IsDeleted = 0
             ORDER BY s.SubscriptionId DESC);
        IF @planId IS NULL THROW 50130, 'That tenant has no live subscription.', 1;

        /* What the tenant may reach: the package's features, plus anything
           granted off-plan, minus anything revoked off-plan. */
        DECLARE @features TABLE (FeatureId int PRIMARY KEY);
        INSERT @features (FeatureId)
        SELECT pf.FeatureId FROM dbo.MAP_PlanFeature pf WHERE pf.TenantPlanId = @planId
        UNION
        SELECT tf.FeatureId FROM dbo.MAP_TenantFeature tf WHERE tf.TenantId = @TenantId AND tf.IsGranted = 1;

        DELETE f FROM @features f
         WHERE EXISTS (SELECT 1 FROM dbo.MAP_TenantFeature tf
                        WHERE tf.TenantId = @TenantId AND tf.FeatureId = f.FeatureId AND tf.IsGranted = 0);

        /* MST_Menu is a tree four levels deep (Module > Menu > SubMenu >
           Screen) and MAP_FeatureMenu names only the level a feature is sold
           at. So a menu follows its NEAREST MAPPED ANCESTOR, itself included:
           hide ADM_FINANCE and every screen beneath it goes too.

           A menu with no mapping anywhere above it is ALLOWED. Defaulting the
           other way would silently hide every screen added after this script
           was written, which is a bug nobody would think to look for here. */
        DECLARE @allowed TABLE (MenuId int PRIMARY KEY);
        WITH chain AS (
            SELECT m.MenuId, m.MenuId AS AncestorId, m.ParentMenuId, 0 AS Lvl
              FROM dbo.MST_Menu m WHERE m.IsDeleted = 0
            UNION ALL
            SELECT c.MenuId, p.MenuId, p.ParentMenuId, c.Lvl + 1
              FROM chain c
              JOIN dbo.MST_Menu p ON p.MenuId = c.ParentMenuId AND p.IsDeleted = 0
        ),
        nearest AS (
            SELECT c.MenuId, c.AncestorId,
                   ROW_NUMBER() OVER (PARTITION BY c.MenuId ORDER BY c.Lvl) AS rn
              FROM chain c
             WHERE EXISTS (SELECT 1 FROM dbo.MAP_FeatureMenu fm WHERE fm.MenuId = c.AncestorId)
        )
        INSERT @allowed (MenuId)
        SELECT m.MenuId
          FROM dbo.MST_Menu m
          LEFT JOIN nearest n ON n.MenuId = m.MenuId AND n.rn = 1
         WHERE m.IsDeleted = 0
           AND (n.AncestorId IS NULL
                OR EXISTS (SELECT 1 FROM dbo.MAP_FeatureMenu fm
                            JOIN @features af ON af.FeatureId = fm.FeatureId
                           WHERE fm.MenuId = n.AncestorId))
        OPTION (MAXRECURSION 16);

        BEGIN TRANSACTION;

        /* Take away what the package no longer covers. */
        DELETE rm
          FROM dbo.MAP_RoleMenu rm
         WHERE rm.TenantId = @TenantId
           AND rm.MenuId NOT IN (SELECT MenuId FROM @allowed);
        DECLARE @removed int = @@ROWCOUNT;

        /* Put back what it does, following Tenant 1's role-to-menu template.
           Tenant 1 is the reference mapping; it is the only tenant whose roles
           are guaranteed to cover every menu the product ships. */
        INSERT dbo.MAP_RoleMenu (TenantId, RoleId, MenuId)
        SELECT @TenantId, mine.RoleId, t.MenuId
          FROM dbo.MAP_RoleMenu t
          JOIN dbo.MST_Role ref  ON ref.RoleId  = t.RoleId  AND ref.TenantId = 1
          JOIN dbo.MST_Role mine ON mine.RoleCode = ref.RoleCode AND mine.TenantId = @TenantId AND mine.IsDeleted = 0
         WHERE t.TenantId = 1
           AND t.MenuId IN (SELECT MenuId FROM @allowed)
           AND NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x
                            WHERE x.TenantId = @TenantId AND x.RoleId = mine.RoleId AND x.MenuId = t.MenuId);
        DECLARE @added int = @@ROWCOUNT;

        /* Keep the routing table's copy of the package in step. */
        UPDATE r SET PlanCode = p.PlanCode, SyncedUtc = SYSUTCDATETIME()
          FROM dbo.MST_TenantRoute r
          JOIN dbo.MST_TenantPlan p ON p.TenantPlanId = @planId
         WHERE r.TenantId = @TenantId;

        INSERT dbo.TRN_PlatformAuditLog (TenantId, Action, EntityName, EntityId, Detail)
        VALUES (@TenantId, N'TENANT.PLAN_APPLIED', N'MST_TenantPlan', CONVERT(nvarchar(32), @planId),
                CONCAT(N'menus added=', @added, N'; removed=', @removed));

        COMMIT;
        PRINT CONCAT('Tenant ', @TenantId, ': menus added ', @added, ', removed ', @removed, '.');
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        IF @hadPlatform = 0 EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
        THROW;
    END CATCH

    IF @hadPlatform = 0 EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
END
GO

/* 7. Move the existing tenants onto the new packages and retire the old. -- */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
GO
UPDATE s SET TenantPlanId = (SELECT TenantPlanId FROM dbo.MST_TenantPlan WHERE PlanCode = N'PREMIUM'),
             ModifiedDate = SYSUTCDATETIME()
  FROM dbo.TRN_TenantSubscription s
 WHERE s.TenantId = 1 AND s.Status IN (1, 2, 3);

UPDATE s SET TenantPlanId = (SELECT TenantPlanId FROM dbo.MST_TenantPlan WHERE PlanCode = N'GOLD'),
             ModifiedDate = SYSUTCDATETIME()
  FROM dbo.TRN_TenantSubscription s
  JOIN dbo.MST_Tenant t ON t.TenantId = s.TenantId
 WHERE t.TenantCode = N'ACME' AND s.Status IN (1, 2, 3);

UPDATE dbo.MST_TenantPlan SET IsActive = 0, ModifiedDate = SYSUTCDATETIME()
 WHERE PlanCode IN (N'STARTER', N'GROWTH', N'ENTERPRISE');
GO

/* Branding for the two tenants that exist. Regalis takes the house colours. */
UPDATE dbo.MST_Tenant
   SET BrandPrimaryColor = N'#C9A227', BrandAccentColor = N'#3F2F12',
       TagLine = N'Premium office solutions', SupportEmail = N'info@regalis.co.in',
       ModifiedDate = SYSUTCDATETIME()
 WHERE TenantId = 1 AND BrandPrimaryColor IS NULL;

UPDATE dbo.MST_Tenant
   SET BrandPrimaryColor = N'#2563EB', BrandAccentColor = N'#1E3A8A',
       TagLine = N'Work better, together', SupportEmail = N'hello@acme.example',
       ModifiedDate = SYSUTCDATETIME()
 WHERE TenantCode = N'ACME' AND BrandPrimaryColor IS NULL;
GO

/* The trigger from 005 does not know about the new columns. */
CREATE OR ALTER TRIGGER dbo.TR_MST_Tenant_Route ON dbo.MST_Tenant
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    MERGE dbo.MST_TenantRoute AS tgt
    USING (SELECT TenantId, Subdomain, DisplayName, LogoPath, BrandPrimaryColor, BrandAccentColor, TagLine,
                  CASE WHEN IsDeleted = 1 OR IsActive = 0 THEN 5 ELSE Status END AS Status
             FROM inserted) AS src
       ON src.TenantId = tgt.TenantId
    WHEN MATCHED THEN UPDATE SET Subdomain = src.Subdomain, DisplayName = src.DisplayName,
                                 LogoPath = src.LogoPath, Status = src.Status,
                                 BrandPrimaryColor = src.BrandPrimaryColor,
                                 BrandAccentColor = src.BrandAccentColor,
                                 TagLine = src.TagLine, SyncedUtc = SYSUTCDATETIME()
    WHEN NOT MATCHED BY TARGET THEN
        INSERT (TenantId, Subdomain, DisplayName, LogoPath, Status, BrandPrimaryColor, BrandAccentColor, TagLine)
        VALUES (src.TenantId, src.Subdomain, src.DisplayName, src.LogoPath, src.Status,
                src.BrandPrimaryColor, src.BrandAccentColor, src.TagLine);
END
GO
UPDATE r
   SET BrandPrimaryColor = t.BrandPrimaryColor, BrandAccentColor = t.BrandAccentColor,
       TagLine = t.TagLine, LogoPath = t.LogoPath, SyncedUtc = SYSUTCDATETIME()
  FROM dbo.MST_TenantRoute r JOIN dbo.MST_Tenant t ON t.TenantId = r.TenantId;
GO

/* 8. Apply the packages. -------------------------------------------------- */
DECLARE @t int;
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT TenantId FROM dbo.MST_Tenant WHERE IsDeleted = 0;
OPEN c; FETCH NEXT FROM c INTO @t;
WHILE @@FETCH_STATUS = 0
BEGIN
    EXEC Platform.usp_ApplyPlanToTenant @TenantId = @t;
    FETCH NEXT FROM c INTO @t;
END
CLOSE c; DEALLOCATE c;
GO
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
GO
PRINT 'SaaS 006 applied: Gold and Premium packages, feature-driven menus, tenant branding.';
