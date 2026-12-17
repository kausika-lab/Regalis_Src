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
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services;

/// <summary>daily-booking-report kit, availability details (17 Dec 2026): which individual desks, cabins, meeting
/// rooms and Virtual Office resources are free or taken on one IST day.
///
/// "Taken" is exactly what stops a customer booking the resource, read the way <see cref="AvailabilityService" />
/// (the one availability source, Invariant 1) reads it: bookings in <see cref="Booking.OccupancyStatuses" />
/// (Confirmed, CheckedIn, and Pending holds younger than Booking.PendingHoldMinutes) plus active calendar blocks,
/// and also Completed and NoShow bookings (they only exist once a booking's time has passed, so /book never meets
/// them; counting them keeps a past day showing what was really booked, as the report's tiles count them),
/// with the half-open overlap predicate, whoever the customer is (internal and deleted accounts included). Meeting
/// rooms keep Booking.MeetingRoomGapMinutes free before and after each booking, as on /book, so that changeover is
/// not offered as free time. The day is the location's opening hours; a day the location does not open is "closed".
/// Resources: the location's active workspaces of the category; one that is not bookable, or whose status is not
/// Available, shows as "notBookable" (AvailabilityService.CheckAsync's NotBookable).
/// Virtual Office has no workspaces on Dev (it is sold as MEM-VIRTUAL-* passes); its terms active on the day are listed.
/// Read-only; nothing is stored.</summary>
public class DailyBookingAvailabilityService(RegalisDbContext db, ICurrentUser currentUser, IDateTimeProvider clock, ISettingService settings) : IDailyBookingAvailabilityService
{
	private static readonly string[] Categories = { DailyBookingReportRules.Desk, DailyBookingReportRules.Cabin, DailyBookingReportRules.MeetingRoom, DailyBookingReportRules.VirtualOffice };

	/// <summary>Booking statuses that occupy a workspace here: /book's occupancy statuses plus the kept, finished ones.</summary>
	private static readonly BookingStatus[] BusyStatuses = Booking.OccupancyStatuses.Concat(new[] { BookingStatus.Completed, BookingStatus.NoShow }).Distinct().ToArray();

	private sealed record Span(int WorkspaceId, DateTime StartUtc, DateTime EndUtc, string Kind, long? BookingId, string? BookingNumber, long? CustomerId, string? Notes);

