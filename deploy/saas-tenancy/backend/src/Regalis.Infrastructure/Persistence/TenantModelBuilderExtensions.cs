using System.Linq.Expressions;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Tenancy;
using Regalis.Domain.Common;

namespace Regalis.Infrastructure.Persistence;

/// <summary>
/// Applies the tenant filter to every <see cref="ITenantOwned"/> entity, and
/// refuses to start if one was missed.
/// </summary>
/// <remarks>
/// Called from <c>RegalisDbContext.OnModelCreating</c>, AFTER the existing
/// soft-delete filter has been applied - the two are combined rather than one
/// replacing the other. EF Core allows a single filter per entity type, so
/// they must be composed in one expression; applying them separately silently
/// drops the first, which is exactly the kind of quiet failure this scheme
/// cannot afford.
/// </remarks>
public static class TenantModelBuilderExtensions
{
    public static void ApplyTenantFilters(this ModelBuilder modelBuilder, Func<ITenantContext> tenant)
    {
        foreach (var entityType in modelBuilder.Model.GetEntityTypes())
        {
            if (!typeof(ITenantOwned).IsAssignableFrom(entityType.ClrType)) continue;
            if (entityType.BaseType is not null) continue;   // owned/derived types inherit the root's filter

            var parameter = Expression.Parameter(entityType.ClrType, "e");
            var tenantProperty = Expression.Property(parameter, nameof(ITenantOwned.TenantId));

            // e.TenantId == tenant().TenantId  — evaluated per query, not captured
            // once at model build, because the model is built once per
            // application and the tenant changes per request.
            var contextCall = Expression.Invoke(Expression.Constant(tenant));
            var currentTenant = Expression.Property(contextCall, nameof(ITenantContext.TenantId));
            var currentValue = Expression.Property(currentTenant, "Value");
            var hasValue = Expression.Property(currentTenant, "HasValue");

            var isPlatform = Expression.Property(contextCall, nameof(ITenantContext.IsPlatformAccess));

            // (platform) || (we have a tenant && the row matches it)
            Expression body = Expression.OrElse(
                isPlatform,
                Expression.AndAlso(hasValue, Expression.Equal(tenantProperty, currentValue)));

            var existing = entityType.GetQueryFilter();
            if (existing is not null)
            {
                var replaced = ReplaceParameter(existing.Body, existing.Parameters[0], parameter);
                body = Expression.AndAlso(replaced, body);
            }

            modelBuilder.Entity(entityType.ClrType).HasQueryFilter(Expression.Lambda(body, parameter));
        }
    }

    /// <summary>
    /// Start-up guard: a mapped entity whose table has TenantId but whose class
    /// does not implement ITenantOwned would be read unfiltered by the
    /// application. Row-level security would still refuse it, but as an empty
    /// result at runtime. Here it is a start-up failure with a name attached.
    /// </summary>
    public static void AssertEveryTenantTableIsFiltered(this ModelBuilder modelBuilder)
    {
        var missed = modelBuilder.Model.GetEntityTypes()
            .Where(t => t.BaseType is null)
            .Where(t => !typeof(ITenantOwned).IsAssignableFrom(t.ClrType))
            .Where(t => t.GetProperties().Any(p => p.Name == nameof(ITenantOwned.TenantId)))
            .Select(t => t.ClrType.Name)
            .ToList();

        if (missed.Count > 0)
        {
            throw new InvalidOperationException(
                "These entities have a TenantId but do not implement ITenantOwned, so they would be " +
                "queried without a tenant filter: " + string.Join(", ", missed));
        }
    }

    private static Expression ReplaceParameter(Expression body, ParameterExpression from, ParameterExpression to)
        => new ParameterReplacer(from, to).Visit(body)!;

    private sealed class ParameterReplacer(ParameterExpression from, ParameterExpression to) : ExpressionVisitor
    {
        protected override Expression VisitParameter(ParameterExpression node)
            => node == from ? to : base.VisitParameter(node);
    }
}
