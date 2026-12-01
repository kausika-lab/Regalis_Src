using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Data.Common;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Bookings.BookingPopups;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.BookingPopups;

/// <summary>
/// booking-start-end-popup kit (1 Dec 2026). The Customer Portal's informational pop-ups
/// "Your Booking Has Started!" and "Your Booking Has Ended!".
///
/// What counts as a booking (all workspace booking types):
///   TRN_Booking       desk (hot / dedicated), cabin, meeting room, virtual office workspace bookings: the stored
///                     StartUtc / EndUtc, which are the actual slot times (meeting rooms) or the centre's opening /
///                     closing times the booking engine wrote for day and month bookings.
///                     Statuses: Confirmed, CheckedIn, Completed (pay-later and admin bookings are Confirmed, so they
///                     count). Not: Pending (unpaid hold), Cancelled, Expired (lapsed hold), NoShow.
///   TRN_CustomerPass  day passes, monthly memberships (hot desk, dedicated desk, cabin, virtual office plans). Only
///                     dates are stored: start = ValidFrom at the centre's opening time (IST), end = ValidTo at its
///                     closing time (IST); no opening time -> 00:00, no closing time after the opening time -> the end
///                     of that day. Statuses: Active, Used, and Expired when paid in full (the hold sweeper also
///                     expires unpaid pay-later passes). Not: AwaitingPayment, Cancelled.
///   Soft-deleted rows never count (the global query filter).
///
/// When a pop-up is due:
///   Started  start reached and end not reached, and not seen. A start the customer missed shows on the next visit
///            only while the booking is still running.
///   Ended    end reached at most Booking.PopupEndedShowDays (MST_AppSetting, 7) days ago, and not seen. Older ones
///            are never shown; nothing is written for them (the window rule excludes them).
///   Both can never be due together (now &lt; end versus now &gt;= end).
///
/// "Seen" is one insert-only row in TRN_BookingPopupSeen (unmapped in the EF model; read and written with SQL), so a
/// pop-up shows once per booking across sign-ins and devices. A UI flag: no TRN_AuditLog row.
/// </summary>
public class BookingPopupService(RegalisDbContext db, ICurrentUser currentUser, IDateTimeProvider clock, ISettingService settings) : IBookingPopupService
{
	public const string EndedShowDaysKey = "Booking.PopupEndedShowDays";

	private const byte SourceBooking = 1;
	private const byte SourcePass = 2;
	private const byte KindStarted = 1;
	private const byte KindEnded = 2;
	private const byte OriginCustomer = 1;

	private static readonly BookingStatus[] BookingStatuses =
	{
		BookingStatus.Confirmed,
		BookingStatus.CheckedIn,
		BookingStatus.Completed
	};

	private sealed record SeenRow(byte SourceType, long SourceId, byte Kind);

	private sealed record Window(byte SourceType, long Id, string? Reference, string Name, string? TypeName, DateTime StartUtc, DateTime EndUtc);

	public async Task<BookingPopupsDto> GetDueAsync(CancellationToken ct = default(CancellationToken))
	{
		long me = RequireCustomer();
		DateTime now = Utc(clock.UtcNow);
		int days = Math.Max(0, await settings.GetIntAsync(EndedShowDaysKey, 7, ct));
		DateTime oldestEnd = now.AddDays(-days);
		DateTime horizon = now.AddHours(24);

		List<Window> windows = new List<Window>();
		windows.AddRange(await BookingWindowsAsync(me, null, oldestEnd, horizon, ct));
		windows.AddRange(await PassWindowsAsync(me, null, oldestEnd, horizon, ct));

		HashSet<(byte, long, byte)> seen = await SeenAsync(windows, ct);
		List<BookingPopupDto> items = new List<BookingPopupDto>();
		DateTime? next = null;
		foreach (Window w in windows)
		{
			if (w.StartUtc <= now && now < w.EndUtc && !seen.Contains((w.SourceType, w.Id, KindStarted)))
			{
				items.Add(ToDto(w, KindStarted));
			}
			if (w.EndUtc <= now && w.EndUtc > oldestEnd && !seen.Contains((w.SourceType, w.Id, KindEnded)))
			{
				items.Add(ToDto(w, KindEnded));
			}
			foreach (DateTime t in new[] { w.StartUtc, w.EndUtc })
			{
				if (t > now && t <= horizon && (next == null || t < next))
				{
					next = t;
				}
			}
		}
		List<BookingPopupDto> ordered = items
			.OrderBy(i => i.AtUtc)
			.ThenBy(i => i.Source)
			.ThenBy(i => i.BookingId)
			.ToList();
		return new BookingPopupsDto(ordered, now, next);
	}

