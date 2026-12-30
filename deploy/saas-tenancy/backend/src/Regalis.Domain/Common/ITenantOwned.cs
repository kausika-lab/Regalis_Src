namespace Regalis.Domain.Common;

/// <summary>
/// Marks an entity whose rows belong to exactly one tenant.
/// </summary>
/// <remarks>
/// This interface is the whole scheme in one line. Implement it and the entity
/// gets, automatically and without anyone remembering to ask:
///
///   * a global query filter on TenantId  (TenantModelBuilderExtensions)
///   * TenantId stamped on insert         (TenantSaveChangesInterceptor)
///   * a refusal to write or modify a row belonging to another tenant (same)
///
/// Forgetting to implement it is the one mistake that matters, so
/// <c>TenantModelBuilderExtensions.AssertEveryTenantTableIsFiltered</c> fails
/// at start-up if any mapped entity has a TenantId column without the
/// interface. The database's row-level security would still refuse the query,
/// but it would refuse it as an empty result set at three in the morning
/// rather than as a build error.
/// </remarks>
public interface ITenantOwned
{
    int TenantId { get; set; }
}
