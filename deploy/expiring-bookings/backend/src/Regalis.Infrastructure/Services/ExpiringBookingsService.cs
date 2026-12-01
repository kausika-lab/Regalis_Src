using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Reporting;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services;

/// <summary>expiring-bookings kit (30 Nov 2026): the rules of the "Expiring Bookings" card, in one place.
/// The defaults are constants here; the three numbers can be changed in MST_AppSetting (Settings screen).</summary>
public static class ExpiringBookingRules
{
	public const string WindowDaysKey = "Dashboard.ExpiringBookingsWindowDays";
	public const string WarnDaysKey = "Dashboard.ExpiringBookingsWarnDays";
	public const string UrgentDaysKey = "Dashboard.ExpiringBookingsUrgentDays";

	public const int DefaultWindowDays = 30;
	public const int DefaultWarnDays = 7;
	public const int DefaultUrgentDays = 2;
	public const int DefaultTake = 6;
	public const int MaxTake = 100;
	public const int MaxWindowDays = 366;

	/// <summary>A Virtual Office term is a membership pass on a plan with this code prefix (MEM-VIRTUAL-1M ...).</summary>
	public const string VirtualOfficePlanPrefix = "MEM-VIRTUAL-";
	public const string VirtualOfficeLabel = "Virtual Office";
	public const string MeetingRoomTypeCode = "MEETING_ROOM";

	/// <summary>The last IST day of a booking term. EndUtc is exclusive, so a term ending exactly at IST
	/// midnight belongs to the day before.</summary>
	public static DateOnly ExpiryDateOf(DateTime endUtc) => IstClock.IstDateOf(endUtc.AddTicks(-1));

	public static string LevelOf(int daysLeft, int warnDays, int urgentDays) =>
		daysLeft <= urgentDays ? "danger" : daysLeft <= warnDays ? "warning" : "neutral";
}

/// <summary>expiring-bookings kit: read-only. Monthly Desk / Cabin bookings (BillingMonths set, Confirmed or
/// CheckedIn, not yet ended) and active Virtual Office passes, whose last day is today (IST) .. today + window.</summary>
public class ExpiringBookingsService(RegalisDbContext db, ICurrentUser currentUser, IDateTimeProvider clock, ISettingService settings) : IExpiringBookingsService
{
	public async Task<ExpiringBookingsDto> GetAsync(int? locationId, int? days, int? take, CancellationToken ct = default(CancellationToken))
	{
		if (currentUser.UserType == UserType.Customer)
		{
			throw new ForbiddenException();
		}
		List<ApiError> errors = new List<ApiError>();
		if (days.HasValue && (days < 1 || days > ExpiringBookingRules.MaxWindowDays))
		{
			errors.Add(new ApiError("VALIDATION_ERROR", $"Days must be between 1 and {ExpiringBookingRules.MaxWindowDays}.", "days"));
		}
		if (take.HasValue && (take < 1 || take > ExpiringBookingRules.MaxTake))
		{
			errors.Add(new ApiError("VALIDATION_ERROR", $"Take must be between 1 and {ExpiringBookingRules.MaxTake}.", "take"));
		}
		if (errors.Count > 0)
		{
			throw new AppValidationException(errors);
		}
		int window = days ?? Math.Clamp(await settings.GetIntAsync(ExpiringBookingRules.WindowDaysKey, ExpiringBookingRules.DefaultWindowDays, ct), 1, ExpiringBookingRules.MaxWindowDays);
		int warn = Math.Max(0, await settings.GetIntAsync(ExpiringBookingRules.WarnDaysKey, ExpiringBookingRules.DefaultWarnDays, ct));
		int urgent = Math.Max(0, await settings.GetIntAsync(ExpiringBookingRules.UrgentDaysKey, ExpiringBookingRules.DefaultUrgentDays, ct));
		int count = take ?? ExpiringBookingRules.DefaultTake;

		DateTime nowUtc = clock.UtcNow;
		DateOnly today = IstClock.IstDateOf(nowUtc);
		DateOnly lastDay = today.AddDays(window);
		DateTime endLimitUtc = IstClock.ToUtc(lastDay.AddDays(1).ToDateTime(TimeOnly.MinValue));

		List<(ExpiringBookingRowDto Row, DateTime EndUtc)> rows = new List<(ExpiringBookingRowDto, DateTime)>();

		if (currentUser.HasPermission("BOOKING.VIEW"))
		{
			var bookings = await db.Bookings.AsNoTracking()
				.Where(b => b.BillingMonths != null
					&& (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn)
					&& b.EndUtc > nowUtc && b.EndUtc <= endLimitUtc
					&& b.Workspace.WorkspaceType.TypeCode != ExpiringBookingRules.MeetingRoomTypeCode
					&& (locationId == null || b.LocationId == locationId))
				.Select(b => new
				{
					b.BookingId,
					b.BookingNumber,
					b.CustomerId,
					CustomerName = b.Customer.FullName,
					TypeName = b.Workspace.WorkspaceType.TypeName,
					SpaceName = b.Workspace.WorkspaceName,
					b.StartUtc,
					b.EndUtc,
					b.LocationId
				})
				.ToListAsync(ct);
			foreach (var b in bookings)
			{
				DateOnly expiry = ExpiringBookingRules.ExpiryDateOf(b.EndUtc);
				int left = expiry.DayNumber - today.DayNumber;
				rows.Add((new ExpiringBookingRowDto("Booking", b.BookingId, b.BookingNumber, b.CustomerId, b.CustomerName, b.TypeName, b.SpaceName,
					IstClock.IstDateOf(b.StartUtc), expiry, left, ExpiringBookingRules.LevelOf(left, warn, urgent), b.LocationId), b.EndUtc));
			}
		}

		if (currentUser.HasPermission("PASS.VIEW"))
		{
			var passes = await (from p in db.CustomerPasses.AsNoTracking()
				join u in db.Users.AsNoTracking() on p.CustomerId equals u.UserId
				where p.Status == CustomerPassStatus.Active
					&& p.PassPlan.PlanCode.StartsWith(ExpiringBookingRules.VirtualOfficePlanPrefix)
					&& p.ValidTo >= today && p.ValidTo <= lastDay
					&& (locationId == null || p.LocationId == locationId)
				select new { p.CustomerPassId, p.PassNumber, p.CustomerId, u.FullName, p.PassPlan.PlanName, p.ValidFrom, p.ValidTo, p.LocationId })
				.ToListAsync(ct);
			foreach (var p in passes)
			{
				int left = p.ValidTo.DayNumber - today.DayNumber;
				rows.Add((new ExpiringBookingRowDto("Pass", p.CustomerPassId, p.PassNumber, p.CustomerId, p.FullName, ExpiringBookingRules.VirtualOfficeLabel, p.PlanName,
					p.ValidFrom, p.ValidTo, left, ExpiringBookingRules.LevelOf(left, warn, urgent), p.LocationId),
					IstClock.ToUtc(p.ValidTo.AddDays(1).ToDateTime(TimeOnly.MinValue))));
			}
		}

		List<ExpiringBookingRowDto> ordered = rows
			.OrderBy(r => r.Row.ExpiryDate)
			.ThenBy(r => r.EndUtc)
			.ThenBy(r => r.Row.Reference, StringComparer.Ordinal)
			.Select(r => r.Row)
			.ToList();
		return new ExpiringBookingsDto(today, window, warn, urgent, ordered.Count, ordered.Take(count).ToList());
	}
}
