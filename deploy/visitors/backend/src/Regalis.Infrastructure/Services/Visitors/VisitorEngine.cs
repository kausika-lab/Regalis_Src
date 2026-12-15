using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Logging;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Visitors;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Entities.Visitors;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting.Analytics;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>
/// Every number and switch on the settings screen (section 12), read from MST_VisitorSetting. The defaults are the
/// document's "Built as" column (section 23); the migration seeds the same values.
/// </summary>
public sealed class VisitorConfig
{
	public static readonly Dictionary<string, string> Defaults = new()
	{
		// 12.1 What a visitor has to give
		["fields.name"] = "true",
		["fields.mobile"] = "true",
		["fields.company"] = "true",
		["fields.email"] = "false",
		["fields.photo"] = "false",
		["fields.idPhoto"] = "false",
		["fields.reason"] = "true",
		// 12.2 The code on the reception screen
		["code.refreshMinutes"] = "2",
		["code.validMinutes"] = "15",
		["code.typedFallback"] = "true",
		["code.guessLimit"] = "10",
		["code.guessWindowMinutes"] = "5",
		["code.lockMinutes"] = "60",
		// 12.3 Passes, and when the day ends
		["pass.prefix"] = "V-",
		["day.noShowAt"] = "20:00",
		["day.closeAt"] = "00:00",
		["day.amberHours"] = "3",
		["invite.maxDaysAhead"] = "60",
		["invite.maxGuests"] = "6",
		// 12.4 Meeting rooms and cabins
		["rooms.requireAttendees"] = "true",
		["rooms.cancelIfEmpty"] = "false",
		["cabins.inviteRequired"] = "true",
		["cabins.standingList"] = "false",
		["rooms.warnOverSeats"] = "true",
		["rooms.eveReminderAt"] = "18:00",
		["rooms.lateReminderHours"] = "2",
		// Who is coming: off = the step can be skipped; soft = "I don't know everyone yet" lets them pay; hard = one name besides the booker.
		["rooms.attendeesRequiredToPay"] = "soft",
		// 12.5 Messages (section 14)
		["msg.arrival"] = "true",
		["msg.noShow"] = "true",
		["msg.waiting"] = "true",
		["msg.invite"] = "true",
		["msg.attendeeReminder"] = "true",
		["msg.blocklist"] = "true",
		// 15.1 Keeping records
		["retention.months"] = "12",
		["retention.photoDays"] = "30",
		// Open questions 3 and 7
		["desk.canReject"] = "true",
		["pass.wifiLine"] = "Ask at the desk",
		["public.subtitle"] = "2nd floor - Bengaluru",
		["public.baseUrl"] = "",
		["attendees.sinceUtc"] = ""
	};

	/// <summary>Shown but not changeable: the name is always asked, the do-not-admit alert cannot be switched off (14),
	/// and three switches whose behaviour this kit does not build (README: photo / ID capture, cancelling paid bookings,
	/// standing guest lists) stay off.</summary>
	public static readonly string[] Locked = { "fields.name", "msg.blocklist", "fields.photo", "fields.idPhoto", "rooms.cancelIfEmpty", "cabins.standingList", "attendees.sinceUtc" };

	public Dictionary<string, string> Values { get; init; } = new(Defaults);

	public string Get(string key) => Values.TryGetValue(key, out string? v) && v != null ? v : Defaults.GetValueOrDefault(key) ?? string.Empty;

	public bool Bool(string key) => string.Equals(Get(key), "true", StringComparison.OrdinalIgnoreCase);

	public int Int(string key, int min, int max)
	{
		int d = int.TryParse(Defaults.GetValueOrDefault(key), NumberStyles.Integer, CultureInfo.InvariantCulture, out int x) ? x : min;
		int v = int.TryParse(Get(key), NumberStyles.Integer, CultureInfo.InvariantCulture, out int y) ? y : d;
		return Math.Clamp(v, min, max);
	}

	public TimeSpan Time(string key)
	{
		return TimeSpan.TryParseExact(Get(key), "hh\\:mm", CultureInfo.InvariantCulture, out TimeSpan t) ? t
			: TimeSpan.ParseExact(Defaults[key], "hh\\:mm", CultureInfo.InvariantCulture);
	}

	public int RefreshMinutes => Int("code.refreshMinutes", 1, 30);
	public int ValidMinutes => Int("code.validMinutes", 2, 120);
	public int AmberHours => Int("day.amberHours", 1, 24);
	public int MaxDaysAhead => Int("invite.maxDaysAhead", 1, 366);
	public int MaxGuests => Int("invite.maxGuests", 1, 20);
	public int RetentionMonths => Int("retention.months", 1, 120);
	public string Prefix => (Get("pass.prefix") ?? "V-").Trim() is { Length: > 0 and <= 6 } p ? p : "V-";
}

/// <summary>A change on the reception screen (a form submitted, a check-in): the long-poll in /stream wakes on it.</summary>
public sealed class VisitorSignal
{
	private long _version = DateTime.UtcNow.Ticks / TimeSpan.TicksPerMillisecond;
	private TaskCompletionSource _tcs = new(TaskCreationOptions.RunContinuationsAsynchronously);
	private readonly object _lock = new();

	public long Version => Interlocked.Read(ref _version);

	public void Bump()
	{
		TaskCompletionSource old;
		lock (_lock)
		{
			Interlocked.Increment(ref _version);
			old = _tcs;
			_tcs = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
		}
		old.TrySetResult();
	}

