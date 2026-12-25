using System.Security.Claims;
using Microsoft.Extensions.Caching.Memory;
using Regalis.Application.Tenancy;
using Regalis.Shared.Api;

namespace Regalis.API.Middleware;

/// <summary>
/// Decides, once per request and before anything else, which tenant this is -
/// and whether that tenant is allowed in at all.
/// </summary>
/// <remarks>
/// Runs after authentication and before authorization, so a validated token is
/// available but no endpoint has run.
///
/// Order of trust, highest first:
///
///   1. The access token's <c>tid</c> claim. Signed by us, so this wins.
///   2. The host name, for anonymous requests only (the sign-in page has to
///      render before anyone has a token).
///
/// There is deliberately no third source. A header or query parameter would be
/// the obvious convenience and is exactly how cross-tenant access gets shipped:
/// the existing <c>locationId</c>, which travels as a query parameter, is a
/// filter and was never a security boundary. Tenant is a boundary.
///
/// A token whose <c>tid</c> disagrees with the host is rejected rather than
/// resolved in either direction - that is somebody replaying one tenant's token
/// at another tenant's address.
/// </remarks>
public sealed class TenantResolutionMiddleware
{
    private readonly RequestDelegate _next;
    private readonly ILogger<TenantResolutionMiddleware> _log;

    public TenantResolutionMiddleware(RequestDelegate next, ILogger<TenantResolutionMiddleware> log)
    {
        _next = next;
        _log = log;
    }

    public async Task InvokeAsync(HttpContext ctx, IMutableTenantContext tenant, ITenantRouteReader routes, IMemoryCache cache)
    {
        // Platform endpoints are not a tenant's. They authorise on the platform
        // scheme and set their own context.
        if (ctx.Request.Path.StartsWithSegments("/api/platform", StringComparison.OrdinalIgnoreCase))
        {
            await _next(ctx);
            return;
        }

        var fromHost = await ResolveHostAsync(ctx, routes, cache);
        var fromToken = ReadTenantClaim(ctx.User);

        if (fromToken is int claimed)
        {
            if (fromHost is TenantRoute host && host.TenantId != claimed)
            {
                // A valid token for tenant A presented at tenant B's address.
                _log.LogWarning("Token for tenant {Claimed} presented at {Host} (tenant {HostTenant})",
                    claimed, ctx.Request.Host.Host, host.TenantId);
                await WriteProblem(ctx, StatusCodes.Status401Unauthorized, "TENANT_MISMATCH",
                    "This sign-in does not belong to this workspace.");
                return;
            }

            tenant.SetAuthenticated(claimed, fromHost?.Subdomain);
        }
        else if (fromHost is TenantRoute host)
        {
            // Anonymous: enough to render a sign-in page and to authenticate
            // against, and nothing more. IsAuthenticated stays false.
            tenant.SetAnonymous(host.TenantId, host.Subdomain);
        }

        // The subscription gate. A suspended tenant keeps its data - it is not
        // deleted, and it comes back the moment billing is fixed - but nobody
        // signs in and no endpoint answers.
        if (tenant.TenantId is int id)
        {
            var route = fromHost ?? await routes.ByTenantIdAsync(id, ctx.RequestAborted);
            if (route is { SignInAllowed: false })
            {
                await WriteProblem(ctx, StatusCodes.Status402PaymentRequired, "SUBSCRIPTION_INACTIVE",
                    "This workspace is not active. Please update your billing information.");
                return;
            }
        }

        await _next(ctx);
    }

    private static int? ReadTenantClaim(ClaimsPrincipal user)
    {
        if (user?.Identity?.IsAuthenticated != true) return null;
        var raw = user.FindFirst("tid")?.Value;
        return int.TryParse(raw, out var id) ? id : null;
    }

    private static async Task<TenantRoute?> ResolveHostAsync(HttpContext ctx, ITenantRouteReader routes, IMemoryCache cache)
    {
        var host = ctx.Request.Host.Host;
        var label = Subdomain(host);
        if (label is null) return null;

        // MST_TenantRoute is small and changes rarely. A short cache keeps a
        // database round trip off every request without letting a suspension
        // take more than a minute to bite.
        return await cache.GetOrCreateAsync($"tenant-route:{label}", entry =>
        {
            entry.AbsoluteExpirationRelativeToNow = TimeSpan.FromSeconds(60);
            return routes.BySubdomainAsync(label, ctx.RequestAborted);
        });
    }

    /// <summary>
    /// First label of the host, when there is one to take. "acme.regalis.app"
    /// gives "acme"; "regalis.app", "localhost" and an IP address give null.
    /// </summary>
    internal static string? Subdomain(string host)
    {
        if (string.IsNullOrWhiteSpace(host)) return null;
        if (System.Net.IPAddress.TryParse(host, out _)) return null;

        var parts = host.Split('.', StringSplitOptions.RemoveEmptyEntries);

        // "acme.localhost" is two labels but names a tenant. Browsers resolve
        // any *.localhost to the loopback address without a hosts-file entry,
        // which is what makes multi-tenancy testable on a developer machine -
        // and a developer who cannot reach a second tenant will test with one.
        var isLocal = parts.Length == 2 && parts[1].Equals("localhost", StringComparison.OrdinalIgnoreCase);
        if (parts.Length < 3 && !isLocal) return null;           // apex or bare host

        var first = parts[0].ToLowerInvariant();

        // Reserved labels never name a tenant, so a tenant can never be called
        // "www" or "api" and sit in front of the real one.
        return first is "www" or "api" or "admin" or "app" or "platform" ? null : first;
    }

    private static async Task WriteProblem(HttpContext ctx, int status, string code, string message)
    {
        ctx.Response.StatusCode = status;
        ctx.Response.ContentType = "application/json";
        await ctx.Response.WriteAsJsonAsync(ApiResponse.Fail(new ApiError(code, message)));
    }
}

public sealed record TenantRoute(int TenantId, string Subdomain, string DisplayName, string? LogoPath, bool SignInAllowed);

public interface ITenantRouteReader
{
    Task<TenantRoute?> BySubdomainAsync(string subdomain, CancellationToken ct);
    Task<TenantRoute?> ByTenantIdAsync(int tenantId, CancellationToken ct);
}

/// <summary>The write side of ITenantContext, visible only to the middleware.</summary>
public interface IMutableTenantContext : ITenantContext
{
    void SetAnonymous(int tenantId, string? subdomain);
    void SetAuthenticated(int tenantId, string? subdomain);
    void SetPlatform(long platformUserId, int? actingWithinTenantId, long? impersonationId);
}
