using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Documents;
using Regalis.Domain.Entities.Documents;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>
/// Our own documents (section 8). A document is an obligation; a file is one renewal (8.2): renewing adds a version,
/// supersedes the old one (kept), and resets the reminders. Archive takes it out of every count; permanent deletion
/// needs the owner and a typed reason. Rows whose visibility is "the owner alone" are absent for everybody else (14.1).
/// </summary>
public class CompanyDocumentService(DocumentEngine engine) : ICompanyDocumentService
{
	private bool Owner => engine.User.HasPermission("DOC.SETTINGS");

	private sealed record Row(CompanyDocument Doc, CompanyDocCategory Cat, CompanyDocumentVersion? Ver);

	private async Task<List<Row>> RowsAsync(bool includeArchived, CancellationToken ct)
	{
		var q = from c in engine.Db.Set<CompanyDocument>().AsNoTracking()
				join cat in engine.Db.Set<CompanyDocCategory>().AsNoTracking() on c.CategoryId equals cat.CategoryId
				join v in engine.Db.Set<CompanyDocumentVersion>().AsNoTracking() on c.CurrentVersionId equals v.CompanyVersionId into vs
				from v in vs.DefaultIfEmpty()
				where includeArchived || c.ArchivedUtc == null
				select new { c, cat, v };
		return (await q.ToListAsync(ct)).Select(x => new Row(x.c, x.cat, x.v)).Where(r => (r.Doc.Visibility ?? r.Cat.Visibility) < 3 || Owner).ToList();
	}

	private OwnDocRowDto ToDto(Row r, int expiringDays, Dictionary<long, int> reminded)
	{
		bool never = r.Doc.NeverExpires ?? r.Cat.NeverExpires;
		DateOnly today = engine.TodayIst;
		DateOnly? exp = never ? null : r.Ver?.ExpiresOn;
		int? days = exp.HasValue ? exp.Value.DayNumber - today.DayNumber : null;
		string status = r.Doc.ArchivedUtc != null ? "Archived"
			: r.Ver == null ? "Not held"
			: never || !exp.HasValue ? "Never expires"
			: days < 0 ? "Expired"
			: days <= expiringDays ? "Expiring"
			: "In date";
		return new OwnDocRowDto(r.Doc.CompanyDocumentId, r.Doc.Name, r.Cat.CategoryId, r.Cat.Name, r.Doc.Issuer, r.Doc.ResponsibleTeam ?? r.Cat.DefaultTeam,
			r.Doc.Visibility ?? r.Cat.Visibility, never, r.Ver?.DocNumber, exp, days, status,
			r.Ver != null ? reminded.GetValueOrDefault(r.Ver.CompanyVersionId) : 0, r.Ver != null, r.Doc.ArchivedUtc, r.Ver?.FileName, r.Doc.CurrentVersionId);
	}

