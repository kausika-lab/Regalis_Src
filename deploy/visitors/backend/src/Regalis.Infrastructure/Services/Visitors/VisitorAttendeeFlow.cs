using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Entities.Visitors;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>
/// Who is coming (kit deploy/visitors, 15 Dec 2026): the names typed in the booking wizard live on the PENDING booking
/// (TRN_BookingAttendee rows with no VisitId) and nothing else exists. When the booking is CONFIRMED - wallet, pay later
/// at the front desk, online, or an admin - each named guest gets one Expected visit and one invitation; members on the
/// list get nothing. When the booking is cancelled or released, its guests' Expected visits are cancelled and nobody is
/// messaged. Called by VisitorBookingInterceptor right after the confirming transaction commits, by the attendee edit
/// screen, and by the visitor worker as a safety net (a confirmation the interceptor could not finish).
/// Nothing here changes a booking or a price.
/// </summary>
public class VisitorAttendeeFlow(VisitorEngine engine, ILogger<VisitorAttendeeFlow> logger)
{
	public const string FollowName = "Name to follow";

	private RegalisDbContext Db => engine.Db;

	private sealed record BookingRow(long BookingId, long CustomerId, BookingStatus Status, DateTime StartUtc, DateTime EndUtc, int LocationId,
		string RoomName, int Capacity, string BookedBy, string TypeCode);

	private async Task<BookingRow?> BookingAsync(long bookingId, CancellationToken ct) =>
		await (from x in Db.Bookings.IgnoreQueryFilters().AsNoTracking()
			join w in Db.Workspaces.IgnoreQueryFilters().AsNoTracking() on x.WorkspaceId equals w.WorkspaceId
			join t in Db.WorkspaceTypes.IgnoreQueryFilters().AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
			join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on x.CustomerId equals u.UserId
			where x.BookingId == bookingId
			select new BookingRow(x.BookingId, x.CustomerId, x.Status, x.StartUtc, x.EndUtc, x.LocationId, w.WorkspaceName, w.Capacity, u.FullName, t.TypeCode))
			.FirstOrDefaultAsync(ct);

