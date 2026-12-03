using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using Regalis.Application.Finance.Billing;

namespace Regalis.Application.Finance.PurchaseWorkflow;

// ── History ─────────────────────────────────────────────────────────────────────────

public record WorkflowEventDto(string EventType, string? Detail, decimal? Amount, string? UserName, DateTime EventUtc);

// ── Purchase orders against their bills (by amount) ─────────────────────────────────

/// <summary>BillableValue is what bills are counted against: the PO's taxable value + GST
/// + adjustment, i.e. its total before TDS (TDS is deducted when the bill is paid).
/// BillingStatus: 1 not billed, 2 partially billed, 3 fully billed.</summary>
public record PoBillingDto(long PurchaseOrderId, string PoNumber, int SupplierId, byte Status, decimal TotalAmount, decimal BillableValue,
    decimal Billed, decimal Remaining, int BillCount, byte BillingStatus, string BillingStatusName, string WorkflowStatusName,
    decimal Paid, decimal Outstanding);

public record PoBillRowDto(long PurchaseBillId, string BillNumber, string SupplierBillNo, DateOnly BillDate, DateOnly DueDate, decimal BillTotal,
    decimal Paid, decimal Balance, byte Status, string StatusName, string PaymentStatusName, bool IsOverdue);

public record PoBillingDetailDto(PoBillingDto Billing, IReadOnlyList<PoBillRowDto> Bills, IReadOnlyList<WorkflowEventDto> Events);

/// <summary>Lines of a PO ready for a bill: line discounts and the PO discount are already
/// in the rate, and the lines are scaled to <see cref="SharePercent"/> of the PO.</summary>
public record PoBillPrefillV2Dto(long PurchaseOrderId, string PoNumber, int SupplierId, int LocationId, string? TdsSection,
    decimal BillableValue, decimal AlreadyBilled, decimal Remaining, decimal SharePercent, IReadOnlyList<SavePurchaseBillLineRequest> Lines,
    decimal LinesTotal, IReadOnlyList<string> ExistingBills);

public record EmailPurchaseOrderRequest(string? To, string? Cc, string? Subject, string? Message, bool MarkAsSent = true);

public record PoEmailResultDto(string To, string? Cc, bool MarkedSent, byte Status, string Message);

// ── Suppliers ────────────────────────────────────────────────────────────────────────

public record SupplierPoRowDto(long PurchaseOrderId, string PoNumber, DateOnly PoDate, decimal TotalAmount, byte Status, string WorkflowStatusName,
    decimal Billed, decimal Remaining, byte BillingStatus);

public record SupplierBillRowDto(long PurchaseBillId, string BillNumber, string SupplierBillNo, DateOnly BillDate, DateOnly DueDate, string? PoNumber,
    decimal BillTotal, decimal Paid, decimal Balance, byte Status, string StatusName, string PaymentStatusName, bool IsOverdue);

public record SupplierPaymentRowDto(long VendorPaymentId, string PaymentNumber, DateOnly PaidOn, decimal Amount, decimal TdsAmount, string ModeName,
    string? Reference, string? Bills, bool IsReversed, string? ReverseReason);

/// <summary>PoValue: POs not cancelled (their total). Billed: bills on the books (approved,
/// part paid, paid, on hold). Paid: live payments (cash + TDS) against those bills.
/// Outstanding: what is still owed on them. Awaiting: bills entered but not yet approved.</summary>
public record SupplierTotalsDto(int PoCount, decimal PoValue, int BillCount, decimal Billed, decimal Paid, decimal Outstanding,
    decimal Overdue, int AwaitingCount, decimal AwaitingValue, decimal AdvanceAvailable);

public record SupplierOverviewDto(int SupplierId, string SupplierCode, string SupplierName, string? ContactPerson, string? Email, string? MobileNumber,
    string? Gstin, string? Pan, string? AddressLine, string? City, string? State, string? Pincode, string? PaymentTerms, string? Notes, bool IsActive,
    SupplierTotalsDto Totals, IReadOnlyList<SupplierPoRowDto> PurchaseOrders, IReadOnlyList<SupplierBillRowDto> Bills,
    IReadOnlyList<SupplierPaymentRowDto> Payments, bool CanDelete, string? DeleteBlockedReason);

// ── Vendor payments ──────────────────────────────────────────────────────────────────

/// <summary>The existing vendor-payment body plus an idempotency key made by the screen
/// when the dialog opens (one key per intended payment).</summary>
public record RecordVendorPaymentRequest(string? IdempotencyKey, int SupplierId, DateOnly PaidOn, int? BankAccountId, bool FromPettyCash, byte Mode,
    string? Reference, string? Note, decimal Amount, decimal AdvanceToAdjust, List<VendorAllocationRequest> Allocations);

