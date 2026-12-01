using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Auth.WelcomePopup;

/// <summary>welcome-popup kit (1 Dec 2026): whether the Customer Portal shows the
/// "Welcome to Regalis Workspace!" pop-up to the signed-in user.</summary>
/// <param name="Show">True only for a customer who registered themselves (Register page or first
/// Google sign-in) and has not yet closed the pop-up.</param>
public record WelcomeStatusDto(bool Show);

/// <summary>welcome-popup kit. Backed by MST_User.WelcomeShown (migration
/// 20261201130000_UserWelcomeShown), which the EF model does not map; the service reads and writes it
/// with SQL. Always the caller's own row (ICurrentUser); there is no id parameter.</summary>
public interface IWelcomePopupService
{
	/// <summary>The caller's pop-up status. Staff always get Show = false. A customer created by an
	/// administrator (CreatedBy set) is marked as welcomed here and gets Show = false.</summary>
	Task<WelcomeStatusDto> GetAsync(CancellationToken ct = default(CancellationToken));

	/// <summary>Marks the caller as welcomed (WelcomeShown = 1). Idempotent. Customers only (403 for staff).</summary>
	Task<WelcomeStatusDto> MarkSeenAsync(CancellationToken ct = default(CancellationToken));
}
