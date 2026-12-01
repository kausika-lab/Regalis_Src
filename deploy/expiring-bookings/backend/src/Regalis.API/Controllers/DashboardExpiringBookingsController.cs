using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Reporting;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>expiring-bookings kit (30 Nov 2026): the admin dashboard's "Expiring Bookings" card. A separate
/// controller so DashboardController is not edited; the route sits under api/dashboard beside "admin".</summary>
[Route("api/dashboard/expiring-bookings")]
public class DashboardExpiringBookingsController(IExpiringBookingsService expiringBookings) : ApiControllerBase
{
	/// <summary>Same permission as the admin dashboard (DASHBOARD.VIEW). Customers are refused (403) in the
	/// service, as in GetAdmin. Booking rows need BOOKING.VIEW and Virtual Office rows PASS.VIEW as well.</summary>
	[HttpGet]
	[HasPermission("DASHBOARD.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<ExpiringBookingsDto>), 200)]
	public async Task<IActionResult> Get([FromQuery] int? locationId, [FromQuery] int? days, [FromQuery] int? take, CancellationToken ct)
	{
		return OkEnvelope(await expiringBookings.GetAsync(locationId, days, take, ct));
	}
}
