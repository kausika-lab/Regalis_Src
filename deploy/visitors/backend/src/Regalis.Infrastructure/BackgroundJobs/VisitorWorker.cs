using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Regalis.Domain.Entities.Visitors;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Services.Visitors;
using Regalis.Shared;

namespace Regalis.Infrastructure.BackgroundJobs;

/// <summary>
/// The two transitions no person asks for (13.1) and the housekeeping behind them. Runs every 30 seconds:
///  - at the no-show time (8 PM by default) Expected visits for today, and any left from earlier days, become NoShow;
///    the host is told once (14) unless that message is switched off;
///  - at the close time (midnight by default) anybody still Arrived is closed as Unclosed with no leaving time;
///  - meeting room attendee lists: one reminder the evening before and one two hours before, only while the list still
///    has "name to follow" rows (Who is coming, 15 Dec 2026);
///  - Who is coming safety net: guests of a confirmed booking get their visits; guests of a cancelled one are cancelled;
///  - once a day: retention stripping (15.1), the weekly sweep of old reception tokens, visit counts recalculated.
/// Nothing here changes a booking.
/// </summary>
public class VisitorJobs(RegalisDbContext db, VisitorEngine engine, VisitorAttendeeFlow flow, ILogger<VisitorJobs> logger)
{
	private static DateTime _lastDaily = DateTime.MinValue;

	private DateTime Now => engine.Now;

	public async Task RunAsync(CancellationToken ct)
	{
		await Step("noshow", () => NoShowAsync(ct));
		await Step("close", () => CloseAsync(ct));
		await Step("reminders", () => AttendeeRemindersAsync(ct));
		await Step("attendees", () => flow.SweepAsync(ct));
		if (_lastDaily.Date != IstClock.ToIst(Now).Date && IstClock.ToIst(Now).Hour >= 2)
		{
			_lastDaily = IstClock.ToIst(Now);
			await Step("retention", () => RetentionAsync(ct));
			await Step("sweep", () => SweepAsync(ct));
			await Step("counts", () => CountsAsync(ct));
		}
	}

	private async Task Step(string name, Func<Task> work)
	{
		try
		{
			await work();
		}
		catch (Exception ex) when (ex is not OperationCanceledException)
		{
			logger.LogError(ex, "Visitor job step {Step} failed", name);
			db.ChangeTracker.Clear();
			engine.ForgetConfig();
		}
	}

	/// <summary>Only touches records still Expected. Never anybody who arrived (12.3).</summary>
	public async Task<int> NoShowAsync(CancellationToken ct, bool force = false)
	{
		engine.ForgetConfig();
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		DateTime ist = IstClock.ToIst(Now);
		DateTime today = ist.Date;
		bool pastTime = force || ist.TimeOfDay >= cfg.Time("day.noShowAt");
		List<VisitorVisit> due = await db.Set<VisitorVisit>()
			.Where(v => v.State == VisitState.Expected && (v.VisitDate < today || (pastTime && v.VisitDate == today)))
			.OrderBy(v => v.VisitId).Take(500).ToListAsync(ct);
		foreach (VisitorVisit v in due)
		{
			v.State = VisitState.NoShow;
			v.ClosedUtc = Now;
			v.UpdatedUtc = Now;
			engine.Event(v.VisitId, "no_show", null, "The 8 PM job", $"Still expected at {cfg.Get("day.noShowAt")} IST.");
			if (cfg.Bool("msg.noShow") && v.HostKind != VisitHostKind.FrontDesk && v.HostMemberId.HasValue)
			{
				string when = v.ExpectedUtc.HasValue ? " at " + VisitorEngine.IstTime(v.ExpectedUtc.Value) : "";
				engine.MemberNotice(v.HostMemberId.Value, "Your guest did not turn up",
					$"{v.VisitorName} was expected on {VisitorEngine.IstDateText(v.VisitDate)}{when} and did not arrive. Pass {v.Code}.", v.VisitId, "/visitors");
			}
		}
		if (due.Count > 0)
		{
			await db.SaveChangesAsync(ct);
			engine.Signal.Bump();
			logger.LogInformation("Visitors: {Count} visits marked did not turn up", due.Count);
		}
		return due.Count;
	}

