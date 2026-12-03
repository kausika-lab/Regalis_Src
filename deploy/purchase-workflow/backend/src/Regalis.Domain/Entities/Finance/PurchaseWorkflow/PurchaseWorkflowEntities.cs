using System;
using Regalis.Domain.Common;

namespace Regalis.Domain.Entities.Finance.PurchaseWorkflow;

/// <summary>What a <see cref="PurchaseWorkflowEvent"/> is about.</summary>
public enum PurchaseWorkflowEntityType : byte
{
    PurchaseOrder = 1,
    PurchaseBill = 2,
    VendorPayment = 3,
    Supplier = 4,
    Expense = 5
}

/// <summary>Where a purchase order stands against its bills, by amount (not per line).
/// Derived from the bills every time; never stored.</summary>
public enum PurchaseOrderBillingStatus : byte
{
    NotBilled = 1,
    PartiallyBilled = 2,
    FullyBilled = 3
}

/// <summary>
/// TRN_PurchaseWorkflowEvent - append-only history of the connected purchase workflow:
/// a PO moving to Partially / Fully Billed (and back when a bill is cancelled), a PO
/// emailed to the supplier or edited while awaiting approval, a vendor payment recorded
/// or reversed. Never updated, never deleted.
/// </summary>
public class PurchaseWorkflowEvent
{
    public long PurchaseWorkflowEventId { get; set; }
    public PurchaseWorkflowEntityType EntityType { get; set; }
    public long EntityId { get; set; }
    public string EventType { get; set; } = string.Empty;
    public string? Detail { get; set; }
    public decimal? Amount { get; set; }
    public long? UserId { get; set; }
    public DateTime EventUtc { get; set; }
}

/// <summary>
/// TRN_VendorPaymentRequest - one row per idempotency key sent with a vendor payment from
/// the screen. A second request with the same key gets the first payment back instead of
/// a second payment (double click, retry after a dropped connection).
/// </summary>
public class VendorPaymentRequest
{
    public long VendorPaymentRequestId { get; set; }
    public string IdempotencyKey { get; set; } = string.Empty;
    public int SupplierId { get; set; }
    public long? VendorPaymentId { get; set; }
    /// <summary>SHA-256 of what was asked (supplier, date, mode, account, reference, amount, bills): the
    /// same key with a different payment is refused.</summary>
    public string? RequestHash { get; set; }
    public long UserId { get; set; }
    public DateTime CreatedUtc { get; set; }
}

/// <summary>
/// TRN_ExpenseDetail - 1:1 side table of TRN_Expense for what the expense voucher has no
/// column for: a vendor typed by hand (when it is not a supplier on record), the GST in
/// the amount, and the payment reference (UTR, cheque or card slip number).
/// </summary>
public class ExpenseDetail : AuditableEntity
{
    public long ExpenseId { get; set; }
    public string? VendorName { get; set; }
    public decimal? GstRate { get; set; }
    public decimal GstAmount { get; set; }
    public string? PaymentReference { get; set; }
}
