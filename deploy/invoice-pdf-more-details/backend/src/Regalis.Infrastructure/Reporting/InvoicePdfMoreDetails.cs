using System.Collections.Generic;

namespace Regalis.Infrastructure.Reporting;

/// <summary>invoice-pdf-more-details kit: what one item line prints besides its own row.
/// <c>Unit</c> goes under the quantity ("Month", "Hours", "Nos"); <c>Period</c> is the grey
/// detail line under the item ("Period: 01 Dec 2026 to 31 Dec 2026"). Either may be null,
/// and then nothing is printed for it.</summary>
public sealed record InvoicePdfLineDetail(string? Unit, string? Period);

/// <summary>invoice-pdf-more-details kit: extra print-time details of the tax invoice PDF,
/// worked out when the PDF is made. Nothing here is stored.
/// <list type="bullet">
/// <item><c>BankAccountType</c>: the optional Company.BankAccountType setting ("Current"), printed
/// as "Current Account No:" in the bank strip; null keeps "Account No:".</item>
/// <item><c>BillToState</c>: "Karnataka (29)" under the Bill To address; null prints no line.</item>
/// <item><c>Lines</c>: per invoice line number, the unit and the service period.</item>
/// <item><c>ShipToAddress</c>: the booked centre's own address in the header's format
/// ("..., Bengaluru, Karnataka 560098, India"); null keeps the Ship To address as before.</item>
/// </list></summary>
public sealed record InvoicePdfMoreDetails(string? BankAccountType, string? BillToState, IReadOnlyDictionary<int, InvoicePdfLineDetail> Lines, string? ShipToAddress);