	/// <summary>Sets the visit over with the leaving time blank and the never-checked-out flag (7.3, 12.3); a visit still Waiting is turned away by the system.</summary>
	public async Task<int> CloseAsync(CancellationToken ct, bool force = false)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		DateTime ist = IstClock.ToIst(Now);
		DateTime today = ist.Date;
		TimeSpan at = cfg.Time("day.closeAt");
		bool closeToday = force || (at > TimeSpan.Zero && ist.TimeOfDay >= at);
		List<VisitorVisit> due = await db.Set<VisitorVisit>()
			.Where(v => v.State == VisitState.Arrived && (v.VisitDate < today || (closeToday && v.VisitDate == today)))
			.OrderBy(v => v.VisitId).Take(500).ToListAsync(ct);
		foreach (VisitorVisit v in due)
		{
			v.State = VisitState.Unclosed;
			v.NeverCheckedOut = true;
			v.DepartedUtc = null;
			v.ClosedUtc = Now;
			v.UpdatedUtc = Now;
			engine.Event(v.VisitId, "closed_unclosed", null, "The midnight job", "Nobody checked them out. The leaving time is left blank.");
		}
		// User decision (14 Dec 2026): a visit still Waiting (a QR walk-in nobody checked in) is turned away by the
		// system at the close time. No user, no message to anyone; the reason and an event stay on the record.
		List<VisitorVisit> waiting = await db.Set<VisitorVisit>()
			.Where(v => v.State == VisitState.Waiting && (v.VisitDate < today || (closeToday && v.VisitDate == today)))
			.OrderBy(v => v.VisitId).Take(500).ToListAsync(ct);
		foreach (VisitorVisit v in waiting)
		{
			v.State = VisitState.Refused;
			v.RejectReason = "Not checked in by end of day";
			v.ClosedUtc = Now;
			v.UpdatedUtc = Now;
			engine.Event(v.VisitId, "closed_not_checked_in", null, "The midnight job", "Not checked in by end of day. Turned away by the system; nobody was messaged.");
		}
		due.AddRange(waiting);
		if (due.Count > 0)
		{
			await db.SaveChangesAsync(ct);
			engine.Signal.Bump();
			logger.LogInformation("Visitors: {Count} visits closed (never checked out, or not checked in by end of day)", due.Count);
		}
		return due.Count;
	}

	/// <summary>Two reminders, then silence (10.5). Only bookings made after the module was installed.</summary>
	public async Task<int> AttendeeRemindersAsync(CancellationToken ct)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("rooms.requireAttendees") || !cfg.Bool("msg.attendeeReminder"))
		{
			return 0;
		}
		if (!DateTime.TryParse(cfg.Get("attendees.sinceUtc"), CultureInfo.InvariantCulture, DateTimeStyles.AdjustToUniversal | DateTimeStyles.AssumeUniversal, out DateTime since))
		{
			return 0;
		}
		DateTime now = Now;
		DateTime horizon = now.AddDays(2);
		var bookings = await (from b in db.Bookings.AsNoTracking()
			join w in db.Workspaces.AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			join t in db.WorkspaceTypes.AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
			where t.TypeCode == "MEETING_ROOM" && (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn)
				&& b.StartUtc > now && b.StartUtc < horizon && b.CreatedDate >= since
			select new { b.BookingId, b.CustomerId, b.StartUtc, b.CreatedDate, w.WorkspaceName, w.Capacity }).ToListAsync(ct);
		if (bookings.Count == 0)
		{
			return 0;
		}
		List<long> ids = bookings.Select(b => b.BookingId).ToList();
		Dictionary<long, int> named = await engine.AttendeeCountsAsync(ids, ct);
		Dictionary<long, int> toFollow = (await db.Set<BookingAttendee>().AsNoTracking()
			.Where(a => ids.Contains(a.BookingId) && a.RemovedUtc == null && a.Kind == BookingAttendeeKind.ToFollow).Select(a => a.BookingId).ToListAsync(ct))
			.GroupBy(x => x).ToDictionary(g => g.Key, g => g.Count());
		Dictionary<long, BookingAttendeeStatus> status = await db.Set<BookingAttendeeStatus>().Where(s => ids.Contains(s.BookingId)).ToDictionaryAsync(s => s.BookingId, ct);
		TimeSpan eveAt = cfg.Time("rooms.eveReminderAt");
		int lateHours = cfg.Int("rooms.lateReminderHours", 1, 12);
		int sent = 0;
		foreach (var b in bookings)
		{
			int seats = Math.Max(b.Capacity, 1);
			int n = named.GetValueOrDefault(b.BookingId, 1);
			int follow = toFollow.GetValueOrDefault(b.BookingId);
			// Only while names are still to follow; a list with every row named gets no reminder at all.
			if (follow == 0)
			{
				continue;
			}
			if (!status.TryGetValue(b.BookingId, out BookingAttendeeStatus? s))
			{
				s = new BookingAttendeeStatus { BookingId = b.BookingId, Seats = seats, NamedCount = n, UpdatedUtc = now };
				db.Set<BookingAttendeeStatus>().Add(s);
				status[b.BookingId] = s;
			}
			DateTime eve = IstClock.ToUtc(IstClock.ToIst(b.StartUtc).Date.AddDays(-1).Add(eveAt));
			DateTime late = b.StartUtc.AddHours(-lateHours);
			string kind = null!;
			if (s.LateReminderUtc == null && now >= late && b.CreatedDate < late)
			{
				s.LateReminderUtc = now;
				s.EveReminderUtc ??= now;
				kind = "late";
			}
			else if (s.EveReminderUtc == null && now >= eve && now < late && b.CreatedDate < eve)
			{
				s.EveReminderUtc = now;
				kind = "eve";
			}
			if (kind == null)
			{
				continue;
			}
			s.UpdatedUtc = now;
			string when = IstClock.ToIst(b.StartUtc).ToString("ddd d MMM, h:mm tt", CultureInfo.InvariantCulture);
			engine.Db.Notifications.Add(new Regalis.Domain.Entities.Operations.Notification
			{
				UserId = b.CustomerId,
				Audience = NotificationAudience.SingleUser,
				Title = "Your attendee list is incomplete",
				Message = $"{b.WorkspaceName}, {when}: {n} of {n + follow} named. Add the names still to follow so the desk can find your guests.",
				Category = NotificationCategory.MeetingRoom,
				Priority = NotificationPriority.Normal,
				ReferenceType = "VisitorAttendees",
				ReferenceId = b.BookingId,
				ActionLabel = "Who is coming",
				ActionRoute = $"/bookings/{b.BookingId}/attendees",
				SentUtc = now
			});
			sent++;
		}
		await db.SaveChangesAsync(ct);
		return sent;
	}

	/// <summary>15.1: personal columns stripped after the retention period; dates, times, states, pass and host stay.</summary>
	public async Task<int> RetentionAsync(CancellationToken ct)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		DateTime cutoff = IstClock.ToIst(Now).Date.AddMonths(-cfg.RetentionMonths);
		int n = await VisitorRetention.StripOlderThanAsync(db, cutoff, Now, ct);
		if (n > 0)
		{
			logger.LogInformation("Visitors: personal details stripped from {Count} visits older than {Months} months", n, cfg.RetentionMonths);
		}
		return n;
	}

	/// <summary>Reception tokens live 15 minutes; rows older than a week are removed (16.3: swept weekly).</summary>
	public async Task<int> SweepAsync(CancellationToken ct)
	{
		DateTime old = Now.AddDays(-7);
		return await db.Set<VisitorReceptionToken>().Where(t => t.ExpiresUtc < old).ExecuteDeleteAsync(ct);
	}

	/// <summary>16.1: VisitCount is denormalised; recalculated nightly from the visits that actually arrived.</summary>
	public async Task<int> CountsAsync(CancellationToken ct)
	{
		return await db.Database.ExecuteSqlRawAsync(
			"UPDATE p SET VisitCount = x.N FROM dbo.MST_Visitor p CROSS APPLY (SELECT COUNT(*) AS N FROM dbo.TRN_VisitorVisit v WHERE v.VisitorId = p.VisitorId AND v.ArrivedUtc IS NOT NULL) x WHERE p.VisitCount <> x.N", ct);
	}
}

