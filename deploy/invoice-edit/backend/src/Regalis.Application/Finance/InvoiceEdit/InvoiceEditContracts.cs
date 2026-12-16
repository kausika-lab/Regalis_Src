using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using Regalis.Application.Finance;

namespace Regalis.Application.Finance.InvoiceEdit;

// invoice-edit kit (16 Dec 2026). Admin -> Billing & Finance -> Invoices:
//   "+ New invoice"  an invoice typed by the admin, with no quotation behind it
//   "Edit"           change an invoice raised from a quotation, or a manual one, while NOTHING has been paid
// Decisions (user, 16 Dec 2026): editable only while no payment has been made; a manual invoice may be
// billed to an existing customer or to a new person, whose customer account is then created; the customer
// gets the in-app "Your invoice is ready" notice when an invoice is created, nothing when it is edited.

/// <summary>One line as the admin types it. Amount = Quantity x Period x UnitPrice - DiscountAmount.
/// Period is the multiplier a quotation line carries for its duration (3 months = 3); 1 for an ordinary line.
/// A line with Quantity 0 and UnitPrice 0 is a heading row (no amount, no tax).</summary>
public record SaveInvoiceLineRequest(
    string Description,
    string? HsnSacCode,
    decimal Quantity,
    decimal UnitPrice,
    decimal? Period = null,
    decimal? DiscountAmount = null,
    decimal? TaxPercent = null);

/// <summary>Create (POST /api/invoices/manual) or edit (PUT /api/invoices/{id}/edit).
/// Customer: CustomerId of an existing customer, or none plus CustomerName + CustomerEmail + CustomerMobile
/// for a new person (an account with that email or mobile is reused; otherwise one is created).
/// The typed name, company, GSTIN and billing address are what the invoice prints; blanks take the
/// customer's profile.</summary>
public record SaveInvoiceRequest(
    long? CustomerId,
    string? CustomerName,
    string? CustomerEmail,
    string? CustomerMobile,
    string? CustomerCompanyName,
    string? CustomerGstin,
    string? BillingAddress,
    int? LocationId,
    DateOnly? InvoiceDate,
    DateOnly? DueDate,
    string? PlaceOfSupplyStateCode,
    decimal? DiscountAmount,
    string? TdsCode,
    string? AdjustmentLabel,
    decimal? AdjustmentAmount,
    string? Notes,
    string? TermsAndConditions,
    List<SaveInvoiceLineRequest> Lines);

public record InvoiceEditLineDto(
    int LineNumber,
    string Description,
    string? HsnSacCode,
    decimal Quantity,
    decimal UnitPrice,
    decimal Period,
    decimal DiscountAmount,
    decimal LineAmount,
    decimal TaxPercent,
    decimal TaxAmount,
    decimal TotalAmount);

public record InvoiceTotalsDto(
    decimal SubTotal,
    decimal DiscountAmount,
    decimal TaxableAmount,
    bool InterState,
    decimal CgstPercent,
    decimal CgstAmount,
    decimal SgstPercent,
    decimal SgstAmount,
    decimal IgstPercent,
    decimal IgstAmount,
    string? TdsLabel,
    decimal TdsPercent,
    decimal TdsAmount,
    string? AdjustmentLabel,
    decimal AdjustmentAmount,
    decimal RoundOffAmount,
    decimal TotalAmount,
    List<InvoiceEditLineDto> Lines);

/// <summary>Everything the edit form needs. Editable is false (with LockedReason) once a payment exists,
/// for a cancelled invoice, or for one raised by a booking, pass or service order.</summary>
public record InvoiceEditDto(
    long InvoiceId,
    string InvoiceNumber,
    string Source,
    string? QuotationNumber,
    bool Editable,
    string? LockedReason,
    byte Status,
    long CustomerId,
    string CustomerName,
    string CustomerEmail,
    string? CustomerMobile,
    string? CustomerCompanyName,
    string? CustomerGstin,
    string? BillingAddress,
    int LocationId,
    DateOnly InvoiceDate,
    DateOnly DueDate,
    string? PlaceOfSupplyStateCode,
    decimal DiscountAmount,
    string? TdsCode,
    string? AdjustmentLabel,
    decimal AdjustmentAmount,
    string? Notes,
    string? TermsAndConditions,
    bool TermsPrintedFromSettings,
    InvoiceTotalsDto Totals);

public record InvoiceEditOptionsDto(
    IReadOnlyList<InvoiceEditLocationDto> Locations,
    int DefaultLocationId,
    IReadOnlyList<QuotationStateOptionDto> States,
    string HomeStateCode,
    IReadOnlyList<QuotationTdsOptionDto> TdsOptions,
    decimal DefaultGstPercent,
    string? DefaultSacCode,
    int DueDays,
    bool RoundOffEnabled,
    string? DefaultTerms);

public record InvoiceEditLocationDto(int LocationId, string LocationName);

/// <summary>What the form fills in when a customer is picked.</summary>
public record InvoiceCustomerDefaultsDto(
    long CustomerId,
    string FullName,
    string Email,
    string? MobileNumber,
    string? CompanyName,
    string? Gstin,
    string? BillingAddress,
    int? LocationId);

public interface IInvoiceEditService
{
    Task<InvoiceEditOptionsDto> GetOptionsAsync(CancellationToken ct = default);
    Task<InvoiceCustomerDefaultsDto> GetCustomerDefaultsAsync(long customerId, CancellationToken ct = default);
    Task<InvoiceEditDto> GetForEditAsync(long invoiceId, CancellationToken ct = default);
    /// <summary>Works out the figures without saving (the form's live totals). invoiceId = the invoice being edited, if any.</summary>
    Task<InvoiceTotalsDto> PreviewAsync(SaveInvoiceRequest request, long? invoiceId, CancellationToken ct = default);
    Task<InvoiceDto> CreateAsync(SaveInvoiceRequest request, CancellationToken ct = default);
    Task<InvoiceDto> UpdateAsync(long invoiceId, SaveInvoiceRequest request, CancellationToken ct = default);
}
