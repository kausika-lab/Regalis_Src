using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Visitors;
using Regalis.Domain.Entities.Visitors;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>
/// The three pages on the visitor's own phone (sections 5, 6, 17.1). No session. An expired token, a wrong four-digit
/// code and a token that never existed all get the same 410 (17.1). Ten misses from one address in five minutes and that
/// address is refused for an hour (5.3). Every limit is a setting.
/// </summary>
public class VisitorPublicService(VisitorEngine engine) : IVisitorPublicService
{
	private Persistence.RegalisDbContext Db => engine.Db;
	private DateTime Now => engine.Now;

	public const string Expired = "This code has expired. Please scan the one on the reception screen again.";
	public const string LinkExpired = "This link has expired, please ask at the front desk.";
	public const string AskDesk = "Please ask at the front desk.";

	private static AppValidationException Field(string field, string message) => new(new List<ApiError> { new ApiError("VALIDATION_ERROR", message, field) });

	private void Throttle(string? ip, int perMinute)
	{
		string key = "ip:" + (ip ?? "unknown");
		if (engine.Guard.IsLocked(key, Now))
		{
			throw new VisitorTooManyException(AskDesk);
		}
		if (!engine.Guard.Allow("rate:" + key, perMinute, TimeSpan.FromMinutes(1), Now))
		{
			throw new VisitorTooManyException(AskDesk);
		}
	}

	private async Task<VisitorReceptionToken> TokenAsync(string? token, string? ip, CancellationToken ct)
	{
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		string key = "ip:" + (ip ?? "unknown");
		Throttle(ip, 120);
		string t = (token ?? string.Empty).Trim();
		DateTime now = Now;
		VisitorReceptionToken? found = null;
		if (t.Length == 4 && t.All(char.IsDigit))
		{
			if (cfg.Bool("code.typedFallback"))
			{
				found = await Db.Set<VisitorReceptionToken>().AsNoTracking().Where(x => x.ShortCode == t && x.ExpiresUtc > now).OrderByDescending(x => x.MintedUtc).FirstOrDefaultAsync(ct);
			}
		}
		else if (t.Length is > 10 and <= 48)
		{
			found = await Db.Set<VisitorReceptionToken>().AsNoTracking().FirstOrDefaultAsync(x => x.Token == t && x.ExpiresUtc > now, ct);
		}
		if (found == null)
		{
			TimeSpan window = TimeSpan.FromMinutes(cfg.Int("code.guessWindowMinutes", 1, 60));
			engine.Guard.Allow("miss:" + key, int.MaxValue, window, now);
			if (engine.Guard.Count("miss:" + key, window, now) >= cfg.Int("code.guessLimit", 3, 100))
			{
				engine.Guard.Lock(key, now.AddMinutes(cfg.Int("code.lockMinutes", 1, 1440)));
				throw new VisitorTooManyException(AskDesk);
			}
			throw new VisitorLinkGoneException(Expired);
		}
		return found;
	}

	public async Task<PublicVisitorFormDto> FormAsync(string token, string? ip, CancellationToken ct = default)
	{
		await TokenAsync(token, ip, ct);
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		return new PublicVisitorFormDto(cfg.Bool("fields.company"), cfg.Bool("fields.email"), VisitorEngine.Purposes(true), cfg.RetentionMonths, cfg.Get("public.subtitle"));
	}

	/// <summary>Names only, three characters before anything comes back, six at most, limited per token (6.1).</summary>
	public async Task<List<PublicHostDto>> HostsAsync(string? token, string? q, string? ip, CancellationToken ct = default)
	{
		VisitorReceptionToken t = await TokenAsync(token, ip, ct);
		string term = (q ?? string.Empty).Trim();
		if (term.Length < 3)
		{
			return new();
		}
		if (!engine.Guard.Allow("hosts:" + t.TokenId, 60, TimeSpan.FromMinutes(5), Now))
		{
			return new();
		}
		return await engine.Members().Where(u => u.FullName.Contains(term)).OrderBy(u => u.FullName).Take(6)
			.Select(u => new PublicHostDto(u.UserId, u.FullName)).ToListAsync(ct);
	}

