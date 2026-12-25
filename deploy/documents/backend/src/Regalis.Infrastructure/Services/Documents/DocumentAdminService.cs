using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Documents;
using Regalis.Domain.Entities.Documents;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>Admin portal, customer documents (sections 5, 6, 7, 9, 11, 12, 15 settings). Permissions are on the controller;
/// the field-level limits (sensitive files, early release inside a send) are checked here.</summary>
public class DocumentAdminService(DocumentEngine engine, DocumentWriter writer, DocumentPdf pdf) : IDocumentAdminService
{
	private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

	// ---- the customer list (5) --------------------------------------------------------------------

	public async Task<DocCustomerListDto> CustomersAsync(CancellationToken ct)
	{
		List<DocCustomerState> states = (await engine.StatesAsync(null, ct)).Where(s => s.Lines.Count > 0 || s.Given.Count > 0 || s.Docs.Count > 0).ToList();
		List<long> ids = states.Select(s => s.User.UserId).ToList();
		var lastIds = await engine.Db.Set<DocumentEvent>().AsNoTracking().Where(e => e.CustomerId != null && ids.Contains(e.CustomerId.Value))
			.GroupBy(e => e.CustomerId).Select(g => g.Max(e => e.EventId)).ToListAsync(ct);
		Dictionary<long, DocumentEvent> last = (await engine.Db.Set<DocumentEvent>().AsNoTracking().Where(e => lastIds.Contains(e.EventId)).ToListAsync(ct))
			.ToDictionary(e => e.CustomerId!.Value);
		var reminded = await engine.Db.Set<DocumentReminder>().AsNoTracking().Where(r => r.Scope == DocReminderScope.CustomerWeekly && r.CustomerId != null && ids.Contains(r.CustomerId.Value))
			.GroupBy(r => r.CustomerId).Select(g => new { Id = g.Key, At = g.Max(r => r.SentUtc) }).ToListAsync(ct);
		DateTime old = engine.Now.AddDays(-3);
		List<DocCustomerRowDto> rows = new();
		int waiting = 0, waitingOld = 0, onCustomer = 0;
		foreach (DocCustomerState s in states)
		{
			List<DocLine> counted = s.Lines.Where(l => l.Counted).ToList();
			List<DocLine> toCheck = s.Lines.Where(l => l.State == DocState.BeingChecked).ToList();
			DateTime? oldest = toCheck.Select(l => UploadedOf(s, l)).Where(d => d.HasValue).Min();
			waiting += toCheck.Count;
			waitingOld += toCheck.Count(l => UploadedOf(s, l) < old);
			int notSent = counted.Count(l => l.State == DocState.NotSent);
			int sentBack = counted.Count(l => l.State == DocState.SentBack && !l.Done);
			onCustomer += notSent + sentBack;
			int group = toCheck.Count > 0 ? 0 : (s.Total > 0 && !s.Complete ? 1 : (s.Complete ? 2 : 3));
			DocumentEvent? e = last.GetValueOrDefault(s.User.UserId);
			string? by = e == null ? null : e.ByCustomer ? (e.Kind == "uploaded" ? "they uploaded" : "the customer") : e.Kind switch
			{
				"accepted" => "we accepted",
				"sent_back" => "we sent back",
				"sent" or "sent_again" => "we sent",
				"held" => "we prepared",
				"uploaded_for" => "we uploaded for them",
				_ => e.ByLabel == "Regalis" ? "Regalis" : "we updated"
			};
			int weGave = s.Given.Count(g => g.Doc != null && g.Doc.State == DocState.Sent);
			rows.Add(new DocCustomerRowDto(s.User.UserId, s.DisplayName, string.IsNullOrWhiteSpace(s.User.CompanyName) ? "Individual" : s.User.FullName, s.User.MobileNumber,
				s.Memberships.Select(m => new DocMembershipDto((byte)m.Type, DocumentEngine.TypeLabel(m.Type), m.Label, m.SinceUtc)).ToList(),
				s.DoneCount, s.Total, toCheck.Count, sentBack, notSent, weGave, s.Given.Count, s.HoldActive, e?.EventUtc, by, group,
				s.IsVirtualOffice, s.IsCabin, reminded.FirstOrDefault(r => r.Id == s.User.UserId)?.At, oldest));
		}
		// Waiting on us first, then waiting on the customer, then complete - oldest activity first in each (5.4).
		rows = rows.OrderBy(r => r.Group).ThenBy(r => r.Group == 0 ? r.OldestUploadUtc ?? DateTime.MaxValue : r.LastActivityUtc ?? DateTime.MinValue).ThenBy(r => r.Name).ToList();
		DocListFiguresDto figures = new(waiting, waitingOld, onCustomer, states.Count(s => s.Complete), states.Count(s => s.Total > 0), states.Count(s => s.HoldActive));
		return new DocCustomerListDto(figures, rows);
	}

	private static DateTime? UploadedOf(DocCustomerState s, DocLine l)
	{
		if (l.Doc?.CurrentVersionId != null && s.Versions.TryGetValue(l.Doc.CurrentVersionId.Value, out DocumentVersion v)) return v.UploadedUtc;
		return l.Doc?.UpdatedUtc ?? l.Doc?.CreatedUtc;
	}

	// ---- one customer (6) ----------------------------------------------------------------------------

