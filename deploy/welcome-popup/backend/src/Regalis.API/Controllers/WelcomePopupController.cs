using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.Application.Auth.WelcomePopup;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// welcome-popup kit (1 Dec 2026). The Customer Portal's one-time welcome pop-up. Signed in, no permission
/// code (like /api/profile): always the caller's own row, and the service answers Show = false to staff
/// and refuses their "seen" with 403.
/// </summary>
[Route("api/customer")]
[Authorize]
public class WelcomePopupController(IWelcomePopupService welcome) : ApiControllerBase
{
	/// <summary>Whether to show the welcome pop-up now.</summary>
	[HttpGet("welcome")]
	[ProducesResponseType(typeof(ApiResponse<WelcomeStatusDto>), 200)]
	public async Task<IActionResult> Get(CancellationToken ct)
	{
		return OkEnvelope(await welcome.GetAsync(ct));
	}

	/// <summary>The customer closed the pop-up (Get Started, the close button, Escape or outside click).</summary>
	[HttpPost("welcome-seen")]
	[ProducesResponseType(typeof(ApiResponse<WelcomeStatusDto>), 200)]
	[ProducesResponseType(typeof(ApiResponse), 403)]
	public async Task<IActionResult> Seen(CancellationToken ct)
	{
		return OkEnvelope(await welcome.MarkSeenAsync(ct), "Welcome message marked as seen.");
	}
}
