/* ---------------------------------------------------------------------------
   SaaS 005 - routing, provisioning, plans, and the first platform account.

   Four things:

   1. MST_TenantRoute - the ONE table outside Row-Level Security.

      Resolving acme.regalis.app to a tenant happens BEFORE anybody has
      authenticated, so it cannot itself be behind a tenant filter - that is a
      chicken and egg. Rather than lifting RLS from MST_Tenant, this keeps a
      narrow copy of only what a login page needs: the id, the name, the logo
      and whether sign-in is allowed at all. No billing, no contact, no GST
      number, no counts. A trigger keeps it in step.

      The API must never expose this table as a list. It answers "who is
      acme?", never "who are all of you?".

   2. Platform.usp_ProvisionTenant - a new operator, complete and isolated.

      A new tenant gets its own COPY of the roles, permission maps, menu maps,
      settings and number sequences. Copies, not references: a platform tweak
      must never silently rewrite a live tenant's booking rules, and one
      tenant editing a role must never change another's.

   3. The plan catalogue and Regalis's own subscription.

   4. The first platform account.

   Platform objects live in their own schema, which rg_app has no rights on.
   The application role can read MST_TenantRoute and work inside its tenant; it
   cannot provision, suspend or impersonate.

   Idempotent; ASCII only.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 005_TenantProvisioning.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
GO
IF SCHEMA_ID('Platform') IS NULL
    EXEC ('CREATE SCHEMA Platform AUTHORIZATION dbo;');
GO

/* 1. The routing table. -------------------------------------------------- */
IF OBJECT_ID('dbo.MST_TenantRoute') IS NULL
CREATE TABLE dbo.MST_TenantRoute (
    TenantId     int           NOT NULL CONSTRAINT PK_MST_TenantRoute PRIMARY KEY,
    Subdomain    nvarchar(63)  NOT NULL,
    DisplayName  nvarchar(150) NOT NULL,
    LogoPath     nvarchar(500)     NULL,
    /* Copied from MST_Tenant so the sign-in page can refuse early, with the
       right message, without reading anything else about the tenant. */
    Status       tinyint       NOT NULL,
    SignInAllowed AS (CONVERT(bit, CASE WHEN Status IN (1, 2) THEN 1 ELSE 0 END)) PERSISTED,
    SyncedUtc    datetime2     NOT NULL CONSTRAINT DF_Route_Synced DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT FK_Route_Tenant FOREIGN KEY (TenantId) REFERENCES dbo.MST_Tenant (TenantId)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_TenantRoute_Subdomain')
    CREATE UNIQUE INDEX UX_TenantRoute_Subdomain ON dbo.MST_TenantRoute (Subdomain);
GO

CREATE OR ALTER TRIGGER dbo.TR_MST_Tenant_Route ON dbo.MST_Tenant
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    MERGE dbo.MST_TenantRoute AS tgt
    USING (SELECT TenantId, Subdomain, DisplayName, LogoPath,
                  CASE WHEN IsDeleted = 1 OR IsActive = 0 THEN 5 ELSE Status END AS Status
             FROM inserted) AS src
       ON src.TenantId = tgt.TenantId
    WHEN MATCHED THEN UPDATE SET Subdomain = src.Subdomain, DisplayName = src.DisplayName,
                                 LogoPath = src.LogoPath, Status = src.Status,
                                 SyncedUtc = SYSUTCDATETIME()
    WHEN NOT MATCHED BY TARGET THEN
        INSERT (TenantId, Subdomain, DisplayName, LogoPath, Status)
        VALUES (src.TenantId, src.Subdomain, src.DisplayName, src.LogoPath, src.Status);
END
GO

/* Backfill. The platform context is needed because MST_Tenant is behind RLS. */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
GO
MERGE dbo.MST_TenantRoute AS tgt
USING (SELECT TenantId, Subdomain, DisplayName, LogoPath,
              CASE WHEN IsDeleted = 1 OR IsActive = 0 THEN 5 ELSE Status END AS Status
         FROM dbo.MST_Tenant) AS src
   ON src.TenantId = tgt.TenantId
WHEN MATCHED THEN UPDATE SET Subdomain = src.Subdomain, DisplayName = src.DisplayName,
                             LogoPath = src.LogoPath, Status = src.Status, SyncedUtc = SYSUTCDATETIME()
WHEN NOT MATCHED BY TARGET THEN
    INSERT (TenantId, Subdomain, DisplayName, LogoPath, Status)
    VALUES (src.TenantId, src.Subdomain, src.DisplayName, src.LogoPath, src.Status);
PRINT CONCAT('Tenant routes synced: ', @@ROWCOUNT);
GO

/* 2. The plan catalogue. ------------------------------------------------- */
MERGE dbo.MST_TenantPlan AS tgt
USING (VALUES
    (N'STARTER',    N'Starter',    4999.00,  53989.00, 14, 1,    25,   5,  100),
    (N'GROWTH',     N'Growth',    12999.00, 140389.00, 14, 3,   150,  25,  500),
    (N'ENTERPRISE', N'Enterprise',29999.00, 323989.00, 30, NULL, NULL, NULL, NULL)
) AS src (PlanCode, PlanName, MonthlyPrice, AnnualPrice, TrialDays,
          MaxLocations, MaxWorkspaces, MaxStaffUsers, MaxMembers)
   ON src.PlanCode = tgt.PlanCode
WHEN NOT MATCHED BY TARGET THEN
    INSERT (PlanCode, PlanName, MonthlyPrice, AnnualPrice, TrialDays,
            MaxLocations, MaxWorkspaces, MaxStaffUsers, MaxMembers, DisplayOrder)
    VALUES (src.PlanCode, src.PlanName, src.MonthlyPrice, src.AnnualPrice, src.TrialDays,
            src.MaxLocations, src.MaxWorkspaces, src.MaxStaffUsers, src.MaxMembers,
            CASE src.PlanCode WHEN N'STARTER' THEN 10 WHEN N'GROWTH' THEN 20 ELSE 30 END);
DECLARE @plans int = (SELECT COUNT(*) FROM dbo.MST_TenantPlan);
PRINT CONCAT('Plans present: ', @plans);
GO

/* Regalis's own subscription - Enterprise, so the pilot tenant is not
   artificially limited while it is the only tenant. */
IF NOT EXISTS (SELECT 1 FROM dbo.TRN_TenantSubscription WHERE TenantId = 1 AND Status IN (1,2,3))
INSERT dbo.TRN_TenantSubscription (TenantId, TenantPlanId, Status, BillingPeriod,
                                   CurrentPeriodStartUtc, CurrentPeriodEndUtc)
SELECT 1, TenantPlanId, 2, 2, SYSUTCDATETIME(), DATEADD(year, 1, SYSUTCDATETIME())
  FROM dbo.MST_TenantPlan WHERE PlanCode = N'ENTERPRISE';
GO

/* 3. Provisioning a new operator. ---------------------------------------- */
CREATE OR ALTER PROCEDURE Platform.usp_ProvisionTenant
    @TenantCode    nvarchar(32),
    @LegalName     nvarchar(200),
    @DisplayName   nvarchar(150),
    @Subdomain     nvarchar(63),
    @BillingEmail  nvarchar(256),
    @PlanCode      nvarchar(32)  = N'STARTER',
    @AdminFullName nvarchar(150),
    @AdminEmail    nvarchar(256),
    @AdminMobile   nvarchar(20),
    @LocationName  nvarchar(150) = N'Main Branch',
    @NewTenantId   int OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @planId int = (SELECT TenantPlanId FROM dbo.MST_TenantPlan
                            WHERE PlanCode = @PlanCode AND IsDeleted = 0);
    IF @planId IS NULL THROW 50120, 'Unknown plan code.', 1;

    IF EXISTS (SELECT 1 FROM dbo.MST_TenantRoute WHERE Subdomain = LOWER(@Subdomain))
        THROW 50121, 'That subdomain is already taken.', 1;

    /* Provisioning writes into a tenant that does not exist yet, so it needs
       the platform context. It is set here and cleared at the end, and this
       procedure lives in a schema the application role cannot execute. */
    DECLARE @hadPlatform bit = CONVERT(bit, ISNULL(SESSION_CONTEXT(N'PlatformAccess'), 0));
    EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;

    BEGIN TRY
        BEGIN TRANSACTION;

        INSERT dbo.MST_Tenant (TenantCode, LegalName, DisplayName, Subdomain, Status, BillingEmail)
        VALUES (@TenantCode, @LegalName, @DisplayName, LOWER(@Subdomain), 1, @BillingEmail);
        SET @NewTenantId = SCOPE_IDENTITY();

        DECLARE @trial int = (SELECT TrialDays FROM dbo.MST_TenantPlan WHERE TenantPlanId = @planId);
        INSERT dbo.TRN_TenantSubscription (TenantId, TenantPlanId, Status, BillingPeriod,
                                           CurrentPeriodStartUtc, CurrentPeriodEndUtc, TrialEndsUtc)
        VALUES (@NewTenantId, @planId, 1, 1, SYSUTCDATETIME(),
                DATEADD(day, @trial, SYSUTCDATETIME()), DATEADD(day, @trial, SYSUTCDATETIME()));

        /* --- its own copy of the roles ---------------------------------- */
        DECLARE @roleMap TABLE (OldRoleId int, NewRoleId int);
        MERGE dbo.MST_Role AS tgt
        USING (SELECT RoleId, RoleCode, RoleName, Description, PortalType, IsSystemRole
                 FROM dbo.MST_Role WHERE TenantId = 1 AND IsDeleted = 0) AS src
           ON 1 = 0
        WHEN NOT MATCHED BY TARGET THEN
            INSERT (TenantId, RoleCode, RoleName, Description, PortalType, IsSystemRole,
                    CreatedDate, IsActive, IsDeleted)
            VALUES (@NewTenantId, src.RoleCode, src.RoleName, src.Description, src.PortalType,
                    src.IsSystemRole, SYSUTCDATETIME(), 1, 0)
        OUTPUT src.RoleId, inserted.RoleId INTO @roleMap (OldRoleId, NewRoleId);

        /* --- the same permissions those roles had ----------------------- */
        INSERT dbo.MAP_RolePermission (TenantId, RoleId, PermissionId)
        SELECT @NewTenantId, m.NewRoleId, rp.PermissionId
          FROM dbo.MAP_RolePermission rp
          JOIN @roleMap m ON m.OldRoleId = rp.RoleId
         WHERE rp.TenantId = 1;

        /* --- the same screens ------------------------------------------- */
        INSERT dbo.MAP_RoleMenu (TenantId, RoleId, MenuId)
        SELECT @NewTenantId, m.NewRoleId, rm.MenuId
          FROM dbo.MAP_RoleMenu rm
          JOIN @roleMap m ON m.OldRoleId = rm.RoleId
         WHERE rm.TenantId = 1;

        /* --- its own settings, copied not shared ------------------------ */
        INSERT dbo.MST_AppSetting (TenantId, SettingKey, SettingValue, SettingGroup, DataType,
                                   Description, IsEditableByAdmin, IsSecret,
                                   CreatedDate, IsActive, IsDeleted)
        SELECT @NewTenantId, SettingKey, SettingValue, SettingGroup, DataType,
               Description, IsEditableByAdmin, IsSecret, SYSUTCDATETIME(), 1, 0
          FROM dbo.MST_AppSetting
         WHERE TenantId = 1 AND IsDeleted = 0 AND IsSecret = 0;

        /* --- its own numbering, starting at zero ------------------------
           Each operator needs an unbroken series of its own. Sharing a
           counter would interleave invoice numbers across operators, leave
           gaps in everyone's books, and let one infer another's volume. */
        INSERT dbo.MST_NumberSequence (TenantId, SequenceKey, FinancialYear, Prefix, CurrentValue)
        SELECT @NewTenantId, SequenceKey, FinancialYear, Prefix, 0
          FROM dbo.MST_NumberSequence
         WHERE TenantId = 1;

        /* --- a first location ------------------------------------------- */
        INSERT dbo.MST_Location (TenantId, LocationCode, LocationName, WorkingHoursStart,
                                 WorkingHoursEnd, WorkingDays, IsDefault, CreatedDate,
                                 IsActive, IsDeleted)
        VALUES (@NewTenantId, N'MAIN', @LocationName, '09:00', '19:00', N'1,2,3,4,5,6',
                1, SYSUTCDATETIME(), 1, 0);

        /* --- the first admin, with NO password --------------------------
           Provisioning never sets a password. The account is created
           unusable and the API sends a single-use invitation; a default
           password shipped with every new tenant is the most reliably
           exploited thing in any SaaS product. */
        DECLARE @adminRole int = (SELECT NewRoleId FROM @roleMap m
                                   JOIN dbo.MST_Role r ON r.RoleId = m.OldRoleId
                                  WHERE r.RoleCode = N'ADMIN');
        INSERT dbo.MST_User (TenantId, UserType, FullName, Email, MobileNumber, PasswordHash,
                             IsEmailVerified, IsMobileVerified, Status, FailedLoginCount,
                             MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed)
        VALUES (@NewTenantId, 2, @AdminFullName, @AdminEmail, @AdminMobile, NULL,
                0, 0, 1, 0, 1, SYSUTCDATETIME(), 1, 0, 0);
        DECLARE @adminUserId bigint = SCOPE_IDENTITY();

        IF @adminRole IS NOT NULL
            INSERT dbo.MAP_UserRole (TenantId, UserId, RoleId, AssignedDateUtc)
            VALUES (@NewTenantId, @adminUserId, @adminRole, SYSUTCDATETIME());

        INSERT dbo.TRN_PlatformAuditLog (PlatformUserId, TenantId, Action, EntityName, EntityId, Detail)
        VALUES (NULL, @NewTenantId, N'TENANT.PROVISIONED', N'MST_Tenant', CONVERT(nvarchar(32), @NewTenantId),
                CONCAT(N'subdomain=', LOWER(@Subdomain), N'; plan=', @PlanCode));

        COMMIT;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        IF @hadPlatform = 0 EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
        THROW;
    END CATCH

    IF @hadPlatform = 0 EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
END
GO

/* 4. The first platform account. ----------------------------------------
   DEV CONVENIENCE: the password hash is copied from admin@regalis.in so the
   console can be opened immediately on a developer machine. On UAT and
   production, create the owner with a NULL hash and send an invitation -
   see the note in db\saas\README.md. Rotate this before any real use. */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
GO
IF NOT EXISTS (SELECT 1 FROM dbo.MST_PlatformUser WHERE Email = N'platform@regalis.in')
INSERT dbo.MST_PlatformUser (FullName, Email, PasswordHash, PlatformRole, MfaEnabled,
                             Status, MustChangePassword)
SELECT N'Platform Owner', N'platform@regalis.in', u.PasswordHash, 1, 0, 1, 1
  FROM dbo.MST_User u
 WHERE u.Email = N'admin@regalis.in' AND u.IsDeleted = 0;
GO
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
GO

/* 5. Rights. The application role may read routes and work inside its tenant;
      it may not touch the platform schema at all. */
IF DATABASE_PRINCIPAL_ID('rg_app') IS NOT NULL
BEGIN
    DENY EXECUTE ON SCHEMA::Platform TO rg_app;
    DENY SELECT, INSERT, UPDATE, DELETE ON dbo.MST_PlatformUser TO rg_app;
    DENY INSERT, UPDATE, DELETE ON dbo.MST_TenantRoute TO rg_app;
END
IF DATABASE_PRINCIPAL_ID('rg_platform') IS NULL
    CREATE ROLE rg_platform;
GO
GRANT EXECUTE ON SCHEMA::Platform TO rg_platform;
GRANT SELECT, INSERT, UPDATE ON dbo.MST_PlatformUser TO rg_platform;
GO
PRINT 'SaaS 005 applied: routing, provisioning, plans and the platform account are in place.';
