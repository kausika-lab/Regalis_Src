using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Crm.VisitorEmail;

/// <summary>
/// crm-visitor-email kit (16 Dec 2026). Admin -> CRM -> Website Visitors shows the visitor's email.
/// When a customer signs in on a browser that the tracker (crm-track.js) has been counting as an
/// anonymous visitor, the tracker sends that browser's visitor key here with the customer's token,
/// and the visitor row is linked to the customer account (TRN_CrmVisitor.UserId).
/// </summary>
public record CrmVisitorIdentifyRequest(string? VisitorKey);

public record CrmVisitorIdentifyResultDto(bool Identified);

public interface ICrmVisitorIdentifyService
{
    /// <summary>Links the visitor with this key to the signed-in user, if the user is an active customer.</summary>
    Task<CrmVisitorIdentifyResultDto> IdentifyAsync(string? visitorKey, long userId, CancellationToken ct = default);
}