	public async Task<OwnRegisterDto> RegisterAsync(bool includeArchived, CancellationToken ct)
	{
		DocConfig cfg = await engine.ConfigAsync(ct);
		List<Row> rows = await RowsAsync(includeArchived, ct);
		List<long> vids = rows.Where(r => r.Ver != null).Select(r => r.Ver!.CompanyVersionId).ToList();
		Dictionary<long, int> reminded = (await engine.Db.Set<DocumentReminder>().AsNoTracking()
			.Where(x => x.CompanyVersionId != null && vids.Contains(x.CompanyVersionId.Value) && (x.Scope == DocReminderScope.CompanyLadder || x.Scope == DocReminderScope.CompanyWeeklyOverdue))
			.GroupBy(x => x.CompanyVersionId).Select(g => new { g.Key, N = g.Count() }).ToListAsync(ct)).ToDictionary(x => x.Key!.Value, x => x.N);
		List<OwnDocRowDto> all = rows.Select(r => ToDto(r, cfg.ExpiringDays, reminded)).ToList();
		List<OwnDocRowDto> live = all.Where(r => r.ArchivedUtc == null).ToList();
		OwnFiguresDto figures = new(
			live.Count(r => r.Status is "In date" or "Expiring" or "Never expires"),
			live.Count(r => r.Status == "Expiring"),
			live.Count(r => r.Status == "Expired"),
			live.Count(r => r.Status == "Never expires"),
			live.Count(r => r.Status == "Not held"),
			cfg.ExpiringDays);
		// Expired first, then expiring, in date order (figure 8.2).
		List<OwnDocRowDto> attention = live.Where(r => r.Status is "Expired" or "Expiring").OrderBy(r => r.ExpiresOn).ToList();
		var cats = await engine.Db.Set<CompanyDocCategory>().AsNoTracking().OrderBy(c => c.SortOrder).ToListAsync(ct);
		List<DocCategoryDto> catDtos = cats.Select(c => new DocCategoryDto(c.CategoryId, c.Name, c.Visibility, c.ReminderOffsets, c.WeeklyAfter, c.NeverExpires, c.DefaultTeam, c.SortOrder,
			live.Count(r => r.CategoryId == c.CategoryId))).Where(c => c.Visibility < 3 || Owner).ToList();
		List<string> teams = cfg.Values.Keys.Where(k => k.StartsWith("team.", StringComparison.Ordinal)).Select(k => k.Substring(5)).OrderBy(k => k).ToList();
		return new OwnRegisterDto(figures, attention, all.OrderBy(r => r.CategoryName).ThenBy(r => r.Name).ToList(), catDtos, teams, Owner);
	}

	private async Task<Row> OneAsync(long id, CancellationToken ct)
	{
		return (await RowsAsync(true, ct)).FirstOrDefault(r => r.Doc.CompanyDocumentId == id) ?? throw new NotFoundException("Company document", id);
	}

	public async Task<OwnDocDetailDto> DetailAsync(long id, CancellationToken ct)
	{
		DocConfig cfg = await engine.ConfigAsync(ct);
		Row r = await OneAsync(id, ct);
		List<CompanyDocumentVersion> versions = await engine.Db.Set<CompanyDocumentVersion>().AsNoTracking().Where(v => v.CompanyDocumentId == id).OrderByDescending(v => v.CompanyVersionId).ToListAsync(ct);
		List<DocumentReminder> rem = await engine.Db.Set<DocumentReminder>().AsNoTracking().Where(x => x.CompanyDocumentId == id).OrderByDescending(x => x.SentUtc).Take(100).ToListAsync(ct);
		List<DocumentEvent> events = await engine.Db.Set<DocumentEvent>().AsNoTracking().Where(e => e.CompanyDocumentId == id).OrderByDescending(e => e.EventId).Take(100).ToListAsync(ct);
		Dictionary<long, string> names = await engine.NamesAsync(versions.Select(v => (long?)v.UploadedBy).Append(r.Doc.ArchivedBy), ct);
		Dictionary<long, int> reminded = r.Ver == null ? new() : new() { [r.Ver.CompanyVersionId] = rem.Count(x => x.CompanyVersionId == r.Ver.CompanyVersionId && (x.Scope == DocReminderScope.CompanyLadder || x.Scope == DocReminderScope.CompanyWeeklyOverdue)) };
		int shared = await engine.Db.Set<CustomerDocument>().CountAsync(d => d.CompanyDocumentId == id && d.State == DocState.Sent, ct);
		return new OwnDocDetailDto(ToDto(r, cfg.ExpiringDays, reminded), r.Doc.ReminderOffsets ?? r.Cat.ReminderOffsets, r.Cat.WeeklyAfter,
			versions.Select(v => new OwnVersionDto(v.CompanyVersionId, v.DocNumber, v.IssuedOn, v.ExpiresOn, v.FileName, v.ContentType, v.SizeBytes, v.PageCount, v.Note,
				DocumentEngine.Short(names.GetValueOrDefault(v.UploadedBy)), v.UploadedUtc, v.IsSuperseded)).ToList(),
			rem.Select(x => new OwnReminderDto(x.DueDate, x.OffsetDays, x.SentUtc, x.Recipients, x.Note, (byte)x.Scope)).ToList(),
			events.Select(e => new DocEventDto(e.EventId, e.Kind, e.Text, e.ByLabel, false, e.EventUtc)).ToList(),
			r.Doc.ArchiveReason, r.Doc.ArchivedBy.HasValue ? DocumentEngine.Short(names.GetValueOrDefault(r.Doc.ArchivedBy.Value)) : null, Owner, shared);
	}

