using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Finance.Billing;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Domain.Entities.Finance.PurchaseWorkflow;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

public partial class PurchaseWorkflowService
{
    private static readonly Regex KeyPattern = new("^[A-Za-z0-9_:.-]{8,64}$", RegexOptions.Compiled);

    /// <summary>
    /// Records a vendor payment through the existing posting (VendorPaymentService), guarded
    /// against double submission: the screen sends one idempotency key per intended payment. The
    /// key is reserved before posting (unique index), so a second click or a retry gets the
    /// first payment back instead of a second one. The interceptor also refuses an identical
    /// payment within the duplicate window, for callers that send no key.
    /// </summary>
    public async Task<RecordVendorPaymentResultDto> RecordPaymentAsync(RecordVendorPaymentRequest request, CancellationToken ct = default)
    {
        string? key = string.IsNullOrWhiteSpace(request.IdempotencyKey) ? null : request.IdempotencyKey.Trim();
        if (key != null && !KeyPattern.IsMatch(key))
            throw new BusinessRuleException("The payment key is not valid. Close the dialog and open it again.", "IDEMPOTENCY_KEY_INVALID");

        long? reservationId = null;
        string hash = RequestHash(request);
        if (key != null)
        {
            VendorPaymentRequest? existing = await db.Set<VendorPaymentRequest>().AsNoTracking().FirstOrDefaultAsync(r => r.IdempotencyKey == key, ct);
            if (existing != null) return await ReplayAsync(existing, request, hash, ct);
            var reservation = new VendorPaymentRequest
            {
                IdempotencyKey = key,
                SupplierId = request.SupplierId,
                RequestHash = hash,
                UserId = currentUser.UserId,
                CreatedUtc = clock.UtcNow
            };
            db.Set<VendorPaymentRequest>().Add(reservation);
            try
            {
                await db.SaveChangesAsync(ct);
            }
            catch (DbUpdateException)
            {
                db.ChangeTracker.Clear();
                existing = await db.Set<VendorPaymentRequest>().AsNoTracking().FirstOrDefaultAsync(r => r.IdempotencyKey == key, ct);
                if (existing != null) return await ReplayAsync(existing, request, hash, ct);
                throw;
            }
            reservationId = reservation.VendorPaymentRequestId;
            db.ChangeTracker.Clear();
        }

        VendorPaymentResultDto result;
        try
        {
            result = await vendorPayments.CreateAsync(new CreateVendorPaymentRequest(request.SupplierId, request.PaidOn, request.BankAccountId,
                request.FromPettyCash, request.Mode, request.Reference, request.Note, request.Amount, request.AdvanceToAdjust,
                request.Allocations ?? new List<VendorAllocationRequest>()), ct);
        }
        catch
        {
            if (reservationId != null)
            {
                // Nothing was posted: free the key so the same dialog can try again after a fix.
                long rid = reservationId.Value;
                await db.Set<VendorPaymentRequest>().Where(r => r.VendorPaymentRequestId == rid && r.VendorPaymentId == null).ExecuteDeleteAsync(CancellationToken.None);
            }
            throw;
        }
        if (reservationId != null)
        {
            long rid = reservationId.Value;
            long paymentId = result.Payment.VendorPaymentId;
            await db.Set<VendorPaymentRequest>().Where(r => r.VendorPaymentRequestId == rid)
                .ExecuteUpdateAsync(u => u.SetProperty(r => r.VendorPaymentId, paymentId), ct);
        }
        return new RecordVendorPaymentResultDto(result.Payment, result.Message, false);
    }

    /// <summary>Fingerprint of what the payment asks for. The note is left out (it changes nothing that
    /// is paid); everything else - supplier, date, mode, account, reference, amount, advance, bills - is in.</summary>
    private static string RequestHash(RecordVendorPaymentRequest r)
    {
        string allocations = string.Join(";", (r.Allocations ?? new List<VendorAllocationRequest>())
            .Where(a => a.Amount > 0m || a.TdsAmount > 0m).OrderBy(a => a.PurchaseBillId)
            .Select(a => string.Create(CultureInfo.InvariantCulture, $"{a.PurchaseBillId}:{a.Amount:0.00}:{a.TdsAmount:0.00}")));
        string text = string.Create(CultureInfo.InvariantCulture,
            $"{r.SupplierId}|{r.PaidOn:yyyy-MM-dd}|{r.Mode}|{r.BankAccountId}|{r.FromPettyCash}|{r.Reference?.Trim()}|{r.Amount:0.00}|{r.AdvanceToAdjust:0.00}|{allocations}");
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text)));
    }

    private async Task<RecordVendorPaymentResultDto> ReplayAsync(VendorPaymentRequest existing, RecordVendorPaymentRequest request, string hash, CancellationToken ct)
    {
        if (existing.UserId != currentUser.UserId || existing.SupplierId != request.SupplierId || (existing.RequestHash != null && existing.RequestHash != hash))
            throw new ConflictException("This payment key was already used for a different payment (supplier, bills, amount, date, mode or reference differ). Nothing was recorded. Close the dialog and open it again.", "IDEMPOTENCY_KEY_REUSED");
        if (existing.VendorPaymentId == null)
            throw new ConflictException("This payment is still being recorded. Wait a moment, then check Vendor Payments before trying again.", "PAYMENT_IN_PROGRESS");
        VendorPaymentDto payment = await vendorPayments.GetPaymentAsync(existing.VendorPaymentId.Value, ct);
        return new RecordVendorPaymentResultDto(payment, $"{payment.PaymentNumber} was already recorded for this payment. Nothing was recorded twice.", true);
    }

    public async Task<IReadOnlyList<WorkflowEventDto>> GetPaymentHistoryAsync(long vendorPaymentId, CancellationToken ct = default)
    {
        if (!await db.Set<Regalis.Domain.Entities.Finance.Billing.VendorPayment>().AnyAsync(v => v.VendorPaymentId == vendorPaymentId, ct))
            throw new NotFoundException("Vendor payment", vendorPaymentId);
        return await EventsAsync(PurchaseWorkflowEntityType.VendorPayment, vendorPaymentId, ct);
    }
}
