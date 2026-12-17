using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Crm.ReportCharts;

namespace Regalis.API.Controllers;

/// <summary>crm-report-charts kit (16 Dec 2026): GET /api/crm/reports/trend and /api/crm/reports/filters.</summary>
[Route("api/crm/reports")]
public class CrmReportChartsController(ICrmReportChartsService charts) : ApiControllerBase
{
    [HttpGet("trend")]
    [HasPermission("CRM.REPORTS.VIEW")]
    public async Task<IActionResult> Trend([FromQuery] CrmTrendRequest request, CancellationToken ct) => OkEnvelope(await charts.TrendAsync(request, ct));

    [HttpGet("filters")]
    [HasPermission("CRM.REPORTS.VIEW")]
    public async Task<IActionResult> Filters(CancellationToken ct) => OkEnvelope(await charts.FiltersAsync(ct));
}
