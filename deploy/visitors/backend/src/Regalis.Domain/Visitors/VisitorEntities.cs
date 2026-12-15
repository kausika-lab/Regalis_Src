using System;

namespace Regalis.Domain.Entities.Visitors;

// Visitor Management (deploy/visitors, Dec 2026) - Regalis_WorkSpace_Visitor_Management_Build_Document v1.0, section 16.
// Plain classes, not AuditableEntity: a visitor row is never deleted (13.1) and every change is kept in
// TRN_VisitorEvent with the old and new value, so the soft-delete filter and the generic audit rows add nothing.

/// <summary>The eight states (section 13). Enums start at 1.</summary>
public enum VisitState : byte
{
	Expected = 1,
	Waiting = 2,
	Arrived = 3,
	Departed = 4,
	Unclosed = 5,
	NoShow = 6,
	Cancelled = 7,
	Refused = 8
}

public enum VisitHostKind : byte
{
	Member = 1,
	FrontDesk = 2,
	MeetingRoom = 3
}

/// <summary>The fixed list of seven (4.2). The walk-in form offers five of them (6.1).</summary>
public enum VisitPurpose : byte
{
	Meeting = 1,
	Interview = 2,
	Delivery = 3,
	Vendor = 4,
	Maintenance = 5,
	Personal = 6,
	Other = 7
}

/// <summary>The four doors (1.1).</summary>
public enum VisitRegisteredVia : byte
{
	Desk = 1,
	SelfScan = 2,
	Attendees = 3,
	Invitation = 4
}

public enum BookingAttendeeKind : byte
{
	Member = 1,
	Guest = 2,
	/// <summary>"Guest N - name to follow": a seat the member has not named yet (Who is coming step).</summary>
	ToFollow = 3
}

/// <summary>MST_Visitor - one row per person, found by mobile number (16.1).</summary>
public class Visitor
{
	public long VisitorId { get; set; }
	/// <summary>Digits only, 10 for an Indian mobile. After stripping: "X" + the id, so the unique index holds.</summary>
	public string MobileNumber { get; set; } = string.Empty;
	public string FullName { get; set; } = string.Empty;
	public string? Company { get; set; }
	public string? Email { get; set; }
	public DateTime FirstSeenUtc { get; set; }
	public DateTime LastSeenUtc { get; set; }
	public int VisitCount { get; set; }
	/// <summary>"Stop messaging me" (15.3): invitations to this number are not sent.</summary>
	public DateTime? OptedOutUtc { get; set; }
	public DateTime? AnonymisedUtc { get; set; }
}

/// <summary>TRN_VisitorVisit - the central table (16.2). ArrivedUtc is the only thing that puts somebody inside.</summary>
public class VisitorVisit
{
	public long VisitId { get; set; }
	public int LocationId { get; set; }
	/// <summary>yyyyMM of the IST month the pass number belongs to; the number restarts at 1 every month (12.3).</summary>
	public int PassMonth { get; set; }
	public int PassSeq { get; set; }
	/// <summary>The pass number, e.g. V-0394. Issued when the record is created (16.4).</summary>
	public string Code { get; set; } = string.Empty;
	/// <summary>Random token behind the public pass page /v/pass/{token}; a pass number alone is guessable.</summary>
	public string PassToken { get; set; } = string.Empty;
	public long VisitorId { get; set; }
	/// <summary>What the visitor (or the member) typed for THIS visit. Stripped after the retention period.</summary>
	public string VisitorName { get; set; } = string.Empty;
	public string? VisitorMobile { get; set; }
	public string? VisitorCompany { get; set; }
	public string? VisitorEmail { get; set; }
	public VisitHostKind HostKind { get; set; }
	public long? HostMemberId { get; set; }
	public long? BookingId { get; set; }
	public VisitPurpose Purpose { get; set; }
	public VisitState State { get; set; }
	public VisitRegisteredVia RegisteredVia { get; set; }
	public long? RegisteredByUserId { get; set; }
	public long? RegisteredByMemberId { get; set; }
	/// <summary>The IST date of the visit: the expected date, or the day it was registered.</summary>
	public DateTime VisitDate { get; set; }
	public DateTime? ExpectedUtc { get; set; }
	/// <summary>A guess, never enforced.</summary>
	public DateTime? ExpectedUntilUtc { get; set; }
	public DateTime? ArrivedUtc { get; set; }
	public long? ArrivedByUserId { get; set; }
	public DateTime? DepartedUtc { get; set; }
	public long? DepartedByUserId { get; set; }
	/// <summary>When the visit reached a final state (Departed, Unclosed, NoShow, Cancelled, Refused).</summary>
	public DateTime? ClosedUtc { get; set; }
	public bool NeverCheckedOut { get; set; }
	public string? DeskNote { get; set; }
	public string? RejectReason { get; set; }
	public long? PhotoFileId { get; set; }
	public DateTime? AnonymisedUtc { get; set; }
	public DateTime CreatedUtc { get; set; }
	public DateTime UpdatedUtc { get; set; }
}

