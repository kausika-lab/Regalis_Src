using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Regalis.Application.Abstractions;
using Regalis.Application.Auth.WelcomePopup;
using Regalis.Application.Common.Exceptions;
using Regalis.Domain.Enums;
using Regalis.Infrastructure.Persistence;

namespace Regalis.Infrastructure.Services.WelcomePopup;

/// <summary>
/// welcome-popup kit (1 Dec 2026). The Customer Portal's one-time "Welcome to Regalis Workspace!" pop-up.
///
/// MST_User.WelcomeShown (bit, default 0) is deliberately not mapped in the EF model, so no existing
/// insert or update path changes: every new MST_User row gets 0 from the column default, and the rows that
/// existed when the migration ran were set to 1. This service is the only reader and writer.
///
/// Who sees it: a customer whose row has WelcomeShown = 0 and CreatedBy = NULL. Self-registration
/// (POST /api/auth/register) and the first Google sign-in create the row anonymously, so the audit
/// interceptor leaves CreatedBy NULL. Every path where staff create a customer (Admin -> Customers ->
/// Add New Customer, Users -> New user, CRM convert, quotation account, Excel import) runs signed in, so
/// CreatedBy holds the staff user id; such a customer is marked as welcomed on the first read and never
/// sees the pop-up.
///
/// The flag is a UI preference, so the raw UPDATE writes no TRN_AuditLog row and leaves ModifiedDate alone.
/// </summary>
public class WelcomePopupService(RegalisDbContext db, ICurrentUser currentUser) : IWelcomePopupService
{
	private sealed record Row(bool WelcomeShown, long? CreatedBy, byte UserType);

	public async Task<WelcomeStatusDto> GetAsync(CancellationToken ct = default(CancellationToken))
	{
		if (!currentUser.IsAuthenticated || currentUser.UserType != UserType.Customer)
		{
			return new WelcomeStatusDto(Show: false);
		}
		long userId = currentUser.UserId;
		Row row = (await db.Database
			.SqlQuery<Row>($"SELECT WelcomeShown, CreatedBy, UserType FROM dbo.MST_User WHERE UserId = {userId} AND IsDeleted = 0")
			.ToListAsync(ct)).FirstOrDefault();
		if (row == null || row.WelcomeShown || row.UserType != (byte)UserType.Customer)
		{
			return new WelcomeStatusDto(Show: false);
		}
		if (row.CreatedBy.HasValue && row.CreatedBy.Value != userId)
		{
			// Created by a member of staff, not self-registered: settle it so it is never asked again.
			await SetSeenAsync(userId, ct);
			return new WelcomeStatusDto(Show: false);
		}
		return new WelcomeStatusDto(Show: true);
	}

	public async Task<WelcomeStatusDto> MarkSeenAsync(CancellationToken ct = default(CancellationToken))
	{
		if (!currentUser.IsAuthenticated || currentUser.UserType != UserType.Customer)
		{
			throw new ForbiddenException("The welcome message is for customer accounts only.");
		}
		await SetSeenAsync(currentUser.UserId, ct);
		return new WelcomeStatusDto(Show: false);
	}

	private Task<int> SetSeenAsync(long userId, CancellationToken ct) =>
		db.Database.ExecuteSqlInterpolatedAsync(
			$"UPDATE dbo.MST_User SET WelcomeShown = 1 WHERE UserId = {userId} AND WelcomeShown = 0", ct);
}
