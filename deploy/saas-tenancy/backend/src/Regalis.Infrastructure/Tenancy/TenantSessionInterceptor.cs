using System.Data.Common;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Microsoft.Extensions.Logging;
using Regalis.Application.Tenancy;

namespace Regalis.Infrastructure.Tenancy;

/// <summary>
/// Tells SQL Server which tenant this connection is working for, so that
/// row-level security can do its job.
/// </summary>
/// <remarks>
/// This is the keystone of the whole arrangement. Everything else - the query
/// filters, the stamping interceptor - lives in our own code and can be
/// bypassed by a raw SQL query, a stored procedure, a reporting path or a bug.
/// The database's security policy cannot be, and this is the one line that
/// feeds it.
///
/// Why on connection open rather than once per request: EF Core opens and
/// closes connections around operations and takes them from a pool.
/// sp_reset_connection, which the pool issues on reuse, clears SESSION_CONTEXT
/// - so a connection handed to the next request arrives blank. Setting it on
/// every open is what makes that safe instead of merely likely.
///
/// If no tenant is resolved we deliberately set NOTHING. The predicate then
/// compares against NULL, matches no row, and the request sees an empty
/// database. A background job or a stray connection fails closed rather than
/// seeing everyone's data.
/// </remarks>
public sealed class TenantSessionInterceptor : DbConnectionInterceptor
{
    private readonly ITenantContext _tenant;
    private readonly ILogger<TenantSessionInterceptor> _log;

    public TenantSessionInterceptor(ITenantContext tenant, ILogger<TenantSessionInterceptor> log)
    {
        _tenant = tenant;
        _log = log;
    }

    public override void ConnectionOpened(DbConnection connection, ConnectionEndEventData eventData)
    {
        ApplyAsync(connection, CancellationToken.None).GetAwaiter().GetResult();
        base.ConnectionOpened(connection, eventData);
    }

    public override async Task ConnectionOpenedAsync(
        DbConnection connection, ConnectionEndEventData eventData, CancellationToken cancellationToken = default)
    {
        await ApplyAsync(connection, cancellationToken).ConfigureAwait(false);
        await base.ConnectionOpenedAsync(connection, eventData, cancellationToken).ConfigureAwait(false);
    }

    private async Task ApplyAsync(DbConnection connection, CancellationToken ct)
    {
        // Platform access lifts the filter. It is set only after a platform
        // user has authenticated, and PlatformAuditWriter records every use of
        // it against tenant data.
        if (_tenant.IsPlatformAccess)
        {
            await ExecAsync(connection, "EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;", null, ct)
                .ConfigureAwait(false);
            _log.LogInformation("Platform session context set for platform user {PlatformUserId}", _tenant.PlatformUserId);
            return;
        }

        if (_tenant.TenantId is not int id)
        {
            // Nothing set: the connection sees nothing. This is the intended
            // behaviour for anonymous endpoints and for any path that has not
            // resolved a tenant - not an error to be smoothed over.
            return;
        }

        await ExecAsync(connection, "EXEC sys.sp_set_session_context @key = N'TenantId', @value = @tenantId;", id, ct)
            .ConfigureAwait(false);
    }

    private static async Task ExecAsync(DbConnection connection, string sql, int? tenantId, CancellationToken ct)
    {
        await using var cmd = connection.CreateCommand();
        cmd.CommandText = sql;
        if (tenantId is int id)
        {
            var p = cmd.CreateParameter();
            p.ParameterName = "@tenantId";
            p.Value = id;
            cmd.Parameters.Add(p);
        }
        await cmd.ExecuteNonQueryAsync(ct).ConfigureAwait(false);
    }
}