	public async Task<PublicRegisterResultDto> RegisterAsync(string token, PublicRegisterRequest r, string? ip, CancellationToken ct = default)
	{
		VisitorReceptionToken t = await TokenAsync(token, ip, ct);
		if (!engine.Guard.Allow("register:ip:" + (ip ?? "unknown"), 20, TimeSpan.FromMinutes(10), Now))
		{
			throw new VisitorTooManyException(AskDesk);
		}
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		string? name = VisitorEngine.Clip(r.Name, 120);
		if (name == null)
		{
			throw Field("name", "Please give your name.");
		}
		string? mobile = VisitorEngine.NormaliseMobile(r.Mobile);
		if (mobile == null)
		{
			throw Field("mobile", "That does not look like a mobile number.");
		}
		if (r.Purpose == 0)
		{
			throw Field("purpose", "Please tap one of the five.");
		}
		Domain.Entities.Visitors.VisitPurpose purpose = VisitorEngine.Purpose(r.Purpose, true);
		long? hostId = null;
		if (r.HostMemberId.HasValue)
		{
			hostId = (await engine.Members().AnyAsync(u => u.UserId == r.HostMemberId.Value, ct)) ? r.HostMemberId : null;
		}
		if (await engine.BlockedAsync(mobile, ct))
		{
			await engine.BlockAlertAsync(mobile, "the walk-in form (QR at reception)", ct);
			throw new ConflictException("This could not be submitted. Please see the front desk.", "VISITOR_NOT_SUBMITTED");
		}
		DateTime today = engine.TodayIst;
		Visitor? person = await Db.Set<Visitor>().FirstOrDefaultAsync(p => p.MobileNumber == mobile, ct);
		if (person != null)
		{
			// 16.4: a second form from a number with an open visit joins that visit.
			VisitorVisit? open = await Db.Set<VisitorVisit>().Where(v => v.VisitorId == person.VisitorId
					&& (v.State == VisitState.Arrived || (v.State == VisitState.Waiting && v.VisitDate == today)))
				.OrderByDescending(v => v.VisitId).FirstOrDefaultAsync(ct);
			if (open != null)
			{
				engine.Event(open.VisitId, "joined", null, name, "The same mobile number filled the form again; no second record.");
				await Db.SaveChangesAsync(ct);
				return new PublicRegisterResultDto(open.PassToken, open.Code, true, $"You are already on the list — your pass number is {open.Code}.");
			}
			// An invited guest who scans the code at the desk: their invitation is the record (decision in the README).
			VisitorVisit? invited = await Db.Set<VisitorVisit>().Where(v => v.VisitorId == person.VisitorId && v.State == VisitState.Expected && v.VisitDate == today)
				.OrderBy(v => v.ExpectedUtc).FirstOrDefaultAsync(ct);
			if (invited != null)
			{
				invited.State = VisitState.Waiting;
				invited.UpdatedUtc = Now;
				engine.Event(invited.VisitId, "joined", null, name, "Expected today; scanned the code at reception and is waiting at the desk.");
				await Db.SaveChangesAsync(ct);
				engine.Signal.Bump();
				return new PublicRegisterResultDto(invited.PassToken, invited.Code, true, $"You are on the list — your pass number is {invited.Code}.");
			}
		}
		string? company = cfg.Bool("fields.company") ? VisitorEngine.Clip(r.Company, 120) : null;
		string? email = cfg.Bool("fields.email") ? VisitorEngine.Clip(r.Email, 160) : null;
		person = await engine.PersonAsync(mobile, name, company, email, ct);
		VisitorVisit visit = engine.NewVisit(person, t.LocationId, VisitRegisteredVia.SelfScan, VisitState.Waiting,
			VisitHostKind.Member, hostId, purpose, today);
		visit.VisitorCompany = company;
		visit.VisitorEmail = email;
		await engine.SaveAsync(ct);
		engine.Event(visit.VisitId, "registered", null, name, hostId.HasValue ? "Scanned the code at reception." : "Scanned the code at reception. No host chosen.");
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return new PublicRegisterResultDto(visit.PassToken, visit.Code, false, "You are on the list.");
	}

