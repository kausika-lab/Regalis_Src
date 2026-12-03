using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Entities.Finance;
using Regalis.Domain.Entities.Finance.Billing;
using Regalis.Domain.Entities.Masters;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

public partial class PurchaseWorkflowService
{
    private static string? Blank(string? s) => string.IsNullOrWhiteSpace(s) ? null : s.Trim();

    private static string? AddressOf(Location? l) => l == null ? null
        : Blank(string.Join(", ", new[] { l.AddressLine1, l.AddressLine2, l.City, string.Join(" ", new[] { l.State, l.PostalCode }.Where(p => !string.IsNullOrWhiteSpace(p))) }
            .Where(p => !string.IsNullOrWhiteSpace(p))));

    private static string? SupplierAddress(Supplier s) =>
        Blank(string.Join(", ", new[] { s.AddressLine, s.City, string.Join(" ", new[] { s.State, s.Pincode }.Where(p => !string.IsNullOrWhiteSpace(p))) }
            .Where(p => !string.IsNullOrWhiteSpace(p))));

    private async Task<PurchaseLetterhead> LetterheadAsync(int? locationId, CancellationToken ct)
    {
        Location? location = locationId == null ? null : await db.Locations.IgnoreQueryFilters().AsNoTracking().FirstOrDefaultAsync(l => l.LocationId == locationId, ct);
        location ??= await db.Locations.AsNoTracking().OrderByDescending(l => l.IsDefault).ThenBy(l => l.LocationId).FirstOrDefaultAsync(ct);
        string logoPath = await settings.GetStringAsync("Company.LogoPath", "", ct);
        byte[]? logo = null;
        if (!string.IsNullOrWhiteSpace(logoPath) && File.Exists(logoPath)
            && Path.GetExtension(logoPath).ToLowerInvariant() is ".png" or ".jpg" or ".jpeg")
        {
            logo = await File.ReadAllBytesAsync(logoPath, ct);
        }
        return new PurchaseLetterhead(
            await settings.GetStringAsync("Company.Name", "Regalis WorkSpace", ct),
            Blank(await settings.GetStringAsync("Company.Address", "", ct)) ?? AddressOf(location),
            Blank(await settings.GetStringAsync("Company.Gstin", "", ct)),
            Blank(await settings.GetStringAsync("Company.Phone", "", ct)) ?? location?.ContactNumber,
            Blank(await settings.GetStringAsync("Company.Email", "", ct)) ?? location?.Email,
            logo);
    }

    private async Task<PdfParty> SupplierPartyAsync(int supplierId, string? gstinOnDocument, CancellationToken ct)
    {
        Supplier s = await db.Suppliers.IgnoreQueryFilters().AsNoTracking().FirstAsync(x => x.SupplierId == supplierId, ct);
        string? pan = await db.Set<SupplierTaxProfile>().AsNoTracking().Where(p => p.SupplierId == supplierId).Select(p => p.Pan).FirstOrDefaultAsync(ct);
        return new PdfParty(s.SupplierName, SupplierAddress(s), gstinOnDocument ?? s.Gstin, pan,
            Blank(string.Join(" · ", new[] { s.ContactPerson, s.MobileNumber, s.Email }.Where(p => !string.IsNullOrWhiteSpace(p)))));
    }

