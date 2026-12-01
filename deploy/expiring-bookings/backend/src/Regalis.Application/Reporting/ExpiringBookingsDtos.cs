using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Reporting;

/// <summary>expiring-bookings kit (30 Nov 2026): one row of the admin dashboard's "Expiring Bookings" card.
/// <paramref name="Kind" /> is "Booking" (a Desk or Cabin booked by the month, TRN_Booking) or "Pass" (a
/// Virtual Office term, a MEM-VIRTUAL-* TRN_CustomerPass). <paramref name="Reference" /> is the booking number
/// (REG-000123), or the pass number for a pass. Dates are IST calendar days; <paramref name="ExpiryDate" /> is the
/// last day of the term. <paramref name="Level" /> is "danger", "warning" or "neutral".</summary>
public record ExpiringBookingRowDto(
	string Kind,
	long Id,
	string Reference,
	long CustomerId,
	string CustomerName,
	string WorkspaceTypeName,
	string? SpaceName,
	DateOnly StartDate,
	DateOnly ExpiryDate,
	int DaysLeft,
	string Level,
	int LocationId);

/// <summary>The card: terms whose last day falls between <paramref name="TodayIst" /> and TodayIst +
/// <paramref name="WindowDays" />, soonest first. <paramref name="TotalCount" /> counts every such term;
/// <paramref name="Items" /> is the first <c>take</c> of them.</summary>
public record ExpiringBookingsDto(
	DateOnly TodayIst,
	int WindowDays,
	int WarnDays,
	int UrgentDays,
	int TotalCount,
	IReadOnlyList<ExpiringBookingRowDto> Items);

public interface IExpiringBookingsService
{
	/// <summary>Read-only. <paramref name="locationId" /> narrows to one location (the admin top-bar picker);
	/// <paramref name="days" /> overrides the window setting (1-366); <paramref name="take" /> is the number of rows
	/// (1-100, default 6).</summary>
	Task<ExpiringBookingsDto> GetAsync(int? locationId, int? days, int? take, CancellationToken ct = default(CancellationToken));
}
