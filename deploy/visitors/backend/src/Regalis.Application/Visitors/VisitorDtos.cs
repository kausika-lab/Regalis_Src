using System;
using System.Collections.Generic;

namespace Regalis.Application.Visitors;

// Visitor Management (deploy/visitors) - request and response shapes. Times are UTC; the SPA shows IST.

// ---- shared ----------------------------------------------------------------------------------

/// <summary>One visit as every list shows it. Personal columns are null once stripped (Anonymised = true).</summary>
public record VisitorRowDto(
	long Id, string Code, byte State, string StateLabel, string Name, string? Mobile, string? Company, string? Email,
	byte HostKind, long? HostMemberId, string HostName, string? HostWhere, long? BookingId, string? RoomName, string? BookedBy,
	byte Purpose, string PurposeLabel, byte Via, string ViaLabel, string RegisteredByLabel,
	DateTime CreatedUtc, DateTime VisitDate, DateTime? ExpectedUtc, DateTime? ExpectedUntilUtc, DateTime? ArrivedUtc, string? ArrivedBy,
	DateTime? DepartedUtc, bool NeverCheckedOut, string? DeskNote, string? RejectReason, bool Anonymised, string? AttendeeInfo, string? BookingNumber = null);

public record VisitorEventDto(long Id, string Kind, string Label, DateTime AtUtc, string? By, string? Field, string? OldValue, string? NewValue, string? Detail);

// ---- admin ------------------------------------------------------------------------------------

public record VisitorFiguresDto(int InBuilding, string InBuildingNote, int ExpectedToday, int StillToArrive, int WalkedIn, int WalkedInSelf, int WalkedInDesk, int Departed, int? AverageStayMinutes);

public record VisitorShortListDto(long BookingId, string RoomName, DateTime StartUtc, int Named, int Seats, string BookedBy, DateTime? LastRemindedUtc);

public record VisitorYesterdayDto(int Total, int NoShows, int NeverCheckedOut);

public record VisitorTodayDto(
	VisitorFiguresDto Figures, List<VisitorRowDto> Waiting, List<VisitorRowDto> Inside, List<VisitorRowDto> Expected,
	List<VisitorShortListDto> ShortLists, VisitorYesterdayDto Yesterday, int AmberHours, bool CanReject, long Version, DateTime ServerUtc,
	List<VisitorBookingGroupDto>? Bookings = null);

/// <summary>Who is coming: one meeting room booking whose guests are expected today, shown as a group on Reception
/// Today. NamedNote ("4 of 6 named") only while "name to follow" rows remain; Unpaid for a confirmed pay-later booking
/// not yet paid; MembersNote ("+2 members from Vela Partners") for members on the list, who are not visitor rows.</summary>
public record VisitorBookingGroupDto(long BookingId, string BookingNumber, string RoomName, string BookedBy, DateTime StartUtc, DateTime EndUtc,
	int Named, int Listed, string? NamedNote, bool Unpaid, int Members, string? MembersNote);

/// <summary>The booking a visit belongs to (visitor record): room, time, who booked it, and whether it is still unpaid.</summary>
public record VisitorBookingLinkDto(long BookingId, string BookingNumber, string RoomName, DateTime StartUtc, DateTime EndUtc, string BookedBy, byte Status, bool Unpaid);

public record VisitorStreamDto(long Version, bool Changed);

public record CreateVisitRequest(
	string? Mobile, string? FullName, string? Company, string? Email, string? HostKind, long? HostMemberId, byte Purpose,
	bool Now, DateTime? ExpectedUtc, DateTime? ExpectedUntilUtc, string? DeskNote);

public record VisitorOpenVisitDto(long Id, string Code);

public record VisitorLookupDto(bool Blocked, bool Found, string? FullName, string? Company, string? Email, int VisitCount, DateTime? LastVisitUtc, VisitorOpenVisitDto? OpenVisit, bool OptedOut);

public record VisitorHostOptionDto(string Kind, long? MemberId, string Name, string? Company);

public record VisitorHostDetailDto(long MemberId, string Name, string? Company, string? Where, DateTime MemberSinceUtc, bool? InBuilding);

public record VisitorReasonRequest(string? Reason);

/// <summary>PATCH: a null field is left alone; an empty string clears an optional field.</summary>
public record UpdateVisitRequest(
	string? FullName, string? Company, string? Email, string? Mobile, string? HostKind, long? HostMemberId, byte? Purpose,
	DateTime? ExpectedUtc, DateTime? ExpectedUntilUtc, string? DeskNote);

public record VisitorHostMessageDto(DateTime SentUtc, string To, string Text, string Channel, bool Read, DateTime? ReadUtc, bool Resend);

public record VisitorInvitationStateDto(string State, string Label, string Channel, string? EmailState, DateTime? OpenedUtc, DateTime? ConfirmedUtc, DateTime? DeclinedUtc, int SendCount, DateTime? LastSentUtc);

public record VisitorRecordDto(
	VisitorRowDto Visit, List<VisitorEventDto> Timeline, List<VisitorHostMessageDto> HostMessages, List<VisitorRowDto> PreviousVisits,
	VisitorInvitationStateDto? Invitation, int VisitCount, bool OptedOut, bool CanBlock, bool CanStrip, bool Blocked, VisitorBookingLinkDto? Booking = null);

public record VisitorLogRequest(DateTime? From, DateTime? To, string? Host, byte? Via, string? Outcome, string? Search, int Page = 1, int PageSize = 50);

public record VisitorLogFiguresDto(int Visits, int People, int? AverageStayMinutes, int NeverCheckedOut, int NoShows);

public record VisitorLogDto(VisitorLogFiguresDto Figures, List<VisitorRowDto> Rows, int Total, int Page, int PageSize, DateTime From, DateTime To);

