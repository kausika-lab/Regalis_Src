using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Regalis.Application.Tenancy;
using Regalis.Domain.Common;

namespace Regalis.Infrastructure.Tenancy;

/// <summary>
/// Stamps TenantId on every new row, and refuses to write into a tenant that
/// is not the current one.
/// </summary>
/// <remarks>
/// Registered BEFORE AuditSaveChangesInterceptor, so that the audit row it
/// writes already carries the tenant.
///
/// The refusal matters as much as the stamping. A query filter stops a tenant
/// READING another's rows; without a check here, a service that loads an entity
/// in a platform context and saves it under a tenant context would move data
/// between tenants, and nothing in the read path would notice. The database's
/// block predicate catches it too, but an exception thrown here names the
/// entity and the two tenants, which a SQL error does not.
/// </remarks>
public sealed class TenantSaveChangesInterceptor : SaveChangesInterceptor
{
    private readonly ITenantContext _tenant;

    public TenantSaveChangesInterceptor(ITenantContext tenant) => _tenant = tenant;

    public override InterceptionResult<int> SavingChanges(
        DbContextEventData eventData, InterceptionResult<int> result)
    {
        Apply(eventData.Context);
        return base.SavingChanges(eventData, result);
    }

    public override ValueTask<InterceptionResult<int>> SavingChangesAsync(
        DbContextEventData eventData, InterceptionResult<int> result, CancellationToken cancellationToken = default)
    {
        Apply(eventData.Context);
        return base.SavingChangesAsync(eventData, result, cancellationToken);
    }

    private void Apply(DbContext? context)
    {
        if (context is null) return;

        // A platform user genuinely does write across tenants - provisioning,
        // suspending, correcting. Those paths set the tenant on the entity
        // themselves and are audited; we do not second-guess them here.
        if (_tenant.IsPlatformAccess) return;

        foreach (var entry in context.ChangeTracker.Entries<ITenantOwned>())
        {
            switch (entry.State)
            {
                case EntityState.Added:
                    var id = _tenant.RequireTenantId();
                    if (entry.Entity.TenantId == 0)
                    {
                        entry.Entity.TenantId = id;
                    }
                    else if (entry.Entity.TenantId != id)
                    {
                        throw new InvalidOperationException(
                            $"Refusing to insert {entry.Entity.GetType().Name} for tenant " +
                            $"{entry.Entity.TenantId} while acting for tenant {id}.");
                    }
                    break;

                case EntityState.Modified:
                case EntityState.Deleted:
                    var current = _tenant.RequireTenantId();
                    // The ORIGINAL value, not the current one: comparing the
                    // current value would be satisfied by the very assignment
                    // that moves the row.
                    var original = entry.OriginalValues.GetValue<int>(nameof(ITenantOwned.TenantId));
                    if (original != current)
                    {
                        throw new InvalidOperationException(
                            $"Refusing to modify {entry.Entity.GetType().Name} belonging to tenant " +
                            $"{original} while acting for tenant {current}.");
                    }
                    if (entry.State == EntityState.Modified &&
                        entry.Property(nameof(ITenantOwned.TenantId)).IsModified)
                    {
                        throw new InvalidOperationException(
                            $"Refusing to move {entry.Entity.GetType().Name} between tenants.");
                    }
                    break;
            }
        }
    }
}
