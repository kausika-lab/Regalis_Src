using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Reporting;
using Regalis.Domain.Entities.Booking;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting.Analytics;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services;

/// <summary>daily-booking-report kit (17 Dec 2026): which records count on the Daily Booking Report, in one place.
/// <list type="bullet">
/// <item>Booking statuses: <see cref="BookingRules.Kept" /> (Reports &amp; Analysis: Confirmed, CheckedIn, Completed,
/// NoShow). Pending holds, Expired holds and Cancelled bookings are not bookings. Payment status is not looked at.</item>
/// <item>A booking is active on a day by the one-calendar overlap predicate <c>StartUtc &lt; dayEnd AND dayStart &lt; EndUtc</c>,
/// the day being the IST calendar day (half-open: a booking ending at IST midnight is not counted on the next day).</item>
/// <item>Booking category: the booking's own WorkspaceTypeId, by MST_WorkspaceType.TypeCode.</item>
/// <item>A pass is active on a day when ValidFrom &lt;= day &lt;= ValidTo (IST days) and it is held for real as the booking
/// start/end pop-ups decide it: Active, Used, or Expired and fully paid. AwaitingPayment and Cancelled are left out.</item>
/// <item>Pass category: by plan code prefix (<see cref="CategoryOfPlan" />).</item>
/// <item>A pass that has a counted booking of its own on the day (TRN_Booking.CustomerPassId) is not counted again:
/// the booking already counts that use.</item>
/// <item>Internal bookings and passes (customer is a staff account) are left out by default: <see cref="BookingRules.ExcludeInternal" />.</item>
/// </list></summary>
public static class DailyBookingReportRules
{
	public const string DeskTypeCode = "DESK";
	public const string CabinTypeCode = "CABIN";
	public const string MeetingRoomTypeCode = "MEETING_ROOM";
	public const string VirtualOfficeTypeCode = "VIRTUAL_WORKSPACE";

	public const string Desk = "desk";
	public const string Cabin = "cabin";
	public const string MeetingRoom = "meetingRoom";
	public const string VirtualOffice = "virtualOffice";
	public const string Other = "other";

	/// <summary>Earliest and latest day the report accepts (a guard against typing errors, not a business rule).</summary>
	public static readonly DateOnly MinDate = new DateOnly(2000, 1, 1);
	public static readonly DateOnly MaxDate = new DateOnly(2100, 12, 31);

	/// <summary>The UTC bounds of one IST calendar day, half-open [start, end).</summary>
	public static (DateTime StartUtc, DateTime EndUtc) DayBoundsUtc(DateOnly istDay)
	{
		return (IstClock.ToUtc(istDay.ToDateTime(TimeOnly.MinValue)), IstClock.ToUtc(istDay.AddDays(1).ToDateTime(TimeOnly.MinValue)));
	}

	/// <summary>The report's date parameter: yyyy-MM-dd between <see cref="MinDate" /> and <see cref="MaxDate" />;
	/// <paramref name="todayIst" /> when empty. Anything else is a 400 on the "date" field.</summary>
	public static DateOnly ParseDay(string? date, DateOnly todayIst)
	{
		if (string.IsNullOrWhiteSpace(date))
		{
			return todayIst;
		}
		if (!DateOnly.TryParseExact(date.Trim(), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out DateOnly day))
		{
			throw new AppValidationException(new List<ApiError> { new ApiError("VALIDATION_ERROR", "Date must be a day in the form yyyy-MM-dd.", "date") });
		}
		if (day < MinDate || day > MaxDate)
		{
			throw new AppValidationException(new List<ApiError> { new ApiError("VALIDATION_ERROR", "Date must be between 2000-01-01 and 2100-12-31.", "date") });
		}
		return day;
	}

	public static string CategoryOfType(string? typeCode)
	{
		return (typeCode ?? string.Empty).Trim().ToUpperInvariant() switch
		{
			DeskTypeCode => Desk,
			CabinTypeCode => Cabin,
			MeetingRoomTypeCode => MeetingRoom,
			VirtualOfficeTypeCode => VirtualOffice,
			_ => Other,
		};
	}

	/// <summary>Plan code -> category, by the plan codes the catalogue uses: DAYPASS-* (desk day passes),
	/// MEM-HOT-* (open / hot desk), MEM-DEDICATED-* (dedicated desk), MEM-CABIN* (cabins),
	/// MEM-VIRTUAL-* (<see cref="ExpiringBookingRules.VirtualOfficePlanPrefix" />). Anything else is Other.</summary>
	public static string CategoryOfPlan(string? planCode)
	{
		string code = (planCode ?? string.Empty).Trim().ToUpperInvariant();
		if (code.StartsWith(ExpiringBookingRules.VirtualOfficePlanPrefix, StringComparison.Ordinal)) return VirtualOffice;
		if (code.StartsWith("DAYPASS-", StringComparison.Ordinal) || code.StartsWith("MEM-HOT-", StringComparison.Ordinal) || code.StartsWith("MEM-DEDICATED-", StringComparison.Ordinal)) return Desk;
		if (code.StartsWith("MEM-CABIN", StringComparison.Ordinal)) return Cabin;
		return Other;
	}
}

