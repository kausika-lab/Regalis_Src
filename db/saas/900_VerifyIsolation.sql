/* ---------------------------------------------------------------------------
   SaaS 900 - prove the isolation, do not assume it.

   Six checks against the live database. Each one PRINTs PASS or raises. Run it
   after any change to the schema, the policy or the predicate - it is cheap and
   it is the only thing standing between "we filter by tenant" and "we are sure".

   It creates a throwaway tenant (TenantCode SELFTEST), uses it, and removes it
   again, so it is safe to run repeatedly on a working database.

     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 900_VerifyIsolation.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
GO

DECLARE @fail int = 0, @t2 int, @n int, @blocked bit;

/* ---- setup, as the platform ------------------------------------------- */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
EXEC sys.sp_set_session_context @key = N'TenantId',       @value = NULL;

DELETE FROM dbo.MST_User   WHERE Email = N'selftest@example.invalid';
DELETE r FROM dbo.MST_TenantRoute r JOIN dbo.MST_Tenant t ON t.TenantId = r.TenantId WHERE t.TenantCode = N'SELFTEST';
DELETE FROM dbo.MST_Tenant WHERE TenantCode = N'SELFTEST';

INSERT dbo.MST_Tenant (TenantCode, LegalName, DisplayName, Subdomain, Status, BillingEmail)
VALUES (N'SELFTEST', N'Isolation Self Test', N'Self Test', N'selftest', 2, N'selftest@example.invalid');
SET @t2 = SCOPE_IDENTITY();

/* A user that belongs to the test tenant and to nobody else. */
INSERT dbo.MST_User (TenantId, UserType, FullName, Email, MobileNumber, IsEmailVerified,
                     IsMobileVerified, Status, FailedLoginCount, MustChangePassword,
                     CreatedDate, IsActive, IsDeleted, PayLaterAllowed)
VALUES (@t2, 1, N'Self Test', N'selftest@example.invalid', N'9000000001', 0, 0, 1, 0, 0,
        SYSUTCDATETIME(), 1, 0, 0);

/* ---- 1. A tenant sees its own rows ------------------------------------- */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;
EXEC sys.sp_set_session_context @key = N'TenantId',       @value = @t2;
SELECT @n = COUNT(*) FROM dbo.MST_User WHERE Email = N'selftest@example.invalid';
IF @n = 1 PRINT '  PASS 1  a tenant sees its own row';
ELSE BEGIN PRINT '  FAIL 1  a tenant cannot see its own row'; SET @fail += 1; END

/* ---- 2. Another tenant does not -------------------------------------- */
EXEC sys.sp_set_session_context @key = N'TenantId', @value = 1;
SELECT @n = COUNT(*) FROM dbo.MST_User WHERE Email = N'selftest@example.invalid';
IF @n = 0 PRINT '  PASS 2  tenant 1 cannot see tenant 2 rows';
ELSE BEGIN PRINT '  FAIL 2  CROSS-TENANT READ - tenant 1 saw tenant 2 data'; SET @fail += 1; END

/* ---- 3. No session context at all sees nothing (fail closed) ---------- */
EXEC sys.sp_set_session_context @key = N'TenantId', @value = NULL;
SELECT @n = COUNT(*) FROM dbo.MST_User;
IF @n = 0 PRINT '  PASS 3  a connection with no tenant sees an empty database';
ELSE BEGIN PRINT CONCAT('  FAIL 3  FAILS OPEN - ', @n, ' rows visible with no tenant set'); SET @fail += 1; END

/* ---- 4. A tenant cannot write a row into another tenant --------------- */
EXEC sys.sp_set_session_context @key = N'TenantId', @value = @t2;
SET @blocked = 0;
BEGIN TRY
    INSERT dbo.MST_User (TenantId, UserType, FullName, Email, MobileNumber, IsEmailVerified,
                         IsMobileVerified, Status, FailedLoginCount, MustChangePassword,
                         CreatedDate, IsActive, IsDeleted, PayLaterAllowed)
    VALUES (1, 1, N'Smuggled', N'smuggled@example.invalid', N'9000000002', 0, 0, 1, 0, 0,
            SYSUTCDATETIME(), 1, 0, 0);
END TRY
BEGIN CATCH
    SET @blocked = 1;
END CATCH
IF @blocked = 1 PRINT '  PASS 4  insert into another tenant is blocked by the database';
ELSE BEGIN PRINT '  FAIL 4  a tenant wrote a row into another tenant'; SET @fail += 1; END

/* ---- 5. A tenant cannot move its own row to another tenant ------------ */
SET @blocked = 0;
BEGIN TRY
    UPDATE dbo.MST_User SET TenantId = 1 WHERE Email = N'selftest@example.invalid';
END TRY
BEGIN CATCH
    SET @blocked = 1;
END CATCH
IF @blocked = 1 PRINT '  PASS 5  moving a row to another tenant is blocked';
ELSE BEGIN PRINT '  FAIL 5  a row was moved into another tenant'; SET @fail += 1; END

/* ---- 6. A tenant cannot delete what it cannot see --------------------- */
EXEC sys.sp_set_session_context @key = N'TenantId', @value = @t2;
DELETE FROM dbo.MST_User WHERE Email = N'admin@regalis.in';   /* a tenant 1 row */
IF @@ROWCOUNT = 0 PRINT '  PASS 6  delete cannot reach another tenant''s rows';
ELSE BEGIN PRINT '  FAIL 6  CROSS-TENANT DELETE'; SET @fail += 1; END

/* ---- teardown --------------------------------------------------------- */
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;
EXEC sys.sp_set_session_context @key = N'TenantId',       @value = NULL;
DELETE FROM dbo.MST_User   WHERE Email IN (N'selftest@example.invalid', N'smuggled@example.invalid');
/* The routing row is a child of the tenant (005), so it goes first. */
DELETE r FROM dbo.MST_TenantRoute r JOIN dbo.MST_Tenant t ON t.TenantId = r.TenantId WHERE t.TenantCode = N'SELFTEST';
DELETE FROM dbo.MST_Tenant WHERE TenantCode = N'SELFTEST';
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = NULL;

IF @fail > 0
BEGIN
    DECLARE @m nvarchar(200) = CONCAT('Isolation self-test FAILED: ', @fail, ' of 6 checks.');
    THROW 50110, @m, 1;
END
PRINT 'SaaS 900: all 6 isolation checks passed.';
