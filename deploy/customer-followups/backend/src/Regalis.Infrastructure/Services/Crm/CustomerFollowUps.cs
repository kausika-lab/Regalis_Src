using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Metadata.Builders;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Crm;
using Regalis.Application.Crm.CustomerFollowUps;
using Regalis.Domain.Common;
using Regalis.Domain.Entities.Crm;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Crm;

// customer-followups kit (16 Dec 2026): follow-ups for an existing customer, kept apart from CRM leads (user decision,
// 16 Dec 2026). Same rules as a lead follow-up: a date and time not in the past, what to do, call or email, an owner
// (someone else only with CRM.LEAD.ASSIGN); Done needs the outcome (spoke, no answer, left a message, sent an email,
// other) and may set the next one. Unlike a lead, a customer may be left with no next follow-up.

/// <summary>TRN_CrmCustomerFollowUp: one follow-up for a customer (MST_User, UserType Customer).</summary>
public class CrmCustomerFollowUp : IAuditableEntity
{
	public long CustomerFollowUpId { get; set; }
	public long CustomerId { get; set; }
	public DateTime DueUtc { get; set; }
	public string WhatToDo { get; set; } = string.Empty;
	public string Kind { get; set; } = "call";
	public long? OwnerUserId { get; set; }
	public bool IsDone { get; set; }
	public string? Outcome { get; set; }
	public DateTime? DoneUtc { get; set; }
	public long? DoneByUserId { get; set; }
	public DateTime? RemindedUtc { get; set; }
	public long? CreatedBy { get; set; }
	public DateTime CreatedDate { get; set; }
	public long? ModifiedBy { get; set; }
	public DateTime? ModifiedDate { get; set; }
}

public class CrmCustomerFollowUpConfiguration : IEntityTypeConfiguration<CrmCustomerFollowUp>
{
	public void Configure(EntityTypeBuilder<CrmCustomerFollowUp> b)
	{
		b.ToTable("TRN_CrmCustomerFollowUp");
		b.HasKey(x => x.CustomerFollowUpId);
		b.Property(x => x.WhatToDo).HasMaxLength(500).IsRequired();
		b.Property(x => x.Kind).HasMaxLength(10).IsRequired();
		b.Property(x => x.Outcome).HasMaxLength(500);
		b.HasIndex(x => new { x.IsDone, x.DueUtc }).HasDatabaseName("IX_CrmCustomerFollowUp_Due");
		b.HasIndex(x => x.CustomerId).HasDatabaseName("IX_CrmCustomerFollowUp_Customer");
	}
}

public class CustomerFollowUpService(RegalisDbContext db, ICurrentUser currentUser, IDateTimeProvider clock) : ICustomerFollowUpService
{
	private static readonly Dictionary<string, string> Outcomes = new(StringComparer.OrdinalIgnoreCase)
	{
		["spoke"] = "Spoke to them",
		["no-answer"] = "No answer",
		["left-message"] = "Left a message",
		["sent-email"] = "Sent an email",
		["other"] = "Other"
	};

	private DateTime Now => clock.UtcNow;
	private long Me => currentUser.UserId;
	private bool CanViewAll => currentUser.HasPermission("CRM.LEAD.VIEWALL");
	private bool CanAssign => currentUser.HasPermission("CRM.LEAD.ASSIGN");

	private void EnsureStaff()
	{
		if (!currentUser.IsAuthenticated || currentUser.UserType == UserType.Customer) throw new ForbiddenException();
	}

	private async Task<User> RequireCustomerAsync(long customerId, CancellationToken ct)
	{
		User? u = await db.Users.AsNoTracking().FirstOrDefaultAsync(x => x.UserId == customerId, ct);
		if (u == null || u.UserType != UserType.Customer) throw new NotFoundException("Customer", customerId);
		return u;
	}

	private void Validate(DateTime? due, string? what)
	{
		if (!due.HasValue) throw new BusinessRuleException("Set the date and time of the follow-up.");
		if (due.Value < Now.AddMinutes(-5.0)) throw new BusinessRuleException("The follow-up cannot be in the past.");
		if (string.IsNullOrWhiteSpace(what)) throw new BusinessRuleException("Say what needs to be done, so whoever picks it up knows.");
		if (what.Trim().Length > 500) throw new BusinessRuleException("Keep what needs to be done to 500 characters.");
	}

