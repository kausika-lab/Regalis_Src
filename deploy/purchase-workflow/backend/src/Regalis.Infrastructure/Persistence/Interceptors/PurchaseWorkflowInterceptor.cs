using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.EntityFrameworkCore.Diagnostics;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;
using Regalis.Domain.Entities.Masters;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Services.PurchaseWorkflow;

namespace Regalis.Infrastructure.Persistence.Interceptors;

/// <summary>
/// The purchase-workflow rules that must hold on every write path - the existing Purchase
/// Bills and Purchase Orders endpoints as much as the new ones - so they live here and not
/// in a database trigger (EF Core refuses to save to a table with an undeclared trigger):
/// - a bill against a PO needs an approved (or sent / received) PO of the same supplier;
/// - the bills of a PO that are not cancelled or rejected never add up to more than the PO's value
///   before TDS (partial billing is tracked by amount);
/// - a PO with bills that are not cancelled or rejected cannot be cancelled;
/// - a PO line carries a GST rate from Purchase.GstRateOptions (so a bill can take it);
/// - an expense whose amount changes gets its GST (at the recorded rate) worked out again;
/// - the same vendor payment (supplier, date, amount, mode, reference, bills) recorded twice
///   by the same person within Purchase.DuplicatePaymentWindowSeconds is refused;
/// - and it writes the history: PO Partially / Fully Billed (and back), payment recorded /
///   reversed, into TRN_PurchaseWorkflowEvent.
/// </summary>
public class PurchaseWorkflowInterceptor(ICurrentUser currentUser, IDateTimeProvider clock) : SaveChangesInterceptor
{
    public const string WindowSettingKey = "Purchase.DuplicatePaymentWindowSeconds";

    private readonly ConditionalWeakTable<DbContext, List<VendorPayment>> _newPayments = new();

    public override InterceptionResult<int> SavingChanges(DbContextEventData eventData, InterceptionResult<int> result)
    {
        if (eventData.Context != null) CheckAsync(eventData.Context, CancellationToken.None).GetAwaiter().GetResult();
        return base.SavingChanges(eventData, result);
    }

    public override async ValueTask<InterceptionResult<int>> SavingChangesAsync(DbContextEventData eventData, InterceptionResult<int> result,
        CancellationToken cancellationToken = default)
    {
        if (eventData.Context != null) await CheckAsync(eventData.Context, cancellationToken);
        return await base.SavingChangesAsync(eventData, result, cancellationToken);
    }

    public override int SavedChanges(SaveChangesCompletedEventData eventData, int result)
    {
        if (eventData.Context != null) LogNewPaymentsAsync(eventData.Context, CancellationToken.None).GetAwaiter().GetResult();
        return base.SavedChanges(eventData, result);
    }

    public override async ValueTask<int> SavedChangesAsync(SaveChangesCompletedEventData eventData, int result, CancellationToken cancellationToken = default)
    {
        if (eventData.Context != null) await LogNewPaymentsAsync(eventData.Context, cancellationToken);
        return await base.SavedChangesAsync(eventData, result, cancellationToken);
    }

    public override void SaveChangesFailed(DbContextErrorEventData eventData)
    {
        if (eventData.Context != null) _newPayments.Remove(eventData.Context);
        base.SaveChangesFailed(eventData);
    }

    public override Task SaveChangesFailedAsync(DbContextErrorEventData eventData, CancellationToken cancellationToken = default)
    {
        if (eventData.Context != null) _newPayments.Remove(eventData.Context);
        return base.SaveChangesFailedAsync(eventData, cancellationToken);
    }

    private static bool Changed(EntityEntry e, string property) =>
        e.State == EntityState.Modified && e.Property(property).IsModified && !Equals(e.Property(property).OriginalValue, e.Property(property).CurrentValue);

    private static bool Deleting(EntityEntry e) =>
        e.State == EntityState.Deleted
        || (e.State == EntityState.Modified && e.Metadata.FindProperty("IsDeleted") != null && e.Property("IsDeleted").IsModified
            && (bool)e.Property("IsDeleted").CurrentValue! && !(bool)e.Property("IsDeleted").OriginalValue!);

    private long? UserId => currentUser.IsAuthenticated ? currentUser.UserId : null;

