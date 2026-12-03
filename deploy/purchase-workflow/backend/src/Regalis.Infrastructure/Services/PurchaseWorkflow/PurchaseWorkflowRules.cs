using System;
using System.Globalization;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;
using Regalis.Domain.Enums;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

/// <summary>
/// The rules of the connected purchase workflow, in one place so the service, the
/// interceptor and the PDFs agree:
/// - a PO is billed BY AMOUNT: every bill that is not cancelled counts, at its bill total;
/// - what a PO can be billed for is its value before TDS (taxable + GST + adjustment), because
///   TDS is held back when the bill is paid, not when it is billed;
/// - a PO is Partially Billed above zero and Fully Billed when the bills reach that value.
/// </summary>
public static class PurchaseWorkflowRules
{
    private static readonly CultureInfo India = CultureInfo.GetCultureInfo("en-IN");

    /// <summary>Paisa of slack when comparing rupee sums.</summary>
    public const decimal Tolerance = 0.005m;

    public static decimal BillableValue(PurchaseOrder po) =>
        BillableValue(po.TaxableAmount, po.TaxAmount, po.AdjustmentAmount);

    public static decimal BillableValue(decimal taxable, decimal tax, decimal adjustment) =>
        Math.Round(taxable + tax + adjustment, 2, MidpointRounding.AwayFromZero);

    /// <summary>Cancelled and rejected bills do not count (user decision, 3 Dec 2026); a rejected bill
    /// that is re-submitted counts again and is checked against the cap at that point.</summary>
    public static bool CountsAgainstPo(PurchaseBillStatus status) => status is not (PurchaseBillStatus.Cancelled or PurchaseBillStatus.Rejected);

    /// <summary>GST rates a PO line may carry when Purchase.GstRateOptions is not set; always within the
    /// 0-28% a bill line accepts, so every PO line can be billed.</summary>
    public static readonly decimal[] DefaultGstRates = { 0m, 5m, 12m, 18m, 28m };

    public static PurchaseOrderBillingStatus BillingStatus(decimal billed, decimal billable)
    {
        if (billed <= Tolerance) return PurchaseOrderBillingStatus.NotBilled;
        return billed + Tolerance >= billable ? PurchaseOrderBillingStatus.FullyBilled : PurchaseOrderBillingStatus.PartiallyBilled;
    }

    public static string BillingStatusName(PurchaseOrderBillingStatus s) => s switch
    {
        PurchaseOrderBillingStatus.FullyBilled => "Fully billed",
        PurchaseOrderBillingStatus.PartiallyBilled => "Partially billed",
        _ => "Not billed"
    };

    public static string PoStatusName(PurchaseOrderStatus s) => s switch
    {
        PurchaseOrderStatus.Draft => "Draft",
        PurchaseOrderStatus.PendingApproval => "Pending approval",
        PurchaseOrderStatus.Approved => "Approved",
        PurchaseOrderStatus.Sent => "Sent",
        PurchaseOrderStatus.PartiallyReceived => "Partially received",
        PurchaseOrderStatus.Received => "Received",
        _ => "Cancelled"
    };

    /// <summary>The one status a PO list shows: Cancelled wins, then the billing status once
    /// anything is billed, else the PO's own status.</summary>
    public static string WorkflowStatusName(PurchaseOrderStatus status, PurchaseOrderBillingStatus billing) =>
        status == PurchaseOrderStatus.Cancelled ? "Cancelled"
        : billing != PurchaseOrderBillingStatus.NotBilled ? BillingStatusName(billing)
        : PoStatusName(status);

    /// <summary>A bill can be raised against a PO once it is approved (or sent / received).</summary>
    public static bool CanBill(PurchaseOrderStatus s) =>
        s is PurchaseOrderStatus.Approved or PurchaseOrderStatus.Sent or PurchaseOrderStatus.PartiallyReceived or PurchaseOrderStatus.Received;

    public static string BillStatusName(PurchaseBillStatus s) => s switch
    {
        PurchaseBillStatus.Draft => "Draft",
        PurchaseBillStatus.AwaitingApproval => "Awaiting approval",
        PurchaseBillStatus.Approved => "Approved",
        PurchaseBillStatus.PartPaid => "Part paid",
        PurchaseBillStatus.Paid => "Paid",
        PurchaseBillStatus.Rejected => "Rejected",
        PurchaseBillStatus.OnHold => "On hold",
        _ => "Cancelled"
    };

    /// <summary>Payment status of a bill: only an approved bill is payable, so it reads Unpaid /
    /// Partially Paid / Fully Paid from approval on; before that it shows where it stands.</summary>
    public static string PaymentStatusName(PurchaseBillStatus s) => s switch
    {
        PurchaseBillStatus.Approved => "Unpaid",
        PurchaseBillStatus.PartPaid => "Partially paid",
        PurchaseBillStatus.Paid => "Fully paid",
        PurchaseBillStatus.OnHold => "On hold",
        PurchaseBillStatus.Draft => "Not approved (draft)",
        PurchaseBillStatus.AwaitingApproval => "Not approved yet",
        PurchaseBillStatus.Rejected => "Rejected",
        _ => "Cancelled"
    };

    public static bool IsPayable(PurchaseBillStatus s) => s is PurchaseBillStatus.Approved or PurchaseBillStatus.PartPaid;

    public static bool OnBooks(PurchaseBillStatus s) =>
        s is PurchaseBillStatus.Approved or PurchaseBillStatus.PartPaid or PurchaseBillStatus.Paid or PurchaseBillStatus.OnHold;

    public static string ModeName(VendorPaymentMode mode) => mode switch
    {
        VendorPaymentMode.Neft => "NEFT",
        VendorPaymentMode.Rtgs => "RTGS",
        VendorPaymentMode.Imps => "IMPS",
        VendorPaymentMode.Upi => "UPI",
        VendorPaymentMode.Cheque => "Cheque",
        _ => "Cash"
    };

    public static string Money(decimal amount)
    {
        decimal v = Math.Round(amount, 2, MidpointRounding.AwayFromZero);
        string format = v == Math.Truncate(v) ? "#,##,##0" : "#,##,##0.00";
        return (v < 0m ? "-₹" : "₹") + Math.Abs(v).ToString(format, India);
    }

    public static decimal Round(decimal amount) => Math.Round(amount, 2, MidpointRounding.AwayFromZero);
}
