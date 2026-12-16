using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Infrastructure.Services.Billing;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

// compliance-alerts kit (16 Dec 2026): run the compliance reminder pass now. The worker runs it every 15 minutes;
// this is for an admin who has just changed the start date, and for the tests. Raises nothing twice.
[StaffOnly]
public class ComplianceAlertsController(ComplianceAlertJobs jobs) : ApiControllerBase
{
	[HttpPost("api/compliance/alerts/run")]
	[HasPermission("COMPLIANCE.MANAGE")]
	[ProducesResponseType(typeof(ApiResponse<ComplianceAlertRunResult>), 200)]
	public async Task<IActionResult> Run(CancellationToken ct)
	{
		ComplianceAlertRunResult result = await jobs.RunAsync(ct);
		return OkEnvelope(result, result.Enabled
			? $"{result.DueToday} due-today and {result.Overdue} overdue reminder(s) raised; {result.Resolved} no longer need action."
			: "Compliance reminders are switched off.");
	}
}
