using System;
using System.IO;
using System.Net;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.Filters;
using Regalis.API.Authorization;
using Regalis.Application.Common.Exceptions;
using Regalis.Application.Documents;
using Regalis.Infrastructure.Services.Documents;
using Regalis.Shared.Api;

namespace Regalis.API.Controllers;

/// <summary>A refused file (18) keeps its own status: 413 too big, 415 a format we do not take. The body is the usual
/// envelope, so the screen shows the sentence as it is.</summary>
public sealed class DocumentFileFilterAttribute : ExceptionFilterAttribute
{
	public override void OnException(ExceptionContext context)
	{
		if (context.Exception is DocumentFileRejectedException ex)
		{
			context.Result = new ObjectResult(ApiResponse.Fail(ex.Message, ex.ErrorCode, ex.Message)) { StatusCode = ex.Status };
			context.ExceptionHandled = true;
		}
	}
}

internal static class DocumentForm
{
	public const long MaxBody = 60L * 1024 * 1024;

	private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

	public static DocFileUpload? Upload(IFormFile? file, IFormFile? preview)
	{
		if (file == null || file.Length == 0)
		{
			return null;
		}
		Stream? p = preview != null && preview.Length > 0 ? preview.OpenReadStream() : null;
		return new DocFileUpload(file.FileName, file.ContentType, file.Length, file.OpenReadStream(), p, p != null ? preview!.Length : 0);
	}

	public static DocFileUpload Required(IFormFile? file, IFormFile? preview)
	{
		return Upload(file, preview) ?? throw new BusinessRuleException("Choose a file to upload.", "DOC_FILE_REQUIRED");
	}

	public static T Read<T>(string? data) where T : class
	{
		if (string.IsNullOrWhiteSpace(data))
		{
			throw new BusinessRuleException("The form could not be read.", "DOC_FORM_EMPTY");
		}
		try
		{
			return JsonSerializer.Deserialize<T>(data, Json) ?? throw new BusinessRuleException("The form could not be read.", "DOC_FORM_EMPTY");
		}
		catch (JsonException)
		{
			throw new BusinessRuleException("The form could not be read.", "DOC_FORM_INVALID");
		}
	}
}

/// <summary>Customer portal (17.1): the signed-in customer's own documents only. No customer id is taken anywhere.</summary>
[Route("api/portal/documents")]
[DocumentFileFilter]
public class DocumentsPortalController(IDocumentPortalService docs) : ApiControllerBase
{
	[HttpGet]
	public async Task<IActionResult> Overview(CancellationToken ct) => OkEnvelope(await docs.OverviewAsync(ct));

	[HttpGet("badge")]
	public async Task<IActionResult> Badge(CancellationToken ct) => OkEnvelope(await docs.BadgeAsync(ct));

	[HttpGet("lines/{key}")]
	public async Task<IActionResult> Detail(string key, CancellationToken ct) => OkEnvelope(await docs.DetailAsync(key, ct));

	[HttpPost("lines/{key}/upload")]
	[RequestSizeLimit(DocumentForm.MaxBody)]
	[RequestFormLimits(MultipartBodyLengthLimit = DocumentForm.MaxBody)]
	public async Task<IActionResult> Upload(string key, IFormFile? file, IFormFile? preview, CancellationToken ct)
		=> OkEnvelope(await docs.UploadAsync(key, DocumentForm.Required(file, preview), ct), "Uploaded. We will check it and let you know.");

	[HttpPost("lines/{key}/declare")]
	public async Task<IActionResult> Declare(string key, DocDeclarationRequest request, CancellationToken ct)
		=> OkEnvelope(await docs.DeclareAsync(key, request, ct), "Saved. We will check it and let you know.");

	[HttpPost("{documentId:long}/link")]
	public async Task<IActionResult> Link(long documentId, [FromQuery] long? versionId, [FromQuery] string? mode, CancellationToken ct)
		=> OkEnvelope(await docs.LinkAsync(documentId, versionId, mode, ct));

