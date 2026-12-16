using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Regalis.Application.Abstractions;
using Regalis.Application.Finance.Billing;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.Billing;

// compliance-alerts kit (16 Dec 2026). Billing & Finance -> Compliance Calendar tasks raise notifications on the
// admin Notifications page (type Compliance):
//   compliance.due      on the task's due date: "Compliance due today - GSTR-3B (Nov 2026), due 20 Dec 2026"
//   compliance.overdue  every day after it while the task is not Filed: "Compliance overdue - ... 3 days overdue"
// Decisions (user, 16 Dec 2026): a NEW overdue reminder every day until the task is completed (Filed); only tasks
// due on or after the start date (setting Reminders.ComplianceInApp.StartDate, set by the migration to the day it
// ran) are reminded, so the old backlog does not flood the panel.
// A task's reminders are ActionNeeded; only the newest stays so (a new day's reminder moves the older ones to
// Info) and all of them move to Info when the task is marked Filed (ComplianceService.SetStatusAsync, at once) or
// when the calendar shows it Filed (a GST return filed, no TDS to pay: picked up on the next pass).
// In-app only: this does not depend on Reminders.Enabled, which gates the emails in FinanceReminderService.
// An admin can also get these by email or WhatsApp from Notifications -> Notification settings (type Compliance).

public sealed record ComplianceAlertRunResult(bool Enabled, DateOnly? StartDate, int DueToday, int Overdue, int Resolved, IReadOnlyList<string> Notes);

public class ComplianceAlertJobs(RegalisDbContext db, IComplianceService compliance, ISettingService settings, IDateTimeProvider clock, ILogger<ComplianceAlertJobs> logger)
{
	public const string DueCode = "compliance.due";

	public const string OverdueCode = "compliance.overdue";

	public const string ReferenceType = "Compliance";

	public const string EnabledKey = "Reminders.ComplianceInApp.Enabled";

	public const string StartDateKey = "Reminders.ComplianceInApp.StartDate";

	private const string Route = "/admin/billing/compliance";

	private static readonly CultureInfo Invariant = CultureInfo.InvariantCulture;

	/// <summary>One number per task (obligation + period) for TRN_AdminNotification.ReferenceId:
	/// obligation x 1,000,000 + yyyyMM ("2026-11"), yyyy20+n ("2026-Q2" -> 202622) or yyyy00 ("2026").</summary>
	public static long Key(int obligationId, string period)
	{
		string p = (period ?? "").Trim();
		int code;
		if (p.Length == 7 && p[4] == '-' && p[5] == 'Q' && int.TryParse(p.AsSpan(0, 4), NumberStyles.None, Invariant, out int qy) && int.TryParse(p.AsSpan(6, 1), NumberStyles.None, Invariant, out int q))
			code = qy * 100 + 20 + q;
		else if (p.Length == 7 && p[4] == '-' && int.TryParse(p.AsSpan(0, 4), NumberStyles.None, Invariant, out int my) && int.TryParse(p.AsSpan(5, 2), NumberStyles.None, Invariant, out int m))
			code = my * 100 + m;
		else if (p.Length == 4 && int.TryParse(p, NumberStyles.None, Invariant, out int y))
			code = y * 100;
		else
			code = Math.Abs(p.GetHashCode()) % 100000;
		return obligationId * 1_000_000L + code;
	}

	/// <summary>The task's open reminders stop needing action. Only adds the change; the caller saves.</summary>
	public static async Task<int> ResolveAsync(RegalisDbContext db, int obligationId, string period, CancellationToken ct)
	{
		long key = Key(obligationId, period);
		List<AdminNotification> open = await db.AdminNotifications
			.Where(n => n.ReferenceType == ReferenceType && n.ReferenceId == (long?)key && n.Severity == AdminNotificationSeverity.ActionNeeded)
			.ToListAsync(ct);
		foreach (AdminNotification n in open) n.Severity = AdminNotificationSeverity.Info;
		return open.Count;
	}