	public async Task<PublicPassDto> PassAsync(string passToken, string? ip, CancellationToken ct = default)
	{
		Throttle(ip, 120);
		string t = (passToken ?? string.Empty).Trim();
		VisitorVisit? v = t.Length is > 10 and <= 48 ? await Db.Set<VisitorVisit>().AsNoTracking().FirstOrDefaultAsync(x => x.PassToken == t, ct) : null;
		DateTime until = v == null ? DateTime.MinValue : VisitorEngine.EndOfIstDayUtc(v.VisitDate);
		if (v == null || Now >= until || v.AnonymisedUtc.HasValue || v.State is VisitState.Refused or VisitState.Cancelled or VisitState.NoShow)
		{
			throw new VisitorLinkGoneException(LinkExpired);
		}
		VisitorConfig cfg = await engine.ConfigAsync(ct);
		VisitorRowDto row = (await engine.RowsAsync(new List<VisitorVisit> { v }, ct, false)).Single();
		string host = v.HostKind == VisitHostKind.FrontDesk ? "The front desk" : v.HostMemberId.HasValue ? row.HostName : "The desk will help you";
		return new PublicPassDto(v.Code, v.VisitorName, v.CreatedUtc, host, VisitorEngine.PurposeLabel(v.Purpose), cfg.Get("pass.wifiLine"), until, (byte)v.State);
	}

	// ---- the invitation, sent ahead (6.3) ----------------------------------------------------------

	private async Task<(VisitorInvitation Inv, VisitorVisit Visit)> InviteAsync(string token, string? ip, CancellationToken ct)
	{
		Throttle(ip, 120);
		string t = (token ?? string.Empty).Trim();
		VisitorInvitation? inv = t.Length is > 10 and <= 48 ? await Db.Set<VisitorInvitation>().FirstOrDefaultAsync(x => x.Token == t, ct) : null;
		VisitorVisit? v = inv == null ? null : await Db.Set<VisitorVisit>().FirstOrDefaultAsync(x => x.VisitId == inv.VisitId, ct);
		if (inv == null || v == null || Now >= VisitorEngine.EndOfIstDayUtc(v.VisitDate) || v.AnonymisedUtc.HasValue
			|| v.State is VisitState.Cancelled or VisitState.Refused or VisitState.NoShow)
		{
			throw new VisitorLinkGoneException(LinkExpired);
		}
		return (inv, v);
	}