/// <summary>Stripping is not deleting (15.1): the row stays, the personal columns are overwritten.</summary>
public static class VisitorRetention
{
	public const string Removed = "Name removed";

	public static async Task<int> StripOlderThanAsync(RegalisDbContext db, DateTime cutoffIstDate, DateTime now, CancellationToken ct)
	{
		List<long> visitIds = await db.Set<VisitorVisit>().Where(v => v.AnonymisedUtc == null && v.VisitDate < cutoffIstDate).Select(v => v.VisitId).Take(5000).ToListAsync(ct);
		int n = await StripVisitsAsync(db, visitIds, now, ct);
		DateTime cutoffUtc = IstClock.ToUtc(cutoffIstDate);
		List<long> people = await db.Set<Visitor>().Where(p => p.AnonymisedUtc == null && p.LastSeenUtc < cutoffUtc).Select(p => p.VisitorId).Take(5000).ToListAsync(ct);
		foreach (long id in people)
		{
			await StripPersonRowAsync(db, id, now, ct);
		}
		await db.Set<BookingAttendee>().Where(a => a.AddedUtc < cutoffUtc && a.FullName != Removed)
			.ExecuteUpdateAsync(s => s.SetProperty(a => a.FullName, Removed).SetProperty(a => a.MobileNumber, (string?)null)
				.SetProperty(a => a.Company, (string?)null).SetProperty(a => a.Email, (string?)null), ct);
		return n;
	}

