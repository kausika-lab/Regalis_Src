using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.RateLimiting;
using Regalis.Application.Abstractions;
using Regalis.Application.Platform;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// Self-service sign-up: a new workspace operator, created from the public
/// form at /tenant/signup.
/// </summary>
/// <remarks>
/// <para>
/// ANONYMOUS AND RATE LIMITED, necessarily. It runs before any tenant exists,
/// so it is also the one public endpoint that can create rows at will - which
/// is why it is throttled, why the subdomain is validated against a reserved
/// list before it reaches SQL, and why provisioning happens inside one
/// transaction in <c>Platform.usp_ProvisionTenant</c>.
/// </para>
/// <para>
/// THE PASSWORD. The form collects one, and this is the only place it exists
/// in plain form: it arrives, <see cref="IPasswordHasher"/> turns it into
/// "v1.&lt;iterations&gt;.&lt;salt&gt;.&lt;key&gt;", and the hash is what
/// travels on. The procedure refuses a value that is not in that shape, so a
/// future caller that forgets to hash gets an error rather than a plain-text
/// password in the users table. Nothing is echoed back - not in the response,
/// not in the audit line, not in a log.
/// </para>
/// <para>
/// WHY A PASSWORD HERE IS NOT A DEFAULT CREDENTIAL. The person filling this
/// form is the first administrator. They choose their own password, exactly as
/// they would when accepting an invitation, one step earlier. No password is
/// invented, none is mailed, and an admin created FOR somebody - by platform
/// staff, or by their own admin later - still gets an account with no password
/// and a single-use invitation, because nobody may choose another person's
/// password. <see cref="PlatformController.Provision"/> is that path and
/// passes no hash at all.
/// </para>
/// </remarks>
[ApiController]
[Route("api/tenant")]
[AllowAnonymous]
public sealed class TenantSignupController : ControllerBase
{
    private readonly IPlatformService _platform;
    private readonly IPasswordHasher _hasher;

    public TenantSignupController(IPlatformService platform, IPasswordHasher hasher)
    {
        _platform = platform;
        _hasher = hasher;
    }

    /// <summary>Is this subdomain free?</summary>
    /// <remarks>
    /// It answers about ONE name the caller has already typed, and never lists
    /// what is taken, because that list is a customer list. The same
    /// validation runs again inside <see cref="SignUp"/>: this one is a
    /// courtesy to the form, not a gate.
    /// </remarks>
    [HttpGet("subdomain")]
    [EnableRateLimiting("public")]
    public async Task<IActionResult> Subdomain([FromQuery] string name, CancellationToken ct)
    {
        var problem = SubdomainRules.Problem(name);
        if (problem is not null)
            return Ok(ApiResponse.Ok(new SubdomainAnswer(false, problem)));

        var taken = await _platform.SubdomainTakenAsync(name, ct);
        return Ok(ApiResponse.Ok(new SubdomainAnswer(!taken, taken ? "That address is taken." : null)));
    }

    /// <summary>Create a workspace.</summary>
    [HttpPost("signup")]
    [EnableRateLimiting("signup")]
    public async Task<IActionResult> SignUp([FromBody] TenantSignupRequest request, CancellationToken ct)
    {
        var problem = SubdomainRules.Problem(request.Subdomain);
        if (problem is not null)
            return BadRequest(ApiResponse.Fail(new ApiError("BAD_SUBDOMAIN", problem, nameof(request.Subdomain))));

        if (!string.Equals(request.Password, request.ConfirmPassword, StringComparison.Ordinal))
            return BadRequest(ApiResponse.Fail(new ApiError(
                "PASSWORD_MISMATCH", "Those two passwords do not match.", nameof(request.ConfirmPassword))));

        // The same rule the rest of the product enforces, applied here because
        // the browser's copy of it can be skipped.
        var weak = PasswordRules.Problem(request.Password);
        if (weak is not null)
            return BadRequest(ApiResponse.Fail(new ApiError("WEAK_PASSWORD", weak, nameof(request.Password))));

        var provision = new ProvisionTenantRequest(
            TenantCode: request.Subdomain.ToUpperInvariant(),
            LegalName: string.IsNullOrWhiteSpace(request.LegalName) ? request.CompanyName : request.LegalName,
            DisplayName: request.CompanyName,
            Subdomain: request.Subdomain.ToLowerInvariant(),
            BillingEmail: request.BillingEmail ?? request.AdminEmail,
            PlanCode: request.PlanCode,
            AdminFullName: request.AdminName,
            AdminEmail: request.AdminEmail,
            AdminMobile: request.AdminMobile,
            LocationName: request.LocationName);

        // The hash, never the password. It is computed here and the plain
        // value is not passed on, stored, or logged.
        var result = await _platform.ProvisionTenantAsync(
            provision, adminPasswordHash: _hasher.Hash(request.Password), ct);

        if (!result.Succeeded) return BadRequest(ApiResponse.Fail(result.Error!));

        // The package decides which screens the new tenant's roles can reach.
        await _platform.ApplyPlanToTenantAsync(result.Value.TenantId, ct);

        return StatusCode(StatusCodes.Status201Created, ApiResponse.Ok(new TenantSignupResponse(
            TenantId: result.Value.TenantId,
            Subdomain: provision.Subdomain,
            SignInUrl: _platform.SignInUrlFor(provision.Subdomain),
            AdminEmail: request.AdminEmail,
            Next: "Sign in at that address with the email and password you just chose.")));
    }
}

public sealed record TenantSignupRequest(
    string CompanyName, string? LegalName, string Subdomain,
    string AdminName, string AdminEmail, string AdminMobile,
    string? LocationName, string PlanCode, string? BillingEmail,
    string Password, string ConfirmPassword);

public sealed record TenantSignupResponse(
    int TenantId, string Subdomain, string SignInUrl, string AdminEmail, string Next);

public sealed record SubdomainAnswer(bool Available, string? Reason);

/// <summary>
/// What a workspace address may be. Reserved labels matter most: "www" or
/// "api" sitting in front of the real site is a phishing surface, and
/// "billing" or "login" in front of it is worse.
/// </summary>
public static class SubdomainRules
{
    private static readonly HashSet<string> Reserved = new(StringComparer.OrdinalIgnoreCase)
    {
        "www", "api", "admin", "app", "platform", "mail", "ftp", "static", "assets",
        "cdn", "status", "help", "support", "billing", "login", "signup", "regalis",
    };

    public static string? Problem(string? name)
    {
        if (string.IsNullOrWhiteSpace(name)) return "Choose a web address.";
        var value = name.Trim().ToLowerInvariant();
        if (!System.Text.RegularExpressions.Regex.IsMatch(value, "^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$"))
            return "Use 3 to 32 letters, numbers or hyphens, starting and ending with a letter or number.";
        if (value.Contains("--", StringComparison.Ordinal)) return "Two hyphens in a row are not allowed.";
        if (Reserved.Contains(value)) return "That address is reserved.";
        return null;
    }
}

/// <summary>
/// The product's password rule in one place. If the existing implementation
/// already has one, delete this and call that - two copies will drift, and the
/// copy that drifts is the one that gets weaker.
/// </summary>
public static class PasswordRules
{
    public static string? Problem(string? password)
    {
        if (password is null || password.Length < 8) return "Use at least 8 characters.";
        if (!password.Any(char.IsLower)) return "Include a lower-case letter.";
        if (!password.Any(char.IsUpper)) return "Include a capital letter.";
        if (!password.Any(char.IsDigit)) return "Include a digit.";
        if (password.All(char.IsLetterOrDigit)) return "Include a symbol.";
        return null;
    }
}
