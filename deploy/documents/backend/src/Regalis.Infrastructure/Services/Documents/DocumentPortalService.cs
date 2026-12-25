using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Documents;
using Regalis.Domain.Entities.Documents;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>
/// Customer portal (sections 3, 4, 17.1). No method takes a customer id: every row is the signed-in customer's own
/// (14.2). Another customer's document id answers 404, the same as one that does not exist.
/// </summary>
public class DocumentPortalService(DocumentEngine engine, DocumentWriter writer) : IDocumentPortalService
{
	private long Me
	{
		get
		{
			if (!engine.User.IsAuthenticated || engine.User.UserType != UserType.Customer)
			{
				throw new ForbiddenException("Documents in the customer portal are for customers.");
			}
			return engine.User.UserId;
		}
	}

	public async Task<PortalDocumentsDto> OverviewAsync(CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(Me, ct);
		Dictionary<long, string> names = await engine.NamesAsync(DocumentEngine.NameIds(s), ct);
		Dictionary<long, Domain.Entities.Documents.CompanyDocumentVersion> co = await engine.CompanyCurrentAsync(s.Docs, ct);
		List<DocLineDto> needed = s.Lines.Where(l => l.Counted)
			.OrderBy(DocumentEngine.Rank).ThenBy(l => l.Item?.SortOrder ?? 999).ThenBy(l => l.Key)
			.Select(l => engine.LineDto(s, l, names, false)).ToList();
		// What we have sent you: sent documents, and held rows of a virtual office (the hold is never a mystery, 11.1).
		List<DocSentDto> sent = s.Given
			.Where(g => g.Doc != null ? (g.Doc.State == DocState.Sent || g.Doc.State == DocState.Held) : ((g.Item?.IsHeld ?? false) && s.HoldActive))
			.Select(g => engine.GivenDto(s, g, names, co))
			.OrderBy(d => d.State == (byte)DocState.Held ? 0 : 1).ThenByDescending(d => d.SentUtc).ToList();
		return new PortalDocumentsDto(s.User.FullName, s.User.CompanyName,
			s.Memberships.Select(m => new DocMembershipDto((byte)m.Type, DocumentEngine.TypeLabel(m.Type), m.Label, m.SinceUtc)).ToList(),
			s.Lines.Any(l => l.Counted) || s.Given.Count > 0, s.IsVirtualOffice, s.HoldActive, s.Lines.Count(l => l.Counted && !l.Done),
			s.DoneCount, s.Total, s.Complete, s.Lines.Where(l => l.OnCustomer).Select(l => l.Name).ToList(), s.Outstanding,
			s.Pref?.RemindersOff ?? false, needed, sent);
	}

	public async Task<int> BadgeAsync(CancellationToken ct)
	{
		if (!engine.User.IsAuthenticated || engine.User.UserType != UserType.Customer)
		{
			return 0;
		}
		DocCustomerState s = await engine.StateAsync(engine.User.UserId, ct);
		return s.Outstanding;
	}

	public async Task<DocDetailDto> DetailAsync(string key, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(Me, ct);
		return await writer.DetailAsync(s, key, false, ct);
	}

	public async Task<DocLineDto> UploadAsync(string key, DocFileUpload file, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(Me, ct);
		DocLine line = engine.FindLine(s, key);
		if (!line.Counted)
		{
			throw new NotFoundException("Document", key);
		}
		return await writer.UploadAsync(s, line, file, false, ct);
	}

	public async Task<DocLineDto> DeclareAsync(string key, DocDeclarationRequest request, CancellationToken ct)
	{
		DocCustomerState s = await engine.StateAsync(Me, ct);
		DocLine line = engine.FindLine(s, key);
		if (!line.Counted || line.Item?.IsDeclaration != true)
		{
			throw new NotFoundException("Document", key);
		}
		return await writer.DeclareAsync(s, line, request.Text, ct);
	}