	/// <summary>One pass: raise today's due and overdue reminders not raised yet, and stop the ones whose task is done.
	/// Safe to run any number of times a day, also from two API processes at once (an app lock serialises them).</summary>
	public async Task<ComplianceAlertRunResult> RunAsync(CancellationToken ct)
	{
		List<string> notes = new List<string>();
		if (!await settings.GetBoolAsync(EnabledKey, fallback: true, ct))
			return new ComplianceAlertRunResult(false, null, 0, 0, 0, new[] { "Compliance reminders are switched off (Settings > " + EnabledKey + ")." });

		DateTime nowUtc = clock.UtcNow;
		DateOnly today = IstClock.IstDateOf(nowUtc);
		string startText = (await settings.GetStringAsync(StartDateKey, "", ct)).Trim();
		DateOnly start;
		if (!DateOnly.TryParseExact(startText, "yyyy-MM-dd", Invariant, DateTimeStyles.None, out start))
		{
			start = today;
			notes.Add("No valid start date in " + StartDateKey + ", so only tasks due from today are reminded.");
		}

		// Every task due from the start date (at most about 14 months back) up to today.
		DateOnly from = start > today.AddMonths(-11) ? start : today.AddMonths(-11);
		int months = Math.Clamp((today.Year * 12 + today.Month) - (from.Year * 12 + from.Month) + 1, 1, 12);
		IReadOnlyList<ComplianceItemDto> calendar = start > today
			? Array.Empty<ComplianceItemDto>()
			: await compliance.GetCalendarAsync(FinanceRules.Period(from), months, ct);
		List<ComplianceItemDto> pending = calendar
			.Where(i => i.ObligationId.HasValue && i.Status != 4 && i.DueDate >= start && i.DueDate <= today)
			.GroupBy(i => Key(i.ObligationId!.Value, i.Period)).Select(g => g.First())
			.ToList();
		HashSet<long> pendingKeys = pending.Select(i => Key(i.ObligationId!.Value, i.Period)).ToHashSet();

		int due = 0, overdue = 0, resolved = 0;
		IExecutionStrategy strategy = db.Database.CreateExecutionStrategy();
		await strategy.ExecuteAsync(async () =>
		{
			due = overdue = resolved = 0;
			db.ChangeTracker.Clear();
			await using IDbContextTransaction tx = await db.Database.BeginTransactionAsync(ct);
			List<int> lockResult = await db.Database.SqlQueryRaw<int>(
				"DECLARE @r int; EXEC @r = sp_getapplock @Resource = N'Regalis.ComplianceAlerts', @LockMode = N'Exclusive', @LockOwner = N'Transaction', @LockTimeout = 30000; SELECT @r AS [Value];")
				.ToListAsync(ct);
			int got = lockResult.Count > 0 ? lockResult[0] : -1;
			if (got < 0)
			{
				notes.Add("Another pass was running; nothing done.");
				await tx.RollbackAsync(ct);
				return;
			}

			// Tasks no longer waiting (Filed, switched off, before the start date): their reminders stop needing action.
			List<AdminNotification> open = await db.AdminNotifications
				.Where(n => n.ReferenceType == ReferenceType && n.Severity == AdminNotificationSeverity.ActionNeeded)
				.ToListAsync(ct);
			foreach (AdminNotification n in open.Where(n => !n.ReferenceId.HasValue || !pendingKeys.Contains(n.ReferenceId.Value)))
			{
				n.Severity = AdminNotificationSeverity.Info;
				resolved++;
			}

			DateTime dayStartUtc = IstClock.ToUtc(today.ToDateTime(TimeOnly.MinValue));
			List<long> keys = pendingKeys.ToList();
			var raised = await db.AdminNotifications.AsNoTracking()
				.Where(n => n.ReferenceType == ReferenceType && n.ReferenceId.HasValue && keys.Contains(n.ReferenceId.Value))
				.Select(n => new { n.ReferenceId, n.EventCode, n.CreatedUtc })
				.ToListAsync(ct);

			foreach (ComplianceItemDto item in pending.OrderBy(i => i.DueDate).ThenBy(i => i.Name))
			{
				long key = Key(item.ObligationId!.Value, item.Period);
				bool isDue = item.DueDate == today;
				string code = isDue ? DueCode : OverdueCode;
				bool already = raised.Any(r => r.ReferenceId == key && r.EventCode == code && (isDue || r.CreatedUtc >= dayStartUtc));
				if (already) continue;

				// Only the newest reminder of a task needs action.
				foreach (AdminNotification older in open.Where(n => n.ReferenceId == key && n.Severity == AdminNotificationSeverity.ActionNeeded))
					older.Severity = AdminNotificationSeverity.Info;

				string label = $"{item.Name} ({item.PeriodLabel})";
				string dueText = item.DueDate.ToString("dd MMM yyyy", Invariant);
				string extra = (item.Amount > 0m ? $" Amount: {FinanceRules.Money(item.Amount.Value)}." : "")
					+ (string.IsNullOrWhiteSpace(item.Owner) ? "" : $" Owner: {item.Owner}.");
				string title, body;
				if (isDue)
				{
					title = $"Compliance due today — {label}, due {dueText}";
					body = $"{item.Name} for {item.PeriodLabel} is due today, {dueText}.{extra} Mark it Filed on the Compliance Calendar once it is done.";
					due++;
				}
				else
				{
					int late = today.DayNumber - item.DueDate.DayNumber;
					string days = late == 1 ? "1 day" : $"{late} days";
					title = $"Compliance overdue — {label}, due {dueText}";
					body = $"{item.Name} for {item.PeriodLabel} was due on {dueText} and is {days} overdue ({item.StatusLabel}).{extra} A reminder comes every day until it is marked Filed on the Compliance Calendar.";
					overdue++;
				}
				AdminAlerts.Raise(db, new AdminEvent(AdminNotificationType.Compliance, code, title, body, AdminNotificationSeverity.ActionNeeded,
					null, ReferenceType, key, $"{item.Name} · {item.PeriodLabel}", "Open compliance calendar", Route), nowUtc);
			}
			await db.SaveChangesAsync(ct);
			await tx.CommitAsync(ct);
		});
		if (due + overdue + resolved > 0)
			logger.LogInformation("Compliance reminders: {Due} due today, {Overdue} overdue, {Resolved} no longer needing action", due, overdue, resolved);
		return new ComplianceAlertRunResult(true, start, due, overdue, resolved, notes);
	}
}

/// <summary>Runs <see cref="ComplianceAlertJobs"/> a minute after start and then every 15 minutes, so a task's due-date
/// reminder appears just after midnight IST on its due date and each overdue reminder just after midnight after it.</summary>
public class ComplianceAlertWorker(IServiceScopeFactory scopes, ILogger<ComplianceAlertWorker> logger) : BackgroundService
{
	protected override async Task ExecuteAsync(CancellationToken stoppingToken)
	{
		try { await Task.Delay(TimeSpan.FromMinutes(1.0), stoppingToken); }
		catch (OperationCanceledException) { return; }
		using PeriodicTimer timer = new PeriodicTimer(TimeSpan.FromMinutes(15.0));
		do
		{
			try
			{
				using IServiceScope scope = scopes.CreateScope();
				await scope.ServiceProvider.GetRequiredService<ComplianceAlertJobs>().RunAsync(stoppingToken);
			}
			catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
			{
				break;
			}
			catch (Exception ex)
			{
				logger.LogError(ex, "Compliance reminder pass failed");
			}
		}
		while (await timer.WaitForNextTickAsync(stoppingToken));
	}
}
