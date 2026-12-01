using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Reporting;

namespace Regalis.Infrastructure.Services.InvoicePdfLayout;

/// <summary>
/// invoice-pdf-gst-details kit: works out the default SAC code, the terms for an invoice raised
/// from a quotation, and the payment mode and reference lines of the tax invoice PDF.
/// Read-only and computed every time the PDF is made; nothing is stored.
///
/// Payment records, each its own single-table query:
/// <list type="bullet">
/// <item>TRN_InvoicePayment receipts of the invoice that are live: not a reversal row, not reversed,
/// amount above zero. Mode and Reference come from the receipt.</item>
/// <item>TRN_Payment rows of the invoice (InvoiceId, or the invoice's own PaymentId) with status
/// Success that no receipt wrote (each receipt also writes a PAY- payment; those are counted once,
/// through the receipt). Failed, pending, cancelled and refunded payments are left out. An online
/// gateway payment prints the gateway name and its gateway payment id; any other payment prints its
/// method and no reference.</item>
/// </list>
/// An invoice with nothing paid (PaidAmount 0) prints no payment rows.
/// </summary>
public static class InvoicePdfGstDetailsLoader
{
	public const string DefaultSacCodeKey = "Invoice.DefaultSacCode";

	public const string TermsKey = "Invoice.TermsAndConditions";

	private const int MaxReferences = 3;

	public static async Task<InvoicePdfGstDetails> LoadAsync(RegalisDbContext db, ISettingService settings, Invoice invoice, CancellationToken ct = default)
	{
		string? sac = NonBlank(await settings.GetStringAsync(DefaultSacCodeKey, "", ct));

		// An invoice raised from a quotation prints the invoice terms from settings, when they are set,
		// instead of the quotation's terms copied into it. Any other invoice: null, terms as before.
		string? termsOverride = null;
		if (invoice.QuotationId.HasValue)
		{
			string invoiceTerms = await settings.GetStringAsync(TermsKey, "", ct);
			if (!string.IsNullOrWhiteSpace(invoiceTerms))
			{
				termsOverride = invoiceTerms;
			}
		}

		string? mode = null;
		string? reference = null;
		if (invoice.PaidAmount > 0m)
		{
			(mode, reference) = await PaymentLinesAsync(db, invoice, ct);
		}
		return new InvoicePdfGstDetails(sac, termsOverride, mode, reference);
	}

	private static async Task<(string? Mode, string? Reference)> PaymentLinesAsync(RegalisDbContext db, Invoice invoice, CancellationToken ct)
	{
		long invoiceId = invoice.InvoiceId;
		long? invoicePaymentId = invoice.PaymentId;

		var receipts = await db.Set<InvoicePayment>().AsNoTracking().IgnoreQueryFilters()
			.Where(r => r.InvoiceId == invoiceId)
			.Select(r => new { r.InvoicePaymentId, r.PaymentId, r.Amount, r.Mode, r.Reference, r.IsReversed, r.ReversalOfId, r.RecordedUtc })
			.ToListAsync(ct);
		// Every PAY- payment a receipt wrote, live or reversed: counted through the receipt, never twice.
		HashSet<long> receiptPaymentIds = receipts.Where(r => r.PaymentId.HasValue).Select(r => r.PaymentId!.Value).ToHashSet();

		var payments = await db.Payments.AsNoTracking().IgnoreQueryFilters()
			.Where(p => (p.InvoiceId == (long?)invoiceId || (invoicePaymentId != null && p.PaymentId == invoicePaymentId)) && p.Status == PaymentStatus.Success)
			.Select(p => new { p.PaymentId, p.PaymentMethod, p.Gateway, p.GatewayPaymentId, p.PaidUtc })
			.ToListAsync(ct);

		var entries = new List<(DateTime At, int Kind, long Id, string Mode, string? Reference)>();
		foreach (var r in receipts.Where(r => r.ReversalOfId == null && !r.IsReversed && r.Amount > 0m))
		{
			entries.Add((r.RecordedUtc, 0, r.InvoicePaymentId, ModeName(r.Mode), NonBlank(r.Reference)));
		}
		foreach (var p in payments.Where(p => !receiptPaymentIds.Contains(p.PaymentId)))
		{
			bool online = IsOnlineGateway(p.Gateway);
			entries.Add((p.PaidUtc ?? DateTime.MaxValue, 1, p.PaymentId,
				online ? p.Gateway!.Trim() : MethodName(p.PaymentMethod),
				online ? NonBlank(p.GatewayPaymentId) : null));
		}
		if (entries.Count == 0)
		{
			return (null, null);
		}

		var ordered = entries.OrderBy(e => e.At).ThenBy(e => e.Kind).ThenBy(e => e.Id).ToList();
		string mode = string.Join(", ", ordered.Select(e => e.Mode).Distinct(StringComparer.OrdinalIgnoreCase));
		List<string> references = ordered.Where(e => e.Reference != null).Select(e => e.Reference!).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
		string? reference = null;
		if (references.Count > 0)
		{
			reference = string.Join(", ", references.Take(MaxReferences));
			if (references.Count > MaxReferences)
			{
				reference += " +" + (references.Count - MaxReferences) + " more";
			}
		}
		return (mode, reference);
	}

	/// <summary>Gateway values that are not an online gateway: "Offline" (a receipt's PAY- payment)
	/// and "Desk" (taken at the desk). Blank means wallet, cash or pay-later code paths.</summary>
	private static bool IsOnlineGateway(string? gateway)
	{
		return !string.IsNullOrWhiteSpace(gateway)
			&& !string.Equals(gateway.Trim(), "Offline", StringComparison.OrdinalIgnoreCase)
			&& !string.Equals(gateway.Trim(), "Desk", StringComparison.OrdinalIgnoreCase);
	}

	private static string ModeName(InvoicePaymentMode mode)
	{
		return mode switch
		{
			InvoicePaymentMode.Cash => "Cash",
			InvoicePaymentMode.Upi => "UPI",
			InvoicePaymentMode.BankTransfer => "Bank Transfer",
			InvoicePaymentMode.Cheque => "Cheque",
			InvoicePaymentMode.Card => "Card",
			InvoicePaymentMode.Wallet => "Wallet",
			InvoicePaymentMode.TdsCredit => "TDS Credit",
			InvoicePaymentMode.WriteOff => "Write-off",
			_ => mode.ToString()
		};
	}

	private static string MethodName(PaymentMethod method)
	{
		return method switch
		{
			PaymentMethod.Wallet => "Wallet",
			PaymentMethod.Upi => "UPI",
			PaymentMethod.CreditCard => "Credit Card",
			PaymentMethod.DebitCard => "Debit Card",
			PaymentMethod.NetBanking => "Net Banking",
			PaymentMethod.Cash => "Cash",
			PaymentMethod.Other => "Other",
			_ => method.ToString()
		};
	}

	private static string? NonBlank(string? value)
	{
		return string.IsNullOrWhiteSpace(value) ? null : value.Trim();
	}
}
