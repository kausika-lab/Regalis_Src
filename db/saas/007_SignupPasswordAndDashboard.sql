/* ---------------------------------------------------------------------------
   SaaS 007 - a password chosen at sign-up, and the tenant's own dashboard.

   TWO CHANGES, both replacing or adding a procedure. No table is altered, so
   this script is safe to re-run and safe to run on a database already serving
   tenants.

   1. Platform.usp_ProvisionTenant gains @AdminPasswordHash.

      The sign-up form now asks the person creating a workspace for a password
      and a confirmation, so they can sign in the moment provisioning finishes
      instead of waiting for an invitation. The procedure takes the HASH, never
      the password: hashing happens in the API, the parameter is checked against
      the stored format ("v1.<iterations>.<salt>.<key>"), and a caller that
      passes anything else is refused rather than quietly writing a plain-text
      password into the one column that must never be readable.

      NULL still means what it meant: an account created unusable, waiting for
      a single-use invitation. That is what platform staff provisioning a
      tenant on someone's behalf must use - staff do not choose a customer's
      password - and it is why the parameter is optional rather than required.

   2. dbo.usp_TenantDashboard - the numbers behind the tenant dashboard.

      IT TAKES NO TENANT PARAMETER, deliberately. The tenant comes from the
      session context the API already sets, which is the same value row-level
      security filters on, so there is no argument for a caller to tamper with
      and no way to ask about somebody else's workspace. Every count below is
      an ordinary query that RLS has already narrowed; the procedure contains
      no WHERE TenantId = anything.

      It refuses to run without a context rather than returning a page of
      zeros, because a dashboard full of zeros looks like a quiet week and an
      error does not.

   Idempotent; ASCII only.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 007_SignupPasswordAndDashboard.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
IF OBJECT_ID('Platform.usp_ProvisionTenant') IS NULL
    THROW 50101, 'Run 001-006 first.', 1;
GO

/* 1. Provisioning, with an optional pre-hashed admin password. -------------- */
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
    /* The admin's own password, ALREADY HASHED by the caller - never a plain
       one. NULL keeps the original behaviour: an unusable account waiting for
       an invitation. The sign-up form now collects a password and the API
       hashes it, so the person who created the workspace can sign straight
       in; a tenant created by platform staff still gets NULL, because staff
       must not choose a customer's password. */
    @AdminPasswordHash nvarchar(400) = NULL,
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

    /* "v1.<iterations>.<salt>.<key>" and nothing else. A procedure that
       accepted any string here would be one bad caller away from storing a
       plain-text password, and the column it lands in is the one thing in the
       database that must never be readable. */
    IF @AdminPasswordHash IS NOT NULL AND @AdminPasswordHash NOT LIKE N'v1.[0-9]%.%.%'
        THROW 50122, 'The admin password must arrive already hashed, in the v1 format.', 1;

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

        /* --- the first admin ---------------------------------------------
           Either the hash the caller computed from the password that person
           typed into the sign-up form, or NULL for an account that stays
           unusable until an invitation is accepted. What never happens is a
           password this procedure invents: a default password shipped with
           every new tenant is the most reliably exploited thing in any SaaS
           product, so there is no literal here to leak.

           MustChangePassword follows from that. Somebody who chose their own
           password a second ago is not asked to change it; an account opened
           for them by someone else is. */
        DECLARE @adminRole int = (SELECT NewRoleId FROM @roleMap m
                                   JOIN dbo.MST_Role r ON r.RoleId = m.OldRoleId
                                  WHERE r.RoleCode = N'ADMIN');
        INSERT dbo.MST_User (TenantId, UserType, FullName, Email, MobileNumber, PasswordHash,
                             IsEmailVerified, IsMobileVerified, Status, FailedLoginCount,
                             MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed)
        VALUES (@NewTenantId, 2, @AdminFullName, @AdminEmail, @AdminMobile, @AdminPasswordHash,
                0, 0, 1, 0, CASE WHEN @AdminPasswordHash IS NULL THEN 1 ELSE 0 END,
                SYSUTCDATETIME(), 1, 0, 0);
        DECLARE @adminUserId bigint = SCOPE_IDENTITY();

        IF @adminRole IS NOT NULL
            INSERT dbo.MAP_UserRole (TenantId, UserId, RoleId, AssignedDateUtc)
            VALUES (@NewTenantId, @adminUserId, @adminRole, SYSUTCDATETIME());

        INSERT dbo.TRN_PlatformAuditLog (PlatformUserId, TenantId, Action, EntityName, EntityId, Detail)
        VALUES (NULL, @NewTenantId, N'TENANT.PROVISIONED', N'MST_Tenant', CONVERT(nvarchar(32), @NewTenantId),
                CONCAT(N'subdomain=', LOWER(@Subdomain), N'; plan=', @PlanCode,
                       N'; admin=', @AdminEmail,
                       N'; password=', CASE WHEN @AdminPasswordHash IS NULL
                                            THEN N'invitation' ELSE N'set at signup' END));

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

