using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

public partial class PurchaseWorkflowService
{
    // ── Purchase dashboard ───────────────────────────────────────────────────────────

    /// <summary>
    /// The date range applies to the PO date (POs), the bill date (bills, outstanding, overdue),
    /// the payment date (paid) and the expense date (expenses); the supplier filter to all five.
    /// Bills count when they are on the books (approved, part paid, paid, on hold); bills not yet
    /// approved are shown apart. Paid is cash paid plus TDS deducted on live payments.
    /// Outstanding and overdue are as of today.
    /// </summary>
    public async Task<PurchaseDashboardDto> GetDashboardAsync(PurchaseDashboardRequest request, CancellationToken ct = default)
    {
        if (request.From != null && request.To != null && request.To < request.From)
            throw new BusinessRuleException("The 'to' date is before the 'from' date.", "BAD_RANGE");
        DateOnly today = Today;
        DateOnly? from = request.From, to = request.To;
        int? supplierId = request.SupplierId;

        IQueryable<PurchaseOrder> poq = db.PurchaseOrders.AsNoTracking().Where(p => p.Status != PurchaseOrderStatus.Cancelled);
        if (supplierId != null) poq = poq.Where(p => p.SupplierId == supplierId);
        if (from != null) poq = poq.Where(p => p.PoDate >= from);
        if (to != null) poq = poq.Where(p => p.PoDate <= to);
        int totalPos = await poq.CountAsync(ct);
        decimal poValue = await poq.SumAsync(p => (decimal?)p.TotalAmount, ct) ?? 0m;

        IQueryable<PurchaseBill> bq = db.Set<PurchaseBill>().AsNoTracking();
        if (supplierId != null) bq = bq.Where(b => b.SupplierId == supplierId);
        if (from != null) bq = bq.Where(b => b.BillDate >= from);
        if (to != null) bq = bq.Where(b => b.BillDate <= to);
        var bills = await bq.Where(b => b.Status == PurchaseBillStatus.Approved || b.Status == PurchaseBillStatus.PartPaid || b.Status == PurchaseBillStatus.Paid
                                        || b.Status == PurchaseBillStatus.OnHold || b.Status == PurchaseBillStatus.AwaitingApproval)
            .Select(b => new { b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.SupplierId, b.DueDate, b.BillTotal, b.Status }).ToListAsync(ct);
        var paid = await PaidByBillAsync(bills.Select(b => b.PurchaseBillId).ToList(), ct);
        var onBooks = bills.Where(b => PurchaseWorkflowRules.OnBooks(b.Status)).ToList();
        var awaiting = bills.Where(b => b.Status == PurchaseBillStatus.AwaitingApproval).ToList();

        IQueryable<VendorPayment> vq = db.Set<VendorPayment>().AsNoTracking().Where(v => !v.IsReversed);
        if (supplierId != null) vq = vq.Where(v => v.SupplierId == supplierId);
        if (from != null) vq = vq.Where(v => v.PaidOn >= from);
        if (to != null) vq = vq.Where(v => v.PaidOn <= to);
        decimal totalPaid = await vq.SumAsync(v => (decimal?)(v.Amount + v.TdsAmount), ct) ?? 0m;

        IQueryable<Expense> eq = db.Expenses.AsNoTracking();
        if (supplierId != null) eq = eq.Where(e => e.SupplierId == supplierId);
        if (from != null) eq = eq.Where(e => e.ExpenseDate >= from);
        if (to != null) eq = eq.Where(e => e.ExpenseDate <= to);
        decimal expenses = await eq.SumAsync(e => (decimal?)(e.Amount + e.AdjustmentTotal), ct) ?? 0m;

        var supplierIds = onBooks.Select(b => b.SupplierId).Distinct().ToList();
        var names = await db.Suppliers.IgnoreQueryFilters().AsNoTracking().Where(s => supplierIds.Contains(s.SupplierId))
            .ToDictionaryAsync(s => s.SupplierId, s => s.SupplierName, ct);
        var balances = onBooks.Select(b => new
        {
            b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.SupplierId, b.DueDate, b.BillTotal, b.Status,
            Paid = paid.GetValueOrDefault(b.PurchaseBillId),
            Balance = b.BillTotal - paid.GetValueOrDefault(b.PurchaseBillId)
        }).ToList();
        var overdue = balances.Where(b => PurchaseWorkflowRules.IsPayable(b.Status) && b.Balance > 0m && b.DueDate < today)
            .OrderBy(b => b.DueDate).ToList();
        var suppliers = balances.GroupBy(b => b.SupplierId)
            .Select(g => new DashboardSupplierRowDto(g.Key, names.GetValueOrDefault(g.Key) ?? $"Supplier {g.Key}", g.Sum(x => x.BillTotal), g.Sum(x => x.Paid),
                g.Sum(x => x.Balance), g.Where(x => PurchaseWorkflowRules.IsPayable(x.Status) && x.Balance > 0m && x.DueDate < today).Sum(x => x.Balance)))
            .OrderByDescending(x => x.Outstanding).ThenByDescending(x => x.Billed).Take(10).ToList();

        return new PurchaseDashboardDto(from, to, supplierId, totalPos, poValue, onBooks.Count, onBooks.Sum(b => b.BillTotal), totalPaid,
            balances.Sum(b => b.Balance), expenses, overdue.Count, overdue.Sum(b => b.Balance), awaiting.Count, suppliers,
            overdue.Take(20).Select(b => new DashboardOverdueRowDto(b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.SupplierId,
                names.GetValueOrDefault(b.SupplierId) ?? "", b.DueDate, today.DayNumber - b.DueDate.DayNumber, b.Balance)).ToList());
    }