    public async Task<byte[]> GetBillPdfAsync(long purchaseBillId, CancellationToken ct = default)
    {
        PurchaseBill bill = await db.Set<PurchaseBill>().AsNoTracking().Include(b => b.Lines)
            .FirstOrDefaultAsync(b => b.PurchaseBillId == purchaseBillId, ct) ?? throw new NotFoundException("Purchase bill", purchaseBillId);
        string? poNumber = bill.PurchaseOrderId == null ? null
            : await db.PurchaseOrders.IgnoreQueryFilters().AsNoTracking().Where(p => p.PurchaseOrderId == bill.PurchaseOrderId).Select(p => p.PoNumber).FirstOrDefaultAsync(ct);
        string? locationName = await db.Locations.IgnoreQueryFilters().AsNoTracking().Where(l => l.LocationId == bill.LocationId).Select(l => l.LocationName).FirstOrDefaultAsync(ct);
        var payments = await (from a in db.Set<VendorPaymentAllocation>().AsNoTracking()
                              join v in db.Set<VendorPayment>() on a.VendorPaymentId equals v.VendorPaymentId
                              where a.PurchaseBillId == purchaseBillId
                              orderby v.PaidOn, v.VendorPaymentId
                              select new { v.PaymentNumber, v.PaidOn, v.Mode, v.Reference, v.IsReversed, a.Amount, a.TdsAmount }).ToListAsync(ct);
        decimal paid = payments.Where(p => !p.IsReversed).Sum(p => p.Amount);
        decimal balance = bill.Status == PurchaseBillStatus.Cancelled ? 0m : bill.BillTotal - paid;
        bool overdue = PurchaseWorkflowRules.IsPayable(bill.Status) && balance > 0m && bill.DueDate < Today;
        string? approvedBy = bill.ApprovedByUserId == null ? null
            : await db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => u.UserId == bill.ApprovedByUserId).Select(u => u.FullName).FirstOrDefaultAsync(ct);
        string? pos = bill.PlaceOfSupplyCode;
        var doc = new PdfBill(bill.BillNumber, bill.SupplierBillNo, bill.BillDate, bill.DueDate, poNumber, PurchaseWorkflowRules.BillStatusName(bill.Status),
            PurchaseWorkflowRules.PaymentStatusName(bill.Status), overdue, locationName, pos, bill.IsInterState,
            await SupplierPartyAsync(bill.SupplierId, bill.SupplierGstin, ct),
            bill.Lines.OrderBy(l => l.LineNumber).Select(l => new PdfBillLine(l.LineNumber, l.Description, l.HsnSac, l.Quantity, l.Rate, l.TaxableValue,
                l.GstRate, l.CgstAmount + l.SgstAmount + l.IgstAmount)).ToList(),
            bill.TaxableValue, bill.CgstAmount, bill.SgstAmount, bill.IgstAmount, bill.BillTotal,
            bill.TdsSection != null ? $"TDS {bill.TdsSection} @ {bill.TdsRate:0.##}% (at payment)" : null, bill.TdsAmount, paid, balance,
            payments.Select(p => new PdfPaymentLine(p.PaymentNumber, p.PaidOn, PurchaseWorkflowRules.ModeName(p.Mode), p.Reference, p.Amount - p.TdsAmount,
                p.TdsAmount, p.IsReversed)).ToList(),
            bill.Notes, approvedBy, bill.ApprovedUtc);
        return PurchaseDocumentPdf.Bill(doc, await LetterheadAsync(bill.LocationId, ct));
    }

    public async Task<byte[]> GetPaymentReceiptPdfAsync(long vendorPaymentId, CancellationToken ct = default)
    {
        VendorPayment v = await db.Set<VendorPayment>().AsNoTracking().Include(x => x.Allocations)
            .FirstOrDefaultAsync(x => x.VendorPaymentId == vendorPaymentId, ct) ?? throw new NotFoundException("Vendor payment", vendorPaymentId);
        var billIds = v.Allocations.Select(a => a.PurchaseBillId).ToList();
        var bills = await db.Set<PurchaseBill>().AsNoTracking().Where(b => billIds.Contains(b.PurchaseBillId))
            .Select(b => new { b.PurchaseBillId, b.BillNumber, b.SupplierBillNo, b.BillDate, b.BillTotal, b.LocationId }).ToListAsync(ct);
        // Balance after this payment: everything live paid up to and including this payment.
        var history = await (from a in db.Set<VendorPaymentAllocation>().AsNoTracking()
                             join p in db.Set<VendorPayment>() on a.VendorPaymentId equals p.VendorPaymentId
                             where billIds.Contains(a.PurchaseBillId) && !p.IsReversed && p.VendorPaymentId <= vendorPaymentId
                             select new { a.PurchaseBillId, a.Amount }).ToListAsync(ct);
        string? paidFrom = v.FromPettyCash ? "Petty cash"
            : v.BankAccountId == null ? null
            : await db.BankAccounts.IgnoreQueryFilters().AsNoTracking().Where(a => a.BankAccountId == v.BankAccountId).Select(a => a.BankName + " · " + a.AccountCode).FirstOrDefaultAsync(ct);
        string? paidBy = await db.Users.IgnoreQueryFilters().AsNoTracking().Where(u => u.UserId == v.PaidByUserId).Select(u => u.FullName).FirstOrDefaultAsync(ct);
        var allocations = v.Allocations.Select(a =>
        {
            var b = bills.First(x => x.PurchaseBillId == a.PurchaseBillId);
            decimal paidToDate = v.IsReversed
                ? history.Where(h => h.PurchaseBillId == a.PurchaseBillId).Sum(h => h.Amount) + a.Amount
                : history.Where(h => h.PurchaseBillId == a.PurchaseBillId).Sum(h => h.Amount);
            return new PdfReceiptAllocation(b.BillNumber, b.SupplierBillNo, b.BillDate, b.BillTotal, a.Amount - a.TdsAmount, a.TdsAmount,
                Math.Max(0m, b.BillTotal - paidToDate));
        }).ToList();
        var doc = new PdfReceipt(v.PaymentNumber, v.PaidOn, PurchaseWorkflowRules.ModeName(v.Mode), v.Reference, paidFrom,
            await SupplierPartyAsync(v.SupplierId, null, ct), v.Amount, v.TdsAmount, v.AdvanceAdjusted, v.AdvanceAmount, allocations, v.Note, paidBy,
            v.IsReversed, v.ReverseReason);
        return PurchaseDocumentPdf.Receipt(doc, await LetterheadAsync(bills.FirstOrDefault()?.LocationId, ct));
    }
}
