using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Finance;
using Regalis.Application.Finance.InvoiceEdit;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>invoice-edit kit (16 Dec 2026): Admin -> Invoices -> "+ New invoice" and "Edit".
/// Staff only. Creating needs INVOICE.CREATE, editing INVOICE.EDIT (the permissions the existing
/// invoice actions use). The {id:long} routes do not clash with InvoicesController's.</summary>
[Route("api/invoices")]
public class InvoiceEditController(IInvoiceEditService service) : ApiControllerBase
{
    [HttpGet("edit-options")]
    [StaffOnly]
    [HasPermission("INVOICE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceEditOptionsDto>), 200)]
    public async Task<IActionResult> Options(CancellationToken ct)
        => OkEnvelope(await service.GetOptionsAsync(ct));

    [HttpGet("customer-defaults/{customerId:long}")]
    [StaffOnly]
    [HasPermission("INVOICE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceCustomerDefaultsDto>), 200)]
    public async Task<IActionResult> CustomerDefaults(long customerId, CancellationToken ct)
        => OkEnvelope(await service.GetCustomerDefaultsAsync(customerId, ct));

    [HttpGet("{id:long}/edit")]
    [StaffOnly]
    [HasPermission("INVOICE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceEditDto>), 200)]
    public async Task<IActionResult> GetForEdit(long id, CancellationToken ct)
        => OkEnvelope(await service.GetForEditAsync(id, ct));

    /// <summary>The form's live totals, worked out by the same code that saves. ?invoiceId= when editing.</summary>
    [HttpPost("edit-preview")]
    [StaffOnly]
    [HasPermission("INVOICE.VIEW")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceTotalsDto>), 200)]
    public async Task<IActionResult> Preview([FromBody] SaveInvoiceRequest request, [FromQuery] long? invoiceId, CancellationToken ct)
        => OkEnvelope(await service.PreviewAsync(request, invoiceId, ct));

    [HttpPost("manual")]
    [StaffOnly]
    [HasPermission("INVOICE.CREATE")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceDto>), 201)]
    public async Task<IActionResult> Create([FromBody] SaveInvoiceRequest request, CancellationToken ct)
    {
        InvoiceDto invoice = await service.CreateAsync(request, ct);
        return CreatedEnvelope($"/api/invoices/{invoice.InvoiceId}", invoice, $"Invoice {invoice.InvoiceNumber} created.");
    }

    [HttpPut("{id:long}/edit")]
    [StaffOnly]
    [HasPermission("INVOICE.EDIT")]
    [ProducesResponseType(typeof(ApiResponse<InvoiceDto>), 200)]
    public async Task<IActionResult> Update(long id, [FromBody] SaveInvoiceRequest request, CancellationToken ct)
    {
        InvoiceDto invoice = await service.UpdateAsync(id, request, ct);
        return OkEnvelope(invoice, $"Invoice {invoice.InvoiceNumber} saved.");
    }
}
