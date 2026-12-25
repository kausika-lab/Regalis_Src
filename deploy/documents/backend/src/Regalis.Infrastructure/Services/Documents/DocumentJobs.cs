using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Regalis.Application.Documents;
using Regalis.Domain.Entities.Documents;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>
/// The timed side of the module (11, 13, 8.3, 15.1). Every pass is safe to repeat: each message writes a
/// TRN_DocumentReminder row and is not sent again when the row for that day (or that rung of the ladder) exists.
///  - the virtual office hold: a safety net that releases a customer whose list is complete but still held;
///  - customers: one reminder a week, Monday from remind.customer.hourIst, naming the items; not on the day they joined;
///    not when they switched reminders off;
///  - admin: one in-app "uploads waiting to be checked" a day, only if an upload is older than one working day;
///  - our own documents: the ladder (90/60/30/7 or the category's own offsets; the smallest rung reached, once per
///    version), then every Monday once late for categories marked so, with the owner added after
///    company.ownerAfterDays; and the Monday digest of everything expiring within company.expiringDays, sent even when
///    empty;
///  - retention: identity documents (lines marked sensitive) of a former customer are destroyed retention.years after
///    their last membership ended. The row, the history and the access log stay.
/// </summary>
public class DocumentJobs(DocumentEngine engine, ILogger<DocumentJobs> logger)
{
	private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

	private RegalisDbContext Db => engine.Db;

	public async Task<List<string>> RunAsync(CancellationToken ct)
	{
		List<string> notes = new();
		await Db.Database.OpenConnectionAsync(ct);
		try
		{
			int got = (await Db.Database.SqlQueryRaw<int>(
				"DECLARE @r int; EXEC @r = sp_getapplock @Resource = N'Regalis.Documents.Jobs', @LockMode = N'Exclusive', @LockOwner = N'Session', @LockTimeout = 0; SELECT @r AS [Value];")
				.ToListAsync(ct)).FirstOrDefault(-1);
			if (got < 0)
			{
				notes.Add("Another pass was running; nothing done.");
				return notes;
			}
			try
			{
				await Step("hold", HoldSafetyNetAsync, notes, ct);
				await Step("customer weekly", CustomerWeeklyAsync, notes, ct);
				await Step("admin waiting", AdminWaitingAsync, notes, ct);
				await Step("company ladder", CompanyAsync, notes, ct);
				await Step("retention", RetentionAsync, notes, ct);
			}
			finally
			{
				await Db.Database.ExecuteSqlRawAsync("EXEC sp_releaseapplock @Resource = N'Regalis.Documents.Jobs', @LockOwner = N'Session';", ct);
			}
		}
		finally
		{
			await Db.Database.CloseConnectionAsync();
		}
		return notes;
	}

	private async Task Step(string name, Func<CancellationToken, Task<string?>> run, List<string> notes, CancellationToken ct)
	{
		try
		{
			Db.ChangeTracker.Clear();
			string? n = await run(ct);
			if (n != null)
			{
				notes.Add(name + ": " + n);
				logger.LogInformation("Documents {Step}: {Note}", name, n);
			}
		}
		catch (OperationCanceledException) when (ct.IsCancellationRequested)
		{
			throw;
		}
		catch (Exception ex)
		{
			logger.LogError(ex, "Documents job step {Step} failed", name);
			notes.Add(name + ": failed - " + ex.Message);
		}
	}

	private DateTime IstNow => IstClock.ToIst(engine.Now);

	private bool IsMonday => IstNow.DayOfWeek == DayOfWeek.Monday;

	private async Task<bool> SentTodayAsync(DocReminderScope scope, long? customerId, long? companyDocId, CancellationToken ct)
	{
		DateOnly today = engine.TodayIst;
		return await Db.Set<DocumentReminder>().AsNoTracking().AnyAsync(r => r.Scope == scope && r.DueDate == today
			&& (customerId == null || r.CustomerId == customerId) && (companyDocId == null || r.CompanyDocumentId == companyDocId), ct);
	}

