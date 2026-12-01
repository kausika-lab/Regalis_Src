using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Domain.Entities.Finance;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.InvoicePdfLayout;

/// <summary>
/// invoice-pdf-layout kit: works out the header company block, the Bill To address and the
/// Ship To block of the tax invoice PDF. Read-only; computed every time the PDF is made, so
/// nothing new is stored and no invoice row is changed.
///
/// Each lookup is its own single-table query (no joins), with IgnoreQueryFilters so an invoice
/// for a customer, location, workspace or plan that was later deactivated still prints it.
/// </summary>
public static class InvoicePdfPartiesLoader
{
	public const string WebsiteKey = "Company.Website";

	private const string Separator = "  |  ";

	public static async Task<InvoicePdfParties> LoadAsync(RegalisDbContext db, ISettingService settings, Invoice invoice, CancellationToken ct = default)
	{
		// Header: invoice snapshot first, then the current settings.
		string name = NonBlank(invoice.CompanyName) ?? NonBlank(await settings.GetStringAsync("Company.Name", "", ct)) ?? "";
		string? address = NonBlank(invoice.CompanyAddress) ?? NonBlank(await settings.GetStringAsync("Company.Address", "", ct));
		string? gstin = NonBlank(invoice.CompanyGstin) ?? NonBlank(await settings.GetStringAsync("Company.Gstin", "", ct));
		string? contact = JoinNonBlank(Separator,
			await settings.GetStringAsync("Company.Phone", "", ct),
			await settings.GetStringAsync("Company.Email", "", ct),
			await settings.GetStringAsync(WebsiteKey, "", ct));
		var company = new InvoicePdfCompanyBlock(name, address, gstin, contact);

		// Bill To: the snapshot address, else the customer's current profile address.
		string? billTo = NonBlank(invoice.BillingAddress);
		if (billTo == null)
		{
			var user = await db.Users.AsNoTracking().IgnoreQueryFilters()
				.Where(u => u.UserId == invoice.CustomerId)
				.Select(u => new { u.Address, u.AddressLine1, u.AddressLine2, u.City, u.State, u.PostalCode })
				.FirstOrDefaultAsync(ct);
			if (user != null)
			{
				billTo = NonBlank(user.Address) ?? JoinNonBlank(", ", user.AddressLine1, user.AddressLine2, user.City, user.State, user.PostalCode);
			}
		}

		return new InvoicePdfParties(company, billTo, await ShipToAsync(db, invoice, company, ct));
	}