	/// <summary>
	/// Creates the visits and invitations for every guest row still without a visit, if the booking is confirmed and not
	/// over. Rows already turned into visits are left alone, so nobody is invited twice. Returns how many were invited.
	/// </summary>
	public async Task<(int Invited, bool AnyOptedOut)> MaterialiseAsync(long bookingId, string? channel, bool emailToo, CancellationToken ct)
	{
		BookingRow? b = await BookingAsync(bookingId, ct);
		if (b == null || b.TypeCode != "MEETING_ROOM" || b.Status is not (BookingStatus.Confirmed or BookingStatus.CheckedIn) || b.EndUtc <= engine.Now)
		{
			return (0, false);
		}
		List<BookingAttendee> rows = await Db.Set<BookingAttendee>()
			.Where(a => a.BookingId == bookingId && a.RemovedUtc == null && a.Kind == BookingAttendeeKind.Guest && a.VisitId == null)
			.OrderBy(a => a.AttendeeId).ToListAsync(ct);
		DateTime now = engine.Now;
		List<(BookingAttendee Row, Visitor Person)> todo = new();
		foreach (BookingAttendee a in rows)
		{
			string? mobile = VisitorEngine.NormaliseMobile(a.MobileNumber);
			if (mobile == null)
			{
				continue;
			}
			if (await engine.BlockedAsync(mobile, ct))
			{
				// Put on the do-not-admit list after the name was typed: taken off quietly, managers alerted (14).
				a.RemovedUtc = now;
				await engine.BlockAlertAsync(mobile, "a meeting room attendee list (on confirmation)", ct);
				continue;
			}
			todo.Add((a, await engine.PersonAsync(mobile, a.FullName, a.Company, a.Email, ct)));
		}
		int invited = 0;
		bool anyOptedOut = false;
		if (todo.Count > 0)
		{
			List<VisitorVisit> fresh = new();
			foreach ((BookingAttendee row, Visitor person) in todo)
			{
				VisitorVisit v = engine.NewVisit(person, b.LocationId, VisitRegisteredVia.Attendees, VisitState.Expected, VisitHostKind.MeetingRoom, b.CustomerId,
					VisitPurpose.Meeting, VisitorEngine.IstDate(b.StartUtc));
				v.VisitorName = row.FullName;
				v.VisitorCompany = row.Company;
				v.VisitorEmail = row.Email;
				v.BookingId = bookingId;
				v.RegisteredByMemberId = b.CustomerId;
				v.ExpectedUtc = b.StartUtc;
				v.ExpectedUntilUtc = b.EndUtc;
				fresh.Add(v);
			}
			await engine.SaveAsync(ct);
			string when = $"{VisitorEngine.IstDateText(VisitorEngine.IstDate(b.StartUtc))} at {VisitorEngine.IstTime(b.StartUtc)}";
			for (int i = 0; i < fresh.Count; i++)
			{
				VisitorVisit v = fresh[i];
				BookingAttendee row = todo[i].Row;
				row.VisitId = v.VisitId;
				// The first event is the moment the member typed the name, not the moment the booking was confirmed.
				engine.Event(v.VisitId, "added_to_list", null, b.BookedBy, $"On the attendee list for {b.RoomName}, {when}. The pass was issued when the booking was confirmed.", byMember: b.CustomerId);
				VisitorEvent first = Db.ChangeTracker.Entries<VisitorEvent>().Where(e => e.State == EntityState.Added && e.Entity.VisitId == v.VisitId && e.Entity.Kind == "added_to_list")
					.Select(e => e.Entity).Last();
				first.AtUtc = row.AddedUtc < now ? row.AddedUtc : now;
				VisitorInvitation inv = await engine.InvitationAsync(v, channel ?? "whatsapp", emailToo, ct);
				await Db.SaveChangesAsync(ct);
				var (_, _, optedOut) = await engine.SendInvitationAsync(v, inv, b.BookedBy, ct);
				anyOptedOut |= optedOut;
				invited++;
			}
			VisitorConfig cfg = await engine.ConfigAsync(ct);
			if (channel != "none" && cfg.Bool("msg.invite"))
			{
				// In-app for the member (there is no WhatsApp / SMS provider): the guests were emailed; the list has a
				// "Send on WhatsApp" button per guest for the member's own phone.
				string ist = IstClock.ToIst(b.StartUtc).ToString("ddd d MMM, h:mm tt", CultureInfo.InvariantCulture);
				Db.Notifications.Add(new Notification
				{
					UserId = b.CustomerId,
					Audience = NotificationAudience.SingleUser,
					Title = invited == 1 ? "Your guest has been invited" : "Your guests have been invited",
					Message = $"{b.RoomName}, {ist}: {(invited == 1 ? "one guest was" : invited + " guests were")} sent an invitation by email with their pass number. Open the list to send it on WhatsApp too.",
					Category = NotificationCategory.MeetingRoom,
					Priority = NotificationPriority.Normal,
					ReferenceType = "VisitorAttendees",
					ReferenceId = bookingId,
					ActionLabel = "Who is coming",
					ActionRoute = $"/bookings/{bookingId}/attendees",
					SentUtc = now
				});
			}
		}
		await StatusAsync(bookingId, b.Capacity, ct);
		await Db.SaveChangesAsync(ct);
		if (invited > 0)
		{
			engine.Signal.Bump();
			logger.LogInformation("Who is coming: booking {BookingId} confirmed, {Count} guest(s) expected and invited", bookingId, invited);
		}
		return (invited, anyOptedOut);
	}