	private async Task<CompanyDocCategory> CategoryAsync(int id, CancellationToken ct)
	{
		CompanyDocCategory cat = await engine.Db.Set<CompanyDocCategory>().AsNoTracking().FirstOrDefaultAsync(c => c.CategoryId == id, ct)
			?? throw new BusinessRuleException("Pick a category.", "DOC_CATEGORY_REQUIRED");
		if (cat.Visibility == 3 && !Owner) throw new ForbiddenException("Only the owner can file documents in this category.");
		return cat;
	}

	public async Task<OwnDocDetailDto> CreateAsync(OwnDocRequest r, DocFileUpload? file, CancellationToken ct)
	{
		string? name = DocumentEngine.Clip(r.Name, 160);
		if (name == null) throw new BusinessRuleException("Give the document a name.", "DOC_NAME_REQUIRED");
		CompanyDocCategory cat = await CategoryAsync(r.CategoryId, ct);
		if (r.Visibility == 3 && !Owner) throw new ForbiddenException("Only the owner can make a document owner-only.");
		DocumentEngine.StoredFile? stored = file != null && file.Length > 0 ? await engine.StoreAsync(file, engine.CompanyFolder, ct) : null;
		CompanyDocument c = new()
		{
			CategoryId = cat.CategoryId,
			Name = name,
			Issuer = DocumentEngine.Clip(r.Issuer, 160),
			ResponsibleTeam = DocumentEngine.Clip(r.ResponsibleTeam, 60) ?? cat.DefaultTeam,
			Visibility = r.Visibility is >= 1 and <= 3 ? r.Visibility : null,
			ReminderOffsets = DocumentAdminService.NormaliseOffsets(r.ReminderOffsets),
			NeverExpires = r.NeverExpires,
			RenewalCycleMonths = r.RenewalCycleMonths,
			CreatedUtc = engine.Now,
			CreatedBy = engine.User.UserId
		};
		try
		{
			await engine.InTransactionAsync(async () =>
			{
			engine.Db.Set<CompanyDocument>().Add(c);
			await engine.Db.SaveChangesAsync(ct);
			if (stored != null)
			{
				await AddVersionAsync(c, stored, r.DocNumber, r.IssuedOn, r.ExpiresOn, r.Note, ct);
			}
			engine.Event(null, null, "created", $"{engine.MyLabel} added {name}" + (stored != null ? $" with {stored.FileName}." : " to the checklist (nothing filed yet)."), companyDocumentId: c.CompanyDocumentId);
			await engine.Db.SaveChangesAsync(ct);
			}, ct);
		}
		catch
		{
			if (stored != null) DocumentEngine.TryDelete(stored.FullPath);
			throw;
		}
		return await DetailAsync(c.CompanyDocumentId, ct);
	}

	private async Task AddVersionAsync(CompanyDocument c, DocumentEngine.StoredFile stored, string? number, DateOnly? issued, DateOnly? expires, string? note, CancellationToken ct)
	{
		List<CompanyDocumentVersion> older = await engine.Db.Set<CompanyDocumentVersion>().Where(v => v.CompanyDocumentId == c.CompanyDocumentId && !v.IsSuperseded).ToListAsync(ct);
		foreach (CompanyDocumentVersion o in older) o.IsSuperseded = true;
		CompanyDocumentVersion v = new()
		{
			CompanyDocumentId = c.CompanyDocumentId,
			DocNumber = DocumentEngine.Clip(number, 80),
			IssuedOn = issued,
			ExpiresOn = expires,
			FileName = stored.FileName,
			StoredName = stored.StoredName,
			ContentType = stored.ContentType,
			SizeBytes = stored.Size,
			PageCount = stored.Pages,
			Note = DocumentEngine.Clip(note, 300),
			UploadedBy = engine.User.UserId,
			UploadedUtc = engine.Now
		};
		engine.Db.Set<CompanyDocumentVersion>().Add(v);
		await engine.Db.SaveChangesAsync(ct);
		c.CurrentVersionId = v.CompanyVersionId;
	}