	public async Task<DocAdminCustomerDto> CustomerAsync(long customerId, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		Dictionary<long, string> names = await engine.NamesAsync(DocumentEngine.NameIds(s), ct);
		Dictionary<long, CompanyDocumentVersion> co = await engine.CompanyCurrentAsync(s.Docs, ct);
		List<DocLineDto> lines = s.Lines.OrderBy(l => l.Counted ? 0 : l.AddedLater ? 1 : 2).ThenBy(l => l.Item?.SortOrder ?? 999).ThenBy(l => l.Key)
			.Select(l => engine.LineDto(s, l, names, true)).ToList();
		List<DocSentDto> given = s.Given.Select(g => engine.GivenDto(s, g, names, co)).ToList();
		List<DocEventDto> history = (await engine.Db.Set<DocumentEvent>().AsNoTracking().Where(e => e.CustomerId == customerId)
			.OrderByDescending(e => e.EventId).Take(200).ToListAsync(ct))
			.Select(e => new DocEventDto(e.EventId, e.Kind, e.Text, e.ByCustomer ? "Customer" : e.ByLabel, e.ByCustomer, e.EventUtc)).ToList();
		List<string> outstanding = s.Lines.Where(l => l.OnCustomer).Select(l => l.Name).ToList();
		string? wa = DocumentEngine.WhatsAppLink(s.User.MobileNumber, outstanding.Count == 0
			? $"Hello {s.User.FullName}, this is Regalis WorkSpace about your documents."
			: $"Hello {s.User.FullName}, this is Regalis WorkSpace. We still need: {string.Join(", ", outstanding)}. You can upload them in your Regalis account under Documents.");
		return new DocAdminCustomerDto(s.User.UserId, s.DisplayName, s.User.CompanyName, s.User.FullName, s.User.Email, s.User.MobileNumber,
			s.Memberships.Select(m => new DocMembershipDto((byte)m.Type, DocumentEngine.TypeLabel(m.Type), m.Label, m.SinceUtc)).ToList(),
			s.IsVirtualOffice, s.HoldActive, s.Pref?.HoldReleasedEarly ?? false, s.Pref?.HoldReleasedUtc, s.DoneCount, s.Total, s.Complete,
			s.Pref?.RemindersOff ?? false, lines, given, history, wa);
	}

	public async Task<DocDetailDto> DetailAsync(long customerId, string key, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		return await writer.DetailAsync(s, key, true, ct);
	}

	// ---- checking (12) ----------------------------------------------------------------------------------

	private async Task<(CustomerDocument doc, DocRequiredItem? item)> CheckableAsync(long documentId, CancellationToken ct)
	{
		CustomerDocument doc = await engine.Db.Set<CustomerDocument>().FirstOrDefaultAsync(d => d.CustomerDocumentId == documentId && d.Direction == DocDirection.FromCustomer, ct)
			?? throw new NotFoundException("Document", documentId);
		DocRequiredItem? item = doc.RequiredItemId.HasValue ? await engine.Db.Set<DocRequiredItem>().AsNoTracking().FirstOrDefaultAsync(i => i.RequiredItemId == doc.RequiredItemId.Value, ct) : null;
		// Nobody can accept a document they could not open (12.3).
		if (item?.IsSensitive == true && !engine.User.HasPermission("DOC.SENSITIVE"))
		{
			throw new ForbiddenException("Only managers and the owner can check Aadhaar, PAN, passports and photographs.");
		}
		if (doc.State != DocState.BeingChecked)
		{
			throw new BusinessRuleException("Only an upload waiting to be checked can be accepted or sent back.", "DOC_NOT_WAITING");
		}
		return (doc, item);
	}

	public async Task<DocActionResultDto> AcceptAsync(long documentId, CancellationToken ct)
	{
		(CustomerDocument doc, DocRequiredItem? item) = await CheckableAsync(documentId, ct);
		string name = item?.Name ?? doc.Title ?? "Document";
		DocumentVersion? replaced = doc.AcceptedVersionId.HasValue && doc.AcceptedVersionId != doc.CurrentVersionId
			? await engine.Db.Set<DocumentVersion>().FirstOrDefaultAsync(v => v.VersionId == doc.AcceptedVersionId.Value, ct) : null;
		doc.AcceptedVersionId = doc.CurrentVersionId;
		if (doc.DeclarationText != null && doc.CurrentVersionId == null)
		{
			doc.AcceptedDeclaration = doc.DeclarationText;
		}
		doc.State = DocState.Accepted;
		doc.AcceptedBy = engine.User.UserId;
		doc.AcceptedUtc = engine.Now;
		doc.CheckedBy = engine.User.UserId;
		doc.CheckedUtc = engine.Now;
		doc.RejectionReason = null;
		doc.UpdatedUtc = engine.Now;
		engine.Event(doc.CustomerId, doc.CustomerDocumentId, "accepted", $"{engine.MyLabel} accepted {name}." + (replaced != null ? $" It replaces {replaced.FileName}." : ""));
		await engine.Db.SaveChangesAsync(ct);
		bool released = await engine.AfterChangeAsync(doc.CustomerId, ct);
		return new DocActionResultDto(released ? $"Accepted. That was the last item, so the held documents were released and the customer was told." : "Accepted.");
	}

	public async Task<DocActionResultDto> RejectAsync(long documentId, DocReasonRequest request, CancellationToken ct)
	{
		string? reason = DocumentEngine.Clip(request.Reason, 500);
		if (reason == null)
		{
			throw new BusinessRuleException("Say what was wrong in a sentence. The customer reads it word for word, and “rejected” on its own will produce a telephone call.", "DOC_REASON_REQUIRED");
		}
		(CustomerDocument doc, DocRequiredItem? item) = await CheckableAsync(documentId, ct);
		string name = item?.Name ?? doc.Title ?? "Document";
		doc.State = DocState.SentBack;
		doc.RejectionReason = reason;
		doc.CheckedBy = engine.User.UserId;
		doc.CheckedUtc = engine.Now;
		doc.UpdatedUtc = engine.Now;
		engine.Event(doc.CustomerId, doc.CustomerDocumentId, "sent_back", $"{engine.MyLabel} sent back {name}: {reason}");
		DocConfig cfg = await engine.ConfigAsync(ct);
		string? wa = null;
		if (cfg.Bool("msg.sentBack.on"))
		{
			User customer = await engine.Db.Users.AsNoTracking().FirstAsync(u => u.UserId == doc.CustomerId, ct);
			await engine.TellCustomerAsync(customer, $"A document was sent back: {name}", reason, doc.CustomerDocumentId, "/documents", true, ct);
			wa = DocumentEngine.WhatsAppLink(customer.MobileNumber, $"Hello {customer.FullName}, we could not accept your {name}: {reason} Please upload it again in your Regalis account under Documents.");
		}
		await engine.Db.SaveChangesAsync(ct);
		await engine.AfterChangeAsync(doc.CustomerId, ct);
		return new DocActionResultDto("Sent back. The customer sees your sentence on their own screen.", wa);
	}

