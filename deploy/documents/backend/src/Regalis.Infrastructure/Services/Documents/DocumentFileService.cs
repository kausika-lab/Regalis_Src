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

/// <summary>A link that has expired, or was never valid: the page says "That link has expired. Open the document again."</summary>
public class DocumentLinkExpiredException() : BusinessRuleException("That link has expired. Open the document again.", "DOC_LINK_EXPIRED");

/// <summary>
/// The signed link, used (15): minted after the permission check, and checked again here - the signature, the ten
/// minutes, and that the person it was minted for may still open this file. Recorded in the access log.
/// </summary>
public class DocumentFileService(DocumentEngine engine) : IDocumentFileService
{
	public async Task<DocFileContent> OpenAsync(string token, CancellationToken ct)
	{
		DocumentEngine.LinkClaims c = engine.Verify(token) ?? throw new DocumentLinkExpiredException();
		if (c.ExpiresUtc < engine.Now)
		{
			throw new DocumentLinkExpiredException();
		}
		User who = await engine.Db.Users.AsNoTracking().FirstOrDefaultAsync(u => u.UserId == c.UserId, ct) ?? throw new DocumentLinkExpiredException();
		if (who.Status != UserStatus.Active || who.IsDeleted || (who.UserType == UserType.Customer) != c.Customer)
		{
			throw new DocumentLinkExpiredException();
		}
		HashSet<string> perms = c.Customer ? new HashSet<string>() : await engine.PermissionsOfAsync(c.UserId, ct);
		bool inline = c.Mode != "download";
		DocAccessAction action = c.Mode == "download" ? DocAccessAction.Downloaded : DocAccessAction.Viewed;
		switch (c.Kind)
		{
			case "c":
			{
				DocumentVersion v = await engine.Db.Set<DocumentVersion>().AsNoTracking().FirstOrDefaultAsync(x => x.VersionId == c.Id, ct) ?? throw new DocumentLinkExpiredException();
				CustomerDocument d = await engine.Db.Set<CustomerDocument>().FirstOrDefaultAsync(x => x.CustomerDocumentId == v.CustomerDocumentId, ct) ?? throw new DocumentLinkExpiredException();
				await CheckCustomerDocAsync(c, d, perms, ct);
				if (v.DestroyedUtc != null) throw new DocumentLinkExpiredException();
				string folder = engine.CustomerFolder(d.CustomerId);
				string path = Path.Combine(folder, c.Mode == "thumb" ? v.ThumbStoredName ?? "" : v.StoredName);
				if (!File.Exists(path)) throw new NotFoundException("Document file", v.VersionId);
				if (c.Mode != "thumb")
				{
					engine.Access(d.CustomerDocumentId, v.VersionId, null, null, c.UserId, c.Customer, action);
					await OpenedAsync(c, d, who, ct);
					await engine.Db.SaveChangesAsync(ct);
				}
				return new DocFileContent(path, c.Mode == "thumb" ? "image/jpeg" : v.ContentType, v.FileName, inline);
			}
			case "r":
			{
				// A copy referenced from our own documents (the electricity bill, 10.2): always the current version.
				CustomerDocument d = await engine.Db.Set<CustomerDocument>().FirstOrDefaultAsync(x => x.CustomerDocumentId == c.Id, ct) ?? throw new DocumentLinkExpiredException();
				await CheckCustomerDocAsync(c, d, perms, ct);
				var cv = await (from co in engine.Db.Set<CompanyDocument>().AsNoTracking()
								join v in engine.Db.Set<CompanyDocumentVersion>().AsNoTracking() on co.CurrentVersionId equals v.CompanyVersionId
								where co.CompanyDocumentId == d.CompanyDocumentId
								select v).FirstOrDefaultAsync(ct) ?? throw new NotFoundException("Document file", c.Id);
				string path = Path.Combine(engine.CompanyFolder, cv.StoredName);
				if (!File.Exists(path)) throw new NotFoundException("Document file", c.Id);
				engine.Access(d.CustomerDocumentId, null, cv.CompanyDocumentId, cv.CompanyVersionId, c.UserId, c.Customer, action);
				await OpenedAsync(c, d, who, ct);
				await engine.Db.SaveChangesAsync(ct);
				return new DocFileContent(path, cv.ContentType, cv.FileName, inline);
			}
			case "o":
			{
				if (c.Customer || !perms.Contains("DOC.OWN")) throw new DocumentLinkExpiredException();
				var row = await (from v in engine.Db.Set<CompanyDocumentVersion>().AsNoTracking()
								 join co in engine.Db.Set<CompanyDocument>().AsNoTracking() on v.CompanyDocumentId equals co.CompanyDocumentId
								 join cat in engine.Db.Set<CompanyDocCategory>().AsNoTracking() on co.CategoryId equals cat.CategoryId
								 where v.CompanyVersionId == c.Id
								 select new { v, Vis = co.Visibility ?? cat.Visibility }).FirstOrDefaultAsync(ct) ?? throw new DocumentLinkExpiredException();
				if (row.Vis >= 3 && !perms.Contains("DOC.SETTINGS")) throw new DocumentLinkExpiredException();
				string path = Path.Combine(engine.CompanyFolder, row.v.StoredName);
				if (!File.Exists(path)) throw new NotFoundException("Document file", c.Id);
				engine.Access(null, null, row.v.CompanyDocumentId, row.v.CompanyVersionId, c.UserId, false, action);
				await engine.Db.SaveChangesAsync(ct);
				return new DocFileContent(path, row.v.ContentType, row.v.FileName, inline);
			}
			case "d":
			{
				if (c.Customer || !perms.Contains("DOC.SEND")) throw new DocumentLinkExpiredException();
				string path = Path.Combine(engine.DraftFolder, $"{c.UserId}_{c.Id}.pdf");
				if (!File.Exists(path)) throw new NotFoundException("Draft", c.Id);
				return new DocFileContent(path, "application/pdf", "draft.pdf", true);
			}
			default:
				throw new DocumentLinkExpiredException();
		}
	}

