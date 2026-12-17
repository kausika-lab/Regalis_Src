using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Regalis.Application.Abstractions;
using Regalis.Application.Crm.VisitorEmail;

namespace Regalis.API.Controllers;

/// <summary>
/// crm-visitor-email kit (16 Dec 2026). POST /api/public/visits/identify, called by crm-track.js once per
/// browser session after a sign-in. Needs a valid token (any signed-in user; only customers are recorded).
/// </summary>
[Route("api/public/visits")]
[Authorize]
public class CrmVisitorIdentifyController(ICrmVisitorIdentifyService identify, ICurrentUser me) : ApiControllerBase
{
    [HttpPost("identify")]
    public async Task<IActionResult> Identify([FromBody] CrmVisitorIdentifyRequest request, CancellationToken ct)
    {
        if (!me.IsAuthenticated)
        {
            return Unauthorized();
        }
        return OkEnvelope(await identify.IdentifyAsync(request?.VisitorKey, me.UserId, ct));
    }
}