	public static async Task<int> StripPersonAsync(RegalisDbContext db, long visitorId, DateTime now, CancellationToken ct)
	{
		List<long> visitIds = await db.Set<VisitorVisit>().Where(v => v.VisitorId == visitorId && v.AnonymisedUtc == null).Select(v => v.VisitId).ToListAsync(ct);
		int n = await StripVisitsAsync(db, visitIds, now, ct);
		await StripPersonRowAsync(db, visitorId, now, ct);
		await db.Set<BookingAttendee>().Where(a => a.VisitId != null && visitIds.Contains(a.VisitId.Value))
			.ExecuteUpdateAsync(s => s.SetProperty(a => a.FullName, Removed).SetProperty(a => a.MobileNumber, (string?)null)
				.SetProperty(a => a.Company, (string?)null).SetProperty(a => a.Email, (string?)null), ct);
		return n;
	}

	private static async Task<int> StripVisitsAsync(RegalisDbContext db, List<long> visitIds, DateTime now, CancellationToken ct)
	{
		if (visitIds.Count == 0)
		{
			return 0;
		}
		int n = 0;
		foreach (long[] chunk in visitIds.Chunk(500))
		{
			n += await db.Set<VisitorVisit>().Where(v => chunk.Contains(v.VisitId))
				.ExecuteUpdateAsync(s => s.SetProperty(v => v.VisitorName, Removed).SetProperty(v => v.VisitorMobile, (string?)null)
					.SetProperty(v => v.VisitorCompany, (string?)null).SetProperty(v => v.VisitorEmail, (string?)null)
					.SetProperty(v => v.DeskNote, (string?)null).SetProperty(v => v.PhotoFileId, (long?)null).SetProperty(v => v.AnonymisedUtc, (DateTime?)now), ct);
			await db.Set<VisitorEvent>().Where(e => e.VisitId != null && chunk.Contains(e.VisitId.Value) && (e.OldValue != null || e.NewValue != null || e.Kind == "host_message" || e.Kind == "edited" || e.Kind == "invitation_corrected" || e.Kind == "registered"))
				.ExecuteUpdateAsync(s => s.SetProperty(e => e.OldValue, (string?)null).SetProperty(e => e.NewValue, (string?)null)
					.SetProperty(e => e.Detail, e => e.Kind == "host_message" || e.Kind == "edited" || e.Kind == "invitation_corrected" || e.Kind == "registered" ? null : e.Detail), ct);
		}
		return n;
	}

	private static async Task StripPersonRowAsync(RegalisDbContext db, long visitorId, DateTime now, CancellationToken ct)
	{
		string placeholder = "X" + visitorId.ToString(CultureInfo.InvariantCulture);
		await db.Set<Visitor>().Where(p => p.VisitorId == visitorId)
			.ExecuteUpdateAsync(s => s.SetProperty(p => p.FullName, Removed).SetProperty(p => p.MobileNumber, placeholder)
				.SetProperty(p => p.Company, (string?)null).SetProperty(p => p.Email, (string?)null).SetProperty(p => p.AnonymisedUtc, (DateTime?)now), ct);
	}
}

public class VisitorWorker(IServiceScopeFactory scopes, ILogger<VisitorWorker> logger) : BackgroundService
{
	protected override async Task ExecuteAsync(CancellationToken stoppingToken)
	{
		await Task.Delay(TimeSpan.FromSeconds(20), stoppingToken);
		while (!stoppingToken.IsCancellationRequested)
		{
			try
			{
				using IServiceScope scope = scopes.CreateScope();
				await scope.ServiceProvider.GetRequiredService<VisitorJobs>().RunAsync(stoppingToken);
			}
			catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
			{
				break;
			}
			catch (Exception ex)
			{
				logger.LogError(ex, "Visitor worker run failed");
			}
			await Task.Delay(TimeSpan.FromSeconds(30), stoppingToken);
		}
	}
}