	private async Task CheckCustomerDocAsync(DocumentEngine.LinkClaims c, CustomerDocument d, HashSet<string> perms, CancellationToken ct)
	{
		if (c.Customer)
		{
			// Their own documents only; a held document is not theirs until it is released (11).
			if (d.CustomerId != c.UserId || (d.Direction == DocDirection.ToCustomer && d.State != DocState.Sent))
			{
				throw new DocumentLinkExpiredException();
			}
			return;
		}
		if (!perms.Contains("DOC.VIEW")) throw new DocumentLinkExpiredException();
		if (d.Direction == DocDirection.FromCustomer && d.RequiredItemId.HasValue)
		{
			bool sensitive = await engine.Db.Set<DocRequiredItem>().AsNoTracking().Where(i => i.RequiredItemId == d.RequiredItemId.Value).Select(i => i.IsSensitive).FirstOrDefaultAsync(ct);
			if (sensitive && !perms.Contains("DOC.SENSITIVE")) throw new DocumentLinkExpiredException();
		}
	}

	private Task OpenedAsync(DocumentEngine.LinkClaims c, CustomerDocument d, User who, CancellationToken ct)
	{
		string name = d.Title ?? "a document";
		if (c.Customer && d.Direction == DocDirection.ToCustomer && d.FirstOpenedUtc == null)
		{
			d.FirstOpenedUtc = engine.Now;
			engine.Db.Set<DocumentEvent>().Add(new DocumentEvent { CustomerId = d.CustomerId, CustomerDocumentId = d.CustomerDocumentId, Kind = "opened", Text = $"They opened {name} for the first time.", ByUserId = who.UserId, ByLabel = "Customer", ByCustomer = true, EventUtc = engine.Now });
		}
		else if (!c.Customer)
		{
			engine.Db.Set<DocumentEvent>().Add(new DocumentEvent { CustomerId = d.CustomerId, CustomerDocumentId = d.CustomerDocumentId, Kind = "staff_opened", Text = $"{DocumentEngine.Short(who.FullName)} {(c.Mode == "download" ? "downloaded" : "opened")} a file.", ByUserId = who.UserId, ByLabel = DocumentEngine.Short(who.FullName), EventUtc = engine.Now });
		}
		return Task.CompletedTask;
	}
}