	private static string KindOf(string? kind) => string.Equals(kind, "email", StringComparison.OrdinalIgnoreCase) ? "email" : "call";

	private async Task<long> OwnerAsync(long? requested, CancellationToken ct)
	{
		long owner = requested ?? Me;
		if (owner != Me && !CanAssign) throw new ForbiddenException("Only a manager can set a follow-up for someone else.");
		if (owner != Me && !await db.Users.AsNoTracking().AnyAsync(u => u.UserId == owner && u.UserType != UserType.Customer && u.IsActive, ct))
			throw new BusinessRuleException("Choose an active staff member as the owner.");
		return owner;
	}

	public async Task<CustomerFollowUpsDto> GetAsync(long customerId, CancellationToken ct = default)
	{
		EnsureStaff();
		User customer = await RequireCustomerAsync(customerId, ct);
		List<CrmCustomerFollowUp> rows = await db.Set<CrmCustomerFollowUp>().AsNoTracking()
			.Where(f => f.CustomerId == customerId).ToListAsync(ct);
		Dictionary<long, string> names = await NamesAsync(rows.SelectMany(f => new[] { f.OwnerUserId, f.DoneByUserId, f.CreatedBy }), ct);
		List<CustomerFollowUpDto> dtos = rows.Select(f => Dto(f, customer.FullName, customer.CompanyName, names)).ToList();

		// The customer's history as a lead: linked on conversion, or the same email or mobile.
		string? email = CrmText.NormaliseEmail(customer.Email);
		string mobile = CrmText.NormaliseMobile(customer.MobileNumber);
		List<CrmLead> leads = await db.Set<CrmLead>().AsNoTracking()
			.Where(l => l.CustomerId == customerId || (email != null && l.EmailNormalised == email) || (mobile != "" && l.MobileNormalised == mobile))
			.OrderByDescending(l => l.CreatedDate).Take(20).ToListAsync(ct);
		List<long> leadIds = leads.Select(l => l.LeadId).ToList();
		List<CrmFollowUp> leadFollow = await db.Set<CrmFollowUp>().AsNoTracking().Where(f => leadIds.Contains(f.LeadId)).OrderByDescending(f => f.DueUtc).ToListAsync(ct);
		Dictionary<int, (string Name, bool Closed)> statuses = await db.Set<CrmStatus>().AsNoTracking()
			.ToDictionaryAsync(s => s.StatusId, s => (s.Name, s.IsClosed), ct);
		Dictionary<long, string> leadNames = await NamesAsync(leadFollow.Select(f => f.OwnerUserId), ct);
		List<CustomerLeadHistoryDto> history = leads.Select(l => new CustomerLeadHistoryDto(
			l.LeadId, l.LeadNumber, l.Name,
			statuses.TryGetValue(l.StatusId, out var s) ? s.Name : "?",
			l.ClosedUtc.HasValue, l.CreatedDate,
			leadFollow.Where(f => f.LeadId == l.LeadId).Select(f => new CustomerLeadFollowUpDto(f.DueUtc, f.WhatToDo, f.Kind, f.IsDone, f.Outcome,
				f.OwnerUserId.HasValue && leadNames.TryGetValue(f.OwnerUserId.Value, out var n) ? n : null)).ToList())).ToList();

		return new CustomerFollowUpsDto(
			new CustomerFollowUpCustomerDto(customer.UserId, customer.FullName, customer.Email, string.IsNullOrWhiteSpace(customer.MobileNumber) ? null : customer.MobileNumber,
				customer.CompanyName, (byte)customer.Status, customer.CreatedDate),
			dtos.Where(d => !d.IsDone).OrderBy(d => d.DueUtc).ToList(),
			dtos.Where(d => d.IsDone).OrderByDescending(d => d.DoneUtc).ToList(),
			history);
	}

	public async Task<CustomerFollowUpsDto> AddAsync(long customerId, CrmFollowUpRequest r, CancellationToken ct = default)
	{
		EnsureStaff();
		await RequireCustomerAsync(customerId, ct);
		Validate(r.DueUtc, r.WhatToDo);
		long owner = await OwnerAsync(r.OwnerUserId, ct);
		db.Set<CrmCustomerFollowUp>().Add(new CrmCustomerFollowUp
		{
			CustomerId = customerId,
			DueUtc = r.DueUtc!.Value,
			WhatToDo = r.WhatToDo!.Trim(),
			Kind = KindOf(r.Kind),
			OwnerUserId = owner
		});
		await db.SaveChangesAsync(ct);
		return await GetAsync(customerId, ct);
	}

