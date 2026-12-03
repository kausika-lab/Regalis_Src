using System;
using System.Collections.Generic;
using System.Linq;
using QuestPDF;
using QuestPDF.Fluent;
using QuestPDF.Helpers;
using QuestPDF.Infrastructure;
using Regalis.Shared;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

/// <summary>Letterhead shared by every purchase document (Company.* settings, the location as
/// fallback), the same as PurchaseOrderService.GetPdfAsync builds for the PO.</summary>
public record PurchaseLetterhead(string CompanyName, string? Address, string? Gstin, string? Phone, string? Email, byte[]? Logo);

public record PdfParty(string Name, string? Address, string? Gstin, string? Pan, string? Contact);

public record PdfBillLine(int Number, string Description, string? HsnSac, decimal Quantity, decimal Rate, decimal Taxable, decimal GstRate, decimal Gst);

public record PdfBill(string BillNumber, string SupplierBillNo, DateOnly BillDate, DateOnly DueDate, string? PoNumber, string Status, string PaymentStatus,
    bool IsOverdue, string? LocationName, string? PlaceOfSupply, bool IsInterState, PdfParty Supplier, IReadOnlyList<PdfBillLine> Lines,
    decimal Taxable, decimal Cgst, decimal Sgst, decimal Igst, decimal Total, string? TdsLabel, decimal Tds, decimal Paid, decimal Balance,
    IReadOnlyList<PdfPaymentLine> Payments, string? Notes, string? ApprovedBy, DateTime? ApprovedUtc);

public record PdfPaymentLine(string Number, DateOnly PaidOn, string Mode, string? Reference, decimal Amount, decimal Tds, bool Reversed);

public record PdfReceiptAllocation(string BillNumber, string SupplierBillNo, DateOnly BillDate, decimal BillTotal, decimal Applied, decimal Tds, decimal BalanceAfter);

public record PdfReceipt(string PaymentNumber, DateOnly PaidOn, string Mode, string? Reference, string? PaidFrom, PdfParty Supplier, decimal Amount,
    decimal Tds, decimal AdvanceAdjusted, decimal AdvanceAmount, IReadOnlyList<PdfReceiptAllocation> Allocations, string? Note, string? PaidBy,
    bool Reversed, string? ReverseReason);

/// <summary>
/// The purchase bill and the payment receipt (advice) as PDFs: A4, the same letterhead,
/// palette and table style as PurchaseOrderPdfGenerator / InvoicePdfGenerator.
/// </summary>
public static class PurchaseDocumentPdf
{
    private const string Gold = "#CC9A3D";
    private const string GoldDeep = "#B8842B";
    private const string Black = "#0B0B0D";
    private const string Ink = "#241F19";
    private const string Muted = "#8C8272";
    private const string Border = "#EEE4D2";
    private const string Tint = "#FBF6EC";

    static PurchaseDocumentPdf()
    {
        Settings.License = LicenseType.Community;
    }

    private static string Rs(decimal v) => $"Rs {v:N2}";

    private static void Header(IContainer container, PurchaseLetterhead head, string title, string number, IEnumerable<string> lines, string? stamp, string stampColour)
    {
        container.Column(col =>
        {
            col.Item().Row(row =>
            {
                row.RelativeItem().Row(brand =>
                {
                    if (head.Logo is { Length: > 0 })
                        brand.ConstantItem(46).Height(46).Image(head.Logo).FitArea();
                    else
                        brand.ConstantItem(40).Height(40).Background(Black).AlignCenter().AlignMiddle().Text("R").Bold().FontSize(22).FontColor(Gold);
                    brand.ConstantItem(10);
                    brand.RelativeItem().Column(company =>
                    {
                        company.Item().Text(head.CompanyName).Bold().FontSize(16).FontColor(Black);
                        if (!string.IsNullOrWhiteSpace(head.Address)) company.Item().Text(head.Address).FontColor(Muted);
                        if (!string.IsNullOrWhiteSpace(head.Gstin)) company.Item().Text("GSTIN: " + head.Gstin).FontColor(Muted);
                        string contact = string.Join(" · ", new[] { head.Phone, head.Email }.Where(p => !string.IsNullOrWhiteSpace(p)));
                        if (contact.Length > 0) company.Item().Text(contact).FontColor(Muted);
                    });
                });
                row.ConstantItem(210).Column(meta =>
                {
                    meta.Item().AlignRight().Text(title).Bold().FontSize(16).FontColor(Gold).LetterSpacing(0.06f);
                    meta.Item().AlignRight().Text(number).Bold().FontSize(11);
                    foreach (string l in lines) meta.Item().AlignRight().Text(l).FontColor(Muted);
                    if (!string.IsNullOrWhiteSpace(stamp)) meta.Item().PaddingTop(2).AlignRight().Text(stamp).Bold().FontSize(8.5f).FontColor(stampColour);
                });
            });
            col.Item().PaddingTop(8).LineHorizontal(1.5f).LineColor(Gold);
        });
    }