	public async Task<DailyAvailabilityDto> GetAsync(string? date, string? category, string? from, string? to, int? locationId, CancellationToken ct = default(CancellationToken))
	{
		if (currentUser.UserType == UserType.Customer)
		{
			throw new ForbiddenException();
		}
		DateTime nowUtc = clock.UtcNow;
		DateOnly day = DailyBookingReportRules.ParseDay(date, IstClock.IstDateOf(nowUtc));
		string cat = Categories.FirstOrDefault(c => string.Equals(c, category?.Trim(), StringComparison.OrdinalIgnoreCase))
			?? throw new AppValidationException(new List<ApiError> { new ApiError("VALIDATION_ERROR", "Category must be desk, cabin, meetingRoom or virtualOffice.", "category") });
		TimeOnly? fromTime = ParseTime(from, "from");
		TimeOnly? toTime = ParseTime(to, "to");
		if (fromTime.HasValue && toTime.HasValue && fromTime.Value >= toTime.Value && toTime.Value != TimeOnly.MinValue)
		{
			throw new AppValidationException(new List<ApiError> { new ApiError("VALIDATION_ERROR", "From must be before To.", "to") });
		}

		var locations = await (from l in db.Locations.AsNoTracking()
			where l.IsActive && (locationId == (int?)null || (int?)l.LocationId == locationId)
			orderby l.LocationName
			select new { l.LocationId, l.LocationName, l.WorkingHoursStart, l.WorkingHoursEnd, l.WorkingDays }).ToListAsync(ct);
		List<int> locIds = locations.Select(l => l.LocationId).ToList();

		Dictionary<int, string> typeCodes = await db.WorkspaceTypes.AsNoTracking().IgnoreQueryFilters()
			.ToDictionaryAsync(t => t.WorkspaceTypeId, t => t.TypeCode, ct);
		List<int> typeIds = typeCodes.Where(kv => DailyBookingReportRules.CategoryOfType(kv.Value) == cat).Select(kv => kv.Key).ToList();

		var workspaces = await (from w in db.Workspaces.AsNoTracking()
			where w.IsActive && locIds.Contains(w.LocationId) && typeIds.Contains(w.WorkspaceTypeId)
			orderby w.WorkspaceCode
			select new { w.WorkspaceId, w.WorkspaceCode, w.WorkspaceName, w.LocationId, w.IsBookable, w.Status }).ToListAsync(ct);
		List<int> wsIds = workspaces.Select(w => w.WorkspaceId).ToList();

		(DateTime dayStartUtc, DateTime dayEndUtc) = DailyBookingReportRules.DayBoundsUtc(day);
		int holdMinutes = await settings.GetIntAsync("Booking.PendingHoldMinutes", 10, ct);
		DateTime holdCutoffUtc = nowUtc.AddMinutes(-holdMinutes);
		int gap = cat == DailyBookingReportRules.MeetingRoom ? await MeetingRoomRules.GapMinutesAsync(settings, ct) : 0;
		// Load a little wider than the day, so a meeting room's changeover just outside it is still seen.
		DateTime loadFrom = dayStartUtc.AddMinutes(-gap), loadTo = dayEndUtc.AddMinutes(gap);

		List<Span> spans = new List<Span>();
		if (wsIds.Count > 0)
		{
			spans.AddRange((await (from b in db.Bookings.AsNoTracking()
				where wsIds.Contains(b.WorkspaceId) && Enumerable.Contains(BusyStatuses, b.Status) && !(b.Status == BookingStatus.Pending && b.CreatedDate < holdCutoffUtc) && b.StartUtc < loadTo && loadFrom < b.EndUtc
				select new { b.WorkspaceId, b.StartUtc, b.EndUtc, b.Status, b.BookingId, b.BookingNumber, b.CustomerId }).ToListAsync(ct))
				.Select(b => new Span(b.WorkspaceId, b.StartUtc, b.EndUtc, b.Status == BookingStatus.Pending ? "hold" : "booking", b.BookingId, b.BookingNumber, b.CustomerId, null)));
			spans.AddRange((await (from k in db.WorkspaceBlocks.AsNoTracking()
				where wsIds.Contains(k.WorkspaceId) && k.IsActive && k.StartUtc < loadTo && loadFrom < k.EndUtc
				select new { k.WorkspaceId, k.StartUtc, k.EndUtc, k.ReasonNotes, k.BlockReason }).ToListAsync(ct))
				.Select(k => new Span(k.WorkspaceId, k.StartUtc, k.EndUtc, "block", null, null, null, string.IsNullOrWhiteSpace(k.ReasonNotes) ? k.BlockReason.ToString() : k.ReasonNotes)));
		}

		// Customer names in their own query (deleted and staff accounts included, flagged).
		List<long> custIds = spans.Where(s => s.CustomerId.HasValue).Select(s => s.CustomerId!.Value).Distinct().ToList();
		var users = custIds.Count == 0 ? new Dictionary<long, (string Name, UserType Type, bool Deleted)>() :
			(await db.Users.AsNoTracking().IgnoreQueryFilters().Where(u => custIds.Contains(u.UserId))
				.Select(u => new { u.UserId, u.FullName, u.UserType, u.IsDeleted }).ToListAsync(ct))
				.ToDictionary(u => u.UserId, u => (u.FullName, u.UserType, u.IsDeleted));

		List<DailyAvailabilityResourceDto> resources = new List<DailyAvailabilityResourceDto>();
		foreach (var w in workspaces)
		{
			var loc = locations.First(l => l.LocationId == w.LocationId);
			DateTime openUtc = IstClock.ToUtc(day.ToDateTime(loc.WorkingHoursStart));
			DateTime closeUtc = IstClock.ToUtc(day.ToDateTime(loc.WorkingHoursEnd));
			bool openDay = (loc.WorkingDays ?? string.Empty).Split(',').Select(x => x.Trim().ToUpperInvariant()).Contains(day.DayOfWeek.ToString().Substring(0, 3).ToUpperInvariant())
				&& loc.WorkingHoursEnd > loc.WorkingHoursStart;
			string? note = cat == DailyBookingReportRules.Desk && MonthlyTerm.IsHotDesk(w.WorkspaceName)
				? "Hot desks are not sold by the month, so the monthly picker on /book always lists them as Booked."
				: null;

			List<DailyAvailabilityBusyDto> busy = spans.Where(s => s.WorkspaceId == w.WorkspaceId && s.StartUtc < closeUtc && openUtc < s.EndUtc)
				.OrderBy(s => s.StartUtc)
				.Select(s => ToBusy(s, openUtc, closeUtc, users))
				.ToList();

			// The window the status is judged on: the opening hours, narrowed by From / To.
			DateTime winFrom = fromTime.HasValue ? Max(openUtc, IstClock.ToUtc(day.ToDateTime(fromTime.Value))) : openUtc;
			DateTime winTo = toTime.HasValue ? Min(closeUtc, toTime.Value == TimeOnly.MinValue ? dayEndUtc : IstClock.ToUtc(day.ToDateTime(toTime.Value))) : closeUtc;

			string status;
			List<DailyAvailabilityRangeDto> free = new List<DailyAvailabilityRangeDto>();
			if (!openDay)
			{
				status = "closed";
			}
			else if (!w.IsBookable || w.Status != WorkspaceStatus.Available)
			{
				status = "notBookable";
				note = w.Status == WorkspaceStatus.Available ? "Not bookable." : $"Not bookable ({w.Status}).";
			}
			else if (winTo <= winFrom)
			{
				status = "closed";
				note = "The chosen times are outside the opening hours.";
			}
			else
			{
				// Busy spans, widened by the meeting-room changeover, merged; free = window minus busy.
				List<(DateTime S, DateTime E)> taken = spans.Where(s => s.WorkspaceId == w.WorkspaceId)
					.Select(s => (S: s.StartUtc.AddMinutes(-gap), E: s.EndUtc.AddMinutes(gap)))
					.Where(x => x.S < winTo && winFrom < x.E)
					.OrderBy(x => x.S).ToList();
				DateTime cursor = winFrom;
				foreach (var (s, e) in taken)
				{
					if (s > cursor) free.Add(Range(cursor, Min(s, winTo)));
					if (e > cursor) cursor = e;
					if (cursor >= winTo) break;
				}
				if (cursor < winTo) free.Add(Range(cursor, winTo));
				status = taken.Count == 0 ? "available" : (free.Count == 0 ? "booked" : "partly");
			}
			resources.Add(new DailyAvailabilityResourceDto(w.WorkspaceId, w.WorkspaceCode, w.WorkspaceName, w.LocationId, loc.LocationName,
				Hm(loc.WorkingHoursStart), Hm(loc.WorkingHoursEnd), status, free, busy, note));
		}

		// Virtual Office terms (passes) active on the day: real occupancy, so internal and deleted accounts included.
		List<DailyAvailabilityTermDto> terms = new List<DailyAvailabilityTermDto>();
		int passesWithoutResource = 0;
		if (cat != DailyBookingReportRules.MeetingRoom)
		{
			Dictionary<int, (string Code, string Name)> plans = (await db.PassPlans.AsNoTracking().IgnoreQueryFilters()
				.Select(p => new { p.PassPlanId, p.PlanCode, p.PlanName }).ToListAsync(ct))
				.ToDictionary(p => p.PassPlanId, p => (p.PlanCode, p.PlanName));
			List<int> planIds = plans.Where(kv => DailyBookingReportRules.CategoryOfPlan(kv.Value.Code) == cat).Select(kv => kv.Key).ToList();
			if (planIds.Count > 0)
			{
				var passes = await (from p in db.CustomerPasses.AsNoTracking()
					where planIds.Contains(p.PassPlanId) && locIds.Contains(p.LocationId)
						&& (p.Status == CustomerPassStatus.Active || p.Status == CustomerPassStatus.Used || (p.Status == CustomerPassStatus.Expired && p.AmountPaid >= p.TotalAmount))
						&& p.ValidFrom <= day && day <= p.ValidTo
					orderby p.ValidTo, p.PassNumber
					select new { p.CustomerPassId, p.PassNumber, p.CustomerId, p.PassPlanId, p.ValidFrom, p.ValidTo, p.Status }).ToListAsync(ct);
				if (cat == DailyBookingReportRules.VirtualOffice)
				{
					List<long> pc = passes.Select(p => p.CustomerId).Distinct().ToList();
					var names = (await db.Users.AsNoTracking().IgnoreQueryFilters().Where(u => pc.Contains(u.UserId))
						.Select(u => new { u.UserId, u.FullName, u.UserType, u.IsDeleted }).ToListAsync(ct)).ToDictionary(u => u.UserId);
					terms = passes.Select(p =>
					{
						names.TryGetValue(p.CustomerId, out var u);
						string? flag = u == null ? null : (u.IsDeleted ? "Deleted account" : (u.UserType != UserType.Customer ? "Internal" : null));
						return new DailyAvailabilityTermDto(p.CustomerPassId, p.PassNumber, u?.FullName ?? "Unknown customer", plans[p.PassPlanId].Name, p.ValidFrom, p.ValidTo, p.Status.ToString(), flag);
					}).ToList();
				}
				else
				{
					passesWithoutResource = passes.Count;
				}
			}
		}

		var summary = new DailyAvailabilitySummaryDto(resources.Count,
			resources.Count(r => r.Status == "available"), resources.Count(r => r.Status == "partly"), resources.Count(r => r.Status == "booked"),
			resources.Count(r => r.Status == "notBookable"), resources.Count(r => r.Status == "closed"));
		return new DailyAvailabilityDto(day, cat, locationId, fromTime.HasValue ? Hm(fromTime.Value) : null, toTime.HasValue ? Hm(toTime.Value) : null,
			summary, resources, terms, passesWithoutResource, gap, nowUtc);
	}

