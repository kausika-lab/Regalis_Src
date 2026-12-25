using System;

namespace Regalis.Domain.Entities.Documents;

// Documents module (deploy/documents, Dec 2026) - Regalis_WorkSpace_Documents_Build_Document v2.0, section 16.
// Customer documents and company documents share no table (1.1). Plain classes: every movement is kept in
// TRN_DocumentEvent / TRN_DocumentAccessLog, and nothing here is soft-deleted. Enums start at 1.

/// <summary>The four membership types that pick a required list (2.3).</summary>
public enum DocMembershipType : byte
{
	Cabin = 1,
	DedicatedDesk = 2,
	MonthlyPass = 3,
	VirtualOffice = 4
}

/// <summary>Which list a line is on: what the customer gives us (9) or what we give them (10).</summary>
public enum DocListSide : byte
{
	FromCustomer = 1,
	ToCustomer = 2
}

public enum DocDirection : byte
{
	FromCustomer = 1,
	ToCustomer = 2
}

/// <summary>16.2. Withdrawn is a sent document taken back (not used by a screen yet; kept for the enum's sake).</summary>
public enum DocState : byte
{
	NotSent = 1,
	BeingChecked = 2,
	Accepted = 3,
	SentBack = 4,
	NotApplicable = 5,
	Held = 6,
	Sent = 7,
	Withdrawn = 8
}

/// <summary>The eight chips on the send screen (7.2).</summary>
public enum DocKind : byte
{
	AgreementToSign = 1,
	NoObjectionCertificate = 2,
	RentAgreement = 3,
	UtilityBillCopy = 4,
	AddressProofLetter = 5,
	Receipt = 6,
	WelcomePack = 7,
	SomethingElse = 8
}

public enum DocAccessAction : byte
{
	LinkMinted = 1,
	Viewed = 2,
	Downloaded = 3,
	InZip = 4
}

public enum DocReminderScope : byte
{
	CustomerWeekly = 1,
	CustomerComplete = 2,
	HoldReleased = 3,
	AdminUploadsWaiting = 4,
	CompanyLadder = 5,
	CompanyWeeklyOverdue = 6,
	MondayDigest = 7,
	Retention = 8
}

/// <summary>MST_DocRequiredItem - a line on a list (16.1).</summary>
public class DocRequiredItem
{
	public int RequiredItemId { get; set; }
	public DocMembershipType MembershipType { get; set; }
	public DocListSide Side { get; set; }
	public string Name { get; set; } = string.Empty;
	public string? HelpText { get; set; }
	public string? AppliesWhen { get; set; }
	public bool IsSensitive { get; set; }
	public bool IssuedByUs { get; set; }
	public bool IsDeclaration { get; set; }
	public DocKind? Kind { get; set; }
	public string? PurposeText { get; set; }
	public bool IsHeld { get; set; }
	public int SortOrder { get; set; }
	public bool IsActive { get; set; } = true;
	public DateTime CreatedUtc { get; set; }
	public DateTime? UpdatedUtc { get; set; }
	public long? UpdatedBy { get; set; }
}

/// <summary>TRN_CustomerDocument - one line for one customer, either direction (16.2).</summary>
public class CustomerDocument
{
	public long CustomerDocumentId { get; set; }
	public long CustomerId { get; set; }
	public int? RequiredItemId { get; set; }
	public DocDirection Direction { get; set; }
	public DocState State { get; set; }
	public DocKind? Kind { get; set; }
	public string? Title { get; set; }
	public string? CustomerNote { get; set; }
	public bool ExpectsReturn { get; set; }
	public long? ReturnForDocumentId { get; set; }
	public long? CompanyDocumentId { get; set; }
	public long? CurrentVersionId { get; set; }
	public long? AcceptedVersionId { get; set; }
	public string? DeclarationText { get; set; }
	public string? AcceptedDeclaration { get; set; }
	public string? RejectionReason { get; set; }
	public string? NotApplicableReason { get; set; }
	public long? CheckedBy { get; set; }
	public DateTime? CheckedUtc { get; set; }
	public long? AcceptedBy { get; set; }
	public DateTime? AcceptedUtc { get; set; }
	public long? SentBy { get; set; }
	public DateTime? SentUtc { get; set; }
	public DateTime? FirstOpenedUtc { get; set; }
	public long? ReleasedEarlyBy { get; set; }
	public string? ReleasedEarlyReason { get; set; }
	public DateTime? ReleasedEarlyUtc { get; set; }
	public DateTime CreatedUtc { get; set; }
	public DateTime? UpdatedUtc { get; set; }
}

/// <summary>TRN_DocumentVersion - one file of a customer document. Never overwritten (16.3, 16.4).</summary>
public class DocumentVersion
{
	public long VersionId { get; set; }
	public long CustomerDocumentId { get; set; }
	public string FileName { get; set; } = string.Empty;
	public string StoredName { get; set; } = string.Empty;
	public string ContentType { get; set; } = string.Empty;
	public long SizeBytes { get; set; }
	public int? PageCount { get; set; }
	public string? ThumbStoredName { get; set; }
	/// <summary>1 scanned clean, 2 no scanner available on the server when it arrived.</summary>
	public byte ScanState { get; set; }
	public long UploadedByUserId { get; set; }
	public bool UploadedByStaff { get; set; }
	public DateTime UploadedUtc { get; set; }
	public bool IsSuperseded { get; set; }
	public DateTime? DestroyedUtc { get; set; }
}

