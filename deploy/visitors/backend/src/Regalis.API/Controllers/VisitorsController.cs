using System;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Visitors;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>Visitor Management, admin portal (document 17.3). Permissions as in section 18.</summary>
[Route("api/admin/visitors")]
public class VisitorsAdminController(IVisitorAdminService visitors) : ApiControllerBase
{
	private const string Xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

	[HttpGet("today")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Today(CancellationToken ct) => OkEnvelope(await visitors.TodayAsync(ct));

	/// <summary>Push channel for the waiting card: a long poll answered within about a second of a change, or after 25 s.</summary>
	[HttpGet("stream")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Stream([FromQuery] long since, CancellationToken ct) => OkEnvelope(await visitors.StreamAsync(since, ct));

	[HttpPost]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> Create(CreateVisitRequest request, CancellationToken ct)
	{
		VisitorRowDto row = await visitors.CreateAsync(request, ct);
		return OkEnvelope(row, request.Now ? $"Checked in. Pass {row.Code}." : $"Saved for later. Pass {row.Code}.");
	}

	[HttpGet("lookup")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> Lookup([FromQuery] string? mobile, CancellationToken ct) => OkEnvelope(await visitors.LookupAsync(mobile, ct));

	[HttpGet("hosts")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Hosts([FromQuery] string? q, CancellationToken ct) => OkEnvelope(await visitors.HostsAsync(q, ct));

	[HttpGet("hosts/{memberId:long}")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Host(long memberId, CancellationToken ct) => OkEnvelope(await visitors.HostAsync(memberId, ct));

	[HttpGet("{id:long}")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Record(long id, CancellationToken ct) => OkEnvelope(await visitors.RecordAsync(id, ct));

	[HttpPost("{id:long}/checkin")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> CheckIn(long id, CancellationToken ct)
	{
		(VisitorRowDto row, string message) = await visitors.CheckInAsync(id, ct);
		return OkEnvelope(row, message);
	}

	[HttpPost("{id:long}/checkout")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> CheckOut(long id, CancellationToken ct)
	{
		(VisitorRowDto row, string message) = await visitors.CheckOutAsync(id, ct);
		return OkEnvelope(row, message);
	}

	[HttpPost("{id:long}/reject")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> Reject(long id, VisitorReasonRequest request, CancellationToken ct) => OkEnvelope(await visitors.RejectAsync(id, request, ct), "Turned away. The reason stays on the record.");

	[HttpPatch("{id:long}")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> Update(long id, UpdateVisitRequest request, CancellationToken ct) => OkEnvelope(await visitors.UpdateAsync(id, request, ct), "Saved. The change is on the timeline.");

	[HttpPost("{id:long}/resend")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> Resend(long id, CancellationToken ct) => OkEnvelope(await visitors.ResendAsync(id, ct));

	[HttpPost("{id:long}/opt-out")]
	[HasPermission("VISITOR.EDIT")]
	public async Task<IActionResult> OptOut(long id, CancellationToken ct) => OkEnvelope(await visitors.OptOutAsync(id, ct));

	/// <summary>15.3: an owner strips one visitor's personal details early. Owner-only, like the do-not-admit list.</summary>
	[HttpPost("{id:long}/strip")]
	[HasPermission("VISITOR.BLOCKLIST")]
	public async Task<IActionResult> Strip(long id, CancellationToken ct) => OkEnvelope(await visitors.StripAsync(id, ct));

	[HttpGet("log")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Log([FromQuery] VisitorLogRequest request, CancellationToken ct) => OkEnvelope(await visitors.LogAsync(request, ct));

	[HttpGet("log/export")]
	[HasPermission("VISITOR.EXPORT")]
	public async Task<IActionResult> Export([FromQuery] VisitorLogRequest request, CancellationToken ct)
	{
		VisitorExportFile file = await visitors.ExportAsync(request, ct);
		return File(file.Content, Xlsx, file.FileName);
	}

	[HttpGet("token")]
	[HasPermission("VISITOR.VIEW")]
	public async Task<IActionResult> Token(CancellationToken ct) => OkEnvelope(await visitors.MintTokenAsync(ct));

	[HttpGet("settings")]
	[HasPermission("VISITOR.SETTINGS")]
	public async Task<IActionResult> Settings(CancellationToken ct) => OkEnvelope(await visitors.SettingsAsync(ct));

	[HttpPut("settings")]
	[HasPermission("VISITOR.SETTINGS")]
	public async Task<IActionResult> SaveSettings(SaveVisitorSettingsRequest request, CancellationToken ct) => OkEnvelope(await visitors.SaveSettingsAsync(request, ct), "Settings saved.");

	[HttpGet("blocklist")]
	[HasPermission("VISITOR.BLOCKLIST")]
	public async Task<IActionResult> Blocklist(CancellationToken ct) => OkEnvelope(await visitors.BlocklistAsync(ct));

	[HttpPost("blocklist")]
	[HasPermission("VISITOR.BLOCKLIST")]
	public async Task<IActionResult> AddBlock(AddVisitorBlockRequest request, CancellationToken ct) => OkEnvelope(await visitors.AddBlockAsync(request, ct), "Added to the do-not-admit list.");

	[HttpDelete("blocklist/{id:long}")]
	[HasPermission("VISITOR.BLOCKLIST")]
	public async Task<IActionResult> RemoveBlock(long id, CancellationToken ct)
	{
		await visitors.RemoveBlockAsync(id, ct);
		return OkEnvelope("Removed from the do-not-admit list.");
	}
}

/// <summary>Customer portal (17.2). Signed-in members only, checked in the service; every row is the caller's own.</summary>
[Route("api/portal")]
public class VisitorsPortalController(IVisitorPortalService visitors) : ApiControllerBase
{
	private const string Xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

	[HttpGet("visitors")]
	public async Task<IActionResult> Overview(CancellationToken ct) => OkEnvelope(await visitors.OverviewAsync(ct));

	[HttpGet("visitors/contacts")]
	public async Task<IActionResult> Contacts(CancellationToken ct) => OkEnvelope(await visitors.ContactsAsync(ct));

	[HttpDelete("visitors/contacts/{visitorId:long}")]
	public async Task<IActionResult> HideContact(long visitorId, CancellationToken ct)
	{
		await visitors.HideContactAsync(visitorId, ct);
		return OkEnvelope("Removed from your shortcuts. Their visits are unchanged.");
	}

	[HttpPost("visitors/invite")]
	public async Task<IActionResult> Invite(InviteRequest request, CancellationToken ct)
	{
		InviteResultDto r = await visitors.InviteAsync(request, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPatch("visitors/{id:long}")]
	public async Task<IActionResult> Update(long id, UpdateInvitationRequest request, CancellationToken ct) => OkEnvelope(await visitors.UpdateAsync(id, request, ct), "Invitation changed.");

	[HttpPost("visitors/{id:long}/cancel")]
	public async Task<IActionResult> Cancel(long id, CancellationToken ct)
	{
		await visitors.CancelAsync(id, ct);
		return OkEnvelope("Cancelled. They are off the arrivals list and were sent nothing.");
	}

	[HttpPost("visitors/{id:long}/resend")]
	public async Task<IActionResult> Resend(long id, CancellationToken ct) => OkEnvelope(await visitors.ResendAsync(id, ct), "Ready to send again.");

	[HttpGet("visitors/export")]
	public async Task<IActionResult> Export(CancellationToken ct)
	{
		VisitorExportFile file = await visitors.ExportAsync(ct);
		return File(file.Content, Xlsx, file.FileName);
	}

	[HttpGet("visitors/company-members")]
	public async Task<IActionResult> CompanyMembers(CancellationToken ct) => OkEnvelope(await visitors.CompanyMembersAsync(ct));

	[HttpGet("visitors/attendee-prompt")]
	public async Task<IActionResult> AttendeePrompt(CancellationToken ct) => OkEnvelope(await visitors.AttendeePromptAsync(ct));

	[HttpGet("bookings/{id:long}/attendees")]
	public async Task<IActionResult> Attendees(long id, CancellationToken ct) => OkEnvelope(await visitors.AttendeesAsync(id, ct));

	[HttpPut("bookings/{id:long}/attendees")]
	public async Task<IActionResult> SaveAttendees(long id, SaveAttendeesRequest request, CancellationToken ct)
	{
		(AttendeeListDto list, string message) = await visitors.SaveAttendeesAsync(id, request, ct);
		return OkEnvelope(list, message);
	}

	[HttpGet("bookings/{id:long}/attendees/last")]
	public async Task<IActionResult> LastAttendees(long id, CancellationToken ct) => OkEnvelope(await visitors.LastAttendeesAsync(id, ct));

	/// <summary>Who is coming step of the booking wizard: the rule, the colleagues, and any names kept from an unpaid try.</summary>
	[HttpGet("visitors/attendee-setup")]
	public async Task<IActionResult> AttendeeSetup([FromQuery] long? workspaceId, [FromQuery] DateTime? startUtc, CancellationToken ct) =>
		OkEnvelope(await visitors.AttendeeSetupAsync(workspaceId, startUtc, ct));

	/// <summary>Checks the rows typed in the wizard; nothing is saved (the names are saved on the pending booking at payment).</summary>
	[HttpPost("visitors/attendees/check")]
	public async Task<IActionResult> CheckAttendees(AttendeeCheckRequest request, CancellationToken ct) => OkEnvelope(await visitors.CheckAttendeesAsync(request, ct));
}

/// <summary>
/// The visitor's own phone (17.1): no session, no cookie. An expired token, a wrong four-digit code and a token that
/// never existed all answer the same 410; too many misses from one address answer 429 for an hour.
/// </summary>
[Route("api")]
[AllowAnonymous]
public class VisitorsPublicController(IVisitorPublicService visitors) : ApiControllerBase
{
	private string? Ip => HttpContext.Connection.RemoteIpAddress?.ToString();

	private async Task<IActionResult> Guard(Func<Task<IActionResult>> work)
	{
		Response.Headers.CacheControl = "no-store";
		try
		{
			return await work();
		}
		catch (VisitorLinkGoneException ex)
		{
			return StatusCode(410, ApiResponse.Fail(ex.Message, "LINK_GONE", ex.Message));
		}
		catch (VisitorTooManyException ex)
		{
			return StatusCode(429, ApiResponse.Fail(ex.Message, "ASK_AT_DESK", ex.Message));
		}
	}

	[HttpGet("v/hosts")]
	public Task<IActionResult> Hosts([FromQuery] string? token, [FromQuery] string? q, CancellationToken ct) =>
		Guard(async () => OkEnvelope(await visitors.HostsAsync(token, q, Ip, ct)));

	[HttpGet("v/pass/{passToken}")]
	public Task<IActionResult> Pass(string passToken, CancellationToken ct) => Guard(async () => OkEnvelope(await visitors.PassAsync(passToken, Ip, ct)));

	[HttpGet("v/{token}")]
	public Task<IActionResult> Form(string token, CancellationToken ct) => Guard(async () => OkEnvelope(await visitors.FormAsync(token, Ip, ct)));

	[HttpPost("v/{token}/register")]
	public Task<IActionResult> Register(string token, PublicRegisterRequest request, CancellationToken ct) => Guard(async () =>
	{
		PublicRegisterResultDto r = await visitors.RegisterAsync(token, request, Ip, ct);
		return OkEnvelope(r, r.Message);
	});

	[HttpGet("i/{token}")]
	public Task<IActionResult> Invitation(string token, CancellationToken ct) => Guard(async () => OkEnvelope(await visitors.InvitationAsync(token, Ip, ct)));

	[HttpPost("i/{token}/confirm")]
	public Task<IActionResult> Confirm(string token, CancellationToken ct) => Guard(async () => OkEnvelope(await visitors.ConfirmAsync(token, Ip, ct)));

	[HttpPost("i/{token}/correct")]
	public Task<IActionResult> Correct(string token, InvitationCorrectRequest request, CancellationToken ct) =>
		Guard(async () => OkEnvelope(await visitors.CorrectAsync(token, request, Ip, ct), "Thank you. Your host has been told what changed."));

	[HttpPost("i/{token}/decline")]
	public Task<IActionResult> Decline(string token, CancellationToken ct) => Guard(async () => OkEnvelope(await visitors.DeclineAsync(token, Ip, ct)));
}
