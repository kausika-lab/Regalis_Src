using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Crm.LeadSource;

namespace Regalis.API.Controllers;

/// <summary>crm-lead-source-edit kit (21 Dec 2026): PUT /api/crm/leads/{id}/source.</summary>
[Route("api/crm/leads")]
public class CrmLeadSourceController(ICrmLeadSourceService leadSource) : ApiControllerBase
{
    [HttpPut("{id:long}/source")]
    [HasPermission("CRM.LEAD.EDIT")]
    public async Task<IActionResult> ChangeSource(long id, CrmChangeLeadSourceRequest request, CancellationToken ct)
        => OkEnvelope(await leadSource.ChangeSourceAsync(id, request, ct), "Source changed.");
}
