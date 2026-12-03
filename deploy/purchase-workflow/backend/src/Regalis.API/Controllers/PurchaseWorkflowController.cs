using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Finance;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// The connected purchase workflow (deploy/purchase-workflow). Everything here reads or
/// drives the existing purchase orders, purchase bills and vendor payments; the rules that
/// must hold on every path (billing by amount against the PO, no cancelling a billed PO,
/// no double payment) are in PurchaseWorkflowInterceptor.
/// </summary>
[Route("api/purchase-workflow")]
[StaffOnly]
public class PurchaseWorkflowController(IPurchaseWorkflowService workflow) : ApiControllerBase
{
    private static List<long> Ids(string? ids) =>
        (ids ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Select(x => long.TryParse(x, NumberStyles.Integer, CultureInfo.InvariantCulture, out long v) ? v : 0L)
            .Where(v => v > 0).Distinct().Take(500).ToList();

    // ── Purchase orders ──────────────────────────────────────────────────────────────

    /// <summary>Billed / remaining / billing status of several POs (a list page): ?ids=1,2,3.</summary>
    [HttpGet("purchase-orders/billing")]
    [HasPermission("PURCHASE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<IReadOnlyList<PoBillingDto>>), 200)]
    public async Task<IActionResult> GetPoBilling([FromQuery] string? ids, CancellationToken ct) =>
        OkEnvelope(await workflow.GetPoBillingAsync(Ids(ids), ct));

    [HttpGet("purchase-orders/{id:long}/billing")]
    [HasPermission("PURCHASE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<PoBillingDetailDto>), 200)]
    public async Task<IActionResult> GetPoBillingDetail(long id, CancellationToken ct) =>
        OkEnvelope(await workflow.GetPoBillingDetailAsync(id, ct));

    /// <summary>PO lines ready for a bill (discounts in the rate), scaled to ?share= percent of the
    /// PO; without it, to what is left to bill.</summary>
    [HttpGet("purchase-orders/{id:long}/bill-prefill")]
    [HasPermission("BILL.CREATE")]
    [ProducesResponseType(typeof(ApiResponse<PoBillPrefillV2Dto>), 200)]
    public async Task<IActionResult> GetBillPrefill(long id, [FromQuery] decimal? share, CancellationToken ct) =>
        OkEnvelope(await workflow.GetBillPrefillAsync(id, share, ct));

    /// <summary>Edit a Draft or a PO awaiting approval (stays awaiting approval).</summary>
    [HttpPut("purchase-orders/{id:long}")]
    [HasPermission("PURCHASE.EDIT")]
    [ProducesResponseType(typeof(ApiResponse<PurchaseOrderDto>), 200)]
    public async Task<IActionResult> UpdatePurchaseOrder(long id, SavePurchaseOrderRequest request, CancellationToken ct) =>
        OkEnvelope(await workflow.UpdatePurchaseOrderAsync(id, request, ct), "Purchase order saved.");

    /// <summary>Emails the PO PDF to the supplier; an approved PO is then marked Sent.</summary>
    [HttpPost("purchase-orders/{id:long}/email")]
    [HasPermission("PURCHASE.APPROVE")]
    [ProducesResponseType(typeof(ApiResponse<PoEmailResultDto>), 200)]
    public async Task<IActionResult> EmailPurchaseOrder(long id, EmailPurchaseOrderRequest request, CancellationToken ct)
    {
        PoEmailResultDto result = await workflow.EmailPurchaseOrderAsync(id, request, ct);
        return OkEnvelope(result, result.Message);
    }

    // ── Suppliers ────────────────────────────────────────────────────────────────────

    [HttpGet("suppliers/{id:int}/overview")]
    [HasPermission("SUPPLIER.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<SupplierOverviewDto>), 200)]
    public async Task<IActionResult> GetSupplierOverview(int id, CancellationToken ct) =>
        OkEnvelope(await workflow.GetSupplierOverviewAsync(id, ct));

    // ── Bills and payments ───────────────────────────────────────────────────────────

    [HttpGet("purchase-bills/{id:long}/pdf")]
    [HasPermission("BILL.VIEW")]
    public async Task<IActionResult> GetBillPdf(long id, CancellationToken ct) =>
        File(await workflow.GetBillPdfAsync(id, ct), "application/pdf", $"purchase-bill-{id}.pdf");

    /// <summary>Records a vendor payment with an idempotency key (double-submission guard).</summary>
    [HttpPost("vendor-payments")]
    [HasPermission("BILL.PAY")]
    [ProducesResponseType(typeof(ApiResponse<RecordVendorPaymentResultDto>), 200)]
    public async Task<IActionResult> RecordPayment(RecordVendorPaymentRequest request, CancellationToken ct)
    {
        RecordVendorPaymentResultDto result = await workflow.RecordPaymentAsync(request, ct);
        return OkEnvelope(result, result.Message);
    }

    [HttpGet("vendor-payments/{id:long}/history")]
    [HasPermission("BILL.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<IReadOnlyList<WorkflowEventDto>>), 200)]
    public async Task<IActionResult> GetPaymentHistory(long id, CancellationToken ct) =>
        OkEnvelope(await workflow.GetPaymentHistoryAsync(id, ct));

    [HttpGet("vendor-payments/{id:long}/receipt")]
    [HasPermission("BILL.VIEW")]
    public async Task<IActionResult> GetPaymentReceipt(long id, CancellationToken ct) =>
        File(await workflow.GetPaymentReceiptPdfAsync(id, ct), "application/pdf", $"payment-receipt-{id}.pdf");

    // ── Dashboard ────────────────────────────────────────────────────────────────────

    [HttpGet("dashboard")]
    [HasPermission("BILL.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<PurchaseDashboardDto>), 200)]
    public async Task<IActionResult> GetDashboard([FromQuery] PurchaseDashboardRequest request, CancellationToken ct) =>
        OkEnvelope(await workflow.GetDashboardAsync(request, ct));

    // ── Expenses ─────────────────────────────────────────────────────────────────────

    [HttpGet("expenses/details")]
    [HasPermission("EXPENSE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<IReadOnlyList<ExpenseDetailDto>>), 200)]
    public async Task<IActionResult> GetExpenseDetails([FromQuery] string? ids, CancellationToken ct) =>
        OkEnvelope(await workflow.GetExpenseDetailsAsync(Ids(ids), ct));

    [HttpPut("expenses/{id:long}/details")]
    [HasPermission("EXPENSE.CREATE")]
    [ProducesResponseType(typeof(ApiResponse<ExpenseDetailDto>), 200)]
    public async Task<IActionResult> SaveExpenseDetail(long id, SaveExpenseDetailRequest request, CancellationToken ct) =>
        OkEnvelope(await workflow.SaveExpenseDetailAsync(id, request, ct), "Expense details saved.");

    [HttpGet("expenses/report")]
    [HasPermission("EXPENSE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<ExpenseReportDto>), 200)]
    public async Task<IActionResult> GetExpenseReport([FromQuery] ExpenseReportRequest request, CancellationToken ct) =>
        OkEnvelope(await workflow.GetExpenseReportAsync(request, ct));
}
