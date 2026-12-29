using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Crm.LeadSource;

/// <summary>
/// crm-lead-source-edit kit (21 Dec 2026). Admin -> CRM -> one lead -> "Where this lead came from" -> Edit source.
/// Changes the lead's own Source (CrmLead.SourceId) and its free-text Details (CrmLead.SourceDetail).
/// Allowed on open AND closed / converted leads: the source is reporting data, not part of the sale.
/// The website visitor's own source (CrmVisitor) is not touched.
/// </summary>
public class CrmChangeLeadSourceRequest
{
    /// <summary>The new source. Must exist; must be switched on unless it is the lead's current source.</summary>
    public int? SourceId { get; set; }

    /// <summary>Free text, at most 300 characters; empty clears it.</summary>
    public string? SourceDetail { get; set; }
}

public interface ICrmLeadSourceService
{
    /// <summary>Changes the source, writes one "Details edited" activity, returns the lead as GET /api/crm/leads/{id}.</summary>
    Task<CrmLeadDetailDto> ChangeSourceAsync(long leadId, CrmChangeLeadSourceRequest request, CancellationToken ct = default);
}