    // ── Expense extras ───────────────────────────────────────────────────────────────

    public async Task<IReadOnlyList<ExpenseDetailDto>> GetExpenseDetailsAsync(IReadOnlyList<long> expenseIds, CancellationToken ct = default)
    {
        var ids = (expenseIds ?? Array.Empty<long>()).Distinct().Take(500).ToList();
        if (ids.Count == 0) return Array.Empty<ExpenseDetailDto>();
        return await db.Set<ExpenseDetail>().AsNoTracking().Where(d => ids.Contains(d.ExpenseId))
            .Select(d => new ExpenseDetailDto(d.ExpenseId, d.VendorName, d.GstRate, d.GstAmount, d.PaymentReference)).ToListAsync(ct);
    }

    public async Task<ExpenseDetailDto> SaveExpenseDetailAsync(long expenseId, SaveExpenseDetailRequest request, CancellationToken ct = default)
    {
        Expense expense = await db.Expenses.AsNoTracking().FirstOrDefaultAsync(e => e.ExpenseId == expenseId, ct)
                          ?? throw new NotFoundException("Expense", expenseId);
        // Same split as the voucher: EXPENSE.EDIT changes any expense; EXPENSE.CREATE only adds
        // these details to an expense the same person entered.
        if (!currentUser.HasPermission("EXPENSE.EDIT") && expense.EnteredByUserId != currentUser.UserId)
            throw new ForbiddenException("Only someone with expense edit rights can change another person's expense.");
        string? vendor = string.IsNullOrWhiteSpace(request.VendorName) ? null : request.VendorName.Trim();
        string? reference = string.IsNullOrWhiteSpace(request.PaymentReference) ? null : request.PaymentReference.Trim();
        if (vendor is { Length: > 200 }) throw new BusinessRuleException("The vendor name can be up to 200 characters.");
        if (reference is { Length: > 100 }) throw new BusinessRuleException("The payment reference can be up to 100 characters.");
        if (request.GstRate is < 0m or > 28m) throw new BusinessRuleException("GST must be between 0% and 28%.");
        decimal net = expense.Amount + expense.AdjustmentTotal;
        decimal gst = request.GstAmount ?? (request.GstRate is > 0m
            ? PurchaseWorkflowRules.Round(expense.Amount * request.GstRate.Value / (100m + request.GstRate.Value))
            : 0m);
        gst = PurchaseWorkflowRules.Round(gst);
        if (gst < 0m) throw new BusinessRuleException("GST cannot be negative.");
        if (gst > net) throw new BusinessRuleException($"The GST ({PurchaseWorkflowRules.Money(gst)}) cannot be more than the expense amount ({PurchaseWorkflowRules.Money(net)}).");

        ExpenseDetail? d = await db.Set<ExpenseDetail>().FirstOrDefaultAsync(x => x.ExpenseId == expenseId, ct);
        if (d == null)
        {
            d = new ExpenseDetail { ExpenseId = expenseId };
            db.Set<ExpenseDetail>().Add(d);
        }
        d.VendorName = vendor;
        d.GstRate = request.GstRate;
        d.GstAmount = gst;
        d.PaymentReference = reference;
        await db.SaveChangesAsync(ct);
        return new ExpenseDetailDto(d.ExpenseId, d.VendorName, d.GstRate, d.GstAmount, d.PaymentReference);
    }

    private sealed class ExpenseRow
    {
        public long ExpenseId { get; init; }
        public string ExpenseNumber { get; init; } = "";
        public DateOnly ExpenseDate { get; init; }
        public string Category { get; init; } = "";
        public string Description { get; init; } = "";
        public decimal Net { get; init; }
        public PaymentMethod PaymentMethod { get; init; }
        public int? SupplierId { get; init; }
        public string? SupplierName { get; set; }
        public string? VendorName { get; init; }
        public decimal GstAmount { get; init; }
        public string? PaymentReference { get; init; }
    }

