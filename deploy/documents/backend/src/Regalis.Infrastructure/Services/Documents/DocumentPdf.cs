using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using QuestPDF.Fluent;
using QuestPDF.Helpers;
using QuestPDF.Infrastructure;
using Regalis.Domain.Entities.Documents;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>On-screen templates (7.2, Open question 7): the NOC, the agreement, the rent agreement and the address
/// proof letter are the same document with a different name, address and date. The PDF is made here and shown to the
/// manager before anything is sent - templates are checked, never auto-sent.</summary>
public class DocumentPdf(DocumentEngine engine)
{
	public async Task<Dictionary<string, string>> FieldsAsync(DocCustomerState s, CancellationToken ct)
	{
		Dictionary<string, string> co = await engine.Db.AppSettings.AsNoTracking()
			.Where(a => a.SettingKey.StartsWith("Company."))
			.ToDictionaryAsync(a => a.SettingKey, a => a.SettingValue ?? "", ct);
		string address = string.Join(", ", new[] { s.User.AddressLine1, s.User.AddressLine2, s.User.City, s.User.State, s.User.PostalCode }
			.Where(x => !string.IsNullOrWhiteSpace(x)));
		if (address.Length == 0) address = s.User.Address ?? "";
		DateTime? since = s.Memberships.Count == 0 ? null : s.Memberships.Min(m => m.SinceUtc);
		return new Dictionary<string, string>
		{
			["CustomerName"] = s.User.FullName,
			["CompanyName"] = string.IsNullOrWhiteSpace(s.User.CompanyName) ? s.User.FullName : s.User.CompanyName!,
			["CustomerAddress"] = address.Length == 0 ? "(address not on file)" : address,
			["Membership"] = s.Memberships.Count == 0 ? "membership" : string.Join(" and ", s.Memberships.Select(m => DocumentEngine.TypeLabel(m.Type).ToLowerInvariant()).Distinct()),
			["StartDate"] = since.HasValue ? DocumentEngine.DateText(since.Value) : "(no current membership)",
			["Today"] = DocumentEngine.DateText(engine.Now),
			["CentreName"] = co.GetValueOrDefault("Company.Name") is { Length: > 0 } n ? n : "Regalis WorkSpace",
			["CentreAddress"] = co.GetValueOrDefault("Company.Address") ?? "",
			["CentrePhone"] = co.GetValueOrDefault("Company.Phone") ?? "",
			["CentreEmail"] = co.GetValueOrDefault("Company.Email") ?? "",
			["LogoPath"] = co.GetValueOrDefault("Company.LogoPath") ?? ""
		};
	}

	public static string Fill(string text, Dictionary<string, string> f)
	{
		string t = text ?? "";
		foreach (var kv in f)
		{
			t = t.Replace("{{" + kv.Key + "}}", kv.Value, StringComparison.OrdinalIgnoreCase);
		}
		return t;
	}

	public async Task<byte[]> RenderAsync(DocTemplate tpl, DocCustomerState s, CancellationToken ct)
	{
		Dictionary<string, string> f = await FieldsAsync(s, ct);
		string title = Fill(tpl.Title, f);
		string[] paras = Fill(tpl.Body, f).Replace("\r\n", "\n").Split("\n\n", StringSplitOptions.None);
		string logo = f["LogoPath"];
		byte[]? logoBytes = null;
		try
		{
			if (logo.Length > 0 && File.Exists(logo)) logoBytes = await File.ReadAllBytesAsync(logo, ct);
		}
		catch
		{
			logoBytes = null;
		}
		QuestPDF.Settings.License = LicenseType.Community;
		return Document.Create(doc => doc.Page(page =>
		{
			page.Size(PageSizes.A4);
			page.Margin(48);
			page.DefaultTextStyle(x => x.FontSize(11).FontColor("#241F19"));
			page.Header().Column(col =>
			{
				col.Item().Row(row =>
				{
					if (logoBytes != null)
					{
						row.ConstantItem(90).Height(40).Image(logoBytes).FitArea();
					}
					row.RelativeItem().AlignRight().Column(c =>
					{
						c.Item().AlignRight().Text(f["CentreName"]).Bold().FontSize(13);
						c.Item().AlignRight().Text(f["CentreAddress"]).FontSize(8).FontColor("#6B6257");
						string contact = string.Join("  ·  ", new[] { f["CentrePhone"], f["CentreEmail"] }.Where(x => x.Length > 0));
						if (contact.Length > 0) c.Item().AlignRight().Text(contact).FontSize(8).FontColor("#6B6257");
					});
				});
				col.Item().PaddingTop(8).LineHorizontal(1).LineColor("#C9A227");
			});
			page.Content().PaddingTop(24).Column(col =>
			{
				col.Spacing(10);
				col.Item().Text(title).Bold().FontSize(16);
				foreach (string p in paras)
				{
					col.Item().Text(p.Trim());
				}
				col.Item().PaddingTop(40).Text("For " + f["CentreName"]);
				col.Item().PaddingTop(36).Text("Authorised signatory").FontColor("#6B6257");
			});
			page.Footer().AlignCenter().Text(t =>
			{
				t.Span("Page ").FontSize(8).FontColor("#8C8272");
				t.CurrentPageNumber().FontSize(8).FontColor("#8C8272");
			});
		})).GeneratePdf();
	}
}
