using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Reporting;

/// <summary>daily-booking-report kit (17 Dec 2026): Admin > Reports &amp; Analysis > Daily Booking Report.
/// Everything active on one IST calendar day, by category. Each category is its bookings (TRN_Booking) plus its
/// passes (TRN_CustomerPass) covering the day:
/// <list type="bullet">
/// <item>Desk = desk bookings + day passes (DAYPASS-*) + hot-desk (MEM-HOT-*) and dedicated-desk (MEM-DEDICATED-*) memberships</item>
/// <item>Cabin = cabin bookings + cabin memberships (MEM-CABIN*)</item>
/// <item>MeetingRoom = meeting room bookings (no pass exists for a meeting room)</item>
/// <item>VirtualOffice = VIRTUAL_WORKSPACE bookings + Virtual Office terms (MEM-VIRTUAL-*)</item>
/// <item>Other = bookings of any other workspace type + passes on any other plan (none exist today)</item>
/// </list>
/// <paramref name="Total" /> is always Desk + Cabin + MeetingRoom + VirtualOffice + Other, and each category is its
/// Bookings + Passes.</summary>
public record DailyBookingReportDto(
	DateOnly Date,
	DateOnly TodayIst,
	int? LocationId,
	bool IncludeInternal,
	int Total,
	int Desk,
	int DeskBookings,
	int DeskPasses,
	int Cabin,
	int CabinBookings,
	int CabinPasses,
	int MeetingRoom,
	int VirtualOffice,
	int VirtualOfficeBookings,
	int VirtualOfficePasses,
	int Other,
	int OtherBookings,
	int OtherPasses,
	DateTime CalculatedUtc);

public interface IDailyBookingReportService
{
	/// <summary>Read-only, staff only. <paramref name="date" /> is an IST day as yyyy-MM-dd (today in IST when
	/// empty); <paramref name="locationId" /> narrows to one location (all when null); internal bookings and passes
	/// (whose customer is a staff account) are left out unless <paramref name="includeInternal" />, as in the
	/// Reports' Booking Report.</summary>
	Task<DailyBookingReportDto> GetAsync(string? date, int? locationId, bool includeInternal, CancellationToken ct = default(CancellationToken));
}

/// <summary>daily-booking-report kit, availability details (17 Dec 2026): a free or busy span in IST, "HH:mm".</summary>
public record DailyAvailabilityRangeDto(string From, string To);

/// <summary>One thing that stops a customer booking the resource: a booking (Confirmed / CheckedIn), a live pending
/// hold (Payment pending) or a calendar block. <paramref name="From" />/<paramref name="To" /> are clipped to the
/// location's opening hours on the day; <paramref name="StartUtc" />/<paramref name="EndUtc" /> are the full span.
/// <paramref name="Kind" /> is "booking", "hold" or "block". <paramref name="Who" /> is the customer name,
/// "Payment pending" or "Blocked".</summary>
public record DailyAvailabilityBusyDto(
	string Kind,
	string From,
	string To,
	DateTime StartUtc,
	DateTime EndUtc,
	bool WholeDay,
	long? BookingId,
	string? BookingNumber,
	string Who,
	string? CustomerName,
	string? Note);

/// <summary>One resource (workspace) on the day. <paramref name="Status" />: "available" (free for the whole window),
/// "partly" (some free time left; see <paramref name="FreeRanges" />), "booked" (no free time in the window),
/// "notBookable" (out of service / not bookable), "closed" (the location is closed that day).</summary>
public record DailyAvailabilityResourceDto(
	int WorkspaceId,
	string Code,
	string Name,
	int LocationId,
	string LocationName,
	string Opens,
	string Closes,
	string Status,
	IReadOnlyList<DailyAvailabilityRangeDto> FreeRanges,
	IReadOnlyList<DailyAvailabilityBusyDto> Busy,
	string? Note);

/// <summary>A Virtual Office term (MEM-VIRTUAL-* pass) active on the day.</summary>
public record DailyAvailabilityTermDto(long CustomerPassId, string PassNumber, string CustomerName, string PlanName, DateOnly ValidFrom, DateOnly ValidTo, string Status, string? Note);

public record DailyAvailabilitySummaryDto(int Total, int Available, int Partly, int Booked, int NotAvailable, int Closed);

/// <summary>The availability panel for one category on one IST day. <paramref name="From" />/<paramref name="To" />
/// is the window the status is judged on (IST "HH:mm"; the opening hours when not given).</summary>
public record DailyAvailabilityDto(
	DateOnly Date,
	string Category,
	int? LocationId,
	string? From,
	string? To,
	DailyAvailabilitySummaryDto Summary,
	IReadOnlyList<DailyAvailabilityResourceDto> Resources,
	IReadOnlyList<DailyAvailabilityTermDto> Terms,
	int PassesWithoutResource,
	int MeetingRoomGapMinutes,
	DateTime CalculatedUtc);

public interface IDailyBookingAvailabilityService
{
	/// <summary>Read-only, staff only. <paramref name="category" />: desk, cabin, meetingRoom or virtualOffice.
	/// <paramref name="from" />/<paramref name="to" />: optional IST times "HH:mm".</summary>
	Task<DailyAvailabilityDto> GetAsync(string? date, string? category, string? from, string? to, int? locationId, CancellationToken ct = default(CancellationToken));
}