/// <summary>TRN_DocumentAccessLog - who opened what, and when. Append-only.</summary>
public class DocumentAccessLog
{
	public long AccessLogId { get; set; }
	public long? CustomerDocumentId { get; set; }
	public long? VersionId { get; set; }
	public long? CompanyDocumentId { get; set; }
	public long? CompanyVersionId { get; set; }
	public long UserId { get; set; }
	public bool IsCustomer { get; set; }
	public DocAccessAction Action { get; set; }
	public DateTime AccessUtc { get; set; }
}

/// <summary>MST_CompanyDocCategory - the nine categories (8.4). Visibility 1 anyone with the tab, 2 managers and the
/// owner, 3 the owner alone.</summary>
public class CompanyDocCategory
{
	public int CategoryId { get; set; }
	public string Name { get; set; } = string.Empty;
	public byte Visibility { get; set; }
	public string? ReminderOffsets { get; set; }
	public bool WeeklyAfter { get; set; }
	public bool NeverExpires { get; set; }
	public string? DefaultTeam { get; set; }
	public int SortOrder { get; set; }
	public DateTime CreatedUtc { get; set; }
}

/// <summary>MST_CompanyDocument - an obligation; its files are its renewals (8.2).</summary>
public class CompanyDocument
{
	public long CompanyDocumentId { get; set; }
	public int CategoryId { get; set; }
	public string Name { get; set; } = string.Empty;
	public string? Issuer { get; set; }
	public string? ResponsibleTeam { get; set; }
	public byte? Visibility { get; set; }
	public string? ReminderOffsets { get; set; }
	public bool? NeverExpires { get; set; }
	public int? RenewalCycleMonths { get; set; }
	public long? CurrentVersionId { get; set; }
	public DateTime? ArchivedUtc { get; set; }
	public long? ArchivedBy { get; set; }
	public string? ArchiveReason { get; set; }
	public DateTime CreatedUtc { get; set; }
	public long? CreatedBy { get; set; }
}

/// <summary>TRN_CompanyDocumentVersion - one renewal. Superseded, never deleted on its own.</summary>
public class CompanyDocumentVersion
{
	public long CompanyVersionId { get; set; }
	public long CompanyDocumentId { get; set; }
	public string? DocNumber { get; set; }
	public DateOnly? IssuedOn { get; set; }
	public DateOnly? ExpiresOn { get; set; }
	public string FileName { get; set; } = string.Empty;
	public string StoredName { get; set; } = string.Empty;
	public string ContentType { get; set; } = string.Empty;
	public long SizeBytes { get; set; }
	public int? PageCount { get; set; }
	public string? Note { get; set; }
	public long UploadedBy { get; set; }
	public DateTime UploadedUtc { get; set; }
	public bool IsSuperseded { get; set; }
}

/// <summary>TRN_DocumentReminder - every reminder sent, both sides; also the guard against sending twice.</summary>
public class DocumentReminder
{
	public long ReminderId { get; set; }
	public DocReminderScope Scope { get; set; }
	public long? CustomerId { get; set; }
	public long? CompanyDocumentId { get; set; }
	public long? CompanyVersionId { get; set; }
	public int? OffsetDays { get; set; }
	public DateOnly DueDate { get; set; }
	public DateTime SentUtc { get; set; }
	public string? Recipients { get; set; }
	public string? Note { get; set; }
}

/// <summary>TRN_DocumentEvent - the history on one customer (6.4) and on company documents. Append-only.</summary>
public class DocumentEvent
{
	public long EventId { get; set; }
	public long? CustomerId { get; set; }
	public long? CustomerDocumentId { get; set; }
	public long? CompanyDocumentId { get; set; }
	public string Kind { get; set; } = string.Empty;
	public string Text { get; set; } = string.Empty;
	public long? ByUserId { get; set; }
	public string? ByLabel { get; set; }
	public bool ByCustomer { get; set; }
	public DateTime EventUtc { get; set; }
}

/// <summary>MST_DocCustomerPref - the customer's reminder switch (13.1), the hold release and the "complete" message.</summary>
public class DocCustomerPref
{
	public long CustomerId { get; set; }
	public bool RemindersOff { get; set; }
	public DateTime? HoldReleasedUtc { get; set; }
	public bool HoldReleasedEarly { get; set; }
	public DateTime? CompleteNotifiedUtc { get; set; }
	public DateTime UpdatedUtc { get; set; }
}

/// <summary>MST_DocTemplate - an on-screen template (7.2, Open question 7).</summary>
public class DocTemplate
{
	public int TemplateId { get; set; }
	public DocKind Kind { get; set; }
	public string Name { get; set; } = string.Empty;
	public string Title { get; set; } = string.Empty;
	public string Body { get; set; } = string.Empty;
	public bool IsActive { get; set; } = true;
	public DateTime UpdatedUtc { get; set; }
	public long? UpdatedBy { get; set; }
}

/// <summary>MST_DocumentSetting - the settings tab, key/value like the other modules' settings tables.</summary>
public class DocumentSetting
{
	public string SettingKey { get; set; } = string.Empty;
	public string? SettingValue { get; set; }
	public long? UpdatedBy { get; set; }
	public DateTime UpdatedUtc { get; set; }
}