    private static void PartyBox(IContainer container, string caption, PdfParty p)
    {
        container.Border(1).BorderColor(Border).Padding(9).Column(c =>
        {
            Caption(c, caption);
            c.Item().Text(p.Name).Bold();
            if (!string.IsNullOrWhiteSpace(p.Address)) c.Item().Text(p.Address).FontColor(Muted);
            if (!string.IsNullOrWhiteSpace(p.Gstin)) c.Item().Text("GSTIN: " + p.Gstin);
            if (!string.IsNullOrWhiteSpace(p.Pan)) c.Item().Text("PAN: " + p.Pan);
            if (!string.IsNullOrWhiteSpace(p.Contact)) c.Item().Text(p.Contact).FontColor(Muted);
        });
    }

    private static void Caption(ColumnDescriptor column, string text) =>
        column.Item().PaddingBottom(4).Text(text).Bold().FontSize(8.5f).FontColor(GoldDeep);

    private static void DetailRow(ColumnDescriptor details, string label, string value) =>
        details.Item().Row(row =>
        {
            row.ConstantItem(78).Text(label).FontSize(8.5f).FontColor(Muted);
            row.RelativeItem().Text(value).FontSize(9);
        });

    private static IContainer HeaderCell(IContainer c) =>
        c.Background(Black).PaddingVertical(6).PaddingHorizontal(6).DefaultTextStyle(s => s.FontColor(Gold).Bold().FontSize(9));

    private static IContainer BodyCell(IContainer c) => c.BorderBottom(1).BorderColor(Border).PaddingVertical(6).PaddingHorizontal(6);

    private static void TotalRow(ColumnDescriptor totals, string label, decimal amount, bool strong = false) =>
        totals.Item().Row(row =>
        {
            var l = row.RelativeItem().Text(label).FontColor(strong ? Ink : Muted);
            var r = row.ConstantItem(130).AlignRight().Text(Rs(amount));
            if (strong) { l.Bold(); r.Bold(); }
        });

    private static void BlackTotal(ColumnDescriptor totals, string label, decimal amount) =>
        totals.Item().PaddingTop(4).Background(Black).Padding(8).Row(row =>
        {
            row.RelativeItem().Text(label).Bold().FontColor(Colors.White).FontSize(11);
            row.ConstantItem(130).AlignRight().Text(Rs(amount)).Bold().FontColor(Gold).FontSize(11);
        });

    private static void Signature(ColumnDescriptor column, string companyName, string? leftCaption, string? leftText)
    {
        column.Item().PaddingTop(10).Row(close =>
        {
            close.RelativeItem().Column(left =>
            {
                if (!string.IsNullOrWhiteSpace(leftCaption) && !string.IsNullOrWhiteSpace(leftText))
                {
                    left.Item().Text(leftCaption).Bold().FontSize(8.5f).FontColor(GoldDeep);
                    left.Item().Text(leftText).FontSize(9);
                }
            });
            close.ConstantItem(200).AlignRight().Column(sign =>
            {
                sign.Item().PaddingTop(26).BorderTop(1).BorderColor(Border).PaddingTop(4).AlignRight().Text("For " + companyName).FontSize(8.5f);
                sign.Item().AlignRight().Text("Authorised signatory").FontSize(8).FontColor(Muted);
            });
        });
    }