	public async Task<DocLineDto> UploadForAsync(long customerId, string key, DocFileUpload file, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		DocLine line = engine.FindLine(s, key);
		return await writer.UploadAsync(s, line, file, true, ct);
	}

	public async Task<DocActionResultDto> NotApplicableAsync(long customerId, string key, DocReasonRequest request, CancellationToken ct)
	{
		string? reason = DocumentEngine.Clip(request.Reason, 200);
		if (reason == null)
		{
			throw new BusinessRuleException("Say why it does not apply. The customer sees the reason on the greyed line.", "DOC_REASON_REQUIRED");
		}
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		DocLine line = engine.FindLine(s, key);
		if (line.AddedLater)
		{
			throw new BusinessRuleException("This line is not asked of this customer yet.", "DOC_NOT_ASKED");
		}
		CustomerDocument doc = await TrackedOrNewAsync(s, line, ct);
		doc.State = DocState.NotApplicable;
		doc.NotApplicableReason = reason;
		doc.UpdatedUtc = engine.Now;
		await engine.Db.SaveChangesAsync(ct);
		engine.Event(customerId, doc.CustomerDocumentId, "not_applicable", $"{engine.MyLabel} marked {line.Name} as does not apply: {reason}");
		await engine.Db.SaveChangesAsync(ct);
		bool released = await engine.AfterChangeAsync(customerId, ct);
		return new DocActionResultDto(released ? "Marked does not apply. The list is now complete and the held documents were released." : "Marked does not apply.");
	}

	public async Task<DocActionResultDto> AppliesAgainAsync(long customerId, string key, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		DocLine line = engine.FindLine(s, key);
		if (line.Doc == null || line.State != DocState.NotApplicable)
		{
			throw new BusinessRuleException("This line is not marked as does not apply.", "DOC_NOT_NA");
		}
		CustomerDocument doc = await engine.Db.Set<CustomerDocument>().FirstAsync(d => d.CustomerDocumentId == line.Doc.CustomerDocumentId, ct);
		doc.State = doc.AcceptedUtc.HasValue ? DocState.Accepted : (doc.CurrentVersionId.HasValue || doc.DeclarationText != null) ? DocState.BeingChecked : DocState.NotSent;
		doc.NotApplicableReason = null;
		doc.UpdatedUtc = engine.Now;
		engine.Event(customerId, doc.CustomerDocumentId, "applies", $"{engine.MyLabel} asked for {line.Name} again.");
		await engine.Db.SaveChangesAsync(ct);
		await engine.AfterChangeAsync(customerId, ct);
		return new DocActionResultDto("It is asked for again.");
	}

	/// <summary>A line added to the list after this customer joined is only a note until somebody asks for it (9.5).</summary>
	public async Task<DocActionResultDto> AskAsync(long customerId, string key, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		DocLine line = engine.FindLine(s, key);
		if (!line.AddedLater)
		{
			throw new BusinessRuleException("This line is already asked for.", "DOC_ALREADY_ASKED");
		}
		CustomerDocument doc = await TrackedOrNewAsync(s, line, ct);
		await engine.Db.SaveChangesAsync(ct);
		engine.Event(customerId, doc.CustomerDocumentId, "asked", $"{engine.MyLabel} asked for {line.Name}, added to the list after they joined.");
		await engine.Db.SaveChangesAsync(ct);
		await engine.AfterChangeAsync(customerId, ct);
		return new DocActionResultDto("Added to their list. The weekly reminder picks it up from now on.");
	}

	private async Task<CustomerDocument> TrackedOrNewAsync(DocCustomerState s, DocLine line, CancellationToken ct)
	{
		if (line.Doc != null)
		{
			return await engine.Db.Set<CustomerDocument>().FirstAsync(d => d.CustomerDocumentId == line.Doc.CustomerDocumentId, ct);
		}
		CustomerDocument doc = new()
		{
			CustomerId = s.User.UserId,
			RequiredItemId = line.Item?.RequiredItemId,
			Direction = DocDirection.FromCustomer,
			State = DocState.NotSent,
			CreatedUtc = engine.Now
		};
		engine.Db.Set<CustomerDocument>().Add(doc);
		return doc;
	}

	public async Task<List<DocChipDto>> ChipsAsync(CancellationToken ct) => (await engine.ConfigAsync(ct)).Chips();

	// ---- sending (7) ---------------------------------------------------------------------------------------

