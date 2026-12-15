using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using ClosedXML.Excel;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Visitors;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Entities.Visitors;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.BackgroundJobs;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>
/// Customer portal (sections 8, 9, 10, 17.2). The member is always the signed-in user (18.1): nothing here takes a
/// member id, and another member's visit or booking answers 404.
/// </summary>
public class VisitorPortalService(VisitorEngine engine, VisitorAttendeeFlow flow, ICurrentUser user) : IVisitorPortalService
{
	private Persistence.RegalisDbContext Db => engine.Db;
	private DateTime Now => engine.Now;

	private const string BlockedMessage = "This invitation cannot be sent. Please call the front desk.";
	private const string OptedOutMessage = "This person has asked us not to message them. You can still invite them — you will need to send them the details yourself.";

	private static readonly string[] Words = { "Nobody", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
		"Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen", "Twenty" };

	private static string Word(int n, bool lower = false)
	{
		string w = n >= 0 && n < Words.Length ? Words[n] : n.ToString(CultureInfo.InvariantCulture);
		return lower ? w.ToLowerInvariant() : w;
	}

	private static AppValidationException Field(string field, string message) => new(new List<ApiError> { new ApiError("VALIDATION_ERROR", message, field) });

	private long Me
	{
		get
		{
			if (!user.IsAuthenticated || user.UserType != UserType.Customer)
			{
				throw new ForbiddenException("Visitors in the customer portal are for members.");
			}
			return user.UserId;
		}
	}

	private async Task<User> MemberAsync(CancellationToken ct) =>
		await Db.Users.AsNoTracking().FirstAsync(u => u.UserId == Me, ct);

	private async Task<VisitorVisit> MyVisitAsync(long id, CancellationToken ct) =>
		await Db.Set<VisitorVisit>().FirstOrDefaultAsync(v => v.VisitId == id && v.HostMemberId == Me && (v.RegisteredByMemberId == Me || v.RegisteredVia == VisitRegisteredVia.Attendees), ct)
		?? throw new NotFoundException("Visit", id);

	// ---- 8 People coming to see you ------------------------------------------------------------------

	public async Task<PortalVisitorsDto> OverviewAsync(CancellationToken ct = default)
	{
		long me = Me;
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		DateTime today = engine.TodayIst;
		DateTime monthStart = new DateTime(today.Year, today.Month, 1);
		List<VisitorVisit> mine = await Db.Set<VisitorVisit>().AsNoTracking().Where(v => v.HostMemberId == me).ToListAsync(ct);
		List<VisitorVisit> here = mine.Where(v => v.State == VisitState.Arrived).OrderBy(v => v.ArrivedUtc).ToList();
		List<VisitorVisit> coming = mine.Where(v => (v.State == VisitState.Expected || v.State == VisitState.Waiting) && v.VisitDate >= today)
			.OrderBy(v => v.VisitDate).ThenBy(v => v.ExpectedUtc).ToList();
		List<VisitorVisit> expectedToday = coming.Where(v => v.VisitDate == today).ToList();
		int month = mine.Count(v => v.ArrivedUtc.HasValue && v.VisitDate >= monthStart);
		int noShows = mine.Count(v => v.State == VisitState.NoShow && v.VisitDate >= today.AddDays(-30));
		string? hereNote = here.Count is > 0 and <= 2 ? string.Join(", ", here.Select(v => $"{v.VisitorName}, since {VisitorEngine.IstTime(v.ArrivedUtc!.Value)}")) : null;
		VisitorVisit? next = expectedToday.FirstOrDefault(v => v.State == VisitState.Expected);
		string? nextNote = next == null ? null : $"Next: {next.VisitorName}" + (next.ExpectedUtc.HasValue ? " at " + VisitorEngine.IstTime(next.ExpectedUtc.Value) : "");
		PortalVisitFiguresDto figures = new PortalVisitFiguresDto(here.Count, hereNote, expectedToday.Count, nextNote, month, noShows);
		List<long> ids = here.Concat(coming).Select(v => v.VisitId).ToList();
		Dictionary<long, VisitorInvitation> invs = (await Db.Set<VisitorInvitation>().AsNoTracking().Where(i => ids.Contains(i.VisitId)).ToListAsync(ct))
			.GroupBy(i => i.VisitId).ToDictionary(g => g.Key, g => g.OrderByDescending(i => i.InvitationId).First());
		Dictionary<long, DateTime> messaged = (await Db.Set<VisitorEvent>().AsNoTracking().Where(e => e.VisitId != null && ids.Contains(e.VisitId.Value) && e.Kind == "host_message")
			.Select(e => new { e.VisitId, e.AtUtc }).ToListAsync(ct)).GroupBy(e => e.VisitId!.Value).ToDictionary(g => g.Key, g => g.Min(e => e.AtUtc));
		string myName = (await MemberAsync(ct)).FullName;
		List<PortalVisitRowDto> hereRows = await PortalRowsAsync(here, invs, messaged, myName, ct);
		List<PortalVisitRowDto> comingRows = await PortalRowsAsync(coming, invs, messaged, myName, ct);
		List<PortalHistoryRowDto> history = mine.Where(v => v.AnonymisedUtc == null && v.State != VisitState.Cancelled)
			.GroupBy(v => v.VisitorId)
			.Select(g =>
			{
				VisitorVisit last = g.OrderByDescending(v => v.VisitDate).ThenByDescending(v => v.VisitId).First();
				return new PortalHistoryRowDto(g.Key, last.VisitorName, last.VisitorMobile, last.VisitorCompany, last.VisitorEmail,
					last.ArrivedUtc ?? last.ExpectedUtc ?? last.CreatedUtc, g.Count(v => v.ArrivedUtc.HasValue), VisitorEngine.StateLabel(last.State));
			})
			.OrderByDescending(h => h.LastVisitUtc).Take(100).ToList();
		return new PortalVisitorsDto(figures, hereRows, comingRows, history, cfg.MaxGuests, cfg.MaxDaysAhead);
	}

