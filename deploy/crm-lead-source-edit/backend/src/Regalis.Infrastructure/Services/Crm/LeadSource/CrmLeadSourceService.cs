using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Crm;
using Regalis.Application.Crm.LeadSource;
using Regalis.Domain.Entities.Crm;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;

namespace Regalis.Infrastructure.Services.Crm.LeadSource;

/// <summary>
/// crm-lead-source-edit kit (21 Dec 2026). Changes a lead's Source and Source details.
///
/// Rules:
///  - staff only, CRM.LEAD.EDIT (on the controller); a lead held by someone else is "not found" unless the user has
///    CRM.LEAD.VIEWALL (the same visibility rule as every other lead action in CrmService);
///  - open, closed and converted leads alike (no "reopen it first");
///  - the source must exist; it must be switched on, except when it is the lead's current source (so the details
///    of a lead whose source was later switched off can still be corrected);
///  - nothing else on the lead changes (walk-in time, shown-by, referred-by, response target, owner, status stay);
///  - one activity of kind Edited ("Details edited") says what changed, from what to what;
///  - nothing changed = 400, nothing written.
/// </summary>
public sealed class CrmLeadSourceService(RegalisDbContext db, CrmEngine engine, ICurrentUser currentUser, ICrmService crm) : ICrmLeadSourceService
{
    public const int DetailMax = 300;

    public async Task<CrmLeadDetailDto> ChangeSourceAsync(long leadId, CrmChangeLeadSourceRequest r, CancellationToken ct = default)
    {
        if (currentUser.UserType == UserType.Customer) throw new ForbiddenException();

        CrmLead lead = await db.Set<CrmLead>().FirstOrDefaultAsync(l => l.LeadId == leadId, ct) ?? throw new NotFoundException("Lead", leadId);
        if (!currentUser.HasPermission("CRM.LEAD.VIEWALL") && lead.OwnerUserId.HasValue && lead.OwnerUserId != currentUser.UserId)
            throw new NotFoundException("Lead", leadId);

        if (r.SourceId is not > 0) throw new BusinessRuleException("Choose how they reached us.");
        int newId = r.SourceId.Value;
        CrmSource? newSource = await db.Set<CrmSource>().AsNoTracking().FirstOrDefaultAsync(s => s.SourceId == newId, ct);
        if (newSource == null || (!newSource.IsActive && newId != lead.SourceId))
            throw new BusinessRuleException("Choose how they reached us.");

        string? detail = string.IsNullOrWhiteSpace(r.SourceDetail) ? null : r.SourceDetail.Trim();
        if (detail != null && detail.Length > DetailMax)
            throw new BusinessRuleException($"Keep the details to {DetailMax} characters.");

        bool sourceChanged = newId != lead.SourceId;
        bool detailChanged = !string.Equals(detail, lead.SourceDetail, System.StringComparison.Ordinal);
        if (!sourceChanged && !detailChanged)
            throw new BusinessRuleException("Nothing changed. Pick another source or change the details.");

        var parts = new System.Collections.Generic.List<string>();
        if (sourceChanged)
        {
            int oldId = lead.SourceId;
            string oldName = await db.Set<CrmSource>().AsNoTracking().Where(s => s.SourceId == oldId).Select(s => s.Name).FirstOrDefaultAsync(ct) ?? "?";
            parts.Add($"Source changed from \"{oldName}\" to \"{newSource.Name}\".");
        }
        if (detailChanged)
        {
            parts.Add(lead.SourceDetail == null ? $"Source details added: \"{detail}\"."
                : detail == null ? $"Source details removed (were \"{lead.SourceDetail}\")."
                : $"Source details changed from \"{lead.SourceDetail}\" to \"{detail}\".");
        }

        lead.SourceId = newId;
        lead.SourceDetail = detail;
        engine.Log(lead.LeadId, CrmActivityKind.Edited, string.Join(" ", parts), currentUser.UserId);
        await db.SaveChangesAsync(ct);
        return await crm.GetLeadAsync(leadId, ct);
    }
}