	public async Task<DocSendContextDto> SendContextAsync(long customerId, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		Dictionary<long, string> names = await engine.NamesAsync(DocumentEngine.NameIds(s), ct);
		Dictionary<long, CompanyDocumentVersion> co = await engine.CompanyCurrentAsync(s.Docs, ct);
		List<DocTemplateDto> templates = (await engine.Db.Set<DocTemplate>().AsNoTracking().Where(t => t.IsActive).OrderBy(t => t.TemplateId).ToListAsync(ct))
			.Select(t => new DocTemplateDto(t.TemplateId, (byte)t.Kind, t.Name, t.Title, t.Body, t.IsActive)).ToList();
		bool canSettings = engine.User.HasPermission("DOC.SETTINGS");
		var own = await (from c in engine.Db.Set<CompanyDocument>().AsNoTracking()
						 join cat in engine.Db.Set<CompanyDocCategory>().AsNoTracking() on c.CategoryId equals cat.CategoryId
						 join v in engine.Db.Set<CompanyDocumentVersion>().AsNoTracking() on c.CurrentVersionId equals v.CompanyVersionId
						 where c.ArchivedUtc == null
						 select new { c.CompanyDocumentId, c.Name, Cat = cat.Name, Vis = c.Visibility ?? cat.Visibility, v.ExpiresOn, v.FileName }).ToListAsync(ct);
		List<DocCategoryDto> cats = await CategoriesAsync(ct);
		int held = s.Docs.Count(d => d.Direction == DocDirection.ToCustomer && d.State == DocState.Held)
			+ s.Given.Count(g => g.Doc == null && (g.Item?.IsHeld ?? false));
		return new DocSendContextDto(s.User.UserId, s.DisplayName, s.User.Email, s.User.MobileNumber,
			s.Memberships.Select(m => new DocMembershipDto((byte)m.Type, DocumentEngine.TypeLabel(m.Type), m.Label, m.SinceUtc)).ToList(),
			s.IsVirtualOffice, s.HoldActive, s.HoldActive ? held : 0, s.Lines.Count(l => l.Counted && !l.Done),
			s.Given.Select(g => engine.GivenDto(s, g, names, co)).ToList(), templates,
			own.Where(o => o.Vis < 3 || canSettings).Select(o => new DocOwnPickDto(o.CompanyDocumentId, o.Name, o.Cat, o.ExpiresOn, o.FileName)).ToList(),
			cats, engine.User.HasPermission("DOC.RELEASE"));
	}

	public async Task<DocDraftDto> DraftAsync(int templateId, DocDraftRequest request, CancellationToken ct)
	{
		DocTemplate t = await engine.Db.Set<DocTemplate>().AsNoTracking().FirstOrDefaultAsync(x => x.TemplateId == templateId && x.IsActive, ct)
			?? throw new NotFoundException("Template", templateId);
		DocCustomerState s = await engine.StateAsync(request.CustomerId, ct);
		byte[] bytes = await pdf.RenderAsync(t, s, ct);
		Directory.CreateDirectory(engine.DraftFolder);
		long id = engine.Now.Ticks;
		await File.WriteAllBytesAsync(Path.Combine(engine.DraftFolder, $"{engine.User.UserId}_{id}.pdf"), bytes, ct);
		DocLinkDto link = await engine.MintAsync("d", id, "view", ct);
		string fileName = $"{t.Name} - {s.DisplayName}.pdf";
		return new DocDraftDto(id.ToString(Inv), SafeName(fileName), link.Url);
	}

	public static string SafeName(string n) => string.Concat(n.Select(c => Path.GetInvalidFileNameChars().Contains(c) ? '-' : c));

	public Task<DocFileContent> DraftFileAsync(string token, CancellationToken ct)
	{
		string path = Path.Combine(engine.DraftFolder, $"{engine.User.UserId}_{token}.pdf");
		if (!long.TryParse(token, NumberStyles.None, Inv, out _) || !File.Exists(path))
		{
			throw new NotFoundException("Draft", token);
		}
		return Task.FromResult(new DocFileContent(path, "application/pdf", "draft.pdf", true));
	}