	public async Task<CustomerFollowUpsDto> DoneAsync(long followUpId, CrmFollowUpDoneRequest r, CancellationToken ct = default)
	{
		EnsureStaff();
		CrmCustomerFollowUp f = await db.Set<CrmCustomerFollowUp>().FirstOrDefaultAsync(x => x.CustomerFollowUpId == followUpId, ct)
			?? throw new NotFoundException("Follow-up", followUpId);
		if (f.IsDone) throw new BusinessRuleException("This follow-up is already done.");
		if (f.OwnerUserId.HasValue && f.OwnerUserId != Me && !CanAssign)
			throw new ForbiddenException("Only its owner or a manager can mark this follow-up done.");
		if (!Outcomes.TryGetValue(r.Outcome ?? "", out string? outcome))
			throw new BusinessRuleException("Choose the outcome: spoke to them, no answer, left a message or sent an email.");
		if (r.Next != null) Validate(r.Next.DueUtc, r.Next.WhatToDo);
		string note = (r.Note ?? "").Trim();
		if (note.Length > 400) note = note.Substring(0, 400);
		f.IsDone = true;
		f.Outcome = outcome + (note == "" ? "" : ": " + note);
		f.DoneUtc = Now;
		f.DoneByUserId = Me;
		if (r.Next != null)
		{
			db.Set<CrmCustomerFollowUp>().Add(new CrmCustomerFollowUp
			{
				CustomerId = f.CustomerId,
				DueUtc = r.Next.DueUtc!.Value,
				WhatToDo = r.Next.WhatToDo!.Trim(),
				Kind = KindOf(r.Next.Kind),
				OwnerUserId = f.OwnerUserId ?? Me
			});
		}
		await db.SaveChangesAsync(ct);
		return await GetAsync(f.CustomerId, ct);
	}

	public async Task<CustomerFollowUpBoardDto> GetBoardAsync(string? scope, CancellationToken ct = default)
	{
		EnsureStaff();
		bool all = string.Equals(scope, "all", StringComparison.OrdinalIgnoreCase) && CanViewAll;
		DateTime nowIst = IstClock.ToIst(Now);
		DateTime todayEnd = IstClock.ToUtc(nowIst.Date.AddDays(1.0));
		DateTime weekEnd = IstClock.ToUtc(nowIst.Date.AddDays(8.0));
		long me = Me;
		IQueryable<CrmCustomerFollowUp> q = db.Set<CrmCustomerFollowUp>().AsNoTracking().Where(f => !f.IsDone && f.DueUtc < weekEnd);
		if (!all) q = q.Where(f => f.OwnerUserId == (long?)me || f.OwnerUserId == null);
		List<CrmCustomerFollowUp> rows = await q.OrderBy(f => f.DueUtc).Take(500).ToListAsync(ct);
		List<long> ids = rows.Select(f => f.CustomerId).Distinct().ToList();
		var customers = await db.Users.AsNoTracking().Where(u => ids.Contains(u.UserId))
			.Select(u => new { u.UserId, u.FullName, u.CompanyName }).ToDictionaryAsync(u => u.UserId, ct);
		Dictionary<long, string> names = await NamesAsync(rows.Select(f => f.OwnerUserId), ct);
		List<CustomerFollowUpDto> dtos = rows.Where(f => customers.ContainsKey(f.CustomerId))
			.Select(f => Dto(f, customers[f.CustomerId].FullName, customers[f.CustomerId].CompanyName, names)).ToList();
		return new CustomerFollowUpBoardDto(
			dtos.Where(d => d.DueUtc < Now).ToList(),
			dtos.Where(d => d.DueUtc >= Now && d.DueUtc < todayEnd).ToList(),
			dtos.Where(d => d.DueUtc >= todayEnd).ToList());
	}

