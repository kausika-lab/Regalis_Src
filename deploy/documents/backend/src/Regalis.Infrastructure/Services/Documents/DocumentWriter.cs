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
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>Uploads, declarations, the one-document view and minting links: shared by the customer's own screen and the
/// desk's "Upload for them" (6.4), so both follow the same rules.</summary>
public class DocumentWriter(DocumentEngine engine)
{
	public async Task<DocLineDto> UploadAsync(DocCustomerState s, DocLine line, DocFileUpload file, bool staff, CancellationToken ct)
	{
		if (line.Item?.IsDeclaration == true)
		{
			throw new BusinessRuleException("This line is a short declaration, not an upload. Fill in the form on the line.", "DOC_DECLARATION");
		}
		if (line.State == DocState.NotApplicable)
		{
			throw new BusinessRuleException("This line does not apply, so nothing is needed for it.", "DOC_NOT_APPLICABLE");
		}
		long customerId = s.User.UserId;
		DocumentEngine.StoredFile stored = await engine.StoreAsync(file, engine.CustomerFolder(customerId), ct);
		try
		{
			await engine.InTransactionAsync(async () =>
			{
			CustomerDocument doc;
			if (line.Doc != null)
			{
				doc = await engine.Db.Set<CustomerDocument>().FirstAsync(d => d.CustomerDocumentId == line.Doc.CustomerDocumentId, ct);
			}
			else
			{
				doc = new CustomerDocument
				{
					CustomerId = customerId,
					RequiredItemId = line.Item?.RequiredItemId,
					Direction = DocDirection.FromCustomer,
					State = DocState.NotSent,
					CreatedUtc = engine.Now
				};
				engine.Db.Set<CustomerDocument>().Add(doc);
				await engine.Db.SaveChangesAsync(ct);
			}
			// Only one version per document is not superseded (16.4): the new one, set in the same transaction.
			List<DocumentVersion> older = await engine.Db.Set<DocumentVersion>().Where(v => v.CustomerDocumentId == doc.CustomerDocumentId && !v.IsSuperseded).ToListAsync(ct);
			foreach (DocumentVersion o in older)
			{
				o.IsSuperseded = true;
			}
			DocumentVersion ver = new()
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
				UploadedByStaff = staff,
				UploadedUtc = engine.Now
			};
			engine.Db.Set<DocumentVersion>().Add(ver);
			await engine.Db.SaveChangesAsync(ct);
			bool replacing = doc.AcceptedUtc.HasValue;
			doc.CurrentVersionId = ver.VersionId;
			doc.State = DocState.BeingChecked;
			doc.RejectionReason = null;
			doc.UpdatedUtc = engine.Now;
			string what = replacing ? "replaced an accepted copy of" : "uploaded";
			engine.Event(customerId, doc.CustomerDocumentId, staff ? "uploaded_for" : "uploaded",
				staff ? $"{engine.MyLabel} uploaded {line.Name} on the customer's behalf ({stored.FileName})."
					  : $"They {what} {line.Name} ({stored.FileName}).", byCustomer: !staff);
			await engine.Db.SaveChangesAsync(ct);
			}, ct);
		}
		catch
		{
			DocumentEngine.TryDelete(stored.FullPath);
			if (stored.Thumb != null) DocumentEngine.TryDelete(Path.Combine(engine.CustomerFolder(customerId), stored.Thumb));
			throw;
		}
		await engine.AfterChangeAsync(customerId, ct);
		return await LineAfterAsync(customerId, line, staff, ct);
	}

	public async Task<DocLineDto> DeclareAsync(DocCustomerState s, DocLine line, string? text, CancellationToken ct)
	{
		string? t = DocumentEngine.Clip(text, 1000);
		if (t == null || t.Length < 3)
		{
			throw new BusinessRuleException("Say in a line what the address will be used for.", "DOC_DECLARATION_EMPTY");
		}
		CustomerDocument doc;
		if (line.Doc != null)
		{
			doc = await engine.Db.Set<CustomerDocument>().FirstAsync(d => d.CustomerDocumentId == line.Doc.CustomerDocumentId, ct);
		}
		else
		{
			doc = new CustomerDocument
			{
				CustomerId = s.User.UserId,
				RequiredItemId = line.Item?.RequiredItemId,
				Direction = DocDirection.FromCustomer,
				State = DocState.NotSent,
				CreatedUtc = engine.Now
			};
			engine.Db.Set<CustomerDocument>().Add(doc);
		}
		doc.DeclarationText = t;
		doc.State = DocState.BeingChecked;
		doc.RejectionReason = null;
		doc.UpdatedUtc = engine.Now;
		await engine.Db.SaveChangesAsync(ct);
		engine.Event(s.User.UserId, doc.CustomerDocumentId, "uploaded", $"They filled in {line.Name}: \"{t}\"", byCustomer: true);
		await engine.Db.SaveChangesAsync(ct);
		return await LineAfterAsync(s.User.UserId, line, false, ct);
	}

	private async Task<DocLineDto> LineAfterAsync(long customerId, DocLine line, bool staff, CancellationToken ct)
	{
		engine.ForgetItems();
		DocCustomerState s2 = await engine.StateAsync(customerId, ct);
		DocLine l2 = s2.Lines.FirstOrDefault(l => l.Item != null && line.Item != null && DocumentEngine.Norm(l.Item.Name) == DocumentEngine.Norm(line.Item.Name))
			?? s2.Lines.First(l => l.Doc != null && line.Doc != null && l.Doc.CustomerDocumentId == line.Doc.CustomerDocumentId);
		Dictionary<long, string> names = await engine.NamesAsync(DocumentEngine.NameIds(s2), ct);
		return engine.LineDto(s2, l2, names, staff);
	}

	public async Task<DocDetailDto> DetailAsync(DocCustomerState s, string key, bool staff, CancellationToken ct)
	{
		Dictionary<long, string> names = await engine.NamesAsync(DocumentEngine.NameIds(s), ct);
		DocLine? line = s.Lines.FirstOrDefault(l => l.Key == key) ?? s.Lines.FirstOrDefault(l => l.Doc != null && "d" + l.Doc.CustomerDocumentId == key);
		DocGiven? given = line == null ? s.Given.FirstOrDefault(g => g.Key == key || (g.Doc != null && "d" + g.Doc.CustomerDocumentId == key)) : null;
		if (line == null && given == null)
		{
			throw new NotFoundException("Document", key);
		}
		if (!staff && line != null && !line.Counted)
		{
			throw new NotFoundException("Document", key);
		}
		if (!staff && given != null && (given.Doc == null || given.Doc.State != DocState.Sent) && !((given.Item?.IsHeld ?? false) || given.Doc?.State == DocState.Held))
		{
			throw new NotFoundException("Document", key);
		}
		CustomerDocument? doc = line?.Doc ?? given?.Doc;
		List<DocVersionDto> versions = new();
		if (doc != null)
		{
			bool canOpen = !staff || line == null || !line.Sensitive || engine.User.HasPermission("DOC.SENSITIVE");
			versions = s.Versions.Values.Where(v => v.CustomerDocumentId == doc.CustomerDocumentId).OrderByDescending(v => v.UploadedUtc)
				.Select(v => new DocVersionDto(v.VersionId, v.FileName, v.ContentType, v.SizeBytes, v.PageCount, v.ThumbStoredName != null && canOpen, v.UploadedUtc,
					v.UploadedByStaff, staff ? DocumentEngine.Short(names.GetValueOrDefault(v.UploadedByUserId)) : (v.UploadedByStaff ? "Regalis, on your behalf" : "You"),
					v.VersionId == doc.CurrentVersionId, v.VersionId == doc.AcceptedVersionId, v.DestroyedUtc != null,
					v.ScanState == 1 ? "Virus-checked" : "Not virus-checked (no scanner on the server)")).ToList();
		}
		Dictionary<long, CompanyDocumentVersion> co = await engine.CompanyCurrentAsync(s.Docs, ct);
		return new DocDetailDto(line != null ? engine.LineDto(s, line, names, staff) : null, given != null ? engine.GivenDto(s, given, names, co) : null, versions);
	}

	/// <summary>A signed link for one file, after the permission check (15). Recorded.</summary>
	public async Task<DocLinkDto> LinkForAsync(CustomerDocument doc, long? versionId, string? mode, bool isCustomer, CancellationToken ct)
	{
		string m = mode is "download" or "thumb" ? mode : "view";
		if (!isCustomer && doc.Direction == DocDirection.FromCustomer && doc.RequiredItemId.HasValue)
		{
			bool sensitive = await engine.Db.Set<DocRequiredItem>().AsNoTracking().Where(i => i.RequiredItemId == doc.RequiredItemId.Value).Select(i => i.IsSensitive).FirstOrDefaultAsync(ct);
			if (sensitive && !engine.User.HasPermission("DOC.SENSITIVE"))
			{
				throw new ForbiddenException("Only managers and the owner can open Aadhaar, PAN, passports and photographs.");
			}
		}
		if (doc.CompanyDocumentId.HasValue && !doc.CurrentVersionId.HasValue)
		{
			if (m == "thumb") throw new NotFoundException("Preview", doc.CustomerDocumentId);
			engine.Access(doc.CustomerDocumentId, null, doc.CompanyDocumentId, null, engine.User.UserId, isCustomer, DocAccessAction.LinkMinted);
			await engine.Db.SaveChangesAsync(ct);
			return await engine.MintAsync("r", doc.CustomerDocumentId, m, ct);
		}
		long vid = versionId ?? doc.CurrentVersionId ?? doc.AcceptedVersionId ?? throw new NotFoundException("Document file", doc.CustomerDocumentId);
		DocumentVersion v = await engine.Db.Set<DocumentVersion>().AsNoTracking().FirstOrDefaultAsync(x => x.VersionId == vid && x.CustomerDocumentId == doc.CustomerDocumentId, ct)
			?? throw new NotFoundException("Document file", vid);
		if (v.DestroyedUtc != null)
		{
			throw new BusinessRuleException("This file was destroyed under the retention rule; the record of it stays.", "DOC_DESTROYED");
		}
		if (m == "thumb" && v.ThumbStoredName == null)
		{
			throw new NotFoundException("Preview", vid);
		}
		engine.Access(doc.CustomerDocumentId, v.VersionId, null, null, engine.User.UserId, isCustomer, DocAccessAction.LinkMinted);
		await engine.Db.SaveChangesAsync(ct);
		return await engine.MintAsync("c", v.VersionId, m, ct);
	}
}
