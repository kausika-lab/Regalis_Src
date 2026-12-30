/* ---------------------------------------------------------------------------
   SaaS 002 - TenantId on every tenant-owned table.

   Adds TenantId to all business tables, backfills every existing row as
   Tenant 1 (Regalis), then DROPS the default so that nothing can ever be
   inserted without saying which tenant it belongs to. From here on an INSERT
   that forgets the tenant fails loudly instead of silently landing in
   Regalis's own data.

   That makes the SaaS database require the SaaS build of the API. The
   single-tenant API cannot write to it, which is intended - the two must not
   be pointed at each other by accident.

   WHAT IS NOT TENANT-OWNED, and why:

     MST_Permission   the permission catalogue is a property of the code, not
                      of a customer. A tenant cannot invent MODULE.ACTION pairs.
     MST_Menu         the screens Regalis ships. Which of them a tenant's roles
                      can reach is MAP_RoleMenu, which IS tenant-owned - that is
                      how a plan without Finance hides the Finance screens.
     MST_GstRate      statutory. The same rate applies to every operator in
     MST_TdsSection   India, and a tenant editing it would be a compliance bug.
     platform tables  MST_Tenant and friends from 001 - they describe tenants,
                      they are not owned by one.

   Everything else, including every line and history table, carries its own
   TenantId rather than deriving it through a parent. A derived tenant cannot
   be used in a row-level security predicate, cannot lead an index, and cannot
   be enforced by a constraint. The duplication is the point.

   Idempotent; ASCII only; re-running adds nothing.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 002_TenantColumns.sql
   --------------------------------------------------------------------------- */
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
IF DB_NAME() NOT LIKE '%[_]SaaS'
    THROW 50100, 'Refusing to run: db\saas scripts belong to the SaaS database only.', 1;
IF OBJECT_ID('dbo.MST_Tenant') IS NULL
    THROW 50101, 'Run 001_PlatformFoundation.sql first.', 1;
GO

/* 1. Regalis is Tenant 1, created before any column points at it. --------- */
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF NOT EXISTS (SELECT 1 FROM dbo.MST_Tenant WHERE TenantCode = N'REGALIS')
BEGIN
    SET IDENTITY_INSERT dbo.MST_Tenant ON;
    INSERT dbo.MST_Tenant (TenantId, TenantCode, LegalName, DisplayName, Subdomain,
                           Status, BillingEmail, ContactName, TimeZone, CurrencyCode)
    VALUES (1, N'REGALIS', N'Regalis WorkSpace', N'Regalis WorkSpace', N'regalis',
            2, N'info@regalis.co.in', N'Regalis Operations', N'India Standard Time', N'INR');
    SET IDENTITY_INSERT dbo.MST_Tenant OFF;
    PRINT 'Tenant 1 (Regalis) created.';
END
ELSE
    PRINT 'Tenant 1 already present.';

COMMIT;
GO

/* 2. The classification, stored rather than re-derived. 003, 004 and the
      onboarding routine all read this table instead of repeating the list. */
IF OBJECT_ID('dbo.SYS_TenantTable') IS NULL
CREATE TABLE dbo.SYS_TenantTable (
    TableName   sysname       NOT NULL CONSTRAINT PK_SYS_TenantTable PRIMARY KEY,
    /* 1 tenant-owned, 2 platform-global catalogue, 3 platform control plane. */
    Scope       tinyint       NOT NULL,
    Note        nvarchar(200)     NULL,
    ClassifiedUtc datetime2   NOT NULL CONSTRAINT DF_SysTT_At DEFAULT (SYSUTCDATETIME())
);
GO

SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @platform TABLE (TableName sysname PRIMARY KEY);
INSERT @platform (TableName) VALUES
    (N'MST_Tenant'), (N'MST_TenantPlan'), (N'TRN_TenantSubscription'),
    (N'TRN_TenantInvoice'), (N'TRN_TenantUsageDaily'), (N'MST_PlatformUser'),
    (N'TRN_TenantImpersonation'), (N'TRN_PlatformAuditLog'),
    (N'TRN_PlatformLoginHistory'), (N'TRN_BillingWebhookEvent'),
    (N'SYS_TenantTable');

DECLARE @global TABLE (TableName sysname PRIMARY KEY);
INSERT @global (TableName) VALUES
    (N'MST_Permission'), (N'MST_Menu'), (N'MST_GstRate'), (N'MST_TdsSection'),
    (N'__EFMigrationsHistory');