	// ---- the hold (11.1), a safety net: the release normally happens inside the accept --------------------

	private async Task<string?> HoldSafetyNetAsync(CancellationToken ct)
	{
		List<long> held = await Db.Set<CustomerDocument>().AsNoTracking().Where(d => d.Direction == DocDirection.ToCustomer && d.State == DocState.Held)
			.Select(d => d.CustomerId).Distinct().ToListAsync(ct);
		if (held.Count == 0) return null;
		int n = 0;
		foreach (DocCustomerState s in await engine.StatesAsync(held, ct))
		{
			if (s.Pref?.HoldReleasedUtc == null && s.Complete)
			{
				if (await engine.AfterChangeAsync(s.User.UserId, ct)) n++;
				Db.ChangeTracker.Clear();
			}
			else if (s.Pref?.HoldReleasedUtc != null)
			{
				// Released earlier (early release or completed) and something was held since: it goes out too.
				List<CustomerDocument> docs = await Db.Set<CustomerDocument>().Where(d => d.CustomerId == s.User.UserId && d.Direction == DocDirection.ToCustomer && d.State == DocState.Held).ToListAsync(ct);
				foreach (CustomerDocument d in docs)
				{
					d.State = DocState.Sent;
					d.SentUtc = engine.Now;
					d.UpdatedUtc = engine.Now;
				}
				await Db.SaveChangesAsync(ct);
				n++;
			}
		}
		return n == 0 ? null : $"{n} customer(s) released";
	}

	// ---- the weekly customer reminder (13.1) ---------------------------------------------------------

	private static string Words(int n) => n switch
	{
		1 => "One document", 2 => "Two documents", 3 => "Three documents", 4 => "Four documents", 5 => "Five documents",
		6 => "Six documents", 7 => "Seven documents", 8 => "Eight documents", 9 => "Nine documents", 10 => "Ten documents",
		_ => n.ToString(Inv) + " documents"
	};

	public static string ItemsSentence(IReadOnlyList<string> names)
	{
		List<string> l = names.Select(n => (System.Text.RegularExpressions.Regex.IsMatch(n, @"^(?i)(what|the|a|an|your)\s") ? "" : "your ") + (n.Length > 1 && char.IsUpper(n[0]) && !char.IsUpper(n[1]) ? char.ToLowerInvariant(n[0]) + n.Substring(1) : n)).ToList();
		return l.Count switch
		{
			0 => "",
			1 => l[0],
			_ => string.Join(", ", l.Take(l.Count - 1)) + " and " + l[^1]
		};
	}

