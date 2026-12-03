using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Finance;
using Regalis.Application.Finance.Billing;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Adapters;
using Regalis.Infrastructure.Persistence;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

/// <summary>
/// The connected purchase workflow (deploy/purchase-workflow): supplier -> PO -> bills against
/// the PO by amount -> approval -> vendor payments -> PDFs, plus the purchase dashboard and the
/// expense extras. It reads the existing tables and calls the existing PO, bill and vendor
/// payment services; the rules that must hold on every write path are in
/// PurchaseWorkflowInterceptor.
/// </summary>
public partial class PurchaseWorkflowService(
    RegalisDbContext db,
    IPurchaseOrderService purchaseOrders,
    IVendorPaymentService vendorPayments,
    QuotationMailDispatcher mail,
    ISettingService settings,
    ICurrentUser currentUser,
    IDateTimeProvider clock) : IPurchaseWorkflowService
{
    private DateOnly Today => IstClock.IstDateOf(clock.UtcNow);

    private long? UserId => currentUser.IsAuthenticated ? currentUser.UserId : null;

    private void AddEvent(PurchaseWorkflowEntityType type, long id, string eventType, string? detail, decimal? amount = null)
    {
        db.Set<PurchaseWorkflowEvent>().Add(new PurchaseWorkflowEvent
        {
            EntityType = type,
            EntityId = id,
            EventType = eventType,
            Detail = detail != null && detail.Length > 1000 ? detail[..1000] : detail,
            Amount = amount,
            UserId = UserId,
            EventUtc = clock.UtcNow
        });
    }

    /// <summary>Paid so far per bill: allocations of payments that were not reversed (cash + TDS).</summary>
    private async Task<Dictionary<long, decimal>> PaidByBillAsync(IReadOnlyCollection<long> billIds, CancellationToken ct)
    {
        if (billIds.Count == 0) return new Dictionary<long, decimal>();
        var ids = billIds.ToList();
        var rows = await (from a in db.Set<VendorPaymentAllocation>().AsNoTracking()
                          join v in db.Set<VendorPayment>() on a.VendorPaymentId equals v.VendorPaymentId
                          where ids.Contains(a.PurchaseBillId) && !v.IsReversed
                          select new { a.PurchaseBillId, a.Amount }).ToListAsync(ct);
        return rows.GroupBy(r => r.PurchaseBillId).ToDictionary(g => g.Key, g => g.Sum(x => x.Amount));
    }

    private async Task<List<WorkflowEventDto>> EventsAsync(PurchaseWorkflowEntityType type, long id, CancellationToken ct)
    {
        var events = await db.Set<PurchaseWorkflowEvent>().AsNoTracking().Where(e => e.EntityType == type && e.EntityId == id)
            .OrderBy(e => e.EventUtc).ThenBy(e => e.PurchaseWorkflowEventId).ToListAsync(ct);
        var userIds = events.Where(e => e.UserId != null).Select(e => e.UserId!.Value).Distinct().ToList();
        var names = await db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => userIds.Contains(u.UserId)).ToDictionaryAsync(u => u.UserId, u => u.FullName, ct);
        return events.Select(e => new WorkflowEventDto(e.EventType, e.Detail, e.Amount, e.UserId != null ? names.GetValueOrDefault(e.UserId.Value) : null, e.EventUtc)).ToList();
    }

    // ── Purchase orders against their bills ─────────────────────────────────────────

    private sealed class PoRow
    {
        public long PurchaseOrderId { get; init; }
        public string PoNumber { get; init; } = "";
        public int SupplierId { get; init; }
        public PurchaseOrderStatus Status { get; init; }
        public DateOnly PoDate { get; init; }
        public decimal TotalAmount { get; init; }
        public decimal TaxableAmount { get; init; }
        public decimal TaxAmount { get; init; }
        public decimal AdjustmentAmount { get; init; }
    }

    private sealed class BillRow
    {
        public long PurchaseBillId { get; init; }
        public long? PurchaseOrderId { get; init; }
        public int SupplierId { get; init; }
        public string BillNumber { get; init; } = "";
        public string SupplierBillNo { get; init; } = "";
        public DateOnly BillDate { get; init; }
        public DateOnly DueDate { get; init; }
        public decimal BillTotal { get; init; }
        public PurchaseBillStatus Status { get; init; }
    }

    private async Task<List<PoBillingDto>> BillingOfAsync(List<PoRow> pos, CancellationToken ct)
    {
        var ids = pos.Select(p => p.PurchaseOrderId).ToList();
        var bills = await db.Set<PurchaseBill>().AsNoTracking()
            .Where(b => b.PurchaseOrderId != null && ids.Contains(b.PurchaseOrderId.Value) && b.Status != PurchaseBillStatus.Cancelled && b.Status != PurchaseBillStatus.Rejected)
            .Select(b => new { b.PurchaseBillId, PoId = b.PurchaseOrderId!.Value, b.BillTotal, b.Status }).ToListAsync(ct);
        var paid = await PaidByBillAsync(bills.Select(b => b.PurchaseBillId).ToList(), ct);
        return pos.Select(p =>
        {
            var mine = bills.Where(b => b.PoId == p.PurchaseOrderId).ToList();
            decimal billable = PurchaseWorkflowRules.BillableValue(p.TaxableAmount, p.TaxAmount, p.AdjustmentAmount);
            decimal billed = mine.Sum(b => b.BillTotal);
            var onBooks = mine.Where(b => PurchaseWorkflowRules.OnBooks(b.Status)).ToList();
            decimal paidSum = onBooks.Sum(b => paid.GetValueOrDefault(b.PurchaseBillId));
            decimal outstanding = onBooks.Sum(b => b.BillTotal - paid.GetValueOrDefault(b.PurchaseBillId));
            PurchaseOrderBillingStatus status = PurchaseWorkflowRules.BillingStatus(billed, billable);
            return new PoBillingDto(p.PurchaseOrderId, p.PoNumber, p.SupplierId, (byte)p.Status, p.TotalAmount, billable, billed,
                Math.Max(0m, billable - billed), mine.Count, (byte)status, PurchaseWorkflowRules.BillingStatusName(status),
                PurchaseWorkflowRules.WorkflowStatusName(p.Status, status), paidSum, outstanding);
        }).ToList();
    }

    private IQueryable<PoRow> PoRows(IQueryable<PurchaseOrder> q) => q.Select(p => new PoRow
    {
        PurchaseOrderId = p.PurchaseOrderId,
        PoNumber = p.PoNumber,
        SupplierId = p.SupplierId,
        Status = p.Status,
        PoDate = p.PoDate,
        TotalAmount = p.TotalAmount,
        TaxableAmount = p.TaxableAmount,
        TaxAmount = p.TaxAmount,
        AdjustmentAmount = p.AdjustmentAmount
    });

    public async Task<IReadOnlyList<PoBillingDto>> GetPoBillingAsync(IReadOnlyList<long> purchaseOrderIds, CancellationToken ct = default)
    {
        var ids = (purchaseOrderIds ?? Array.Empty<long>()).Distinct().Take(500).ToList();
        if (ids.Count == 0) return Array.Empty<PoBillingDto>();
        var pos = await PoRows(db.PurchaseOrders.AsNoTracking().Where(p => ids.Contains(p.PurchaseOrderId))).ToListAsync(ct);
        return await BillingOfAsync(pos, ct);
    }

    public async Task<PoBillingDetailDto> GetPoBillingDetailAsync(long purchaseOrderId, CancellationToken ct = default)
    {
        var po = await PoRows(db.PurchaseOrders.AsNoTracking().Where(p => p.PurchaseOrderId == purchaseOrderId)).FirstOrDefaultAsync(ct)
                 ?? throw new NotFoundException("PurchaseOrder", purchaseOrderId);
        PoBillingDto billing = (await BillingOfAsync(new List<PoRow> { po }, ct))[0];
        var bills = await db.Set<PurchaseBill>().AsNoTracking().Where(b => b.PurchaseOrderId == purchaseOrderId)
            .OrderBy(b => b.BillDate).ThenBy(b => b.PurchaseBillId)
            .Select(b => new BillRow
            {
                PurchaseBillId = b.PurchaseBillId, PurchaseOrderId = b.PurchaseOrderId, SupplierId = b.SupplierId, BillNumber = b.BillNumber,
                SupplierBillNo = b.SupplierBillNo, BillDate = b.BillDate, DueDate = b.DueDate, BillTotal = b.BillTotal, Status = b.Status
            }).ToListAsync(ct);
        var paid = await PaidByBillAsync(bills.Select(b => b.PurchaseBillId).ToList(), ct);
        DateOnly today = Today;
        var rows = bills.Select(b =>
        {
            decimal p = paid.GetValueOrDefault(b.PurchaseBillId);
            decimal balance = b.Status == PurchaseBillStatus.Cancelled ? 0m : b.BillTotal - p;
            bool overdue = PurchaseWorkflowRules.IsPayable(b.Status) && balance > 0m && b.DueDate < today;
            return new PoBillRowDto(b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.BillDate, b.DueDate, b.BillTotal, p, balance, (byte)b.Status,
                PurchaseWorkflowRules.BillStatusName(b.Status), PurchaseWorkflowRules.PaymentStatusName(b.Status), overdue);
        }).ToList();
        return new PoBillingDetailDto(billing, rows, await EventsAsync(PurchaseWorkflowEntityType.PurchaseOrder, purchaseOrderId, ct));
    }

    public async Task<PoBillPrefillV2Dto> GetBillPrefillAsync(long purchaseOrderId, decimal? sharePercent, CancellationToken ct = default)
    {
        PurchaseOrder po = await db.PurchaseOrders.AsNoTracking().Include(p => p.Lines)
            .FirstOrDefaultAsync(p => p.PurchaseOrderId == purchaseOrderId, ct) ?? throw new NotFoundException("PurchaseOrder", purchaseOrderId);
        if (!PurchaseWorkflowRules.CanBill(po.Status))
        {
            throw new BusinessRuleException($"{po.PoNumber} is {PurchaseWorkflowRules.PoStatusName(po.Status).ToLowerInvariant()}, so a bill cannot be raised against it. Only an approved or sent purchase order can be billed.",
                "PO_NOT_BILLABLE");
        }
        var existing = await db.Set<PurchaseBill>().AsNoTracking()
            .Where(b => b.PurchaseOrderId == purchaseOrderId && b.Status != PurchaseBillStatus.Cancelled && b.Status != PurchaseBillStatus.Rejected)
            .Select(b => new { b.BillNumber, b.SupplierBillNo, b.BillTotal }).ToListAsync(ct);
        decimal billable = PurchaseWorkflowRules.BillableValue(po);
        decimal already = existing.Sum(b => b.BillTotal);
        decimal remaining = Math.Max(0m, billable - already);
        if (remaining <= PurchaseWorkflowRules.Tolerance)
        {
            throw new BusinessRuleException($"{po.PoNumber} is fully billed ({PurchaseWorkflowRules.Money(already)} of {PurchaseWorkflowRules.Money(billable)}). Nothing is left to bill on it.",
                "PO_FULLY_BILLED");
        }
        decimal share = sharePercent ?? (billable > 0m ? remaining / billable * 100m : 0m);
        share = Math.Round(Math.Clamp(share, 0.01m, 100m), 4);
        decimal f = share / 100m;

        // Line value after the line discount and its share of the PO discount, scaled to the share.
        var lines = new List<(string Description, string? Hsn, decimal Qty, decimal Rate, decimal Gst)>();
        foreach (PurchaseOrderLine l in po.Lines.OrderBy(l => l.LineNumber))
        {
            if (l.Quantity <= 0m || l.LineAmount <= 0m) continue;
            decimal rate = PurchaseWorkflowRules.Round(l.LineAmount / l.Quantity);
            decimal qty = f == 1m ? l.Quantity : Math.Round(l.Quantity * f, 3, MidpointRounding.AwayFromZero);
            string description = l.ItemName;
            if (f == 1m && PurchaseWorkflowRules.Round(qty * rate) != l.LineAmount)
            {
                // The discount does not divide evenly per unit: bill the line as one lot at its exact value.
                description = $"{l.ItemName} ({l.Quantity:0.###}{(string.IsNullOrWhiteSpace(l.Unit) ? "" : " " + l.Unit)})";
                qty = 1m;
                rate = l.LineAmount;
            }
            if (qty <= 0m) qty = 0.001m;
            lines.Add((description, l.HsnSacCode, qty, rate, l.TaxPercent));
        }
        if (po.AdjustmentAmount > 0m)
        {
            lines.Add((po.AdjustmentLabel ?? "Adjustment", null, 1m, PurchaseWorkflowRules.Round(po.AdjustmentAmount * f), 0m));
        }

        decimal Total() => lines.Sum(x =>
        {
            decimal taxable = PurchaseWorkflowRules.Round(x.Qty * x.Rate);
            return taxable + PurchaseWorkflowRules.Round(taxable * x.Gst / 100m);
        });
        // Never prefill more than is left to bill: trim the largest line until it fits.
        decimal target = Math.Min(remaining, PurchaseWorkflowRules.Round(billable * f));
        for (int guard = 0; guard < 5000 && lines.Count > 0 && Total() > target + PurchaseWorkflowRules.Tolerance; guard++)
        {
            int i = lines.Select((x, n) => (x, n)).OrderByDescending(t => t.x.Qty * t.x.Rate).First().n;
            var x = lines[i];
            decimal over = Total() - target;
            if (x.Qty > 1m && x.Qty * x.Rate > over)
            {
                lines[i] = (x.Description, x.Hsn, Math.Max(0.001m, x.Qty - 0.001m), x.Rate, x.Gst);
            }
            else
            {
                decimal cut = Math.Max(0.01m, PurchaseWorkflowRules.Round(over / (1m + x.Gst / 100m) / Math.Max(x.Qty, 0.001m)));
                lines[i] = (x.Description, x.Hsn, x.Qty, Math.Max(0.01m, x.Rate - cut), x.Gst);
            }
        }

        string? section = po.TdsCode == null ? null : new string(po.TdsCode.TakeWhile(char.IsLetterOrDigit).ToArray());
        if (section != null && section.Length > 4) section = section[..4];
        var result = lines.Select(x => new SavePurchaseBillLineRequest(x.Description, x.Hsn, x.Qty, x.Rate, x.Gst)).ToList();
        return new PoBillPrefillV2Dto(po.PurchaseOrderId, po.PoNumber, po.SupplierId, po.LocationId, section, billable, already, remaining, share,
            result, Total(), existing.Select(b => b.SupplierBillNo).ToList());
    }

    /// <summary>Edit a Draft (the existing PO edit) or a PO awaiting approval: that one is put
    /// back to Draft for the existing edit and returned to Pending approval straight after, with
    /// the edit in its history, so the approver sees the new version.</summary>
    public async Task<PurchaseOrderDto> UpdatePurchaseOrderAsync(long purchaseOrderId, SavePurchaseOrderRequest request, CancellationToken ct = default)
    {
        PurchaseOrder order = await db.PurchaseOrders.FirstOrDefaultAsync(p => p.PurchaseOrderId == purchaseOrderId, ct)
                              ?? throw new NotFoundException("PurchaseOrder", purchaseOrderId);
        if (order.Status == PurchaseOrderStatus.Draft) return await purchaseOrders.UpdateAsync(purchaseOrderId, request, ct);
        if (order.Status != PurchaseOrderStatus.PendingApproval)
        {
            throw new BusinessRuleException("Only a draft or pending-approval purchase order can be edited. Once approved it is frozen; cancel it and raise a new PO instead.",
                "PO_NOT_EDITABLE");
        }
        order.Status = PurchaseOrderStatus.Draft;
        await db.SaveChangesAsync(ct);
        PurchaseOrderDto updated;
        try
        {
            updated = await purchaseOrders.UpdateAsync(purchaseOrderId, request, ct);
        }
        finally
        {
            db.ChangeTracker.Clear();
            PurchaseOrder back = await db.PurchaseOrders.FirstAsync(p => p.PurchaseOrderId == purchaseOrderId, ct);
            back.Status = PurchaseOrderStatus.PendingApproval;
            await db.SaveChangesAsync(ct);
        }
        PurchaseOrder saved = await db.PurchaseOrders.FirstAsync(p => p.PurchaseOrderId == purchaseOrderId, ct);
        db.PurchaseOrderStatusHistory.Add(new PurchaseOrderStatusHistory
        {
            PurchaseOrderId = purchaseOrderId,
            FromStatus = PurchaseOrderStatus.PendingApproval,
            ToStatus = PurchaseOrderStatus.PendingApproval,
            Action = "Edited",
            ChangedByUserId = currentUser.UserId,
            ChangedUtc = clock.UtcNow,
            Reason = "Edited while awaiting approval"
        });
        AddEvent(PurchaseWorkflowEntityType.PurchaseOrder, purchaseOrderId, "Edited while awaiting approval",
            $"New total {PurchaseWorkflowRules.Money(saved.TotalAmount)}.", saved.TotalAmount);
        await db.SaveChangesAsync(ct);
        return await purchaseOrders.GetPurchaseOrderAsync(purchaseOrderId, ct);
    }

    public async Task<PoEmailResultDto> EmailPurchaseOrderAsync(long purchaseOrderId, EmailPurchaseOrderRequest request, CancellationToken ct = default)
    {
        PurchaseOrder po = await db.PurchaseOrders.AsNoTracking().FirstOrDefaultAsync(p => p.PurchaseOrderId == purchaseOrderId, ct)
                           ?? throw new NotFoundException("PurchaseOrder", purchaseOrderId);
        if (po.Status is PurchaseOrderStatus.Draft or PurchaseOrderStatus.PendingApproval)
            throw new BusinessRuleException("Approve the purchase order before emailing it to the supplier.", "PO_NOT_APPROVED");
        if (po.Status == PurchaseOrderStatus.Cancelled)
            throw new BusinessRuleException("This purchase order is cancelled, so it cannot be emailed.", "PO_CANCELLED");
        Supplier supplier = await db.Suppliers.IgnoreQueryFilters().AsNoTracking().FirstAsync(s => s.SupplierId == po.SupplierId, ct);
        string to = (string.IsNullOrWhiteSpace(request.To) ? supplier.Email : request.To)?.Trim() ?? "";
        if (to.Length == 0)
            throw new BusinessRuleException($"{supplier.SupplierName} has no email address. Add it on the Suppliers page, or type the address here.", "NO_SUPPLIER_EMAIL");
        string? cc = string.IsNullOrWhiteSpace(request.Cc) ? null : request.Cc.Trim();
        string companyName = await settings.GetStringAsync("Company.Name", "Regalis WorkSpace", ct);
        string subject = string.IsNullOrWhiteSpace(request.Subject) ? $"Purchase order {po.PoNumber} from {companyName}" : request.Subject.Trim();
        if (subject.Length > 200) subject = subject[..200];
        string note = string.IsNullOrWhiteSpace(request.Message)
            ? "Please find our purchase order attached. Kindly confirm receipt and the delivery date."
            : request.Message.Trim();
        string body = "<p>Dear " + WebUtility.HtmlEncode(supplier.ContactPerson ?? supplier.SupplierName) + ",</p>"
                      + "<p>" + WebUtility.HtmlEncode(note).Replace("\n", "<br>") + "</p>"
                      + $"<p><b>Purchase order:</b> {WebUtility.HtmlEncode(po.PoNumber)}<br><b>Date:</b> {po.PoDate:dd MMM yyyy}"
                      + (po.ExpectedDeliveryDate != null ? $"<br><b>Deliver by:</b> {po.ExpectedDeliveryDate:dd MMM yyyy}" : "")
                      + $"<br><b>Total:</b> Rs {po.TotalAmount:N2}</p>"
                      + "<p>Please quote this purchase order number and our GSTIN on your invoice.</p>"
                      + "<p>Regards,<br>" + WebUtility.HtmlEncode(companyName) + "</p>";
        byte[] pdf = await purchaseOrders.GetPdfAsync(purchaseOrderId, ct);
        string fileName = $"{po.PoNumber.Replace('/', '-')}.pdf";
        QuotationDeliveryResult result = await mail.SendEmailAsync(
            new QuotationEmailMessage(to, cc, null, subject, body, new[] { new QuotationOutboundFile(fileName, "application/pdf", pdf) }), ct);
        if (!result.Succeeded)
        {
            AddEvent(PurchaseWorkflowEntityType.PurchaseOrder, purchaseOrderId, "Email failed", $"To {to}: {result.FailureReason}");
            await db.SaveChangesAsync(ct);
            throw new BusinessRuleException(result.FailureReason ?? "The email could not be sent.", "EMAIL_FAILED");
        }
        AddEvent(PurchaseWorkflowEntityType.PurchaseOrder, purchaseOrderId, "Emailed to supplier",
            $"To {to}" + (cc != null ? $", cc {cc}" : "") + $" with {fileName}.");
        await db.SaveChangesAsync(ct);
        bool marked = false;
        byte status = (byte)po.Status;
        if (request.MarkAsSent && po.Status == PurchaseOrderStatus.Approved)
        {
            PurchaseOrderDto sent = await purchaseOrders.SendAsync(purchaseOrderId, ct);
            marked = true;
            status = sent.Status;
        }
        return new PoEmailResultDto(to, cc, marked, status,
            $"{po.PoNumber} emailed to {to}." + (marked ? " It is now marked as sent." : ""));
    }
}