	public async Task<DocSendResultDto> SendAsync(DocSendRequest r, DocFileUpload? file, CancellationToken ct)
	{
		if (r.Kind < 1 || r.Kind > 8)
		{
			throw new BusinessRuleException("Pick what kind of document this is first.", "DOC_KIND_REQUIRED");
		}
		DocKind kind = (DocKind)r.Kind;
		DocCustomerState s = await engine.StateAsync(r.CustomerId, ct);
		if (r.TellByEmail && (string.IsNullOrWhiteSpace(s.User.Email) || s.User.Email.EndsWith(".invalid", StringComparison.OrdinalIgnoreCase)))
		{
			throw new BusinessRuleException("There is no email address for this customer, so they cannot be told. Add one in CRM, or hand them the document at the desk.", "DOC_NO_EMAIL");
		}
		List<DocRequiredItem> items = await engine.ItemsAsync(ct);
		DocRequiredItem? item = null;
		if (r.RequiredItemId.HasValue)
		{
			item = items.FirstOrDefault(i => i.RequiredItemId == r.RequiredItemId.Value && i.Side == DocListSide.ToCustomer)
				?? throw new BusinessRuleException("That line is not on the list of what we give customers.", "DOC_BAD_LINE");
		}
		else
		{
			item = s.Given.Where(g => g.Item != null && g.Item.Kind == kind).Select(g => g.Item).FirstOrDefault();
		}
		string title = DocumentEngine.Clip(r.Title, 160) ?? item?.Name ?? DocumentEngine.KindLabel(kind);
		bool held = s.IsVirtualOffice && ((item?.IsHeld ?? false) || DocumentEngine.IsHeldKind(kind)) && s.HoldActive;
		string? release = DocumentEngine.Clip(r.ReleaseReason, 500);
		if (held && release != null && !engine.User.HasPermission("DOC.RELEASE"))
		{
			throw new ForbiddenException("Releasing a held document early needs a manager.");
		}
		// The file: a template draft, a document from our own register (the electricity bill, 10.2), or an upload.
		DocumentEngine.StoredFile? stored = null;
		CompanyDocument? reference = null;
		string folder = engine.CustomerFolder(s.User.UserId);
		if (!string.IsNullOrWhiteSpace(r.DraftToken))
		{
			string src = Path.Combine(engine.DraftFolder, $"{engine.User.UserId}_{r.DraftToken}.pdf");
			if (!long.TryParse(r.DraftToken, NumberStyles.None, Inv, out _) || !File.Exists(src))
			{
				throw new BusinessRuleException("That draft has gone. Start from the template again.", "DOC_DRAFT_GONE");
			}
			Directory.CreateDirectory(folder);
			string name = Guid.NewGuid().ToString("N") + ".pdf";
			File.Copy(src, Path.Combine(folder, name));
			byte[] b = await File.ReadAllBytesAsync(src, ct);
			stored = new DocumentEngine.StoredFile(name, SafeName(title + " - " + s.DisplayName + ".pdf"), "application/pdf", b.Length, DocumentEngine.PdfPages(b), null, 1, Path.Combine(folder, name));
		}
		else if (r.CompanyDocumentId.HasValue)
		{
			reference = await engine.Db.Set<CompanyDocument>().AsNoTracking().FirstOrDefaultAsync(c => c.CompanyDocumentId == r.CompanyDocumentId.Value && c.ArchivedUtc == null && c.CurrentVersionId != null, ct)
				?? throw new BusinessRuleException("That document is not in our own documents, or has no file yet.", "DOC_BAD_REFERENCE");
		}
		else
		{
			if (file == null)
			{
				throw new DocumentFileRejectedException("Choose a file first, start from a template, or pick the bill from our own documents.", 400, "DOC_NO_FILE");
			}
			stored = await engine.StoreAsync(file, folder, ct);
		}
		DocConfig cfg = await engine.ConfigAsync(ct);
		CustomerDocument doc = null!;
		long? returnLine = null;
		int releasedCount = 0;
		try
		{
			await engine.InTransactionAsync(async () =>
			{
			if (held && release != null)
			{
				releasedCount = await engine.ReleaseEarlyAsync(s, release, ct);
			}
			bool isHeld = held && release == null;
			doc = new CustomerDocument
			{
				CustomerId = s.User.UserId,
				RequiredItemId = item?.RequiredItemId,
				Direction = DocDirection.ToCustomer,
				State = isHeld ? DocState.Held : DocState.Sent,
				Kind = kind,
				Title = title,
				CustomerNote = DocumentEngine.Clip(r.Note, 300),
				ExpectsReturn = r.ExpectsReturn,
				CompanyDocumentId = reference?.CompanyDocumentId,
				SentBy = engine.User.UserId,
				SentUtc = isHeld ? null : engine.Now,
				ReleasedEarlyBy = held && release != null ? engine.User.UserId : null,
				ReleasedEarlyReason = held ? release : null,
				ReleasedEarlyUtc = held && release != null ? engine.Now : null,
				CreatedUtc = engine.Now
			};
			engine.Db.Set<CustomerDocument>().Add(doc);
			await engine.Db.SaveChangesAsync(ct);
			if (stored != null)
			{
				DocumentVersion v = new()
				{
					CustomerDocumentId = doc.CustomerDocumentId,
					FileName = stored.FileName,
					StoredName = stored.StoredName,
					ContentType = stored.ContentType,
					SizeBytes = stored.Size,
					PageCount = stored.Pages,
					ThumbStoredName = stored.Thumb,
					ScanState = stored.ScanState,
					UploadedByUserId = engine.User.UserId,
					UploadedByStaff = true,
					UploadedUtc = engine.Now
				};
				engine.Db.Set<DocumentVersion>().Add(v);
				await engine.Db.SaveChangesAsync(ct);
				doc.CurrentVersionId = v.VersionId;
			}
			// "We expect it signed and returned": one action creates both halves (7.3).
			if (r.ExpectsReturn)
			{
				DocLine? signed = s.Lines.FirstOrDefault(l => l.Counted && l.Item?.IssuedByUs == true && !(l.Doc?.AcceptedUtc.HasValue ?? false));
				CustomerDocument back;
				if (signed?.Doc != null)
				{
					back = await engine.Db.Set<CustomerDocument>().FirstAsync(d => d.CustomerDocumentId == signed.Doc.CustomerDocumentId, ct);
				}
				else
				{
					back = new CustomerDocument
					{
						CustomerId = s.User.UserId,
						RequiredItemId = signed?.Item?.RequiredItemId,
						Direction = DocDirection.FromCustomer,
						State = DocState.NotSent,
						Title = signed == null ? DocumentEngine.Clip(title + " - signed copy", 160) : null,
						CreatedUtc = engine.Now
					};
					engine.Db.Set<CustomerDocument>().Add(back);
				}
				back.ReturnForDocumentId = doc.CustomerDocumentId;
				back.UpdatedUtc = engine.Now;
				await engine.Db.SaveChangesAsync(ct);
				returnLine = back.CustomerDocumentId;
			}
			if (r.KeepCopy)
			{
				await KeepCopyAsync(r, title, s, stored, reference, ct);
			}
			engine.Event(s.User.UserId, doc.CustomerDocumentId, isHeld ? "held" : "sent", isHeld
				? $"{engine.MyLabel} prepared {title}. It is held back until their list is complete."
				: $"{engine.MyLabel} sent {title}" + (r.ExpectsReturn ? ", to be returned signed." : ".") + (held ? $" Released early: {release}" : ""));
			await engine.Db.SaveChangesAsync(ct);
			}, ct);
		}
		catch
		{
			if (stored != null) DocumentEngine.TryDelete(stored.FullPath);
			throw;
		}
		bool emailed = false;
		string? wa = null;
		if (doc.State == DocState.Sent && cfg.Bool("msg.sent.on"))
		{
			string msg = (doc.CustomerNote != null ? doc.CustomerNote + "\n\n" : "") + (r.ExpectsReturn
				? $"Regalis has sent you {title}. Please print it, sign it and upload the signed copy in your documents."
				: $"Regalis has sent you {title}. It is in your documents, where you can open and download it at any time.")
				+ (releasedCount > 0 ? "\n\nYour no-objection certificate, rent agreement and electricity bill are now in your documents." : "");
			(emailed, _) = await engine.TellCustomerAsync(s.User, "We have sent you a document", msg, doc.CustomerDocumentId, "/documents", r.TellByEmail, ct);
			if (r.TellByWhatsApp)
			{
				string portal = await engine.PortalBaseAsync(ct);
				wa = DocumentEngine.WhatsAppLink(s.User.MobileNumber, $"Hello {s.User.FullName}, Regalis has sent you {title}. Open it in your Regalis account: {portal}/documents");
			}
			await engine.Db.SaveChangesAsync(ct);
		}
		await engine.AfterChangeAsync(s.User.UserId, ct);
		string message = doc.State == DocState.Held
			? $"{title} is ready and held back. It is released automatically the moment their list is complete."
			: $"Sent. {(emailed ? "They were told by email and in the app." : "They were told in the app.")}" + (releasedCount > 0 ? $" {releasedCount} held document(s) were released early." : "")
			  + (r.TellByWhatsApp && wa == null ? " No usable mobile number for WhatsApp." : "");
		return new DocSendResultDto(doc.CustomerDocumentId, (byte)doc.State, message, wa, emailed, returnLine);
	}

