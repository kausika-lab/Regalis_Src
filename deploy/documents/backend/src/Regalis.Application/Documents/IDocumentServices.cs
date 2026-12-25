using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace Regalis.Application.Documents;

/// <summary>Customer portal (17.1). Takes no customer id anywhere: the only customer reachable is the signed-in one.</summary>
public interface IDocumentPortalService
{
	Task<PortalDocumentsDto> OverviewAsync(CancellationToken ct);
	Task<int> BadgeAsync(CancellationToken ct);
	Task<DocDetailDto> DetailAsync(string key, CancellationToken ct);
	Task<DocLineDto> UploadAsync(string key, DocFileUpload file, CancellationToken ct);
	Task<DocLineDto> DeclareAsync(string key, DocDeclarationRequest request, CancellationToken ct);
	Task<DocLinkDto> LinkAsync(long documentId, long? versionId, string? mode, CancellationToken ct);
	Task<DocZipContent> ZipAsync(CancellationToken ct);
	Task SetRemindersAsync(DocRemindersRequest request, CancellationToken ct);
}

/// <summary>Admin portal, customer documents (17.2).</summary>
public interface IDocumentAdminService
{
	Task<DocCustomerListDto> CustomersAsync(CancellationToken ct);
	Task<DocAdminCustomerDto> CustomerAsync(long customerId, CancellationToken ct);
	Task<DocDetailDto> DetailAsync(long customerId, string key, CancellationToken ct);
	Task<DocActionResultDto> AcceptAsync(long documentId, CancellationToken ct);
	Task<DocActionResultDto> RejectAsync(long documentId, DocReasonRequest request, CancellationToken ct);
	Task<DocLineDto> UploadForAsync(long customerId, string key, DocFileUpload file, CancellationToken ct);
	Task<DocActionResultDto> NotApplicableAsync(long customerId, string key, DocReasonRequest request, CancellationToken ct);
	Task<DocActionResultDto> AppliesAgainAsync(long customerId, string key, CancellationToken ct);
	Task<DocActionResultDto> AskAsync(long customerId, string key, CancellationToken ct);
	Task<List<DocChipDto>> ChipsAsync(CancellationToken ct);
	Task<DocSendContextDto> SendContextAsync(long customerId, CancellationToken ct);
	Task<DocDraftDto> DraftAsync(int templateId, DocDraftRequest request, CancellationToken ct);
	Task<DocFileContent> DraftFileAsync(string token, CancellationToken ct);
	Task<DocSendResultDto> SendAsync(DocSendRequest request, DocFileUpload? file, CancellationToken ct);
	Task<DocActionResultDto> ReleaseAsync(long customerId, DocReasonRequest request, CancellationToken ct);
	Task<DocActionResultDto> ResendAsync(long documentId, CancellationToken ct);
	Task<DocLinkDto> LinkAsync(long documentId, long? versionId, string? mode, CancellationToken ct);
	Task<List<DocListItemDto>> ListsAsync(CancellationToken ct);
	Task<DocListItemDto> SaveListItemAsync(int? id, DocListItemRequest request, CancellationToken ct);
	Task<DocSettingsDto> SettingsAsync(CancellationToken ct);
	Task<DocSettingsDto> SaveSettingsAsync(DocSettingsRequest request, CancellationToken ct);
	Task<DocTemplateDto> SaveTemplateAsync(int? id, byte kind, DocTemplateRequest request, CancellationToken ct);
	Task<DocCategoryDto> SaveCategoryAsync(int? id, DocCategoryRequest request, CancellationToken ct);
}

/// <summary>Our own documents (section 8). DOC.OWN; owner-only rows need DOC.SETTINGS.</summary>
public interface ICompanyDocumentService
{
	Task<OwnRegisterDto> RegisterAsync(bool includeArchived, CancellationToken ct);
	Task<OwnDocDetailDto> DetailAsync(long id, CancellationToken ct);
	Task<OwnDocDetailDto> CreateAsync(OwnDocRequest request, DocFileUpload? file, CancellationToken ct);
	Task<OwnDocDetailDto> UpdateAsync(long id, OwnDocRequest request, CancellationToken ct);
	Task<OwnDocDetailDto> RenewAsync(long id, OwnRenewRequest request, DocFileUpload file, CancellationToken ct);
	Task<OwnDocDetailDto> ArchiveAsync(long id, DocReasonRequest request, CancellationToken ct);
	Task<OwnDocDetailDto> RestoreAsync(long id, CancellationToken ct);
	Task DeleteAsync(long id, DocReasonRequest request, CancellationToken ct);
	Task<DocLinkDto> LinkAsync(long id, long? versionId, string? mode, CancellationToken ct);
	Task<DocActionResultDto> EmailListAsync(CancellationToken ct);
}

/// <summary>The signed link itself (15): anonymous, checked again when used.</summary>
public interface IDocumentFileService
{
	Task<DocFileContent> OpenAsync(string token, CancellationToken ct);
}