    private async Task CheckAsync(DbContext db, CancellationToken ct)
    {
        db.ChangeTracker.DetectChanges();
        var entries = db.ChangeTracker.Entries().Where(e => e.State is EntityState.Added or EntityState.Modified or EntityState.Deleted).ToList();
        if (entries.Count == 0) return;
        DateTime nowUtc = clock.UtcNow;

        await CheckBillsAgainstPosAsync(db, entries, nowUtc, ct);
        await CheckPoCancellationAsync(db, entries, ct);
        await CheckPaymentsAsync(db, entries, nowUtc, ct);
        await CheckPoLineGstAsync(db, entries, ct);
        await RecomputeExpenseGstAsync(db, entries, ct);
    }

    // ── PO lines carry a GST rate a bill can take ─────────────────────────────────────

    private static async Task CheckPoLineGstAsync(DbContext db, List<EntityEntry> entries, CancellationToken ct)
    {
        var lines = entries.Where(e => e.Entity is PurchaseOrderLine && (e.State == EntityState.Added || Changed(e, nameof(PurchaseOrderLine.TaxPercent))))
            .Select(e => (PurchaseOrderLine)e.Entity).ToList();
        if (lines.Count == 0) return;
        string? raw = await db.Set<AppSetting>().AsNoTracking().Where(s => s.SettingKey == "Purchase.GstRateOptions").Select(s => s.SettingValue).FirstOrDefaultAsync(ct);
        var allowed = (raw ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Select(x => decimal.TryParse(x, NumberStyles.Number, CultureInfo.InvariantCulture, out decimal v) ? v : -1m)
            .Where(v => v >= 0m && v <= 28m).Distinct().OrderBy(v => v).ToList();
        if (allowed.Count == 0) allowed = PurchaseWorkflowRules.DefaultGstRates.ToList();
        PurchaseOrderLine? bad = lines.FirstOrDefault(l => !allowed.Contains(l.TaxPercent));
        if (bad != null)
        {
            throw new BusinessRuleException(
                $"{bad.ItemName}: GST {bad.TaxPercent:0.##}% is not allowed on a purchase order. Use one of "
                + string.Join(", ", allowed.Select(v => v.ToString("0.##", CultureInfo.InvariantCulture) + "%")) + ".",
                "PO_GST_RATE");
        }
    }

    // ── Expense GST follows the amount ────────────────────────────────────────────────

    /// <summary>When an expense's amount changes on any path, the GST recorded for it at a rate is
    /// worked out again from the new amount (GST included in the amount).</summary>
    private static async Task RecomputeExpenseGstAsync(DbContext db, List<EntityEntry> entries, CancellationToken ct)
    {
        var changed = entries.Where(e => e.Entity is Expense && e.State == EntityState.Modified && Changed(e, nameof(Expense.Amount)))
            .Select(e => (Expense)e.Entity).ToList();
        foreach (Expense x in changed)
        {
            ExpenseDetail? d = db.ChangeTracker.Entries<ExpenseDetail>().Select(en => en.Entity).FirstOrDefault(en => en.ExpenseId == x.ExpenseId)
                               ?? await db.Set<ExpenseDetail>().FirstOrDefaultAsync(en => en.ExpenseId == x.ExpenseId, ct);
            if (d?.GstRate == null) continue;
            decimal gst = d.GstRate.Value > 0m ? PurchaseWorkflowRules.Round(x.Amount * d.GstRate.Value / (100m + d.GstRate.Value)) : 0m;
            if (d.GstAmount != gst)
            {
                d.GstAmount = gst;
                if (db.Entry(d).State == EntityState.Unchanged) db.Entry(d).State = EntityState.Modified;
            }
        }
    }

    // ── Bills against purchase orders ─────────────────────────────────────────────────

    private sealed record BillState(long? PoId, int SupplierId, decimal Total, PurchaseBillStatus Status, string Number);

    private async Task CheckBillsAgainstPosAsync(DbContext db, List<EntityEntry> entries, DateTime nowUtc, CancellationToken ct)
    {
        var billEntries = entries.Where(e => e.Entity is PurchaseBill
                                             && (e.State is EntityState.Added or EntityState.Deleted || Deleting(e)
                                                 || Changed(e, nameof(PurchaseBill.BillTotal)) || Changed(e, nameof(PurchaseBill.PurchaseOrderId))
                                                 || Changed(e, nameof(PurchaseBill.Status)) || Changed(e, nameof(PurchaseBill.SupplierId))))
            .ToList();
        if (billEntries.Count == 0) return;

        var poIds = new HashSet<long>();
        foreach (EntityEntry e in billEntries)
        {
            var b = (PurchaseBill)e.Entity;
            if (b.PurchaseOrderId != null) poIds.Add(b.PurchaseOrderId.Value);
            if (e.State != EntityState.Added && e.Property(nameof(PurchaseBill.PurchaseOrderId)).OriginalValue is long originalPo) poIds.Add(originalPo);
        }
        if (poIds.Count == 0) return;

        var pos = await db.Set<PurchaseOrder>().AsNoTracking().Where(p => poIds.Contains(p.PurchaseOrderId))
            .Select(p => new { p.PurchaseOrderId, p.PoNumber, p.SupplierId, p.Status, p.TaxableAmount, p.TaxAmount, p.AdjustmentAmount })
            .ToListAsync(ct);
        var stored = await db.Set<PurchaseBill>().AsNoTracking().Where(b => b.PurchaseOrderId != null && poIds.Contains(b.PurchaseOrderId.Value))
            .Select(b => new { b.PurchaseBillId, b.PurchaseOrderId, b.SupplierId, b.BillTotal, b.Status, b.BillNumber })
            .ToListAsync(ct);

        // Before: what the database holds. After: the same, overlaid with this save's changes.
        var before = stored.ToDictionary(b => b.PurchaseBillId, b => new BillState(b.PurchaseOrderId, b.SupplierId, b.BillTotal, b.Status, b.BillNumber));
        var after = new Dictionary<object, BillState>();
        foreach (var kv in before) after[kv.Key] = kv.Value;
        var touched = new Dictionary<long, List<PurchaseBill>>();
        foreach (EntityEntry e in billEntries)
        {
            var b = (PurchaseBill)e.Entity;
            object key = e.State == EntityState.Added ? e : b.PurchaseBillId;
            if (e.State == EntityState.Deleted || Deleting(e))
            {
                after.Remove(key);
                continue;
            }
            after[key] = new BillState(b.PurchaseOrderId, b.SupplierId, b.BillTotal, b.Status, b.BillNumber);
            if (b.PurchaseOrderId == null) continue;
            bool linksNow = e.State == EntityState.Added || Changed(e, nameof(PurchaseBill.PurchaseOrderId))
                            || (Changed(e, nameof(PurchaseBill.Status))
                                && !PurchaseWorkflowRules.CountsAgainstPo((PurchaseBillStatus)e.Property(nameof(PurchaseBill.Status)).OriginalValue!));
            if (linksNow)
            {
                if (!touched.TryGetValue(b.PurchaseOrderId.Value, out var list)) touched[b.PurchaseOrderId.Value] = list = new List<PurchaseBill>();
                list.Add(b);
            }
        }

        foreach (var po in pos)
        {
            decimal billable = PurchaseWorkflowRules.BillableValue(po.TaxableAmount, po.TaxAmount, po.AdjustmentAmount);
            if (touched.TryGetValue(po.PurchaseOrderId, out var linked))
            {
                foreach (PurchaseBill b in linked.Where(b => PurchaseWorkflowRules.CountsAgainstPo(b.Status)))
                {
                    if (!PurchaseWorkflowRules.CanBill(po.Status))
                    {
                        throw new BusinessRuleException(
                            $"{po.PoNumber} is {PurchaseWorkflowRules.PoStatusName(po.Status).ToLowerInvariant()}. A bill can only be raised against an approved or sent purchase order.",
                            "PO_NOT_BILLABLE");
                    }
                    if (b.SupplierId != po.SupplierId)
                    {
                        throw new BusinessRuleException("The purchase order is for a different supplier.", "PO_OTHER_SUPPLIER");
                    }
                }
            }

            decimal sumBefore = before.Values.Where(x => x.PoId == po.PurchaseOrderId && PurchaseWorkflowRules.CountsAgainstPo(x.Status)).Sum(x => x.Total);
            decimal sumAfter = after.Values.Where(x => x.PoId == po.PurchaseOrderId && PurchaseWorkflowRules.CountsAgainstPo(x.Status)).Sum(x => x.Total);
            if (sumAfter > billable + PurchaseWorkflowRules.Tolerance && sumAfter > sumBefore + PurchaseWorkflowRules.Tolerance)
            {
                decimal left = Math.Max(0m, billable - sumBefore);
                throw new BusinessRuleException(
                    $"{po.PoNumber} is worth {PurchaseWorkflowRules.Money(billable)} and {PurchaseWorkflowRules.Money(sumBefore)} of it is already billed, "
                    + $"so only {PurchaseWorkflowRules.Money(left)} is left to bill. This bill would take the total to {PurchaseWorkflowRules.Money(sumAfter)}.",
                    "PO_OVERBILLED");
            }

            PurchaseOrderBillingStatus statusBefore = PurchaseWorkflowRules.BillingStatus(sumBefore, billable);
            PurchaseOrderBillingStatus statusAfter = PurchaseWorkflowRules.BillingStatus(sumAfter, billable);
            if (statusBefore != statusAfter)
            {
                string bills = string.Join(", ", billEntries.Select(e => (PurchaseBill)e.Entity)
                    .Where(b => b.PurchaseOrderId == po.PurchaseOrderId || before.TryGetValue(b.PurchaseBillId, out var x) && x.PoId == po.PurchaseOrderId)
                    .Select(b => b.BillNumber).Distinct());
                db.Set<PurchaseWorkflowEvent>().Add(new PurchaseWorkflowEvent
                {
                    EntityType = PurchaseWorkflowEntityType.PurchaseOrder,
                    EntityId = po.PurchaseOrderId,
                    EventType = PurchaseWorkflowRules.BillingStatusName(statusAfter),
                    Detail = $"Billed {PurchaseWorkflowRules.Money(sumAfter)} of {PurchaseWorkflowRules.Money(billable)}" + (bills.Length > 0 ? $" ({bills})" : "") + ".",
                    Amount = sumAfter,
                    UserId = UserId,
                    EventUtc = nowUtc
                });
            }
        }
    }

    // ── A PO with live bills stays ───────────────────────────────────────────────────

    private static async Task CheckPoCancellationAsync(DbContext db, List<EntityEntry> entries, CancellationToken ct)
    {
        foreach (EntityEntry e in entries.Where(e => e.Entity is PurchaseOrder && (Changed(e, nameof(PurchaseOrder.Status)) || Deleting(e))))
        {
            var po = (PurchaseOrder)e.Entity;
            if (po.Status != PurchaseOrderStatus.Cancelled && !Deleting(e)) continue;
            var live = await db.Set<PurchaseBill>().AsNoTracking()
                .Where(b => b.PurchaseOrderId == po.PurchaseOrderId && b.Status != PurchaseBillStatus.Cancelled && b.Status != PurchaseBillStatus.Rejected)
                .Select(b => b.BillNumber).ToListAsync(ct);
            // A bill being cancelled in this same save no longer counts.
            var cancelling = db.ChangeTracker.Entries<PurchaseBill>()
                .Where(x => x.Entity.PurchaseOrderId == po.PurchaseOrderId && (!PurchaseWorkflowRules.CountsAgainstPo(x.Entity.Status) || Deleting(x)))
                .Select(x => x.Entity.BillNumber).ToHashSet();
            live = live.Where(n => !cancelling.Contains(n)).ToList();
            if (live.Count > 0)
            {
                throw new BusinessRuleException(
                    $"{po.PoNumber} has {(live.Count == 1 ? "bill" : "bills")} {string.Join(", ", live)} against it. Cancel the {(live.Count == 1 ? "bill" : "bills")} first, then the purchase order.",
                    "PO_HAS_BILLS");
            }
        }
    }

    // ── Vendor payments: double submission guard + history ────────────────────────────

    private async Task CheckPaymentsAsync(DbContext db, List<EntityEntry> entries, DateTime nowUtc, CancellationToken ct)
    {
        var added = entries.Where(e => e.Entity is VendorPayment && e.State == EntityState.Added).Select(e => (VendorPayment)e.Entity).ToList();
        if (added.Count > 0)
        {
            int window = await WindowSecondsAsync(db, ct);
            if (window > 0)
            {
                DateTime since = nowUtc.AddSeconds(-window);
                foreach (VendorPayment p in added)
                {
                    var candidates = await db.Set<VendorPayment>().AsNoTracking().Include(v => v.Allocations)
                        .Where(v => !v.IsReversed && v.SupplierId == p.SupplierId && v.PaidOn == p.PaidOn && v.Amount == p.Amount
                                    && v.TdsAmount == p.TdsAmount && v.Mode == p.Mode && v.Reference == p.Reference
                                    && v.PaidByUserId == p.PaidByUserId && v.CreatedDate >= since)
                        .ToListAsync(ct);
                    string mine = AllocationKey(p.Allocations);
                    VendorPayment? twin = candidates.FirstOrDefault(v => AllocationKey(v.Allocations) == mine);
                    if (twin != null)
                    {
                        int seconds = Math.Max(1, (int)(nowUtc - twin.CreatedDate).TotalSeconds);
                        throw new ConflictException(
                            $"The same payment ({PurchaseWorkflowRules.Money(twin.Amount)}, {twin.Reference ?? "cash"}) was recorded {seconds} seconds ago as {twin.PaymentNumber}. "
                            + "It has not been recorded twice. Check Vendor Payments before trying again.",
                            "DUPLICATE_PAYMENT");
                    }
                }
            }
            _newPayments.AddOrUpdate(db, added);
        }

        foreach (EntityEntry e in entries.Where(e => e.Entity is VendorPayment && Changed(e, nameof(VendorPayment.IsReversed))))
        {
            var p = (VendorPayment)e.Entity;
            if (!p.IsReversed) continue;
            db.Set<PurchaseWorkflowEvent>().Add(new PurchaseWorkflowEvent
            {
                EntityType = PurchaseWorkflowEntityType.VendorPayment,
                EntityId = p.VendorPaymentId,
                EventType = "Reversed",
                Detail = $"{p.PaymentNumber} reversed: {p.ReverseReason}",
                Amount = p.Amount,
                UserId = UserId,
                EventUtc = nowUtc
            });
        }
    }

    private static string AllocationKey(IEnumerable<VendorPaymentAllocation> allocations) =>
        string.Join(";", allocations.OrderBy(a => a.PurchaseBillId)
            .Select(a => string.Create(CultureInfo.InvariantCulture, $"{a.PurchaseBillId}:{a.Amount:0.00}:{a.TdsAmount:0.00}")));

    private static async Task<int> WindowSecondsAsync(DbContext db, CancellationToken ct)
    {
        string? raw = await db.Set<AppSetting>().AsNoTracking().Where(s => s.SettingKey == WindowSettingKey).Select(s => s.SettingValue).FirstOrDefaultAsync(ct);
        return int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out int v) && v >= 0 ? v : 60;
    }