/* 2. The tenant dashboard. -------------------------------------------------
   One row, so one round trip. The two series that are not scalars come back
   as JSON in a column rather than as extra result sets, because a caller that
   reads only the first result set would otherwise silently lose them. */
CREATE OR ALTER PROCEDURE dbo.usp_TenantDashboard
AS
BEGIN
    SET NOCOUNT ON;

    /* Fail closed and fail loudly. Without a context every count below would
       come back zero - a working page showing a dead workspace. */
    IF SESSION_CONTEXT(N'TenantId') IS NULL
        THROW 50140, 'No tenant context: set TenantId with sp_set_session_context first.', 1;

    DECLARE @now datetime2(7) = SYSUTCDATETIME();
    DECLARE @today date = CONVERT(date, @now);
    DECLARE @monthStart date = DATEFROMPARTS(YEAR(@today), MONTH(@today), 1);

    /* The tenant's own row. Row-level security means this returns one row or
       none; the procedure never names a TenantId. */
    DECLARE @displayName nvarchar(150), @tenantStatus tinyint, @onboardedUtc datetime2(7);
    SELECT TOP 1 @displayName = DisplayName, @tenantStatus = Status, @onboardedUtc = OnboardedUtc
      FROM dbo.MST_Tenant WHERE IsDeleted = 0;

    /* The live subscription and the package it is on. MST_TenantPlan is
       global - it is the price list - so this join crosses nothing. */
    DECLARE @planCode nvarchar(32), @planName nvarchar(80), @monthlyPrice decimal(18,2),
            @maxLocations int, @maxWorkspaces int, @maxStaff int, @maxMembers int,
            @subStatus tinyint, @trialEndsUtc datetime2(7), @periodEndsUtc datetime2(7),
            @billingPeriod tinyint;
    SELECT TOP 1
           @planCode = p.PlanCode, @planName = p.PlanName, @monthlyPrice = p.MonthlyPrice,
           @maxLocations = p.MaxLocations, @maxWorkspaces = p.MaxWorkspaces,
           @maxStaff = p.MaxStaffUsers, @maxMembers = p.MaxMembers,
           @subStatus = s.Status, @trialEndsUtc = s.TrialEndsUtc,
           @periodEndsUtc = s.CurrentPeriodEndUtc, @billingPeriod = s.BillingPeriod
      FROM dbo.TRN_TenantSubscription s
      JOIN dbo.MST_TenantPlan p ON p.TenantPlanId = s.TenantPlanId
     WHERE s.IsDeleted = 0 AND s.Status IN (1, 2, 3)
     ORDER BY s.SubscriptionId DESC;

    /* --- people ---------------------------------------------------------- */
    DECLARE @members int, @membersActive int, @membersNew int, @staff int, @locations int;
    SELECT @members       = COUNT(*),
           @membersActive = SUM(CASE WHEN Status = 1 THEN 1 ELSE 0 END),
           @membersNew    = SUM(CASE WHEN CreatedDate >= @monthStart THEN 1 ELSE 0 END)
      FROM dbo.MST_User WHERE IsDeleted = 0 AND UserType = 1;          -- 1 Customer
    SELECT @staff = COUNT(*)
      FROM dbo.MST_User WHERE IsDeleted = 0 AND UserType IN (2, 3);    -- 2 Admin, 3 Staff
    SELECT @locations = COUNT(*) FROM dbo.MST_Location WHERE IsDeleted = 0;

    /* --- desks and cabins ------------------------------------------------
       "Occupied" is a question about right now, so it is answered from the
       bookings rather than from MST_Workspace.Status, which is a maintenance
       flag that nothing updates when a booking starts. Status 2 is honoured
       as well, for a desk an admin has marked occupied by hand. */
    DECLARE @workspaces int, @bookable int, @occupied int;
    SELECT @workspaces = COUNT(*),
           @bookable   = SUM(CASE WHEN IsBookable = 1 AND Status = 1 THEN 1 ELSE 0 END)
      FROM dbo.MST_Workspace WHERE IsDeleted = 0;
    SELECT @occupied = COUNT(*)
      FROM dbo.MST_Workspace w
     WHERE w.IsDeleted = 0
       AND (w.Status = 2                                               -- Occupied by hand
            OR EXISTS (SELECT 1 FROM dbo.TRN_Booking b
                        WHERE b.WorkspaceId = w.WorkspaceId AND b.IsDeleted = 0
                          AND b.Status IN (2, 3)                       -- Confirmed, CheckedIn
                          AND b.StartUtc <= @now AND b.EndUtc > @now));

    /* --- bookings and passes --------------------------------------------- */
    DECLARE @bookingsToday int, @checkedIn int, @bookingsWeek int, @activePasses int;
    SELECT @bookingsToday = SUM(CASE WHEN BookingDate = @today AND Status NOT IN (5, 6) THEN 1 ELSE 0 END),
           @checkedIn     = SUM(CASE WHEN Status = 3 THEN 1 ELSE 0 END),
           @bookingsWeek  = SUM(CASE WHEN BookingDate > @today
                                      AND BookingDate <= DATEADD(day, 7, @today)
                                      AND Status IN (1, 2) THEN 1 ELSE 0 END)
      FROM dbo.TRN_Booking WHERE IsDeleted = 0;
    SELECT @activePasses = COUNT(*)
      FROM dbo.TRN_CustomerPass
     WHERE IsDeleted = 0 AND Status = 1 AND ValidTo >= @today;         -- 1 Active

    /* --- money -----------------------------------------------------------
       Revenue is money actually taken: a successful payment, less whatever
       was refunded from it. Invoiced-but-unpaid is a different number and is
       reported next to it as outstanding rather than folded in. */
    DECLARE @revenueTotal decimal(18,2), @revenueMonth decimal(18,2), @revenue30 decimal(18,2);
    SELECT @revenueTotal = ISNULL(SUM(Amount - ISNULL(RefundedAmount, 0)), 0),
           @revenueMonth = ISNULL(SUM(CASE WHEN PaidUtc >= @monthStart
                                           THEN Amount - ISNULL(RefundedAmount, 0) ELSE 0 END), 0),
           @revenue30    = ISNULL(SUM(CASE WHEN PaidUtc >= DATEADD(day, -30, @now)
                                           THEN Amount - ISNULL(RefundedAmount, 0) ELSE 0 END), 0)
      FROM dbo.TRN_Payment WHERE IsDeleted = 0 AND Status = 2;         -- 2 Success

    DECLARE @outstanding decimal(18,2), @outstandingCount int, @overdueCount int;
    SELECT @outstanding      = ISNULL(SUM(OutstandingAmount), 0),
           @outstandingCount = COUNT(*),
           @overdueCount     = SUM(CASE WHEN DueDate < @today THEN 1 ELSE 0 END)
      FROM dbo.TRN_Invoice WHERE IsDeleted = 0 AND Status IN (1, 3);   -- Pending, PartiallyPaid

    /* --- six months of revenue, as JSON --------------------------------- */
    DECLARE @trend nvarchar(max) =
        (SELECT CONVERT(char(7), d.mStart, 126) AS month,
                CONVERT(decimal(18,2), ISNULL(SUM(p.Amount - ISNULL(p.RefundedAmount, 0)), 0)) AS amount
           FROM (SELECT DATEADD(month, -n.v, @monthStart) AS mStart
                   FROM (VALUES (5), (4), (3), (2), (1), (0)) AS n(v)) AS d
           LEFT JOIN dbo.TRN_Payment p
                  ON p.IsDeleted = 0 AND p.Status = 2
                 AND p.PaidUtc >= d.mStart AND p.PaidUtc < DATEADD(month, 1, d.mStart)
          GROUP BY d.mStart
          ORDER BY d.mStart
            FOR JSON PATH);

    /* --- occupancy by kind of space, as JSON ----------------------------- */
    DECLARE @byType nvarchar(max) =
        (SELECT t.TypeName AS name,
                COUNT(w.WorkspaceId) AS total,
                ISNULL(SUM(w.Busy), 0) AS occupied
           FROM dbo.MST_WorkspaceType t
           /* Whether each desk is busy is worked out one level down: an
              aggregate cannot contain a subquery, so EXISTS has to become a
              column before SUM can count it. */
           LEFT JOIN (SELECT w2.WorkspaceId, w2.WorkspaceTypeId,
                             CASE WHEN w2.Status = 2
                                    OR EXISTS (SELECT 1 FROM dbo.TRN_Booking b
                                                WHERE b.WorkspaceId = w2.WorkspaceId AND b.IsDeleted = 0
                                                  AND b.Status IN (2, 3)
                                                  AND b.StartUtc <= @now AND b.EndUtc > @now)
                                  THEN 1 ELSE 0 END AS Busy
                        FROM dbo.MST_Workspace w2 WHERE w2.IsDeleted = 0) AS w
                  ON w.WorkspaceTypeId = t.WorkspaceTypeId
          WHERE t.IsDeleted = 0
          GROUP BY t.TypeName
         HAVING COUNT(w.WorkspaceId) > 0
          ORDER BY COUNT(w.WorkspaceId) DESC
            FOR JSON PATH);

    SELECT DisplayName         = @displayName,
           TenantStatus        = @tenantStatus,
           OnboardedUtc        = @onboardedUtc,
           PlanCode            = @planCode,
           PlanName            = @planName,
           MonthlyPrice        = @monthlyPrice,
           BillingPeriod       = @billingPeriod,
           SubscriptionStatus  = @subStatus,
           TrialEndsUtc        = @trialEndsUtc,
           PeriodEndsUtc       = @periodEndsUtc,
           MaxLocations        = @maxLocations,
           MaxWorkspaces       = @maxWorkspaces,
           MaxStaffUsers       = @maxStaff,
           MaxMembers          = @maxMembers,
           Members             = ISNULL(@members, 0),
           MembersActive       = ISNULL(@membersActive, 0),
           MembersNewThisMonth = ISNULL(@membersNew, 0),
           StaffUsers          = ISNULL(@staff, 0),
           Locations           = ISNULL(@locations, 0),
           Workspaces          = ISNULL(@workspaces, 0),
           WorkspacesBookable  = ISNULL(@bookable, 0),
           WorkspacesOccupied  = ISNULL(@occupied, 0),
           BookingsToday       = ISNULL(@bookingsToday, 0),
           CheckedInNow        = ISNULL(@checkedIn, 0),
           BookingsNext7Days   = ISNULL(@bookingsWeek, 0),
           ActivePasses        = ISNULL(@activePasses, 0),
           RevenueTotal        = ISNULL(@revenueTotal, 0),
           RevenueThisMonth    = ISNULL(@revenueMonth, 0),
           RevenueLast30Days   = ISNULL(@revenue30, 0),
           Outstanding         = ISNULL(@outstanding, 0),
           OutstandingInvoices = ISNULL(@outstandingCount, 0),
           OverdueInvoices     = ISNULL(@overdueCount, 0),
           RevenueTrendJson    = @trend,
           WorkspaceTypesJson  = @byType;
END
GO

/* The application role runs it. The platform role does not need it: a
   platform console reads across tenants, and must not borrow a procedure
   built to answer "my workspace". */
IF DATABASE_PRINCIPAL_ID('rg_app') IS NOT NULL
    GRANT EXECUTE ON dbo.usp_TenantDashboard TO rg_app;
GO
PRINT 'SaaS 007 applied: provisioning takes a pre-hashed admin password; dbo.usp_TenantDashboard created.';
