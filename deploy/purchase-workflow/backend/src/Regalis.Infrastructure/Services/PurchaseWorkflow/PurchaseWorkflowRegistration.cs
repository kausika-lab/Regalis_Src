using Microsoft.Extensions.DependencyInjection;
using Regalis.Application.Finance.PurchaseWorkflow;
using Regalis.Infrastructure.Persistence.Interceptors;

namespace Regalis.Infrastructure.Services.PurchaseWorkflow;

public static class PurchaseWorkflowRegistration
{
    /// <summary>Called from AddInfrastructure. The interceptor must ALSO be added to the
    /// dbOptions.AddInterceptors(...) call there (see existing-files.diff).</summary>
    public static IServiceCollection AddPurchaseWorkflow(this IServiceCollection services)
    {
        services.AddScoped<PurchaseWorkflowInterceptor>();
        services.AddScoped<IPurchaseWorkflowService, PurchaseWorkflowService>();
        return services;
    }
}
