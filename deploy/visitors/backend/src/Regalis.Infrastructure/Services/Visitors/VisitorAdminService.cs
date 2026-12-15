using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using ClosedXML.Excel;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Visitors;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Entities.Visitors;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.BackgroundJobs;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>Admin portal: the reception screen (3), door 1 (4), the code (5), the record (7), the log (11), settings (12).</summary>
public class VisitorAdminService(VisitorEngine engine, ICurrentUser user) : IVisitorAdminService
{
	private Persistence.RegalisDbContext Db => engine.Db;
	private DateTime Now => engine.Now;
	private string Me => user.FullName ?? user.Email ?? "the desk";

	private static BusinessRuleException Rule(string message, string code = "VISITOR_RULE") => new(message, code);

	private static AppValidationException Field(string field, string message) =>
		new(new List<ApiError> { new ApiError("VALIDATION_ERROR", message, field) });

	private async Task<VisitorVisit> VisitAsync(long id, CancellationToken ct) =>
		await Db.Set<VisitorVisit>().FirstOrDefaultAsync(v => v.VisitId == id, ct) ?? throw new NotFoundException("Visit", id);

	private async Task<VisitorRowDto> RowAsync(VisitorVisit v, CancellationToken ct) => (await engine.RowsAsync(new List<VisitorVisit> { v }, ct)).Single();

	// ---- 3 Reception Today ------------------------------------------------------------------------

	public async Task<VisitorTodayDto> TodayAsync(CancellationToken ct = default)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		DateTime today = engine.TodayIst;
		DateTime yesterday = today.AddDays(-1);
		DateTime dayStartUtc = IstClock.ToUtc(today);
		DateTime dayEndUtc = VisitorEngine.EndOfIstDayUtc(today);
		List<VisitorVisit> visits = await Db.Set<VisitorVisit>().AsNoTracking()
			.Where(v => v.VisitDate == today || v.State == VisitState.Arrived || (v.DepartedUtc >= dayStartUtc && v.DepartedUtc < dayEndUtc))
			.ToListAsync(ct);
		List<VisitorRowDto> rows = await engine.RowsAsync(visits, ct);
		Dictionary<long, VisitorVisit> byId = visits.ToDictionary(v => v.VisitId);
		List<VisitorRowDto> waiting = rows.Where(r => r.State == (byte)VisitState.Waiting && r.VisitDate == today).OrderBy(r => r.CreatedUtc).ToList();
		List<VisitorRowDto> inside = rows.Where(r => r.State == (byte)VisitState.Arrived).OrderBy(r => r.ArrivedUtc).ToList();
		List<VisitorRowDto> expected = rows.Where(r => r.State == (byte)VisitState.Expected && r.VisitDate == today).OrderBy(r => r.ExpectedUtc).ToList();

		List<VisitorVisit> todays = visits.Where(v => v.VisitDate == today).ToList();
		int expectedToday = todays.Count(v => v.ExpectedUtc.HasValue && v.State != VisitState.Cancelled);
		List<VisitorVisit> walked = todays.Where(v => !v.ExpectedUtc.HasValue && v.State is VisitState.Waiting or VisitState.Arrived or VisitState.Departed or VisitState.Unclosed).ToList();
		List<VisitorVisit> departed = visits.Where(v => v.State == VisitState.Departed && v.DepartedUtc >= dayStartUtc && v.DepartedUtc < dayEndUtc).ToList();
		int? avg = departed.Count(v => v.ArrivedUtc.HasValue) == 0 ? null
			: (int)Math.Round(departed.Where(v => v.ArrivedUtc.HasValue).Average(v => (v.DepartedUtc!.Value - v.ArrivedUtc!.Value).TotalMinutes));
		string insideNote = inside.Count == 0 ? "Nobody is inside" : string.Join(", ", inside.GroupBy(r => r.PurposeLabel).OrderByDescending(g => g.Count())
			.Select(g => $"{g.Count()} {g.Key.ToLowerInvariant()}"));
		VisitorFiguresDto figures = new VisitorFiguresDto(inside.Count, insideNote, expectedToday, expected.Count, walked.Count,
			walked.Count(v => v.RegisteredVia == VisitRegisteredVia.SelfScan), walked.Count(v => v.RegisteredVia == VisitRegisteredVia.Desk), departed.Count, avg);

