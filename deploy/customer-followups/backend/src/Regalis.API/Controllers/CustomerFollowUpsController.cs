using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Crm;
using Regalis.Application.Crm.CustomerFollowUps;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

// customer-followups kit (16 Dec 2026): a customer's own follow-ups, for CRM -> Follow-ups with a customer selected.
// The same permissions as lead follow-ups: CRM.VIEW to see, CRM.LEAD.EDIT to add or mark done.
[StaffOnly]
[Route("api/crm/customer-follow-ups")]
public class CustomerFollowUpsController(ICustomerFollowUpService service) : ApiControllerBase
{
	[HttpGet("customers/{customerId:long}")]
	[HasPermission("CRM.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<CustomerFollowUpsDto>), 200)]
	public async Task<IActionResult> Get(long customerId, CancellationToken ct)
	{
		return OkEnvelope(await service.GetAsync(customerId, ct));
	}

	[HttpPost("customers/{customerId:long}")]
	[HasPermission("CRM.LEAD.EDIT")]
	[ProducesResponseType(typeof(ApiResponse<CustomerFollowUpsDto>), 200)]
	public async Task<IActionResult> Add(long customerId, CrmFollowUpRequest request, CancellationToken ct)
	{
		return OkEnvelope(await service.AddAsync(customerId, request, ct), "Follow-up set.");
	}

	[HttpPost("{id:long}/done")]
	[HasPermission("CRM.LEAD.EDIT")]
	[ProducesResponseType(typeof(ApiResponse<CustomerFollowUpsDto>), 200)]
	public async Task<IActionResult> Done(long id, CrmFollowUpDoneRequest request, CancellationToken ct)
	{
		return OkEnvelope(await service.DoneAsync(id, request, ct), "Follow-up done.");
	}

	[HttpGet("board")]
	[HasPermission("CRM.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<CustomerFollowUpBoardDto>), 200)]
	public async Task<IActionResult> Board([FromQuery] string? scope, CancellationToken ct)
	{
		return OkEnvelope(await service.GetBoardAsync(scope, ct));
	}

	[HttpGet("customers")]
	[HasPermission("CRM.VIEW")]
	[ProducesResponseType(typeof(ApiResponse<CustomerPickDto[]>), 200)]
	public async Task<IActionResult> Search([FromQuery] string? search, CancellationToken ct)
	{
		return OkEnvelope(await service.SearchAsync(search, ct));
	}
}
