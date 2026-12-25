using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Tenancy;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared.Api;
using System.Data;
using System.Data.Common;
using System.Text.Json;

namespace Regalis.API.Controllers;

/// <summary>
/// The figures a tenant admin sees when they sign in: members, occupancy,
/// revenue, what is owed, and how much of their package they are using.
/// </summary>
/// <remarks>
/// <para>
/// IT TAKES NO TENANT PARAMETER, and there is nowhere to put one. The tenant
/// comes from <see cref="ITenantContext"/>, which the middleware filled from
/// the access token's <c>tid</c> claim; the same value is in SESSION_CONTEXT,
/// which is what row-level security filters on. So the route cannot be aimed
/// at somebody else's workspace by editing a URL, and an endpoint that cannot
/// be aimed is an endpoint that cannot leak.
/// </para>
/// <para>
/// The work is <c>dbo.usp_TenantDashboard</c> (db\saas\007) rather than a
/// dozen LINQ queries, for two reasons. One round trip instead of fourteen,
/// and - the one that matters - the procedure contains no <c>WHERE TenantId</c>
/// at all. Every count in it is an ordinary query that RLS has already
/// narrowed, so there is no filter in it for anyone to forget.
/// </para>
/// <para>
/// THE CONNECTION MUST COME FROM THE DbContext. <c>TenantSessionInterceptor</c>
/// sets the session context when EF opens a connection; a connection opened by
/// hand from the same connection string would have no context and the
/// procedure would refuse it - correctly, and confusingly.
/// </para>
/// </remarks>
[ApiController]
[Route("api/tenant")]
[Authorize]
public sealed class TenantDashboardController : ControllerBase
{
    private readonly RegalisDbContext _db;
    private readonly ITenantContext _tenant;

    public TenantDashboardController(RegalisDbContext db, ITenantContext tenant)
    {
        _db = db;
        _tenant = tenant;
    }

    /// <summary>One row of figures for the signed-in tenant.</summary>
    [HttpGet("dashboard")]
    public async Task<IActionResult> Dashboard(CancellationToken ct)
    {
        if (_tenant.TenantId is not int)
            return NotFound(ApiResponse.Fail(new ApiError("TENANT_UNKNOWN", "Workspace not found.")));

        var connection = _db.Database.GetDbConnection();
        if (connection.State != ConnectionState.Open)
            await _db.Database.OpenConnectionAsync(ct);   // runs the session interceptor

        await using var command = connection.CreateCommand();
        command.CommandText = "dbo.usp_TenantDashboard";
        command.CommandType = CommandType.StoredProcedure;
        if (_db.Database.CurrentTransaction is { } tx)
            command.Transaction = tx.GetDbTransaction();

        await using var reader = await command.ExecuteReaderAsync(ct);
        if (!await reader.ReadAsync(ct))
            return NotFound(ApiResponse.Fail(new ApiError("TENANT_UNKNOWN", "Workspace not found.")));

        return Ok(ApiResponse.Ok(Read(reader)));
    }