	public async Task<bool> WaitAsync(long since, TimeSpan timeout, CancellationToken ct)
	{
		Task wait;
		lock (_lock)
		{
			if (Version != since)
			{
				return true;
			}
			wait = _tcs.Task;
		}
		Task done = await Task.WhenAny(wait, Task.Delay(timeout, ct));
		return done == wait;
	}
}

/// <summary>In-memory rate limits for the public pages (5.3, 6.1, 17.1): per address and per token. One API process.</summary>
public sealed class VisitorGuard
{
	private readonly ConcurrentDictionary<string, List<DateTime>> _hits = new();
	private readonly ConcurrentDictionary<string, DateTime> _locked = new();
	private readonly ConcurrentDictionary<string, DateTime> _alerts = new();

	/// <summary>Records a hit and says whether the key is still under its limit for the window.</summary>
	public bool Allow(string key, int limit, TimeSpan window, DateTime now)
	{
		List<DateTime> list = _hits.GetOrAdd(key, _ => new List<DateTime>());
		lock (list)
		{
			list.RemoveAll(t => t < now - window);
			if (list.Count >= limit)
			{
				return false;
			}
			list.Add(now);
			return true;
		}
	}

	public int Count(string key, TimeSpan window, DateTime now)
	{
		if (!_hits.TryGetValue(key, out List<DateTime>? list))
		{
			return 0;
		}
		lock (list)
		{
			return list.Count(t => t >= now - window);
		}
	}

	public void Lock(string key, DateTime until) => _locked[key] = until;

	public bool IsLocked(string key, DateTime now) => _locked.TryGetValue(key, out DateTime until) && until > now;

	/// <summary>One do-not-admit alert per number, door and two minutes: typing the number and then saving is one attempt.</summary>
	public bool FirstAlert(string key, DateTime now)
	{
		if (_alerts.TryGetValue(key, out DateTime last) && last > now.AddMinutes(-2))
		{
			return false;
		}
		_alerts[key] = now;
		return true;
	}
}

/// <summary>What one channel answered. State is honest: "sent" means a server accepted it, "link" means a
/// click-to-chat link is ready for a person to send, never "delivered".</summary>
public record VisitorSendResult(string State, string? Link, string? Error);

public record VisitorOutgoing(string? ToEmail, string? ToMobile, string Subject, string Text, string Html);

/// <summary>A way of reaching a guest. Email and WhatsApp click-to-chat exist today; a WhatsApp Business or SMS provider
/// is a new implementation registered under the key "whatsapp" / "sms" (decision 2: no provider yet).</summary>
public interface IVisitorMessageChannel
{
	string Key { get; }
	Task<VisitorSendResult> SendAsync(VisitorOutgoing message, CancellationToken ct);
}

public sealed class VisitorEmailChannel(IReportMailer mailer) : IVisitorMessageChannel
{
	public string Key => "email";

	public async Task<VisitorSendResult> SendAsync(VisitorOutgoing m, CancellationToken ct)
	{
		if (string.IsNullOrWhiteSpace(m.ToEmail))
		{
			return new VisitorSendResult("skipped", null, "No email address.");
		}
		string? error = await mailer.SendAsync(new[] { m.ToEmail! }, m.Subject, m.Html, Array.Empty<(string, string, byte[])>(), ct);
		return error == null ? new VisitorSendResult("sent", null, null) : new VisitorSendResult("failed", null, error);
	}
}

/// <summary>wa.me click-to-chat (as in the Wi-Fi kit): nothing is sent by the server; the member taps the link.</summary>
public sealed class VisitorWhatsAppLinkChannel : IVisitorMessageChannel
{
	public string Key => "whatsapp-link";

	public Task<VisitorSendResult> SendAsync(VisitorOutgoing m, CancellationToken ct)
	{
		string digits = new string((m.ToMobile ?? string.Empty).Where(char.IsDigit).ToArray());
		if (digits.Length != 10)
		{
			return Task.FromResult(new VisitorSendResult("failed", null, "No usable mobile number."));
		}
		return Task.FromResult(new VisitorSendResult("link", $"https://wa.me/91{digits}?text={Uri.EscapeDataString(m.Text)}", null));
	}
}