	[HttpGet("zip")]
	public async Task<IActionResult> Zip(CancellationToken ct)
	{
		DocZipContent zip = await docs.ZipAsync(ct);
		return File(zip.Content, "application/zip", zip.FileName);
	}

	[HttpPut("reminders")]
	public async Task<IActionResult> Reminders(DocRemindersRequest request, CancellationToken ct)
	{
		await docs.SetRemindersAsync(request, ct);
		return OkEnvelope(request.Off ? "Reminders are off. Your list still shows here." : "Reminders are on.");
	}
}

/// <summary>Admin portal, customer documents (17.2). Permissions as in 14.3.</summary>
[Route("api/admin/documents")]
[DocumentFileFilter]
public class DocumentsAdminController(IDocumentAdminService docs) : ApiControllerBase
{
	[HttpGet("customers")]
	[HasPermission("DOC.VIEW")]
	public async Task<IActionResult> Customers(CancellationToken ct) => OkEnvelope(await docs.CustomersAsync(ct));

	[HttpGet("customers/{customerId:long}")]
	[HasPermission("DOC.VIEW")]
	public async Task<IActionResult> Customer(long customerId, CancellationToken ct) => OkEnvelope(await docs.CustomerAsync(customerId, ct));

	[HttpGet("customers/{customerId:long}/lines/{key}")]
	[HasPermission("DOC.VIEW")]
	public async Task<IActionResult> Detail(long customerId, string key, CancellationToken ct) => OkEnvelope(await docs.DetailAsync(customerId, key, ct));

	[HttpPost("customers/{customerId:long}/lines/{key}/upload")]
	[HasPermission("DOC.CHECK")]
	[RequestSizeLimit(DocumentForm.MaxBody)]
	[RequestFormLimits(MultipartBodyLengthLimit = DocumentForm.MaxBody)]
	public async Task<IActionResult> UploadFor(long customerId, string key, IFormFile? file, IFormFile? preview, CancellationToken ct)
		=> OkEnvelope(await docs.UploadForAsync(customerId, key, DocumentForm.Required(file, preview), ct), "Uploaded for the customer. It is waiting to be checked.");

