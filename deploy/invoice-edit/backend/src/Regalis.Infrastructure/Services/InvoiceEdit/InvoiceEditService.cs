using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using FluentValidation.Results;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.ChangeTracking;
using Microsoft.EntityFrameworkCore.Storage;
using Microsoft.Extensions.Logging;
using Regalis.Application.Abstractions;
using Regalis.Application.Administration;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Finance;
using Regalis.Application.Finance.InvoiceEdit;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Identity;
using Regalis.Domain.Entities.Operations;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;
using Regalis.Infrastructure.Services.QuotationAccount;
using Regalis.Shared;
using Regalis.Shared.Api;

namespace Regalis.Infrastructure.Services.InvoiceEdit;

/// <summary>
/// invoice-edit kit (16 Dec 2026): manual invoices and edits to unpaid quotation / manual invoices.
///
/// The figures are worked out exactly as QuotationService.ApplyLinesAndTotalsAsync works out a quotation
/// (same settings, same rounding, same order: line amounts, discount on the total shared across the lines,
/// GST per line split CGST/SGST or IGST by place of supply, TDS on the taxable value, adjustment, round off),
/// so an invoice raised from a quotation and saved again without a change keeps every figure.
///
/// Lock rule (user, 16 Dec 2026): an invoice can be edited only while NO payment has been made: no paid
/// amount, no receipt (InvoicePayment, reversed or not), no successful or refunded gateway payment, no cash
/// collection, and no online payment started in the last 30 minutes. Invoices raised by a booking, pass or
/// service order are never edited here (their amount belongs to that record); cancelled / refunded neither.
/// The invoice number never changes. Every edit writes an INVOICE_EDITED audit row with the old and new
/// figures and lines (the Invoice row's own UPDATE row is written by the audit interceptor as usual).
/// </summary>
public sealed class InvoiceEditService(
    RegalisDbContext db,
    ISettingService settings,
    INumberSequenceService numberSequence,
    IInvoiceService invoices,
    IUserAdminService userAdmin,
    ICurrentUser currentUser,
    IDateTimeProvider clock,
    ILogger<InvoiceEditService> logger) : IInvoiceEditService
{
    private const int MaxLines = 200;
    private const string KeepTds = "KEEP";
    private static readonly TimeSpan PendingPaymentWindow = TimeSpan.FromMinutes(30);
    private static readonly Regex DiscountSuffix = new(@"\s*\(less discount Rs ([0-9,]+(?:\.[0-9]+)?)\)\s*$", RegexOptions.CultureInvariant);

    // ── options ────────────────────────────────────────────────────────────

    public async Task<InvoiceEditOptionsDto> GetOptionsAsync(CancellationToken ct = default)
    {
        var locations = await db.Locations.AsNoTracking()
            .OrderByDescending(l => l.IsDefault).ThenBy(l => l.LocationName)
            .Select(l => new { l.LocationId, l.LocationName, l.IsDefault })
            .ToListAsync(ct);
        int defaultLocation = locations.FirstOrDefault()?.LocationId ?? 0;
        return new InvoiceEditOptionsDto(
            locations.Select(l => new InvoiceEditLocationDto(l.LocationId, l.LocationName)).ToList(),
            defaultLocation,
            GstStates.All,
            await HomeStateAsync(ct),
            await TdsOptionsAsync(ct),
            await settings.GetDecimalAsync("Quotation.DefaultGstPercent", 18m, ct),
            NonBlank(await settings.GetStringAsync("Invoice.DefaultSacCode", "", ct)),
            await settings.GetIntAsync("Invoice.DueDays", 7, ct),
            await settings.GetBoolAsync("Quotation.RoundOffEnabled", fallback: true, ct),
            NonBlank(await settings.GetStringAsync("Invoice.TermsAndConditions", "", ct)));
    }

    public async Task<InvoiceCustomerDefaultsDto> GetCustomerDefaultsAsync(long customerId, CancellationToken ct = default)
    {
        User user = await db.Users.AsNoTracking().FirstOrDefaultAsync(u => u.UserId == customerId, ct)
            ?? throw new NotFoundException("Customer", customerId);
        if (user.UserType != UserType.Customer)
            throw new BusinessRuleException("An invoice can only be raised for a customer account.");
        return new InvoiceCustomerDefaultsDto(user.UserId, user.FullName, user.Email, NonBlank(user.MobileNumber),
            NonBlank(user.CompanyName), NonBlank(user.Gstin), ProfileAddress(user), user.DefaultLocationId);
    }

    // ── read for edit ──────────────────────────────────────────────────────

    public async Task<InvoiceEditDto> GetForEditAsync(long invoiceId, CancellationToken ct = default)
    {
        Invoice invoice = await db.Invoices.AsNoTracking().Include(i => i.Lines)
            .FirstOrDefaultAsync(i => i.InvoiceId == invoiceId, ct) ?? throw new NotFoundException("Invoice", invoiceId);
        string? quotationNumber = null;
        string? quotationPlace = null;
        if (invoice.QuotationId.HasValue)
        {
            var q = await db.Quotations.AsNoTracking().Where(x => x.QuotationId == invoice.QuotationId.Value)
                .Select(x => new { x.QuotationNumber, x.PlaceOfSupplyStateCode }).FirstOrDefaultAsync(ct);
            quotationNumber = q?.QuotationNumber;
            quotationPlace = q?.PlaceOfSupplyStateCode;
        }
        string? locked = await LockReasonAsync(invoice, ct);
        IReadOnlyList<QuotationTdsOptionDto> tds = await TdsOptionsAsync(ct);
        string? tdsCode = invoice.TdsAmount == 0m && string.IsNullOrWhiteSpace(invoice.TdsLabel) ? null
            : tds.FirstOrDefault(o => string.Equals(o.Label, invoice.TdsLabel, StringComparison.OrdinalIgnoreCase))?.Code ?? KeepTds;
        bool interState = invoice.IgstAmount != 0m || (invoice.IgstPercent != 0m && invoice.CgstAmount == 0m);
        string? place = NonBlank(invoice.PlaceOfSupplyStateCode) ?? NonBlank(quotationPlace);
        if (interState && place == null) place = null; // the form asks for the state when it is missing

        List<InvoiceEditLineDto> lines = invoice.Lines.OrderBy(l => l.LineNumber).Select(ToEditLine).ToList();
        var totals = new InvoiceTotalsDto(invoice.SubTotal, invoice.DiscountAmount, invoice.TaxableAmount, interState,
            invoice.CgstPercent, invoice.CgstAmount, invoice.SgstPercent, invoice.SgstAmount, invoice.IgstPercent, invoice.IgstAmount,
            invoice.TdsLabel, invoice.TdsPercent, invoice.TdsAmount, invoice.AdjustmentLabel, invoice.AdjustmentAmount,
            invoice.RoundOffAmount, invoice.TotalAmount, lines);
        return new InvoiceEditDto(invoice.InvoiceId, invoice.InvoiceNumber, SourceOf(invoice), quotationNumber, locked == null, locked,
            (byte)invoice.Status, invoice.CustomerId, invoice.CustomerName, invoice.CustomerEmail, invoice.CustomerMobile,
            invoice.CustomerCompanyName, invoice.CustomerGstin, invoice.BillingAddress, invoice.LocationId, invoice.InvoiceDate,
            invoice.DueDate, place, invoice.DiscountAmount, tdsCode, invoice.AdjustmentLabel, invoice.AdjustmentAmount,
            invoice.Notes, invoice.TermsAndConditions, invoice.QuotationId.HasValue, totals);
    }

    /// <summary>The line as the form shows it: the "(less discount Rs …)" text a quotation adds to the
    /// description becomes the Discount again, and Period is what makes Quantity x Rate reach the amount.</summary>
    private static InvoiceEditLineDto ToEditLine(InvoiceLine l)
    {
        string description = l.Description;
        decimal discount = 0m;
        Match m = DiscountSuffix.Match(description);
        if (m.Success && decimal.TryParse(m.Groups[1].Value.Replace(",", ""), NumberStyles.Number, CultureInfo.InvariantCulture, out decimal d))
        {
            discount = d;
            description = description.Substring(0, m.Index).TrimEnd();
        }
        decimal quantity = l.Quantity, unitPrice = l.UnitPrice, period = 1m;
        decimal gross = l.LineAmount + discount;
        decimal basis = quantity * unitPrice;
        if (basis != 0m && Round2(basis) != gross)
        {
            decimal p = Math.Round(gross / basis, 4, MidpointRounding.AwayFromZero);
            if (p > 0m && Round2(quantity * p * unitPrice) == gross) period = p;
            else if (basis >= l.LineAmount) discount = Round2(basis - l.LineAmount);
            else if (quantity != 0m) { unitPrice = Round2(l.LineAmount / quantity); discount = 0m; }
        }
        return new InvoiceEditLineDto(l.LineNumber, description, l.HsnSacCode, quantity, unitPrice, period, discount,
            l.LineAmount, l.TaxPercent, l.TaxAmount, l.TotalAmount);
    }

    // ── preview / create / update ──────────────────────────────────────────

    public async Task<InvoiceTotalsDto> PreviewAsync(SaveInvoiceRequest request, long? invoiceId, CancellationToken ct = default)
    {
        Invoice? current = invoiceId.HasValue
            ? await db.Invoices.AsNoTracking().FirstOrDefaultAsync(i => i.InvoiceId == invoiceId.Value, ct)
            : null;
        return (await ComputeAsync(request, current, ct)).Totals;
    }

    public async Task<InvoiceDto> CreateAsync(SaveInvoiceRequest request, CancellationToken ct = default)
    {
        long invoiceId = await db.Database.CreateExecutionStrategy().ExecuteAsync(async () =>
        {
            await using IDbContextTransaction tx = await db.Database.BeginTransactionAsync(ct);
            Computed calc = await ComputeAsync(request, null, ct);
            User customer = await ResolveCustomerAsync(request, ct);
            DateOnly today = IstClock.IstDateOf(clock.UtcNow);
            DateOnly invoiceDate = request.InvoiceDate ?? today;
            DateOnly dueDate = request.DueDate ?? invoiceDate.AddDays(await settings.GetIntAsync("Invoice.DueDays", 7, ct));
            GuardDates(invoiceDate, dueDate);
            int locationId = await ResolveLocationAsync(request.LocationId ?? customer.DefaultLocationId, ct);

            var invoice = new Invoice
            {
                CustomerId = customer.UserId,
                LocationId = locationId,
                InvoiceDate = invoiceDate,
                DueDate = dueDate,
                PaidAmount = 0m,
                Status = InvoiceStatus.Pending,
                CompanyName = await settings.GetStringAsync("Company.Name", "Regalis WorkSpace", ct),
                CompanyGstin = NonBlank(await settings.GetStringAsync("Company.Gstin", "", ct)),
                CompanyAddress = NonBlank(await settings.GetStringAsync("Company.Address", "", ct)),
                TermsAndConditions = Limit(NonBlank(request.TermsAndConditions), 2000, "Terms and conditions", nameof(request.TermsAndConditions)),
                Notes = Limit(NonBlank(request.Notes), 500, "Notes", nameof(request.Notes))
            };
            ApplyCustomerSnapshot(invoice, request, customer);
            invoice.PlaceOfSupplyStateCode = calc.PlaceCode;
            ApplyFigures(invoice, calc);
            foreach (InvoiceLine line in calc.Lines) invoice.Lines.Add(line);
            invoice.InvoiceNumber = await numberSequence.NextAsync("Invoice", ct);
            db.Invoices.Add(invoice);
            await db.SaveChangesAsync(ct);

            DateTime now = clock.UtcNow;
            db.Notifications.Add(new Notification
            {
                UserId = invoice.CustomerId,
                Audience = NotificationAudience.SingleUser,
                Title = "Your invoice is ready",
                Message = $"Invoice {invoice.InvoiceNumber} for Rs {invoice.TotalAmount:N2} is due on {invoice.DueDate:dd MMM yyyy}.",
                Category = NotificationCategory.Invoice,
                Priority = NotificationPriority.Normal,
                ReferenceType = "Invoice",
                ReferenceId = invoice.InvoiceId,
                ActionLabel = "View invoice",
                ActionRoute = "/invoices",
                SentUtc = now
            });
            Audit("INVOICE_CREATED_MANUAL", invoice, null, Snapshot(invoice, invoice.Lines), now);
            await db.SaveChangesAsync(ct);
            await tx.CommitAsync(ct);
            logger.LogInformation("Manual invoice {InvoiceNumber} raised for customer {CustomerId}", invoice.InvoiceNumber, invoice.CustomerId);
            return invoice.InvoiceId;
        });
        return await invoices.GetInvoiceAsync(invoiceId, ct);
    }

    public async Task<InvoiceDto> UpdateAsync(long invoiceId, SaveInvoiceRequest request, CancellationToken ct = default)
    {
        await db.Database.CreateExecutionStrategy().ExecuteAsync(async () =>
        {
            await using IDbContextTransaction tx = await db.Database.BeginTransactionAsync(ct);
            await db.Database.ExecuteSqlInterpolatedAsync($"SELECT InvoiceId FROM TRN_Invoice WITH (UPDLOCK, HOLDLOCK) WHERE InvoiceId = {invoiceId}", ct);
            Invoice invoice = await db.Invoices.Include(i => i.Lines).FirstOrDefaultAsync(i => i.InvoiceId == invoiceId, ct)
                ?? throw new NotFoundException("Invoice", invoiceId);
            await db.Entry(invoice).ReloadAsync(ct);
            string? locked = await LockReasonAsync(invoice, ct);
            if (locked != null) throw new BusinessRuleException(locked, "INVOICE_LOCKED");

            object before = Snapshot(invoice, invoice.Lines);
            decimal oldTotal = invoice.TotalAmount;
            Computed calc = await ComputeAsync(request, invoice, ct);

            if (request.CustomerId.HasValue && request.CustomerId.Value != invoice.CustomerId)
            {
                if (invoice.QuotationId.HasValue)
                    throw new BusinessRuleException("This invoice was raised from a quotation, so it stays with that quotation's customer. Change the billing details instead, or cancel it and raise a new one.");
                invoice.CustomerId = (await ResolveCustomerAsync(request, ct)).UserId;
            }
            else if (!request.CustomerId.HasValue && !invoice.QuotationId.HasValue && NonBlank(request.CustomerEmail) != null
                     && !string.Equals(request.CustomerEmail!.Trim(), invoice.CustomerEmail, StringComparison.OrdinalIgnoreCase))
            {
                // A manual invoice moved to a person who is not picked from the list: find or create the account.
                invoice.CustomerId = (await ResolveCustomerAsync(request, ct)).UserId;
            }
            User customer = await db.Users.AsNoTracking().FirstAsync(u => u.UserId == invoice.CustomerId, ct);

            DateOnly invoiceDate = request.InvoiceDate ?? invoice.InvoiceDate;
            DateOnly dueDate = request.DueDate ?? invoice.DueDate;
            GuardDates(invoiceDate, dueDate);
            invoice.InvoiceDate = invoiceDate;
            invoice.DueDate = dueDate;
            if (request.LocationId.HasValue) invoice.LocationId = await ResolveLocationAsync(request.LocationId, ct);
            ApplyCustomerSnapshot(invoice, request, customer);
            invoice.PlaceOfSupplyStateCode = calc.PlaceCode;
            invoice.Notes = Limit(NonBlank(request.Notes), 500, "Notes", nameof(request.Notes));
            if (!invoice.QuotationId.HasValue)
                invoice.TermsAndConditions = Limit(NonBlank(request.TermsAndConditions), 2000, "Terms and conditions", nameof(request.TermsAndConditions));
            ApplyFigures(invoice, calc);
            db.InvoiceLines.RemoveRange(invoice.Lines.ToList());
            invoice.Lines.Clear();
            foreach (InvoiceLine line in calc.Lines) invoice.Lines.Add(line);
            await db.SaveChangesAsync(ct);

            DateTime now = clock.UtcNow;
            Audit("INVOICE_EDITED", invoice, before, Snapshot(invoice, calc.Lines), now);
            if (invoice.QuotationId.HasValue)
            {
                db.Set<QuotationEvent>().Add(new QuotationEvent
                {
                    QuotationId = invoice.QuotationId.Value,
                    EventType = QuotationEventType.NoteAdded,
                    ActorType = QuotationActorType.Admin,
                    ActorUserId = currentUser.IsAuthenticated ? currentUser.UserId : null,
                    Summary = Trunc($"Invoice {invoice.InvoiceNumber} edited by {currentUser.FullName ?? currentUser.Email ?? "an admin"}; total Rs {oldTotal:N2} -> Rs {invoice.TotalAmount:N2}.", 500),
                    CreatedUtc = now
                });
            }
            await db.SaveChangesAsync(ct);
            await tx.CommitAsync(ct);
            logger.LogInformation("Invoice {InvoiceNumber} edited", invoice.InvoiceNumber);
            return 0;
        });
        return await invoices.GetInvoiceAsync(invoiceId, ct);
    }

    // ── lock rule ──────────────────────────────────────────────────────────

    private async Task<string?> LockReasonAsync(Invoice invoice, CancellationToken ct)
    {
        if (invoice.Status == InvoiceStatus.Cancelled) return "This invoice is cancelled, so it cannot be edited.";
        if (invoice.Status == InvoiceStatus.Refunded) return "This invoice is refunded, so it cannot be edited.";
        if (invoice.BookingId.HasValue || invoice.CustomerPassId.HasValue || invoice.ServiceOrderId.HasValue)
            return "This invoice was raised by a " + (invoice.BookingId.HasValue ? "booking" : invoice.CustomerPassId.HasValue ? "pass purchase" : "service order")
                   + ", and its amount comes from that record, so it cannot be edited here. Cancel it if it is wrong.";
        const string paid = "A payment has been recorded against this invoice, so it can no longer be edited. Only an invoice with no payment can be changed.";
        if (invoice.PaidAmount != 0m || invoice.Status == InvoiceStatus.Paid || invoice.Status == InvoiceStatus.PartiallyPaid) return paid;
        long id = invoice.InvoiceId;
        if (await db.Set<InvoicePayment>().IgnoreQueryFilters().AnyAsync(r => r.InvoiceId == id, ct)) return paid;
        if (await db.CashCollections.IgnoreQueryFilters().AnyAsync(c => c.InvoiceId == id && c.Status != CashCollectionStatus.Voided, ct)) return paid;
        if (await db.Payments.IgnoreQueryFilters().AnyAsync(p => p.InvoiceId == id && (p.Status == PaymentStatus.Success || p.Status == PaymentStatus.Refunded), ct)) return paid;
        DateTime since = clock.UtcNow - PendingPaymentWindow;
        if (await db.Payments.AnyAsync(p => p.InvoiceId == id && p.Status == PaymentStatus.Pending && p.CreatedDate >= since, ct))
            return "The customer started an online payment for this invoice in the last 30 minutes. Try again once it has finished or expired.";
        return null;
    }

    private static string SourceOf(Invoice i) =>
        i.QuotationId.HasValue ? "Quotation" : i.BookingId.HasValue ? "Booking" : i.CustomerPassId.HasValue ? "Pass"
        : i.ServiceOrderId.HasValue ? "Service order" : "Manual";

    // ── figures ────────────────────────────────────────────────────────────

    private sealed record Computed(InvoiceTotalsDto Totals, List<InvoiceLine> Lines, string? PlaceCode);

    private async Task<Computed> ComputeAsync(SaveInvoiceRequest request, Invoice? current, CancellationToken ct)
    {
        var errors = new List<ApiError>();
        decimal defaultGst = await settings.GetDecimalAsync("Quotation.DefaultGstPercent", 18m, ct);
        string homeState = await HomeStateAsync(ct);
        bool roundOffEnabled = await settings.GetBoolAsync("Quotation.RoundOffEnabled", fallback: true, ct);

        string? place = NonBlank(request.PlaceOfSupplyStateCode);
        if (place != null && !GstStates.All.Any(s => s.Code == place))
            errors.Add(new ApiError("VALIDATION_ERROR", $"Place of supply \"{place}\" is not a GST state code.", "PlaceOfSupplyStateCode"));
        bool intraState = place == null || place == homeState;

        List<SaveInvoiceLineRequest> input = request.Lines ?? new List<SaveInvoiceLineRequest>();
        if (input.Count == 0) errors.Add(new ApiError("VALIDATION_ERROR", "Add at least one line.", "Lines"));
        if (input.Count > MaxLines) errors.Add(new ApiError("VALIDATION_ERROR", $"An invoice can have at most {MaxLines} lines.", "Lines"));

        var lines = new List<(InvoiceLine Line, bool Heading, decimal Discount, decimal Period)>();
        int n = 0;
        foreach (SaveInvoiceLineRequest l in input.Take(MaxLines))
        {
            n++;
            string field = $"Lines[{n - 1}]";
            string description = (l.Description ?? "").Trim();
            if (description.Length == 0) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: enter a description.", field + ".Description"));
            if (l.Quantity < 0m) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: quantity cannot be negative.", field + ".Quantity"));
            if (l.UnitPrice < 0m) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: rate cannot be negative.", field + ".UnitPrice"));
            decimal period = l.Period ?? 1m;
            if (period <= 0m) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: period must be more than zero.", field + ".Period"));
            decimal tax = l.TaxPercent ?? defaultGst;
            if (tax < 0m || tax > 100m) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: GST % must be between 0 and 100.", field + ".TaxPercent"));
            bool heading = l.Quantity == 0m && l.UnitPrice == 0m;
            decimal gross = heading ? 0m : Round2(l.Quantity * period * l.UnitPrice);
            decimal discount = heading ? 0m : (l.DiscountAmount ?? 0m);
            if (discount < 0m) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: discount cannot be negative.", field + ".DiscountAmount"));
            if (discount > gross) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: discount cannot be more than the line amount ({gross:N2}).", field + ".DiscountAmount"));
            string suffix = discount > 0m ? $" (less discount Rs {discount:N2})" : "";
            string text = description.Length + suffix.Length <= 300 ? (description + suffix).Trim()
                : (description.Substring(0, Math.Max(0, 297 - suffix.Length)).TrimEnd() + "..." + suffix).Trim();
            string? sac = NonBlank(l.HsnSacCode);
            if (sac != null && sac.Length > 20) errors.Add(new ApiError("VALIDATION_ERROR", $"Line {n}: HSN/SAC is longer than 20 characters.", field + ".HsnSacCode"));
            lines.Add((new InvoiceLine
            {
                LineNumber = n,
                Description = text,
                HsnSacCode = sac,
                Quantity = heading ? 0m : l.Quantity,
                UnitPrice = heading ? 0m : l.UnitPrice,
                LineAmount = Round2(gross - Math.Min(Math.Max(discount, 0m), gross)),
                TaxPercent = heading ? 0m : tax
            }, heading, discount, period));
        }

        List<(InvoiceLine Line, bool Heading, decimal Discount, decimal Period)> priced = lines.Where(x => !x.Heading).ToList();
        decimal subTotal = Round2(priced.Sum(x => x.Line.LineAmount));
        decimal headerDiscount = request.DiscountAmount ?? 0m;
        if (headerDiscount < 0m) errors.Add(new ApiError("VALIDATION_ERROR", "Discount cannot be negative.", "DiscountAmount"));
        if (headerDiscount > subTotal) errors.Add(new ApiError("VALIDATION_ERROR", "Discount cannot be more than the sub total.", "DiscountAmount"));

        // TDS: an option code, or KEEP = the label and rate this invoice already has (one no longer in the settings).
        string? tdsLabel = null;
        decimal tdsPercent = 0m;
        string? tdsCode = NonBlank(request.TdsCode);
        if (tdsCode != null)
        {
            if (tdsCode == KeepTds && current != null && (current.TdsPercent != 0m || !string.IsNullOrWhiteSpace(current.TdsLabel)))
            {
                tdsLabel = current.TdsLabel;
                tdsPercent = current.TdsPercent;
            }
            else
            {
                QuotationTdsOptionDto? option = (await TdsOptionsAsync(ct)).FirstOrDefault(o => string.Equals(o.Code, tdsCode, StringComparison.OrdinalIgnoreCase));
                if (option == null) errors.Add(new ApiError("VALIDATION_ERROR", $"TDS \"{tdsCode}\" is not one of the TDS options in Settings.", "TdsCode"));
                else { tdsLabel = option.Label; tdsPercent = option.Percent; }
            }
        }
        string? adjustmentLabel = NonBlank(request.AdjustmentLabel);
        if (adjustmentLabel != null && adjustmentLabel.Length > 50) errors.Add(new ApiError("VALIDATION_ERROR", "Adjustment label is longer than 50 characters.", "AdjustmentLabel"));
        if (errors.Count > 0) throw new AppValidationException(errors);

        // Discount on the total, shared across the priced lines in proportion; the last line takes the remainder.
        decimal shared = 0m;
        decimal taxable = 0m, cgst = 0m, sgst = 0m, igst = 0m;
        var lineDtos = new List<InvoiceEditLineDto>();
        for (int i = 0; i < priced.Count; i++)
        {
            InvoiceLine line = priced[i].Line;
            decimal share = i == priced.Count - 1 ? headerDiscount - shared
                : subTotal == 0m ? 0m : Round2(headerDiscount * line.LineAmount / subTotal);
            shared += share;
            decimal lineTaxable = Round2(line.LineAmount - share);
            decimal tax = Round2(lineTaxable * line.TaxPercent / 100m);
            line.TaxAmount = tax;
            line.TotalAmount = Round2(lineTaxable + tax);
            taxable += lineTaxable;
            if (intraState)
            {
                decimal c = Math.Round(tax / 2m, 2, MidpointRounding.AwayFromZero);
                cgst += c;
                sgst += tax - c;
            }
            else igst += tax;
        }
        foreach (var x in lines.Where(x => x.Heading)) { x.Line.TaxAmount = 0m; x.Line.TotalAmount = 0m; }
        foreach (var x in lines)
            lineDtos.Add(new InvoiceEditLineDto(x.Line.LineNumber, (DiscountSuffix.Match(x.Line.Description) is { Success: true } mm ? x.Line.Description.Substring(0, mm.Index).TrimEnd() : x.Line.Description),
                x.Line.HsnSacCode, x.Line.Quantity, x.Line.UnitPrice, x.Period, x.Heading ? 0m : x.Discount, x.Line.LineAmount, x.Line.TaxPercent, x.Line.TaxAmount, x.Line.TotalAmount));

        List<decimal> rates = priced.Select(x => x.Line.TaxPercent).Distinct().ToList();
        decimal single = rates.Count == 1 ? rates[0] : 0m;
        decimal tdsAmount = Round2(taxable * tdsPercent / 100m);
        decimal adjustment = request.AdjustmentAmount ?? 0m;
        decimal raw = taxable + cgst + sgst + igst - tdsAmount + adjustment;
        decimal roundOff = roundOffEnabled ? Math.Round(raw, 0, MidpointRounding.AwayFromZero) - raw : 0m;
        decimal total = Round2(raw + roundOff);
        if (total <= 0m)
            throw new AppValidationException(new[] { new ApiError("VALIDATION_ERROR", "The invoice total must be more than zero. Check the lines, discount and adjustment.", "Lines") });

        var totals = new InvoiceTotalsDto(subTotal, headerDiscount, taxable, !intraState,
            intraState ? single / 2m : 0m, cgst, intraState ? single / 2m : 0m, sgst, intraState ? 0m : single, igst,
            tdsLabel, tdsPercent, tdsAmount, adjustmentLabel, adjustment, roundOff, total, lineDtos);
        return new Computed(totals, lines.Select(x => x.Line).ToList(), place);
    }

    private static void ApplyFigures(Invoice invoice, Computed calc)
    {
        InvoiceTotalsDto t = calc.Totals;
        invoice.SubTotal = t.SubTotal;
        invoice.DiscountAmount = t.DiscountAmount;
        invoice.TaxableAmount = t.TaxableAmount;
        invoice.CgstPercent = t.CgstPercent;
        invoice.SgstPercent = t.SgstPercent;
        invoice.IgstPercent = t.IgstPercent;
        invoice.CgstAmount = t.CgstAmount;
        invoice.SgstAmount = t.SgstAmount;
        invoice.IgstAmount = t.IgstAmount;
        invoice.TdsLabel = t.TdsLabel;
        invoice.TdsPercent = t.TdsPercent;
        invoice.TdsAmount = t.TdsAmount;
        invoice.AdjustmentLabel = t.AdjustmentLabel;
        invoice.AdjustmentAmount = t.AdjustmentAmount;
        invoice.RoundOffAmount = t.RoundOffAmount;
        invoice.TotalAmount = t.TotalAmount;
    }

    // ── customer ───────────────────────────────────────────────────────────

    /// <summary>The account to bill: the picked customer, else an account with the typed email or mobile,
    /// else a new customer account (signs in with "Forgot password" or Google, like Add New Customer).</summary>
    private async Task<User> ResolveCustomerAsync(SaveInvoiceRequest request, CancellationToken ct)
    {
        if (request.CustomerId.HasValue)
        {
            User picked = await db.Users.FirstOrDefaultAsync(u => u.UserId == request.CustomerId.Value, ct)
                ?? throw new NotFoundException("Customer", request.CustomerId.Value);
            if (picked.UserType != UserType.Customer) throw new BusinessRuleException("An invoice can only be raised for a customer account.");
            return picked;
        }
        string? name = NonBlank(request.CustomerName);
        string? email = NonBlank(request.CustomerEmail);
        string? rawMobile = NonBlank(request.CustomerMobile);
        var errors = new List<ApiError>();
        if (name == null) errors.Add(new ApiError("VALIDATION_ERROR", "Enter the customer's name.", "CustomerName"));
        if (email == null) errors.Add(new ApiError("VALIDATION_ERROR", "Pick a customer, or enter the new customer's email.", "CustomerEmail"));
        if (errors.Count > 0) throw new AppValidationException(errors);

        string lower = email!.ToLowerInvariant();
        var byEmail = await db.Users.Where(u => !u.IsDeleted && u.Email.ToLower() == lower)
            .Select(u => new { u.UserId, u.UserType, u.FullName }).ToListAsync(ct);
        if (byEmail.Any(u => u.UserType != UserType.Customer))
            throw new BusinessRuleException($"The email {email} belongs to a Regalis staff account. Use the customer's own email.");
        if (byEmail.Count > 0) return await db.Users.FirstAsync(u => u.UserId == byEmail[0].UserId, ct);

        string? mobile = rawMobile == null ? null : QuotationCustomerAccounts.NormaliseMobile(rawMobile);
        if (mobile != null)
        {
            string[] aliases = MobileNumbers.Aliases(mobile).Append(rawMobile!).Distinct().ToArray();
            var byMobile = await db.Users.Where(u => !u.IsDeleted && aliases.Contains(u.MobileNumber))
                .Select(u => new { u.UserId, u.UserType }).ToListAsync(ct);
            if (byMobile.Any(u => u.UserType != UserType.Customer))
                throw new BusinessRuleException($"The mobile number {rawMobile} belongs to a Regalis staff account. Use the customer's own number.");
            if (byMobile.Count > 0) return await db.Users.FirstAsync(u => u.UserId == byMobile[0].UserId, ct);
        }
        if (mobile == null)
            throw new AppValidationException(new[] { new ApiError("VALIDATION_ERROR", $"No customer has the email {email}. Enter their mobile number too, so a customer account can be created.", "CustomerMobile") });

        int roleId = await db.Roles.AsNoTracking().Where(r => r.RoleCode == "CUSTOMER").Select(r => r.RoleId).FirstOrDefaultAsync(ct);
        if (roleId == 0) throw new BusinessRuleException("The customer account could not be created: the CUSTOMER role is missing.");
        var create = new CreateUserRequest(name!, email!, mobile, TemporaryPassword(), 1, new[] { roleId }, NonBlank(request.CustomerCompanyName), request.LocationId);
        ValidationResult check = new CreateUserRequestValidator().Validate(create);
        if (!check.IsValid)
            throw new AppValidationException(check.Errors.Select(e => new ApiError("VALIDATION_ERROR", "New customer: " + e.ErrorMessage,
                e.PropertyName == "FullName" ? "CustomerName" : e.PropertyName == "MobileNumber" ? "CustomerMobile" : e.PropertyName == "Email" ? "CustomerEmail" : e.PropertyName)).ToList());

        IDbContextTransaction tx = db.Database.CurrentTransaction ?? throw new InvalidOperationException("ResolveCustomerAsync must run inside the invoice transaction.");
        HashSet<object> tracked = db.ChangeTracker.Entries().Select(e => e.Entity).ToHashSet(ReferenceEqualityComparer.Instance);
        await tx.CreateSavepointAsync("InvoiceCustomer", ct);
        UserDetailDto created;
        try
        {
            created = await userAdmin.CreateUserAsync(create, ct);
            User user = await db.Users.FirstAsync(u => u.UserId == created.UserId, ct);
            string? gstin = NonBlank(request.CustomerGstin);
            string? address = NonBlank(request.BillingAddress);
            if (gstin != null && string.IsNullOrWhiteSpace(user.Gstin)) user.Gstin = gstin.ToUpperInvariant();
            if (address != null && string.IsNullOrWhiteSpace(user.Address)) user.Address = address.Length > 500 ? address.Substring(0, 500) : address;
            await db.SaveChangesAsync(ct);
        }
        catch (Exception ex) when (ex is AppException || ex is DbUpdateException)
        {
            await tx.RollbackToSavepointAsync("InvoiceCustomer", ct);
            foreach (EntityEntry entry in db.ChangeTracker.Entries().Where(e => !tracked.Contains(e.Entity)).ToList()) entry.State = EntityState.Detached;
            string message = ex is AppException app ? app.Message : (ex.InnerException?.Message ?? ex.Message);
            throw new BusinessRuleException("The customer account could not be created: " + message.TrimEnd('.') + ".");
        }
        await tx.ReleaseSavepointAsync("InvoiceCustomer", ct);
        db.AuditLogs.Add(new AuditLog
        {
            UserId = currentUser.IsAuthenticated ? currentUser.UserId : null,
            UserName = currentUser.FullName ?? currentUser.Email,
            Action = "INVOICE_CUSTOMER_CREATED",
            ModuleName = "Finance",
            EntityName = "User",
            EntityId = created.UserId.ToString(CultureInfo.InvariantCulture),
            NewValue = JsonSerializer.Serialize(new { CustomerId = created.UserId, created.FullName, Email = email, Mobile = mobile, Reason = "New person on a manual invoice" }),
            IpAddress = currentUser.IpAddress,
            UserAgent = currentUser.UserAgent,
            CorrelationId = currentUser.CorrelationId,
            TimestampUtc = clock.UtcNow
        });
        logger.LogInformation("Customer {CustomerId} created for a manual invoice", created.UserId);
        return await db.Users.FirstAsync(u => u.UserId == created.UserId, ct);
    }

    /// <summary>What the invoice prints for the customer: what the admin typed; a blank takes the profile.</summary>
    private static void ApplyCustomerSnapshot(Invoice invoice, SaveInvoiceRequest r, User customer)
    {
        invoice.CustomerName = Limit(NonBlank(r.CustomerName) ?? customer.FullName, 150, "Customer name", nameof(r.CustomerName))!;
        invoice.CustomerEmail = Limit(NonBlank(r.CustomerEmail) ?? customer.Email, 256, "Customer email", nameof(r.CustomerEmail))!;
        invoice.CustomerMobile = Limit(NonBlank(r.CustomerMobile) ?? NonBlank(customer.MobileNumber), 20, "Customer mobile", nameof(r.CustomerMobile));
        invoice.CustomerCompanyName = Limit(NonBlank(r.CustomerCompanyName) ?? NonBlank(customer.CompanyName), 200, "Company name", nameof(r.CustomerCompanyName));
        invoice.CustomerGstin = Limit((NonBlank(r.CustomerGstin) ?? NonBlank(customer.Gstin))?.ToUpperInvariant(), 20, "Customer GSTIN", nameof(r.CustomerGstin));
        invoice.BillingAddress = Limit(NonBlank(r.BillingAddress) ?? ProfileAddress(customer), 500, "Billing address", nameof(r.BillingAddress));
    }

    private static string? ProfileAddress(User u) =>
        NonBlank(u.Address) ?? NonBlank(string.Join(", ", new[] { u.AddressLine1, u.AddressLine2, u.City, u.State, u.PostalCode }.Where(s => !string.IsNullOrWhiteSpace(s)).Select(s => s!.Trim())));

    // ── helpers ────────────────────────────────────────────────────────────

    private async Task<int> ResolveLocationAsync(int? requested, CancellationToken ct)
    {
        if (requested.HasValue && await db.Locations.AnyAsync(l => l.LocationId == requested.Value, ct)) return requested.Value;
        if (requested.HasValue && requested.Value != 0) throw new NotFoundException("Location", requested.Value);
        return await db.Locations.OrderByDescending(l => l.IsDefault).ThenBy(l => l.LocationId).Select(l => l.LocationId).FirstAsync(ct);
    }

    private static void GuardDates(DateOnly invoiceDate, DateOnly dueDate)
    {
        if (dueDate < invoiceDate)
            throw new AppValidationException(new[] { new ApiError("VALIDATION_ERROR", "The due date cannot be before the invoice date.", "DueDate") });
    }

    private async Task<string> HomeStateAsync(CancellationToken ct) => await settings.GetStringAsync("Quotation.HomeStateCode", "29", ct);

    private async Task<IReadOnlyList<QuotationTdsOptionDto>> TdsOptionsAsync(CancellationToken ct)
    {
        string text = await settings.GetStringAsync("Quotation.TdsOptions", "194I|194-I Rent 10%|10;194J|194-J Professional 10%|10", ct);
        var list = new List<QuotationTdsOptionDto>();
        foreach (string part in text.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            string[] bits = part.Split('|', StringSplitOptions.TrimEntries);
            if (bits.Length == 3 && decimal.TryParse(bits[2], NumberStyles.Number, CultureInfo.InvariantCulture, out decimal pct))
                list.Add(new QuotationTdsOptionDto(bits[0], bits[1], pct));
        }
        return list;
    }

    private static object Snapshot(Invoice i, IEnumerable<InvoiceLine> lines) => new
    {
        i.InvoiceNumber, i.CustomerId, i.CustomerName, i.CustomerEmail, i.CustomerMobile, i.CustomerCompanyName, i.CustomerGstin, i.BillingAddress,
        i.LocationId, InvoiceDate = i.InvoiceDate.ToString("yyyy-MM-dd"), DueDate = i.DueDate.ToString("yyyy-MM-dd"), i.PlaceOfSupplyStateCode,
        i.SubTotal, i.DiscountAmount, i.TaxableAmount, i.CgstAmount, i.SgstAmount, i.IgstAmount, i.TdsLabel, i.TdsAmount,
        i.AdjustmentLabel, i.AdjustmentAmount, i.RoundOffAmount, i.TotalAmount, i.Notes,
        Lines = lines.OrderBy(l => l.LineNumber).Select(l => new { l.LineNumber, l.Description, l.HsnSacCode, l.Quantity, l.UnitPrice, l.LineAmount, l.TaxPercent, l.TaxAmount, l.TotalAmount }).ToList()
    };

    private void Audit(string action, Invoice invoice, object? before, object after, DateTime now)
    {
        db.AuditLogs.Add(new AuditLog
        {
            UserId = currentUser.IsAuthenticated ? currentUser.UserId : null,
            UserName = currentUser.FullName ?? currentUser.Email,
            Action = action,
            ModuleName = "Finance",
            EntityName = "Invoice",
            EntityId = invoice.InvoiceId.ToString(CultureInfo.InvariantCulture),
            OldValue = before == null ? null : JsonSerializer.Serialize(before),
            NewValue = JsonSerializer.Serialize(after),
            IpAddress = currentUser.IpAddress,
            UserAgent = currentUser.UserAgent,
            CorrelationId = currentUser.CorrelationId,
            TimestampUtc = now
        });
    }

    private static string? Limit(string? value, int max, string label, string field)
    {
        if (value != null && value.Length > max)
            throw new AppValidationException(new[] { new ApiError("VALIDATION_ERROR", $"{label} is longer than {max} characters.", field) });
        return value;
    }

    private static string Trunc(string s, int max) => s.Length <= max ? s : s.Substring(0, max);
    private static decimal Round2(decimal v) => Math.Round(v, 2, MidpointRounding.AwayFromZero);
    private static string? NonBlank(string? s) => string.IsNullOrWhiteSpace(s) ? null : s.Trim();

    private static string TemporaryPassword()
    {
        const string alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789";
        Span<byte> bytes = stackalloc byte[20];
        RandomNumberGenerator.Fill(bytes);
        var chars = new char[24];
        for (int i = 0; i < 20; i++) chars[i] = alphabet[bytes[i] % alphabet.Length];
        chars[20] = '#'; chars[21] = '7'; chars[22] = 'q'; chars[23] = 'Z';
        return new string(chars);
    }
}