    private static TenantDashboardResponse Read(DbDataReader r)
    {
        // A null limit is "unlimited" and stays null the whole way to the
        // page: a Premium tenant shown "0 allowed" would read as the exact
        // opposite of the truth.
        int? NullableInt(string c) => r[c] is DBNull ? null : Convert.ToInt32(r[c]);
        decimal Money(string c) => r[c] is DBNull ? 0m : Convert.ToDecimal(r[c]);
        int Count(string c) => r[c] is DBNull ? 0 : Convert.ToInt32(r[c]);
        DateTime? When(string c) => r[c] is DBNull ? null : Convert.ToDateTime(r[c]);
        string? Text(string c) => r[c] is DBNull ? null : Convert.ToString(r[c]);

        static T[] FromJson<T>(string? json) =>
            string.IsNullOrWhiteSpace(json)
                ? Array.Empty<T>()
                : JsonSerializer.Deserialize<T[]>(json, JsonOpts) ?? Array.Empty<T>();

        return new TenantDashboardResponse(
            WorkspaceName: Text("DisplayName"),
            TenantStatus: Count("TenantStatus"),
            OnboardedUtc: When("OnboardedUtc"),
            Plan: new TenantPlanSummary(
                Code: Text("PlanCode"),
                Name: Text("PlanName"),
                MonthlyPrice: Money("MonthlyPrice"),
                BillingPeriod: Count("BillingPeriod"),
                SubscriptionStatus: Count("SubscriptionStatus"),
                TrialEndsUtc: When("TrialEndsUtc"),
                PeriodEndsUtc: When("PeriodEndsUtc"),
                Limits: new TenantLimits(
                    Locations: NullableInt("MaxLocations"),
                    Workspaces: NullableInt("MaxWorkspaces"),
                    StaffUsers: NullableInt("MaxStaffUsers"),
                    Members: NullableInt("MaxMembers"))),
            People: new TenantPeople(
                Members: Count("Members"),
                MembersActive: Count("MembersActive"),
                MembersNewThisMonth: Count("MembersNewThisMonth"),
                StaffUsers: Count("StaffUsers")),
            Space: new TenantSpace(
                Locations: Count("Locations"),
                Workspaces: Count("Workspaces"),
                Bookable: Count("WorkspacesBookable"),
                Occupied: Count("WorkspacesOccupied"),
                ByType: FromJson<WorkspaceTypeUsage>(Text("WorkspaceTypesJson"))),
            Activity: new TenantActivity(
                BookingsToday: Count("BookingsToday"),
                CheckedInNow: Count("CheckedInNow"),
                BookingsNext7Days: Count("BookingsNext7Days"),
                ActivePasses: Count("ActivePasses")),
            Money: new TenantMoney(
                RevenueTotal: Money("RevenueTotal"),
                RevenueThisMonth: Money("RevenueThisMonth"),
                RevenueLast30Days: Money("RevenueLast30Days"),
                Outstanding: Money("Outstanding"),
                OutstandingInvoices: Count("OutstandingInvoices"),
                OverdueInvoices: Count("OverdueInvoices"),
                Trend: FromJson<RevenueMonth>(Text("RevenueTrendJson"))),
            AsOfUtc: DateTime.UtcNow);
    }

    private static readonly JsonSerializerOptions JsonOpts = new(JsonSerializerDefaults.Web);
}

public sealed record TenantDashboardResponse(
    string? WorkspaceName, int TenantStatus, DateTime? OnboardedUtc,
    TenantPlanSummary Plan, TenantPeople People, TenantSpace Space,
    TenantActivity Activity, TenantMoney Money, DateTime AsOfUtc);

public sealed record TenantPlanSummary(
    string? Code, string? Name, decimal MonthlyPrice, int BillingPeriod,
    int SubscriptionStatus, DateTime? TrialEndsUtc, DateTime? PeriodEndsUtc,
    TenantLimits Limits);

public sealed record TenantLimits(int? Locations, int? Workspaces, int? StaffUsers, int? Members);
public sealed record TenantPeople(int Members, int MembersActive, int MembersNewThisMonth, int StaffUsers);
public sealed record TenantSpace(int Locations, int Workspaces, int Bookable, int Occupied, WorkspaceTypeUsage[] ByType);
public sealed record TenantActivity(int BookingsToday, int CheckedInNow, int BookingsNext7Days, int ActivePasses);
public sealed record TenantMoney(
    decimal RevenueTotal, decimal RevenueThisMonth, decimal RevenueLast30Days,
    decimal Outstanding, int OutstandingInvoices, int OverdueInvoices, RevenueMonth[] Trend);

public sealed record WorkspaceTypeUsage(string Name, int Total, int Occupied);
public sealed record RevenueMonth(string Month, decimal Amount);
