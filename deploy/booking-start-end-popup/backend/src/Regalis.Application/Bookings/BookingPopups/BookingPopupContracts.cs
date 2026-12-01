using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Bookings.BookingPopups;

/// <summary>booking-start-end-popup kit (1 Dec 2026): one pop-up that is due for the signed-in customer.</summary>
/// <param name="Source">"booking" (TRN_Booking) or "pass" (TRN_CustomerPass: day pass, monthly membership, virtual office).</param>
/// <param name="BookingId">BookingId or CustomerPassId, depending on <paramref name="Source"/>.</param>
/// <param name="Kind">"started" or "ended".</param>
/// <param name="Reference">The booking or pass number the customer sees (REG-000123, MEM-000045).</param>
/// <param name="WorkspaceName">The workspace (bookings) or the plan name (passes).</param>
/// <param name="WorkspaceType">Desk, Cabin, Meeting Room, Virtual Office, Day Pass, Monthly Pass.</param>
/// <param name="AtUtc">The time this pop-up is about: the start time for "started", the end time for "ended".</param>
public record BookingPopupDto(
	string Source,
	long BookingId,
	string Kind,
	string? Reference,
	string WorkspaceName,
	string? WorkspaceType,
	DateTime AtUtc,
	DateTime StartUtc,
	DateTime EndUtc);

/// <param name="Items">The due pop-ups, oldest time first. Empty when nothing is due.</param>
/// <param name="ServerNowUtc">The server's clock, so the portal can time <paramref name="NextAtUtc"/> without trusting its own clock.</param>
/// <param name="NextAtUtc">The next start or end time of the customer's bookings within the next 24 hours, if any:
/// the portal asks again at that moment, so a pop-up appears live when its time is reached.</param>
public record BookingPopupsDto(IReadOnlyList<BookingPopupDto> Items, DateTime ServerNowUtc, DateTime? NextAtUtc);

/// <summary>Body of POST /api/customer/booking-popups/seen.</summary>
/// <param name="BookingId">BookingId, or CustomerPassId when <paramref name="Source"/> is "pass".</param>
/// <param name="Kind">"started" or "ended".</param>
/// <param name="Source">"booking" (default) or "pass".</param>
public record BookingPopupSeenRequest(long BookingId, string? Kind, string? Source);

public record BookingPopupSeenDto(string Source, long BookingId, string Kind, bool Seen);

/// <summary>booking-start-end-popup kit. The Customer Portal's "Your Booking Has Started!" / "Your Booking Has Ended!"
/// pop-ups. Customers only (403 for staff); always the caller's own bookings and passes (ICurrentUser).
/// Backed by TRN_BookingPopupSeen (migration 20261201150000_BookingPopupSeen), which the EF model does not map.</summary>
public interface IBookingPopupService
{
	/// <summary>The pop-ups due now. "Started": start reached, end not reached, not seen. "Ended": end reached, at most
	/// Booking.PopupEndedShowDays (7) days ago, not seen. Reading never marks anything.</summary>
	Task<BookingPopupsDto> GetDueAsync(CancellationToken ct = default(CancellationToken));

	/// <summary>Records that the customer has seen one pop-up. Idempotent. 404 when the booking or pass is not the
	/// caller's; 422 when its time has not been reached yet.</summary>
	Task<BookingPopupSeenDto> MarkSeenAsync(BookingPopupSeenRequest request, CancellationToken ct = default(CancellationToken));
}