public record VisitorExportFile(byte[] Content, string FileName);

public record VisitorTokenDto(string Token, string ShortCode, DateTime MintedUtc, DateTime ExpiresUtc, int RefreshSeconds, int ValidMinutes, bool TypedFallback);

public record VisitorSettingsDto(Dictionary<string, string?> Values, List<string> Locked, string NoShowJob, string CloseJob);

public record SaveVisitorSettingsRequest(Dictionary<string, string?> Values);

public record VisitorBlockRowDto(long Id, string Mobile, string Reason, string AddedBy, DateTime AddedUtc);

public record AddVisitorBlockRequest(string? Mobile, string? Reason);

// ---- public: the visitor's own phone ----------------------------------------------------------

public record VisitorPurposeDto(byte Id, string Label);

public record PublicVisitorFormDto(bool AskCompany, bool AskEmail, List<VisitorPurposeDto> Purposes, int RetentionMonths, string Subtitle);

public record PublicHostDto(long Id, string Name);

public record PublicRegisterRequest(string? Name, string? Mobile, string? Company, string? Email, long? HostMemberId, byte Purpose);

public record PublicRegisterResultDto(string PassToken, string Code, bool AlreadyOnList, string Message);

public record PublicPassDto(string Code, string Name, DateTime CreatedUtc, string HostLabel, string Purpose, string WifiLine, DateTime ValidUntilUtc, byte State);

public record PublicInvitationDto(
	DateTime VisitDate, string HostName, string HostFirstName, DateTime? ExpectedUtc, string Where, string? Floor, string GuestName, string? Company,
	string? MobileMasked, string Code, string QrText, bool Confirmed, bool Declined, string Building);

public record InvitationCorrectRequest(string? Name, string? Company, string? Mobile);

// ---- customer portal ---------------------------------------------------------------------------

public record PortalVisitFiguresDto(int HereNow, string? HereNowNote, int ExpectedToday, string? NextExpectedNote, int ThisMonth, int NoShows30);

public record PortalVisitRowDto(
	long Id, string Code, byte State, string StateLabel, string Name, string? Mobile, string? Company, string? Email,
	DateTime VisitDate, DateTime? ExpectedUtc, DateTime? ExpectedUntilUtc, DateTime? ArrivedUtc, DateTime? DepartedUtc,
	byte Purpose, string PurposeLabel, string? DeskNote, long? BookingId, string? RoomName,
	VisitorInvitationStateDto? Invitation, string? WhatsAppUrl, DateTime? MessagedUtc, bool CanChange);

public record PortalHistoryRowDto(long VisitorId, string Name, string? Mobile, string? Company, string? Email, DateTime LastVisitUtc, int Visits, string LastState);

public record PortalVisitorsDto(PortalVisitFiguresDto Figures, List<PortalVisitRowDto> HereNow, List<PortalVisitRowDto> Expected, List<PortalHistoryRowDto> History, int MaxGuests, int MaxDaysAhead);

public record VisitorContactDto(long VisitorId, string Name, string? Mobile, string? Company, string? Email, DateTime LastVisitUtc);

public record InviteGuestDto(string? Name, string? Mobile, string? Company, string? Email);

/// <summary>Date is the IST date (yyyy-MM-dd); From and Until are IST clock times (HH:mm).</summary>
public record InviteRequest(List<InviteGuestDto>? Guests, string? Date, string? From, string? Until, byte Purpose, string? DeskNote, string? Channel, bool EmailToo);

public record InviteResultRowDto(long Id, string Code, string Name, string? WhatsAppUrl, string? EmailState, bool OptedOut);

public record InviteResultDto(List<InviteResultRowDto> Visits, string Message);

public record UpdateInvitationRequest(string? Name, string? Mobile, string? Company, string? Email, string? Date, string? From, string? Until, byte? Purpose, string? DeskNote);

public record AttendeeBookingDto(long BookingId, string BookingNumber, string RoomName, string? Floor, DateTime StartUtc, DateTime EndUtc, int Seats, string BookedBy, bool IsOwner, bool Cancelled);

public record AttendeeRowDto(long? AttendeeId, byte Kind, long? MemberUserId, string Name, string? Mobile, string? Company, string? Email, long? VisitId, string? Code, string? StateLabel, bool CanRemove, bool IsBooker, string? WhatsAppUrl);

public record AttendeeListDto(AttendeeBookingDto Booking, List<AttendeeRowDto> Attendees, int Named, int Seats, bool Complete, bool Required, bool WarnOver, string? Warning,
	int Listed = 0, string RequiredToPay = "soft", bool Confirmed = false);

public record AttendeeInputDto(byte Kind, long? MemberUserId, string? Name, string? Mobile, string? Company, string? Email);

public record SaveAttendeesRequest(List<AttendeeInputDto>? Attendees, string? Channel, bool EmailToo, bool Unknown = false);

/// <summary>Who is coming step: what the wizard needs before the booking exists. Draft = the names typed for the
/// same room and start on the member's last booking that was never confirmed (a failed or abandoned payment).</summary>
public record AttendeeSetupDto(string RequiredToPay, bool WarnOverSeats, string BookerName, string? BookerCompany, List<CompanyMemberDto> Members,
	List<AttendeeInputDto> Draft, long? DraftBookingId);

public record AttendeeCheckRequest(List<AttendeeInputDto>? Attendees, bool Unknown, long? WorkspaceId);

public record AttendeeCheckDto(int Named, int Listed, int Seats, string? Warning);

public record CompanyMemberDto(long UserId, string Name, string? Company);

public record AttendeePromptDto(long BookingId, string RoomName, DateTime StartUtc);
