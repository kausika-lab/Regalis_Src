namespace Regalis.Infrastructure.Reporting;

/// <summary>invoice-pdf-gst-details kit: the GST details the tax invoice PDF prints, worked out when
/// the PDF is made. Nothing here is stored and no invoice, line or payment row is changed.
/// <list type="bullet">
/// <item><c>DefaultSacCode</c>: the <c>Invoice.DefaultSacCode</c> setting, printed in the HSN/SAC
/// column of a line that has no code of its own.</item>
/// <item><c>TermsOverride</c>: for an invoice raised from a quotation, the <c>Invoice.TermsAndConditions</c>
/// setting when it is not empty (it replaces the quotation's terms copied into the invoice); null
/// otherwise, and then the terms are chosen as before.</item>
/// <item><c>PaymentMode</c> / <c>PaymentReference</c>: from the invoice's live payment records; null
/// when there is nothing to print (the facts table then has no such row).</item>
/// </list></summary>
public sealed record InvoicePdfGstDetails(string? DefaultSacCode, string? TermsOverride, string? PaymentMode, string? PaymentReference);
