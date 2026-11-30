using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using Regalis.API.Authorization;
using Regalis.Application.Administration;
using Regalis.Application.Administration.AdminAddCustomer;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>
/// admin-add-customer kit (30 Nov 2026). Admin -> Customers -> "Add New Customer". Always a customer
/// (CUSTOMER role, wallet); the body carries no user type, role or password. The reads stay on
/// <see cref="CustomersController"/> (same route prefix).
/// </summary>
[Route("api/customers")]
public class AdminAddCustomerController(IAdminCustomerCreateService customers) : ApiControllerBase
{
    [HttpPost]
    [HasPermission("CUSTOMER.CREATE")]
    [ProducesResponseType(typeof(ApiResponse<UserDetailDto>), 201)]
    public async Task<IActionResult> Create(AdminCreateCustomerRequest request, CancellationToken ct)
    {
        UserDetailDto created = await customers.CreateAsync(request, ct);
        return CreatedEnvelope($"/api/customers/{created.UserId}", created,
            "Customer created. No email was sent: they sign in with Forgot password or Google.");
    }
}
