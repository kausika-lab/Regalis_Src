using System;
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