public record RecordVendorPaymentResultDto(VendorPaymentDto Payment, string Message, bool Replayed);

// ── Dashboard ────────────────────────────────────────────────────────────────────────

public class PurchaseDashboardRequest
{
    public DateOnly? From { get; set; }
    public DateOnly? To { get; set; }
    public int? SupplierId { get; set; }
}

public record DashboardSupplierRowDto(int SupplierId, string SupplierName, decimal Billed, decimal Paid, decimal Outstanding, decimal Overdue);

public record DashboardOverdueRowDto(long PurchaseBillId, string BillNumber, string SupplierBillNo, int SupplierId, string SupplierName, DateOnly DueDate,
    int DaysLate, decimal Balance);

public record PurchaseDashboardDto(DateOnly? From, DateOnly? To, int? SupplierId, int TotalPos, decimal TotalPoValue, int TotalBills, decimal TotalBilled,
    decimal TotalPaid, decimal TotalOutstanding, decimal TotalExpenses, int OverdueBills, decimal OverdueAmount, int AwaitingApprovalBills,
    IReadOnlyList<DashboardSupplierRowDto> Suppliers, IReadOnlyList<DashboardOverdueRowDto> Overdue);

// ── Expenses ─────────────────────────────────────────────────────────────────────────

public record ExpenseDetailDto(long ExpenseId, string? VendorName, decimal? GstRate, decimal GstAmount, string? PaymentReference);

public record SaveExpenseDetailRequest(string? VendorName, decimal? GstRate, decimal? GstAmount, string? PaymentReference);

public class ExpenseReportRequest
{
    public DateOnly? From { get; set; }
    public DateOnly? To { get; set; }
    public string? Category { get; set; }
    public int? SupplierId { get; set; }
    /// <summary>Matches the supplier name or the vendor typed on the expense (contains).</summary>
    public string? Vendor { get; set; }
}

public record ExpenseReportGroupDto(string Name, decimal Amount, decimal GstAmount, int Count);

public record ExpenseReportRowDto(long ExpenseId, string ExpenseNumber, DateOnly ExpenseDate, string Category, string Description, string? Vendor,
    decimal Amount, decimal GstAmount, string PaymentMode, string? PaymentReference);

public record ExpenseReportDto(DateOnly? From, DateOnly? To, decimal Total, decimal GstTotal, int Count, IReadOnlyList<ExpenseReportGroupDto> ByCategory,
    IReadOnlyList<ExpenseReportGroupDto> ByVendor, IReadOnlyList<ExpenseReportGroupDto> ByMonth, IReadOnlyList<ExpenseReportRowDto> Rows);

// ── Service ──────────────────────────────────────────────────────────────────────────

public interface IPurchaseWorkflowService
{
    Task<IReadOnlyList<PoBillingDto>> GetPoBillingAsync(IReadOnlyList<long> purchaseOrderIds, CancellationToken ct = default);
    Task<PoBillingDetailDto> GetPoBillingDetailAsync(long purchaseOrderId, CancellationToken ct = default);
    Task<PoBillPrefillV2Dto> GetBillPrefillAsync(long purchaseOrderId, decimal? sharePercent, CancellationToken ct = default);
    Task<PurchaseOrderDto> UpdatePurchaseOrderAsync(long purchaseOrderId, SavePurchaseOrderRequest request, CancellationToken ct = default);
    Task<PoEmailResultDto> EmailPurchaseOrderAsync(long purchaseOrderId, EmailPurchaseOrderRequest request, CancellationToken ct = default);

    Task<SupplierOverviewDto> GetSupplierOverviewAsync(int supplierId, CancellationToken ct = default);

    Task<RecordVendorPaymentResultDto> RecordPaymentAsync(RecordVendorPaymentRequest request, CancellationToken ct = default);
    Task<IReadOnlyList<WorkflowEventDto>> GetPaymentHistoryAsync(long vendorPaymentId, CancellationToken ct = default);

    Task<byte[]> GetBillPdfAsync(long purchaseBillId, CancellationToken ct = default);
    Task<byte[]> GetPaymentReceiptPdfAsync(long vendorPaymentId, CancellationToken ct = default);

    Task<PurchaseDashboardDto> GetDashboardAsync(PurchaseDashboardRequest request, CancellationToken ct = default);

    Task<IReadOnlyList<ExpenseDetailDto>> GetExpenseDetailsAsync(IReadOnlyList<long> expenseIds, CancellationToken ct = default);
    Task<ExpenseDetailDto> SaveExpenseDetailAsync(long expenseId, SaveExpenseDetailRequest request, CancellationToken ct = default);
    Task<ExpenseReportDto> GetExpenseReportAsync(ExpenseReportRequest request, CancellationToken ct = default);
}