    public static byte[] Bill(PdfBill bill, PurchaseLetterhead head)
    {
        return Document.Create(container => container.Page(page =>
        {
            page.Size(PageSizes.A4);
            page.Margin(36);
            page.DefaultTextStyle(s => s.FontSize(9.5f).FontColor(Ink));
            var meta = new List<string> { $"Bill date: {bill.BillDate:dd MMM yyyy}", $"Due: {bill.DueDate:dd MMM yyyy}" };
            if (bill.PoNumber != null) meta.Add("Against PO " + bill.PoNumber);
            string stamp = bill.Status.ToUpperInvariant() + " · " + bill.PaymentStatus.ToUpperInvariant() + (bill.IsOverdue ? " · OVERDUE" : "");
            string colour = bill.Status == "Cancelled" ? Colors.Red.Darken2 : bill.PaymentStatus == "Fully paid" ? Colors.Green.Darken2 : bill.IsOverdue ? Colors.Red.Darken2 : GoldDeep;
            page.Header().Element(c => Header(c, head, "PURCHASE BILL", bill.BillNumber, meta, stamp, colour));
            page.Content().PaddingVertical(12).Column(column =>
            {
                column.Spacing(12);
                column.Item().Row(boxes =>
                {
                    boxes.Spacing(10);
                    boxes.RelativeItem().Element(c => PartyBox(c, "Supplier", bill.Supplier));
                    boxes.RelativeItem().Element(c => PartyBox(c, "Billed to", new PdfParty(head.CompanyName, head.Address, head.Gstin, null,
                        string.IsNullOrWhiteSpace(bill.LocationName) ? null : "Location: " + bill.LocationName)));
                    boxes.ConstantItem(170).Border(1).BorderColor(Border).Padding(9).Column(d =>
                    {
                        Caption(d, "Details");
                        DetailRow(d, "Supplier bill", bill.SupplierBillNo);
                        DetailRow(d, "PO", bill.PoNumber ?? "—");
                        DetailRow(d, "Place of supply", bill.PlaceOfSupply ?? "—");
                        DetailRow(d, "Tax", bill.IsInterState ? "IGST (inter-state)" : "CGST + SGST");
                    });
                });
                column.Item().Table(table =>
                {
                    table.ColumnsDefinition(c =>
                    {
                        c.ConstantColumn(22);
                        c.RelativeColumn(3.4f);
                        c.RelativeColumn(0.9f);
                        c.RelativeColumn(0.8f);
                        c.RelativeColumn(1.1f);
                        c.RelativeColumn(0.7f);
                        c.RelativeColumn(1.1f);
                        c.RelativeColumn(1.3f);
                    });
                    table.Header(h =>
                    {
                        h.Cell().Element(HeaderCell).Text("#");
                        h.Cell().Element(HeaderCell).Text("Description");
                        h.Cell().Element(HeaderCell).Text("HSN/SAC");
                        h.Cell().Element(HeaderCell).AlignRight().Text("Qty");
                        h.Cell().Element(HeaderCell).AlignRight().Text("Rate");
                        h.Cell().Element(HeaderCell).AlignRight().Text("GST");
                        h.Cell().Element(HeaderCell).AlignRight().Text("GST amt");
                        h.Cell().Element(HeaderCell).AlignRight().Text("Taxable");
                    });
                    foreach (PdfBillLine l in bill.Lines)
                    {
                        table.Cell().Element(BodyCell).Text(l.Number.ToString());
                        table.Cell().Element(BodyCell).Text(l.Description).SemiBold();
                        table.Cell().Element(BodyCell).Text(l.HsnSac ?? "—");
                        table.Cell().Element(BodyCell).AlignRight().Text($"{l.Quantity:0.###}");
                        table.Cell().Element(BodyCell).AlignRight().Text($"{l.Rate:N2}");
                        table.Cell().Element(BodyCell).AlignRight().Text($"{l.GstRate:0.##}%");
                        table.Cell().Element(BodyCell).AlignRight().Text($"{l.Gst:N2}");
                        table.Cell().Element(BodyCell).AlignRight().Text($"{l.Taxable:N2}").SemiBold();
                    }
                });
                column.Item().Row(footer =>
                {
                    footer.Spacing(16);
                    footer.RelativeItem().Column(words =>
                    {
                        words.Item().Text("Bill total in words").Bold().FontSize(8.5f).FontColor(GoldDeep);
                        words.Item().Text(IndianMoney.ToWords(bill.Total)).FontSize(9);
                        if (bill.Payments.Count > 0)
                        {
                            words.Item().PaddingTop(8).Text("Payments").Bold().FontSize(8.5f).FontColor(GoldDeep);
                            foreach (PdfPaymentLine p in bill.Payments)
                            {
                                words.Item().Text($"{p.Number} · {p.PaidOn:dd MMM yyyy} · {p.Mode}{(p.Reference != null ? " " + p.Reference : "")} · {Rs(p.Amount)}"
                                                  + (p.Tds > 0m ? $" + TDS {Rs(p.Tds)}" : "") + (p.Reversed ? " · REVERSED" : "")).FontSize(8.5f)
                                    .FontColor(p.Reversed ? Muted : Ink);
                            }
                        }
                    });
                    footer.ConstantItem(250).Column(totals =>
                    {
                        totals.Spacing(2);
                        TotalRow(totals, "Taxable value", bill.Taxable);
                        if (bill.IsInterState) TotalRow(totals, "IGST", bill.Igst);
                        else
                        {
                            TotalRow(totals, "CGST", bill.Cgst);
                            TotalRow(totals, "SGST", bill.Sgst);
                        }
                        BlackTotal(totals, "BILL TOTAL", bill.Total);
                        if (bill.Tds > 0m) TotalRow(totals, bill.TdsLabel ?? "TDS", -bill.Tds);
                        TotalRow(totals, "Paid so far", bill.Paid);
                        TotalRow(totals, "Outstanding", bill.Balance, true);
                    });
                });
                if (!string.IsNullOrWhiteSpace(bill.Notes))
                {
                    column.Item().Background(Tint).Padding(8).Column(n =>
                    {
                        n.Item().Text("Notes").Bold().FontSize(8.5f).FontColor(GoldDeep);
                        n.Item().Text(bill.Notes).FontSize(9);
                    });
                }
                Signature(column, head.CompanyName, bill.ApprovedBy != null && bill.ApprovedUtc != null ? "Approved by" : null,
                    bill.ApprovedBy != null && bill.ApprovedUtc != null ? $"{bill.ApprovedBy} · {IstClock.ToIst(bill.ApprovedUtc.Value):dd MMM yyyy}" : null);
            });
            page.Footer().AlignCenter().Text(t =>
            {
                t.DefaultTextStyle(s => s.FontSize(8).FontColor(Muted));
                t.Span($"{bill.BillNumber} · supplier bill {bill.SupplierBillNo} · Page ");
                t.CurrentPageNumber();
                t.Span(" of ");
                t.TotalPages();
                t.Span(" · Internal record of the supplier's invoice; the supplier's own invoice is the tax document.");
            });
        })).GeneratePdf();
    }