	public async Task<OwnDocDetailDto> UpdateAsync(long id, OwnDocRequest r, CancellationToken ct)
	{
		await OneAsync(id, ct);
		CompanyDocument c = await engine.Db.Set<CompanyDocument>().FirstAsync(x => x.CompanyDocumentId == id, ct);
		string? name = DocumentEngine.Clip(r.Name, 160);
		if (name == null) throw new BusinessRuleException("Give the document a name.", "DOC_NAME_REQUIRED");
		CompanyDocCategory cat = await CategoryAsync(r.CategoryId, ct);
		if (r.Visibility == 3 && !Owner) throw new ForbiddenException("Only the owner can make a document owner-only.");
		c.CategoryId = cat.CategoryId;
		c.Name = name;
		c.Issuer = DocumentEngine.Clip(r.Issuer, 160);
		c.ResponsibleTeam = DocumentEngine.Clip(r.ResponsibleTeam, 60);
		c.Visibility = r.Visibility is >= 1 and <= 3 ? r.Visibility : null;
		c.ReminderOffsets = DocumentAdminService.NormaliseOffsets(r.ReminderOffsets);
		c.NeverExpires = r.NeverExpires;
		c.RenewalCycleMonths = r.RenewalCycleMonths;
		if (c.CurrentVersionId.HasValue && (r.DocNumber != null || r.ExpiresOn.HasValue || r.IssuedOn.HasValue))
		{
			CompanyDocumentVersion v = await engine.Db.Set<CompanyDocumentVersion>().FirstAsync(x => x.CompanyVersionId == c.CurrentVersionId.Value, ct);
			v.DocNumber = DocumentEngine.Clip(r.DocNumber, 80) ?? v.DocNumber;
			v.IssuedOn = r.IssuedOn ?? v.IssuedOn;
			v.ExpiresOn = r.ExpiresOn ?? v.ExpiresOn;
		}
		engine.Event(null, null, "edited", $"{engine.MyLabel} edited the details.", companyDocumentId: id);
		await engine.Db.SaveChangesAsync(ct);
		return await DetailAsync(id, ct);
	}

	public async Task<OwnDocDetailDto> RenewAsync(long id, OwnRenewRequest r, DocFileUpload file, CancellationToken ct)
	{
		Row row = await OneAsync(id, ct);
		if (row.Doc.ArchivedUtc != null) throw new BusinessRuleException("This document is archived. Restore it first.", "DOC_ARCHIVED");
		DocumentEngine.StoredFile stored = await engine.StoreAsync(file, engine.CompanyFolder, ct);
		try
		{
			await engine.InTransactionAsync(async () =>
			{
			CompanyDocument c = await engine.Db.Set<CompanyDocument>().FirstAsync(x => x.CompanyDocumentId == id, ct);
			await AddVersionAsync(c, stored, r.DocNumber, r.IssuedOn, r.ExpiresOn, r.Note, ct);
			engine.Event(null, null, "renewed", $"{engine.MyLabel} filed a new version ({stored.FileName})" + (r.ExpiresOn.HasValue ? $", expiring {DocumentEngine.DateText(r.ExpiresOn.Value)}." : ".")
				+ " The previous one is kept as superseded; the reminders start again from the new expiry.", companyDocumentId: id);
			await engine.Db.SaveChangesAsync(ct);
			}, ct);
		}
		catch
		{
			DocumentEngine.TryDelete(stored.FullPath);
			throw;
		}
		return await DetailAsync(id, ct);
	}

	public async Task<OwnDocDetailDto> ArchiveAsync(long id, DocReasonRequest request, CancellationToken ct)
	{
		string? reason = DocumentEngine.Clip(request.Reason, 300);
		if (reason == null) throw new BusinessRuleException("Say why it is being archived.", "DOC_REASON_REQUIRED");
		await OneAsync(id, ct);
		CompanyDocument c = await engine.Db.Set<CompanyDocument>().FirstAsync(x => x.CompanyDocumentId == id, ct);
		c.ArchivedUtc = engine.Now;
		c.ArchivedBy = engine.User.UserId;
		c.ArchiveReason = reason;
		engine.Event(null, null, "archived", $"{engine.MyLabel} archived it: {reason}", companyDocumentId: id);
		await engine.Db.SaveChangesAsync(ct);
		return await DetailAsync(id, ct);
	}

