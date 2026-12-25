using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Documents;
using Regalis.Domain.Entities.Documents;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting.Analytics;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>A file the module refuses (18). Status 413 (too big) or 415 (format); 422 for anything else.
/// The API's DocumentFileFilter turns it into the usual envelope with that status.</summary>
public class DocumentFileRejectedException(string message, int status, string code) : BusinessRuleException(message, code)
{
	public int Status { get; } = status;
}

/// <summary>The settings tab (MST_DocumentSetting). Defaults are the document's "Built as" values; the migration seeds
/// the same. Read once per request.</summary>
public sealed class DocConfig
{
	public static readonly Dictionary<string, string> Defaults = new()
	{
		["retention.years"] = "7",
		["link.minutes"] = "10",
		["file.maxMb"] = "25",
		["remind.customer.on"] = "true",
		["remind.customer.hourIst"] = "9",
		["msg.sent.on"] = "true",
		["msg.sentBack.on"] = "true",
		["msg.complete.on"] = "true",
		["msg.released.on"] = "true",
		["remind.admin.on"] = "true",
		["remind.admin.hourIst"] = "10",
		["remind.admin.workingDays"] = "Mon,Tue,Wed,Thu,Fri,Sat",
		["remind.company.on"] = "true",
		["remind.company.hourIst"] = "9",
		["company.ownerAfterDays"] = "28",
		["company.expiringDays"] = "60",
		["digest.on"] = "true",
		["team.Operations"] = "",
		["team.Finance"] = "",
		["owner.emails"] = "",
		["scan.mode"] = "auto",
		// Which pass plans are which membership (plan code prefixes, comma-separated).
		["membership.cabin"] = "MEM-CABIN",
		["membership.desk"] = "MEM-DEDICATED",
		["membership.pass"] = "MEM-HOT",
		["membership.vo"] = "MEM-VIRTUAL",
		["chip.1"] = "Not readable|The number at the top is not readable in this photograph. Please take it again in better light, or send the PDF if you have one.",
		["chip.2"] = "Wrong document|This is not the document we asked for. Please send the one named on this line; the grey text under it says what it usually looks like.",
		["chip.3"] = "Expired|This document is out of date. An address proof has to be from the last three months.",
		["chip.4"] = "Name does not match|The name on this document is not the name on your account. Please send the one in the company's name, or tell us which is right and we will change our records.",
		["chip.5"] = "Page missing|A page is missing from this upload. Please send every page, front and back where there is one.",
		["chip.6"] = "Not signed|This copy is not signed. Please sign where marked and send the scan or a photograph back here."
	};

	public Dictionary<string, string> Values { get; init; } = new(Defaults);

	public string Get(string key) => Values.TryGetValue(key, out string v) && v != null ? v : Defaults.GetValueOrDefault(key) ?? string.Empty;

	public bool Bool(string key) => string.Equals(Get(key), "true", StringComparison.OrdinalIgnoreCase);

	public int Int(string key, int min, int max)
	{
		int d = int.TryParse(Defaults.GetValueOrDefault(key), NumberStyles.Integer, CultureInfo.InvariantCulture, out int x) ? x : min;
		int v = int.TryParse(Get(key), NumberStyles.Integer, CultureInfo.InvariantCulture, out int y) ? y : d;
		return Math.Clamp(v, min, max);
	}

	public int MaxMb => Int("file.maxMb", 1, 100);
	public int LinkMinutes => Int("link.minutes", 1, 60);
	public int RetentionYears => Int("retention.years", 1, 30);
	public int ExpiringDays => Int("company.expiringDays", 7, 365);

	public List<DocChipDto> Chips()
	{
		List<DocChipDto> list = new();
		for (int i = 1; i <= 6; i++)
		{
			string raw = Get("chip." + i);
			int bar = raw.IndexOf('|');
			if (bar > 0)
			{
				list.Add(new DocChipDto(raw.Substring(0, bar).Trim(), raw.Substring(bar + 1).Trim()));
			}
		}
		return list;
	}

	public string[] Prefixes(string key) => Get(key).Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
}

/// <summary>A membership the customer holds now (2.3): a monthly membership pass, or a desk / cabin / virtual office
/// booked by the month.</summary>
public sealed record DocMembership(DocMembershipType Type, string Label, DateTime SinceUtc, DateTime EndUtc);

/// <summary>One line of a customer's required list, resolved (16.4). Internal to the services.</summary>
public sealed class DocLine
{
	public string Key = string.Empty;
	public DocRequiredItem? Item;
	public CustomerDocument? Doc;
	public string Name = string.Empty;
	public bool AddedLater;
	public bool OffList;
	public DocState State => Doc?.State ?? DocState.NotSent;
	public bool Done => Doc != null && (Doc.AcceptedUtc.HasValue || Doc.State == DocState.NotApplicable);
	public bool Counted => !AddedLater && !OffList;
	/// <summary>Something the customer can act on: not sent, or sent back without an accepted copy.</summary>
	public bool OnCustomer => Counted && !Done && (State == DocState.NotSent || State == DocState.SentBack);
	public bool Sensitive => Item?.IsSensitive ?? false;
}

/// <summary>One row of what Regalis gives the customer (section 10), resolved against what was sent.</summary>
public sealed class DocGiven
{
	public string Key = string.Empty;
	public DocRequiredItem? Item;
	public CustomerDocument? Doc;
	public string Name = string.Empty;
}

/// <summary>Everything about one customer's documents, computed at read time (16.4: generated, not stored).</summary>
public sealed class DocCustomerState
{
	public User User = null!;
	public List<DocMembership> Memberships = new();
	public List<DocLine> Lines = new();
	public List<DocGiven> Given = new();
	public List<CustomerDocument> Docs = new();
	public Dictionary<long, DocumentVersion> Versions = new();
	public DocCustomerPref? Pref;
	public bool IsVirtualOffice => Memberships.Any(m => m.Type == DocMembershipType.VirtualOffice);
	public bool IsCabin => Memberships.Any(m => m.Type == DocMembershipType.Cabin);
	public int Total => Lines.Count(l => l.Counted);
	public int DoneCount => Lines.Count(l => l.Counted && l.Done);
	public bool Complete => Total > 0 && DoneCount == Total;
	public bool HoldActive => IsVirtualOffice && Pref?.HoldReleasedUtc == null && !Complete;
	public int Outstanding => Lines.Count(l => l.OnCustomer);
	public string DisplayName => string.IsNullOrWhiteSpace(User.CompanyName) ? User.FullName : User.CompanyName!;
}