    private async Task LogNewPaymentsAsync(DbContext db, CancellationToken ct)
    {
        if (!_newPayments.TryGetValue(db, out List<VendorPayment>? payments)) return;
        _newPayments.Remove(db);
        var saved = payments.Where(p => p.VendorPaymentId > 0).ToList();
        if (saved.Count == 0) return;
        var billIds = saved.SelectMany(p => p.Allocations.Select(a => a.PurchaseBillId)).Distinct().ToList();
        var numbers = await db.Set<PurchaseBill>().AsNoTracking().Where(b => billIds.Contains(b.PurchaseBillId))
            .ToDictionaryAsync(b => b.PurchaseBillId, b => b.BillNumber, ct);
        DateTime nowUtc = clock.UtcNow;
        foreach (VendorPayment p in saved)
        {
            string bills = string.Join(", ", p.Allocations.Select(a => numbers.GetValueOrDefault(a.PurchaseBillId) ?? a.PurchaseBillId.ToString(CultureInfo.InvariantCulture)));
            db.Set<PurchaseWorkflowEvent>().Add(new PurchaseWorkflowEvent
            {
                EntityType = PurchaseWorkflowEntityType.VendorPayment,
                EntityId = p.VendorPaymentId,
                EventType = "Recorded",
                Detail = $"{p.PaymentNumber}: {PurchaseWorkflowRules.Money(p.Amount)} by {PurchaseWorkflowRules.ModeName(p.Mode)}"
                         + (p.Reference != null ? $" ({p.Reference})" : "")
                         + (p.TdsAmount > 0m ? $" + {PurchaseWorkflowRules.Money(p.TdsAmount)} TDS" : "")
                         + (bills.Length > 0 ? $" against {bills}" : " as an advance") + ".",
                Amount = p.Amount,
                UserId = UserId,
                EventUtc = nowUtc
            });
        }
        await db.SaveChangesAsync(ct);
    }
}