    public static byte[] Receipt(PdfReceipt r, PurchaseLetterhead head)
    {
        return Document.Create(container => container.Page(page =>
        {
            page.Size(PageSizes.A4);
            page.Margin(36);
            page.DefaultTextStyle(s => s.FontSize(9.5f).FontColor(Ink));
            var meta = new List<string> { $"Paid on: {r.PaidOn:dd MMM yyyy}", $"{r.Mode}{(r.Reference != null ? " · " + r.Reference : "")}" };
            page.Header().Element(c => Header(c, head, "PAYMENT RECEIPT", r.PaymentNumber, meta,
                r.Reversed ? "REVERSED" : "PAID", r.Reversed ? Colors.Red.Darken2 : Colors.Green.Darken2));
            page.Content().PaddingVertical(12).Column(column =>
            {
                column.Spacing(12);
                column.Item().Row(boxes =>
                {
                    boxes.Spacing(10);
                    boxes.RelativeItem().Element(c => PartyBox(c, "Paid to", r.Supplier));
                    boxes.RelativeItem().Element(c => PartyBox(c, "Paid by", new PdfParty(head.CompanyName, head.Address, head.Gstin, null, null)));
                    boxes.ConstantItem(170).Border(1).BorderColor(Border).Padding(9).Column(d =>
                    {
                        Caption(d, "Payment");
                        DetailRow(d, "Mode", r.Mode);
                        DetailRow(d, "Reference", r.Reference ?? "—");
                        DetailRow(d, "Paid from", r.PaidFrom ?? "—");
                        DetailRow(d, "Recorded by", r.PaidBy ?? "—");
                    });
                });
                if (r.Allocations.Count > 0)
                {
                    column.Item().Table(table =>
                    {
                        table.ColumnsDefinition(c =>
                        {
                            c.RelativeColumn(1.6f);
                            c.RelativeColumn(1.4f);
                            c.RelativeColumn(1f);
                            c.RelativeColumn(1.2f);
                            c.RelativeColumn(1.2f);
                            c.RelativeColumn(0.9f);
                            c.RelativeColumn(1.3f);
                        });
                        table.Header(h =>
                        {
                            h.Cell().Element(HeaderCell).Text("Bill");
                            h.Cell().Element(HeaderCell).Text("Supplier bill");
                            h.Cell().Element(HeaderCell).Text("Bill date");
                            h.Cell().Element(HeaderCell).AlignRight().Text("Bill total");
                            h.Cell().Element(HeaderCell).AlignRight().Text("Paid now");
                            h.Cell().Element(HeaderCell).AlignRight().Text("TDS");
                            h.Cell().Element(HeaderCell).AlignRight().Text("Balance after");
                        });
                        foreach (PdfReceiptAllocation a in r.Allocations)
                        {
                            table.Cell().Element(BodyCell).Text(a.BillNumber).SemiBold();
                            table.Cell().Element(BodyCell).Text(a.SupplierBillNo);
                            table.Cell().Element(BodyCell).Text($"{a.BillDate:dd MMM yyyy}");
                            table.Cell().Element(BodyCell).AlignRight().Text($"{a.BillTotal:N2}");
                            table.Cell().Element(BodyCell).AlignRight().Text($"{a.Applied:N2}");
                            table.Cell().Element(BodyCell).AlignRight().Text($"{a.Tds:N2}");
                            table.Cell().Element(BodyCell).AlignRight().Text($"{a.BalanceAfter:N2}").SemiBold();
                        }
                    });
                }
                else
                {
                    column.Item().Background(Tint).Padding(8).Text("Advance payment: not yet adjusted against a bill.").FontSize(9);
                }
                column.Item().Row(footer =>
                {
                    footer.Spacing(16);
                    footer.RelativeItem().Column(words =>
                    {
                        words.Item().Text("Amount paid in words").Bold().FontSize(8.5f).FontColor(GoldDeep);
                        words.Item().Text(IndianMoney.ToWords(r.Amount)).FontSize(9);
                        if (r.Reversed)
                        {
                            words.Item().PaddingTop(6).Text("This payment was reversed" + (string.IsNullOrWhiteSpace(r.ReverseReason) ? "." : ": " + r.ReverseReason))
                                .FontSize(9).FontColor(Colors.Red.Darken2);
                        }
                    });
                    footer.ConstantItem(250).Column(totals =>
                    {
                        totals.Spacing(2);
                        if (r.Tds > 0m) TotalRow(totals, "TDS deducted", r.Tds);
                        if (r.AdvanceAdjusted > 0m) TotalRow(totals, "Advance adjusted", r.AdvanceAdjusted);
                        if (r.AdvanceAmount > 0m) TotalRow(totals, "Paid as advance", r.AdvanceAmount);
                        BlackTotal(totals, "AMOUNT PAID", r.Amount);
                    });
                });
                if (!string.IsNullOrWhiteSpace(r.Note))
                {
                    column.Item().Background(Tint).Padding(8).Column(n =>
                    {
                        n.Item().Text("Remarks").Bold().FontSize(8.5f).FontColor(GoldDeep);
                        n.Item().Text(r.Note).FontSize(9);
                    });
                }
                Signature(column, head.CompanyName, null, null);
            });
            page.Footer().AlignCenter().Text(t =>
            {
                t.DefaultTextStyle(s => s.FontSize(8).FontColor(Muted));
                t.Span($"{r.PaymentNumber} · Page ");
                t.CurrentPageNumber();
                t.Span(" of ");
                t.TotalPages();
                t.Span(" · Computer-generated payment advice.");
            });
        })).GeneratePdf();
    }
}
