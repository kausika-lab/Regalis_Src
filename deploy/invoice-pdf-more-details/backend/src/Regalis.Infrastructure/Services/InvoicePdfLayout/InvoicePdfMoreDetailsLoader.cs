using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.InvoicePdfLayout;

/// <summary>
/// invoice-pdf-more-details kit: works out the bank account type, the customer's state under
/// Bill To, the unit under each quantity, the service period of quotation lines and the booked
/// centre's own address for Ship To. Read-only; computed every time the PDF is made, so nothing
/// is stored and no invoice, line, booking, pass or quotation row is changed.
///
/// Every value comes from a stored field. When a value cannot be found, null is returned and the
/// PDF prints nothing for it. Each lookup is a single-table query (no joins).
/// </summary>
public static class InvoicePdfMoreDetailsLoader
{
	public const string BankAccountTypeKey = "Company.BankAccountType";

	/// <summary>The GSTIN format: 2-digit state code, PAN (5 letters, 4 digits, 1 letter), entity
	/// number, "Z", check character.</summary>
	private static readonly Regex GstinPattern = new Regex("^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", RegexOptions.CultureInvariant);

	public static async Task<InvoicePdfMoreDetails> LoadAsync(RegalisDbContext db, ISettingService settings, Invoice invoice, CancellationToken ct = default)
	{
		string? accountType = NonBlank(await settings.GetStringAsync(BankAccountTypeKey, "", ct));

		var user = await db.Users.AsNoTracking().IgnoreQueryFilters()
			.Where(u => u.UserId == invoice.CustomerId)
			.Select(u => new { u.Gstin, u.State })
			.FirstOrDefaultAsync(ct);
		string? billToState = StateOfGstin(invoice.CustomerGstin) ?? StateOfGstin(user?.Gstin) ?? StateOfName(user?.State);

		// The booking or pass behind the invoice: the same links the Ship To block follows.
		int locationId = invoice.LocationId;
		byte? billingMonths = null;
		bool isBooking = false;
		PassType? passType = null;
		if (invoice.BookingId.HasValue)
		{
			var booking = await db.Bookings.AsNoTracking().IgnoreQueryFilters()
				.Where(b => b.BookingId == invoice.BookingId.Value)
				.Select(b => new { b.LocationId, b.BillingMonths })
				.FirstOrDefaultAsync(ct);
			if (booking != null)
			{
				isBooking = true;
				locationId = booking.LocationId;
				billingMonths = booking.BillingMonths;
			}
		}
		else
		{
			long? passId = invoice.CustomerPassId;
			if (!passId.HasValue)
			{
				passId = await db.CustomerPasses.AsNoTracking().IgnoreQueryFilters()
					.Where(p => p.InvoiceId == invoice.InvoiceId)
					.Select(p => (long?)p.CustomerPassId).FirstOrDefaultAsync(ct);
			}
			if (passId.HasValue)
			{
				var pass = await db.CustomerPasses.AsNoTracking().IgnoreQueryFilters()
					.Where(p => p.CustomerPassId == passId.Value)
					.Select(p => new { p.LocationId, p.PassType })
					.FirstOrDefaultAsync(ct);
				if (pass != null)
				{
					locationId = pass.LocationId;
					passType = pass.PassType;
				}
			}
		}

		// Quotation lines, matched to the invoice lines by line number (the conversion copies it)
		// and checked by the start of the description, so a line is never matched to another one.
		var quotationLines = new Dictionary<int, QuotationLineFacts>();
		if (invoice.QuotationId.HasValue)
		{
			long quotationId = invoice.QuotationId.Value;
			var rows = await db.QuotationLines.AsNoTracking()
				.Where(l => l.QuotationId == quotationId)
				.Select(l => new QuotationLineFacts(l.LineNumber, l.LineType, l.Description, l.Unit, l.StartUtc, l.EndUtc))
				.ToListAsync(ct);
			foreach (QuotationLineFacts row in rows)
			{
				quotationLines[row.LineNumber] = row;
			}
		}

		var lines = new Dictionary<int, InvoicePdfLineDetail>();
		foreach (InvoiceLine line in invoice.Lines)
		{
			string? unit;
			string? period = null;
			if (invoice.QuotationId.HasValue)
			{
				// The quantity of a quotation line counts cabins, desks, passes or items; the term
				// ("(1 Month)") is a separate multiplier already in the description. So the unit
				// is the line's own Unit when it has one, else "Nos".
				quotationLines.TryGetValue(line.LineNumber, out QuotationLineFacts? q);
				if (q != null && !SameLine(q.Description, line.Description))
				{
					q = null;
				}
				if (q != null && q.LineType == QuotationLineType.Header)
				{
					unit = null;
				}
				else
				{
					unit = NonBlank(q?.Unit) ?? "Nos";
				}
				if (q != null && q.StartUtc.HasValue && q.EndUtc.HasValue && q.EndUtc.Value > q.StartUtc.Value)
				{
					period = "Period: " + Period(q.StartUtc.Value, q.EndUtc.Value);
				}
			}
			else if (isBooking)
			{
				// BookingService: Quantity = BillingMonths for a monthly booking, else the hours.
				unit = Plural(billingMonths.HasValue ? "Month" : "Hour", line.Quantity);
			}
			else if (passType.HasValue)
			{
				string? word = passType.Value switch
				{
					PassType.DayPass => "Day",
					PassType.WeeklyPass => "Week",
					PassType.MonthlyPass => "Month",
					PassType.YearlyPass => "Year",
					_ => null
				};
				unit = word == null ? "Nos" : Plural(word, line.Quantity);
			}
			else
			{
				unit = "Nos";
			}
			lines[line.LineNumber] = new InvoicePdfLineDetail(unit, period);
		}

		return new InvoicePdfMoreDetails(accountType, billToState, lines, await ShipToAddressAsync(db, locationId, ct));
	}