/// <summary>
/// Shared by the portal, admin and company services and the jobs: settings, memberships, the list resolution,
/// private storage, signed links, the hold, history and every message in section 13.
/// </summary>
public class DocumentEngine(RegalisDbContext db, IDateTimeProvider clock, ICurrentUser user, IReportMailer mailer, IConfiguration configuration,
	IOptions<StorageOptions> storage, ILogger<DocumentEngine> logger)
{
	public RegalisDbContext Db => db;
	public ICurrentUser User => user;
	public DateTime Now => clock.UtcNow;
	public static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
	public DateOnly TodayIst => IstClock.IstDateOf(Now);

	/// <summary>A unit of work in one transaction, run through the context's execution strategy (the API uses
	/// SqlServerRetryingExecutionStrategy, which refuses a bare BeginTransaction).</summary>
	public async Task InTransactionAsync(Func<Task> work, CancellationToken ct)
	{
		var strategy = db.Database.CreateExecutionStrategy();
		await strategy.ExecuteAsync(async () =>
		{
			await using var tx = await db.Database.BeginTransactionAsync(ct);
			await work();
			await tx.CommitAsync(ct);
		});
	}

	private DocConfig? _config;

	// ---- settings --------------------------------------------------------------------------------

	public async Task<DocConfig> ConfigAsync(CancellationToken ct)
	{
		if (_config != null)
		{
			return _config;
		}
		List<DocumentSetting> rows = await db.Set<DocumentSetting>().AsNoTracking().ToListAsync(ct);
		Dictionary<string, string> values = new(DocConfig.Defaults);
		foreach (DocumentSetting r in rows)
		{
			values[r.SettingKey] = r.SettingValue ?? string.Empty;
		}
		_config = new DocConfig { Values = values };
		return _config;
	}

	public void ForgetConfig() => _config = null;

	// ---- text helpers ------------------------------------------------------------------------------

	public static string? Clip(string? s, int max)
	{
		if (string.IsNullOrWhiteSpace(s))
		{
			return null;
		}
		string t = s.Trim();
		return t.Length > max ? t.Substring(0, max) : t;
	}

	public static string H(string? s) => WebUtility.HtmlEncode(s ?? string.Empty);

	public static string Norm(string? name) => Regex.Replace((name ?? string.Empty).ToLowerInvariant(), "[^a-z0-9]+", " ").Trim();

	public static string DateText(DateTime utc) => IstClock.ToIst(utc).ToString("d MMMM yyyy", Inv);

	public static string DateText(DateOnly d) => d.ToString("d MMM yyyy", Inv);

	public static string TypeLabel(DocMembershipType t) => t switch
	{
		DocMembershipType.Cabin => "Cabin",
		DocMembershipType.DedicatedDesk => "Dedicated desk",
		DocMembershipType.MonthlyPass => "Monthly pass",
		DocMembershipType.VirtualOffice => "Virtual office",
		_ => "Membership"
	};

	public static string StateLabel(DocState s) => s switch
	{
		DocState.NotSent => "Not sent",
		DocState.BeingChecked => "Being checked",
		DocState.Accepted => "Accepted",
		DocState.SentBack => "Sent back",
		DocState.NotApplicable => "Does not apply",
		DocState.Held => "Held back",
		DocState.Sent => "Sent",
		DocState.Withdrawn => "Withdrawn",
		_ => "Unknown"
	};

	public static string KindLabel(DocKind k) => k switch
	{
		DocKind.AgreementToSign => "Agreement to sign",
		DocKind.NoObjectionCertificate => "No-objection certificate",
		DocKind.RentAgreement => "Rent agreement",
		DocKind.UtilityBillCopy => "Utility bill copy",
		DocKind.AddressProofLetter => "Address proof letter",
		DocKind.Receipt => "Receipt",
		DocKind.WelcomePack => "Welcome pack",
		DocKind.SomethingElse => "Something else",
		_ => "Document"
	};

	public static bool IsHeldKind(DocKind? k) => k is DocKind.NoObjectionCertificate or DocKind.RentAgreement or DocKind.UtilityBillCopy;

	public async Task<Dictionary<long, string>> NamesAsync(IEnumerable<long?> ids, CancellationToken ct)
	{
		List<long> list = ids.Where(i => i.HasValue).Select(i => i!.Value).Distinct().ToList();
		if (list.Count == 0)
		{
			return new Dictionary<long, string>();
		}
		return await db.Users.AsNoTracking().Where(u => list.Contains(u.UserId)).ToDictionaryAsync(u => u.UserId, u => u.FullName, ct);
	}

	/// <summary>"Divya R." - first name and initial, as the document writes it (6.2).</summary>
	public static string Short(string? full)
	{
		if (string.IsNullOrWhiteSpace(full))
		{
			return "Regalis";
		}
		string[] p = full.Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
		return p.Length == 1 ? p[0] : $"{p[0]} {char.ToUpperInvariant(p[^1][0])}.";
	}

	public string MyLabel => Short(user.FullName);

	// ---- memberships (2.3) -------------------------------------------------------------------------

	/// <summary>Current memberships of the given customers (null = every customer). A monthly membership pass that is
	/// active or awaiting payment and not past its last day, or a desk / cabin / virtual office booked by the month
	/// (BillingMonths set), confirmed or checked in, not yet ended. Day passes give no membership (20).</summary>
	public async Task<Dictionary<long, List<DocMembership>>> MembershipsAsync(ICollection<long>? customerIds, CancellationToken ct)
	{
		DocConfig cfg = await ConfigAsync(ct);
		DateOnly today = TodayIst;
		DateTime now = Now;
		var passQ = db.CustomerPasses.AsNoTracking()
			.Where(p => p.PassType == PassType.MonthlyPass && (p.Status == CustomerPassStatus.Active || p.Status == CustomerPassStatus.AwaitingPayment) && p.ValidTo >= today);
		var bookQ = db.Bookings.AsNoTracking()
			.Where(b => b.BillingMonths != null && (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn) && b.EndUtc > now);
		if (customerIds != null)
		{
			List<long> ids = customerIds.ToList();
			passQ = passQ.Where(p => ids.Contains(p.CustomerId));
			bookQ = bookQ.Where(b => ids.Contains(b.CustomerId));
		}
		var passes = await passQ.Select(p => new { p.CustomerId, p.ValidFrom, p.ValidTo, p.PassPlan.PlanCode, p.PassPlan.PlanName }).ToListAsync(ct);
		var books = await bookQ.Select(b => new { b.CustomerId, b.StartUtc, b.EndUtc, b.WorkspaceType.TypeCode, b.Workspace.WorkspaceCode }).ToListAsync(ct);
		Dictionary<long, List<DocMembership>> map = new();
		void Add(long c, DocMembership m)
		{
			if (!map.TryGetValue(c, out List<DocMembership> l))
			{
				map[c] = l = new List<DocMembership>();
			}
			l.Add(m);
		}
		foreach (var p in passes)
		{
			DocMembershipType? t = PlanType(cfg, p.PlanCode);
			if (t.HasValue)
			{
				Add(p.CustomerId, new DocMembership(t.Value, p.PlanName ?? TypeLabel(t.Value), IstClock.ToUtc(p.ValidFrom.ToDateTime(TimeOnly.MinValue)),
					IstClock.ToUtc(p.ValidTo.ToDateTime(TimeOnly.MinValue).AddDays(1))));
			}
		}
		foreach (var b in books)
		{
			DocMembershipType? t = (b.TypeCode ?? "").ToUpperInvariant() switch
			{
				"CABIN" => DocMembershipType.Cabin,
				"DESK" => DocMembershipType.DedicatedDesk,
				"VIRTUAL_WORKSPACE" => DocMembershipType.VirtualOffice,
				_ => null
			};
			if (t.HasValue)
			{
				string label = t == DocMembershipType.VirtualOffice ? "Virtual office" : $"{TypeLabel(t.Value)} {b.WorkspaceCode}";
				Add(b.CustomerId, new DocMembership(t.Value, label, b.StartUtc, b.EndUtc));
			}
		}
		return map;
	}

	public static DocMembershipType? PlanType(DocConfig cfg, string? planCode)
	{
		string code = (planCode ?? "").ToUpperInvariant();
		if (cfg.Prefixes("membership.cabin").Any(p => code.StartsWith(p.ToUpperInvariant(), StringComparison.Ordinal))) return DocMembershipType.Cabin;
		if (cfg.Prefixes("membership.desk").Any(p => code.StartsWith(p.ToUpperInvariant(), StringComparison.Ordinal))) return DocMembershipType.DedicatedDesk;
		if (cfg.Prefixes("membership.vo").Any(p => code.StartsWith(p.ToUpperInvariant(), StringComparison.Ordinal))) return DocMembershipType.VirtualOffice;
		if (cfg.Prefixes("membership.pass").Any(p => code.StartsWith(p.ToUpperInvariant(), StringComparison.Ordinal))) return DocMembershipType.MonthlyPass;
		return null;
	}

	// ---- the list, resolved (16.4) -----------------------------------------------------------------

	private List<DocRequiredItem>? _items;

	public async Task<List<DocRequiredItem>> ItemsAsync(CancellationToken ct)
	{
		return _items ??= await db.Set<DocRequiredItem>().AsNoTracking().OrderBy(i => i.MembershipType).ThenBy(i => i.SortOrder).ThenBy(i => i.RequiredItemId).ToListAsync(ct);
	}

	public void ForgetItems() => _items = null;

	/// <summary>The customers that appear on the admin list: anyone holding a membership with a list, plus anyone who
	/// already has a document row (a former customer keeps their file).</summary>
	public async Task<List<DocCustomerState>> StatesAsync(ICollection<long>? only, CancellationToken ct)
	{
		Dictionary<long, List<DocMembership>> members = await MembershipsAsync(only, ct);
		List<long> withDocs = only != null
			? await db.Set<CustomerDocument>().AsNoTracking().Where(d => only.Contains(d.CustomerId)).Select(d => d.CustomerId).Distinct().ToListAsync(ct)
			: await db.Set<CustomerDocument>().AsNoTracking().Select(d => d.CustomerId).Distinct().ToListAsync(ct);
		List<long> ids = members.Keys.Union(withDocs).ToList();
		if (only != null)
		{
			ids = ids.Union(only).ToList();
		}
		List<User> users = await db.Users.AsNoTracking().Where(u => ids.Contains(u.UserId) && u.UserType == UserType.Customer).ToListAsync(ct);
		List<CustomerDocument> docs = await db.Set<CustomerDocument>().AsNoTracking().Where(d => ids.Contains(d.CustomerId)).ToListAsync(ct);
		List<long> docIds = docs.Select(d => d.CustomerDocumentId).ToList();
		List<DocumentVersion> versions = docIds.Count == 0 ? new List<DocumentVersion>()
			: await db.Set<DocumentVersion>().AsNoTracking().Where(v => docIds.Contains(v.CustomerDocumentId)).ToListAsync(ct);
		List<DocCustomerPref> prefs = await db.Set<DocCustomerPref>().AsNoTracking().Where(p => ids.Contains(p.CustomerId)).ToListAsync(ct);
		List<DocRequiredItem> items = await ItemsAsync(ct);
		List<DocCustomerState> result = new();
		foreach (User u in users)
		{
			DocCustomerState s = new()
			{
				User = u,
				Memberships = members.GetValueOrDefault(u.UserId) ?? new List<DocMembership>(),
				Docs = docs.Where(d => d.CustomerId == u.UserId).ToList(),
				Pref = prefs.FirstOrDefault(p => p.CustomerId == u.UserId)
			};
			foreach (DocumentVersion v in versions.Where(v => s.Docs.Any(d => d.CustomerDocumentId == v.CustomerDocumentId)))
			{
				s.Versions[v.VersionId] = v;
			}
			Resolve(s, items);
			result.Add(s);
		}
		return result;
	}

	public async Task<DocCustomerState> StateAsync(long customerId, CancellationToken ct)
	{
		DocCustomerState? s = (await StatesAsync(new List<long> { customerId }, ct)).FirstOrDefault();
		return s ?? throw new NotFoundException("Customer", customerId);
	}

	private static readonly DocMembershipType[] TypeOrder = { DocMembershipType.Cabin, DocMembershipType.VirtualOffice, DocMembershipType.DedicatedDesk, DocMembershipType.MonthlyPass };

	/// <summary>The union of the lists for every membership held, anything on two lists asked for once (9.5).
	/// A line added to a list after the customer joined is not asked for; the admin screen shows it as a note.</summary>
	public static void Resolve(DocCustomerState s, List<DocRequiredItem> items)
	{
		Dictionary<int, string> normOf = items.ToDictionary(i => i.RequiredItemId, i => Norm(i.Name));
		HashSet<DocMembershipType> types = s.Memberships.Select(m => m.Type).ToHashSet();
		Dictionary<DocMembershipType, DateTime> since = s.Memberships.GroupBy(m => m.Type).ToDictionary(g => g.Key, g => g.Min(m => m.SinceUtc));
		List<CustomerDocument> from = s.Docs.Where(d => d.Direction == DocDirection.FromCustomer).ToList();
		HashSet<long> used = new();
		foreach (DocMembershipType t in TypeOrder.Where(types.Contains))
		{
			foreach (DocRequiredItem it in items.Where(i => i.Side == DocListSide.FromCustomer && i.IsActive && i.MembershipType == t))
			{
				string key = Norm(it.Name);
				if (s.Lines.Any(l => l.Item != null && Norm(l.Item.Name) == key))
				{
					continue;
				}
				CustomerDocument? doc = from.Where(d => d.RequiredItemId.HasValue && normOf.GetValueOrDefault(d.RequiredItemId.Value) == key && !used.Contains(d.CustomerDocumentId))
					.OrderByDescending(d => d.CustomerDocumentId).FirstOrDefault();
				if (doc != null)
				{
					used.Add(doc.CustomerDocumentId);
				}
				s.Lines.Add(new DocLine
				{
					Key = doc != null ? "d" + doc.CustomerDocumentId : "i" + it.RequiredItemId,
					Item = it,
					Doc = doc,
					Name = it.Name,
					AddedLater = doc == null && it.CreatedUtc > since[t]
				});
			}
		}
		// Lines that are not on any list: an agreement sent to be returned signed (7.3), or a line from a membership
		// the customer no longer holds (kept on the admin screen, not counted).
		foreach (CustomerDocument d in from.Where(d => !used.Contains(d.CustomerDocumentId)).OrderBy(d => d.CustomerDocumentId))
		{
			DocRequiredItem? it = d.RequiredItemId.HasValue ? items.FirstOrDefault(i => i.RequiredItemId == d.RequiredItemId.Value) : null;
			s.Lines.Add(new DocLine
			{
				Key = "d" + d.CustomerDocumentId,
				Item = it,
				Doc = d,
				Name = d.Title ?? it?.Name ?? "Document",
				OffList = it != null
			});
		}
		// What Regalis gives them (section 10).
		List<CustomerDocument> to = s.Docs.Where(d => d.Direction == DocDirection.ToCustomer && d.State != DocState.Withdrawn).ToList();
		HashSet<long> usedTo = new();
		foreach (DocMembershipType t in TypeOrder.Where(types.Contains))
		{
			foreach (DocRequiredItem it in items.Where(i => i.Side == DocListSide.ToCustomer && i.IsActive && i.MembershipType == t))
			{
				string key = Norm(it.Name);
				if (s.Given.Any(g => g.Item != null && Norm(g.Item.Name) == key))
				{
					continue;
				}
				CustomerDocument? doc = to.Where(d => d.RequiredItemId.HasValue && normOf.GetValueOrDefault(d.RequiredItemId.Value) == key && !usedTo.Contains(d.CustomerDocumentId))
					.OrderByDescending(d => d.CustomerDocumentId).FirstOrDefault();
				if (doc != null)
				{
					usedTo.Add(doc.CustomerDocumentId);
				}
				s.Given.Add(new DocGiven { Key = doc != null ? "d" + doc.CustomerDocumentId : "i" + it.RequiredItemId, Item = it, Doc = doc, Name = it.Name });
			}
		}
		foreach (CustomerDocument d in to.Where(d => !usedTo.Contains(d.CustomerDocumentId)).OrderBy(d => d.CustomerDocumentId))
		{
			DocRequiredItem? it = d.RequiredItemId.HasValue ? items.FirstOrDefault(i => i.RequiredItemId == d.RequiredItemId.Value) : null;
			s.Given.Add(new DocGiven { Key = "d" + d.CustomerDocumentId, Item = it, Doc = d, Name = d.Title ?? it?.Name ?? "Document" });
		}
	}

	/// <summary>"What we need from you" order (3.2): sent back, not sent, being checked, accepted, does not apply.</summary>
	public static int Rank(DocLine l)
	{
		if (l.State == DocState.SentBack) return 0;
		if (l.State == DocState.NotSent) return 1;
		if (l.State == DocState.BeingChecked) return 2;
		if (l.State == DocState.Accepted) return 3;
		return 4;
	}

	public DocLine FindLine(DocCustomerState s, string key)
	{
		return s.Lines.FirstOrDefault(l => l.Key == key)
			?? s.Lines.FirstOrDefault(l => l.Doc != null && "d" + l.Doc.CustomerDocumentId == key)
			?? s.Lines.FirstOrDefault(l => l.Item != null && "i" + l.Item.RequiredItemId == key)
			?? throw new NotFoundException("Document", key);
	}

	public async Task<bool> CanSeeSensitiveAsync() => await Task.FromResult(user.HasPermission("DOC.SENSITIVE"));

	// ---- DTOs ----------------------------------------------------------------------------------------

	public DocLineDto LineDto(DocCustomerState s, DocLine l, Dictionary<long, string> names, bool staff)
	{
		CustomerDocument? d = l.Doc;
		DocumentVersion? cur = d?.CurrentVersionId != null ? s.Versions.GetValueOrDefault(d.CurrentVersionId.Value) : null;
		DocumentVersion? acc = d?.AcceptedVersionId != null ? s.Versions.GetValueOrDefault(d.AcceptedVersionId.Value) : null;
		DocumentVersion? show = cur ?? acc;
		int files = d == null ? 0 : s.Versions.Values.Count(v => v.CustomerDocumentId == d.CustomerDocumentId);
		long? sentId = d?.ReturnForDocumentId;
		CustomerDocument? sent = null;
		if (l.Item?.IssuedByUs == true || sentId.HasValue)
		{
			sent = sentId.HasValue ? s.Docs.FirstOrDefault(x => x.CustomerDocumentId == sentId.Value)
				: s.Docs.Where(x => x.Direction == DocDirection.ToCustomer && x.Kind == DocKind.AgreementToSign && x.State == DocState.Sent).OrderByDescending(x => x.SentUtc).FirstOrDefault();
		}
		bool canOpen = !staff || !l.Sensitive || user.HasPermission("DOC.SENSITIVE");
		return new DocLineDto(l.Key, d?.CustomerDocumentId, l.Item?.RequiredItemId, l.Name, l.Item?.HelpText, l.Item?.AppliesWhen, l.Sensitive,
			l.Item?.IssuedByUs ?? (d?.ReturnForDocumentId != null), l.Item?.IsDeclaration ?? false, (byte)l.State, StateLabel(l.State), l.Done, l.Counted,
			l.AddedLater, l.OffList, d?.RejectionReason, d?.NotApplicableReason, d?.AcceptedUtc,
			d?.AcceptedBy != null ? Short(names.GetValueOrDefault(d.AcceptedBy.Value)) : null, d?.CheckedUtc,
			d?.CheckedBy != null ? Short(names.GetValueOrDefault(d.CheckedBy.Value)) : null, show?.UploadedUtc, show?.FileName, show?.ContentType,
			show?.PageCount, show?.SizeBytes, files, show?.UploadedByStaff ?? false, d?.CurrentVersionId, d?.AcceptedVersionId,
			d?.DeclarationText, d?.AcceptedDeclaration, sent?.CustomerDocumentId, sent?.SentUtc, canOpen && show != null && show.DestroyedUtc == null);
	}

	public DocSentDto GivenDto(DocCustomerState s, DocGiven g, Dictionary<long, string> names, Dictionary<long, CompanyDocumentVersion> companyCurrent)
	{
		CustomerDocument? d = g.Doc;
		DocumentVersion? v = d?.CurrentVersionId != null ? s.Versions.GetValueOrDefault(d.CurrentVersionId.Value) : null;
		CompanyDocumentVersion? cv = d?.CompanyDocumentId != null ? companyCurrent.GetValueOrDefault(d.CompanyDocumentId.Value) : null;
		bool heldLine = (g.Item?.IsHeld ?? false) || (s.IsVirtualOffice && IsHeldKind(d?.Kind));
		DocState state = d?.State ?? (heldLine && s.HoldActive ? DocState.Held : DocState.NotSent);
		CustomerDocument? ret = d == null ? null : s.Docs.FirstOrDefault(x => x.ReturnForDocumentId == d.CustomerDocumentId);
		bool awaiting = ret != null && !(ret.AcceptedUtc.HasValue || ret.State == DocState.NotApplicable);
		string label = d == null ? (state == DocState.Held ? "Held back" : "Not sent yet") : StateLabel(state);
		return new DocSentDto(g.Key, d?.CustomerDocumentId, g.Item?.RequiredItemId, g.Name, (byte?)(d?.Kind ?? g.Item?.Kind), g.Item?.PurposeText, (byte)state, label,
			heldLine, d?.CustomerNote, d?.SentUtc, d?.SentBy != null ? Short(names.GetValueOrDefault(d.SentBy.Value)) : null, d?.FirstOpenedUtc,
			v?.FileName ?? cv?.FileName, v?.PageCount ?? cv?.PageCount, d?.ExpectsReturn ?? false, awaiting, d?.CompanyDocumentId != null,
			d?.ReleasedEarlyUtc, d?.ReleasedEarlyReason, d?.ReleasedEarlyBy != null ? Short(names.GetValueOrDefault(d.ReleasedEarlyBy.Value)) : null,
			d != null && (v != null || cv != null));
	}

	public async Task<Dictionary<long, CompanyDocumentVersion>> CompanyCurrentAsync(IEnumerable<CustomerDocument> docs, CancellationToken ct)
	{
		List<long> ids = docs.Where(d => d.CompanyDocumentId.HasValue).Select(d => d.CompanyDocumentId!.Value).Distinct().ToList();
		if (ids.Count == 0)
		{
			return new Dictionary<long, CompanyDocumentVersion>();
		}
		var rows = await (from c in db.Set<CompanyDocument>().AsNoTracking()
						  join v in db.Set<CompanyDocumentVersion>().AsNoTracking() on c.CurrentVersionId equals v.CompanyVersionId
						  where ids.Contains(c.CompanyDocumentId)
						  select new { c.CompanyDocumentId, v }).ToListAsync(ct);
		return rows.ToDictionary(r => r.CompanyDocumentId, r => r.v);
	}

	public static IEnumerable<long?> NameIds(DocCustomerState s) => s.Docs.SelectMany(d => new[] { d.AcceptedBy, d.CheckedBy, d.SentBy, d.ReleasedEarlyBy })
		.Concat(s.Versions.Values.Select(v => (long?)v.UploadedByUserId));

	// ---- history ------------------------------------------------------------------------------------

	public void Event(long? customerId, long? documentId, string kind, string text, bool byCustomer = false, long? companyDocumentId = null, bool system = false)
	{
		db.Set<DocumentEvent>().Add(new DocumentEvent
		{
			CustomerId = customerId,
			CustomerDocumentId = documentId,
			CompanyDocumentId = companyDocumentId,
			Kind = kind,
			Text = Clip(text, 600) ?? kind,
			ByUserId = system || !user.IsAuthenticated ? null : user.UserId,
			ByLabel = system || !user.IsAuthenticated ? "Regalis" : (byCustomer ? "Customer" : MyLabel),
			ByCustomer = byCustomer,
			EventUtc = Now
		});
	}

	public void Access(long? docId, long? versionId, long? companyDocId, long? companyVersionId, long userId, bool isCustomer, DocAccessAction action)
	{
		db.Set<DocumentAccessLog>().Add(new DocumentAccessLog
		{
			CustomerDocumentId = docId,
			VersionId = versionId,
			CompanyDocumentId = companyDocId,
			CompanyVersionId = companyVersionId,
			UserId = userId,
			IsCustomer = isCustomer,
			Action = action,
			AccessUtc = Now
		});
	}

	public async Task<DocCustomerPref> PrefAsync(long customerId, CancellationToken ct)
	{
		DocCustomerPref? p = await db.Set<DocCustomerPref>().FirstOrDefaultAsync(x => x.CustomerId == customerId, ct);
		if (p == null)
		{
			p = db.Set<DocCustomerPref>().Local.FirstOrDefault(x => x.CustomerId == customerId);
		}
		if (p == null)
		{
			p = new DocCustomerPref { CustomerId = customerId, UpdatedUtc = Now };
			db.Set<DocCustomerPref>().Add(p);
		}
		return p;
	}

	// ---- private storage (15) --------------------------------------------------------------------------

	public string Root
	{
		get
		{
			string r = storage.Value.UploadRoot ?? "App_Data/uploads";
			return Path.GetFullPath(Path.Combine(r, "documents"));
		}
	}

	public string CustomerFolder(long customerId) => Path.Combine(Root, "customers", customerId.ToString(Inv));
	public string CompanyFolder => Path.Combine(Root, "company");
	public string DraftFolder => Path.Combine(Root, "drafts");

	private static readonly Dictionary<string, string> Types = new(StringComparer.OrdinalIgnoreCase)
	{
		[".pdf"] = "application/pdf",
		[".jpg"] = "image/jpeg",
		[".jpeg"] = "image/jpeg",
		[".png"] = "image/png",
		[".heic"] = "image/heic",
		[".heif"] = "image/heif",
		[".doc"] = "application/msword",
		[".docx"] = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
		[".xls"] = "application/vnd.ms-excel",
		[".xlsx"] = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
	};

	public static bool Sniff(string ext, byte[] b)
	{
		if (b.Length < 12) return false;
		switch (ext.ToLowerInvariant())
		{
			case ".pdf": return b[0] == 0x25 && b[1] == 0x50 && b[2] == 0x44 && b[3] == 0x46;
			case ".jpg":
			case ".jpeg": return b[0] == 0xFF && b[1] == 0xD8 && b[2] == 0xFF;
			case ".png": return b[0] == 0x89 && b[1] == 0x50 && b[2] == 0x4E && b[3] == 0x47;
			case ".heic":
			case ".heif":
			{
				if (!(b[4] == (byte)'f' && b[5] == (byte)'t' && b[6] == (byte)'y' && b[7] == (byte)'p')) return false;
				string brand = Encoding.ASCII.GetString(b, 8, 4).ToLowerInvariant();
				return brand is "heic" or "heix" or "hevc" or "hevx" or "mif1" or "msf1" or "heif" or "heim" or "heis";
			}
			case ".doc":
			case ".xls": return b[0] == 0xD0 && b[1] == 0xCF && b[2] == 0x11 && b[3] == 0xE0;
			case ".docx":
			case ".xlsx": return b[0] == 0x50 && b[1] == 0x4B && b[2] == 0x03 && b[3] == 0x04;
			default: return false;
		}
	}

	public sealed record StoredFile(string StoredName, string FileName, string ContentType, long Size, int? Pages, string? Thumb, byte ScanState, string FullPath);

	/// <summary>Validates (extension, size, leading bytes), stores under a GUID name, virus-scans, counts PDF pages and
	/// makes a thumbnail for an image (or keeps the browser's JPEG preview for a HEIC). The original is never changed.</summary>
	public async Task<StoredFile> StoreAsync(DocFileUpload? file, string folder, CancellationToken ct)
	{
		DocConfig cfg = await ConfigAsync(ct);
		if (file == null || file.Length <= 0 || file.Content == null)
		{
			throw new DocumentFileRejectedException("Choose a file first — a photograph taken on your phone is fine.", 400, "DOC_NO_FILE");
		}
		long max = cfg.MaxMb * 1024L * 1024L;
		if (file.Length > max)
		{
			long mb = (long)Math.Ceiling(file.Length / 1024d / 1024d);
			throw new DocumentFileRejectedException($"That file is {mb} MB and the limit is {cfg.MaxMb}. A photograph of the document is usually enough.", 413, "DOC_TOO_LARGE");
		}
		string ext = Path.GetExtension(file.FileName ?? "").ToLowerInvariant();
		if (!Types.TryGetValue(ext, out string contentType))
		{
			throw new DocumentFileRejectedException("That format cannot be stored. PDF, JPG, PNG, Word or Excel.", 415, "DOC_BAD_FORMAT");
		}
		using MemoryStream ms = new();
		await file.Content.CopyToAsync(ms, ct);
		byte[] bytes = ms.ToArray();
		if (bytes.Length > max)
		{
			throw new DocumentFileRejectedException($"That file is {Math.Ceiling(bytes.Length / 1024d / 1024d)} MB and the limit is {cfg.MaxMb}. A photograph of the document is usually enough.", 413, "DOC_TOO_LARGE");
		}
		if (!Sniff(ext, bytes))
		{
			throw new DocumentFileRejectedException("That format cannot be stored. PDF, JPG, PNG, Word or Excel.", 415, "DOC_BAD_FORMAT");
		}
		Directory.CreateDirectory(folder);
		string stored = Guid.NewGuid().ToString("N") + ext;
		string full = Path.Combine(folder, stored);
		await File.WriteAllBytesAsync(full, bytes, ct);
		byte scan = await ScanAsync(cfg, full, ct);
		int? pages = ext == ".pdf" ? PdfPages(bytes) : (ext is ".jpg" or ".jpeg" or ".png" or ".heic" or ".heif" ? 1 : null);
		string? thumb = null;
		try
		{
			if (ext is ".jpg" or ".jpeg" or ".png")
			{
				thumb = MakeThumb(bytes, folder, stored);
			}
			else if ((ext is ".heic" or ".heif") && file.Preview != null && file.PreviewLength > 0 && file.PreviewLength < 4 * 1024 * 1024)
			{
				using MemoryStream pm = new();
				await file.Preview.CopyToAsync(pm, ct);
				byte[] pb = pm.ToArray();
				if (Sniff(".jpg", pb))
				{
					thumb = MakeThumb(pb, folder, stored);
				}
			}
		}
		catch (Exception ex)
		{
			logger.LogWarning(ex, "Documents: no preview for {File}", stored);
			thumb = null;
		}
		string name = Path.GetFileName(file.FileName ?? ("document" + ext));
		return new StoredFile(stored, Clip(name, 260) ?? ("document" + ext), contentType, bytes.Length, pages, thumb, scan, full);
	}

	public static int? PdfPages(byte[] bytes)
	{
		try
		{
			string text = Encoding.Latin1.GetString(bytes);
			int n = Regex.Matches(text, @"/Type\s*/Page(?![a-zA-Z])").Count;
			return n > 0 ? n : null;
		}
		catch
		{
			return null;
		}
	}

	/// <summary>A JPEG no larger than 480 px (15: a thumbnail for an image, made on upload). Windows only (System.Drawing).</summary>
	private static string? MakeThumb(byte[] image, string folder, string stored)
	{
		if (!OperatingSystem.IsWindows())
		{
			return null;
		}
		using MemoryStream src = new(image);
		using System.Drawing.Image img = System.Drawing.Image.FromStream(src);
		double scale = Math.Min(1.0, 480.0 / Math.Max(img.Width, img.Height));
		int w = Math.Max(1, (int)(img.Width * scale));
		int h = Math.Max(1, (int)(img.Height * scale));
		using System.Drawing.Bitmap bmp = new(w, h);
		using (System.Drawing.Graphics g = System.Drawing.Graphics.FromImage(bmp))
		{
			g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
			g.DrawImage(img, 0, 0, w, h);
		}
		string name = Path.GetFileNameWithoutExtension(stored) + "_t.jpg";
		bmp.Save(Path.Combine(folder, name), System.Drawing.Imaging.ImageFormat.Jpeg);
		return name;
	}

	/// <summary>Virus scan on the way in (15). Windows Defender's command-line scanner when it is on the server
	/// (scan.mode auto / defender); 1 = clean, 2 = no scanner. A file with a threat is deleted and refused.</summary>
	private async Task<byte> ScanAsync(DocConfig cfg, string path, CancellationToken ct)
	{
		string mode = cfg.Get("scan.mode").Trim().ToLowerInvariant();
		if (mode == "off")
		{
			return 2;
		}
		string exe = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Windows Defender", "MpCmdRun.exe");
		if (!File.Exists(exe))
		{
			if (mode == "defender")
			{
				File.Delete(path);
				throw new DocumentFileRejectedException("The virus scanner is not available, so the file was not stored. Please try again later.", 422, "DOC_NO_SCANNER");
			}
			return 2;
		}
		try
		{
			ProcessStartInfo psi = new(exe, $"-Scan -ScanType 3 -File \"{path}\" -DisableRemediation")
			{
				CreateNoWindow = true,
				UseShellExecute = false,
				RedirectStandardOutput = true,
				RedirectStandardError = true
			};
			using Process p = Process.Start(psi)!;
			using CancellationTokenSource cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
			cts.CancelAfter(TimeSpan.FromSeconds(60));
			await p.StandardOutput.ReadToEndAsync(cts.Token);
			await p.WaitForExitAsync(cts.Token);
			if (p.ExitCode == 2)
			{
				File.Delete(path);
				throw new DocumentFileRejectedException("This file did not pass the virus check and was not stored.", 422, "DOC_VIRUS");
			}
			return p.ExitCode == 0 ? (byte)1 : (byte)2;
		}
		catch (DocumentFileRejectedException)
		{
			throw;
		}
		catch (Exception ex)
		{
			logger.LogWarning(ex, "Documents: virus scan did not run for {Path}", path);
			if (mode == "defender")
			{
				File.Delete(path);
				throw new DocumentFileRejectedException("The virus scanner is not available, so the file was not stored. Please try again later.", 422, "DOC_NO_SCANNER");
			}
			return 2;
		}
	}

	public static void TryDelete(string? path)
	{
		try
		{
			if (!string.IsNullOrEmpty(path) && File.Exists(path))
			{
				File.Delete(path);
			}
		}
		catch
		{
		}
	}

	// ---- signed links (15) -------------------------------------------------------------------------------

	private byte[] Key
	{
		get
		{
			string secret = configuration["Jwt:SigningKey"] ?? configuration["Jwt__SigningKey"] ?? "regalis-documents";
			return SHA256.HashData(Encoding.UTF8.GetBytes("regalis-documents-links|" + secret));
		}
	}

	private static string B64(byte[] b) => Convert.ToBase64String(b).TrimEnd('=').Replace('+', '-').Replace('/', '_');

	private static byte[] UnB64(string s)
	{
		string t = s.Replace('-', '+').Replace('_', '/');
		return Convert.FromBase64String(t.PadRight(t.Length + (4 - t.Length % 4) % 4, '='));
	}

	public sealed record LinkClaims(string Kind, long Id, long UserId, bool Customer, string Mode, DateTime ExpiresUtc);

	/// <summary>kind: c = customer document version, o = company document version, d = template draft.</summary>
	public async Task<DocLinkDto> MintAsync(string kind, long id, string mode, CancellationToken ct)
	{
		DocConfig cfg = await ConfigAsync(ct);
		DateTime exp = Now.AddMinutes(cfg.LinkMinutes);
		string m = mode is "download" or "thumb" ? mode : "view";
		string payload = string.Join('|', "v1", kind, id.ToString(Inv), user.UserId.ToString(Inv), user.UserType == UserType.Customer ? "1" : "0", m,
			new DateTimeOffset(exp).ToUnixTimeSeconds().ToString(Inv));
		byte[] p = Encoding.UTF8.GetBytes(payload);
		string token = B64(p) + "." + B64(HMACSHA256.HashData(Key, p));
		return new DocLinkDto("/api/documents/file/" + token, exp);
	}

	public LinkClaims? Verify(string token)
	{
		try
		{
			string[] parts = (token ?? "").Split('.');
			if (parts.Length != 2)
			{
				return null;
			}
			byte[] p = UnB64(parts[0]);
			if (!CryptographicOperations.FixedTimeEquals(HMACSHA256.HashData(Key, p), UnB64(parts[1])))
			{
				return null;
			}
			string[] f = Encoding.UTF8.GetString(p).Split('|');
			if (f.Length != 7 || f[0] != "v1")
			{
				return null;
			}
			DateTime exp = DateTimeOffset.FromUnixTimeSeconds(long.Parse(f[6], Inv)).UtcDateTime;
			return new LinkClaims(f[1], long.Parse(f[2], Inv), long.Parse(f[3], Inv), f[4] == "1", f[5], exp);
		}
		catch
		{
			return null;
		}
	}

	/// <summary>The permissions a staff user holds now, from the database (a link is checked again when used).</summary>
	public async Task<HashSet<string>> PermissionsOfAsync(long userId, CancellationToken ct)
	{
		List<string> codes = await (from ur in db.UserRoles.AsNoTracking()
									join rp in db.RolePermissions.AsNoTracking() on ur.RoleId equals rp.RoleId
									join p in db.Permissions.AsNoTracking() on rp.PermissionId equals p.PermissionId
									where ur.UserId == userId
									select p.PermissionCode).Distinct().ToListAsync(ct);
		return codes.ToHashSet(StringComparer.OrdinalIgnoreCase);
	}

	// ---- messages (13, 18) -------------------------------------------------------------------------------

	public async Task<string> PortalBaseAsync(CancellationToken ct)
	{
		Dictionary<string, string> s = await db.AppSettings.AsNoTracking()
			.Where(a => a.SettingKey == "Notifications.CustomerEmailPortalUrl" || a.SettingKey == "Quotation.PortalBaseUrl")
			.ToDictionaryAsync(a => a.SettingKey, a => a.SettingValue ?? "", ct);
		string url = s.GetValueOrDefault("Notifications.CustomerEmailPortalUrl") is { Length: > 0 } a ? a
			: s.GetValueOrDefault("Quotation.PortalBaseUrl") is { Length: > 0 } b ? b : "https://myregalis.com";
		return url.TrimEnd('/');
	}

	/// <summary>An in-app notice on the customer's bell. Category Announcement, because this module sends its own email
	/// (with the "Tell them by email" switch) and the general customer-notification email job skips that category -
	/// so nobody gets the same message twice.</summary>
	public void CustomerNotice(long customerId, string title, string message, long? documentId, string route)
	{
		db.Notifications.Add(new Notification
		{
			UserId = customerId,
			Audience = NotificationAudience.SingleUser,
			Title = Clip(title, 200) ?? title,
			Message = Clip(message, 1000) ?? message,
			Category = NotificationCategory.Announcement,
			Priority = NotificationPriority.Normal,
			ReferenceType = "CustomerDocument",
			ReferenceId = documentId,
			ActionLabel = "Open Documents",
			ActionRoute = route,
			SentUtc = Now
		});
	}

	/// <summary>One email with a link into the customer's own account - never the file (7.4). Null when sent.</summary>
	public async Task<string?> CustomerEmailAsync(User customer, string title, string message, string route, CancellationToken ct)
	{
		if (string.IsNullOrWhiteSpace(customer.Email) || customer.Email.EndsWith(".invalid", StringComparison.OrdinalIgnoreCase))
		{
			return "There is no email address for this customer.";
		}
		string link = await PortalBaseAsync(ct) + route;
		string html = $"<div style=\"font-family:Arial,sans-serif;max-width:560px;margin:0 auto;padding:20px;color:#241F19;\">"
			+ $"<p style=\"margin:0 0 12px;\">Dear {H(customer.FullName)},</p>"
			+ $"<p style=\"font-weight:bold;font-size:16px;margin:0 0 8px;\">{H(title)}</p>"
			+ $"<p style=\"line-height:1.5;margin:0;white-space:pre-line;\">{H(message)}</p>"
			+ $"<p style=\"margin:20px 0 0;\"><a href=\"{H(link)}\" style=\"display:inline-block;background:#C9A227;color:#0B0B0D;text-decoration:none;font-weight:bold;padding:10px 18px;border-radius:8px;\">Open your documents</a></p>"
			+ "<p style=\"color:#8C8272;font-size:12px;margin-top:24px;\">Sent from Regalis WorkSpace to the email address on your account. Documents are never attached to an email: open them in your account.</p></div>";
		return await mailer.SendAsync(new[] { customer.Email }, "Regalis WorkSpace — " + title, html, Array.Empty<(string, string, byte[])>(), ct);
	}

	public async Task<(bool emailed, string? error)> TellCustomerAsync(User customer, string title, string message, long? documentId, string route, bool email, CancellationToken ct)
	{
		CustomerNotice(customer.UserId, title, message, documentId, route);
		if (!email)
		{
			return (false, null);
		}
		string? err = await CustomerEmailAsync(customer, title, message, route, ct);
		if (err != null)
		{
			logger.LogWarning("Documents: email to customer {Id} not sent: {Error}", customer.UserId, err);
		}
		return (err == null, err);
	}

	/// <summary>wa.me click-to-chat (as in the Wi-Fi and Visitors kits): nothing is sent by the server.</summary>
	public static string? WhatsAppLink(string? mobile, string text)
	{
		string d = new string((mobile ?? "").Where(char.IsDigit).ToArray());
		if (d.Length == 12 && d.StartsWith("91", StringComparison.Ordinal)) d = d.Substring(2);
		if (d.Length == 11 && d.StartsWith('0')) d = d.Substring(1);
		return d.Length == 10 ? $"https://wa.me/91{d}?text={Uri.EscapeDataString(text)}" : null;
	}

	public async Task<List<string>> EmailsWithPermissionAsync(string code, CancellationToken ct)
	{
		return await (from u in db.Users.AsNoTracking()
					  join ur in db.UserRoles.AsNoTracking() on u.UserId equals ur.UserId
					  join rp in db.RolePermissions.AsNoTracking() on ur.RoleId equals rp.RoleId
					  join p in db.Permissions.AsNoTracking() on rp.PermissionId equals p.PermissionId
					  where p.PermissionCode == code && u.UserType != UserType.Customer && u.Status == UserStatus.Active && u.Email != null && u.Email != ""
					  select u.Email).Distinct().ToListAsync(ct);
	}

	public static List<string> SplitEmails(string? s) => (s ?? "").Split(new[] { ',', ';', ' ' }, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
		.Where(e => e.Contains('@')).Distinct(StringComparer.OrdinalIgnoreCase).ToList();

	public async Task<string?> StaffEmailAsync(IReadOnlyCollection<string> to, string subject, string bodyHtml, CancellationToken ct)
	{
		if (to.Count == 0)
		{
			return "Nobody to send to.";
		}
		string html = "<div style=\"font-family:Arial,sans-serif;max-width:640px;margin:0 auto;padding:20px;color:#241F19;\">" + bodyHtml
			+ "<p style=\"color:#8C8272;font-size:12px;margin-top:24px;\">Regalis WorkSpace - Documents.</p></div>";
		return await mailer.SendAsync(to, subject, html, Array.Empty<(string, string, byte[])>(), ct);
	}

	// ---- completion and the virtual office hold (11) ---------------------------------------------------

	/// <summary>Run after anything that can finish a list: announce "complete" once, and release a virtual office
	/// customer's held documents - all at once, automatically, the moment the last item is accepted (11.1).
	/// Saves its own changes. Returns true when the hold was released now.</summary>
	public async Task<bool> AfterChangeAsync(long customerId, CancellationToken ct)
	{
		ForgetItems();
		DocCustomerState s = await StateAsync(customerId, ct);
		DocConfig cfg = await ConfigAsync(ct);
		DocCustomerPref pref = await PrefAsync(customerId, ct);
		bool released = false;
		if (s.Complete)
		{
			if (s.IsVirtualOffice && pref.HoldReleasedUtc == null)
			{
				List<CustomerDocument> held = await db.Set<CustomerDocument>()
					.Where(d => d.CustomerId == customerId && d.Direction == DocDirection.ToCustomer && d.State == DocState.Held).ToListAsync(ct);
				foreach (CustomerDocument d in held)
				{
					d.State = DocState.Sent;
					d.SentUtc = Now;
					d.UpdatedUtc = Now;
				}
				pref.HoldReleasedUtc = Now;
				pref.HoldReleasedEarly = false;
				pref.UpdatedUtc = Now;
				Event(customerId, null, "released", held.Count == 0
					? "Every item was accepted, so the virtual office hold is lifted. Nothing was waiting to be released."
					: $"Every item was accepted, so {held.Count} held document{(held.Count == 1 ? " was" : "s were")} released automatically.", system: true);
				db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.HoldReleased, CustomerId = customerId, DueDate = TodayIst, SentUtc = Now, Note = $"{held.Count} released" });
				if (cfg.Bool("msg.released.on"))
				{
					await TellCustomerAsync(s.User, "Your no-objection certificate is ready",
						"Your no-objection certificate, rent agreement and electricity bill are now in your documents.", null, "/documents", true, ct);
				}
				released = true;
			}
			if (pref.CompleteNotifiedUtc == null)
			{
				pref.CompleteNotifiedUtc = Now;
				pref.UpdatedUtc = Now;
				db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.CustomerComplete, CustomerId = customerId, DueDate = TodayIst, SentUtc = Now });
				Event(customerId, null, "complete", "The list is complete.", system: true);
				if (cfg.Bool("msg.complete.on"))
				{
					await TellCustomerAsync(s.User, "Your documents are complete",
						"Everything is with us. Nothing further is needed unless your membership changes.", null, "/documents", true, ct);
				}
			}
		}
		else if (pref.CompleteNotifiedUtc != null)
		{
			pref.CompleteNotifiedUtc = null;
			pref.UpdatedUtc = Now;
		}
		await db.SaveChangesAsync(ct);
		return released;
	}

	/// <summary>Manager override (11.2): release every held document now, with a reason, recorded against the manager.</summary>
	public async Task<int> ReleaseEarlyAsync(DocCustomerState s, string reason, CancellationToken ct)
	{
		DocCustomerPref pref = await PrefAsync(s.User.UserId, ct);
		List<CustomerDocument> held = await db.Set<CustomerDocument>()
			.Where(d => d.CustomerId == s.User.UserId && d.Direction == DocDirection.ToCustomer && d.State == DocState.Held).ToListAsync(ct);
		foreach (CustomerDocument d in held)
		{
			d.State = DocState.Sent;
			d.SentUtc = Now;
			d.ReleasedEarlyBy = user.UserId;
			d.ReleasedEarlyReason = reason;
			d.ReleasedEarlyUtc = Now;
			d.UpdatedUtc = Now;
		}
		pref.HoldReleasedUtc = Now;
		pref.HoldReleasedEarly = true;
		pref.UpdatedUtc = Now;
		Event(s.User.UserId, null, "released_early", $"Released early by {MyLabel}: {reason}");
		db.Set<DocumentReminder>().Add(new DocumentReminder { Scope = DocReminderScope.HoldReleased, CustomerId = s.User.UserId, DueDate = TodayIst, SentUtc = Now, Note = "early: " + Clip(reason, 500) });
		return held.Count;
	}
}
