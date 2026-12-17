using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Crm;
using Regalis.Application.Crm.ReportCharts;
using Regalis.Domain.Entities.Crm;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Crm.ReportCharts;

/// <summary>
/// crm-report-charts kit (16 Dec 2026). The Source / Owner filter shared by every CRM report, and the
/// "Leads over time" series.
///
/// Series, each counted on the date the thing happened (IST), for leads matching the filters:
///   New  = leads created in the period (CreatedDate)
///   Won  = leads converted in the period (ConvertedUtc, the "Won" of the Source report)
///   Lost = leads closed with a lost reason in the period (ClosedUtc with LostReasonId)
/// So a lead created in March and won in May counts as New in March and Won in May. The tables on the
/// page count the leads CREATED in the range (cohort); the chart counts events in the range.
/// </summary>
public sealed class CrmReportChartsService(RegalisDbContext db) : ICrmReportChartsService
{
    /// <summary>The most points one chart may have (about a year of days).</summary>
    public const int MaxPoints = 400;

    /// <summary>Source / Owner filter. SourceId: that source (none = all). OwnerId: that owner, 0 = unassigned (none = all).</summary>
    public static IQueryable<CrmLead> ApplyFilters(IQueryable<CrmLead> q, CrmReportRequest r)
    {
        if (r.SourceId is > 0)
        {
            int sid = r.SourceId.Value;
            q = q.Where(l => l.SourceId == sid);
        }
        if (r.OwnerId.HasValue)
        {
            long oid = r.OwnerId.Value;
            q = oid == 0 ? q.Where(l => l.OwnerUserId == null) : q.Where(l => l.OwnerUserId == oid);
        }
        return q;
    }

    public static (DateOnly From, DateOnly To, DateTime FromUtc, DateTime ToUtc) Range(CrmReportRequest r)
    {
        DateOnly today = IstClock.IstDateOf(DateTime.UtcNow);
        DateOnly to = r.To ?? today;
        DateOnly from = r.From ?? to.AddDays(-89);
        if (from > to)
        {
            throw new BusinessRuleException("The start date must be on or before the end date.");
        }
        return (from, to, IstClock.ToUtc(from.ToDateTime(TimeOnly.MinValue)), IstClock.ToUtc(to.AddDays(1).ToDateTime(TimeOnly.MinValue)));
    }

    public static string PickStep(string? step, DateOnly from, DateOnly to)
    {
        string s = (step ?? "").Trim().ToLowerInvariant();
        if (s is "day" or "week" or "month")
        {
            return s;
        }
        if (s.Length > 0 && s != "auto")
        {
            throw new BusinessRuleException("Pick Day, Week or Month.");
        }
        int days = to.DayNumber - from.DayNumber + 1;
        return days <= 31 ? "day" : days <= 186 ? "week" : "month";
    }

    public static DateOnly BucketStart(DateOnly d, string step) => step switch
    {
        "week" => d.AddDays(-(((int)d.DayOfWeek + 6) % 7)), // weeks start on Monday
        "month" => new DateOnly(d.Year, d.Month, 1),
        _ => d
    };

    private static DateOnly NextBucket(DateOnly start, string step) => step switch
    {
        "week" => start.AddDays(7),
        "month" => start.AddMonths(1),
        _ => start.AddDays(1)
    };

    public async Task<CrmTrendDto> TrendAsync(CrmTrendRequest request, CancellationToken ct = default)
    {
        var range = Range(request);
        string step = PickStep(request.Step, range.From, range.To);
        List<(DateOnly Start, DateOnly End)> buckets = new();
        for (DateOnly b = BucketStart(range.From, step); b <= range.To; b = NextBucket(b, step))
        {
            DateOnly end = NextBucket(b, step).AddDays(-1);
            buckets.Add((b < range.From ? range.From : b, end > range.To ? range.To : end));
            if (buckets.Count > MaxPoints)
            {
                throw new BusinessRuleException($"That is more than {MaxPoints} points: pick Week or Month for a range this long.");
            }
        }

        IQueryable<CrmLead> leads = ApplyFilters(db.Set<CrmLead>().AsNoTracking(), request);
        DateTime f = range.FromUtc, t = range.ToUtc;
        List<DateTime> created = await leads.Where(l => l.CreatedDate >= f && l.CreatedDate < t).Select(l => l.CreatedDate).ToListAsync(ct);
        List<DateTime> won = await leads.Where(l => l.ConvertedUtc >= f && l.ConvertedUtc < t).Select(l => l.ConvertedUtc!.Value).ToListAsync(ct);
        List<DateTime> lost = await leads.Where(l => l.LostReasonId != null && l.ClosedUtc >= f && l.ClosedUtc < t).Select(l => l.ClosedUtc!.Value).ToListAsync(ct);

        Dictionary<DateOnly, int> Count(List<DateTime> utc) =>
            utc.GroupBy(x => BucketStart(IstClock.IstDateOf(x), step)).ToDictionary(g => g.Key, g => g.Count());
        var cNew = Count(created);
        var cWon = Count(won);
        var cLost = Count(lost);
        List<CrmTrendPointDto> points = buckets.Select(b =>
        {
            DateOnly key = BucketStart(b.Start, step);
            return new CrmTrendPointDto(b.Start, b.End, cNew.GetValueOrDefault(key), cWon.GetValueOrDefault(key), cLost.GetValueOrDefault(key));
        }).ToList();
        return new CrmTrendDto(range.From, range.To, step, points, created.Count, won.Count, lost.Count);
    }

    public async Task<CrmReportFiltersDto> FiltersAsync(CancellationToken ct = default)
    {
        List<CrmReportFilterOption> sources = await db.Set<CrmSource>().AsNoTracking().OrderBy(s => s.SortOrder).ThenBy(s => s.Name)
            .Select(s => new CrmReportFilterOption(s.SourceId, s.IsActive ? s.Name : s.Name + " (switched off)")).ToListAsync(ct);
        List<long> ownerIds = await db.Set<CrmLead>().AsNoTracking().Where(l => l.OwnerUserId != null).Select(l => l.OwnerUserId!.Value).Distinct().ToListAsync(ct);
        List<CrmReportFilterOption> owners = (await db.Users.AsNoTracking().IgnoreQueryFilters().Where(u => ownerIds.Contains(u.UserId))
                .Select(u => new { u.UserId, u.FullName, u.IsDeleted }).ToListAsync(ct))
            .Select(u => new CrmReportFilterOption(u.UserId, u.IsDeleted ? u.FullName + " (removed)" : u.FullName))
            .OrderBy(o => o.Name, StringComparer.OrdinalIgnoreCase).ToList();
        owners.Add(new CrmReportFilterOption(0, "Unassigned"));
        return new CrmReportFiltersDto(sources, owners);
    }
}