	private async Task<List<PortalVisitRowDto>> PortalRowsAsync(List<VisitorVisit> visits, Dictionary<long, VisitorInvitation> invs, Dictionary<long, DateTime> messaged, string myName, CancellationToken ct)
	{
		List<long> bookingIds = visits.Where(v => v.BookingId.HasValue).Select(v => v.BookingId!.Value).Distinct().ToList();
		Dictionary<long, string> rooms = await (from b in Db.Bookings.AsNoTracking()
			join w in Db.Workspaces.AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			where bookingIds.Contains(b.BookingId)
			select new { b.BookingId, w.WorkspaceName }).ToDictionaryAsync(x => x.BookingId, x => x.WorkspaceName, ct);
		List<PortalVisitRowDto> rows = new();
		foreach (VisitorVisit v in visits)
		{
			VisitorInvitation? inv = invs.GetValueOrDefault(v.VisitId);
			string? wa = inv != null && v.State == VisitState.Expected ? await engine.WhatsAppLinkAsync(v, inv, myName, ct) : null;
			rows.Add(new PortalVisitRowDto(v.VisitId, v.Code, (byte)v.State, VisitorEngine.StateLabel(v.State), v.VisitorName, v.VisitorMobile, v.VisitorCompany, v.VisitorEmail,
				v.VisitDate, v.ExpectedUtc, v.ExpectedUntilUtc, v.ArrivedUtc, v.DepartedUtc, (byte)v.Purpose, VisitorEngine.PurposeLabel(v.Purpose), v.DeskNote,
				v.BookingId, v.BookingId.HasValue ? rooms.GetValueOrDefault(v.BookingId.Value) : null, VisitorEngine.InvitationState(inv), wa,
				messaged.TryGetValue(v.VisitId, out DateTime m) ? m : null, !v.ArrivedUtc.HasValue && v.RegisteredVia == VisitRegisteredVia.Invitation));
		}
		return rows;
	}

	// ---- 9.1 saved contacts ------------------------------------------------------------------------------

	public async Task<List<VisitorContactDto>> ContactsAsync(CancellationToken ct = default)
	{
		long me = Me;
		List<long> hidden = await Db.Set<VisitorContactHidden>().AsNoTracking().Where(h => h.MemberUserId == me).Select(h => h.VisitorId).ToListAsync(ct);
		List<VisitorVisit> invited = await Db.Set<VisitorVisit>().AsNoTracking()
			.Where(v => v.RegisteredByMemberId == me && v.AnonymisedUtc == null && v.VisitorMobile != null && !hidden.Contains(v.VisitorId))
			.OrderByDescending(v => v.CreatedUtc).Take(400).ToListAsync(ct);
		return invited.GroupBy(v => v.VisitorId).Select(g => g.First()).Take(8)
			.Select(v => new VisitorContactDto(v.VisitorId, v.VisitorName, v.VisitorMobile, v.VisitorCompany, v.VisitorEmail, v.CreatedUtc)).ToList();
	}

	public async Task HideContactAsync(long visitorId, CancellationToken ct = default)
	{
		long me = Me;
		if (!await Db.Set<VisitorContactHidden>().AnyAsync(h => h.MemberUserId == me && h.VisitorId == visitorId, ct))
		{
			Db.Set<VisitorContactHidden>().Add(new VisitorContactHidden { MemberUserId = me, VisitorId = visitorId, HiddenUtc = Now });
			await Db.SaveChangesAsync(ct);
		}
	}

	// ---- 9 Inviting a guest ---------------------------------------------------------------------------------

	private (DateTime Date, DateTime FromUtc, DateTime? UntilUtc) When(string? date, string? from, string? until, VisitorConfig cfg)
	{
		if (!DateTime.TryParseExact(date, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out DateTime d))
		{
			throw Field("date", "Pick a date.");
		}
		DateTime today = engine.TodayIst;
		if (d.Date < today)
		{
			throw new BusinessRuleException("That date has gone. If they are already downstairs, invite them for today.", "VISITOR_PAST_DATE");
		}
		if (d.Date > today.AddDays(cfg.MaxDaysAhead))
		{
			throw new BusinessRuleException($"That date is more than {cfg.MaxDaysAhead} days away. Check the year.", "VISITOR_TOO_FAR");
		}
		if (!TimeSpan.TryParseExact(from, "hh\\:mm", CultureInfo.InvariantCulture, out TimeSpan f))
		{
			throw Field("from", "Pick a time.");
		}
		DateTime? u = null;
		if (!string.IsNullOrWhiteSpace(until))
		{
			if (!TimeSpan.TryParseExact(until, "hh\\:mm", CultureInfo.InvariantCulture, out TimeSpan t) || t <= f)
			{
				throw Field("until", "Until is after From, or leave it empty.");
			}
			u = IstClock.ToUtc(d.Date.Add(t));
		}
		return (d.Date, IstClock.ToUtc(d.Date.Add(f)), u);
	}