/// <summary>
/// Shared by the admin, public and portal services and the jobs: settings, mobile numbers, pass numbers, rows,
/// the timeline, the do-not-admit check, and every message in section 14.
/// </summary>
public class VisitorEngine(RegalisDbContext db, IDateTimeProvider clock, VisitorSignal signal, VisitorGuard guard,
	IEnumerable<IVisitorMessageChannel> channels, IReportMailer mailer, ILogger<VisitorEngine> logger)
{
	public RegalisDbContext Db => db;
	public VisitorSignal Signal => signal;
	public VisitorGuard Guard => guard;
	public DateTime Now => clock.UtcNow;
	public static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

	private VisitorConfig? _config;

	// ---- settings ------------------------------------------------------------------------------

	public async Task<VisitorConfig> ConfigAsync(CancellationToken ct)
	{
		if (_config != null)
		{
			return _config;
		}
		List<VisitorSetting> rows = await db.Set<VisitorSetting>().AsNoTracking().ToListAsync(ct);
		Dictionary<string, string> values = new(VisitorConfig.Defaults);
		foreach (VisitorSetting r in rows)
		{
			values[r.SettingKey] = r.SettingValue ?? string.Empty;
		}
		_config = new VisitorConfig { Values = values };
		return _config;
	}

	public void ForgetConfig() => _config = null;

	public async Task SetAsync(string key, string? value, long? userId, CancellationToken ct)
	{
		VisitorSetting? row = await db.Set<VisitorSetting>().FirstOrDefaultAsync(s => s.SettingKey == key, ct);
		if (row == null)
		{
			row = new VisitorSetting { SettingKey = key };
			db.Set<VisitorSetting>().Add(row);
		}
		row.SettingValue = value;
		row.UpdatedBy = userId;
		row.UpdatedUtc = Now;
		_config = null;
	}

	// ---- clock --------------------------------------------------------------------------------

	public DateTime TodayIst => IstClock.ToIst(Now).Date;

	public static DateTime IstDate(DateTime utc) => IstClock.ToIst(utc).Date;

	/// <summary>UTC instant of midnight at the end of an IST date.</summary>
	public static DateTime EndOfIstDayUtc(DateTime istDate) => IstClock.ToUtc(istDate.Date.AddDays(1));

	public static string IstTime(DateTime utc) => IstClock.ToIst(utc).ToString("h:mm tt", Inv);

	public static string IstDateText(DateTime istDate) => istDate.ToString("d MMM yyyy", Inv);

	// ---- text helpers --------------------------------------------------------------------------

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

	/// <summary>Digits only; +91 / 0 prefixes dropped. Null when it is not a 10-digit Indian mobile (6-9 first).</summary>
	public static string? NormaliseMobile(string? raw)
	{
		string d = new string((raw ?? string.Empty).Where(char.IsDigit).ToArray());
		if (d.Length == 12 && d.StartsWith("91", StringComparison.Ordinal))
		{
			d = d.Substring(2);
		}
		else if (d.Length == 11 && d.StartsWith('0'))
		{
			d = d.Substring(1);
		}
		return d.Length == 10 && d[0] >= '6' && d[0] <= '9' ? d : null;
	}

	public static string Token(int bytes = 18) => Convert.ToBase64String(RandomNumberGenerator.GetBytes(bytes)).TrimEnd('=').Replace('+', '-').Replace('/', '_');

	public static string StateLabel(VisitState s) => s switch
	{
		VisitState.Expected => "Expected",
		VisitState.Waiting => "Waiting at reception",
		VisitState.Arrived => "In the building",
		VisitState.Departed => "Departed",
		VisitState.Unclosed => "Never checked out",
		VisitState.NoShow => "Did not turn up",
		VisitState.Cancelled => "Cancelled",
		VisitState.Refused => "Turned away",
		_ => "Unknown"
	};

	public static string PurposeLabel(VisitPurpose p) => p switch
	{
		VisitPurpose.Meeting => "Meeting",
		VisitPurpose.Interview => "Interview",
		VisitPurpose.Delivery => "Delivery",
		VisitPurpose.Vendor => "Vendor",
		VisitPurpose.Maintenance => "Maintenance",
		VisitPurpose.Personal => "Personal",
		VisitPurpose.Other => "Other",
		_ => "Other"
	};

	public static string ViaLabel(VisitRegisteredVia v) => v switch
	{
		VisitRegisteredVia.Desk => "Typed at the desk",
		VisitRegisteredVia.SelfScan => "Scanned the QR",
		VisitRegisteredVia.Attendees => "Attendee list",
		VisitRegisteredVia.Invitation => "Cabin invitation",
		_ => "Unknown"
	};

	public static bool IsFinal(VisitState s) => s is VisitState.Departed or VisitState.Unclosed or VisitState.NoShow or VisitState.Cancelled or VisitState.Refused;

	public static VisitPurpose Purpose(byte p, bool walkIn)
	{
		if (!Enum.IsDefined(typeof(VisitPurpose), p))
		{
			throw new BusinessRuleException(walkIn ? "Please tap one of the five." : "Pick a reason for the visit.", "VISITOR_PURPOSE");
		}
		VisitPurpose v = (VisitPurpose)p;
		if (walkIn && v is VisitPurpose.Maintenance or VisitPurpose.Personal)
		{
			throw new BusinessRuleException("Please tap one of the five.", "VISITOR_PURPOSE");
		}
		return v;
	}

	public static List<VisitorPurposeDto> Purposes(bool walkIn) => Enum.GetValues<VisitPurpose>()
		.Where(p => !walkIn || p is not (VisitPurpose.Maintenance or VisitPurpose.Personal))
		.Select(p => new VisitorPurposeDto((byte)p, PurposeLabel(p))).ToList();

	public async Task<string> PortalBaseAsync(CancellationToken ct)
	{
		VisitorConfig cfg = await ConfigAsync(ct);
		string own = cfg.Get("public.baseUrl").Trim();
		if (own.Length > 0)
		{
			return own.TrimEnd('/');
		}
		Dictionary<string, string> s = await db.AppSettings.AsNoTracking()
			.Where(a => a.SettingKey == "Notifications.CustomerEmailPortalUrl" || a.SettingKey == "Quotation.PortalBaseUrl")
			.ToDictionaryAsync(a => a.SettingKey, a => a.SettingValue ?? "", ct);
		string url = s.GetValueOrDefault("Notifications.CustomerEmailPortalUrl") is { Length: > 0 } a ? a
			: s.GetValueOrDefault("Quotation.PortalBaseUrl") is { Length: > 0 } b ? b : "https://myregalis.com";
		return url.TrimEnd('/');
	}

	public async Task<int> DefaultLocationIdAsync(CancellationToken ct, long? memberId = null)
	{
		if (memberId.HasValue)
		{
			int? own = await db.Users.AsNoTracking().Where(u => u.UserId == memberId.Value).Select(u => u.DefaultLocationId).FirstOrDefaultAsync(ct);
			if (own.HasValue)
			{
				return own.Value;
			}
		}
		return await db.Locations.AsNoTracking().OrderByDescending(l => l.IsDefault).ThenBy(l => l.LocationId).Select(l => l.LocationId).FirstOrDefaultAsync(ct);
	}

	// ---- members (hosts) -----------------------------------------------------------------------

	/// <summary>A current member: an active, not deleted customer account (20: "a visitor can only name a current member").</summary>
	public IQueryable<User> Members() => db.Users.AsNoTracking()
		.Where(u => u.UserType == UserType.Customer && u.Status == UserStatus.Active && u.IsActive);

	public async Task<User> MemberAsync(long id, CancellationToken ct) =>
		await Members().FirstOrDefaultAsync(u => u.UserId == id, ct) ?? throw new BusinessRuleException("That member cannot be chosen as a host.", "VISITOR_HOST");

	/// <summary>Where a member sits: the cabin or desk booking running now, with its floor.</summary>
	public async Task<Dictionary<long, string>> WhereAsync(IEnumerable<long> memberIds, CancellationToken ct)
	{
		List<long> ids = memberIds.Distinct().ToList();
		if (ids.Count == 0)
		{
			return new();
		}
		DateTime now = Now;
		var rows = await (from b in db.Bookings.AsNoTracking()
			join w in db.Workspaces.AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			join t in db.WorkspaceTypes.AsNoTracking() on w.WorkspaceTypeId equals t.WorkspaceTypeId
			where ids.Contains(b.CustomerId) && (b.Status == BookingStatus.Confirmed || b.Status == BookingStatus.CheckedIn)
				&& b.StartUtc <= now && now < b.EndUtc && (t.TypeCode == "CABIN" || t.TypeCode == "DESK")
			orderby t.TypeCode, b.StartUtc descending
			select new { b.CustomerId, w.WorkspaceName, w.FloorNumber, t.TypeCode }).ToListAsync(ct);
		Dictionary<long, string> map = new();
		foreach (var r in rows)
		{
			if (!map.ContainsKey(r.CustomerId))
			{
				map[r.CustomerId] = r.WorkspaceName + (string.IsNullOrWhiteSpace(r.FloorNumber) ? "" : $" · floor {r.FloorNumber}");
			}
		}
		return map;
	}

	/// <summary>Attendance today says the member is in (open question 6: an attendance source exists).</summary>
	public async Task<bool> InBuildingAsync(long memberId, CancellationToken ct)
	{
		DateTime today = TodayIst;
		DateOnly todayDate = DateOnly.FromDateTime(today);
		return await db.Attendances.AsNoTracking().AnyAsync(a => a.UserId == memberId && a.Status == AttendanceStatus.CheckedIn && a.CheckOutUtc == null
			&& a.CheckInUtc >= IstClock.ToUtc(today), ct);
	}

	// ---- the timeline --------------------------------------------------------------------------

	public void Event(long? visitId, string kind, long? byUser, string? byLabel, string? detail = null, string? field = null, string? oldValue = null, string? newValue = null, long? byMember = null)
	{
		db.Set<VisitorEvent>().Add(new VisitorEvent
		{
			VisitId = visitId,
			Kind = kind,
			AtUtc = Now,
			ByUserId = byUser,
			ByMemberId = byMember,
			ByLabel = Clip(byLabel, 120),
			Detail = Clip(detail, 1000),
			Field = field,
			OldValue = Clip(oldValue, 400),
			NewValue = Clip(newValue, 400)
		});
	}

	public static string EventLabel(string kind) => kind switch
	{
		"registered" => "Registered",
		"added_to_list" => "Added to the attendee list",
		"invitation_sent" => "Invitation prepared",
		"invitation_opened" => "Invitation opened",
		"invitation_confirmed" => "Invitation confirmed",
		"invitation_corrected" => "Guest corrected their details",
		"invitation_declined" => "Guest cannot make it",
		"checked_in" => "Checked in",
		"checked_in_again" => "Checked in again",
		"checked_out" => "Checked out",
		"closed_unclosed" => "Closed at midnight, never checked out",
		"closed_not_checked_in" => "Turned away at the close: not checked in by end of day",
		"no_show" => "Did not turn up",
		"cancelled" => "Cancelled",
		"refused" => "Turned away",
		"edited" => "Edited",
		"host_message" => "Host messaged",
		"joined" => "Filled the form again",
		"stripped" => "Personal details removed",
		"opted_out" => "Asked not to be messaged",
		"blocklist_alert" => "Do-not-admit match",
		_ => kind
	};

	// ---- people and visits -----------------------------------------------------------------------

	/// <summary>Finds or adds the person by mobile number; the latest name, company and email win (16.1).</summary>
	public async Task<Visitor> PersonAsync(string mobile, string name, string? company, string? email, CancellationToken ct)
	{
		Visitor? v = db.ChangeTracker.Entries<Visitor>().Select(e => e.Entity).FirstOrDefault(x => x.MobileNumber == mobile)
			?? await db.Set<Visitor>().FirstOrDefaultAsync(x => x.MobileNumber == mobile, ct);
		if (v == null)
		{
			v = new Visitor { MobileNumber = mobile, FirstSeenUtc = Now };
			db.Set<Visitor>().Add(v);
		}
		v.FullName = name;
		v.Company = company;
		if (email != null)
		{
			v.Email = email;
		}
		v.LastSeenUtc = Now;
		v.VisitCount += 1;
		v.AnonymisedUtc = null;
		if (v.VisitorId == 0)
		{
			if (db.ChangeTracker.Entries<VisitorVisit>().Any(e => e.State == EntityState.Added))
			{
				throw new InvalidOperationException("Add every person before the first new visit.");
			}
			await db.SaveChangesAsync(ct);
		}
		return v;
	}

	public VisitorVisit NewVisit(Visitor person, int locationId, VisitRegisteredVia via, VisitState state, VisitHostKind hostKind, long? hostId, VisitPurpose purpose, DateTime visitDate)
	{
		VisitorVisit v = new VisitorVisit
		{
			LocationId = locationId,
			VisitorId = person.VisitorId,
			VisitorName = person.FullName,
			VisitorMobile = person.MobileNumber,
			VisitorCompany = person.Company,
			VisitorEmail = person.Email,
			RegisteredVia = via,
			State = state,
			HostKind = hostKind,
			HostMemberId = hostKind == VisitHostKind.FrontDesk ? null : hostId,
			Purpose = purpose,
			VisitDate = visitDate.Date,
			PassToken = Token(),
			CreatedUtc = Now,
			UpdatedUtc = Now
		};
		db.Set<VisitorVisit>().Add(v);
		return v;
	}

	/// <summary>
	/// Saves new visits with their pass numbers (16.4: issued at creation). Numbers restart every IST month; the unique
	/// index (PassMonth, PassSeq) settles a race between two desks and the loop takes the next number.
	/// </summary>
	public async Task SaveAsync(CancellationToken ct)
	{
		List<VisitorVisit> fresh = db.ChangeTracker.Entries<VisitorVisit>().Where(e => e.State == EntityState.Added).Select(e => e.Entity).ToList();
		VisitorConfig cfg = await ConfigAsync(ct);
		for (int attempt = 0; ; attempt++)
		{
			if (fresh.Count > 0)
			{
				DateTime ist = IstClock.ToIst(Now);
				int month = ist.Year * 100 + ist.Month;
				int max = await db.Set<VisitorVisit>().AsNoTracking().Where(v => v.PassMonth == month).MaxAsync(v => (int?)v.PassSeq, ct) ?? 0;
				foreach (VisitorVisit v in fresh)
				{
					v.PassMonth = month;
					v.PassSeq = ++max;
					v.Code = cfg.Prefix + max.ToString(max < 10000 ? "D4" : "D", Inv);
				}
			}
			try
			{
				await db.SaveChangesAsync(ct);
				break;
			}
			catch (DbUpdateException ex) when (attempt < 6 && fresh.Count > 0 && (ex.InnerException?.Message ?? "").Contains("PassMonth", StringComparison.Ordinal))
			{
				logger.LogInformation("Visitor pass number taken by another desk; taking the next one");
			}
		}
	}

	// ---- rows ----------------------------------------------------------------------------------

	public async Task<List<VisitorRowDto>> RowsAsync(List<VisitorVisit> visits, CancellationToken ct, bool withWhere = true)
	{
		if (visits.Count == 0)
		{
			return new();
		}
		List<long> userIds = visits.Select(v => v.HostMemberId).Concat(visits.Select(v => v.RegisteredByUserId)).Concat(visits.Select(v => v.RegisteredByMemberId))
			.Concat(visits.Select(v => v.ArrivedByUserId)).Where(x => x.HasValue).Select(x => x!.Value).Distinct().ToList();
		Dictionary<long, string> names = await db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => userIds.Contains(u.UserId))
			.ToDictionaryAsync(u => u.UserId, u => u.FullName, ct);
		List<long> bookingIds = visits.Where(v => v.BookingId.HasValue).Select(v => v.BookingId!.Value).Distinct().ToList();
		var rooms = await (from b in db.Bookings.IgnoreQueryFilters().AsNoTracking()
			join w in db.Workspaces.IgnoreQueryFilters().AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
			where bookingIds.Contains(b.BookingId)
			select new { b.BookingId, b.BookingNumber, w.WorkspaceName, w.Capacity }).ToDictionaryAsync(x => x.BookingId, ct);
		Dictionary<long, int> named = await AttendeeCountsAsync(bookingIds, ct);
		Dictionary<long, string> where = withWhere
			? await WhereAsync(visits.Where(v => v.HostKind == VisitHostKind.Member && v.HostMemberId.HasValue).Select(v => v.HostMemberId!.Value), ct)
			: new();
		return visits.Select(v =>
		{
			string host = v.HostKind == VisitHostKind.FrontDesk ? "Front desk" : names.GetValueOrDefault(v.HostMemberId ?? 0) ?? (v.HostMemberId.HasValue ? "Member" : "Not chosen");
			string? hostWhere = null;
			string? room = null;
			string? bookedBy = null;
			string? attendeeInfo = null;
			string? bookingNumber = null;
			if (v.BookingId.HasValue && rooms.TryGetValue(v.BookingId.Value, out var r))
			{
				room = r.WorkspaceName;
				bookingNumber = r.BookingNumber;
				bookedBy = host;
				host = "Meeting room — " + r.WorkspaceName;
				hostWhere = "Booked by " + bookedBy;
				attendeeInfo = $"{named.GetValueOrDefault(v.BookingId.Value)} of {Math.Max(r.Capacity, 1)}";
			}
			else if (v.HostKind == VisitHostKind.FrontDesk)
			{
				hostWhere = v.RegisteredVia == VisitRegisteredVia.Desk ? "Assigned by you" : null;
			}
			else if (v.HostMemberId.HasValue)
			{
				hostWhere = where.GetValueOrDefault(v.HostMemberId.Value);
			}
			string by = v.RegisteredVia switch
			{
				VisitRegisteredVia.Desk => "Typed by " + (names.GetValueOrDefault(v.RegisteredByUserId ?? 0) ?? "the desk"),
				VisitRegisteredVia.SelfScan => "Self-registered",
				VisitRegisteredVia.Attendees => "Attendee list",
				VisitRegisteredVia.Invitation => "Invited by " + (names.GetValueOrDefault(v.RegisteredByMemberId ?? 0) ?? "the member"),
				_ => ""
			};
			bool anon = v.AnonymisedUtc.HasValue;
			return new VisitorRowDto(v.VisitId, v.Code, (byte)v.State, StateLabel(v.State), anon ? "Name removed" : v.VisitorName,
				anon ? null : v.VisitorMobile, anon ? null : v.VisitorCompany, anon ? null : v.VisitorEmail,
				(byte)v.HostKind, v.HostMemberId, host, hostWhere, v.BookingId, room, bookedBy,
				(byte)v.Purpose, PurposeLabel(v.Purpose), (byte)v.RegisteredVia, ViaLabel(v.RegisteredVia), by,
				v.CreatedUtc, v.VisitDate, v.ExpectedUtc, v.ExpectedUntilUtc, v.ArrivedUtc, v.ArrivedByUserId.HasValue ? names.GetValueOrDefault(v.ArrivedByUserId.Value) : null,
				v.DepartedUtc, v.NeverCheckedOut, anon ? null : v.DeskNote, v.RejectReason, anon, attendeeInfo, bookingNumber);
		}).ToList();
	}

	/// <summary>Named people per booking: the person who booked plus every attendee row still on the list.</summary>
	public async Task<Dictionary<long, int>> AttendeeCountsAsync(List<long> bookingIds, CancellationToken ct)
	{
		if (bookingIds.Count == 0)
		{
			return new();
		}
		Dictionary<long, int> rows = await db.Set<BookingAttendee>().AsNoTracking().Where(a => bookingIds.Contains(a.BookingId) && a.RemovedUtc == null && a.Kind != BookingAttendeeKind.ToFollow)
			.GroupBy(a => a.BookingId).Select(g => new { g.Key, N = g.Count() }).ToDictionaryAsync(x => x.Key, x => x.N, ct);
		return bookingIds.ToDictionary(id => id, id => rows.GetValueOrDefault(id) + 1);
	}

	// ---- do not admit (4.5, 12.5) ----------------------------------------------------------------

	public async Task<bool> BlockedAsync(string mobile, CancellationToken ct) =>
		await db.Set<VisitorDoNotAdmit>().AsNoTracking().AnyAsync(b => b.MobileNumber == mobile && b.RemovedUtc == null, ct);

	/// <summary>Quietly tells the owner and managers (email; cannot be switched off). Saved with the caller's SaveChanges.</summary>
	public async Task BlockAlertAsync(string mobile, string door, CancellationToken ct)
	{
		if (!guard.FirstAlert(mobile + "|" + door, Now))
		{
			return;
		}
		Event(null, "blocklist_alert", null, door, $"A do-not-admit number ({mobile}) was tried at {door} at {IstTime(Now)} IST.", newValue: mobile);
		await db.SaveChangesAsync(ct);
		List<string> to = await RecipientsAsync(ct);
		string html = $"<div style=\"font-family:Arial,sans-serif;max-width:560px;color:#241F19\"><p><b>Somebody tried to register and could not.</b></p>" +
			$"<p>Mobile number: {H(mobile)}<br/>When: {H(IstDateText(TodayIst))}, {H(IstTime(Now))} IST<br/>Where: {H(door)}</p>" +
			"<p style=\"color:#8C8272;font-size:12px\">The number is on the do-not-admit list. Nothing was said to the person or the member. Regalis WorkSpace, Visitors.</p></div>";
		string? error = to.Count == 0 ? "No owner or manager has an email address." : await mailer.SendAsync(to, "Regalis — a do-not-admit number was tried", html, Array.Empty<(string, string, byte[])>(), ct);
		if (error != null)
		{
			logger.LogWarning("Do-not-admit alert not emailed: {Reason}", error);
		}
	}

	/// <summary>Owner and managers: the ADMIN and MANAGER roles, plus anybody given VISITOR.BLOCKLIST.</summary>
	public async Task<List<string>> RecipientsAsync(CancellationToken ct)
	{
		List<long> byRole = await (from ur in db.UserRoles.AsNoTracking()
			join r in db.Roles.AsNoTracking() on ur.RoleId equals r.RoleId
			where r.RoleCode == "ADMIN" || r.RoleCode == "MANAGER"
			select ur.UserId).ToListAsync(ct);
		List<long> byPerm = await (from ur in db.UserRoles.AsNoTracking()
			join rp in db.RolePermissions.AsNoTracking() on ur.RoleId equals rp.RoleId
			join p in db.Permissions.AsNoTracking() on rp.PermissionId equals p.PermissionId
			where p.PermissionCode == "VISITOR.BLOCKLIST"
			select ur.UserId).ToListAsync(ct);
		List<long> ids = byRole.Concat(byPerm).Distinct().ToList();
		return await db.Users.AsNoTracking().Where(u => ids.Contains(u.UserId) && u.UserType != UserType.Customer && u.Status == UserStatus.Active && u.IsActive && u.Email != null && u.Email != "")
			.Select(u => u.Email!).Distinct().ToListAsync(ct);
	}

	// ---- messages to members (in-app; the existing customer-notification email job follows it) -----

	public void MemberNotice(long memberId, string title, string message, long visitId, string? route = null, NotificationPriority priority = NotificationPriority.Normal)
	{
		db.Notifications.Add(new Notification
		{
			UserId = memberId,
			Audience = NotificationAudience.SingleUser,
			Title = Clip(title, 200) ?? title,
			Message = Clip(message, 1000) ?? message,
			Category = NotificationCategory.CheckInOut,
			Priority = priority,
			ReferenceType = "VisitorVisit",
			ReferenceId = visitId,
			ActionLabel = route == null ? null : "Open Visitors",
			ActionRoute = route,
			SentUtc = Now
		});
	}

	/// <summary>14.2: "Arjun Pillai from Kestrel Pvt Ltd is at reception to see you. Pass V-0394." No link.</summary>
	public static string ArrivalText(VisitorVisit v) =>
		$"{v.VisitorName}{(string.IsNullOrWhiteSpace(v.VisitorCompany) ? "" : " from " + v.VisitorCompany)} is at reception to see you. Pass {v.Code}.";

	/// <summary>The host message on check-in (or resend). Front desk has no mobile, so nothing is sent (4.2).</summary>
	public async Task<bool> HostArrivalAsync(VisitorVisit v, long? byUser, string? byLabel, bool resend, CancellationToken ct)
	{
		VisitorConfig cfg = await ConfigAsync(ct);
		if (!cfg.Bool("msg.arrival") || v.HostKind == VisitHostKind.FrontDesk || !v.HostMemberId.HasValue)
		{
			return false;
		}
		string text = ArrivalText(v);
		MemberNotice(v.HostMemberId.Value, "Your guest has arrived", text, v.VisitId, null, NotificationPriority.High);
		Event(v.VisitId, "host_message", byUser, byLabel, text, newValue: resend ? "resend" : "arrival");
		return true;
	}

	// ---- invitations (doors 3 and 4) -------------------------------------------------------------

	public async Task<VisitorInvitation> InvitationAsync(VisitorVisit v, string channel, bool emailToo, CancellationToken ct)
	{
		VisitorInvitation inv = new VisitorInvitation
		{
			VisitId = v.VisitId,
			Token = Token(),
			Channel = channel == "none" ? "none" : "whatsapp",
			EmailToo = emailToo && !string.IsNullOrWhiteSpace(v.VisitorEmail),
			CreatedUtc = Now
		};
		db.Set<VisitorInvitation>().Add(inv);
		await Task.CompletedTask;
		return inv;
	}

	/// <summary>
	/// Sends (or prepares) the invitation: email when asked for, and a click-to-chat link for the member's own WhatsApp.
	/// Returns the link. Nothing is sent to a number that opted out (15.3) or with "Do not send anything".
	/// </summary>
	public async Task<(string? Link, string? EmailState, bool OptedOut)> SendInvitationAsync(VisitorVisit v, VisitorInvitation inv, string hostName, CancellationToken ct)
	{
		VisitorConfig cfg = await ConfigAsync(ct);
		Visitor? person = await db.Set<Visitor>().FirstOrDefaultAsync(p => p.VisitorId == v.VisitorId, ct);
		if (person?.OptedOutUtc != null)
		{
			inv.EmailState = "opted_out";
			Event(v.VisitId, "invitation_sent", null, hostName, "Not sent: this person asked not to be messaged.");
			return (null, "opted_out", true);
		}
		if (!cfg.Bool("msg.invite") || inv.Channel == "none")
		{
			Event(v.VisitId, "invitation_sent", null, hostName, inv.Channel == "none" ? "The member chose to send nothing." : "Invitation messages are switched off.");
			return (null, null, false);
		}
		string where = await WhereTextAsync(v, ct);
		string url = await PortalBaseAsync(ct) + "/i/" + inv.Token;
		string when = (v.ExpectedUtc.HasValue ? IstClock.ToIst(v.ExpectedUtc.Value).ToString("dddd d MMMM, h:mm tt", Inv) : IstDateText(v.VisitDate));
		string text = $"{hostName} is expecting you at Regalis WorkSpace on {when}. {where}. Pass {v.Code}. Details: {url}";
		string html = $"<div style=\"font-family:Arial,sans-serif;max-width:560px;color:#241F19\"><p>Dear {H(v.VisitorName)},</p>" +
			$"<p><b>{H(hostName)}</b> is expecting you at Regalis WorkSpace on <b>{H(when)}</b>.</p><p>{H(where)}. Your pass number is <b>{H(v.Code)}</b>.</p>" +
			$"<p><a href=\"{H(url)}\" style=\"display:inline-block;background:#C9A227;color:#0B0B0D;text-decoration:none;font-weight:bold;padding:10px 18px;border-radius:8px\">Open the invitation</a></p>" +
			"<p style=\"color:#8C8272;font-size:12px\">This is not a key: you are inside the building only once someone at the desk has checked you in.</p></div>";
		VisitorOutgoing msg = new VisitorOutgoing(v.VisitorEmail, v.VisitorMobile, $"{hostName} is expecting you at Regalis WorkSpace", text, html);
		string? link = null;
		string? emailState = null;
		List<string> done = new();
		IVisitorMessageChannel? wa = channels.FirstOrDefault(c => c.Key == "whatsapp") ?? channels.FirstOrDefault(c => c.Key == "whatsapp-link");
		if (wa != null)
		{
			VisitorSendResult r = await wa.SendAsync(msg, ct);
			if (r.State == "link")
			{
				link = r.Link;
				inv.LinkPreparedUtc = Now;
				done.Add("WhatsApp link ready for the member to send");
			}
			else if (r.State == "sent")
			{
				done.Add("WhatsApp accepted by the provider");
			}
			else
			{
				inv.FailureReason = Clip(r.Error, 400);
				done.Add("WhatsApp: " + r.Error);
			}
		}
		if (inv.EmailToo)
		{
			IVisitorMessageChannel? email = channels.FirstOrDefault(c => c.Key == "email");
			if (email != null)
			{
				VisitorSendResult r = await email.SendAsync(msg, ct);
				emailState = r.State;
				inv.EmailState = r.State;
				if (r.State == "sent")
				{
					inv.EmailSentUtc = Now;
					done.Add("email accepted by the mail server");
				}
				else
				{
					inv.FailureReason = Clip(r.Error, 400);
					done.Add("email failed: " + r.Error);
				}
			}
		}
		inv.SendCount += 1;
		inv.LastSentUtc = Now;
		Event(v.VisitId, "invitation_sent", null, hostName, string.Join("; ", done));
		return (link, emailState, false);
	}

	/// <summary>The click-to-chat link for an existing invitation (portal lists show it; nothing is recorded).</summary>
	public async Task<string?> WhatsAppLinkAsync(VisitorVisit v, VisitorInvitation inv, string hostName, CancellationToken ct)
	{
		if (inv.Channel == "none" || string.IsNullOrWhiteSpace(v.VisitorMobile))
		{
			return null;
		}
		string where = await WhereTextAsync(v, ct);
		string url = await PortalBaseAsync(ct) + "/i/" + inv.Token;
		string when = v.ExpectedUtc.HasValue ? IstClock.ToIst(v.ExpectedUtc.Value).ToString("dddd d MMMM, h:mm tt", Inv) : IstDateText(v.VisitDate);
		VisitorSendResult r = await new VisitorWhatsAppLinkChannel().SendAsync(new VisitorOutgoing(null, v.VisitorMobile,
			"", $"{hostName} is expecting you at Regalis WorkSpace on {when}. {where}. Pass {v.Code}. Details: {url}", ""), ct);
		return r.Link;
	}

	/// <summary>"Cabin C-204, 2nd floor, ask at reception" (6.3): the room for a meeting, else the host's cabin or desk.</summary>
	public async Task<string> WhereTextAsync(VisitorVisit v, CancellationToken ct)
	{
		if (v.BookingId.HasValue)
		{
			var room = await (from b in db.Bookings.AsNoTracking()
				join w in db.Workspaces.AsNoTracking() on b.WorkspaceId equals w.WorkspaceId
				where b.BookingId == v.BookingId.Value
				select new { w.WorkspaceName, w.FloorNumber }).FirstOrDefaultAsync(ct);
			if (room != null)
			{
				return room.WorkspaceName + (string.IsNullOrWhiteSpace(room.FloorNumber) ? "" : $", floor {room.FloorNumber}") + ", ask at reception";
			}
		}
		if (v.HostMemberId.HasValue)
		{
			string? w = (await WhereAsync(new[] { v.HostMemberId.Value }, ct)).GetValueOrDefault(v.HostMemberId.Value);
			if (w != null)
			{
				return w + ", ask at reception";
			}
		}
		return "Ask at reception";
	}

	public static VisitorInvitationStateDto? InvitationState(VisitorInvitation? inv)
	{
		if (inv == null)
		{
			return null;
		}
		(string state, string label) = inv switch
		{
			{ DeclinedUtc: not null } => ("declined", "Cannot make it"),
			{ ConfirmedUtc: not null } => ("confirmed", "Opened and confirmed"),
			{ OpenedUtc: not null } => ("opened", "Opened"),
			{ EmailState: "opted_out" } => ("opted_out", "Asked not to be messaged"),
			{ Channel: "none" } => ("none", "Nothing sent — you are passing it on"),
			{ EmailState: "sent" } => ("sent", "Emailed, not opened"),
			{ EmailState: "failed", LinkPreparedUtc: null } => ("failed", "Could not be delivered"),
			{ LinkPreparedUtc: not null } => ("link", "WhatsApp link ready — not opened"),
			_ => ("failed", "Could not be delivered")
		};
		return new VisitorInvitationStateDto(state, label, inv.Channel, inv.EmailState, inv.OpenedUtc, inv.ConfirmedUtc, inv.DeclinedUtc, inv.SendCount, inv.LastSentUtc);
	}
}
