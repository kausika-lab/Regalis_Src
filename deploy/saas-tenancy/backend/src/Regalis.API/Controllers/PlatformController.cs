using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.Application.Platform;
using Regalis.Application.Tenancy;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// The platform console: Regalis running the product, not a tenant using it.
/// </summary>
/// <remarks>
/// Everything here is behind the "Platform" authorization policy, which is a
/// SEPARATE authentication scheme from the tenant one. That separation is the
/// point: a tenant's token, however many roles it carries, can never satisfy
/// this policy, because it was issued by a different scheme against a
/// different table. No role on a tenant account is one assignment away from
/// seeing every tenant.
///
/// <see cref="ITenantContext.IsPlatformAccess"/> lifts the database filter for
/// these requests, so every one of them that touches tenant data is written to
/// TRN_PlatformAuditLog by <c>IPlatformAuditWriter</c>.
/// </remarks>
[ApiController]
[Route("api/platform")]
[Authorize(Policy = "Platform", AuthenticationSchemes = PlatformAuth.Scheme)]
public sealed class PlatformController : ControllerBase
{
    private readonly IPlatformService _platform;
    private readonly IPlatformAuditWriter _audit;

    public PlatformController(IPlatformService platform, IPlatformAuditWriter audit)
    {
        _platform = platform;
        _audit = audit;
    }

    /// <summary>Sign in as Regalis staff.</summary>
    /// <remarks>
    /// Anonymous, like any sign-in, but with two rules the tenant login does
    /// not have: multi-factor is required rather than offered, and a failure
    /// is written to TRN_PlatformLoginHistory whether or not the account
    /// exists. These accounts can reach every tenant's data; they are worth
    /// more to an attacker than any single tenant's admin.
    /// </remarks>
    [HttpPost("auth/login")]
    [AllowAnonymous]
    [EnableRateLimiting("auth")]
    public async Task<IActionResult> Login([FromBody] PlatformLoginRequest request, CancellationToken ct)
    {
        var result = await _platform.LoginAsync(request, HttpContext.Connection.RemoteIpAddress?.ToString(), ct);
        return result.Succeeded
            ? Ok(ApiResponse.Ok(result.Value))
            : Unauthorized(ApiResponse.Fail(result.Error!));
    }

    [HttpGet("tenants")]
    [PlatformRole(PlatformRole.ReadOnly)]
    public async Task<IActionResult> List([FromQuery] PagedRequest paging, CancellationToken ct)
        => Ok(ApiResponse.Ok(await _platform.ListTenantsAsync(paging, ct)));

    /// <summary>Provision an operator. Owner only.</summary>
    /// <remarks>
    /// Calls <c>Platform.usp_ProvisionTenant</c> rather than doing the work in
    /// C#. The copying of roles, permissions, menus, settings and number
    /// sequences has to be one transaction with the tenant row, and a half
    /// provisioned tenant is worse than none.
    ///
    /// The admin account it creates has NO password. An invitation goes out
    /// instead; nothing here ever sets a default one.
    /// </remarks>
    [HttpPost("tenants")]
    [PlatformRole(PlatformRole.Owner)]
    public async Task<IActionResult> Provision([FromBody] ProvisionTenantRequest request, CancellationToken ct)
    {
        var result = await _platform.ProvisionTenantAsync(request, ct);
        if (!result.Succeeded) return BadRequest(ApiResponse.Fail(result.Error!));

        await _audit.WriteAsync("TENANT.PROVISIONED", tenantId: result.Value.TenantId,
            detail: $"subdomain={request.Subdomain}; plan={request.PlanCode}", ct);

        return CreatedAtAction(nameof(List), new { }, ApiResponse.Ok(result.Value));
    }

    /// <summary>
    /// Stop a tenant signing in, without deleting anything.
    /// </summary>
    /// <remarks>
    /// Suspension is reversible and keeps every row. It is what a failed
    /// payment causes, and the tenant comes back whole the moment billing is
    /// fixed. Deletion is a separate, slower, Owner-only path with an export
    /// first - a billing failure must never be able to destroy a customer's
    /// data.
    ///
    /// It also revokes the tenant's refresh tokens and their physical access
    /// credentials, so "suspended" is true at the door as well as on screen.
    /// </remarks>
    [HttpPost("tenants/{tenantId:int}/suspend")]
    [PlatformRole(PlatformRole.Owner)]
    public async Task<IActionResult> Suspend(int tenantId, [FromBody] SuspendTenantRequest request, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(request.Reason))
            return BadRequest(ApiResponse.Fail(new ApiError("REASON_REQUIRED", "A reason is required.")));

        await _platform.SuspendTenantAsync(tenantId, request.Reason, ct);
        await _audit.WriteAsync("TENANT.SUSPENDED", tenantId, request.Reason, ct);
        return NoContent();
    }

    [HttpPost("tenants/{tenantId:int}/resume")]
    [PlatformRole(PlatformRole.Owner)]
    public async Task<IActionResult> Resume(int tenantId, CancellationToken ct)
    {
        await _platform.ResumeTenantAsync(tenantId, ct);
        await _audit.WriteAsync("TENANT.RESUMED", tenantId, null, ct);
        return NoContent();
    }

    /// <summary>
    /// Enter a tenant to help them - time boxed, reasoned, logged and visible.
    /// </summary>
    /// <remarks>
    /// Four properties make this support rather than a back door:
    ///
    ///   * it expires - the token is minted for minutes, not for a session;
    ///   * it requires a written reason, and a ticket reference where there is one;
    ///   * it writes TRN_TenantImpersonation and the platform audit log;
    ///   * the tenant's own staff see a banner naming who is in their account.
    ///
    /// Support asks for this in week one of every SaaS product. Built without
    /// those four it is the thing that ends up in the breach report.
    /// </remarks>
    [HttpPost("tenants/{tenantId:int}/impersonate")]
    [PlatformRole(PlatformRole.Support)]
    public async Task<IActionResult> Impersonate(int tenantId, [FromBody] ImpersonateRequest request, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(request.Reason))
            return BadRequest(ApiResponse.Fail(new ApiError("REASON_REQUIRED", "A reason is required.")));

        var minutes = Math.Clamp(request.Minutes ?? 30, 5, 120);
        var result = await _platform.BeginImpersonationAsync(tenantId, request.Reason, request.TicketReference, minutes, ct);
        if (!result.Succeeded) return BadRequest(ApiResponse.Fail(result.Error!));

        await _audit.WriteAsync("TENANT.IMPERSONATION_STARTED", tenantId,
            $"minutes={minutes}; reason={request.Reason}; ticket={request.TicketReference}", ct);

        return Ok(ApiResponse.Ok(result.Value));
    }

    [HttpGet("tenants/{tenantId:int}/usage")]
    [PlatformRole(PlatformRole.ReadOnly)]
    public async Task<IActionResult> Usage(int tenantId, [FromQuery] DateOnly? from, [FromQuery] DateOnly? to, CancellationToken ct)
        => Ok(ApiResponse.Ok(await _platform.UsageAsync(tenantId, from, to, ct)));
}

public sealed record PlatformLoginRequest(string Email, string Password, string? MfaCode);
public sealed record ProvisionTenantRequest(
    string TenantCode, string LegalName, string DisplayName, string Subdomain,
    string BillingEmail, string PlanCode,
    string AdminFullName, string AdminEmail, string AdminMobile, string? LocationName);
public sealed record SuspendTenantRequest(string Reason);
public sealed record ImpersonateRequest(string Reason, string? TicketReference, int? Minutes);
