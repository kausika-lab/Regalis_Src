using Microsoft.Extensions.DependencyInjection;
using Regalis.Application.Visitors;
using Regalis.Infrastructure.BackgroundJobs;

namespace Regalis.Infrastructure.Services.Visitors;

/// <summary>Visitor Management services (deploy/visitors). One call from DependencyInjection.AddInfrastructure.</summary>
public static class VisitorRegistration
{
	public static IServiceCollection AddVisitors(this IServiceCollection services)
	{
		services.AddSingleton<VisitorSignal>();
		services.AddSingleton<VisitorGuard>();
		// Guest channels (decision 2): email and WhatsApp click-to-chat. A WhatsApp Business / SMS provider is a new
		// IVisitorMessageChannel registered with the key "whatsapp" or "sms"; it is preferred over the link when present.
		services.AddScoped<IVisitorMessageChannel, VisitorEmailChannel>();
		services.AddScoped<IVisitorMessageChannel, VisitorWhatsAppLinkChannel>();
		services.AddScoped<VisitorEngine>();
		services.AddScoped<IVisitorAdminService, VisitorAdminService>();
		services.AddScoped<IVisitorPublicService, VisitorPublicService>();
		services.AddScoped<IVisitorPortalService, VisitorPortalService>();
		services.AddScoped<VisitorAttendeeFlow>();
		// Who is coming: the BOOKING CONFIRMED hook. Added to the DbContext in DependencyInjection.AddInterceptors.
		services.AddScoped<Regalis.Infrastructure.Persistence.Interceptors.VisitorBookingInterceptor>();
		services.AddScoped<VisitorJobs>();
		services.AddHostedService<VisitorWorker>();
		return services;
	}
}
