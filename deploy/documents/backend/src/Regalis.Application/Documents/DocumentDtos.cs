using System;
using System.Collections.Generic;
using System.IO;

namespace Regalis.Application.Documents;

// Documents module (deploy/documents). Shapes of the API (document section 17). Dates are UTC; the SPA shows IST.

/// <summary>An uploaded file handed from the controller to the service (the application layer never sees IFormFile).
/// Preview is an optional JPEG the browser made itself (an iPhone HEIC photo that Safari can draw).</summary>
public record DocFileUpload(string FileName, string? ContentType, long Length, Stream Content, Stream? Preview = null, long PreviewLength = 0);

public record DocMembershipDto(byte Type, string TypeLabel, string Label, DateTime SinceUtc);

/// <summary>One line of "what we need from you", resolved against the customer's rows (16.4).</summary>
public record DocLineDto(
	string Key,
	long? DocumentId,
	int? RequiredItemId,
	string Name,
	string? HelpText,
	string? AppliesWhen,
	bool IsSensitive,
	bool IssuedByUs,
	bool IsDeclaration,
	byte State,
	string StateLabel,
	bool Done,
	bool Counted,
	bool AddedLater,
	bool OffList,
	string? RejectionReason,
	string? NotApplicableReason,
	DateTime? AcceptedUtc,
	string? AcceptedByName,
	DateTime? CheckedUtc,
	string? CheckedByName,
	DateTime? UploadedUtc,
	string? FileName,
	string? ContentType,
	int? PageCount,
	long? SizeBytes,
	int FileCount,
	bool UploadedByStaff,
	long? CurrentVersionId,
	long? AcceptedVersionId,
	string? DeclarationText,
	string? AcceptedDeclaration,
	long? SentDocumentId,
	DateTime? SentUtc,
	bool CanOpen);

/// <summary>One row of "what we have sent you" / "everything we have given them".</summary>
public record DocSentDto(
	string Key,
	long? DocumentId,
	int? RequiredItemId,
	string Name,
	byte? Kind,
	string? PurposeText,
	byte State,
	string StateLabel,
	bool IsHeldLine,
	string? CustomerNote,
	DateTime? SentUtc,
	string? SentByName,
	DateTime? FirstOpenedUtc,
	string? FileName,
	int? PageCount,
	bool ExpectsReturn,
	bool AwaitingSignature,
	bool FromOwnDocuments,
	DateTime? ReleasedEarlyUtc,
	string? ReleasedEarlyReason,
	string? ReleasedEarlyByName,
	bool CanOpen);

public record PortalDocumentsDto(
	string CustomerName,
	string? CompanyName,
	List<DocMembershipDto> Memberships,
	bool HasList,
	bool IsVirtualOffice,
	bool HoldActive,
	int HoldOutstanding,
	int DoneCount,
	int TotalCount,
	bool Complete,
	List<string> OutstandingNames,
	int Outstanding,
	bool RemindersOff,
	List<DocLineDto> Needed,
	List<DocSentDto> Sent);

public record DocVersionDto(long VersionId, string FileName, string ContentType, long SizeBytes, int? PageCount, bool HasThumb, DateTime UploadedUtc,
	bool UploadedByStaff, string? UploadedByName, bool IsCurrent, bool IsAccepted, bool Destroyed, string ScanLabel);

public record DocDetailDto(DocLineDto? Line, DocSentDto? Sent, List<DocVersionDto> Versions);

public record DocLinkDto(string Url, DateTime ExpiresUtc);

public record DocDeclarationRequest(string? Text);

public record DocRemindersRequest(bool Off);

public record DocReasonRequest(string? Reason);

// ---- admin ------------------------------------------------------------------------------------

public record DocCustomerRowDto(
	long CustomerId,
	string Name,
	string? AccountHolder,
	string? Mobile,
	List<DocMembershipDto> Memberships,
	int GivenDone,
	int GivenTotal,
	int ToCheck,
	int SentBack,
	int NotSent,
	int WeGave,
	int WeTotal,
	bool HoldActive,
	DateTime? LastActivityUtc,
	string? LastActivityBy,
	int Group,
	bool IsVirtualOffice,
	bool IsCabin,
	DateTime? RemindedUtc,
	DateTime? OldestUploadUtc);

public record DocListFiguresDto(int WaitingOnUs, int WaitingOnUsOld, int WaitingOnCustomer, int Complete, int Customers, int VoOnHold);

public record DocCustomerListDto(DocListFiguresDto Figures, List<DocCustomerRowDto> Rows);

public record DocEventDto(long EventId, string Kind, string Text, string? By, bool ByCustomer, DateTime EventUtc);

public record DocAdminCustomerDto(
	long CustomerId,
	string Name,
	string? CompanyName,
	string? AccountHolder,
	string? Email,
	string? Mobile,
	List<DocMembershipDto> Memberships,
	bool IsVirtualOffice,
	bool HoldActive,
	bool HoldReleasedEarly,
	DateTime? HoldReleasedUtc,
	int DoneCount,
	int TotalCount,
	bool Complete,
	bool RemindersOff,
	List<DocLineDto> Lines,
	List<DocSentDto> Given,
	List<DocEventDto> History,
	string? WhatsAppLink);

public record DocChipDto(string Label, string Sentence);

