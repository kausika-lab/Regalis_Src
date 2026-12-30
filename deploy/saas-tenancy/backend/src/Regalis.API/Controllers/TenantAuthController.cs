using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.Application.Tenancy;
using Regalis.Application.Identity;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// Signing in to a tenant. The workspace is decided by the address, never by
/// the form.
/// </summary>
/// <remarks>
/// The existing <c>AuthController</c> is unchanged except that the tokens it
/// mints now carry <c>tid</c>. This controller adds only what multi-tenancy
/// needs: the page's own question, "whose sign-in am I looking at?".
/// </remarks>
[ApiController]
[Route("api/tenant")]
public sealed class TenantAuthController : ControllerBase
{
    private readonly ITenantContext _tenant;
    private readonly ITenantRouteReader _routes;
    private readonly IAuthService _auth;

    public TenantAuthController(ITenantContext tenant, ITenantRouteReader routes, IAuthService auth)
    {
        _tenant = tenant;
        _routes = routes;
        _auth = auth;
    }

    /// <summary>
    /// What the sign-in page needs to render: the workspace's name and logo.
    /// </summary>
    /// <remarks>
    /// Anonymous by necessity - it runs before anyone signs in. It answers for
    /// THIS host only and takes no identifier, so it cannot be used to walk the
    /// tenant list. An unknown host gets 404 with the same body every time;
    /// telling the caller the difference between "no such workspace" and
    /// "suspended workspace" would enumerate customers.
    /// </remarks>
    [HttpGet("context")]
    [AllowAnonymous]
    public async Task<IActionResult> Context(CancellationToken ct)
    {
        if (_tenant.TenantId is not int id)
            return NotFound(ApiResponse.Fail(new ApiError("TENANT_UNKNOWN", "Workspace not found.")));

        var route = await _routes.ByTenantIdAsync(id, ct);
        if (route is null)
            return NotFound(ApiResponse.Fail(new ApiError("TENANT_UNKNOWN", "Workspace not found.")));

        return Ok(ApiResponse.Ok(new
        {
            route.DisplayName,
            route.LogoPath,
            route.Subdomain
        }));
    }

    /// <summary>
    /// Email and password, within the tenant the host named.
    /// </summary>
    /// <remarks>
    /// The request carries no tenant field and the service takes the tenant
    /// from <see cref="ITenantContext"/>. A tenant id in the body would be a
    /// way to try one password against every operator on the platform.
    ///
    /// Row-level security is already in force on this connection, so the
    /// lookup physically cannot find a user from another tenant - the
    /// "unknown email" answer below is the database's, not a check we
    /// remembered to write.
    /// </remarks>
    [HttpPost("auth/login")]
    [AllowAnonymous]
    [EnableRateLimiting("auth")]
    public async Task<IActionResult> Login([FromBody] TenantLoginRequest request, CancellationToken ct)
    {
        if (_tenant.TenantId is not int tenantId)
            return NotFound(ApiResponse.Fail(new ApiError("TENANT_UNKNOWN", "Workspace not found.")));

        var result = await _auth.LoginAsync(new LoginRequest(request.Email, request.Password, request.Portal), ct);

        // The access token now carries tid. Everything downstream - the session
        // context, the query filters, the middleware's host check - reads it
        // from there and from nowhere else.
        return result.Succeeded
            ? Ok(ApiResponse.Ok(result.Value))
            : Unauthorized(ApiResponse.Fail(result.Error!));
    }
}

public sealed record TenantLoginRequest(string Email, string Password, string Portal);