    /// <summary>Totals of the expense register for a filter: by category, by vendor (supplier
    /// on record, else the vendor typed on the expense), by month, with the GST in them.</summary>
    public async Task<ExpenseReportDto> GetExpenseReportAsync(ExpenseReportRequest request, CancellationToken ct = default)
    {
        if (request.From != null && request.To != null && request.To < request.From)
            throw new BusinessRuleException("The 'to' date is before the 'from' date.", "BAD_RANGE");
        IQueryable<Expense> q = db.Expenses.AsNoTracking();
        if (request.From != null) q = q.Where(e => e.ExpenseDate >= request.From);
        if (request.To != null) q = q.Where(e => e.ExpenseDate <= request.To);
        if (!string.IsNullOrWhiteSpace(request.Category)) q = q.Where(e => e.Category == request.Category);
        if (request.SupplierId != null) q = q.Where(e => e.SupplierId == request.SupplierId);

        // Supplier names are read apart: IgnoreQueryFilters() inside this join would also bring
        // back deleted expenses.
        var supplierNames = await db.Suppliers.IgnoreQueryFilters().AsNoTracking().ToDictionaryAsync(s => s.SupplierId, s => s.SupplierName, ct);
        var rows = await (from e in q
                          join d in db.Set<ExpenseDetail>() on e.ExpenseId equals d.ExpenseId into dj
                          from d in dj.DefaultIfEmpty()
                          orderby e.ExpenseDate descending, e.ExpenseId descending
                          select new ExpenseRow
                          {
                              ExpenseId = e.ExpenseId,
                              ExpenseNumber = e.ExpenseNumber,
                              ExpenseDate = e.ExpenseDate,
                              Category = e.Category,
                              Description = e.Description,
                              Net = e.Amount + e.AdjustmentTotal,
                              PaymentMethod = e.PaymentMethod,
                              SupplierId = e.SupplierId,
                              VendorName = d != null ? d.VendorName : null,
                              GstAmount = d != null ? d.GstAmount : 0m,
                              PaymentReference = d != null ? d.PaymentReference : null
                          }).ToListAsync(ct);
        foreach (ExpenseRow r in rows) r.SupplierName = r.SupplierId != null ? supplierNames.GetValueOrDefault(r.SupplierId.Value) : null;
        if (!string.IsNullOrWhiteSpace(request.Vendor))
        {
            string v = request.Vendor.Trim();
            rows = rows.Where(r => (r.SupplierName ?? "").Contains(v, StringComparison.OrdinalIgnoreCase)
                                   || (r.VendorName ?? "").Contains(v, StringComparison.OrdinalIgnoreCase)).ToList();
        }
        static string VendorOf(ExpenseRow r) => r.SupplierName ?? r.VendorName ?? "No vendor";
        static List<ExpenseReportGroupDto> Group(IEnumerable<ExpenseRow> src, Func<ExpenseRow, string> key) =>
            src.GroupBy(key).Select(g => new ExpenseReportGroupDto(g.Key, g.Sum(x => x.Net), g.Sum(x => x.GstAmount), g.Count()))
                .OrderByDescending(g => g.Amount).ToList();
        var byMonth = rows.GroupBy(r => r.ExpenseDate.ToString("yyyy-MM", CultureInfo.InvariantCulture))
            .Select(g => new ExpenseReportGroupDto(g.Key, g.Sum(x => x.Net), g.Sum(x => x.GstAmount), g.Count())).OrderBy(g => g.Name).ToList();
        return new ExpenseReportDto(request.From, request.To, rows.Sum(r => r.Net), rows.Sum(r => r.GstAmount), rows.Count,
            Group(rows, r => r.Category), Group(rows, VendorOf), byMonth,
            rows.Take(500).Select(r => new ExpenseReportRowDto(r.ExpenseId, r.ExpenseNumber, r.ExpenseDate, r.Category, r.Description,
                r.SupplierName ?? r.VendorName, r.Net, r.GstAmount, MethodName(r.PaymentMethod), r.PaymentReference)).ToList());
    }

    private static string MethodName(PaymentMethod m) => m switch
    {
        PaymentMethod.Wallet => "Wallet",
        PaymentMethod.Upi => "UPI",
        PaymentMethod.CreditCard => "Credit card",
        PaymentMethod.DebitCard => "Debit card",
        PaymentMethod.NetBanking => "Net banking",
        PaymentMethod.Cash => "Cash",
        _ => "Other"
    };
}