	private static DailyAvailabilityBusyDto ToBusy(Span s, DateTime openUtc, DateTime closeUtc, Dictionary<long, (string Name, UserType Type, bool Deleted)> users)
	{
		DateTime a = Max(s.StartUtc, openUtc), b = Min(s.EndUtc, closeUtc);
		bool whole = s.StartUtc <= openUtc && s.EndUtc >= closeUtc;
		string? name = null, note = s.Notes;
		if (s.CustomerId.HasValue && users.TryGetValue(s.CustomerId.Value, out var u))
		{
			name = u.Name;
			string? flag = u.Deleted ? "deleted account" : (u.Type != UserType.Customer ? "internal booking" : null);
			if (flag != null) note = flag;
		}
		string who = s.Kind switch
		{
			"block" => "Blocked",
			"hold" => "Payment pending",
			_ => name ?? "Unknown customer",
		};
		return new DailyAvailabilityBusyDto(s.Kind, Hm(a), Hm(b), s.StartUtc, s.EndUtc, whole, s.BookingId, s.BookingNumber, who, name, note);
	}

	private static TimeOnly? ParseTime(string? value, string field)
	{
		if (string.IsNullOrWhiteSpace(value)) return null;
		if (TimeOnly.TryParseExact(value.Trim(), "HH:mm", CultureInfo.InvariantCulture, DateTimeStyles.None, out TimeOnly t)) return t;
		if (value.Trim() == "24:00") return TimeOnly.MinValue;
		throw new AppValidationException(new List<ApiError> { new ApiError("VALIDATION_ERROR", "Times must be HH:mm (24-hour).", field) });
	}

	private static DailyAvailabilityRangeDto Range(DateTime a, DateTime b) => new DailyAvailabilityRangeDto(Hm(a), Hm(b));
	private static string Hm(DateTime utc) => IstClock.ToIst(utc).ToString("HH:mm", CultureInfo.InvariantCulture);
	private static string Hm(TimeOnly t) => t.ToString("HH:mm", CultureInfo.InvariantCulture);
	private static DateTime Max(DateTime a, DateTime b) => a > b ? a : b;
	private static DateTime Min(DateTime a, DateTime b) => a < b ? a : b;
}