	private async Task KeepCopyAsync(DocSendRequest r, string title, DocCustomerState s, DocumentEngine.StoredFile? stored, CompanyDocument? reference, CancellationToken ct)
	{
		if (stored == null || reference != null)
		{
			return;
		}
		CompanyDocCategory cat = await engine.Db.Set<CompanyDocCategory>().AsNoTracking().FirstOrDefaultAsync(c => c.CategoryId == (r.KeepCopyCategoryId ?? 0), ct)
			?? throw new BusinessRuleException("Pick the category to keep the copy under in our own documents.", "DOC_CATEGORY_REQUIRED");
		Directory.CreateDirectory(engine.CompanyFolder);
		string name = Guid.NewGuid().ToString("N") + Path.GetExtension(stored.StoredName);
		File.Copy(stored.FullPath, Path.Combine(engine.CompanyFolder, name));
		CompanyDocument c = new()
		{
			CategoryId = cat.CategoryId,
			Name = DocumentEngine.Clip($"{title} - {s.DisplayName}", 160)!,
			ResponsibleTeam = cat.DefaultTeam,
			CreatedUtc = engine.Now,
			CreatedBy = engine.User.UserId
		};
		engine.Db.Set<CompanyDocument>().Add(c);
		await engine.Db.SaveChangesAsync(ct);
		CompanyDocumentVersion v = new()
		{
			CompanyDocumentId = c.CompanyDocumentId,
			FileName = stored.FileName,
			StoredName = name,
			ContentType = stored.ContentType,
			SizeBytes = stored.Size,
			PageCount = stored.Pages,
			Note = "Copy of a document sent to a customer",
			UploadedBy = engine.User.UserId,
			UploadedUtc = engine.Now
		};
		engine.Db.Set<CompanyDocumentVersion>().Add(v);
		await engine.Db.SaveChangesAsync(ct);
		c.CurrentVersionId = v.CompanyVersionId;
		engine.Event(null, null, "created", $"{engine.MyLabel} kept a copy of {title} sent to {s.DisplayName}.", companyDocumentId: c.CompanyDocumentId);
	}

	public async Task<DocActionResultDto> ReleaseAsync(long customerId, DocReasonRequest request, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(customerId, ct);
		string? reason = DocumentEngine.Clip(request.Reason, 500);
		if (reason == null)
		{
			throw new BusinessRuleException($"Releasing the NOC before {s.DisplayName}'s documents are complete. Say why — it stays on their record with your name.", "DOC_REASON_REQUIRED");
		}
		if (!s.HoldActive)
		{
			throw new BusinessRuleException("Nothing is held for this customer.", "DOC_NOT_HELD");
		}
		int n = await engine.ReleaseEarlyAsync(s, reason, ct);
		DocConfig cfg = await engine.ConfigAsync(ct);
		if (n > 0 && cfg.Bool("msg.released.on"))
		{
			await engine.TellCustomerAsync(s.User, "Your no-objection certificate is ready",
				"Your no-objection certificate, rent agreement and electricity bill are now in your documents.", null, "/documents", true, ct);
		}
		await engine.Db.SaveChangesAsync(ct);
		return new DocActionResultDto(n == 0
			? "The hold is lifted. Nothing was prepared yet; what you send next goes straight to them."
			: $"Released {n} document(s). It is recorded against your name on their history.");
	}

	public async Task<DocActionResultDto> ResendAsync(long documentId, CancellationToken ct)
	{
		CustomerDocument doc = await engine.Db.Set<CustomerDocument>().FirstOrDefaultAsync(d => d.CustomerDocumentId == documentId && d.Direction == DocDirection.ToCustomer, ct)
			?? throw new NotFoundException("Document", documentId);
		if (doc.State != DocState.Sent)
		{
			throw new BusinessRuleException("Only a sent document can be sent again.", "DOC_NOT_SENT");
		}
		User customer = await engine.Db.Users.AsNoTracking().FirstAsync(u => u.UserId == doc.CustomerId, ct);
		string title = doc.Title ?? "a document";
		(bool emailed, _) = await engine.TellCustomerAsync(customer, "We have sent you a document", $"A reminder: {title} is in your documents.", doc.CustomerDocumentId, "/documents",
			!string.IsNullOrWhiteSpace(customer.Email), ct);
		engine.Event(doc.CustomerId, doc.CustomerDocumentId, "sent_again", $"{engine.MyLabel} sent {title} again.");
		await engine.Db.SaveChangesAsync(ct);
		string portal = await engine.PortalBaseAsync(ct);
		return new DocActionResultDto(emailed ? "Sent again by email and in the app." : "Sent again in the app.",
			DocumentEngine.WhatsAppLink(customer.MobileNumber, $"Hello {customer.FullName}, a reminder that {title} is in your Regalis account: {portal}/documents"));
	}

	public async Task<DocLinkDto> LinkAsync(long documentId, long? versionId, string? mode, CancellationToken ct)
	{
		CustomerDocument doc = await engine.Db.Set<CustomerDocument>().AsNoTracking().FirstOrDefaultAsync(d => d.CustomerDocumentId == documentId, ct)
			?? throw new NotFoundException("Document", documentId);
		return await writer.LinkForAsync(doc, versionId, mode, false, ct);
	}

	// ---- the lists (9, 10) --------------------------------------------------------------------------------