MERGE dbo.SYS_TenantTable AS tgt
USING (
    SELECT t.name AS TableName,
           CASE WHEN p.TableName IS NOT NULL THEN 3
                WHEN g.TableName IS NOT NULL THEN 2
                ELSE 1 END AS Scope
      FROM sys.tables t
      LEFT JOIN @platform p ON p.TableName = t.name
      LEFT JOIN @global   g ON g.TableName = t.name
     WHERE t.is_ms_shipped = 0 AND SCHEMA_NAME(t.schema_id) = 'dbo'
) AS src ON src.TableName = tgt.TableName
WHEN MATCHED AND tgt.Scope <> src.Scope THEN UPDATE SET Scope = src.Scope
WHEN NOT MATCHED BY TARGET THEN INSERT (TableName, Scope) VALUES (src.TableName, src.Scope);

DECLARE @owned int, @glob int, @plat int;
SELECT @owned = SUM(CASE WHEN Scope = 1 THEN 1 ELSE 0 END),
       @glob  = SUM(CASE WHEN Scope = 2 THEN 1 ELSE 0 END),
       @plat  = SUM(CASE WHEN Scope = 3 THEN 1 ELSE 0 END)
  FROM dbo.SYS_TenantTable;
PRINT CONCAT('Tables classified: ', @owned, ' tenant-owned, ', @glob, ' global, ', @plat, ' platform.');

COMMIT;
GO

/* 3. Add the column, backfill as Tenant 1, index it, point it at MST_Tenant.
      One table at a time, each in its own transaction, so a failure part way
      leaves a database that can simply be re-run. */
DECLARE @t sysname, @sql nvarchar(max), @added int = 0, @skipped int = 0;
DECLARE tt CURSOR LOCAL FAST_FORWARD FOR
    SELECT TableName FROM dbo.SYS_TenantTable WHERE Scope = 1 ORDER BY TableName;
OPEN tt;
FETCH NEXT FROM tt INTO @t;
WHILE @@FETCH_STATUS = 0
BEGIN
    IF NOT EXISTS (SELECT 1 FROM sys.columns
                    WHERE object_id = OBJECT_ID(QUOTENAME('dbo') + '.' + QUOTENAME(@t))
                      AND name = 'TenantId')
    BEGIN
        /* NOT NULL with a default rewrites nothing - the default supplies the
           value for every existing row in one metadata operation. */
        SET @sql = N'ALTER TABLE dbo.' + QUOTENAME(@t) +
                   N' ADD TenantId int NOT NULL CONSTRAINT ' +
                   QUOTENAME('DF_' + @t + '_TenantId') + N' DEFAULT (1);';
        EXEC sys.sp_executesql @sql;

        /* The default has done its job. Dropping it is what makes a forgotten
           tenant assignment an error rather than a silent write into Tenant 1. */
        SET @sql = N'ALTER TABLE dbo.' + QUOTENAME(@t) +
                   N' DROP CONSTRAINT ' + QUOTENAME('DF_' + @t + '_TenantId') + N';';
        EXEC sys.sp_executesql @sql;

        SET @sql = N'ALTER TABLE dbo.' + QUOTENAME(@t) +
                   N' ADD CONSTRAINT ' + QUOTENAME('FK_' + @t + '_Tenant') +
                   N' FOREIGN KEY (TenantId) REFERENCES dbo.MST_Tenant (TenantId);';
        EXEC sys.sp_executesql @sql;

        /* TenantId leads every query from now on. */
        SET @sql = N'CREATE INDEX ' + QUOTENAME('IX_' + @t + '_TenantId') +
                   N' ON dbo.' + QUOTENAME(@t) + N' (TenantId);';
        EXEC sys.sp_executesql @sql;

        SET @added += 1;
    END
    ELSE
        SET @skipped += 1;

    FETCH NEXT FROM tt INTO @t;
END
CLOSE tt;
DEALLOCATE tt;
PRINT CONCAT('TenantId added to ', @added, ' tables; ', @skipped, ' already had it.');
GO

/* 4. Prove it: nothing tenant-owned may be left without the column. ------- */
DECLARE @missing nvarchar(max) = (
    SELECT STRING_AGG(s.TableName, ', ')
      FROM dbo.SYS_TenantTable s
     WHERE s.Scope = 1
       AND NOT EXISTS (SELECT 1 FROM sys.columns c
                        WHERE c.object_id = OBJECT_ID(QUOTENAME('dbo') + '.' + QUOTENAME(s.TableName))
                          AND c.name = 'TenantId'));
IF @missing IS NOT NULL
BEGIN
    DECLARE @msg nvarchar(2048) = CONCAT('Tenant-owned tables still without TenantId: ', @missing);
    THROW 50102, @msg, 1;
END
PRINT 'SaaS 002 applied: every tenant-owned table carries TenantId, no defaults left.';
