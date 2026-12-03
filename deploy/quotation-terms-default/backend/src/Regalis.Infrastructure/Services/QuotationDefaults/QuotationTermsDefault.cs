using System;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Caching.Memory;
using Regalis.Domain.Entities.Masters;
using Regalis.Infrastructure.Persistence;

namespace Regalis.Infrastructure.Services.QuotationDefaults;

/// <summary>
/// quotation-terms-default kit (3 Dec 2026): the terms &amp; conditions saved on a quotation
/// become the default (MST_AppSetting "Quotation.TermsAndConditions") that the next new
/// quotation is pre-filled with.
///
/// QuotationService calls <see cref="StageAsync"/> after it has set the quotation's own
/// TermsAndConditions, on create (inside its transaction) and on edit of a draft, before the
/// SaveChanges that stores the quotation, so the quotation and the setting are saved together.
/// The row is written here, not through PUT /api/settings, so a user who may create or edit
/// quotations but has no SETTING.EDIT still moves the default.
///
/// Rules: blank terms never overwrite the default; a value equal to the stored one changes
/// nothing (no row update, ModifiedDate stays); text is stored exactly as the quotation stored
/// it (trimmed by QuotationService). A missing row is created; a soft-deleted row is left alone.
/// Existing quotations are never touched: each quotation keeps its own TermsAndConditions, and
/// the PDF prints that column. ModifiedBy / ModifiedDate and the row-change TRN_AuditLog entry
/// come from the save-changes interceptor, as for the Settings screen.
/// </summary>
public static class QuotationTermsDefault
{
	public const string TermsKey = "Quotation.TermsAndConditions";

	/// <summary>Stages the default change on the context (no SaveChanges here). True when the
	/// default will change.</summary>
	public static async Task<bool> StageAsync(RegalisDbContext db, string? terms, CancellationToken ct)
	{
		if (string.IsNullOrWhiteSpace(terms))
		{
			return false;
		}
		// The unique index on SettingKey covers soft-deleted rows too, so look past the filter.
		AppSetting? row = await db.AppSettings.IgnoreQueryFilters().FirstOrDefaultAsync(s => s.SettingKey == TermsKey, ct);
		if (row == null)
		{
			// Same shape as the seeded Quotation.* settings.
			db.AppSettings.Add(new AppSetting
			{
				SettingKey = TermsKey,
				SettingValue = terms,
				SettingGroup = "Quotation",
				DataType = "string",
				Description = "Default terms printed on a quotation",
				IsEditableByAdmin = true,
				IsSecret = false,
				IsActive = true
			});
			return true;
		}
		if (row.IsDeleted || string.Equals(row.SettingValue, terms, StringComparison.Ordinal))
		{
			return false;
		}
		row.SettingValue = terms;
		return true;
	}

	/// <summary>Drops the SettingService read cache ("appsetting:" + key, as SettingAdminService
	/// does) so the next form-options call returns the new default at once. Call after the save.</summary>
	public static void Evict(IMemoryCache cache)
	{
		cache.Remove("appsetting:" + TermsKey);
	}
}