	public async Task<OwnDocDetailDto> RestoreAsync(long id, CancellationToken ct)
	{
		await OneAsync(id, ct);
		CompanyDocument c = await engine.Db.Set<CompanyDocument>().FirstAsync(x => x.CompanyDocumentId == id, ct);
		c.ArchivedUtc = null;
		c.ArchivedBy = null;
		c.ArchiveReason = null;
		engine.Event(null, null, "restored", $"{engine.MyLabel} restored it from the archive.", companyDocumentId: id);
		await engine.Db.SaveChangesAsync(ct);
		return await DetailAsync(id, ct);
	}

	/// <summary>Permanent deletion: the owner, a typed reason, recorded (8.4). The event row stays.</summary>
	public async Task DeleteAsync(long id, DocReasonRequest request, CancellationToken ct)
	{
		string? reason = DocumentEngine.Clip(request.Reason, 300);
		if (reason == null) throw new BusinessRuleException("Type why it is being deleted for good. It is recorded.", "DOC_REASON_REQUIRED");
		Row row = await OneAsync(id, ct);
		if (await engine.Db.Set<CustomerDocument>().AnyAsync(d => d.CompanyDocumentId == id, ct))
		{
			throw new BusinessRuleException("Customers have been sent this document. Archive it instead, so their copy still opens.", "DOC_SHARED");
		}
		List<CompanyDocumentVersion> versions = await engine.Db.Set<CompanyDocumentVersion>().Where(v => v.CompanyDocumentId == id).ToListAsync(ct);
		CompanyDocument c = await engine.Db.Set<CompanyDocument>().FirstAsync(x => x.CompanyDocumentId == id, ct);
		engine.Event(null, null, "deleted", $"{engine.MyLabel} deleted {row.Doc.Name} ({row.Cat.Name}, {versions.Count} file(s)) for good: {reason}", companyDocumentId: id);
		engine.Db.Set<CompanyDocumentVersion>().RemoveRange(versions);
		engine.Db.Set<CompanyDocument>().Remove(c);
		await engine.Db.SaveChangesAsync(ct);
		foreach (CompanyDocumentVersion v in versions)
		{
			DocumentEngine.TryDelete(Path.Combine(engine.CompanyFolder, v.StoredName));
		}
	}

	public async Task<DocLinkDto> LinkAsync(long id, long? versionId, string? mode, CancellationToken ct)
	{
		Row r = await OneAsync(id, ct);
		long vid = versionId ?? r.Doc.CurrentVersionId ?? throw new NotFoundException("Company document file", id);
		bool ok = await engine.Db.Set<CompanyDocumentVersion>().AnyAsync(v => v.CompanyVersionId == vid && v.CompanyDocumentId == id, ct);
		if (!ok) throw new NotFoundException("Company document file", vid);
		engine.Access(null, null, id, vid, engine.User.UserId, false, DocAccessAction.LinkMinted);
		await engine.Db.SaveChangesAsync(ct);
		return await engine.MintAsync("o", vid, mode == "download" ? "download" : "view", ct);
	}

	public async Task<DocActionResultDto> EmailListAsync(CancellationToken ct)
	{
		OwnRegisterDto reg = await RegisterAsync(false, ct);
		string? to = engine.User.Email;
		if (string.IsNullOrWhiteSpace(to)) throw new BusinessRuleException("Your account has no email address.", "DOC_NO_EMAIL");
		string html = DocumentJobs.AttentionHtml("Needs attention now", reg.Attention, reg.Figures.ExpiringDays);
		string? err = await engine.StaffEmailAsync(new[] { to }, "Regalis — our own documents that need attention", html, ct);
		if (err != null) throw new BusinessRuleException("The email could not be sent: " + err, "DOC_EMAIL_FAILED");
		return new DocActionResultDto($"Sent to {to}.");
	}
}