	/// <summary>The booking was cancelled or released: its guests' Expected visits are cancelled. Nothing is sent to them.</summary>
	public async Task<int> CancelForBookingAsync(long bookingId, string why, CancellationToken ct)
	{
		DateTime now = engine.Now;
		List<VisitorVisit> open = await Db.Set<VisitorVisit>()
			.Where(v => v.BookingId == bookingId && v.RegisteredVia == VisitRegisteredVia.Attendees && v.State == VisitState.Expected).ToListAsync(ct);
		foreach (VisitorVisit v in open)
		{
			v.State = VisitState.Cancelled;
			v.ClosedUtc = now;
			v.UpdatedUtc = now;
			engine.Event(v.VisitId, "cancelled", null, "Bookings", why + " Nothing was sent to the guest.");
		}
		if (open.Count > 0)
		{
			await Db.SaveChangesAsync(ct);
			engine.Signal.Bump();
		}
		return open.Count;
	}

	/// <summary>"4 of 6 named": the booker, members and named guests against every row on the list. Complete = no
	/// "name to follow" rows left (the flag written back for the booking, in its side table).</summary>
	public async Task<BookingAttendeeStatus> StatusAsync(long bookingId, int capacity, CancellationToken ct)
	{
		List<BookingAttendeeKind> kinds = await Db.Set<BookingAttendee>().Where(a => a.BookingId == bookingId && a.RemovedUtc == null).Select(a => a.Kind).ToListAsync(ct);
		// Rows added in this unit of work but not saved yet count too.
		kinds.AddRange(Db.ChangeTracker.Entries<BookingAttendee>().Where(e => e.State == EntityState.Added && e.Entity.BookingId == bookingId && e.Entity.RemovedUtc == null)
			.Select(e => e.Entity.Kind));
		int follow = kinds.Count(k => k == BookingAttendeeKind.ToFollow);
		DateTime now = engine.Now;
		BookingAttendeeStatus? s = await Db.Set<BookingAttendeeStatus>().FirstOrDefaultAsync(x => x.BookingId == bookingId, ct);
		if (s == null)
		{
			s = new BookingAttendeeStatus { BookingId = bookingId };
			Db.Set<BookingAttendeeStatus>().Add(s);
		}
		s.NamedCount = 1 + kinds.Count - follow;
		s.Seats = Math.Max(capacity, 1);
		s.IsComplete = follow == 0;
		s.UpdatedUtc = now;
		return s;
	}

	/// <summary>
	/// Safety net, every 30 seconds: a confirmed booking whose guests still have no visit two minutes after the
	/// confirmation is materialised; Expected guests of a booking that was cancelled or released are cancelled.
	/// </summary>
	public async Task<int> SweepAsync(CancellationToken ct)
	{
		DateTime now = engine.Now;
		DateTime settled = now.AddMinutes(-2);
		List<long> confirm = await (from a in Db.Set<BookingAttendee>().AsNoTracking()
			join x in Db.Bookings.IgnoreQueryFilters().AsNoTracking() on a.BookingId equals x.BookingId
			where a.RemovedUtc == null && a.Kind == BookingAttendeeKind.Guest && a.VisitId == null && a.AddedUtc < settled
				&& (x.Status == BookingStatus.Confirmed || x.Status == BookingStatus.CheckedIn) && x.EndUtc > now && (x.ModifiedDate ?? x.CreatedDate) < settled
			select x.BookingId).Distinct().Take(50).ToListAsync(ct);
		int n = 0;
		foreach (long id in confirm)
		{
			n += (await MaterialiseAsync(id, "whatsapp", true, ct)).Invited;
		}
		List<long> gone = await (from v in Db.Set<VisitorVisit>().AsNoTracking()
			join x in Db.Bookings.IgnoreQueryFilters().AsNoTracking() on v.BookingId equals (long?)x.BookingId
			where v.RegisteredVia == VisitRegisteredVia.Attendees && v.State == VisitState.Expected
				&& (x.Status == BookingStatus.Cancelled || x.Status == BookingStatus.Expired)
			select x.BookingId).Distinct().Take(50).ToListAsync(ct);
		foreach (long id in gone)
		{
			n += await CancelForBookingAsync(id, "The booking was cancelled or released.", ct);
		}
		return n;
	}
}