		List<VisitorShortListDto> shortLists = new();
		if (cfg.Bool("rooms.requireAttendees"))
		{
			var meetings = await (from b in Db.Bookings.AsNoTracking()
				join w in Db.Workspaces.AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
				join t in Db.WorkspaceTypes.AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
				join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on b.CustomerId equals u.UserId
				where t.TypeCode == "MEETING_ROOM" && (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn)
					&& b.StartUtc >= dayStartUtc && b.StartUtc < dayEndUtc
				orderby b.StartUtc
				select new { b.BookingId, w.WorkspaceName, w.Capacity, b.StartUtc, u.FullName }).ToListAsync(ct);
			List<long> ids = meetings.Select(m => m.BookingId).ToList();
			Dictionary<long, int> named = await engine.AttendeeCountsAsync(ids, ct);
			Dictionary<long, BookingAttendeeStatus> status = await Db.Set<BookingAttendeeStatus>().AsNoTracking().Where(s => ids.Contains(s.BookingId)).ToDictionaryAsync(s => s.BookingId, ct);
			foreach (var m in meetings)
			{
				int seats = Math.Max(m.Capacity, 1);
				int n = named.GetValueOrDefault(m.BookingId, 1);
				if (n < seats)
				{
					BookingAttendeeStatus? s = status.GetValueOrDefault(m.BookingId);
					shortLists.Add(new VisitorShortListDto(m.BookingId, m.WorkspaceName, m.StartUtc, n, seats, m.FullName, s?.LateReminderUtc ?? s?.EveReminderUtc));
				}
			}
		}
		List<VisitorVisit> yest = await Db.Set<VisitorVisit>().AsNoTracking().Where(v => v.VisitDate == yesterday).ToListAsync(ct);
		VisitorYesterdayDto y = new VisitorYesterdayDto(yest.Count(v => v.State != VisitState.Cancelled), yest.Count(v => v.State == VisitState.NoShow), yest.Count(v => v.State == VisitState.Unclosed));
		bool canReject = cfg.Bool("desk.canReject") || user.HasPermission("VISITOR.SETTINGS");
		List<VisitorBookingGroupDto> groups = await BookingGroupsAsync(expected.Where(r => r.BookingId.HasValue).Select(r => r.BookingId!.Value).Distinct().ToList(), ct);
		return new VisitorTodayDto(figures, waiting, inside, expected, shortLists, y, cfg.AmberHours, canReject, engine.Signal.Version, Now, groups);
	}

	/// <summary>Who is coming: one group per meeting room booking with guests still expected today (room, who booked it,
	/// "4 of 6 named" while names are to follow, Unpaid for a pay-later booking not paid yet, members as context only).</summary>
	private async Task<List<VisitorBookingGroupDto>> BookingGroupsAsync(List<long> ids, CancellationToken ct)
	{
		if (ids.Count == 0)
		{
			return new();
		}
		var bookings = await (from b in Db.Bookings.IgnoreQueryFilters().AsNoTracking()
			join w in Db.Workspaces.IgnoreQueryFilters().AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on b.CustomerId equals u.UserId
			where ids.Contains(b.BookingId)
			select new { b.BookingId, b.BookingNumber, w.WorkspaceName, u.FullName, u.CompanyName, b.StartUtc, b.EndUtc, b.Status, b.IsPayLater, b.AmountPaid, b.TotalAmount }).ToListAsync(ct);
		var rows = await Db.Set<BookingAttendee>().AsNoTracking().Where(a => ids.Contains(a.BookingId) && a.RemovedUtc == null).Select(a => new { a.BookingId, a.Kind }).ToListAsync(ct);
		return bookings.OrderBy(b => b.StartUtc).Select(b =>
		{
			int members = rows.Count(a => a.BookingId == b.BookingId && a.Kind == BookingAttendeeKind.Member);
			int guests = rows.Count(a => a.BookingId == b.BookingId && a.Kind == BookingAttendeeKind.Guest);
			int follow = rows.Count(a => a.BookingId == b.BookingId && a.Kind == BookingAttendeeKind.ToFollow);
			int named = 1 + members + guests;
			int listed = named + follow;
			bool unpaid = b.IsPayLater && b.AmountPaid < b.TotalAmount && b.Status is BookingStatus.Confirmed or BookingStatus.CheckedIn;
			string? membersNote = members == 0 ? null
				: $"+{members} member{(members == 1 ? "" : "s")}{(string.IsNullOrWhiteSpace(b.CompanyName) ? "" : " from " + b.CompanyName.Trim())}";
			return new VisitorBookingGroupDto(b.BookingId, b.BookingNumber, b.WorkspaceName, b.FullName, b.StartUtc, b.EndUtc, named, listed,
				follow > 0 ? $"{named} of {listed} named" : null, unpaid, members, membersNote);
		}).ToList();
	}

	/// <summary>The push channel for the waiting card (3.6): a long poll that answers as soon as anything changes, or after 25 s.</summary>
	public async Task<VisitorStreamDto> StreamAsync(long since, CancellationToken ct = default)
	{
		bool changed = await engine.Signal.WaitAsync(since, TimeSpan.FromSeconds(25), ct);
		return new VisitorStreamDto(engine.Signal.Version, changed);
	}

	// ---- 4 Door 1 -----------------------------------------------------------------------------------

	public async Task<VisitorLookupDto> LookupAsync(string? mobile, CancellationToken ct = default)
	{
		string? m = VisitorEngine.NormaliseMobile(mobile);
		if (m == null)
		{
			return new VisitorLookupDto(false, false, null, null, null, 0, null, null, false);
		}
		if (await engine.BlockedAsync(m, ct))
		{
			await engine.BlockAlertAsync(m, "the front desk (New visitor)", ct);
			return new VisitorLookupDto(true, false, null, null, null, 0, null, null, false);
		}
		Visitor? p = await Db.Set<Visitor>().AsNoTracking().FirstOrDefaultAsync(x => x.MobileNumber == m, ct);
		if (p == null)
		{
			return new VisitorLookupDto(false, false, null, null, null, 0, null, null, false);
		}
		VisitorVisit? last = await Db.Set<VisitorVisit>().AsNoTracking().Where(v => v.VisitorId == p.VisitorId && v.AnonymisedUtc == null)
			.OrderByDescending(v => v.CreatedUtc).FirstOrDefaultAsync(ct);
		int count = await Db.Set<VisitorVisit>().AsNoTracking().CountAsync(v => v.VisitorId == p.VisitorId && (v.ArrivedUtc != null), ct);
		VisitorVisit? open = await Db.Set<VisitorVisit>().AsNoTracking().FirstOrDefaultAsync(v => v.VisitorId == p.VisitorId && v.State == VisitState.Arrived, ct);
		return new VisitorLookupDto(false, last != null, last?.VisitorName, last?.VisitorCompany, last?.VisitorEmail, count, last?.ArrivedUtc ?? last?.CreatedUtc,
			open == null ? null : new VisitorOpenVisitDto(open.VisitId, open.Code), p.OptedOutUtc.HasValue);
	}

	public async Task<List<VisitorHostOptionDto>> HostsAsync(string? q, CancellationToken ct = default)
	{
		List<VisitorHostOptionDto> list = new() { new VisitorHostOptionDto("frontdesk", null, "Front desk", "Couriers, maintenance, anyone without a host") };
		string term = (q ?? string.Empty).Trim();
		if (term.Length < 2)
		{
			return list;
		}
		var members = await engine.Members().Where(u => u.FullName.Contains(term) || (u.CompanyName != null && u.CompanyName.Contains(term)))
			.OrderBy(u => u.FullName).Take(10).Select(u => new { u.UserId, u.FullName, u.CompanyName }).ToListAsync(ct);
		list.AddRange(members.Select(u => new VisitorHostOptionDto("member", u.UserId, u.FullName, u.CompanyName)));
		return list;
	}

	public async Task<VisitorHostDetailDto> HostAsync(long memberId, CancellationToken ct = default)
	{
		User u = await engine.MemberAsync(memberId, ct);
		string? where = (await engine.WhereAsync(new[] { memberId }, ct)).GetValueOrDefault(memberId);
		bool inBuilding = await engine.InBuildingAsync(memberId, ct);
		return new VisitorHostDetailDto(u.UserId, u.FullName, u.CompanyName, where, u.CreatedDate, inBuilding);
	}

	private async Task<(VisitHostKind Kind, long? Id)> HostOfAsync(string? kind, long? memberId, bool required, CancellationToken ct)
	{
		if (string.Equals(kind, "frontdesk", StringComparison.OrdinalIgnoreCase))
		{
			return (VisitHostKind.FrontDesk, null);
		}
		if (memberId.HasValue)
		{
			await engine.MemberAsync(memberId.Value, ct);
			return (VisitHostKind.Member, memberId.Value);
		}
		if (required)
		{
			throw Field("host", "Pick a host first. Every visitor belongs to a member.");
		}
		return (VisitHostKind.Member, null);
	}

	public async Task<VisitorRowDto> CreateAsync(CreateVisitRequest r, CancellationToken ct = default)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		string? name = VisitorEngine.Clip(r.FullName, 120);
		if (name == null)
		{
			throw Field("fullName", "Please give the visitor's name.");
		}
		string? mobile = VisitorEngine.NormaliseMobile(r.Mobile);
		if (mobile == null && (cfg.Bool("fields.mobile") || !string.IsNullOrWhiteSpace(r.Mobile)))
		{
			throw Field("mobile", "That does not look like a mobile number.");
		}
		if (mobile != null && await engine.BlockedAsync(mobile, ct))
		{
			await engine.BlockAlertAsync(mobile, "the front desk (New visitor)", ct);
			throw new ConflictException("This number cannot be registered. Please call a manager.", "VISITOR_BLOCKED");
		}
		(VisitHostKind kind, long? hostId) = await HostOfAsync(r.HostKind, r.HostMemberId, true, ct);
		VisitPurpose purpose = VisitorEngine.Purpose(r.Purpose, false);
		DateTime today = engine.TodayIst;
		DateTime visitDate = today;
		if (!r.Now)
		{
			if (!r.ExpectedUtc.HasValue)
			{
				throw Field("expectedUtc", "Say when they are coming.");
			}
			visitDate = VisitorEngine.IstDate(r.ExpectedUtc.Value);
			if (visitDate < today)
			{
				throw Field("expectedUtc", "That date has gone. If they are here now, choose They are standing here now.");
			}
			if (visitDate > today.AddDays(cfg.MaxDaysAhead))
			{
				throw Field("expectedUtc", $"That date is more than {cfg.MaxDaysAhead} days away. Check the year.");
			}
		}
		Visitor? existing = mobile == null ? null : await Db.Set<Visitor>().AsNoTracking().FirstOrDefaultAsync(p => p.MobileNumber == mobile, ct);
		if (r.Now && existing != null)
		{
			VisitorVisit? open = await Db.Set<VisitorVisit>().AsNoTracking().FirstOrDefaultAsync(v => v.VisitorId == existing.VisitorId && v.State == VisitState.Arrived, ct);
			if (open != null)
			{
				throw new ConflictException($"This person is already in the building, pass {open.Code}. Open that visit instead?", "VISITOR_OPEN_VISIT");
			}
		}
		string? company = VisitorEngine.Clip(r.Company, 120);
		string? email = cfg.Bool("fields.email") ? VisitorEngine.Clip(r.Email, 160) : null;
		Visitor person = await engine.PersonAsync(mobile ?? ("N" + VisitorEngine.Token(9)).Substring(0, 13), name, company, email, ct);
		int location = await engine.DefaultLocationIdAsync(ct);
		VisitorVisit v = engine.NewVisit(person, location, VisitRegisteredVia.Desk, r.Now ? VisitState.Arrived : VisitState.Expected, kind, hostId, purpose, visitDate);
		v.RegisteredByUserId = user.UserId;
		v.ExpectedUtc = r.Now ? null : r.ExpectedUtc;
		v.ExpectedUntilUtc = r.ExpectedUntilUtc;
		v.DeskNote = VisitorEngine.Clip(r.DeskNote, 140);
		if (mobile == null)
		{
			v.VisitorMobile = null;
		}
		if (r.Now)
		{
			v.ArrivedUtc = Now;
			v.ArrivedByUserId = user.UserId;
		}
		await engine.SaveAsync(ct);
		engine.Event(v.VisitId, "registered", user.UserId, Me, r.Now ? "Typed at the desk, standing at reception." : $"Typed at the desk, expected {VisitorEngine.IstDateText(visitDate)}" + (v.ExpectedUtc.HasValue ? " at " + VisitorEngine.IstTime(v.ExpectedUtc.Value) : "") + ".");
		if (r.Now)
		{
			engine.Event(v.VisitId, "checked_in", user.UserId, Me, $"Pass {v.Code}.");
			await engine.HostArrivalAsync(v, user.UserId, Me, false, ct);
		}
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return await RowAsync(v, ct);
	}

	// ---- check in / out / reject --------------------------------------------------------------------

	public async Task<(VisitorRowDto Row, string Message)> CheckInAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		DateTime today = engine.TodayIst;
		if (v.State == VisitState.Arrived)
		{
			throw new ConflictException(await AlreadyInAsync(v, ct), "VISITOR_ALREADY_IN");
		}
		if (v.State == VisitState.NoShow)
		{
			// 22.1 test 8: the no-show stays a no-show; the late arrival is a second record with a second pass.
			if (v.VisitorMobile != null && await engine.BlockedAsync(v.VisitorMobile, ct))
			{
				await engine.BlockAlertAsync(v.VisitorMobile, "the front desk (check-in)", ct);
				throw new ConflictException("This number cannot be registered. Please call a manager.", "VISITOR_BLOCKED");
			}
			if (await Db.Set<VisitorVisit>().AnyAsync(x => x.VisitorId == v.VisitorId && x.State == VisitState.Arrived, ct))
			{
				throw new ConflictException("This person is already in the building on another visit.", "VISITOR_OPEN_VISIT");
			}
			Visitor person = await Db.Set<Visitor>().FirstAsync(p => p.VisitorId == v.VisitorId, ct);
			person.LastSeenUtc = Now;
			person.VisitCount += 1;
			VisitorVisit again = engine.NewVisit(person, v.LocationId, VisitRegisteredVia.Desk, VisitState.Arrived, v.HostKind, v.HostMemberId, v.Purpose, today);
			again.VisitorName = v.VisitorName;
			again.VisitorCompany = v.VisitorCompany;
			again.VisitorEmail = v.VisitorEmail;
			again.VisitorMobile = v.VisitorMobile;
			again.BookingId = v.VisitDate == today ? v.BookingId : null;
			if (again.BookingId == null && v.HostKind == VisitHostKind.MeetingRoom)
			{
				again.HostKind = VisitHostKind.Member;
			}
			again.RegisteredByUserId = user.UserId;
			again.ArrivedUtc = Now;
			again.ArrivedByUserId = user.UserId;
			await engine.SaveAsync(ct);
			engine.Event(again.VisitId, "registered", user.UserId, Me, $"Arrived after pass {v.Code} was marked did not turn up. A new visit, as the document asks (13.1).");
			engine.Event(again.VisitId, "checked_in", user.UserId, Me, $"Pass {again.Code}.");
			engine.Event(v.VisitId, "edited", user.UserId, Me, $"Arrived late on a new visit, pass {again.Code}. This record still says they did not turn up.");
			await engine.HostArrivalAsync(again, user.UserId, Me, false, ct);
			await Db.SaveChangesAsync(ct);
			engine.Signal.Bump();
			return (await RowAsync(again, ct), $"A new visit, pass {again.Code}. The earlier record still says they did not turn up.");
		}
		if (v.State == VisitState.Departed)
		{
			if (v.VisitDate != today && VisitorEngine.IstDate(v.DepartedUtc ?? Now) != today)
			{
				throw Rule("This visit is closed. Register a new visit for today.", "VISITOR_CLOSED");
			}
			// 7.3: the desk checked the wrong person out; tapping Check in again keeps both events on the timeline.
			int n = await Db.Set<VisitorVisit>().Where(x => x.VisitId == id && x.State == VisitState.Departed)
				.ExecuteUpdateAsync(s => s.SetProperty(x => x.State, VisitState.Arrived).SetProperty(x => x.DepartedUtc, (DateTime?)null)
					.SetProperty(x => x.DepartedByUserId, (long?)null).SetProperty(x => x.ClosedUtc, (DateTime?)null).SetProperty(x => x.UpdatedUtc, Now), ct);
			if (n == 1)
			{
				engine.Event(id, "checked_in_again", user.UserId, Me, "Checked out by mistake; checked back in. The host is not messaged again.");
				await Db.SaveChangesAsync(ct);
				engine.Signal.Bump();
			}
			Db.ChangeTracker.Clear();
			return (await RowAsync(await VisitAsync(id, ct), ct), "Checked back in.");
		}
		if (VisitorEngine.IsFinal(v.State))
		{
			throw Rule($"This visit is closed ({VisitorEngine.StateLabel(v.State).ToLowerInvariant()}). Register a new visit.", "VISITOR_CLOSED");
		}
		if (v.HostKind != VisitHostKind.FrontDesk && !v.HostMemberId.HasValue)
		{
			throw Rule("Pick a host first. Every visitor belongs to a member.", "VISITOR_NO_HOST");
		}
		if (v.VisitDate != today)
		{
			throw Rule($"This visit is for {VisitorEngine.IstDateText(v.VisitDate)}. Change the date first, or register a new visit.", "VISITOR_WRONG_DAY");
		}
		if (await Db.Set<VisitorVisit>().AnyAsync(x => x.VisitorId == v.VisitorId && x.VisitId != id && x.State == VisitState.Arrived, ct))
		{
			VisitorVisit other = await Db.Set<VisitorVisit>().AsNoTracking().FirstAsync(x => x.VisitorId == v.VisitorId && x.VisitId != id && x.State == VisitState.Arrived, ct);
			throw new ConflictException($"This person is already in the building, pass {other.Code}. Open that visit instead?", "VISITOR_OPEN_VISIT");
		}
		VisitState from = v.State;
		DateTime now = Now;
		long me = user.UserId;
		// 16.4: written if and only if it is still null - two desks tapping at once make one arrival.
		int rows = await Db.Set<VisitorVisit>().Where(x => x.VisitId == id && x.ArrivedUtc == null && x.State == from)
			.ExecuteUpdateAsync(s => s.SetProperty(x => x.ArrivedUtc, (DateTime?)now).SetProperty(x => x.State, VisitState.Arrived)
				.SetProperty(x => x.ArrivedByUserId, (long?)me).SetProperty(x => x.UpdatedUtc, now), ct);
		Db.ChangeTracker.Clear();
		v = await VisitAsync(id, ct);
		if (rows == 0)
		{
			throw new ConflictException(await AlreadyInAsync(v, ct), "VISITOR_ALREADY_IN");
		}
		engine.Event(id, "checked_in", me, Me, $"Pass {v.Code}.");
		bool messaged = await engine.HostArrivalAsync(v, me, Me, false, ct);
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return (await RowAsync(v, ct), messaged ? "Checked in. The host has been told." : "Checked in.");
	}

	private async Task<string> AlreadyInAsync(VisitorVisit v, CancellationToken ct)
	{
		string by = v.ArrivedByUserId.HasValue ? await Db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => u.UserId == v.ArrivedByUserId).Select(u => u.FullName).FirstOrDefaultAsync(ct) ?? "the desk" : "the desk";
		return $"They were checked in at {VisitorEngine.IstTime(v.ArrivedUtc ?? Now)} by {by}.";
	}

	public async Task<(VisitorRowDto Row, string Message)> CheckOutAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		if (v.State is VisitState.Departed or VisitState.Unclosed)
		{
			throw new ConflictException($"This visit was closed at {VisitorEngine.IstTime(v.DepartedUtc ?? v.ClosedUtc ?? Now)}.", "VISITOR_CLOSED");
		}
		if (v.State != VisitState.Arrived)
		{
			throw Rule("Only somebody in the building can be checked out.", "VISITOR_NOT_IN");
		}
		DateTime now = Now;
		long me = user.UserId;
		int rows = await Db.Set<VisitorVisit>().Where(x => x.VisitId == id && x.State == VisitState.Arrived)
			.ExecuteUpdateAsync(s => s.SetProperty(x => x.State, VisitState.Departed).SetProperty(x => x.DepartedUtc, (DateTime?)now)
				.SetProperty(x => x.DepartedByUserId, (long?)me).SetProperty(x => x.ClosedUtc, (DateTime?)now).SetProperty(x => x.UpdatedUtc, now), ct);
		Db.ChangeTracker.Clear();
		v = await VisitAsync(id, ct);
		if (rows == 0)
		{
			throw new ConflictException($"This visit was closed at {VisitorEngine.IstTime(v.DepartedUtc ?? v.ClosedUtc ?? Now)}.", "VISITOR_CLOSED");
		}
		engine.Event(id, "checked_out", me, Me);
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return (await RowAsync(v, ct), "Checked out.");
	}

	public async Task<VisitorRowDto> RejectAsync(long id, VisitorReasonRequest request, CancellationToken ct = default)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("desk.canReject") && !user.HasPermission("VISITOR.SETTINGS"))
		{
			throw new ForbiddenException("Only a manager can turn a visitor away. Please call a manager.");
		}
		string? reason = VisitorEngine.Clip(request.Reason, 200);
		if (reason == null)
		{
			throw Field("reason", "Say why in a few words. It stays on the record.");
		}
		VisitorVisit v = await VisitAsync(id, ct);
		if (v.State is not (VisitState.Waiting or VisitState.Expected))
		{
			throw Rule(v.State == VisitState.Arrived ? "They are already inside. Check them out instead." : "This visit is already closed.", "VISITOR_CLOSED");
		}
		v.State = VisitState.Refused;
		v.RejectReason = reason;
		v.ClosedUtc = Now;
		v.UpdatedUtc = Now;
		engine.Event(id, "refused", user.UserId, Me, reason);
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return await RowAsync(v, ct);
	}

	// ---- 7 the visitor record -----------------------------------------------------------------------

	public async Task<VisitorRowDto> UpdateAsync(long id, UpdateVisitRequest r, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		if (v.AnonymisedUtc.HasValue)
		{
			throw Rule("This record's personal details have been removed. It cannot be edited.", "VISITOR_STRIPPED");
		}
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		void Change(string field, string? oldV, string? newV)
		{
			if ((oldV ?? "") != (newV ?? ""))
			{
				engine.Event(id, "edited", user.UserId, Me, null, field, oldV, newV);
			}
		}
		if (r.FullName != null)
		{
			string name = VisitorEngine.Clip(r.FullName, 120) ?? throw Field("fullName", "Please give the visitor's name.");
			Change("Name", v.VisitorName, name);
			v.VisitorName = name;
		}
		if (r.Company != null)
		{
			string? c = VisitorEngine.Clip(r.Company, 120);
			Change("Company", v.VisitorCompany, c);
			v.VisitorCompany = c;
		}
		if (r.Email != null)
		{
			string? e = VisitorEngine.Clip(r.Email, 160);
			Change("Email", v.VisitorEmail, e);
			v.VisitorEmail = e;
		}
		if (r.DeskNote != null)
		{
			string? n = VisitorEngine.Clip(r.DeskNote, 140);
			Change("Note for the desk", v.DeskNote, n);
			v.DeskNote = n;
		}
		if (r.Mobile != null)
		{
			string m = VisitorEngine.NormaliseMobile(r.Mobile) ?? throw Field("mobile", "That does not look like a mobile number.");
			if (m != v.VisitorMobile)
			{
				if (await engine.BlockedAsync(m, ct))
				{
					await engine.BlockAlertAsync(m, "the front desk (editing a visit)", ct);
					throw new ConflictException("This number cannot be registered. Please call a manager.", "VISITOR_BLOCKED");
				}
				Change("Mobile", v.VisitorMobile, m);
				Visitor person = await engine.PersonAsync(m, v.VisitorName, v.VisitorCompany, v.VisitorEmail, ct);
				v.VisitorId = person.VisitorId;
				v.VisitorMobile = m;
			}
		}
		if (r.Purpose.HasValue)
		{
			VisitPurpose p = VisitorEngine.Purpose(r.Purpose.Value, false);
			Change("Reason", VisitorEngine.PurposeLabel(v.Purpose), VisitorEngine.PurposeLabel(p));
			v.Purpose = p;
		}
		if (r.ExpectedUtc.HasValue && v.State == VisitState.Expected)
		{
			DateTime d = VisitorEngine.IstDate(r.ExpectedUtc.Value);
			if (d < engine.TodayIst)
			{
				throw Field("expectedUtc", "That date has gone.");
			}
			if (d > engine.TodayIst.AddDays(cfg.MaxDaysAhead))
			{
				throw Field("expectedUtc", $"That date is more than {cfg.MaxDaysAhead} days away. Check the year.");
			}
			Change("Expected", v.ExpectedUtc.HasValue ? VisitorEngine.IstDateText(VisitorEngine.IstDate(v.ExpectedUtc.Value)) + " " + VisitorEngine.IstTime(v.ExpectedUtc.Value) : null,
				VisitorEngine.IstDateText(d) + " " + VisitorEngine.IstTime(r.ExpectedUtc.Value));
			v.ExpectedUtc = r.ExpectedUtc;
			v.VisitDate = d;
		}
		if (r.ExpectedUntilUtc.HasValue)
		{
			Change("Expected to leave by", v.ExpectedUntilUtc.HasValue ? VisitorEngine.IstTime(v.ExpectedUntilUtc.Value) : null, VisitorEngine.IstTime(r.ExpectedUntilUtc.Value));
			v.ExpectedUntilUtc = r.ExpectedUntilUtc;
		}
		bool hostChanged = false;
		if (r.HostKind != null || r.HostMemberId.HasValue)
		{
			(VisitHostKind kind, long? hostId) = await HostOfAsync(r.HostKind, r.HostMemberId, true, ct);
			if (v.BookingId.HasValue && kind == VisitHostKind.Member)
			{
				// A meeting attendee handed to a member: it is no longer tied to the room.
				v.BookingId = null;
			}
			string oldHost = (await engine.RowsAsync(new List<VisitorVisit> { v }, ct, false)).Single().HostName;
			hostChanged = kind != v.HostKind || hostId != v.HostMemberId;
			v.HostKind = kind;
			v.HostMemberId = hostId;
			if (hostChanged)
			{
				string newHost = kind == VisitHostKind.FrontDesk ? "Front desk" : (await engine.MemberAsync(hostId!.Value, ct)).FullName;
				Change("Host", oldHost, newHost);
			}
		}
		v.UpdatedUtc = Now;
		if (hostChanged && v.State == VisitState.Arrived)
		{
			// 7.4: the new host is messaged; the old host is not told.
			await engine.HostArrivalAsync(v, user.UserId, Me, false, ct);
		}
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return await RowAsync(v, ct);
	}

	public async Task<string> ResendAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		if (!v.ArrivedUtc.HasValue)
		{
			throw Rule("The host is messaged when the visitor is checked in. They have not been checked in yet.", "VISITOR_NOT_IN");
		}
		if (v.HostKind == VisitHostKind.FrontDesk || !v.HostMemberId.HasValue)
		{
			throw Rule("Front desk has no member to message.", "VISITOR_NO_HOST");
		}
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("msg.arrival"))
		{
			throw Rule("The arrival message is switched off in Visitor settings.", "VISITOR_MSG_OFF");
		}
		await engine.HostArrivalAsync(v, user.UserId, Me, true, ct);
		await Db.SaveChangesAsync(ct);
		return "Sent again. The record shows a second send.";
	}

	public async Task<VisitorRecordDto> RecordAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await Db.Set<VisitorVisit>().AsNoTracking().FirstOrDefaultAsync(x => x.VisitId == id, ct) ?? throw new NotFoundException("Visit", id);
		VisitorRowDto row = await RowAsync(v, ct);
		List<VisitorEvent> events = await Db.Set<VisitorEvent>().AsNoTracking().Where(e => e.VisitId == id).OrderBy(e => e.AtUtc).ThenBy(e => e.EventId).ToListAsync(ct);
		bool anon = v.AnonymisedUtc.HasValue;
		List<VisitorEventDto> timeline = events.Select(e => new VisitorEventDto(e.EventId, e.Kind,
			e.Kind == "added_to_list" && !string.IsNullOrEmpty(e.ByLabel) ? "Added to the attendee list by " + e.ByLabel : VisitorEngine.EventLabel(e.Kind), e.AtUtc, e.ByLabel, e.Field,
			anon ? null : e.OldValue, anon ? null : e.NewValue, anon && e.Kind is "host_message" or "edited" ? null : e.Detail)).ToList();
		// Host messages: what was sent, and whether the member opened it (the in-app notice's read flag).
		List<Notification> notes = await Db.Notifications.IgnoreQueryFilters().AsNoTracking()
			.Where(n => n.ReferenceType == "VisitorVisit" && n.ReferenceId == id && n.Title == "Your guest has arrived").OrderBy(n => n.NotificationId).ToListAsync(ct);
		string hostName = row.BookedBy ?? row.HostName;
		List<VisitorEvent> sends = events.Where(e => e.Kind == "host_message").ToList();
		List<VisitorHostMessageDto> messages = sends.Select((e, i) =>
		{
			Notification? n = i < notes.Count ? notes[i] : null;
			return new VisitorHostMessageDto(e.AtUtc, hostName, anon ? "(removed with the personal details)" : e.Detail ?? "", "In the member's app (and email, if they receive notification emails)",
				n?.IsRead ?? false, n?.ReadUtc, e.NewValue == "resend");
		}).ToList();
		List<VisitorVisit> previous = await Db.Set<VisitorVisit>().AsNoTracking().Where(x => x.VisitorId == v.VisitorId && x.VisitId != id)
			.OrderByDescending(x => x.VisitDate).ThenByDescending(x => x.CreatedUtc).Take(20).ToListAsync(ct);
		VisitorInvitation? inv = await Db.Set<VisitorInvitation>().AsNoTracking().Where(i => i.VisitId == id).OrderByDescending(i => i.InvitationId).FirstOrDefaultAsync(ct);
		Visitor? person = await Db.Set<Visitor>().AsNoTracking().FirstOrDefaultAsync(p => p.VisitorId == v.VisitorId, ct);
		int count = await Db.Set<VisitorVisit>().AsNoTracking().CountAsync(x => x.VisitorId == v.VisitorId, ct);
		bool canBlock = user.HasPermission("VISITOR.BLOCKLIST");
		bool blocked = canBlock && v.VisitorMobile != null && await engine.BlockedAsync(v.VisitorMobile, ct);
		return new VisitorRecordDto(row, timeline, messages, await engine.RowsAsync(previous, ct, false), VisitorEngine.InvitationState(inv), count,
			person?.OptedOutUtc != null, canBlock, canBlock && !anon, blocked, await BookingLinkAsync(v.BookingId, ct));
	}

	private async Task<VisitorBookingLinkDto?> BookingLinkAsync(long? bookingId, CancellationToken ct)
	{
		if (!bookingId.HasValue)
		{
			return null;
		}
		return await (from b in Db.Bookings.IgnoreQueryFilters().AsNoTracking()
			join w in Db.Workspaces.IgnoreQueryFilters().AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on b.CustomerId equals u.UserId
			where b.BookingId == bookingId.Value
			select new VisitorBookingLinkDto(b.BookingId, b.BookingNumber, w.WorkspaceName, b.StartUtc, b.EndUtc, u.FullName, (byte)b.Status,
				b.IsPayLater && b.AmountPaid < b.TotalAmount && (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn))).FirstOrDefaultAsync(ct);
	}

	public async Task<string> OptOutAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		Visitor person = await Db.Set<Visitor>().FirstAsync(p => p.VisitorId == v.VisitorId, ct);
		if (person.OptedOutUtc == null)
		{
			person.OptedOutUtc = Now;
			engine.Event(id, "opted_out", user.UserId, Me, "Invitations to this number are no longer sent. Members are told to pass on the details themselves.");
			await Db.SaveChangesAsync(ct);
		}
		return "Done. Invitations to this number will not be sent.";
	}

	/// <summary>15.3: an owner strips one visitor's personal columns early. Dates and times stay.</summary>
	public async Task<string> StripAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await VisitAsync(id, ct);
		int n = await VisitorRetention.StripPersonAsync(Db, v.VisitorId, Now, ct);
		engine.Event(id, "stripped", user.UserId, Me, $"Personal details removed early at the visitor's request ({n} visits).");
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return $"Personal details removed from {n} visit{(n == 1 ? "" : "s")}. Dates and times are kept.";
	}

	// ---- 11 the log -----------------------------------------------------------------------------------

	private async Task<(IQueryable<VisitorVisit> Query, DateTime From, DateTime To)> FilterAsync(VisitorLogRequest r, CancellationToken ct)
	{
		DateTime today = engine.TodayIst;
		DateTime from = (r.From ?? new DateTime(today.Year, today.Month, 1)).Date;
		DateTime to = (r.To ?? today).Date;
		if (to < from)
		{
			(from, to) = (to, from);
		}
		IQueryable<VisitorVisit> q = Db.Set<VisitorVisit>().AsNoTracking();
		string outcome = (r.Outcome ?? "").Trim().ToLowerInvariant();
		// "Still in the building" is about now, whatever the dates say.
		if (outcome != "inside")
		{
			q = q.Where(v => v.VisitDate >= from && v.VisitDate <= to);
		}
		if (!string.IsNullOrWhiteSpace(r.Host))
		{
			if (r.Host == "frontdesk")
			{
				q = q.Where(v => v.HostKind == VisitHostKind.FrontDesk);
			}
			else if (long.TryParse(r.Host, NumberStyles.None, CultureInfo.InvariantCulture, out long hostId))
			{
				q = q.Where(v => v.HostMemberId == hostId);
			}
		}
		if (r.Via.HasValue && Enum.IsDefined(typeof(VisitRegisteredVia), r.Via.Value))
		{
			VisitRegisteredVia via = (VisitRegisteredVia)r.Via.Value;
			q = q.Where(v => v.RegisteredVia == via);
		}
		VisitState? state = outcome switch
		{
			"inside" => VisitState.Arrived,
			"departed" => VisitState.Departed,
			"unclosed" => VisitState.Unclosed,
			"noshow" => VisitState.NoShow,
			"refused" => VisitState.Refused,
			"cancelled" => VisitState.Cancelled,
			"waiting" => VisitState.Waiting,
			"expected" => VisitState.Expected,
			_ => null
		};
		if (state.HasValue)
		{
			q = q.Where(v => v.State == state.Value);
		}
		string? s = VisitorEngine.Clip(r.Search, 60);
		if (s != null)
		{
			string digits = new string(s.Where(char.IsDigit).ToArray());
			q = digits.Length >= 4 && digits.Length == s.Replace(" ", "").Length
				? q.Where(v => v.VisitorMobile != null && v.VisitorMobile.Contains(digits))
				: q.Where(v => v.VisitorName.Contains(s) || v.Code == s || (v.VisitorCompany != null && v.VisitorCompany.Contains(s)));
		}
		await Task.CompletedTask;
		return (q, from, to);
	}

	public async Task<VisitorLogDto> LogAsync(VisitorLogRequest r, CancellationToken ct = default)
	{
		(IQueryable<VisitorVisit> q, DateTime from, DateTime to) = await FilterAsync(r, ct);
		int page = Math.Max(1, r.Page);
		int size = Math.Clamp(r.PageSize, 10, 200);
		var all = await q.Select(v => new { v.VisitorId, v.State, v.ArrivedUtc, v.DepartedUtc }).ToListAsync(ct);
		List<int> stays = all.Where(v => v.State == VisitState.Departed && v.ArrivedUtc.HasValue && v.DepartedUtc.HasValue)
			.Select(v => (int)(v.DepartedUtc!.Value - v.ArrivedUtc!.Value).TotalMinutes).ToList();
		VisitorLogFiguresDto figures = new VisitorLogFiguresDto(all.Count, all.Select(v => v.VisitorId).Distinct().Count(), stays.Count == 0 ? null : (int)Math.Round(stays.Average()),
			all.Count(v => v.State == VisitState.Unclosed), all.Count(v => v.State == VisitState.NoShow));
		// 11.2: date descending, and it cannot be changed.
		List<VisitorVisit> rows = await q.OrderByDescending(v => v.VisitDate).ThenByDescending(v => v.ArrivedUtc ?? v.ExpectedUtc ?? v.CreatedUtc).ThenByDescending(v => v.VisitId)
			.Skip((page - 1) * size).Take(size).ToListAsync(ct);
		return new VisitorLogDto(figures, await engine.RowsAsync(rows, ct, false), all.Count, page, size, from, to);
	}

	public async Task<VisitorExportFile> ExportAsync(VisitorLogRequest r, CancellationToken ct = default)
	{
		(IQueryable<VisitorVisit> q, DateTime from, DateTime to) = await FilterAsync(r, ct);
		List<VisitorVisit> visits = await q.OrderByDescending(v => v.VisitDate).ThenByDescending(v => v.ArrivedUtc ?? v.ExpectedUtc ?? v.CreatedUtc).ThenByDescending(v => v.VisitId)
			.Take(50000).ToListAsync(ct);
		List<VisitorRowDto> rows = await engine.RowsAsync(visits, ct, false);
		using XLWorkbook wb = new XLWorkbook();
		IXLWorksheet ws = wb.Worksheets.Add("Visitors");
		string[] head = { "Date", "Pass", "Visitor", "Mobile", "Company", "Here to see", "Reason", "Registered", "Checked in", "Checked out", "What happened", "Registered by", "Booking", "Meeting room" };
		for (int i = 0; i < head.Length; i++)
		{
			ws.Cell(1, i + 1).Value = head[i];
		}
		ws.Row(1).Style.Font.Bold = true;
		int rowNo = 2;
		foreach (VisitorRowDto x in rows)
		{
			ws.Cell(rowNo, 1).Value = x.VisitDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
			ws.Cell(rowNo, 2).Value = x.Code;
			ws.Cell(rowNo, 3).Value = x.Anonymised ? "Name removed (over the retention period)" : x.Name;
			ws.Cell(rowNo, 4).Value = x.Mobile ?? "";
			ws.Cell(rowNo, 5).Value = x.Company ?? "";
			ws.Cell(rowNo, 6).Value = x.HostName;
			ws.Cell(rowNo, 7).Value = x.PurposeLabel;
			ws.Cell(rowNo, 8).Value = x.ViaLabel;
			ws.Cell(rowNo, 9).Value = x.ArrivedUtc.HasValue ? IstClock.ToIst(x.ArrivedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : "";
			ws.Cell(rowNo, 10).Value = x.DepartedUtc.HasValue ? IstClock.ToIst(x.DepartedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : (x.NeverCheckedOut ? "never checked out" : "");
			ws.Cell(rowNo, 11).Value = x.StateLabel;
			ws.Cell(rowNo, 12).Value = x.RegisteredByLabel;
			ws.Cell(rowNo, 13).Value = x.BookingNumber ?? "";
			ws.Cell(rowNo, 14).Value = x.RoomName ?? "";
			rowNo++;
		}
		ws.Columns().AdjustToContents(1, Math.Min(rowNo, 200));
		using MemoryStream ms = new MemoryStream();
		wb.SaveAs(ms);
		string name = $"visitors-{from:yyyy-MM-dd}-to-{to:yyyy-MM-dd}.xlsx";
		// 11.4: every download is recorded - who, when, which filters, how many rows.
		Db.AuditLogs.Add(new AuditLog
		{
			UserId = user.UserId,
			UserName = Me,
			Action = "EXPORT",
			ModuleName = "Visitors",
			EntityName = "VisitorLog",
			EntityId = name,
			NewValue = JsonSerializer.Serialize(new { from = from.ToString("yyyy-MM-dd"), to = to.ToString("yyyy-MM-dd"), host = r.Host, via = r.Via, outcome = r.Outcome, search = r.Search, rows = rows.Count }),
			IpAddress = user.IpAddress,
			UserAgent = VisitorEngine.Clip(user.UserAgent, 400),
			CorrelationId = user.CorrelationId,
			TimestampUtc = Now,
			Result = "Success"
		});
		await Db.SaveChangesAsync(ct);
		return new VisitorExportFile(ms.ToArray(), name);
	}

	// ---- 5 the code on the reception screen ---------------------------------------------------------

	public async Task<VisitorTokenDto> MintTokenAsync(CancellationToken ct = default)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		int location = await engine.DefaultLocationIdAsync(ct);
		DateTime now = Now;
		List<string> live = await Db.Set<VisitorReceptionToken>().AsNoTracking().Where(t => t.ExpiresUtc > now).Select(t => t.ShortCode).ToListAsync(ct);
		string code;
		do
		{
			code = System.Security.Cryptography.RandomNumberGenerator.GetInt32(0, 10000).ToString("D4", CultureInfo.InvariantCulture);
		}
		while (live.Contains(code) && live.Count < 9000);
		VisitorReceptionToken t = new VisitorReceptionToken
		{
			LocationId = location,
			Token = VisitorEngine.Token(),
			ShortCode = code,
			MintedUtc = now,
			ExpiresUtc = now.AddMinutes(cfg.ValidMinutes),
			MintedByUserId = user.UserId
		};
		Db.Set<VisitorReceptionToken>().Add(t);
		await Db.SaveChangesAsync(ct);
		return new VisitorTokenDto(t.Token, t.ShortCode, t.MintedUtc, t.ExpiresUtc, cfg.RefreshMinutes * 60, cfg.ValidMinutes, cfg.Bool("code.typedFallback"));
	}

	// ---- 12 settings -----------------------------------------------------------------------------------

	public async Task<VisitorSettingsDto> SettingsAsync(CancellationToken ct = default)
	{
		engine.ForgetConfig();
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		Dictionary<string, string?> values = VisitorConfig.Defaults.Keys.ToDictionary(k => k, k => (string?)cfg.Get(k));
		return new VisitorSettingsDto(values, VisitorConfig.Locked.ToList(),
			$"Every evening at {cfg.Get("day.noShowAt")} IST, anybody still Expected for today is marked did not turn up.",
			cfg.Get("day.closeAt") == "00:00" ? "At midnight IST, anybody still checked in is closed with no leaving time and marked never checked out."
				: $"At {cfg.Get("day.closeAt")} IST, anybody still checked in is closed with no leaving time and marked never checked out.");
	}

	public async Task<VisitorSettingsDto> SaveSettingsAsync(SaveVisitorSettingsRequest request, CancellationToken ct = default)
	{
		List<ApiError> errors = new();
		Dictionary<string, string?> clean = new();
		foreach ((string key, string? raw) in request.Values ?? new())
		{
			if (!VisitorConfig.Defaults.TryGetValue(key, out string? def))
			{
				continue;
			}
			string value = (raw ?? "").Trim();
			if (VisitorConfig.Locked.Contains(key))
			{
				if (value != def && key != "attendees.sinceUtc")
				{
					errors.Add(new ApiError("VALIDATION_ERROR", "This switch cannot be changed.", key));
				}
				continue;
			}
			if (def is "true" or "false")
			{
				if (value is not ("true" or "false"))
				{
					errors.Add(new ApiError("VALIDATION_ERROR", "On or off.", key));
					continue;
				}
			}
			else if (key is "day.noShowAt" or "day.closeAt" or "rooms.eveReminderAt")
			{
				if (!TimeSpan.TryParseExact(value, "hh\\:mm", CultureInfo.InvariantCulture, out _))
				{
					errors.Add(new ApiError("VALIDATION_ERROR", "A time like 20:00.", key));
					continue;
				}
			}
			else if (int.TryParse(def, NumberStyles.Integer, CultureInfo.InvariantCulture, out _))
			{
				(int min, int max) = key switch
				{
					"code.refreshMinutes" => (1, 30),
					"code.validMinutes" => (2, 120),
					"code.guessLimit" => (3, 100),
					"code.guessWindowMinutes" => (1, 60),
					"code.lockMinutes" => (1, 1440),
					"day.amberHours" => (1, 24),
					"invite.maxDaysAhead" => (1, 366),
					"invite.maxGuests" => (1, 20),
					"retention.months" => (1, 120),
					"retention.photoDays" => (1, 365),
					"rooms.lateReminderHours" => (1, 12),
					_ => (0, 100000)
				};
				if (!int.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out int n) || n < min || n > max)
				{
					errors.Add(new ApiError("VALIDATION_ERROR", $"A whole number from {min} to {max}.", key));
					continue;
				}
			}
			else if (key == "rooms.attendeesRequiredToPay")
			{
				if (value is not ("off" or "soft" or "hard"))
				{
					errors.Add(new ApiError("VALIDATION_ERROR", "Off, soft or hard.", key));
					continue;
				}
			}
			else if (key == "pass.prefix" && (value.Length == 0 || value.Length > 6))
			{
				errors.Add(new ApiError("VALIDATION_ERROR", "One to six characters, for example V-.", key));
				continue;
			}
			else if (value.Length > 400)
			{
				errors.Add(new ApiError("VALIDATION_ERROR", "Too long.", key));
				continue;
			}
			clean[key] = value;
		}
		if (clean.TryGetValue("code.validMinutes", out string? valid) && clean.TryGetValue("code.refreshMinutes", out string? refresh)
			&& int.Parse(valid!, CultureInfo.InvariantCulture) < int.Parse(refresh!, CultureInfo.InvariantCulture))
		{
			errors.Add(new ApiError("VALIDATION_ERROR", "A code must live at least as long as it is shown.", "code.validMinutes"));
		}
		if (errors.Count > 0)
		{
			throw new AppValidationException(errors);
		}
		foreach ((string key, string? value) in clean)
		{
			await engine.SetAsync(key, value, user.UserId, ct);
		}
		await Db.SaveChangesAsync(ct);
		return await SettingsAsync(ct);
	}

	// ---- do not admit ------------------------------------------------------------------------------------

	public async Task<List<VisitorBlockRowDto>> BlocklistAsync(CancellationToken ct = default)
	{
		var rows = await (from b in Db.Set<VisitorDoNotAdmit>().AsNoTracking()
			join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on b.AddedByUserId equals u.UserId into uj
			from u in uj.DefaultIfEmpty()
			where b.RemovedUtc == null
			orderby b.AddedUtc descending
			select new { b.DoNotAdmitId, b.MobileNumber, b.Reason, Name = u != null ? u.FullName : null, b.AddedUtc }).ToListAsync(ct);
		return rows.Select(b => new VisitorBlockRowDto(b.DoNotAdmitId, b.MobileNumber, b.Reason, b.Name ?? "—", b.AddedUtc)).ToList();
	}

	public async Task<VisitorBlockRowDto> AddBlockAsync(AddVisitorBlockRequest request, CancellationToken ct = default)
	{
		string m = VisitorEngine.NormaliseMobile(request.Mobile) ?? throw Field("mobile", "That does not look like a mobile number.");
		string reason = VisitorEngine.Clip(request.Reason, 300) ?? throw Field("reason", "A typed reason is required.");
		if (await engine.BlockedAsync(m, ct))
		{
			throw new ConflictException("That number is already on the list.", "VISITOR_ALREADY_BLOCKED");
		}
		VisitorDoNotAdmit b = new VisitorDoNotAdmit { MobileNumber = m, Reason = reason, AddedByUserId = user.UserId, AddedUtc = Now };
		Db.Set<VisitorDoNotAdmit>().Add(b);
		Db.AuditLogs.Add(new AuditLog
		{
			UserId = user.UserId, UserName = Me, Action = "CREATE", ModuleName = "Visitors", EntityName = "VisitorDoNotAdmit", EntityId = m,
			NewValue = JsonSerializer.Serialize(new { mobile = m, reason }), IpAddress = user.IpAddress, CorrelationId = user.CorrelationId, TimestampUtc = Now, Result = "Success"
		});
		await Db.SaveChangesAsync(ct);
		return new VisitorBlockRowDto(b.DoNotAdmitId, m, reason, Me, b.AddedUtc);
	}

	public async Task RemoveBlockAsync(long id, CancellationToken ct = default)
	{
		VisitorDoNotAdmit b = await Db.Set<VisitorDoNotAdmit>().FirstOrDefaultAsync(x => x.DoNotAdmitId == id && x.RemovedUtc == null, ct) ?? throw new NotFoundException("Do-not-admit entry", id);
		b.RemovedUtc = Now;
		b.RemovedByUserId = user.UserId;
		Db.AuditLogs.Add(new AuditLog
		{
			UserId = user.UserId, UserName = Me, Action = "DELETE", ModuleName = "Visitors", EntityName = "VisitorDoNotAdmit", EntityId = b.MobileNumber,
			OldValue = JsonSerializer.Serialize(new { mobile = b.MobileNumber, reason = b.Reason }), IpAddress = user.IpAddress, CorrelationId = user.CorrelationId, TimestampUtc = Now, Result = "Success"
		});
		await Db.SaveChangesAsync(ct);
	}
}