	public async Task<InviteResultDto> InviteAsync(InviteRequest r, CancellationToken ct = default)
	{
		long me = Me;
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		List<InviteGuestDto> guests = (r.Guests ?? new()).Where(g => !string.IsNullOrWhiteSpace(g.Name) || !string.IsNullOrWhiteSpace(g.Mobile)).ToList();
		if (guests.Count == 0)
		{
			throw Field("guests", "Add at least one guest.");
		}
		if (guests.Count > cfg.MaxGuests)
		{
			throw new BusinessRuleException($"You can invite up to {Word(cfg.MaxGuests, true)} people at once. For a larger group, book a meeting room — that screen is built for a list.", "VISITOR_TOO_MANY");
		}
		(DateTime date, DateTime fromUtc, DateTime? untilUtc) = When(r.Date, r.From, r.Until, cfg);
		VisitPurpose purpose = VisitorEngine.Purpose(r.Purpose, false);
		List<(string Name, string Mobile, string? Company, string? Email)> clean = new();
		for (int i = 0; i < guests.Count; i++)
		{
			string? name = VisitorEngine.Clip(guests[i].Name, 120) ?? throw Field($"guests[{i}].name", "Please give each guest a name.");
			string? mobile = VisitorEngine.NormaliseMobile(guests[i].Mobile);
			if (mobile == null)
			{
				throw Field($"guests[{i}].mobile", string.IsNullOrWhiteSpace(guests[i].Mobile)
					? "A mobile number is how the front desk will find them. It is the one thing that cannot be left out."
					: "That does not look like a mobile number.");
			}
			if (clean.Any(c => c.Mobile == mobile))
			{
				throw Field($"guests[{i}].mobile", "The same mobile number is on two guests.");
			}
			clean.Add((name, mobile, VisitorEngine.Clip(guests[i].Company, 120), VisitorEngine.Clip(guests[i].Email, 160)));
		}
		foreach (var g in clean)
		{
			if (await engine.BlockedAsync(g.Mobile, ct))
			{
				await engine.BlockAlertAsync(g.Mobile, "a cabin invitation (customer portal)", ct);
				throw new ConflictException(BlockedMessage, "VISITOR_NOT_SENT");
			}
		}
		User member = await MemberAsync(ct);
		int location = await engine.DefaultLocationIdAsync(ct, me);
		List<Visitor> people = new();
		foreach (var g in clean)
		{
			people.Add(await engine.PersonAsync(g.Mobile, g.Name, g.Company, g.Email, ct));
		}
		List<VisitorVisit> visits = new();
		for (int i = 0; i < clean.Count; i++)
		{
			VisitorVisit v = engine.NewVisit(people[i], location, VisitRegisteredVia.Invitation, VisitState.Expected, VisitHostKind.Member, me, purpose, date);
			v.VisitorEmail = clean[i].Email;
			v.RegisteredByMemberId = me;
			v.ExpectedUtc = fromUtc;
			v.ExpectedUntilUtc = untilUtc;
			v.DeskNote = VisitorEngine.Clip(r.DeskNote, 140);
			visits.Add(v);
		}
		await engine.SaveAsync(ct);
		List<InviteResultRowDto> result = new();
		bool anyOptedOut = false;
		foreach (VisitorVisit v in visits)
		{
			engine.Event(v.VisitId, "registered", null, member.FullName, $"Invited by {member.FullName} for {VisitorEngine.IstDateText(v.VisitDate)} at {VisitorEngine.IstTime(fromUtc)}.", byMember: me);
			VisitorInvitation inv = await engine.InvitationAsync(v, r.Channel ?? "whatsapp", r.EmailToo, ct);
			await Db.SaveChangesAsync(ct);
			(string? link, string? emailState, bool optedOut) = await engine.SendInvitationAsync(v, inv, member.FullName, ct);
			anyOptedOut |= optedOut;
			result.Add(new InviteResultRowDto(v.VisitId, v.Code, v.VisitorName, link, emailState, optedOut));
		}
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		string msg = anyOptedOut ? OptedOutMessage
			: (r.Channel == "none" ? "Saved. Nothing was sent — they are on the arrivals list." : $"Saved. {(visits.Count == 1 ? "They are" : "Everyone is")} on the arrivals list.");
		return new InviteResultDto(result, msg);
	}