/// <summary>TRN_VisitorEvent - the timeline (7.1) and the do-not-admit alerts. Append-only.</summary>
public class VisitorEvent
{
	public long EventId { get; set; }
	public long? VisitId { get; set; }
	/// <summary>registered, invitation_opened, invitation_confirmed, invitation_corrected, invitation_declined, invitation_sent,
	/// checked_in, checked_in_again, checked_out, closed_unclosed, no_show, cancelled, refused, edited, host_message,
	/// blocklist_alert, stripped, opted_out.</summary>
	public string Kind { get; set; } = string.Empty;
	public DateTime AtUtc { get; set; }
	public long? ByUserId { get; set; }
	public long? ByMemberId { get; set; }
	public string? ByLabel { get; set; }
	public string? Field { get; set; }
	public string? OldValue { get; set; }
	public string? NewValue { get; set; }
	public string? Detail { get; set; }
}

/// <summary>TRN_VisitorInvitation - one per invited guest (doors 3 and 4).</summary>
public class VisitorInvitation
{
	public long InvitationId { get; set; }
	public long VisitId { get; set; }
	public string Token { get; set; } = string.Empty;
	/// <summary>whatsapp (click-to-chat link for the member to send) or none.</summary>
	public string Channel { get; set; } = "whatsapp";
	public bool EmailToo { get; set; }
	/// <summary>sent / failed / skipped / opted_out - what the mail server answered. Never "delivered".</summary>
	public string? EmailState { get; set; }
	public string? FailureReason { get; set; }
	public DateTime? EmailSentUtc { get; set; }
	public DateTime? LinkPreparedUtc { get; set; }
	public int SendCount { get; set; }
	public DateTime? LastSentUtc { get; set; }
	public DateTime? OpenedUtc { get; set; }
	public DateTime? ConfirmedUtc { get; set; }
	public DateTime? DeclinedUtc { get; set; }
	public DateTime CreatedUtc { get; set; }
}

/// <summary>TRN_VisitorReceptionToken - the short-lived token behind the code on the reception screen (5.2).</summary>
public class VisitorReceptionToken
{
	public long TokenId { get; set; }
	public int LocationId { get; set; }
	public string Token { get; set; } = string.Empty;
	public string ShortCode { get; set; } = string.Empty;
	public DateTime MintedUtc { get; set; }
	public DateTime ExpiresUtc { get; set; }
	public long? MintedByUserId { get; set; }
}

/// <summary>MST_VisitorDoNotAdmit - matched on mobile number only (12.5).</summary>
public class VisitorDoNotAdmit
{
	public long DoNotAdmitId { get; set; }
	public string MobileNumber { get; set; } = string.Empty;
	public string Reason { get; set; } = string.Empty;
	public long AddedByUserId { get; set; }
	public DateTime AddedUtc { get; set; }
	public DateTime? RemovedUtc { get; set; }
	public long? RemovedByUserId { get; set; }
}

/// <summary>TRN_BookingAttendee - a meeting room attendee list (door 3, section 10).</summary>
public class BookingAttendee
{
	public long AttendeeId { get; set; }
	public long BookingId { get; set; }
	public BookingAttendeeKind Kind { get; set; }
	public long? MemberUserId { get; set; }
	public string FullName { get; set; } = string.Empty;
	public string? MobileNumber { get; set; }
	public string? Company { get; set; }
	public string? Email { get; set; }
	public long? VisitId { get; set; }
	public DateTime AddedUtc { get; set; }
	public DateTime? RemovedUtc { get; set; }
}

/// <summary>TRN_BookingAttendeeStatus - the one thing written back to Bookings (20.1), kept in a side table so
/// TRN_Booking is not altered: whether the list is complete, plus when each of the two reminders went.</summary>
public class BookingAttendeeStatus
{
	public long BookingId { get; set; }
	public bool IsComplete { get; set; }
	public int NamedCount { get; set; }
	public int Seats { get; set; }
	public DateTime? PromptedUtc { get; set; }
	public DateTime? EveReminderUtc { get; set; }
	public DateTime? LateReminderUtc { get; set; }
	public DateTime UpdatedUtc { get; set; }
}

/// <summary>TRN_VisitorContactHidden - a saved contact the member removed with the x (9.1). History is untouched.</summary>
public class VisitorContactHidden
{
	public long MemberUserId { get; set; }
	public long VisitorId { get; set; }
	public DateTime HiddenUtc { get; set; }
}

/// <summary>MST_VisitorSetting - every number and switch on the settings screen (12).</summary>
public class VisitorSetting
{
	public string SettingKey { get; set; } = string.Empty;
	public string? SettingValue { get; set; }
	public long? UpdatedBy { get; set; }
	public DateTime UpdatedUtc { get; set; }
}