	private async Task<string?> CustomerWeeklyAsync(CancellationToken ct)
	{
		DocConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("remind.customer.on") || !IsMonday || IstNow.Hour < cfg.Int("remind.customer.hourIst", 0, 23)) return null;
		DateOnly today = engine.TodayIst;
		HashSet<long> done = (await Db.Set<DocumentReminder>().AsNoTracking().Where(r => r.Scope == DocReminderScope.CustomerWeekly && r.DueDate == today && r.CustomerId != null)
			.Select(r => r.CustomerId!.Value).ToListAsync(ct)).ToHashSet();
		Dictionary<long, List<DocMembership>> members = await engine.MembershipsAsync(null, ct);
		List<long> ids = members.Keys.Where(k => !done.Contains(k)).ToList();
		if (ids.Count == 0) return null;
		int sent = 0;
		foreach (DocCustomerState s in await engine.StatesAsync(ids, ct))
		{
			if (s.Memberships.Count == 0 || s.Pref?.RemindersOff == true || s.Outstanding == 0) continue;
			// Nothing on the day somebody joins; the first reminder is the following Monday.
			if (s.Memberships.Any(m => IstClock.IstDateOf(m.SinceUtc) >= today)) continue;
			List<string> names = s.Lines.Where(l => l.OnCustomer).Select(l => l.Name).ToList();
			string title = $"{Words(names.Count)} still to send us";
			string message = $"{title}: {ItemsSentence(names)}.";
			await engine.TellCustomerAsync(s.User, title, message, null, "/documents", true, ct);
			Db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.CustomerWeekly, CustomerId = s.User.UserId, DueDate = today, SentUtc = engine.Now, Recipients = s.User.Email, Note = DocumentEngine.Clip(message, 500) });
			await Db.SaveChangesAsync(ct);
			sent++;
		}
		return sent == 0 ? null : $"{sent} customer reminder(s)";
	}

	// ---- uploads waiting to be checked (13) ------------------------------------------------------------

	/// <summary>The start of the working day before today: an upload made before it has waited more than one working day.
	/// Working days come from remind.admin.workingDays (Mon..Sat by default).</summary>
	public static DateTime WaitingCutoffUtc(DateOnly todayIst, string workingDays)
	{
		HashSet<DayOfWeek> work = new();
		foreach (string p in (workingDays ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
		{
			foreach (DayOfWeek d in Enum.GetValues<DayOfWeek>())
			{
				if (d.ToString().StartsWith(p, StringComparison.OrdinalIgnoreCase) && p.Length >= 3) work.Add(d);
			}
		}
		if (work.Count == 0) work = new HashSet<DayOfWeek> { DayOfWeek.Monday, DayOfWeek.Tuesday, DayOfWeek.Wednesday, DayOfWeek.Thursday, DayOfWeek.Friday, DayOfWeek.Saturday };
		DateOnly d0 = todayIst.AddDays(-1);
		for (int i = 0; i < 14 && !work.Contains(d0.DayOfWeek); i++) d0 = d0.AddDays(-1);
		return IstClock.ToUtc(d0.ToDateTime(TimeOnly.MinValue));
	}

	private async Task<string?> AdminWaitingAsync(CancellationToken ct)
	{
		DocConfig cfg = await engine.ConfigAsync(ct);
		if (!cfg.Bool("remind.admin.on") || IstNow.Hour < cfg.Int("remind.admin.hourIst", 0, 23)) return null;
		if (await SentTodayAsync(DocReminderScope.AdminUploadsWaiting, null, null, ct)) return null;
		DateTime cutoff = WaitingCutoffUtc(engine.TodayIst, cfg.Get("remind.admin.workingDays"));
		var waiting = await (from d in Db.Set<CustomerDocument>().AsNoTracking()
							 join v in Db.Set<DocumentVersion>().AsNoTracking() on d.CurrentVersionId equals v.VersionId
							 where d.Direction == DocDirection.FromCustomer && d.State == DocState.BeingChecked
							 select new { d.CustomerId, v.UploadedUtc }).ToListAsync(ct);
		int total = waiting.Count;
		int old = waiting.Count(w => w.UploadedUtc < cutoff);
		if (old == 0) return null;
		int customers = waiting.Where(w => w.UploadedUtc < cutoff).Select(w => w.CustomerId).Distinct().Count();
		string title = $"Uploads waiting to be checked — {total} waiting";
		string body = $"{old} upload{(old == 1 ? " has" : "s have")} waited more than one working day ({customers} customer{(customers == 1 ? "" : "s")}). {total} in all are waiting to be checked in Documents.";
		AdminAlerts.Raise(Db, new AdminEvent(AdminNotificationType.Customer, "documents.waiting", title, body, AdminNotificationSeverity.ActionNeeded,
			null, "Documents", null, "Documents", "Open Documents", "/admin/documents"), engine.Now);
		Db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.AdminUploadsWaiting, DueDate = engine.TodayIst, SentUtc = engine.Now, Note = $"{old} older than one working day, {total} waiting" });
		await Db.SaveChangesAsync(ct);
		return $"{old} old upload(s) reported";
	}

	// ---- our own documents (8.3) --------------------------------------------------------------------------

	public static List<int> Offsets(string? raw)
	{
		List<int> l = (raw ?? "90,60,30,7").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
			.Select(s => int.TryParse(s, NumberStyles.Integer, Inv, out int n) ? n : -1).Where(n => n > 0 && n <= 730).Distinct().OrderByDescending(n => n).ToList();
		return l;
	}

	private sealed record Live(CompanyDocument Doc, CompanyDocCategory Cat, CompanyDocumentVersion Ver, DateOnly Expires, int Days, byte Visibility, string Team);

	private async Task<List<string>> TeamEmailsAsync(DocConfig cfg, string team, CancellationToken ct)
	{
		List<string> to = DocumentEngine.SplitEmails(cfg.Get("team." + team));
		return to.Count > 0 ? to : await engine.EmailsWithPermissionAsync("DOC.OWN", ct);
	}

	private async Task<List<string>> OwnerEmailsAsync(DocConfig cfg, CancellationToken ct)
	{
		List<string> to = DocumentEngine.SplitEmails(cfg.Get("owner.emails"));
		return to.Count > 0 ? to : await engine.EmailsWithPermissionAsync("DOC.SETTINGS", ct);
	}

	private async Task<string?> CompanyAsync(CancellationToken ct)
	{
		DocConfig cfg = await engine.ConfigAsync(ct);
		if (IstNow.Hour < cfg.Int("remind.company.hourIst", 0, 23)) return null;
		DateOnly today = engine.TodayIst;
		var rows = await (from c in Db.Set<CompanyDocument>().AsNoTracking()
						  join cat in Db.Set<CompanyDocCategory>().AsNoTracking() on c.CategoryId equals cat.CategoryId
						  join v in Db.Set<CompanyDocumentVersion>().AsNoTracking() on c.CurrentVersionId equals v.CompanyVersionId
						  where c.ArchivedUtc == null && v.ExpiresOn != null
						  select new { c, cat, v }).ToListAsync(ct);
		List<Live> live = rows.Where(r => !(r.c.NeverExpires ?? r.cat.NeverExpires))
			.Select(r => new Live(r.c, r.cat, r.v, r.v.ExpiresOn!.Value, r.v.ExpiresOn!.Value.DayNumber - today.DayNumber, r.c.Visibility ?? r.cat.Visibility,
				r.c.ResponsibleTeam ?? r.cat.DefaultTeam ?? "Operations")).ToList();
		int sent = 0;
		if (cfg.Bool("remind.company.on"))
		{
			List<long> vids = live.Select(l => l.Ver.CompanyVersionId).ToList();
			var past = await Db.Set<DocumentReminder>().AsNoTracking()
				.Where(r => r.CompanyVersionId != null && vids.Contains(r.CompanyVersionId.Value) && (r.Scope == DocReminderScope.CompanyLadder || r.Scope == DocReminderScope.CompanyWeeklyOverdue))
				.Select(r => new { r.CompanyVersionId, r.Scope, r.OffsetDays, r.DueDate }).ToListAsync(ct);
			int ownerAfter = cfg.Int("company.ownerAfterDays", 1, 365);
			foreach (Live l in live)
			{
				DocReminderScope scope;
				int? offset = null;
				string subject, line;
				bool addOwner = false;
				if (l.Days >= 0)
				{
					// The smallest rung reached, once per version: a renewal (a new version) starts the ladder again.
					List<int> reached = Offsets(l.Doc.ReminderOffsets ?? l.Cat.ReminderOffsets).Where(o => l.Days <= o).ToList();
					if (reached.Count == 0) continue;
					offset = reached.Min();
					if (past.Any(p => p.CompanyVersionId == l.Ver.CompanyVersionId && p.Scope == DocReminderScope.CompanyLadder && p.OffsetDays <= offset)) continue;
					scope = DocReminderScope.CompanyLadder;
					subject = $"{l.Doc.Name} expires in {l.Days} day{(l.Days == 1 ? "" : "s")}";
					line = $"{l.Doc.Name} expires on {l.Expires.ToString("dd MMM yyyy", Inv)}, in {l.Days} day{(l.Days == 1 ? "" : "s")}.";
				}
				else
				{
					// Once late: every Monday, never stops, no snooze (only where the category says so).
					if (!l.Cat.WeeklyAfter || !IsMonday) continue;
					if (past.Any(p => p.CompanyVersionId == l.Ver.CompanyVersionId && p.Scope == DocReminderScope.CompanyWeeklyOverdue && p.DueDate == today)) continue;
					scope = DocReminderScope.CompanyWeeklyOverdue;
					int late = -l.Days;
					addOwner = late >= ownerAfter;
					subject = $"{l.Doc.Name} expired {late} day{(late == 1 ? "" : "s")} ago";
					line = $"{l.Doc.Name} expired on {l.Expires.ToString("dd MMM yyyy", Inv)}, {late} day{(late == 1 ? "" : "s")} ago. This reminder comes every Monday until it is renewed.";
				}
				List<string> to = l.Visibility >= 3 ? await OwnerEmailsAsync(cfg, ct) : await TeamEmailsAsync(cfg, l.Team, ct);
				if (addOwner) to = to.Union(await OwnerEmailsAsync(cfg, ct), StringComparer.OrdinalIgnoreCase).ToList();
				string body = $"<p style=\"font-weight:bold;font-size:16px;\">{H(subject)}</p><p>{H(line)}</p>"
					+ $"<p>Issuer: {H(l.Doc.Issuer ?? "-")}. Number: {H(l.Ver.DocNumber ?? "-")}. Responsible: {H(l.Team)}.</p>"
					+ "<p>Renew it in the admin portal: Documents &gt; Our own documents &gt; Renew. Renewing stops these reminders.</p>";
				string? err = await engine.StaffEmailAsync(to, "Regalis WorkSpace — " + subject, body, ct);
				Db.Set<DocumentReminder>().Add(new DocumentReminder
				{
					Scope = scope, CompanyDocumentId = l.Doc.CompanyDocumentId, CompanyVersionId = l.Ver.CompanyVersionId, OffsetDays = offset, DueDate = today, SentUtc = engine.Now,
					Recipients = DocumentEngine.Clip(string.Join(", ", to), 1000), Note = err == null ? (addOwner ? "owner added" : null) : DocumentEngine.Clip("not sent: " + err, 500)
				});
				engine.Event(null, null, "reminder", err == null ? $"Reminder sent: {subject}." : $"Reminder not sent ({err}): {subject}.", companyDocumentId: l.Doc.CompanyDocumentId, system: true);
				await Db.SaveChangesAsync(ct);
				sent++;
			}
		}
		string? digest = null;
		if (cfg.Bool("digest.on") && IsMonday && !await SentTodayAsync(DocReminderScope.MondayDigest, null, null, ct))
		{
			int days = cfg.ExpiringDays;
			List<OwnDocRowDto> list = live.Where(l => l.Days <= days && l.Visibility < 3).OrderBy(l => l.Expires)
				.Select(l => new OwnDocRowDto(l.Doc.CompanyDocumentId, l.Doc.Name, l.Cat.CategoryId, l.Cat.Name, l.Doc.Issuer, l.Team, l.Visibility, false, l.Ver.DocNumber,
					l.Expires, l.Days, l.Days < 0 ? "Expired" : "Expiring", 0, true, null, l.Ver.FileName, l.Doc.CurrentVersionId)).ToList();
			List<string> to = new();
			foreach (string team in cfg.Values.Keys.Where(k => k.StartsWith("team.", StringComparison.Ordinal)).Select(k => k.Substring(5)))
			{
				to = to.Union(DocumentEngine.SplitEmails(cfg.Get("team." + team)), StringComparer.OrdinalIgnoreCase).ToList();
			}
			if (to.Count == 0) to = await engine.EmailsWithPermissionAsync("DOC.OWN", ct);
			string html = AttentionHtml($"Monday digest — expiring within {days} days", list, days);
			string? err = await engine.StaffEmailAsync(to, $"Regalis WorkSpace — documents expiring within {days} days ({list.Count})", html, ct);
			Db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.MondayDigest, DueDate = today, SentUtc = engine.Now, Recipients = DocumentEngine.Clip(string.Join(", ", to), 1000),
				Note = err == null ? $"{list.Count} listed" : DocumentEngine.Clip("not sent: " + err, 500) });
			await Db.SaveChangesAsync(ct);
			digest = $"digest {list.Count}";
		}
		return sent == 0 && digest == null ? null : $"{sent} reminder(s){(digest != null ? ", " + digest : "")}";
	}

	private static string H(string? s) => WebUtility.HtmlEncode(s ?? "");

	/// <summary>The list of our own documents needing attention, as an email body (8.1 "Email this list", the digest).</summary>
	public static string AttentionHtml(string title, List<OwnDocRowDto> rows, int expiringDays)
	{
		StringBuilder sb = new();
		sb.Append($"<p style=\"font-weight:bold;font-size:16px;margin:0 0 10px;\">{H(title)}</p>");
		if (rows.Count == 0)
		{
			sb.Append($"<p>Nothing expires in the next {expiringDays} days and nothing is expired. This mail comes every Monday, even when it is empty.</p>");
			return sb.ToString();
		}
		sb.Append("<table style=\"border-collapse:collapse;width:100%;font-size:13px;\"><tr style=\"background:#F4EFE6;text-align:left;\">"
			+ "<th style=\"padding:6px;\">Document</th><th style=\"padding:6px;\">Category</th><th style=\"padding:6px;\">Expires</th><th style=\"padding:6px;\">Status</th><th style=\"padding:6px;\">Responsible</th></tr>");
		foreach (OwnDocRowDto r in rows)
		{
			string when = r.ExpiresOn.HasValue ? r.ExpiresOn.Value.ToString("dd MMM yyyy", Inv) : "-";
			string status = r.DaysLeft is int d ? (d < 0 ? $"Expired {-d} day{(d == -1 ? "" : "s")} ago" : $"{d} day{(d == 1 ? "" : "s")} left") : r.Status;
			string colour = r.DaysLeft < 0 ? "#B3261E" : "#8A5A00";
			sb.Append($"<tr style=\"border-top:1px solid #E4DCCB;\"><td style=\"padding:6px;\">{H(r.Name)}</td><td style=\"padding:6px;\">{H(r.CategoryName)}</td><td style=\"padding:6px;\">{when}</td>"
				+ $"<td style=\"padding:6px;color:{colour};font-weight:bold;\">{H(status)}</td><td style=\"padding:6px;\">{H(r.ResponsibleTeam)}</td></tr>");
		}
		sb.Append("</table>");
		return sb.ToString();
	}

	// ---- retention (15.1) ------------------------------------------------------------------------------------

	private async Task<string?> RetentionAsync(CancellationToken ct)
	{
		DateOnly today = engine.TodayIst;
		if (await SentTodayAsync(DocReminderScope.Retention, null, null, ct)) return null;
		DocConfig cfg = await engine.ConfigAsync(ct);
		int years = cfg.RetentionYears;
		// Customers holding an identity document still on disk.
		var candidates = await (from v in Db.Set<DocumentVersion>().AsNoTracking()
								join d in Db.Set<CustomerDocument>().AsNoTracking() on v.CustomerDocumentId equals d.CustomerDocumentId
								join i in Db.Set<DocRequiredItem>().AsNoTracking() on d.RequiredItemId equals i.RequiredItemId
								where v.DestroyedUtc == null && i.IsSensitive
								select d.CustomerId).Distinct().ToListAsync(ct);
		int destroyed = 0;
		if (candidates.Count > 0)
		{
			Dictionary<long, List<DocMembership>> current = await engine.MembershipsAsync(candidates, ct);
			List<long> former = candidates.Where(c => !current.ContainsKey(c)).ToList();
			if (former.Count > 0)
			{
				var passEnd = await Db.CustomerPasses.AsNoTracking().Where(p => former.Contains(p.CustomerId) && p.PassType == PassType.MonthlyPass)
					.GroupBy(p => p.CustomerId).Select(g => new { g.Key, End = g.Max(p => p.ValidTo) }).ToListAsync(ct);
				var bookEnd = await Db.Bookings.AsNoTracking().Where(b => former.Contains(b.CustomerId) && b.BillingMonths != null)
					.GroupBy(b => b.CustomerId).Select(g => new { g.Key, End = g.Max(b => b.EndUtc) }).ToListAsync(ct);
				foreach (long c in former)
				{
					DateOnly? left = null;
					var pe = passEnd.FirstOrDefault(x => x.Key == c);
					if (pe != null) left = pe.End;
					var be = bookEnd.FirstOrDefault(x => x.Key == c);
					if (be != null)
					{
						DateOnly b = IstClock.IstDateOf(be.End);
						left = left == null || b > left ? b : left;
					}
					// No membership ever recorded: nothing says when they left, so nothing is destroyed.
					if (left == null || left.Value.AddYears(years) > today) continue;
					List<DocumentVersion> versions = await (from v in Db.Set<DocumentVersion>()
															join d in Db.Set<CustomerDocument>() on v.CustomerDocumentId equals d.CustomerDocumentId
															join i in Db.Set<DocRequiredItem>() on d.RequiredItemId equals i.RequiredItemId
															where d.CustomerId == c && v.DestroyedUtc == null && i.IsSensitive
															select v).ToListAsync(ct);
					string folder = engine.CustomerFolder(c);
					foreach (DocumentVersion v in versions)
					{
						DocumentEngine.TryDelete(Path.Combine(folder, v.StoredName));
						if (v.ThumbStoredName != null) DocumentEngine.TryDelete(Path.Combine(folder, v.ThumbStoredName));
						v.DestroyedUtc = engine.Now;
						destroyed++;
					}
					engine.Event(c, null, "destroyed", $"{versions.Count} identity document file{(versions.Count == 1 ? " was" : "s were")} destroyed, {years} years after the membership ended on {left.Value.ToString("dd MMM yyyy", Inv)}.", system: true);
					await Db.SaveChangesAsync(ct);
				}
			}
		}
		Db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.Retention, DueDate = today, SentUtc = engine.Now, Note = $"{destroyed} destroyed" });
		await Db.SaveChangesAsync(ct);
		return destroyed == 0 ? null : $"{destroyed} identity file(s) destroyed";
	}
}

/// <summary>Runs <see cref="DocumentJobs"/> two minutes after start, then every five minutes.</summary>
public class DocumentWorker(IServiceScopeFactory scopes, ILogger<DocumentWorker> logger) : BackgroundService
{
	protected override async Task ExecuteAsync(CancellationToken stoppingToken)
	{
		try { await Task.Delay(TimeSpan.FromMinutes(2.0), stoppingToken); }
		catch (OperationCanceledException) { return; }
		using PeriodicTimer timer = new PeriodicTimer(TimeSpan.FromMinutes(5.0));
		do
		{
			try
			{
				using IServiceScope scope = scopes.CreateScope();
				await scope.ServiceProvider.GetRequiredService<DocumentJobs>().RunAsync(stoppingToken);
			}
			catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
			{
				break;
			}
			catch (Exception ex)
			{
				logger.LogError(ex, "Documents job pass failed");
			}
		}
		while (await timer.WaitForNextTickAsync(stoppingToken));
	}
}
