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
/// crm-visitor-email kit (16 Dec 2026). Sets TRN_CrmVisitor.UserId for an account that signs in on a
/// browser the tracker already knows. 22 Dec 2026 (user decision): every active account is recorded,
/// customers and staff alike. An unknown key or an inactive account is ignored (Identified = false),
/// never an error, so the tracker can fire and forget. If another account signs in on the same browser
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
        bool active = await db.Users.AsNoTracking()
            .AnyAsync(u => u.UserId == userId && u.IsActive, ct);
        if (!active)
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
