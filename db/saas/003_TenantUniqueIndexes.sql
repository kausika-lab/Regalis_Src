/* ---------------------------------------------------------------------------
   SaaS 003 - make uniqueness mean "unique within one tenant".

   Every unique index on a tenant-owned table is rebuilt with TenantId as its
   leading column. Without this the second tenant to issue invoice INV-0001,
   to name a desk MEETING-1, or to register info@acme.com simply cannot - the
   insert fails against another operator's row, and the error message is itself
   a disclosure that the other operator exists.

   The script preserves each index exactly - key order, ASC/DESC, included
   columns, filter - and only prepends TenantId.

   FOUR INDEXES STAY GLOBALLY UNIQUE, on purpose:

     UX_RefreshToken_Hash        a 256-bit random token. Global uniqueness is a
     UX_AccessToken_Value        security property: two tenants must never be
     UX_ReportExportJob_Token    able to hold the same credential, and scoping
                                 these by tenant would permit exactly that.
     UX_Payment_GatewayPaymentId the gateway's own identifier. One payment at
                                 Razorpay or Stripe belongs to one tenant; two
                                 tenants claiming it is a reconciliation fault
                                 we want the database to refuse.

   Idempotent - an index that already leads with TenantId is left alone.
     sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 003_TenantUniqueIndexes.sql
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

DECLARE @keepGlobal TABLE (IndexName sysname PRIMARY KEY);
INSERT @keepGlobal (IndexName) VALUES
    (N'UX_RefreshToken_Hash'), (N'UX_AccessToken_Value'),
    (N'UX_ReportExportJob_Token'), (N'UX_Payment_GatewayPaymentId');

DECLARE @work TABLE (
    TableName sysname, IndexName sysname, IsConstraint bit,
    KeyCols nvarchar(max), InclCols nvarchar(max), FilterDef nvarchar(max));

INSERT @work (TableName, IndexName, IsConstraint, KeyCols, InclCols, FilterDef)
SELECT t.name, i.name, i.is_unique_constraint,
       STUFF((SELECT ', ' + QUOTENAME(c.name) + CASE WHEN ic.is_descending_key = 1 THEN ' DESC' ELSE '' END
                FROM sys.index_columns ic
                JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
               WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 0
               ORDER BY ic.key_ordinal
                 FOR XML PATH(''), TYPE).value('.', 'nvarchar(max)'), 1, 2, ''),
       STUFF((SELECT ', ' + QUOTENAME(c.name)
                FROM sys.index_columns ic
                JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
               WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 1
               ORDER BY ic.index_column_id
                 FOR XML PATH(''), TYPE).value('.', 'nvarchar(max)'), 1, 2, ''),
       i.filter_definition
  FROM sys.indexes i
  JOIN sys.tables  t ON t.object_id = i.object_id
  JOIN dbo.SYS_TenantTable s ON s.TableName = t.name AND s.Scope = 1
 WHERE i.is_unique = 1
   AND i.is_primary_key = 0
   AND i.name NOT IN (SELECT IndexName FROM @keepGlobal)
   /* already tenant-scoped - leading key is TenantId */
   AND NOT EXISTS (SELECT 1 FROM sys.index_columns ic
                     JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
                    WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id
                      AND ic.is_included_column = 0 AND ic.key_ordinal = 1 AND c.name = 'TenantId');

DECLARE @tbl sysname, @idx sysname, @isCon bit, @keys nvarchar(max), @incl nvarchar(max), @filt nvarchar(max);
DECLARE @sql nvarchar(max), @done int = 0, @failed int = 0, @problems nvarchar(max) = N'';

DECLARE ix CURSOR LOCAL FAST_FORWARD FOR
    SELECT TableName, IndexName, IsConstraint, KeyCols, InclCols, FilterDef FROM @work ORDER BY TableName, IndexName;
OPEN ix;
FETCH NEXT FROM ix INTO @tbl, @idx, @isCon, @keys, @incl, @filt;
WHILE @@FETCH_STATUS = 0
BEGIN
    BEGIN TRY
        BEGIN TRANSACTION;

        IF @isCon = 1
            SET @sql = N'ALTER TABLE dbo.' + QUOTENAME(@tbl) + N' DROP CONSTRAINT ' + QUOTENAME(@idx) + N';';
        ELSE
            SET @sql = N'DROP INDEX ' + QUOTENAME(@idx) + N' ON dbo.' + QUOTENAME(@tbl) + N';';
        EXEC sys.sp_executesql @sql;

        /* Rebuilt as an index, never as a constraint: a UNIQUE constraint
           cannot carry a filter, and several of these are filtered. */
        SET @sql = N'CREATE UNIQUE INDEX ' + QUOTENAME(@idx) + N' ON dbo.' + QUOTENAME(@tbl) +
                   N' ([TenantId], ' + @keys + N')' +
                   CASE WHEN @incl IS NOT NULL THEN N' INCLUDE (' + @incl + N')' ELSE N'' END +
                   CASE WHEN @filt IS NOT NULL THEN N' WHERE ' + @filt ELSE N'' END + N';';
        EXEC sys.sp_executesql @sql;

        COMMIT;
        SET @done += 1;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK;
        SET @failed += 1;
        SET @problems = @problems + @tbl + N'.' + @idx + N': ' + ERROR_MESSAGE() + NCHAR(13) + NCHAR(10);
    END CATCH

    FETCH NEXT FROM ix INTO @tbl, @idx, @isCon, @keys, @incl, @filt;
END
CLOSE ix;
DEALLOCATE ix;

PRINT CONCAT('Unique indexes rescoped to the tenant: ', @done, '; failed: ', @failed, '.');
IF @failed > 0
BEGIN
    PRINT @problems;
    THROW 50103, 'Some unique indexes could not be rescoped - see the list above.', 1;
END
GO

/* Prove it: no unique index on a tenant-owned table may be tenant-blind,
   except the four that are global on purpose. */
DECLARE @blind nvarchar(max) = (
    SELECT STRING_AGG(t.name + '.' + i.name, ', ')
      FROM sys.indexes i
      JOIN sys.tables  t ON t.object_id = i.object_id
      JOIN dbo.SYS_TenantTable s ON s.TableName = t.name AND s.Scope = 1
     WHERE i.is_unique = 1 AND i.is_primary_key = 0
       AND i.name NOT IN (N'UX_RefreshToken_Hash', N'UX_AccessToken_Value',
                          N'UX_ReportExportJob_Token', N'UX_Payment_GatewayPaymentId')
       AND NOT EXISTS (SELECT 1 FROM sys.index_columns ic
                         JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
                        WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id
                          AND ic.is_included_column = 0 AND ic.key_ordinal = 1 AND c.name = 'TenantId'));
IF @blind IS NOT NULL
BEGIN
    DECLARE @m nvarchar(2048) = CONCAT('Unique indexes still tenant-blind: ', @blind);
    THROW 50104, @m, 1;
END
PRINT 'SaaS 003 applied: uniqueness is now per tenant.';
