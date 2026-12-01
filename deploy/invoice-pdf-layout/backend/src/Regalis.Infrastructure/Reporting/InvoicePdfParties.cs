using System.Collections.Generic;

namespace Regalis.Infrastructure.Reporting;

/// <summary>invoice-pdf-layout kit: the company block of the tax invoice header. Name, address and
/// GSTIN come from the invoice snapshot when it has them, else from the current settings; the
/// contact line is "phone  |  email  |  website" from settings (blank parts left out).</summary>
public sealed record InvoicePdfCompanyBlock(string Name, string? Address, string? Gstin, string? ContactLine);

/// <summary>invoice-pdf-layout kit: the "Ship To" block: the Regalis centre the customer booked,
/// its address, who it is for, and the booked space / plan lines.</summary>
public sealed record InvoicePdfShipTo(string CentreName, string? Address, string? For, IReadOnlyList<string> Details);

/// <summary>invoice-pdf-layout kit: everything the new header, Bill To and Ship To print, worked
/// out when the PDF is made. Nothing here is stored.</summary>
public sealed record InvoicePdfParties(InvoicePdfCompanyBlock Company, string? BillToAddress, InvoicePdfShipTo? ShipTo);
