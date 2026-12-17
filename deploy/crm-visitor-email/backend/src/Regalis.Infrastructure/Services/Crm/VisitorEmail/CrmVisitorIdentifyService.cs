using System;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Crm.VisitorEmail;
using Regalis.Domain.Entities.Crm;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;

namespace Regalis.Infrastructure.Services.Crm.VisitorEmail;

/// <summary>
/// crm-visitor-email kit (16 Dec 2026). Sets TRN_CrmVisitor.UserId for a customer who signs in on a
/// browser the tracker already knows. Staff accounts are never recorded (an admin signing in on a test
/// browser is not a website visitor). An unknown key or a non-customer is ignored (Identified = false),
/// never an error, so the tracker can fire and forget. If another customer signs in on the same browser
/// later, the row follows the latest one.
/// </summary>
public sealed class CrmVisitorIdentifyService(RegalisDbContext db) : ICrmVisitorIdentifyService
{
    public async Task<CrmVisitorIdentifyResultDto> IdentifyAsync(string? visitorKey, long userId, CancellationToken ct = default)
    {
        string? key = visitorKey?.Trim();
        if (string.IsNullOrEmpty(key) || key.Length > 64 || userId <= 0)
        {
            return new CrmVisitorIdentifyResultDto(false);
        }
        bool customer = await db.Users.AsNoTracking()
            .AnyAsync(u => u.UserId == userId && u.UserType == UserType.Customer && u.IsActive, ct);
        if (!customer)
        {
            return new CrmVisitorIdentifyResultDto(false);
        }
        CrmVisitor? visitor = await db.Set<CrmVisitor>().FirstOrDefaultAsync(v => v.VisitorKey == key, ct);
        if (visitor == null)
        {
            return new CrmVisitorIdentifyResultDto(false);
        }
        if (visitor.UserId != userId)
        {
            visitor.UserId = userId;
            visitor.IdentifiedUtc = DateTime.UtcNow;
            await db.SaveChangesAsync(ct);
        }
        return new CrmVisitorIdentifyResultDto(true);
    }
}
