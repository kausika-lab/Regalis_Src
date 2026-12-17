using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Reporting;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>daily-booking-report kit (17 Dec 2026): Admin > Reports &amp; Analysis > Daily Booking Report.
/// A separate controller, so ReportsController is not edited. The literal segment "daily-bookings" takes
/// precedence over ReportsController's "api/reports/{key}".</summary>
[Route("api/reports/daily-bookings")]
public class DailyBookingReportController(IDailyBookingReportService dailyBookings, IDailyBookingAvailabilityService availability) : ApiControllerBase
{
	/// <summary>Same permission as the Reports &amp; Analysis screens (REPORT.VIEW). Customers are refused (403)
	/// in the service.</summary>
	[HttpGet]
	[HasPermission("REPORT.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<DailyBookingReportDto>), 200)]
	public async Task<IActionResult> Get([FromQuery] string? date, [FromQuery] int? locationId, [FromQuery] bool includeInternal, CancellationToken ct)
	{
		return OkEnvelope(await dailyBookings.GetAsync(date, locationId, includeInternal, ct));
	}

	/// <summary>Availability details for one category on the day (17 Dec 2026): every desk / cabin / meeting room with
	/// its free and taken times, or the Virtual Office terms. REPORT.VIEW, read-only.</summary>
	[HttpGet("availability")]
	[HasPermission("REPORT.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<DailyAvailabilityDto>), 200)]
	public async Task<IActionResult> GetAvailability([FromQuery] string? date, [FromQuery] string? category, [FromQuery] string? from, [FromQuery] string? to, [FromQuery] int? locationId, CancellationToken ct)
	{
		return OkEnvelope(await availability.GetAsync(date, category, from, to, locationId, ct));
	}
}