	public async Task<BookingPopupSeenDto> MarkSeenAsync(BookingPopupSeenRequest request, CancellationToken ct = default(CancellationToken))
	{
		long me = RequireCustomer();
		if (request == null)
		{
			throw new AppValidationException(new[] { new ApiError("VALIDATION_ERROR", "A request body is required.") });
		}
		string sourceText = string.IsNullOrWhiteSpace(request.Source) ? "booking" : request.Source.Trim().ToLowerInvariant();
		string kindText = (request.Kind ?? string.Empty).Trim().ToLowerInvariant();
		List<ApiError> errors = new List<ApiError>();
		if (sourceText != "booking" && sourceText != "pass")
		{
			errors.Add(new ApiError("VALIDATION_ERROR", "Source must be 'booking' or 'pass'.", "source"));
		}
		if (kindText != "started" && kindText != "ended")
		{
			errors.Add(new ApiError("VALIDATION_ERROR", "Kind must be 'started' or 'ended'.", "kind"));
		}
		if (request.BookingId <= 0)
		{
			errors.Add(new ApiError("VALIDATION_ERROR", "BookingId is required.", "bookingId"));
		}
		if (errors.Count > 0)
		{
			throw new AppValidationException(errors);
		}
		byte source = sourceText == "pass" ? SourcePass : SourceBooking;
		byte kind = kindText == "ended" ? KindEnded : KindStarted;

		// The caller's own row only (any status): another customer's id is simply not found.
		Window? w = source == SourceBooking
			? (await BookingWindowsAsync(me, request.BookingId, null, null, ct)).FirstOrDefault()
			: (await PassWindowsAsync(me, request.BookingId, null, null, ct)).FirstOrDefault();
		if (w == null)
		{
			throw new NotFoundException(source == SourceBooking ? "Booking" : "Pass", request.BookingId);
		}
		DateTime now = Utc(clock.UtcNow);
		if ((kind == KindStarted ? w.StartUtc : w.EndUtc) > now)
		{
			throw new BusinessRuleException(kind == KindStarted ? "This booking has not started yet." : "This booking has not ended yet.", "BOOKING_POPUP_NOT_DUE");
		}
		try
		{
			await db.Database.ExecuteSqlInterpolatedAsync(
				$@"INSERT INTO dbo.TRN_BookingPopupSeen (CustomerId, SourceType, SourceId, Kind, Origin, SeenUtc)
SELECT {me}, {source}, {w.Id}, {kind}, {OriginCustomer}, {now}
WHERE NOT EXISTS (SELECT 1 FROM dbo.TRN_BookingPopupSeen WITH (UPDLOCK, HOLDLOCK)
                  WHERE SourceType = {source} AND SourceId = {w.Id} AND Kind = {kind})", ct);
		}
		catch (DbException ex) when (IsDuplicateKey(ex))
		{
			// Two tabs pressed OK at the same moment: the other one recorded it.
		}
		return new BookingPopupSeenDto(sourceText, w.Id, kindText, Seen: true);
	}

	private long RequireCustomer()
	{
		if (!currentUser.IsAuthenticated || currentUser.UserType != UserType.Customer)
		{
			throw new ForbiddenException("Booking messages are for customer accounts only.");
		}
		return currentUser.UserId;
	}

	/// <summary>The caller's bookings in the counted statuses (or one booking in any status when <paramref name="id"/> is
	/// given) whose times touch [oldestEnd, horizon].</summary>
	private async Task<List<Window>> BookingWindowsAsync(long me, long? id, DateTime? oldestEnd, DateTime? horizon, CancellationToken ct)
	{
		var query = db.Bookings.AsNoTracking().Where(b => b.CustomerId == me);
		if (id.HasValue)
		{
			query = query.Where(b => b.BookingId == id.Value);
		}
		else
		{
			DateTime lo = oldestEnd!.Value;
			DateTime hi = horizon!.Value;
			query = query.Where(b => BookingStatuses.Contains(b.Status) && b.StartUtc <= hi && b.EndUtc > lo);
		}
		var rows = await query
			.Select(b => new { b.BookingId, b.BookingNumber, b.WorkspaceId, b.WorkspaceTypeId, b.StartUtc, b.EndUtc })
			.ToListAsync(ct);
		if (rows.Count == 0)
		{
			return new List<Window>();
		}
		// Names in separate queries: IgnoreQueryFilters in the booking query would also drop the booking filters.
		List<int> wsIds = rows.Select(r => r.WorkspaceId).Distinct().ToList();
		List<int> typeIds = rows.Select(r => r.WorkspaceTypeId).Distinct().ToList();
		var workspaces = await db.Workspaces.AsNoTracking().IgnoreQueryFilters()
			.Where(x => wsIds.Contains(x.WorkspaceId))
			.Select(x => new { x.WorkspaceId, x.WorkspaceName })
			.ToDictionaryAsync(x => x.WorkspaceId, x => x.WorkspaceName, ct);
		var types = await db.WorkspaceTypes.AsNoTracking().IgnoreQueryFilters()
			.Where(x => typeIds.Contains(x.WorkspaceTypeId))
			.Select(x => new { x.WorkspaceTypeId, x.TypeName })
			.ToDictionaryAsync(x => x.WorkspaceTypeId, x => x.TypeName, ct);
		return rows.Select(r => new Window(
				SourceBooking,
				r.BookingId,
				r.BookingNumber,
				workspaces.TryGetValue(r.WorkspaceId, out string? n) && !string.IsNullOrWhiteSpace(n) ? n : "Your workspace",
				types.TryGetValue(r.WorkspaceTypeId, out string? t) ? t : null,
				Utc(r.StartUtc),
				Utc(r.EndUtc)))
			.ToList();
	}

	/// <summary>The caller's passes in the counted statuses (or one pass in any status when <paramref name="id"/> is
	/// given) whose dates can touch [oldestEnd, horizon]; times from the centre's working hours.</summary>
	private async Task<List<Window>> PassWindowsAsync(long me, long? id, DateTime? oldestEnd, DateTime? horizon, CancellationToken ct)
	{
		var query = db.CustomerPasses.AsNoTracking().Where(p => p.CustomerId == me);
		if (id.HasValue)
		{
			query = query.Where(p => p.CustomerPassId == id.Value);
		}
		else
		{
			// One day of slack each side for the IST date / working-hours arithmetic; the exact test is below.
			DateOnly lo = IstClock.IstDateOf(oldestEnd!.Value).AddDays(-1);
			DateOnly hi = IstClock.IstDateOf(horizon!.Value).AddDays(1);
			query = query.Where(p =>
				(p.Status == CustomerPassStatus.Active
				 || p.Status == CustomerPassStatus.Used
				 || (p.Status == CustomerPassStatus.Expired && p.AmountPaid >= p.TotalAmount))
				&& p.ValidFrom <= hi && p.ValidTo >= lo);
		}
		var rows = await query
			.Select(p => new { p.CustomerPassId, p.PassNumber, p.PassPlanId, p.PassType, p.LocationId, p.ValidFrom, p.ValidTo })
			.ToListAsync(ct);
		if (rows.Count == 0)
		{
			return new List<Window>();
		}
		List<int> planIds = rows.Select(r => r.PassPlanId).Distinct().ToList();
		List<int> locIds = rows.Select(r => r.LocationId).Distinct().ToList();
		var plans = await db.PassPlans.AsNoTracking().IgnoreQueryFilters()
			.Where(x => planIds.Contains(x.PassPlanId))
			.Select(x => new { x.PassPlanId, x.PlanName })
			.ToDictionaryAsync(x => x.PassPlanId, x => x.PlanName, ct);
		var hours = await db.Locations.AsNoTracking().IgnoreQueryFilters()
			.Where(x => locIds.Contains(x.LocationId))
			.Select(x => new { x.LocationId, x.WorkingHoursStart, x.WorkingHoursEnd })
			.ToDictionaryAsync(x => x.LocationId, ct);
		List<Window> list = new List<Window>();
		foreach (var r in rows)
		{
			TimeOnly? open = null;
			TimeOnly? close = null;
			if (hours.TryGetValue(r.LocationId, out var h))
			{
				open = h.WorkingHoursStart;
				close = h.WorkingHoursEnd;
			}
			(DateTime s, DateTime e) = PassTimes(r.ValidFrom, r.ValidTo, open, close);
			list.Add(new Window(
				SourcePass,
				r.CustomerPassId,
				r.PassNumber,
				plans.TryGetValue(r.PassPlanId, out string? n) && !string.IsNullOrWhiteSpace(n) ? n : (r.PassType == PassType.DayPass ? "Day Pass" : "Monthly Pass"),
				r.PassType == PassType.DayPass ? "Day Pass" : "Monthly Pass",
				s,
				e));
		}
		return list;
	}

	/// <summary>Pass start / end in UTC. Same rule as the release settling in the migration:
	/// start = ValidFrom at the opening time (00:00 when unknown); end = ValidTo at the closing time, or the end of
	/// ValidTo (next day 00:00) when there is no closing time after the opening time. IST is UTC+05:30.</summary>
	public static (DateTime StartUtc, DateTime EndUtc) PassTimes(DateOnly validFrom, DateOnly validTo, TimeOnly? open, TimeOnly? close)
	{
		TimeOnly o = open ?? TimeOnly.MinValue;
		DateTime startIst = validFrom.ToDateTime(o);
		DateTime endIst = (close.HasValue && close.Value > o)
			? validTo.ToDateTime(close.Value)
			: validTo.AddDays(1).ToDateTime(TimeOnly.MinValue);
		return (Utc(IstClock.ToUtc(startIst)), Utc(IstClock.ToUtc(endIst)));
	}

	private async Task<HashSet<(byte, long, byte)>> SeenAsync(List<Window> windows, CancellationToken ct)
	{
		HashSet<(byte, long, byte)> set = new HashSet<(byte, long, byte)>();
		foreach (byte st in new[] { SourceBooking, SourcePass })
		{
			List<long> ids = windows.Where(w => w.SourceType == st).Select(w => w.Id).Distinct().ToList();
			// Batches of numeric ids (no user text in the SQL).
			for (int i = 0; i < ids.Count; i += 500)
			{
				string list = string.Join(",", ids.Skip(i).Take(500));
				List<SeenRow> rows = await db.Database
					.SqlQueryRaw<SeenRow>($"SELECT SourceType, SourceId, Kind FROM dbo.TRN_BookingPopupSeen WHERE SourceType = {st} AND SourceId IN ({list})")
					.ToListAsync(ct);
				foreach (SeenRow r in rows)
				{
					set.Add((r.SourceType, r.SourceId, r.Kind));
				}
			}
		}
		return set;
	}

	private static BookingPopupDto ToDto(Window w, byte kind) => new BookingPopupDto(
		w.SourceType == SourcePass ? "pass" : "booking",
		w.Id,
		kind == KindEnded ? "ended" : "started",
		w.Reference,
		w.Name,
		w.TypeName,
		kind == KindEnded ? w.EndUtc : w.StartUtc,
		w.StartUtc,
		w.EndUtc);

	// SQL Server 2601 / 2627 (duplicate key), read without a compile-time reference to Microsoft.Data.SqlClient.
	private static bool IsDuplicateKey(DbException ex) =>
		ex.GetType().GetProperty("Number")?.GetValue(ex) is int n && (n == 2601 || n == 2627);

	private static DateTime Utc(DateTime d) => d.Kind == DateTimeKind.Utc ? d : DateTime.SpecifyKind(d, DateTimeKind.Utc);
}
