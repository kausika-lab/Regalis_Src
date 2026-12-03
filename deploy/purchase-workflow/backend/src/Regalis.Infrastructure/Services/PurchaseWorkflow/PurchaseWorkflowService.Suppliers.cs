using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

public partial class PurchaseWorkflowService
{
    public async Task<SupplierOverviewDto> GetSupplierOverviewAsync(int supplierId, CancellationToken ct = default)
    {
        Supplier s = await db.Suppliers.AsNoTracking().FirstOrDefaultAsync(x => x.SupplierId == supplierId, ct)
                     ?? throw new NotFoundException("Supplier", supplierId);
        string? pan = await db.Set<SupplierTaxProfile>().AsNoTracking().Where(p => p.SupplierId == supplierId).Select(p => p.Pan).FirstOrDefaultAsync(ct);
        DateOnly today = Today;

        var pos = await PoRows(db.PurchaseOrders.AsNoTracking().Where(p => p.SupplierId == supplierId))
            .OrderByDescending(p => p.PoDate).ThenByDescending(p => p.PurchaseOrderId).ToListAsync(ct);
        var billing = (await BillingOfAsync(pos, ct)).ToDictionary(b => b.PurchaseOrderId);
        var poRows = pos.Select(p =>
        {
            PoBillingDto b = billing[p.PurchaseOrderId];
            return new SupplierPoRowDto(p.PurchaseOrderId, p.PoNumber, p.PoDate, p.TotalAmount, (byte)p.Status, b.WorkflowStatusName, b.Billed, b.Remaining, b.BillingStatus);
        }).ToList();

        var bills = await (from b in db.Set<PurchaseBill>().AsNoTracking()
                           where b.SupplierId == supplierId
                           join po in db.PurchaseOrders on b.PurchaseOrderId equals (long?)po.PurchaseOrderId into pj
                           from po in pj.DefaultIfEmpty()
                           orderby b.BillDate descending, b.PurchaseBillId descending
                           select new { b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.BillDate, b.DueDate, b.BillTotal, b.Status, PoNumber = po != null ? po.PoNumber : null })
            .ToListAsync(ct);
        var paid = await PaidByBillAsync(bills.Select(b => b.PurchaseBillId).ToList(), ct);
        var billRows = bills.Select(b =>
        {
            decimal p = paid.GetValueOrDefault(b.PurchaseBillId);
            decimal balance = b.Status == PurchaseBillStatus.Cancelled ? 0m : b.BillTotal - p;
            bool overdue = PurchaseWorkflowRules.IsPayable(b.Status) && balance > 0m && b.DueDate < today;
            return new SupplierBillRowDto(b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.BillDate, b.DueDate, b.PoNumber, b.BillTotal, p, balance,
                (byte)b.Status, PurchaseWorkflowRules.BillStatusName(b.Status), PurchaseWorkflowRules.PaymentStatusName(b.Status), overdue);
        }).ToList();

        var payments = await db.Set<VendorPayment>().AsNoTracking().Include(v => v.Allocations).Where(v => v.SupplierId == supplierId)
            .OrderByDescending(v => v.PaidOn).ThenByDescending(v => v.VendorPaymentId).ToListAsync(ct);
        var billNumbers = bills.ToDictionary(b => b.PurchaseBillId, b => b.BillNumber);
        var paymentRows = payments.Select(v => new SupplierPaymentRowDto(v.VendorPaymentId, v.PaymentNumber, v.PaidOn, v.Amount, v.TdsAmount,
            PurchaseWorkflowRules.ModeName(v.Mode), v.Reference,
            v.Allocations.Count == 0 ? "Advance" : string.Join(", ", v.Allocations.Select(a => billNumbers.GetValueOrDefault(a.PurchaseBillId) ?? a.PurchaseBillId.ToString())),
            v.IsReversed, v.ReverseReason)).ToList();

        var live = payments.Where(v => !v.IsReversed).ToList();
        var onBooks = billRows.Where(b => PurchaseWorkflowRules.OnBooks((PurchaseBillStatus)b.Status)).ToList();
        var awaiting = billRows.Where(b => b.Status == (byte)PurchaseBillStatus.AwaitingApproval).ToList();
        var notCancelledPos = poRows.Where(p => p.Status != (byte)PurchaseOrderStatus.Cancelled).ToList();
        var totals = new SupplierTotalsDto(notCancelledPos.Count, notCancelledPos.Sum(p => p.TotalAmount), onBooks.Count, onBooks.Sum(b => b.BillTotal),
            onBooks.Sum(b => b.Paid), onBooks.Sum(b => b.Balance), onBooks.Where(b => b.IsOverdue).Sum(b => b.Balance), awaiting.Count,
            awaiting.Sum(b => b.BillTotal), live.Sum(v => v.AdvanceAmount) - live.Sum(v => v.AdvanceAdjusted));

        var reasons = new List<string>();
        if (pos.Count > 0) reasons.Add($"{pos.Count} purchase order{(pos.Count == 1 ? "" : "s")}");
        if (bills.Count > 0) reasons.Add($"{bills.Count} bill{(bills.Count == 1 ? "" : "s")}");
        if (payments.Count > 0) reasons.Add($"{payments.Count} payment{(payments.Count == 1 ? "" : "s")}");
        string? blocked = reasons.Count == 0 ? null
            : $"This supplier has {string.Join(", ", reasons)} on record, so it cannot be deleted: that history has to keep naming it.";

        return new SupplierOverviewDto(s.SupplierId, s.SupplierCode, s.SupplierName, s.ContactPerson, s.Email, s.MobileNumber, s.Gstin, pan,
            s.AddressLine, s.City, s.State, s.Pincode, s.PaymentTerms, s.Notes, s.IsActive, totals, poRows, billRows, paymentRows, blocked == null, blocked);
    }
}