	public async Task<PortalVisitRowDto> UpdateAsync(long id, UpdateInvitationRequest r, CancellationToken ct = default)
	{
		VisitorVisit v = await MyVisitAsync(id, ct);
		if (v.ArrivedUtc.HasValue)
		{
			throw new BusinessRuleException("They are already here, so this cannot be changed now.", "VISITOR_ARRIVED");
		}
		if (VisitorEngine.IsFinal(v.State) || v.RegisteredVia != VisitRegisteredVia.Invitation)
		{
			throw new BusinessRuleException(v.RegisteredVia == VisitRegisteredVia.Attendees ? "Change meeting guests on the attendee list." : "This invitation is closed.", "VISITOR_CLOSED");
		}
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		User member = await MemberAsync(ct);
		void Change(string field, string? oldV, string? newV)
		{
			if ((oldV ?? "") != (newV ?? ""))
			{
				engine.Event(v.VisitId, "edited", null, member.FullName, null, field, oldV, newV, byMember: Me);
			}
		}
		if (r.Name != null)
		{
			string name = VisitorEngine.Clip(r.Name, 120) ?? throw Field("name", "Please give the guest's name.");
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
		if (r.Purpose.HasValue)
		{
			VisitPurpose p = VisitorEngine.Purpose(r.Purpose.Value, false);
			Change("Reason", VisitorEngine.PurposeLabel(v.Purpose), VisitorEngine.PurposeLabel(p));
			v.Purpose = p;
		}
		if (r.Mobile != null)
		{
			string m = VisitorEngine.NormaliseMobile(r.Mobile) ?? throw Field("mobile", string.IsNullOrWhiteSpace(r.Mobile)
				? "A mobile number is how the front desk will find them. It is the one thing that cannot be left out." : "That does not look like a mobile number.");
			if (m != v.VisitorMobile)
			{
				if (await engine.BlockedAsync(m, ct))
				{
					await engine.BlockAlertAsync(m, "a cabin invitation (customer portal, change)", ct);
					throw new ConflictException(BlockedMessage, "VISITOR_NOT_SENT");
				}
				Change("Mobile", v.VisitorMobile, m);
				Visitor person = await engine.PersonAsync(m, v.VisitorName, v.VisitorCompany, v.VisitorEmail, ct);
				v.VisitorId = person.VisitorId;
				v.VisitorMobile = m;
			}
		}
		if (r.Date != null || r.From != null || r.Until != null)
		{
			string date = r.Date ?? v.VisitDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
			string from = r.From ?? (v.ExpectedUtc.HasValue ? IstClock.ToIst(v.ExpectedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : "09:00");
			(DateTime d, DateTime f, DateTime? u) = When(date, from, r.Until, cfg);
			Change("Expected", VisitorEngine.IstDateText(v.VisitDate) + (v.ExpectedUtc.HasValue ? " " + VisitorEngine.IstTime(v.ExpectedUtc.Value) : ""), VisitorEngine.IstDateText(d) + " " + VisitorEngine.IstTime(f));
			v.VisitDate = d;
			v.ExpectedUtc = f;
			v.ExpectedUntilUtc = u;
		}
		v.UpdatedUtc = Now;
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		Dictionary<long, VisitorInvitation> invs = (await Db.Set<VisitorInvitation>().AsNoTracking().Where(i => i.VisitId == id).ToListAsync(ct))
			.GroupBy(i => i.VisitId).ToDictionary(g => g.Key, g => g.OrderByDescending(i => i.InvitationId).First());
		return (await PortalRowsAsync(new List<VisitorVisit> { v }, invs, new(), member.FullName, ct)).Single();
	}

	public async Task CancelAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await MyVisitAsync(id, ct);
		if (v.ArrivedUtc.HasValue)
		{
			throw new BusinessRuleException("They are already here. If they have left, ask the front desk to check them out.", "VISITOR_ARRIVED");
		}
		if (VisitorEngine.IsFinal(v.State))
		{
			throw new BusinessRuleException("This invitation is already closed.", "VISITOR_CLOSED");
		}
		v.State = VisitState.Cancelled;
		v.ClosedUtc = Now;
		v.UpdatedUtc = Now;
		User member = await MemberAsync(ct);
		// 8.2: the guest is sent nothing.
		engine.Event(v.VisitId, "cancelled", null, member.FullName, "Cancelled by the member. Nothing was sent to the guest.", byMember: Me);
		await Db.Set<BookingAttendee>().Where(a => a.VisitId == v.VisitId && a.RemovedUtc == null).ExecuteUpdateAsync(s => s.SetProperty(a => a.RemovedUtc, (DateTime?)Now), ct);
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
	}

	public async Task<InviteResultRowDto> ResendAsync(long id, CancellationToken ct = default)
	{
		VisitorVisit v = await MyVisitAsync(id, ct);
		if (v.ArrivedUtc.HasValue || VisitorEngine.IsFinal(v.State))
		{
			throw new BusinessRuleException("They are already here, so there is nothing to send.", "VISITOR_ARRIVED");
		}
		VisitorInvitation inv = await Db.Set<VisitorInvitation>().Where(i => i.VisitId == id).OrderByDescending(i => i.InvitationId).FirstOrDefaultAsync(ct)
			?? await engine.InvitationAsync(v, "whatsapp", !string.IsNullOrWhiteSpace(v.VisitorEmail), ct);
		if (inv.InvitationId == 0)
		{
			await Db.SaveChangesAsync(ct);
		}
		if (inv.Channel == "none")
		{
			inv.Channel = "whatsapp";
		}
		User member = await MemberAsync(ct);
		(string? link, string? emailState, bool optedOut) = await engine.SendInvitationAsync(v, inv, member.FullName, ct);
		await Db.SaveChangesAsync(ct);
		return new InviteResultRowDto(v.VisitId, v.Code, v.VisitorName, link, emailState, optedOut);
	}

	public async Task<VisitorExportFile> ExportAsync(CancellationToken ct = default)
	{
		long me = Me;
		List<VisitorVisit> visits = await Db.Set<VisitorVisit>().AsNoTracking().Where(v => v.HostMemberId == me)
			.OrderByDescending(v => v.VisitDate).ThenByDescending(v => v.VisitId).Take(20000).ToListAsync(ct);
		using XLWorkbook wb = new XLWorkbook();
		IXLWorksheet ws = wb.Worksheets.Add("My visitors");
		string[] head = { "Date", "Pass", "Guest", "Mobile", "Company", "Reason", "Expected", "Checked in", "Checked out", "What happened" };
		for (int i = 0; i < head.Length; i++)
		{
			ws.Cell(1, i + 1).Value = head[i];
		}
		ws.Row(1).Style.Font.Bold = true;
		int row = 2;
		foreach (VisitorVisit v in visits)
		{
			bool anon = v.AnonymisedUtc.HasValue;
			ws.Cell(row, 1).Value = v.VisitDate.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
			ws.Cell(row, 2).Value = v.Code;
			ws.Cell(row, 3).Value = anon ? "Name removed" : v.VisitorName;
			ws.Cell(row, 4).Value = anon ? "" : v.VisitorMobile ?? "";
			ws.Cell(row, 5).Value = anon ? "" : v.VisitorCompany ?? "";
			ws.Cell(row, 6).Value = VisitorEngine.PurposeLabel(v.Purpose);
			ws.Cell(row, 7).Value = v.ExpectedUtc.HasValue ? IstClock.ToIst(v.ExpectedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : "";
			ws.Cell(row, 8).Value = v.ArrivedUtc.HasValue ? IstClock.ToIst(v.ArrivedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : "";
			ws.Cell(row, 9).Value = v.DepartedUtc.HasValue ? IstClock.ToIst(v.DepartedUtc.Value).ToString("HH:mm", CultureInfo.InvariantCulture) : "";
			ws.Cell(row, 10).Value = VisitorEngine.StateLabel(v.State);
			row++;
		}
		ws.Columns().AdjustToContents(1, Math.Min(row, 200));
		using MemoryStream ms = new MemoryStream();
		wb.SaveAs(ms);
		return new VisitorExportFile(ms.ToArray(), $"my-visitors-{engine.TodayIst:yyyy-MM-dd}.xlsx");
	}

	// ---- 10 Who is coming to this meeting -----------------------------------------------------------------
	// Who is coming (15 Dec 2026): the list is first typed in the booking wizard and saved on the PENDING booking; the
	// guests' visits and invitations are created only when the booking is confirmed (VisitorAttendeeFlow). This screen
	// is the EDIT screen afterwards: only people newly added are invited.

	private const string BlockedRowMessage = "This guest cannot be added. Please call the front desk.";

	private sealed record BookingInfo(long BookingId, long CustomerId, string BookingNumber, string RoomName, string? Floor, int Seats, DateTime StartUtc, DateTime EndUtc,
		BookingStatus Status, string TypeCode, string BookedBy, string? Company, int LocationId);

	private sealed record Guest(string Name, string Mobile, string? Company, string Email);

	private sealed record ParsedList(List<long> MemberIds, List<Guest> Guests, int ToFollow);

	private static readonly Regex EmailRx = new(@"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", RegexOptions.CultureInvariant);

	private async Task<BookingInfo> BookingAsync(long bookingId, bool ownerOnly, CancellationToken ct)
	{
		long me = Me;
		BookingInfo? b = await (from x in Db.Bookings.AsNoTracking()
			join w in Db.Workspaces.IgnoreQueryFilters().AsNoTracking() on x.WorkspaceId equals w.WorkspaceId
			join t in Db.WorkspaceTypes.IgnoreQueryFilters().AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
			join u in Db.Users.IgnoreQueryFilters().AsNoTracking() on x.CustomerId equals u.UserId
			where x.BookingId == bookingId
			select new BookingInfo(x.BookingId, x.CustomerId, x.BookingNumber, w.WorkspaceName, w.FloorNumber, w.Capacity, x.StartUtc, x.EndUtc, x.Status, t.TypeCode, u.FullName, u.CompanyName, x.LocationId))
			.FirstOrDefaultAsync(ct);
		bool allowed = b != null && (b.CustomerId == me || (!ownerOnly && await Db.Set<BookingAttendee>().AnyAsync(a => a.BookingId == bookingId && a.MemberUserId == me && a.RemovedUtc == null, ct)));
		if (b == null || !allowed)
		{
			throw new NotFoundException("Booking", bookingId);
		}
		if (b.TypeCode != "MEETING_ROOM")
		{
			throw new BusinessRuleException("Attendee lists are for meeting room bookings.", "VISITOR_NOT_MEETING");
		}
		return b;
	}

	private static string? OverWarning(int named, int seats) =>
		named > seats ? $"{Word(named)} people for a {Word(seats, true)}-seat room. That is fine if you are bringing chairs — the front desk will be told to expect {Word(named, true)}." : null;

	/// <summary>attendees_required_to_pay: off (the step can be skipped), soft (default: "I don't know everyone yet" lets
	/// the member continue), hard (at least one person besides the booker). Asking for names switched off = off.</summary>
	private static string RequiredToPay(VisitorConfig cfg)
	{
		if (!cfg.Bool("rooms.requireAttendees"))
		{
			return "off";
		}
		string v = cfg.Get("rooms.attendeesRequiredToPay").Trim().ToLowerInvariant();
		return v is "off" or "hard" ? v : "soft";
	}

	/// <summary>
	/// Checks every row and reports every problem at once (field attendees[i].name / .mobile / .email). Name 2-120
	/// characters; a valid 10-digit Indian mobile, stored digits only; an email in a valid format; the same mobile or
	/// email twice is refused on the second row. A guest on the do-not-admit list is refused on that row only, with
	/// nothing more said; the owner and managers are alerted. Kind 3 rows are "name to follow" seats.
	/// </summary>
	private async Task<ParsedList> ParseAsync(List<AttendeeInputDto> input, string? company, ICollection<string> alreadyOn, CancellationToken ct)
	{
		long me = Me;
		List<ApiError> errors = new();
		List<long> memberIds = new();
		List<Guest> guests = new();
		HashSet<string> mobiles = new();
		HashSet<string> emails = new(StringComparer.OrdinalIgnoreCase);
		int follow = 0;
		company = company?.Trim();
		for (int i = 0; i < input.Count; i++)
		{
			AttendeeInputDto a = input[i];
			if (a.Kind == (byte)BookingAttendeeKind.Member)
			{
				if (!a.MemberUserId.HasValue || a.MemberUserId == me || memberIds.Contains(a.MemberUserId.Value))
				{
					continue;
				}
				bool sameCompany = !string.IsNullOrEmpty(company) && await engine.Members().AnyAsync(u => u.UserId == a.MemberUserId.Value && u.CompanyName != null && u.CompanyName.Trim() == company, ct);
				if (!sameCompany)
				{
					errors.Add(new ApiError("VALIDATION_ERROR", "Members are picked from your own company. Add anybody else as a guest.", $"attendees[{i}]"));
					continue;
				}
				memberIds.Add(a.MemberUserId.Value);
				continue;
			}
			if (a.Kind == (byte)BookingAttendeeKind.ToFollow)
			{
				follow++;
				continue;
			}
			string name = (a.Name ?? "").Trim();
			string emailRaw = (a.Email ?? "").Trim();
			if (name.Length == 0 && string.IsNullOrWhiteSpace(a.Mobile) && emailRaw.Length == 0 && string.IsNullOrWhiteSpace(a.Company))
			{
				continue;
			}
			bool bad = false;
			void Err(string field, string message)
			{
				errors.Add(new ApiError("VALIDATION_ERROR", message, $"attendees[{i}].{field}"));
				bad = true;
			}
			if (name.Length == 0)
			{
				Err("name", "Please give each guest a name.");
			}
			else if (name.Length < 2)
			{
				Err("name", "A name needs at least 2 characters.");
			}
			else if (name.Length > 120)
			{
				Err("name", "A name can be up to 120 characters.");
			}
			string? mobile = VisitorEngine.NormaliseMobile(a.Mobile);
			if (mobile == null)
			{
				Err("mobile", string.IsNullOrWhiteSpace(a.Mobile) ? "A mobile number is needed: it is how the front desk finds them." : "That is not a valid 10-digit Indian mobile number.");
			}
			else if (!mobiles.Add(mobile))
			{
				Err("mobile", "That number is already on this list.");
			}
			if (emailRaw.Length == 0)
			{
				Err("email", "An email address is needed: the invitation is sent there.");
			}
			else if (emailRaw.Length > 160 || !EmailRx.IsMatch(emailRaw))
			{
				Err("email", "That does not look like an email address.");
			}
			else if (!emails.Add(emailRaw))
			{
				Err("email", "That email is already on this list.");
			}
			if (!bad && mobile != null && !alreadyOn.Contains(mobile) && await engine.BlockedAsync(mobile, ct))
			{
				await engine.BlockAlertAsync(mobile, "a meeting room attendee list (customer portal)", ct);
				Err("mobile", BlockedRowMessage);
			}
			if (!bad)
			{
				guests.Add(new Guest(name, mobile!, VisitorEngine.Clip(a.Company, 120), emailRaw));
			}
		}
		if (errors.Count > 0)
		{
			throw new AppValidationException(errors);
		}
		return new ParsedList(memberIds, guests, follow);
	}

	/// <summary>The gate on "Continue to payment" (and on saving the list on a pending booking).</summary>
	private static void Gate(string rule, ParsedList p, bool unknown)
	{
		int beyond = p.MemberIds.Count + p.Guests.Count;
		if (beyond > 0 || rule == "off")
		{
			return;
		}
		if (rule == "hard")
		{
			throw Field("attendees", "Name at least one person besides you before you pay.");
		}
		if (!unknown && p.ToFollow == 0)
		{
			throw Field("attendees", "Name at least one person besides you, or tick \"I don't know everyone yet\".");
		}
	}

	public async Task<AttendeeListDto> AttendeesAsync(long bookingId, CancellationToken ct = default)
	{
		BookingInfo b = await BookingAsync(bookingId, false, ct);
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		bool owner = b.CustomerId == Me;
		List<BookingAttendee> rows = await Db.Set<BookingAttendee>().AsNoTracking().Where(a => a.BookingId == bookingId && a.RemovedUtc == null).OrderBy(a => a.Kind).ThenBy(a => a.AttendeeId).ToListAsync(ct);
		List<long> visitIds = rows.Where(a => a.VisitId.HasValue).Select(a => a.VisitId!.Value).ToList();
		Dictionary<long, VisitorVisit> visits = await Db.Set<VisitorVisit>().AsNoTracking().Where(v => visitIds.Contains(v.VisitId)).ToDictionaryAsync(v => v.VisitId, ct);
		Dictionary<long, VisitorInvitation> invs = (await Db.Set<VisitorInvitation>().AsNoTracking().Where(i => visitIds.Contains(i.VisitId)).ToListAsync(ct))
			.GroupBy(i => i.VisitId).ToDictionary(g => g.Key, g => g.OrderByDescending(i => i.InvitationId).First());
		List<AttendeeRowDto> list = new() { new AttendeeRowDto(null, (byte)BookingAttendeeKind.Member, b.CustomerId, b.BookedBy, null, b.Company, null, null, null, null, false, true, null) };
		foreach (BookingAttendee a in rows)
		{
			if (a.Kind == BookingAttendeeKind.ToFollow)
			{
				list.Add(new AttendeeRowDto(a.AttendeeId, (byte)a.Kind, null, $"Guest {list.Count + 1} — name to follow", null, null, null, null, null, null, owner, false, null));
				continue;
			}
			VisitorVisit? v = a.VisitId.HasValue ? visits.GetValueOrDefault(a.VisitId.Value) : null;
			string? wa = owner && v != null && v.State == VisitState.Expected && invs.TryGetValue(v.VisitId, out VisitorInvitation? inv) ? await engine.WhatsAppLinkAsync(v, inv, b.BookedBy, ct) : null;
			list.Add(new AttendeeRowDto(a.AttendeeId, (byte)a.Kind, a.MemberUserId, a.FullName, a.Kind == BookingAttendeeKind.Guest && owner ? a.MobileNumber : null, a.Company,
				owner ? a.Email : null, a.VisitId, v?.Code, v == null ? null : VisitorEngine.StateLabel(v.State), owner && (v == null || !v.ArrivedUtc.HasValue), false, wa));
		}
		int seats = Math.Max(b.Seats, 1);
		int follow = rows.Count(a => a.Kind == BookingAttendeeKind.ToFollow);
		int listed = list.Count;
		int named = listed - follow;
		bool warn = cfg.Bool("rooms.warnOverSeats");
		return new AttendeeListDto(new AttendeeBookingDto(b.BookingId, b.BookingNumber, b.RoomName, b.Floor, b.StartUtc, b.EndUtc, seats, b.BookedBy, owner,
				b.Status is BookingStatus.Cancelled or BookingStatus.Expired or BookingStatus.NoShow),
			list, named, seats, follow == 0, cfg.Bool("rooms.requireAttendees"), warn, warn ? OverWarning(listed, seats) : null,
			listed, RequiredToPay(cfg), b.Status is BookingStatus.Confirmed or BookingStatus.CheckedIn);
	}

	/// <summary>
	/// 17.2: replaces the list. On a PENDING booking (the wizard, at payment) the rows are only saved: no visit, no
	/// message. On a confirmed booking new guests get a visit (Expected) and an invitation, removed guests' visits are
	/// cancelled, unchanged rows are left alone and never messaged again. Over the seat count is a warning, never a refusal.
	/// </summary>
	public async Task<(AttendeeListDto List, string Message)> SaveAttendeesAsync(long bookingId, SaveAttendeesRequest r, CancellationToken ct = default)
	{
		long me = Me;
		BookingInfo b = await BookingAsync(bookingId, true, ct);
		if (b.Status is not (BookingStatus.Pending or BookingStatus.Confirmed or BookingStatus.CheckedIn) || b.EndUtc <= Now)
		{
			throw new BusinessRuleException("This booking is over or cancelled, so its list cannot change.", "VISITOR_BOOKING_CLOSED");
		}
		bool pending = b.Status == BookingStatus.Pending;
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		List<BookingAttendee> current = await Db.Set<BookingAttendee>().Where(a => a.BookingId == bookingId && a.RemovedUtc == null).ToListAsync(ct);
		List<string> on = current.Where(c => c.Kind == BookingAttendeeKind.Guest && c.MobileNumber != null).Select(c => c.MobileNumber!).ToList();
		ParsedList p = await ParseAsync(r.Attendees ?? new(), b.Company, on, ct);
		if (pending)
		{
			Gate(RequiredToPay(cfg), p, r.Unknown);
		}
		List<long> currentVisitIds = current.Where(a => a.VisitId.HasValue).Select(a => a.VisitId!.Value).ToList();
		Dictionary<long, VisitorVisit> visits = await Db.Set<VisitorVisit>().Where(v => currentVisitIds.Contains(v.VisitId)).ToDictionaryAsync(v => v.VisitId, ct);
		User member = await MemberAsync(ct);
		DateTime now = Now;
		// Removed rows.
		foreach (BookingAttendee c in current.Where(c => c.Kind != BookingAttendeeKind.ToFollow))
		{
			bool keep = c.Kind == BookingAttendeeKind.Member ? p.MemberIds.Contains(c.MemberUserId ?? 0) : p.Guests.Any(g => g.Mobile == c.MobileNumber);
			if (keep)
			{
				continue;
			}
			VisitorVisit? v = c.VisitId.HasValue ? visits.GetValueOrDefault(c.VisitId.Value) : null;
			if (v != null && v.ArrivedUtc.HasValue)
			{
				throw new BusinessRuleException($"{c.FullName} is already checked in and stays on the list.", "VISITOR_ARRIVED");
			}
			c.RemovedUtc = now;
			if (v != null && !VisitorEngine.IsFinal(v.State))
			{
				v.State = VisitState.Cancelled;
				v.ClosedUtc = now;
				v.UpdatedUtc = now;
				engine.Event(v.VisitId, "cancelled", null, member.FullName, "Removed from the attendee list. Nothing was sent to the guest.", byMember: me);
			}
		}
		// "Name to follow" seats: as many as the list now has.
		List<BookingAttendee> follow = current.Where(c => c.Kind == BookingAttendeeKind.ToFollow).OrderBy(c => c.AttendeeId).ToList();
		foreach (BookingAttendee c in follow.Skip(p.ToFollow))
		{
			c.RemovedUtc = now;
		}
		for (int i = follow.Count; i < p.ToFollow; i++)
		{
			Db.Set<BookingAttendee>().Add(new BookingAttendee { BookingId = bookingId, Kind = BookingAttendeeKind.ToFollow, FullName = VisitorAttendeeFlow.FollowName, AddedUtc = now });
		}
		// Unchanged guests: details follow what the member typed, until they arrive.
		foreach (BookingAttendee c in current.Where(c => c.RemovedUtc == null && c.Kind == BookingAttendeeKind.Guest))
		{
			Guest g = p.Guests.First(x => x.Mobile == c.MobileNumber);
			VisitorVisit? v = c.VisitId.HasValue ? visits.GetValueOrDefault(c.VisitId.Value) : null;
			if (c.FullName != g.Name || c.Company != g.Company || c.Email != g.Email)
			{
				if (v != null && !v.ArrivedUtc.HasValue)
				{
					if (v.VisitorName != g.Name)
					{
						engine.Event(v.VisitId, "edited", null, member.FullName, null, "Name", v.VisitorName, g.Name, me);
					}
					if ((v.VisitorCompany ?? "") != (g.Company ?? ""))
					{
						engine.Event(v.VisitId, "edited", null, member.FullName, null, "Company", v.VisitorCompany, g.Company, me);
					}
					v.VisitorName = g.Name;
					v.VisitorCompany = g.Company;
					v.VisitorEmail = g.Email;
					v.UpdatedUtc = now;
				}
				c.FullName = g.Name;
				c.Company = g.Company;
				c.Email = g.Email;
			}
		}
		// New members: no visit; they are already allowed in (10.2).
		Dictionary<long, User> users = await Db.Users.AsNoTracking().Where(u => p.MemberIds.Contains(u.UserId)).ToDictionaryAsync(u => u.UserId, ct);
		foreach (long id in p.MemberIds.Where(id => !current.Any(c => c.Kind == BookingAttendeeKind.Member && c.MemberUserId == id)))
		{
			User u = users[id];
			Db.Set<BookingAttendee>().Add(new BookingAttendee { BookingId = bookingId, Kind = BookingAttendeeKind.Member, MemberUserId = id, FullName = u.FullName, Company = u.CompanyName, AddedUtc = now });
		}
		// New guests: a row with no visit yet. The visit and the invitation come with the confirmation.
		foreach (Guest g in p.Guests.Where(g => !current.Any(c => c.Kind == BookingAttendeeKind.Guest && c.MobileNumber == g.Mobile)))
		{
			Db.Set<BookingAttendee>().Add(new BookingAttendee { BookingId = bookingId, Kind = BookingAttendeeKind.Guest, FullName = g.Name, MobileNumber = g.Mobile,
				Company = g.Company, Email = g.Email, AddedUtc = now });
		}
		BookingAttendeeStatus s = await flow.StatusAsync(bookingId, b.Seats, ct);
		// Names given in the wizard: the one-time "who is coming" prompt after booking is not needed.
		s.PromptedUtc ??= now;
		await Db.SaveChangesAsync(ct);
		int invited = 0;
		bool anyOptedOut = false;
		if (!pending)
		{
			(invited, anyOptedOut) = await flow.MaterialiseAsync(bookingId, r.Channel ?? "whatsapp", r.EmailToo, ct);
		}
		engine.Signal.Bump();
		AttendeeListDto list = await AttendeesAsync(bookingId, ct);
		string message = pending ? "Saved with your booking. Nobody is told anything until the booking is confirmed."
			: anyOptedOut ? "Saved. " + OptedOutMessage
			: list.Warning != null ? "Saved. " + list.Warning
			: invited > 0 ? $"Saved. {Word(invited)} new guest{(invited == 1 ? " is" : "s are")} on the arrivals list." : "Saved.";
		return (list, message);
	}

	/// <summary>The Who is coming step of the booking wizard, before any booking exists.</summary>
	public async Task<AttendeeSetupDto> AttendeeSetupAsync(long? workspaceId, DateTime? startUtc, CancellationToken ct = default)
	{
		long me = Me;
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		User m = await MemberAsync(ct);
		List<CompanyMemberDto> members = await CompanyMembersAsync(ct);
		List<AttendeeInputDto> draft = new();
		long? draftId = null;
		if (workspaceId.HasValue && startUtc.HasValue)
		{
			DateTime start = DateTime.SpecifyKind(startUtc.Value.ToUniversalTime(), DateTimeKind.Utc);
			DateTime since = Now.AddHours(-24);
			// Names typed for this room and start on a try that was never confirmed (abandoned, failed wallet payment,
			// pay later refused): offered back so a retry does not mean retyping.
			draftId = await Db.Bookings.AsNoTracking()
				.Where(x => x.CustomerId == me && x.WorkspaceId == workspaceId.Value && x.StartUtc == start && x.CreatedDate >= since
					&& (x.Status == BookingStatus.Pending || x.Status == BookingStatus.Expired || x.Status == BookingStatus.Cancelled)
					&& Db.Set<BookingAttendee>().Any(a => a.BookingId == x.BookingId && a.RemovedUtc == null)
					&& !Db.Set<BookingAttendee>().Any(a => a.BookingId == x.BookingId && a.VisitId != null))
				.OrderByDescending(x => x.BookingId).Select(x => (long?)x.BookingId).FirstOrDefaultAsync(ct);
			if (draftId.HasValue)
			{
				draft = await Db.Set<BookingAttendee>().AsNoTracking().Where(a => a.BookingId == draftId.Value && a.RemovedUtc == null).OrderBy(a => a.AttendeeId)
					.Select(a => new AttendeeInputDto((byte)a.Kind, a.MemberUserId, a.Kind == BookingAttendeeKind.ToFollow ? null : a.FullName, a.MobileNumber, a.Company, a.Email)).ToListAsync(ct);
			}
		}
		return new AttendeeSetupDto(RequiredToPay(cfg), cfg.Bool("rooms.warnOverSeats"), m.FullName, m.CompanyName, members, draft, draftId);
	}

	/// <summary>"Continue to payment": checks the rows, saves nothing.</summary>
	public async Task<AttendeeCheckDto> CheckAttendeesAsync(AttendeeCheckRequest r, CancellationToken ct = default)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		User m = await MemberAsync(ct);
		ParsedList p = await ParseAsync(r.Attendees ?? new(), m.CompanyName, Array.Empty<string>(), ct);
		Gate(RequiredToPay(cfg), p, r.Unknown);
		int seats = 1;
		if (r.WorkspaceId.HasValue)
		{
			seats = Math.Max(1, await Db.Workspaces.AsNoTracking().Where(w => w.WorkspaceId == r.WorkspaceId.Value).Select(w => w.Capacity).FirstOrDefaultAsync(ct));
		}
		int named = 1 + p.MemberIds.Count + p.Guests.Count;
		int listed = named + p.ToFollow;
		return new AttendeeCheckDto(named, listed, seats, cfg.Bool("rooms.warnOverSeats") ? OverWarning(listed, seats) : null);
	}

	public async Task<List<CompanyMemberDto>> CompanyMembersAsync(CancellationToken ct = default)
	{
		long me = Me;
		string? company = (await MemberAsync(ct)).CompanyName?.Trim();
		if (string.IsNullOrEmpty(company))
		{
			return new();
		}
		return await engine.Members().Where(u => u.UserId != me && u.CompanyName != null && u.CompanyName.Trim() == company)
			.OrderBy(u => u.FullName).Take(200).Select(u => new CompanyMemberDto(u.UserId, u.FullName, u.CompanyName)).ToListAsync(ct);
	}

	/// <summary>"Copy the list from my last meeting" (figure 10.2): the member's latest other meeting room list.</summary>
	public async Task<List<AttendeeInputDto>> LastAttendeesAsync(long bookingId, CancellationToken ct = default)
	{
		long me = Me;
		long? last = await (from a in Db.Set<BookingAttendee>().AsNoTracking()
			join x in Db.Bookings.AsNoTracking() on a.BookingId equals x.BookingId
			where x.CustomerId == me && x.BookingId != bookingId && a.RemovedUtc == null && a.FullName != VisitorRetention.Removed && a.Kind != BookingAttendeeKind.ToFollow
			orderby x.StartUtc descending
			select (long?)x.BookingId).FirstOrDefaultAsync(ct);
		if (!last.HasValue)
		{
			return new();
		}
		return await Db.Set<BookingAttendee>().AsNoTracking().Where(a => a.BookingId == last.Value && a.RemovedUtc == null && a.Kind != BookingAttendeeKind.ToFollow).OrderBy(a => a.Kind).ThenBy(a => a.AttendeeId)
			.Select(a => new AttendeeInputDto((byte)a.Kind, a.MemberUserId, a.FullName, a.MobileNumber, a.Company, a.Email)).ToListAsync(ct);
	}

	/// <summary>10.1/10.5: the attendee screen opens by itself once, right after a meeting room booking is confirmed.</summary>
	public async Task<AttendeePromptDto?> AttendeePromptAsync(CancellationToken ct = default)
	{
		long me = Me;
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("rooms.requireAttendees") || !DateTime.TryParse(cfg.Get("attendees.sinceUtc"), CultureInfo.InvariantCulture, DateTimeStyles.AdjustToUniversal | DateTimeStyles.AssumeUniversal, out DateTime since))
		{
			return null;
		}
		DateTime now = Now;
		DateTime recent = now.AddHours(-2);
		var b = await (from x in Db.Bookings.AsNoTracking()
			join w in Db.Workspaces.AsNoTracking() on x.WorkspaceId equals w.WorkspaceId
			join t in Db.WorkspaceTypes.AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
			where x.CustomerId == me && t.TypeCode == "MEETING_ROOM" && x.Status == BookingStatus.Confirmed && x.StartUtc > now
				&& (x.ModifiedDate ?? x.CreatedDate) >= recent && x.CreatedDate >= since
				&& !Db.Set<BookingAttendeeStatus>().Any(s => s.BookingId == x.BookingId && s.PromptedUtc != null)
				&& !Db.Set<BookingAttendee>().Any(a => a.BookingId == x.BookingId)
			orderby x.CreatedDate descending
			select new { x.BookingId, w.WorkspaceName, x.StartUtc, w.Capacity }).FirstOrDefaultAsync(ct);
		if (b == null || b.Capacity <= 1)
		{
			return null;
		}
		BookingAttendeeStatus? s = await Db.Set<BookingAttendeeStatus>().FirstOrDefaultAsync(x => x.BookingId == b.BookingId, ct);
		if (s == null)
		{
			s = new BookingAttendeeStatus { BookingId = b.BookingId, Seats = b.Capacity, NamedCount = 1 };
			Db.Set<BookingAttendeeStatus>().Add(s);
		}
		s.PromptedUtc = now;
		s.UpdatedUtc = now;
		await Db.SaveChangesAsync(ct);
		return new AttendeePromptDto(b.BookingId, b.WorkspaceName, b.StartUtc);
	}
}