	private async Task<PublicInvitationDto> DtoAsync(VisitorInvitation inv, VisitorVisit v, CancellationToken ct)
	{
		string host = v.HostMemberId.HasValue ? await Db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => u.UserId == v.HostMemberId).Select(u => u.FullName).FirstOrDefaultAsync(ct) ?? "Your host" : "The front desk";
		string where = await engine.WhereTextAsync(v, ct);
		string? floor = null;
		int comma = where.IndexOf(", ", StringComparison.Ordinal);
		string place = comma > 0 ? where.Substring(0, comma) : where;
		if (comma > 0)
		{
			floor = where.Substring(comma + 2);
		}
		string? masked = v.VisitorMobile is { Length: 10 } m ? "••••• " + m.Substring(5) : null;
		return new PublicInvitationDto(v.VisitDate, host, host.Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault() ?? host, v.ExpectedUtc, place, floor,
			v.VisitorName, v.VisitorCompany, masked, v.Code, inv.Token, inv.ConfirmedUtc.HasValue, inv.DeclinedUtc.HasValue, "Regalis WorkSpace");
	}

	public async Task<PublicInvitationDto> InvitationAsync(string token, string? ip, CancellationToken ct = default)
	{
		(VisitorInvitation inv, VisitorVisit v) = await InviteAsync(token, ip, ct);
		if (inv.OpenedUtc == null)
		{
			// Quiet: nobody is notified (7.1).
			inv.OpenedUtc = Now;
			engine.Event(v.VisitId, "invitation_opened", null, v.VisitorName);
			await Db.SaveChangesAsync(ct);
		}
		return await DtoAsync(inv, v, ct);
	}

	public async Task<string> ConfirmAsync(string token, string? ip, CancellationToken ct = default)
	{
		(VisitorInvitation inv, VisitorVisit v) = await InviteAsync(token, ip, ct);
		inv.OpenedUtc ??= Now;
		if (inv.ConfirmedUtc == null)
		{
			inv.ConfirmedUtc = Now;
			engine.Event(v.VisitId, "invitation_confirmed", null, v.VisitorName);
			await Db.SaveChangesAsync(ct);
		}
		return "Thank you. See you then.";
	}

	public async Task<PublicInvitationDto> CorrectAsync(string token, InvitationCorrectRequest r, string? ip, CancellationToken ct = default)
	{
		(VisitorInvitation inv, VisitorVisit v) = await InviteAsync(token, ip, ct);
		if (v.ArrivedUtc.HasValue)
		{
			throw new BusinessRuleException("You are already checked in, so this cannot be changed now.", "VISITOR_ARRIVED");
		}
		string? name = VisitorEngine.Clip(r.Name, 120);
		if (name == null)
		{
			throw Field("name", "Please give your name.");
		}
		string? mobile = r.Mobile == null ? v.VisitorMobile : VisitorEngine.NormaliseMobile(r.Mobile);
		if (mobile == null)
		{
			throw Field("mobile", "That does not look like a mobile number.");
		}
		string? company = VisitorEngine.Clip(r.Company, 120);
		List<string> changes = new();
		void Change(string field, string? oldV, string? newV)
		{
			if ((oldV ?? "") != (newV ?? ""))
			{
				engine.Event(v.VisitId, "invitation_corrected", null, v.VisitorName, null, field, oldV, newV);
				changes.Add($"{field}: {(string.IsNullOrEmpty(newV) ? "(blank)" : newV)}");
			}
		}
		if (mobile != v.VisitorMobile)
		{
			if (await engine.BlockedAsync(mobile, ct))
			{
				await engine.BlockAlertAsync(mobile, "an invitation page (Fix a detail)", ct);
				throw new ConflictException("This could not be submitted. Please see the front desk.", "VISITOR_NOT_SUBMITTED");
			}
			Change("Mobile", v.VisitorMobile, mobile);
			Visitor person = await engine.PersonAsync(mobile, name, company, v.VisitorEmail, ct);
			v.VisitorId = person.VisitorId;
			v.VisitorMobile = mobile;
		}
		Change("Name", v.VisitorName, name);
		Change("Company", v.VisitorCompany, company);
		v.VisitorName = name;
		v.VisitorCompany = company;
		v.UpdatedUtc = Now;
		inv.OpenedUtc ??= Now;
		await Db.Set<BookingAttendee>().Where(a => a.VisitId == v.VisitId && a.RemovedUtc == null)
			.ExecuteUpdateAsync(s => s.SetProperty(a => a.FullName, name).SetProperty(a => a.Company, company).SetProperty(a => a.MobileNumber, mobile), ct);
		if (changes.Count > 0 && v.HostMemberId.HasValue)
		{
			// 6.3: the member is told what changed.
			engine.MemberNotice(v.HostMemberId.Value, "Your guest corrected their details", $"{name} (pass {v.Code}) changed {string.Join(", ", changes)}.", v.VisitId, "/visitors");
		}
		await Db.SaveChangesAsync(ct);
		engine.Signal.Bump();
		return await DtoAsync(inv, v, ct);
	}

	public async Task<string> DeclineAsync(string token, string? ip, CancellationToken ct = default)
	{
		(VisitorInvitation inv, VisitorVisit v) = await InviteAsync(token, ip, ct);
		inv.OpenedUtc ??= Now;
		if (inv.DeclinedUtc == null)
		{
			inv.DeclinedUtc = Now;
			engine.Event(v.VisitId, "invitation_declined", null, v.VisitorName, "Sent the member a note. Nothing was cancelled.");
			if (v.HostMemberId.HasValue)
			{
				engine.MemberNotice(v.HostMemberId.Value, "Your guest cannot make it",
					$"{v.VisitorName} says they cannot make it on {VisitorEngine.IstDateText(v.VisitDate)} (pass {v.Code}). The invitation is still open until you cancel it.", v.VisitId, "/visitors");
			}
			await Db.SaveChangesAsync(ct);
		}
		return "We have let them know. Nobody will call you.";
	}
}