	[HttpPost("customers/{customerId:long}/lines/{key}/not-applicable")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> NotApplicable(long customerId, string key, DocReasonRequest request, CancellationToken ct)
	{
		DocActionResultDto r = await docs.NotApplicableAsync(customerId, key, request, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("customers/{customerId:long}/lines/{key}/applies-again")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> AppliesAgain(long customerId, string key, CancellationToken ct)
	{
		DocActionResultDto r = await docs.AppliesAgainAsync(customerId, key, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("customers/{customerId:long}/lines/{key}/ask")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> Ask(long customerId, string key, CancellationToken ct)
	{
		DocActionResultDto r = await docs.AskAsync(customerId, key, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("{documentId:long}/accept")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> Accept(long documentId, CancellationToken ct)
	{
		DocActionResultDto r = await docs.AcceptAsync(documentId, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("{documentId:long}/reject")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> Reject(long documentId, DocReasonRequest request, CancellationToken ct)
	{
		DocActionResultDto r = await docs.RejectAsync(documentId, request, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpGet("chips")]
	[HasPermission("DOC.CHECK")]
	public async Task<IActionResult> Chips(CancellationToken ct) => OkEnvelope(await docs.ChipsAsync(ct));

	[HttpPost("{documentId:long}/link")]
	[HasPermission("DOC.VIEW")]
	public async Task<IActionResult> Link(long documentId, [FromQuery] long? versionId, [FromQuery] string? mode, CancellationToken ct)
		=> OkEnvelope(await docs.LinkAsync(documentId, versionId, mode, ct));

	// ---- sending (7) ---------------------------------------------------------------------------------

	[HttpGet("customers/{customerId:long}/send")]
	[HasPermission("DOC.SEND")]
	public async Task<IActionResult> SendContext(long customerId, CancellationToken ct) => OkEnvelope(await docs.SendContextAsync(customerId, ct));

	[HttpPost("templates/{templateId:int}/draft")]
	[HasPermission("DOC.SEND")]
	public async Task<IActionResult> Draft(int templateId, DocDraftRequest request, CancellationToken ct) => OkEnvelope(await docs.DraftAsync(templateId, request, ct));

	[HttpPost("send")]
	[HasPermission("DOC.SEND")]
	[RequestSizeLimit(DocumentForm.MaxBody)]
	[RequestFormLimits(MultipartBodyLengthLimit = DocumentForm.MaxBody)]
	public async Task<IActionResult> Send([FromForm] string? data, IFormFile? file, IFormFile? preview, CancellationToken ct)
	{
		DocSendResultDto r = await docs.SendAsync(DocumentForm.Read<DocSendRequest>(data), DocumentForm.Upload(file, preview), ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("{documentId:long}/resend")]
	[HasPermission("DOC.SEND")]
	public async Task<IActionResult> Resend(long documentId, CancellationToken ct)
	{
		DocActionResultDto r = await docs.ResendAsync(documentId, ct);
		return OkEnvelope(r, r.Message);
	}

	[HttpPost("customers/{customerId:long}/release")]
	[HasPermission("DOC.RELEASE")]
	public async Task<IActionResult> Release(long customerId, DocReasonRequest request, CancellationToken ct)
	{
		DocActionResultDto r = await docs.ReleaseAsync(customerId, request, ct);
		return OkEnvelope(r, r.Message);
	}

	// ---- the Lists tab and Settings (9, 16.1, 4) ------------------------------------------------------

	[HttpGet("lists")]
	[HasPermission("DOC.VIEW")]
	public async Task<IActionResult> Lists(CancellationToken ct) => OkEnvelope(await docs.ListsAsync(ct));

	[HttpPost("lists")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> AddListItem(DocListItemRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveListItemAsync(null, request, ct), "Line added.");

	[HttpPut("lists/{id:int}")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> SaveListItem(int id, DocListItemRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveListItemAsync(id, request, ct), "Line saved.");

	[HttpGet("settings")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> Settings(CancellationToken ct) => OkEnvelope(await docs.SettingsAsync(ct));

	[HttpPut("settings")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> SaveSettings(DocSettingsRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveSettingsAsync(request, ct), "Settings saved.");

	[HttpPost("templates")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> AddTemplate([FromQuery] byte kind, DocTemplateRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveTemplateAsync(null, kind, request, ct), "Template added.");

	[HttpPut("templates/{id:int}")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> SaveTemplate(int id, [FromQuery] byte kind, DocTemplateRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveTemplateAsync(id, kind, request, ct), "Template saved.");

	[HttpPost("categories")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> AddCategory(DocCategoryRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveCategoryAsync(null, request, ct), "Category added.");

	[HttpPut("categories/{id:int}")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> SaveCategory(int id, DocCategoryRequest request, CancellationToken ct) => OkEnvelope(await docs.SaveCategoryAsync(id, request, ct), "Category saved.");
}

/// <summary>Our own documents (section 8): DOC.OWN; owner-only rows and permanent deletion need DOC.SETTINGS.</summary>
[Route("api/admin/documents/own")]
[DocumentFileFilter]
public class DocumentsOwnController(ICompanyDocumentService own) : ApiControllerBase
{
	[HttpGet]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Register([FromQuery] bool archived, CancellationToken ct) => OkEnvelope(await own.RegisterAsync(archived, ct));

	[HttpGet("{id:long}")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Detail(long id, CancellationToken ct) => OkEnvelope(await own.DetailAsync(id, ct));

	[HttpPost]
	[HasPermission("DOC.OWN")]
	[RequestSizeLimit(DocumentForm.MaxBody)]
	[RequestFormLimits(MultipartBodyLengthLimit = DocumentForm.MaxBody)]
	public async Task<IActionResult> Create([FromForm] string? data, IFormFile? file, CancellationToken ct)
		=> OkEnvelope(await own.CreateAsync(DocumentForm.Read<OwnDocRequest>(data), DocumentForm.Upload(file, null), ct), "Added to the register.");

	[HttpPut("{id:long}")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Update(long id, OwnDocRequest request, CancellationToken ct) => OkEnvelope(await own.UpdateAsync(id, request, ct), "Saved.");

	[HttpPost("{id:long}/renew")]
	[HasPermission("DOC.OWN")]
	[RequestSizeLimit(DocumentForm.MaxBody)]
	[RequestFormLimits(MultipartBodyLengthLimit = DocumentForm.MaxBody)]
	public async Task<IActionResult> Renew(long id, [FromForm] string? data, IFormFile? file, CancellationToken ct)
		=> OkEnvelope(await own.RenewAsync(id, DocumentForm.Read<OwnRenewRequest>(data), DocumentForm.Required(file, null), ct), "Renewed. The old file is kept as superseded and the reminders follow the new expiry.");

	[HttpPost("{id:long}/archive")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Archive(long id, DocReasonRequest request, CancellationToken ct) => OkEnvelope(await own.ArchiveAsync(id, request, ct), "Archived. It no longer counts anywhere.");

	[HttpPost("{id:long}/restore")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Restore(long id, CancellationToken ct) => OkEnvelope(await own.RestoreAsync(id, ct), "Restored.");

	[HttpPost("{id:long}/delete")]
	[HasPermission("DOC.SETTINGS")]
	public async Task<IActionResult> Delete(long id, DocReasonRequest request, CancellationToken ct)
	{
		await own.DeleteAsync(id, request, ct);
		return OkEnvelope("Deleted permanently.");
	}

	[HttpPost("{id:long}/link")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> Link(long id, [FromQuery] long? versionId, [FromQuery] string? mode, CancellationToken ct)
		=> OkEnvelope(await own.LinkAsync(id, versionId, mode, ct));

	[HttpPost("email-list")]
	[HasPermission("DOC.OWN")]
	public async Task<IActionResult> EmailList(CancellationToken ct)
	{
		DocActionResultDto r = await own.EmailListAsync(ct);
		return OkEnvelope(r, r.Message);
	}
}

/// <summary>The signed link (15). Anonymous: the token is the permission, minted after the check and checked again here.</summary>
[Route("api/documents/file")]
[AllowAnonymous]
public class DocumentsFileController(IDocumentFileService files) : ApiControllerBase
{
	[HttpGet("{token}")]
	public async Task<IActionResult> Open(string token, CancellationToken ct)
	{
		DocFileContent f;
		try
		{
			f = await files.OpenAsync(token, ct);
		}
		catch (Exception ex) when (ex is DocumentLinkExpiredException or NotFoundException)
		{
			return Expired(ex is NotFoundException ? "That file is no longer available." : ex.Message);
		}
		return Stream(f);
	}

	private IActionResult Stream(DocFileContent f)
	{
		Response.Headers["Cache-Control"] = "private, no-store";
		Response.Headers["X-Content-Type-Options"] = "nosniff";
		Response.Headers["Referrer-Policy"] = "no-referrer";
		if (f.Inline)
		{
			Response.Headers["Content-Disposition"] = "inline; filename*=UTF-8''" + Uri.EscapeDataString(f.FileName);
			return PhysicalFile(f.Path, f.ContentType);
		}
		return PhysicalFile(f.Path, f.ContentType, f.FileName);
	}

	private ContentResult Expired(string message)
	{
		return new ContentResult
		{
			StatusCode = 410,
			ContentType = "text/html; charset=utf-8",
			Content = "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Regalis WorkSpace</title></head>"
				+ "<body style=\"font-family:Arial,sans-serif;background:#0B0B0D;color:#F4EFE6;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;\">"
				+ "<div style=\"max-width:420px;padding:24px;text-align:center;\"><p style=\"font-size:18px;font-weight:bold;margin:0 0 8px;\">" + WebUtility.HtmlEncode(message) + "</p>"
				+ "<p style=\"color:#B8AE9C;margin:0;\">Links to documents last a few minutes. Go back to Documents in your account and press Open again.</p></div></body></html>"
		};
	}
}
