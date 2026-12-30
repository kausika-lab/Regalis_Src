namespace Regalis.Application.Tenancy;

/// <summary>
/// Who this request belongs to. Resolved once, at the edge, and never from
/// anything the caller can set.
/// </summary>
/// <remarks>
/// Scoped per request, beside the existing <c>ICurrentUser</c>.
///
/// The rule that keeps this honest: after authentication the tenant comes from
/// the access token's <c>tid</c> claim and from nowhere else. Never a header,
/// never a query string, never a body field. The one exception is the
/// unauthenticated edge - the sign-in page has to know whose members it is
/// looking at before anybody has a token - and that resolution reads the host
/// name only, through <see cref="TenantResolutionMiddleware"/>, and produces a
/// tenant that may be used for sign-in and for nothing else
/// (<see cref="IsAuthenticated"/> is false).
/// </remarks>
public interface ITenantContext
{
    /// <summary>The tenant this request acts within, or null before one is resolved.</summary>
    int? TenantId { get; }

    /// <summary>The tenant's subdomain, for logging and for building absolute links.</summary>
    string? Subdomain { get; }

    /// <summary>True once the tenant came from a validated access token rather than the host name.</summary>
    bool IsAuthenticated { get; }

    /// <summary>
    /// True when a platform user is acting across tenants. Lifts the database
    /// filter, so every use against tenant data is written to the platform
    /// audit log.
    /// </summary>
    bool IsPlatformAccess { get; }

    /// <summary>The platform user acting, when <see cref="IsPlatformAccess"/> is true.</summary>
    long? PlatformUserId { get; }

    /// <summary>
    /// The impersonation record this request is running under, if any. Present
    /// means a platform user is inside a tenant with a time-boxed grant, and the
    /// UI must say so plainly to the tenant's own staff.
    /// </summary>
    long? ImpersonationId { get; }

    /// <summary>
    /// The tenant, or an exception. Use this everywhere that genuinely cannot
    /// proceed without one, so the failure is a clear 500 at the top of the
    /// method rather than a query that quietly returns nothing.
    /// </summary>
    int RequireTenantId();
}