	public async Task<DocLinkDto> LinkAsync(long documentId, long? versionId, string? mode, CancellationToken ct)
	{
		long me = Me;
		CustomerDocument doc = await engine.Db.Set<CustomerDocument>().AsNoTracking()
			.FirstOrDefaultAsync(d => d.CustomerDocumentId == documentId && d.CustomerId == me, ct) ?? throw new NotFoundException("Document", documentId);
		if (doc.Direction == DocDirection.ToCustomer && doc.State != DocState.Sent)
		{
			// A held document is not theirs to open until it is released (11).
			throw new NotFoundException("Document", documentId);
		}
		return await writer.LinkForAsync(doc, versionId, mode, true, ct);
	}

	public async Task<DocZipContent> ZipAsync(CancellationToken ct)
	{
		long me = Me;
		DocCustomerState s = await engine.StateAsync(me, ct);
		Dictionary<long, Domain.Entities.Documents.CompanyDocumentVersion> co = await engine.CompanyCurrentAsync(s.Docs, ct);
		using MemoryStream ms = new();
		HashSet<string> used = new(StringComparer.OrdinalIgnoreCase);
		string Unique(string folder, string name)
		{
			string clean = Regex.Replace(name, @"[\\/:*?""<>|]+", "-").Trim();
			string path = folder + "/" + clean;
			int i = 2;
			while (!used.Add(path))
			{
				path = folder + "/" + Path.GetFileNameWithoutExtension(clean) + $" ({i++})" + Path.GetExtension(clean);
			}
			return path;
		}
		using (ZipArchive zip = new(ms, ZipArchiveMode.Create, true))
		{
			foreach (DocLine l in s.Lines.Where(l => l.Doc != null && l.Counted))
			{
				long? vid = l.Doc!.CurrentVersionId ?? l.Doc.AcceptedVersionId;
				if (vid == null || !s.Versions.TryGetValue(vid.Value, out DocumentVersion v) || v.DestroyedUtc != null)
				{
					continue;
				}
				string path = Path.Combine(engine.CustomerFolder(me), v.StoredName);
				if (!File.Exists(path)) continue;
				zip.CreateEntryFromFile(path, Unique("What we need from you", l.Name + " - " + v.FileName));
				engine.Access(l.Doc.CustomerDocumentId, v.VersionId, null, null, me, true, DocAccessAction.InZip);
			}
			foreach (DocGiven g in s.Given.Where(g => g.Doc != null && g.Doc.State == DocState.Sent))
			{
				CustomerDocument d = g.Doc!;
				if (d.CurrentVersionId.HasValue && s.Versions.TryGetValue(d.CurrentVersionId.Value, out DocumentVersion v))
				{
					string path = Path.Combine(engine.CustomerFolder(me), v.StoredName);
					if (!File.Exists(path)) continue;
					zip.CreateEntryFromFile(path, Unique("What we have sent you", g.Name + " - " + v.FileName));
					engine.Access(d.CustomerDocumentId, v.VersionId, null, null, me, true, DocAccessAction.InZip);
				}
				else if (d.CompanyDocumentId.HasValue && co.TryGetValue(d.CompanyDocumentId.Value, out var cv))
				{
					string path = Path.Combine(engine.CompanyFolder, cv.StoredName);
					if (!File.Exists(path)) continue;
					zip.CreateEntryFromFile(path, Unique("What we have sent you", g.Name + " - " + cv.FileName));
					engine.Access(d.CustomerDocumentId, null, d.CompanyDocumentId, cv.CompanyVersionId, me, true, DocAccessAction.InZip);
				}
			}
		}
		await engine.Db.SaveChangesAsync(ct);
		return new DocZipContent(ms.ToArray(), $"regalis-documents-{engine.TodayIst:yyyy-MM-dd}.zip");
	}

	public async Task SetRemindersAsync(DocRemindersRequest request, CancellationToken ct)
	{
		long me = Me;
		DocCustomerPref p = await engine.PrefAsync(me, ct);
		p.RemindersOff = request.Off;
		p.UpdatedUtc = engine.Now;
		engine.Event(me, null, "reminders", request.Off ? "Switched their weekly reminders off." : "Switched their weekly reminders on.", byCustomer: true);
		await engine.Db.SaveChangesAsync(ct);
	}
}
