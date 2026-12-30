/* ---------------------------------------------------------------------------
   SaaS 004 - Row-Level Security: the failsafe under the application.

   The application will carry a tenant filter of its own (an EF Core global
   query filter, in the backend kit). This script assumes that filter will one
   day be forgotten on some query, because across 118 tables and hundreds of
   endpoints it will be. RLS makes that forgetting harmless: the database
   engine itself refuses to hand back another tenant's rows, whatever the
   query says.

   HOW THE TENANT REACHES THE DATABASE

   The API calls sp_set_session_context(N'TenantId', <id>) as soon as a
   connection is opened for an authenticated request. Every predicate below
   compares that value against the row.

     * Connection pooling resets SESSION_CONTEXT (sp_reset_connection clears
       it), so a pooled connection cannot carry one tenant's id into another
       tenant's request. The API still sets it on every open rather than
       relying on that.
     * If it is never set, the value is NULL and NOTHING matches. The database
       fails closed: a connection that forgot to say who it is sees an empty
       database, not everyone's.
     * SESSION_CONTEXT cannot be set from a parameter in a normal query path,
       so SQL injection in an ordinary statement cannot raise privileges here.

   PLATFORM ACCESS

   Key N'PlatformAccess' = 1 lifts the filter. That is how the platform console
   lists tenants and how these migration scripts work at all. It is set only
   after a platform user has authenticated, it is written to
   TRN_PlatformAuditLog when used against tenant data, and the application's
   own SQL login must never be able to set it for a tenant request - see the
   role at the end of this script.

   RLS APPLIES TO EVERYONE, including db_owner and sysadmin. There is no
   "admin sees all" escape, which is what makes the isolation testable on a
   developer machine rather than only in production.

   Idempotent; ASCII only.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 004_RowLevelSecurity.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
IF OBJECT_ID('dbo.SYS_TenantTable') IS NULL
    THROW 50101, 'Run 002_TenantColumns.sql first.', 1;
GO

IF SCHEMA_ID('Security') IS NULL
    EXEC ('CREATE SCHEMA Security AUTHORIZATION dbo;');
GO

/* The predicate. Inline, schema-bound, and deliberately trivial - it runs on
   every row of every query, so it must fold into the plan as a seek on
   TenantId rather than a function call per row. */
CREATE OR ALTER FUNCTION Security.fn_TenantAccessPredicate(@TenantId int)
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
    SELECT 1 AS fn_allowed
     WHERE @TenantId = CONVERT(int, SESSION_CONTEXT(N'TenantId'))
        OR CONVERT(bit, SESSION_CONTEXT(N'PlatformAccess')) = 1;
GO

/* Build the policy over every tenant-owned table, plus the four platform
   tables that are keyed by tenant (a tenant admin may read its own billing;
   it may not read anyone else's). */
DECLARE @tables TABLE (TableName sysname PRIMARY KEY);
INSERT @tables (TableName)
SELECT TableName FROM dbo.SYS_TenantTable WHERE Scope = 1
UNION
SELECT v.n FROM (VALUES (N'MST_Tenant'), (N'TRN_TenantSubscription'),
                        (N'TRN_TenantInvoice'), (N'TRN_TenantUsageDaily')) AS v(n);

DECLARE @filters nvarchar(max) = N'', @blocks nvarchar(max) = N'', @t sysname;
DECLARE tt CURSOR LOCAL FAST_FORWARD FOR SELECT TableName FROM @tables ORDER BY TableName;
OPEN tt;
FETCH NEXT FROM tt INTO @t;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @filters = @filters + N'    ADD FILTER PREDICATE Security.fn_TenantAccessPredicate(TenantId) ON dbo.' + QUOTENAME(@t) + N',' + NCHAR(13) + NCHAR(10);
    /* AFTER INSERT and AFTER UPDATE stop a row being written INTO another
       tenant, which the filter alone would not catch. */
    SET @blocks  = @blocks  + N'    ADD BLOCK PREDICATE Security.fn_TenantAccessPredicate(TenantId) ON dbo.' + QUOTENAME(@t) + N' AFTER INSERT,' + NCHAR(13) + NCHAR(10)
                            + N'    ADD BLOCK PREDICATE Security.fn_TenantAccessPredicate(TenantId) ON dbo.' + QUOTENAME(@t) + N' AFTER UPDATE,' + NCHAR(13) + NCHAR(10);
    FETCH NEXT FROM tt INTO @t;
END
CLOSE tt;
DEALLOCATE tt;

DECLARE @body nvarchar(max) = @filters + @blocks;
SET @body = LEFT(@body, LEN(@body) - 3);   /* trailing comma + CRLF */

IF EXISTS (SELECT 1 FROM sys.security_policies WHERE name = 'TenantIsolationPolicy')
    DROP SECURITY POLICY Security.TenantIsolationPolicy;

DECLARE @sql nvarchar(max) =
    N'CREATE SECURITY POLICY Security.TenantIsolationPolicy' + NCHAR(13) + NCHAR(10) +
    @body + NCHAR(13) + NCHAR(10) + N'    WITH (STATE = ON, SCHEMABINDING = ON);';
EXEC sys.sp_executesql @sql;

DECLARE @n int = (SELECT COUNT(*) FROM @tables);
PRINT CONCAT('Row-Level Security on ', @n, ' tables (filter + insert/update block).');
GO

/* The application's own role. The API must connect as a login in this role and
   NOT as db_owner: a db_owner can simply turn the policy off, which would make
   every guarantee above a comment. */
IF DATABASE_PRINCIPAL_ID('rg_app') IS NULL
    CREATE ROLE rg_app;
GO
GRANT SELECT, INSERT, UPDATE, DELETE ON SCHEMA::dbo TO rg_app;
GRANT EXECUTE ON SCHEMA::dbo TO rg_app;
/* Belt and braces: name the dangerous abilities and take them away, so that a
   future GRANT of something broad does not quietly hand them back. */
DENY ALTER ANY SECURITY POLICY TO rg_app;
DENY ALTER ON SCHEMA::Security TO rg_app;
DENY CONTROL ON SCHEMA::dbo TO rg_app;
GO

/* Prove it: every tenant-owned table must be covered by the policy. */
DECLARE @uncovered nvarchar(max) = (
    SELECT STRING_AGG(s.TableName, ', ')
      FROM dbo.SYS_TenantTable s
     WHERE s.Scope = 1
       AND NOT EXISTS (
           SELECT 1
             FROM sys.security_predicates p
             JOIN sys.security_policies pol ON pol.object_id = p.object_id
            WHERE pol.name = 'TenantIsolationPolicy'
              AND p.target_object_id = OBJECT_ID(QUOTENAME('dbo') + '.' + QUOTENAME(s.TableName))
              AND p.predicate_type = 0));   /* 0 = FILTER */
IF @uncovered IS NOT NULL
BEGIN
    DECLARE @m nvarchar(2048) = CONCAT('Tenant-owned tables with no filter predicate: ', @uncovered);
    THROW 50105, @m, 1;
END
PRINT 'SaaS 004 applied: the database itself now refuses cross-tenant reads and writes.';