	/// <summary>The centre where the customer booked: the booking's location, else the pass's,
	/// else the invoice's own LocationId.</summary>
	private static async Task<InvoicePdfShipTo> ShipToAsync(RegalisDbContext db, Invoice invoice, InvoicePdfCompanyBlock company, CancellationToken ct)
	{
		var details = new List<string>();
		int locationId = invoice.LocationId;

		if (invoice.BookingId.HasValue)
		{
			var booking = await db.Bookings.AsNoTracking().IgnoreQueryFilters()
				.Where(b => b.BookingId == invoice.BookingId.Value)
				.Select(b => new { b.LocationId, b.WorkspaceId, b.WorkspaceTypeId, b.StartUtc, b.EndUtc })
				.FirstOrDefaultAsync(ct);
			if (booking != null)
			{
				locationId = booking.LocationId;
				string? space = await db.Workspaces.AsNoTracking().IgnoreQueryFilters()
					.Where(w => w.WorkspaceId == booking.WorkspaceId).Select(w => w.WorkspaceName).FirstOrDefaultAsync(ct);
				string? type = await db.WorkspaceTypes.AsNoTracking().IgnoreQueryFilters()
					.Where(t => t.WorkspaceTypeId == booking.WorkspaceTypeId).Select(t => t.TypeName).FirstOrDefaultAsync(ct);
				string? spaceLine = NonBlank(space);
				if (spaceLine != null && NonBlank(type) != null && !string.Equals(space!.Trim(), type!.Trim(), StringComparison.OrdinalIgnoreCase))
				{
					spaceLine = spaceLine + " (" + type!.Trim() + ")";
				}
				spaceLine ??= NonBlank(type);
				if (spaceLine != null)
				{
					details.Add("Space: " + spaceLine);
				}
				details.Add("Booked: " + Period(booking.StartUtc, booking.EndUtc));
			}
		}
		else
		{
			long? passId = invoice.CustomerPassId;
			if (!passId.HasValue)
			{
				// A pass can point at its invoice while the invoice does not point back.
				passId = await db.CustomerPasses.AsNoTracking().IgnoreQueryFilters()
					.Where(p => p.InvoiceId == invoice.InvoiceId)
					.Select(p => (long?)p.CustomerPassId).FirstOrDefaultAsync(ct);
			}
			if (passId.HasValue)
			{
				var pass = await db.CustomerPasses.AsNoTracking().IgnoreQueryFilters()
					.Where(p => p.CustomerPassId == passId.Value)
					.Select(p => new { p.LocationId, p.PassPlanId, p.ValidFrom, p.ValidTo })
					.FirstOrDefaultAsync(ct);
				if (pass != null)
				{
					locationId = pass.LocationId;
					string? plan = await db.PassPlans.AsNoTracking().IgnoreQueryFilters()
						.Where(p => p.PassPlanId == pass.PassPlanId).Select(p => p.PlanName).FirstOrDefaultAsync(ct);
					if (NonBlank(plan) != null)
					{
						details.Add("Plan: " + plan!.Trim());
					}
					details.Add("Valid: " + pass.ValidFrom.ToString("dd MMM yyyy") + " to " + pass.ValidTo.ToString("dd MMM yyyy"));
				}
			}
		}

		var location = await db.Locations.AsNoTracking().IgnoreQueryFilters()
			.Where(l => l.LocationId == locationId)
			.Select(l => new { l.LocationName, l.AddressLine1, l.AddressLine2, l.City, l.State, l.PostalCode })
			.FirstOrDefaultAsync(ct);

		string centre = company.Name;
		string? centreAddress = company.Address;
		if (location != null)
		{
			string? locName = NonBlank(location.LocationName);
			if (locName != null && !string.Equals(locName, company.Name.Trim(), StringComparison.OrdinalIgnoreCase))
			{
				centre = string.IsNullOrWhiteSpace(company.Name) ? locName : company.Name.Trim() + " - " + locName;
			}
			if (NonBlank(location.AddressLine1) != null)
			{
				centreAddress = JoinNonBlank(", ", location.AddressLine1, location.AddressLine2, location.City, location.State, location.PostalCode);
			}
			else if (centreAddress == null)
			{
				// No street address on the location and none for the company: city / state at least.
				centreAddress = JoinNonBlank(", ", location.City, location.State, location.PostalCode);
			}
		}

		string? customer = NonBlank(invoice.CustomerCompanyName) != null
			? JoinNonBlank(", ", invoice.CustomerCompanyName, invoice.CustomerName)
			: NonBlank(invoice.CustomerName);

		return new InvoicePdfShipTo(centre, centreAddress, customer == null ? null : "For: " + customer, details);
	}

	/// <summary>Same wording as the invoice lines: "22 Dec 2026, 09:10–10:10 IST" inside one day,
	/// else "19 Dec 2026 to 18 Jan 2027".</summary>
	private static string Period(DateTime startUtc, DateTime endUtc)
	{
		DateTime start = IstClock.ToIst(startUtc);
		DateTime end = IstClock.ToIst(endUtc);
		DateTime lastMoment = end > start ? end.AddTicks(-1) : end;
		if (start.Date == lastMoment.Date)
		{
			return start.ToString("dd MMM yyyy") + ", " + start.ToString("HH:mm") + "–" + end.ToString("HH:mm") + " IST";
		}
		return start.ToString("dd MMM yyyy") + " to " + lastMoment.ToString("dd MMM yyyy");
	}

	private static string? NonBlank(string? value) => string.IsNullOrWhiteSpace(value) ? null : value.Trim();

	private static string? JoinNonBlank(string separator, params string?[] parts)
	{
		string joined = string.Join(separator, parts.Where(p => !string.IsNullOrWhiteSpace(p)).Select(p => p!.Trim()));
		return joined.Length == 0 ? null : joined;
	}
}
