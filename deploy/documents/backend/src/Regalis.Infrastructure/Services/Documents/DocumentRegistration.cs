using Microsoft.Extensions.DependencyInjection;
using Regalis.Application.Documents;

namespace Regalis.Infrastructure.Services.Documents;

/// <summary>Documents module services (deploy/documents). One call from DependencyInjection.AddInfrastructure.</summary>
public static class DocumentRegistration
{
	public static IServiceCollection AddDocuments(this IServiceCollection services)
	{
		services.AddScoped<DocumentEngine>();
		services.AddScoped<DocumentWriter>();
		services.AddScoped<DocumentPdf>();
		services.AddScoped<IDocumentPortalService, DocumentPortalService>();
		services.AddScoped<IDocumentAdminService, DocumentAdminService>();
		services.AddScoped<ICompanyDocumentService, CompanyDocumentService>();
		services.AddScoped<IDocumentFileService, DocumentFileService>();
		services.AddScoped<DocumentJobs>();
		services.AddHostedService<DocumentWorker>();
		return services;
	}
}