	/// <summary>The centre's own street address, in the header's format: "line 1, line 2, city,
	/// state PIN, India". "India" is added only when the state is a GST state. Null when the
	/// location has no AddressLine1, so the Ship To block keeps its earlier fallback.</summary>
	private static async Task<string?> ShipToAddressAsync(RegalisDbContext db, int locationId, CancellationToken ct)
	{
		var location = await db.Locations.AsNoTracking().IgnoreQueryFilters()
			.Where(l => l.LocationId == locationId)
			.Select(l => new { l.AddressLine1, l.AddressLine2, l.City, l.State, l.PostalCode })
			.FirstOrDefaultAsync(ct);
		if (location == null || NonBlank(location.AddressLine1) == null)
		{
			return null;
		}
		string? country = CodeOfName(location.State) != null ? "India" : null;
		return JoinNonBlank(", ", location.AddressLine1, location.AddressLine2, location.City, JoinNonBlank(" ", location.State, location.PostalCode), country);
	}

	/// <summary>"Karnataka (29)" from a well-formed GSTIN whose first two digits are a GST state code.</summary>
	private static string? StateOfGstin(string? gstin)
	{
		string? value = NonBlank(gstin)?.ToUpperInvariant();
		if (value == null || !GstinPattern.IsMatch(value))
		{
			return null;
		}
		string code = value.Substring(0, 2);
		string? name = GstStates.All.FirstOrDefault(s => s.Code == code)?.Name;
		return name == null ? null : name + " (" + code + ")";
	}

	/// <summary>"Karnataka (29)" from a profile state name (or a 2-digit code) that is in the GST state list.</summary>
	private static string? StateOfName(string? state)
	{
		string? code = CodeOfName(state);
		return code == null ? null : GstStates.NameOf(code) + " (" + code + ")";
	}

	private static string? CodeOfName(string? state)
	{
		string? name = NonBlank(state);
		if (name == null)
		{
			return null;
		}
		return GstStates.All.FirstOrDefault(s => string.Equals(s.Name, name, StringComparison.OrdinalIgnoreCase) || s.Code == name)?.Code;
	}

	/// <summary>The invoice line was made from this quotation line: its text starts with the
	/// quotation line's text (the conversion only adds "(1 Month)" or the discount after it).</summary>
	private static bool SameLine(string quotationDescription, string invoiceDescription)
	{
		string prefix = (quotationDescription ?? "").Trim();
		if (prefix.Length > 50)
		{
			prefix = prefix.Substring(0, 50);
		}
		return (invoiceDescription ?? "").Trim().StartsWith(prefix, StringComparison.Ordinal);
	}

	/// <summary>Singular when the quantity is exactly 1, plural otherwise ("0.5 Hours", "3 Months").</summary>
	private static string Plural(string word, decimal quantity) => quantity == 1m ? word : word + "s";

	/// <summary>The stored start and end dates, in IST, as they are ("01 Dec 2026 to 31 Dec 2026").
	/// Nothing is added or taken off: the line prints only what the quotation line holds.</summary>
	private static string Period(DateTime startUtc, DateTime endUtc)
	{
		return IstClock.ToIst(startUtc).ToString("dd MMM yyyy") + " to " + IstClock.ToIst(endUtc).ToString("dd MMM yyyy");
	}

	private static string? NonBlank(string? value) => string.IsNullOrWhiteSpace(value) ? null : value.Trim();

	private static string? JoinNonBlank(string separator, params string?[] parts)
	{
		string joined = string.Join(separator, parts.Where(p => !string.IsNullOrWhiteSpace(p)).Select(p => p!.Trim()));
		return joined.Length == 0 ? null : joined;
	}

	private sealed record QuotationLineFacts(int LineNumber, QuotationLineType LineType, string Description, string? Unit, DateTime? StartUtc, DateTime? EndUtc);
}