	public async Task<List<DocListItemDto>> ListsAsync(CancellationToken ct)
	{
		return (await engine.Db.Set<DocRequiredItem>().AsNoTracking().OrderBy(i => i.MembershipType).ThenBy(i => i.Side).ThenBy(i => i.SortOrder).ThenBy(i => i.RequiredItemId).ToListAsync(ct))
			.Select(ToDto).ToList();
	}

	private static DocListItemDto ToDto(DocRequiredItem i) => new(i.RequiredItemId, (byte)i.MembershipType, (byte)i.Side, i.Name, i.HelpText, i.AppliesWhen, i.IsSensitive,
		i.IssuedByUs, i.IsDeclaration, (byte?)i.Kind, i.PurposeText, i.IsHeld, i.SortOrder, i.IsActive, i.CreatedUtc);

	public async Task<DocListItemDto> SaveListItemAsync(int? id, DocListItemRequest r, CancellationToken ct)
	{
		string? name = DocumentEngine.Clip(r.Name, 160);
		if (name == null) throw new BusinessRuleException("Give the line a name.", "DOC_NAME_REQUIRED");
		if (r.MembershipType < 1 || r.MembershipType > 4) throw new BusinessRuleException("Pick the membership type.", "DOC_TYPE_REQUIRED");
		if (r.Side < 1 || r.Side > 2) throw new BusinessRuleException("Pick which list it is on.", "DOC_SIDE_REQUIRED");
		if (r.Side == 2 && (r.Kind is null or < 1 or > 8)) throw new BusinessRuleException("Pick what kind of document we give.", "DOC_KIND_REQUIRED");
		DocRequiredItem item;
		if (id.HasValue)
		{
			item = await engine.Db.Set<DocRequiredItem>().FirstOrDefaultAsync(i => i.RequiredItemId == id.Value, ct) ?? throw new NotFoundException("List line", id.Value);
		}
		else
		{
			// A new line applies to new customers at once and to existing ones only as a note (9.5).
			item = new DocRequiredItem { CreatedUtc = engine.Now };
			engine.Db.Set<DocRequiredItem>().Add(item);
		}
		item.MembershipType = (DocMembershipType)r.MembershipType;
		item.Side = (DocListSide)r.Side;
		item.Name = name;
		item.HelpText = DocumentEngine.Clip(r.HelpText, 400);
		item.AppliesWhen = DocumentEngine.Clip(r.AppliesWhen, 120);
		item.IsSensitive = r.Side == 1 && r.IsSensitive;
		item.IssuedByUs = r.Side == 1 && r.IssuedByUs;
		item.IsDeclaration = r.Side == 1 && r.IsDeclaration;
		item.Kind = r.Side == 2 ? (DocKind)r.Kind!.Value : null;
		item.PurposeText = r.Side == 2 ? DocumentEngine.Clip(r.PurposeText, 120) : null;
		// Only a virtual office's NOC, rent agreement and electricity bill are ever held (11.2: do not extend the hold).
		item.IsHeld = r.Side == 2 && r.MembershipType == 4 && r.IsHeld && DocumentEngine.IsHeldKind((DocKind)r.Kind!.Value);
		item.SortOrder = r.SortOrder;
		item.IsActive = r.IsActive;
		item.UpdatedUtc = engine.Now;
		item.UpdatedBy = engine.User.UserId;
		await engine.Db.SaveChangesAsync(ct);
		engine.ForgetItems();
		return ToDto(item);
	}

	// ---- settings (15) -------------------------------------------------------------------------------------

	private async Task<List<DocCategoryDto>> CategoriesAsync(CancellationToken ct)
	{
		var counts = await engine.Db.Set<CompanyDocument>().AsNoTracking().Where(c => c.ArchivedUtc == null).GroupBy(c => c.CategoryId)
			.Select(g => new { g.Key, N = g.Count() }).ToListAsync(ct);
		return (await engine.Db.Set<CompanyDocCategory>().AsNoTracking().OrderBy(c => c.SortOrder).ThenBy(c => c.CategoryId).ToListAsync(ct))
			.Select(c => new DocCategoryDto(c.CategoryId, c.Name, c.Visibility, c.ReminderOffsets, c.WeeklyAfter, c.NeverExpires, c.DefaultTeam, c.SortOrder,
				counts.FirstOrDefault(x => x.Key == c.CategoryId)?.N ?? 0)).ToList();
	}

	private static readonly (string Code, string Allows)[] Perms =
	{
		("DOC.VIEW", "See customers and open ordinary documents"),
		("DOC.CHECK", "Accept and send back"),
		("DOC.SENSITIVE", "Open Aadhaar, PAN, passports, photographs"),
		("DOC.SEND", "Send a document to a customer"),
		("DOC.RELEASE", "Release a held virtual office document early"),
		("DOC.OWN", "Our own documents tab"),
		("DOC.SETTINGS", "Required lists, reminders, file rules")
	};

	public async Task<DocSettingsDto> SettingsAsync(CancellationToken ct)
	{
		engine.ForgetConfig();
		DocConfig cfg = await engine.ConfigAsync(ct);
		List<DocSettingDto> settings = cfg.Values.Where(kv => !kv.Key.StartsWith("chip.", StringComparison.Ordinal)).OrderBy(kv => kv.Key)
			.Select(kv => new DocSettingDto(kv.Key, kv.Value)).ToList();
		List<DocTemplateDto> templates = (await engine.Db.Set<DocTemplate>().AsNoTracking().OrderBy(t => t.TemplateId).ToListAsync(ct))
			.Select(t => new DocTemplateDto(t.TemplateId, (byte)t.Kind, t.Name, t.Title, t.Body, t.IsActive)).ToList();
		var grants = await (from rp in engine.Db.RolePermissions.AsNoTracking()
							join p in engine.Db.Permissions.AsNoTracking() on rp.PermissionId equals p.PermissionId
							join r in engine.Db.Roles.AsNoTracking() on rp.RoleId equals r.RoleId
							where p.PermissionCode.StartsWith("DOC.")
							select new { p.PermissionCode, r.RoleName }).ToListAsync(ct);
		List<DocPermissionDto> perms = Perms.Select(p => new DocPermissionDto(p.Code, p.Allows, grants.Where(g => g.PermissionCode == p.Code).Select(g => g.RoleName).Distinct().OrderBy(n => n).ToList())).ToList();
		List<string> teams = cfg.Values.Keys.Where(k => k.StartsWith("team.", StringComparison.Ordinal)).Select(k => k.Substring(5)).OrderBy(k => k).ToList();
		return new DocSettingsDto(settings, cfg.Chips(), templates, await CategoriesAsync(ct), perms, teams);
	}