	public async Task<List<CustomerPickDto>> SearchAsync(string? search, CancellationToken ct = default)
	{
		EnsureStaff();
		string term = (search ?? "").Trim();
		if (term.Length < 2) return new List<CustomerPickDto>();
		return await db.Users.AsNoTracking()
			.Where(u => u.UserType == UserType.Customer && (u.FullName.Contains(term) || u.Email.Contains(term) || u.MobileNumber.Contains(term) || (u.CompanyName != null && u.CompanyName.Contains(term))))
			.OrderBy(u => u.FullName).Take(15)
			.Select(u => new CustomerPickDto(u.UserId, u.FullName, u.Email, u.MobileNumber, u.CompanyName))
			.ToListAsync(ct);
	}

	private CustomerFollowUpDto Dto(CrmCustomerFollowUp f, string customerName, string? company, Dictionary<long, string> names)
	{
		bool late = !f.IsDone && f.DueUtc < Now;
		string? N(long? id) => id.HasValue && names.TryGetValue(id.Value, out string? n) ? n : null;
		return new CustomerFollowUpDto(f.CustomerFollowUpId, f.CustomerId, customerName, company, f.DueUtc, f.WhatToDo, f.Kind, f.OwnerUserId, N(f.OwnerUserId),
			f.IsDone, f.Outcome, f.DoneUtc, N(f.DoneByUserId), late, late ? (int)(Now - f.DueUtc).TotalMinutes : 0, f.CreatedDate, N(f.CreatedBy));
	}

	private async Task<Dictionary<long, string>> NamesAsync(IEnumerable<long?> ids, CancellationToken ct)
	{
		List<long> list = ids.Where(i => i.HasValue).Select(i => i!.Value).Distinct().ToList();
		if (list.Count == 0) return new Dictionary<long, string>();
		return await db.Users.AsNoTracking().IgnoreQueryFilters().Where(u => list.Contains(u.UserId)).ToDictionaryAsync(u => u.UserId, u => u.FullName, ct);
	}
}

/// <summary>Every 5 minutes: a customer follow-up that is due gets its owner the in-app CRM alert, once
/// (the same alert list as lead follow-ups: CRM -> Follow-ups -> Your CRM alerts).</summary>
public class CustomerFollowUpReminderWorker(IServiceScopeFactory scopes, ILogger<CustomerFollowUpReminderWorker> logger) : BackgroundService
{
	public static async Task<int> RemindAsync(RegalisDbContext db, DateTime now, CancellationToken ct)
	{
		List<CrmCustomerFollowUp> due = await db.Set<CrmCustomerFollowUp>()
			.Where(f => !f.IsDone && f.RemindedUtc == null && f.DueUtc <= now && f.OwnerUserId != null)
			.Take(200).ToListAsync(ct);
		if (due.Count == 0) return 0;
		List<long> ids = due.Select(f => f.CustomerId).Distinct().ToList();
		Dictionary<long, string> names = await db.Users.AsNoTracking().IgnoreQueryFilters().Where(u => ids.Contains(u.UserId))
			.ToDictionaryAsync(u => u.UserId, u => u.FullName, ct);
		foreach (CrmCustomerFollowUp f in due)
		{
			db.Set<CrmNotification>().Add(new CrmNotification
			{
				LeadId = null,
				Kind = "customer.followup.due",
				RecipientUserId = f.OwnerUserId,
				Channel = "inapp",
				Title = CrmText.Clip($"Customer follow-up due: {names.GetValueOrDefault(f.CustomerId, "a customer")}", 200) ?? "Customer follow-up due",
				Body = CrmText.Clip(f.WhatToDo, 2000),
				CreatedUtc = now,
				SentUtc = now,
				Delivered = true
			});
			f.RemindedUtc = now;
		}
		await db.SaveChangesAsync(ct);
		return due.Count;
	}

	protected override async Task ExecuteAsync(CancellationToken stoppingToken)
	{
		using PeriodicTimer timer = new PeriodicTimer(TimeSpan.FromMinutes(5.0));
		do
		{
			try
			{
				using IServiceScope scope = scopes.CreateScope();
				RegalisDbContext db = scope.ServiceProvider.GetRequiredService<RegalisDbContext>();
				await RemindAsync(db, scope.ServiceProvider.GetRequiredService<IDateTimeProvider>().UtcNow, stoppingToken);
			}
			catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
			{
				break;
			}
			catch (Exception ex)
			{
				logger.LogError(ex, "Customer follow-up reminders failed");
			}
		}
		while (await timer.WaitForNextTickAsync(stoppingToken));
	}
}
