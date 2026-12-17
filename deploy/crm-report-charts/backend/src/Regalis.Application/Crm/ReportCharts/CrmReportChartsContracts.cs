using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Crm.ReportCharts;

/// <summary>
/// crm-report-charts kit (16 Dec 2026). Admin -> CRM -> CRM Reports: line chart "Leads over time"
/// (new / won / lost per day, week or month) and Source / Owner filters for the whole page.
/// The filters themselves ride on <see cref="CrmReportRequest"/> (SourceId, OwnerId).
/// </summary>
public class CrmTrendRequest : CrmReportRequest
{
    /// <summary>day, week, month or empty (auto: day up to 31 days, week up to 186 days, month beyond).</summary>
    public string? Step { get; set; }
}

/// <summary>One period. Start / End are clipped to the selected range (a first or last week can be partial).</summary>
public record CrmTrendPointDto(DateOnly Start, DateOnly End, int NewLeads, int Won, int Lost);

public record CrmTrendDto(DateOnly From, DateOnly To, string Step, List<CrmTrendPointDto> Points, int TotalNew, int TotalWon, int TotalLost);

public record CrmReportFilterOption(long Id, string Name);

/// <summary>The dropdown lists: every source, and every owner who holds at least one lead (plus "Unassigned", id 0).</summary>
public record CrmReportFiltersDto(List<CrmReportFilterOption> Sources, List<CrmReportFilterOption> Owners);

public interface ICrmReportChartsService
{
    Task<CrmTrendDto> TrendAsync(CrmTrendRequest request, CancellationToken ct = default);

    Task<CrmReportFiltersDto> FiltersAsync(CancellationToken ct = default);
}