	public async Task<DocSettingsDto> SaveSettingsAsync(DocSettingsRequest request, CancellationToken ct)
	{
		foreach (DocSettingDto s in request.Settings ?? new List<DocSettingDto>())
		{
			string key = (s.Key ?? "").Trim();
			bool team = key.StartsWith("team.", StringComparison.Ordinal) && key.Length is > 5 and <= 60;
			if (!team && !DocConfig.Defaults.ContainsKey(key))
			{
				throw new BusinessRuleException($"Unknown setting {key}.", "DOC_SETTING");
			}
			string value = (s.Value ?? "").Trim();
			if (DocConfig.Defaults.TryGetValue(key, out string def) && int.TryParse(def, out _) && !int.TryParse(value, out _))
			{
				throw new BusinessRuleException($"{key} must be a whole number.", "DOC_SETTING");
			}
			if (key.StartsWith("chip.", StringComparison.Ordinal) && (value.IndexOf('|') <= 0 || value.Length < 5))
			{
				throw new BusinessRuleException("A chip is a label and the sentence it fills in.", "DOC_SETTING");
			}
			if (value.Length > 1000) value = value.Substring(0, 1000);
			DocumentSetting? row = await engine.Db.Set<DocumentSetting>().FirstOrDefaultAsync(x => x.SettingKey == key, ct);
			if (row == null)
			{
				row = new DocumentSetting { SettingKey = key };
				engine.Db.Set<DocumentSetting>().Add(row);
			}
			row.SettingValue = value;
			row.UpdatedBy = engine.User.UserId;
			row.UpdatedUtc = engine.Now;
		}
		await engine.Db.SaveChangesAsync(ct);
		engine.ForgetConfig();
		return await SettingsAsync(ct);
	}

	public async Task<DocTemplateDto> SaveTemplateAsync(int? id, byte kind, DocTemplateRequest r, CancellationToken ct)
	{
		string? name = DocumentEngine.Clip(r.Name, 120);
		string? title = DocumentEngine.Clip(r.Title, 160);
		string? body = string.IsNullOrWhiteSpace(r.Body) ? null : r.Body.Trim();
		if (name == null || title == null || body == null) throw new BusinessRuleException("A template needs a name, a title and its text.", "DOC_TEMPLATE");
		DocTemplate t;
		if (id.HasValue)
		{
			t = await engine.Db.Set<DocTemplate>().FirstOrDefaultAsync(x => x.TemplateId == id.Value, ct) ?? throw new NotFoundException("Template", id.Value);
		}
		else
		{
			if (kind < 1 || kind > 8) throw new BusinessRuleException("Pick what kind of document the template makes.", "DOC_KIND_REQUIRED");
			t = new DocTemplate { Kind = (DocKind)kind };
			engine.Db.Set<DocTemplate>().Add(t);
		}
		t.Name = name;
		t.Title = title;
		t.Body = body.Length > 20000 ? body.Substring(0, 20000) : body;
		t.IsActive = r.IsActive;
		t.UpdatedUtc = engine.Now;
		t.UpdatedBy = engine.User.UserId;
		await engine.Db.SaveChangesAsync(ct);
		return new DocTemplateDto(t.TemplateId, (byte)t.Kind, t.Name, t.Title, t.Body, t.IsActive);
	}

	public async Task<DocCategoryDto> SaveCategoryAsync(int? id, DocCategoryRequest r, CancellationToken ct)
	{
		string? name = DocumentEngine.Clip(r.Name, 80);
		if (name == null) throw new BusinessRuleException("Give the category a name.", "DOC_NAME_REQUIRED");
		if (r.Visibility < 1 || r.Visibility > 3) throw new BusinessRuleException("Pick who can see it.", "DOC_VISIBILITY");
		string? offsets = NormaliseOffsets(r.ReminderOffsets);
		CompanyDocCategory c;
		if (id.HasValue)
		{
			c = await engine.Db.Set<CompanyDocCategory>().FirstOrDefaultAsync(x => x.CategoryId == id.Value, ct) ?? throw new NotFoundException("Category", id.Value);
		}
		else
		{
			c = new CompanyDocCategory { CreatedUtc = engine.Now };
			engine.Db.Set<CompanyDocCategory>().Add(c);
		}
		c.Name = name;
		c.Visibility = r.Visibility;
		c.ReminderOffsets = offsets;
		c.WeeklyAfter = r.WeeklyAfter;
		c.NeverExpires = r.NeverExpires;
		c.DefaultTeam = DocumentEngine.Clip(r.DefaultTeam, 60);
		c.SortOrder = r.SortOrder;
		await engine.Db.SaveChangesAsync(ct);
		return (await CategoriesAsync(ct)).First(x => x.CategoryId == c.CategoryId);
	}

	public static string? NormaliseOffsets(string? raw)
	{
		if (string.IsNullOrWhiteSpace(raw)) return null;
		List<int> list = new();
		foreach (string p in raw.Split(new[] { ',', ' ', '·', ';' }, StringSplitOptions.RemoveEmptyEntries))
		{
			if (!int.TryParse(p.Trim(), out int n) || n < 1 || n > 730)
			{
				throw new BusinessRuleException("Reminders are days before expiry, like 90, 60, 30, 7.", "DOC_OFFSETS");
			}
			list.Add(n);
		}
		return list.Count == 0 ? null : string.Join(",", list.Distinct().OrderByDescending(n => n));
	}
}