public record DocTemplateDto(int TemplateId, byte Kind, string Name, string Title, string Body, bool IsActive);

public record DocOwnPickDto(long CompanyDocumentId, string Name, string? CategoryName, DateOnly? ExpiresOn, string? FileName);

public record DocSendContextDto(
	long CustomerId,
	string Name,
	string? Email,
	string? Mobile,
	List<DocMembershipDto> Memberships,
	bool IsVirtualOffice,
	bool HoldActive,
	int HeldCount,
	int Outstanding,
	List<DocSentDto> IssueLines,
	List<DocTemplateDto> Templates,
	List<DocOwnPickDto> OwnDocuments,
	List<DocCategoryDto> Categories,
	bool CanRelease);

public record DocSendRequest(
	long CustomerId,
	byte Kind,
	int? RequiredItemId,
	string? Title,
	string? Note,
	bool ExpectsReturn,
	bool TellByEmail,
	bool TellByWhatsApp,
	bool KeepCopy,
	int? KeepCopyCategoryId,
	string? DraftToken,
	long? CompanyDocumentId,
	string? ReleaseReason);

public record DocSendResultDto(long DocumentId, byte State, string Message, string? WhatsAppLink, bool Emailed, long? ReturnLineDocumentId);

public record DocDraftRequest(long CustomerId);

public record DocDraftDto(string DraftToken, string FileName, string Url);

public record DocActionResultDto(string Message, string? WhatsAppLink = null);

public record DocListItemDto(int RequiredItemId, byte MembershipType, byte Side, string Name, string? HelpText, string? AppliesWhen, bool IsSensitive,
	bool IssuedByUs, bool IsDeclaration, byte? Kind, string? PurposeText, bool IsHeld, int SortOrder, bool IsActive, DateTime CreatedUtc);

public record DocListItemRequest(byte MembershipType, byte Side, string? Name, string? HelpText, string? AppliesWhen, bool IsSensitive, bool IssuedByUs,
	bool IsDeclaration, byte? Kind, string? PurposeText, bool IsHeld, int SortOrder, bool IsActive);

public record DocCategoryDto(int CategoryId, string Name, byte Visibility, string? ReminderOffsets, bool WeeklyAfter, bool NeverExpires, string? DefaultTeam, int SortOrder, int DocumentCount);

public record DocCategoryRequest(string? Name, byte Visibility, string? ReminderOffsets, bool WeeklyAfter, bool NeverExpires, string? DefaultTeam, int SortOrder);

public record DocSettingDto(string Key, string? Value);

public record DocPermissionDto(string Code, string Allows, List<string> Roles);

public record DocSettingsDto(List<DocSettingDto> Settings, List<DocChipDto> Chips, List<DocTemplateDto> Templates, List<DocCategoryDto> Categories, List<DocPermissionDto> Permissions, List<string> Teams);

public record DocSettingsRequest(List<DocSettingDto> Settings);

public record DocTemplateRequest(string? Name, string? Title, string? Body, bool IsActive);

// ---- our own documents ---------------------------------------------------------------------------

public record OwnDocRowDto(
	long CompanyDocumentId,
	string Name,
	int CategoryId,
	string CategoryName,
	string? Issuer,
	string? ResponsibleTeam,
	byte Visibility,
	bool NeverExpires,
	string? DocNumber,
	DateOnly? ExpiresOn,
	int? DaysLeft,
	string Status,
	int RemindedCount,
	bool Held,
	DateTime? ArchivedUtc,
	string? FileName,
	long? CurrentVersionId);

public record OwnFiguresDto(int HeldInDate, int Expiring, int Expired, int NeverExpires, int NotHeld, int ExpiringDays);

public record OwnRegisterDto(OwnFiguresDto Figures, List<OwnDocRowDto> Attention, List<OwnDocRowDto> Rows, List<DocCategoryDto> Categories, List<string> Teams, bool CanDelete);

public record OwnVersionDto(long CompanyVersionId, string? DocNumber, DateOnly? IssuedOn, DateOnly? ExpiresOn, string FileName, string ContentType, long SizeBytes,
	int? PageCount, string? Note, string? UploadedByName, DateTime UploadedUtc, bool IsSuperseded);

public record OwnReminderDto(DateOnly DueDate, int? OffsetDays, DateTime SentUtc, string? Recipients, string? Note, byte Scope);

public record OwnDocDetailDto(OwnDocRowDto Doc, string? ReminderOffsets, bool WeeklyAfter, List<OwnVersionDto> Versions, List<OwnReminderDto> Reminders, List<DocEventDto> History,
	string? ArchiveReason, string? ArchivedByName, bool CanDelete, int SharedWithCustomers);

public record OwnDocRequest(int CategoryId, string? Name, string? Issuer, string? ResponsibleTeam, byte? Visibility, string? ReminderOffsets, bool? NeverExpires,
	int? RenewalCycleMonths, string? DocNumber, DateOnly? IssuedOn, DateOnly? ExpiresOn, string? Note);

public record OwnRenewRequest(string? DocNumber, DateOnly? IssuedOn, DateOnly? ExpiresOn, string? Note);

/// <summary>A file streamed back through the signed link.</summary>
public record DocFileContent(string Path, string ContentType, string FileName, bool Inline);

public record DocZipContent(byte[] Content, string FileName);