/// <summary>daily-booking-report kit: read-only counts for one IST day. See <see cref="DailyBookingReportRules" />.</summary>
public class DailyBookingReportService(RegalisDbContext db, ICurrentUser currentUser, IDateTimeProvider clock) : IDailyBookingReportService
{
	public async Task<DailyBookingReportDto> GetAsync(string? date, int? locationId, bool includeInternal, CancellationToken ct = default(CancellationToken))
	{
		if (currentUser.UserType == UserType.Customer)
		{
			throw new ForbiddenException();
		}
		DateTime nowUtc = clock.UtcNow;
		DateOnly todayIst = IstClock.IstDateOf(nowUtc);
		DateOnly day = DailyBookingReportRules.ParseDay(date, todayIst);
		(DateTime dayStartUtc, DateTime dayEndUtc) = DailyBookingReportRules.DayBoundsUtc(day);

		// Bookings active on the day, counted per workspace type in SQL.
		IQueryable<Booking> bookings = from b in db.Bookings.AsNoTracking()
			where Enumerable.Contains(BookingRules.Kept, b.Status) && b.StartUtc < dayEndUtc && dayStartUtc < b.EndUtc && (locationId == (int?)null || (int?)b.LocationId == locationId)
			select b;
		if (!includeInternal)
		{
			bookings = BookingRules.ExcludeInternal(bookings);
		}
		var perType = await (from b in bookings
			group b by b.WorkspaceTypeId into g
			select new
			{
				TypeId = g.Key,
				Count = g.Count()
			}).ToListAsync(ct);

		// Type codes and plan codes in their own queries, so a soft-deleted type or plan still maps its old rows.
		Dictionary<int, string> typeCodes = await db.WorkspaceTypes.AsNoTracking().IgnoreQueryFilters()
			.ToDictionaryAsync(t => t.WorkspaceTypeId, t => t.TypeCode, ct);
		Dictionary<int, string> planCodes = await db.PassPlans.AsNoTracking().IgnoreQueryFilters()
			.ToDictionaryAsync(p => p.PassPlanId, p => p.PlanCode, ct);

		// Passes covering the day, counted per plan in SQL. A pass whose own counted booking covers the day is left
		// out, so one use is never counted twice.
		IQueryable<CustomerPass> passes = from p in db.CustomerPasses.AsNoTracking()
			where (p.Status == CustomerPassStatus.Active || p.Status == CustomerPassStatus.Used || (p.Status == CustomerPassStatus.Expired && p.AmountPaid >= p.TotalAmount))
				&& p.ValidFrom <= day && day <= p.ValidTo
				&& (locationId == (int?)null || (int?)p.LocationId == locationId)
				&& !db.Bookings.Any(b => b.CustomerPassId == (long?)p.CustomerPassId && Enumerable.Contains(BookingRules.Kept, b.Status) && b.StartUtc < dayEndUtc && dayStartUtc < b.EndUtc)
			select p;
		if (!includeInternal)
		{
			passes = passes.Where(p => db.Users.Any(u => u.UserId == p.CustomerId && u.UserType == UserType.Customer));
		}
		var perPlan = await (from p in passes
			group p by p.PassPlanId into g
			select new
			{
				PlanId = g.Key,
				Count = g.Count()
			}).ToListAsync(ct);

		Dictionary<string, int> booked = new Dictionary<string, int>();
		Dictionary<string, int> passed = new Dictionary<string, int>();
		foreach (var row in perType)
		{
			string category = DailyBookingReportRules.CategoryOfType(typeCodes.TryGetValue(row.TypeId, out string? c) ? c : null);
			booked[category] = booked.GetValueOrDefault(category) + row.Count;
		}
		foreach (var row in perPlan)
		{
			string category = DailyBookingReportRules.CategoryOfPlan(planCodes.TryGetValue(row.PlanId, out string? c) ? c : null);
			passed[category] = passed.GetValueOrDefault(category) + row.Count;
		}
		int B(string k) => booked.GetValueOrDefault(k);
		int P(string k) => passed.GetValueOrDefault(k);
		const string D = DailyBookingReportRules.Desk, C = DailyBookingReportRules.Cabin, M = DailyBookingReportRules.MeetingRoom, V = DailyBookingReportRules.VirtualOffice, O = DailyBookingReportRules.Other;
		// No pass plan maps to Meeting Room; were one ever added it would land in Other via CategoryOfPlan.
		int desk = B(D) + P(D), cabin = B(C) + P(C), meeting = B(M), virtualOffice = B(V) + P(V), other = B(O) + P(O);
		int total = desk + cabin + meeting + virtualOffice + other;
		return new DailyBookingReportDto(day, todayIst, locationId, includeInternal, total,
			desk, B(D), P(D), cabin, B(C), P(C), meeting, virtualOffice, B(V), P(V), other, B(O), P(O), nowUtc);
	}
}
