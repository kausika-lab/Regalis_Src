using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Visitors;

/// <summary>The reception screen, door 1, the visitor record, the log, the code, settings and the do-not-admit list (17.3).</summary>
public interface IVisitorAdminService
{
	Task<VisitorTodayDto> TodayAsync(CancellationToken ct = default);
	Task<VisitorStreamDto> StreamAsync(long since, CancellationToken ct = default);
	Task<VisitorRowDto> CreateAsync(CreateVisitRequest request, CancellationToken ct = default);
	Task<VisitorLookupDto> LookupAsync(string? mobile, CancellationToken ct = default);
	Task<List<VisitorHostOptionDto>> HostsAsync(string? q, CancellationToken ct = default);
	Task<VisitorHostDetailDto> HostAsync(long memberId, CancellationToken ct = default);
	Task<(VisitorRowDto Row, string Message)> CheckInAsync(long id, CancellationToken ct = default);
	Task<(VisitorRowDto Row, string Message)> CheckOutAsync(long id, CancellationToken ct = default);
	Task<VisitorRowDto> RejectAsync(long id, VisitorReasonRequest request, CancellationToken ct = default);
	Task<VisitorRowDto> UpdateAsync(long id, UpdateVisitRequest request, CancellationToken ct = default);
	Task<string> ResendAsync(long id, CancellationToken ct = default);
	Task<VisitorRecordDto> RecordAsync(long id, CancellationToken ct = default);
	Task<string> OptOutAsync(long id, CancellationToken ct = default);
	Task<string> StripAsync(long id, CancellationToken ct = default);
	Task<VisitorLogDto> LogAsync(VisitorLogRequest request, CancellationToken ct = default);
	Task<VisitorExportFile> ExportAsync(VisitorLogRequest request, CancellationToken ct = default);
	Task<VisitorTokenDto> MintTokenAsync(CancellationToken ct = default);
	Task<VisitorSettingsDto> SettingsAsync(CancellationToken ct = default);
	Task<VisitorSettingsDto> SaveSettingsAsync(SaveVisitorSettingsRequest request, CancellationToken ct = default);
	Task<List<VisitorBlockRowDto>> BlocklistAsync(CancellationToken ct = default);
	Task<VisitorBlockRowDto> AddBlockAsync(AddVisitorBlockRequest request, CancellationToken ct = default);
	Task RemoveBlockAsync(long id, CancellationToken ct = default);
}

/// <summary>The three pages on the visitor's own phone (17.1). No session; rate-limited by address and token.</summary>
public interface IVisitorPublicService
{
	Task<PublicVisitorFormDto> FormAsync(string token, string? ip, CancellationToken ct = default);
	Task<List<PublicHostDto>> HostsAsync(string? token, string? q, string? ip, CancellationToken ct = default);
	Task<PublicRegisterResultDto> RegisterAsync(string token, PublicRegisterRequest request, string? ip, CancellationToken ct = default);
	Task<PublicPassDto> PassAsync(string passToken, string? ip, CancellationToken ct = default);
	Task<PublicInvitationDto> InvitationAsync(string token, string? ip, CancellationToken ct = default);
	Task<string> ConfirmAsync(string token, string? ip, CancellationToken ct = default);
	Task<PublicInvitationDto> CorrectAsync(string token, InvitationCorrectRequest request, string? ip, CancellationToken ct = default);
	Task<string> DeclineAsync(string token, string? ip, CancellationToken ct = default);
}

/// <summary>Customer portal (17.2). Every call is scoped to the signed-in member; nothing takes a member id.</summary>
public interface IVisitorPortalService
{
	Task<PortalVisitorsDto> OverviewAsync(CancellationToken ct = default);
	Task<List<VisitorContactDto>> ContactsAsync(CancellationToken ct = default);
	Task HideContactAsync(long visitorId, CancellationToken ct = default);
	Task<InviteResultDto> InviteAsync(InviteRequest request, CancellationToken ct = default);
	Task<PortalVisitRowDto> UpdateAsync(long id, UpdateInvitationRequest request, CancellationToken ct = default);
	Task CancelAsync(long id, CancellationToken ct = default);
	Task<InviteResultRowDto> ResendAsync(long id, CancellationToken ct = default);
	Task<VisitorExportFile> ExportAsync(CancellationToken ct = default);
	Task<AttendeeListDto> AttendeesAsync(long bookingId, CancellationToken ct = default);
	Task<(AttendeeListDto List, string Message)> SaveAttendeesAsync(long bookingId, SaveAttendeesRequest request, CancellationToken ct = default);
	Task<List<CompanyMemberDto>> CompanyMembersAsync(CancellationToken ct = default);
	Task<List<AttendeeInputDto>> LastAttendeesAsync(long bookingId, CancellationToken ct = default);
	Task<AttendeePromptDto?> AttendeePromptAsync(CancellationToken ct = default);
	Task<AttendeeSetupDto> AttendeeSetupAsync(long? workspaceId, DateTime? startUtc, CancellationToken ct = default);
	Task<AttendeeCheckDto> CheckAttendeesAsync(AttendeeCheckRequest request, CancellationToken ct = default);
}

/// <summary>410 for an expired, wrong or unknown token - one response for all three (17.1).</summary>
public class VisitorLinkGoneException(string message) : Exception(message);

/// <summary>Too many wrong codes from one phone: refused for an hour (5.3).</summary>
public class VisitorTooManyException(string message) : Exception(message);
