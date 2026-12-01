using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.Application.Bookings.BookingPopups;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// booking-start-end-popup kit (1 Dec 2026). The Customer Portal's "Your Booking Has Started!" and
/// "Your Booking Has Ended!" pop-ups. Signed in, no permission code (like /api/customer/welcome): always the
/// caller's own bookings and passes; the service refuses staff with 403.
/// </summary>
[Route("api/customer/booking-popups")]
[Authorize]
public class BookingPopupsController(IBookingPopupService popups) : ApiControllerBase
{
	/// <summary>The pop-ups due now, oldest first, plus the next start or end time within 24 hours.</summary>
	[HttpGet]
	[ProducesResponseType(typeof(ApiResponse<BookingPopupsDto>), 200)]
	[ProducesResponseType(typeof(ApiResponse), 403)]
	public async Task<IActionResult> Get(CancellationToken ct)
	{
		return OkEnvelope(await popups.GetDueAsync(ct));
	}

	/// <summary>The customer closed one pop-up (OK, the close button, Escape or a click outside).</summary>
	[HttpPost("seen")]
	[ProducesResponseType(typeof(ApiResponse<BookingPopupSeenDto>), 200)]
	[ProducesResponseType(typeof(ApiResponse), 400)]
	[ProducesResponseType(typeof(ApiResponse), 403)]
	[ProducesResponseType(typeof(ApiResponse), 404)]
	[ProducesResponseType(typeof(ApiResponse), 422)]
	public async Task<IActionResult> Seen([FromBody] BookingPopupSeenRequest request, CancellationToken ct)
	{
		return OkEnvelope(await popups.MarkSeenAsync(request, ct), "Booking message marked as seen.");
	}
}
