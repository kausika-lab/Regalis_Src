-- Visitor Management (Regalis_WorkSpace_Visitor_Management_Build_Document v1.0; kit deploy/visitors).
-- Ten tables (the document's eight, plus TRN_BookingAttendeeStatus - the "attendee list complete" flag kept in a
-- side table instead of a new TRN_Booking column - and TRN_VisitorContactHidden for the x on a saved contact),
-- the settings defaults (document section 12 / 23 "Built as"), permissions VISITOR.VIEW / EDIT / EXPORT / SETTINGS /
-- BLOCKLIST, the admin menu rows Operations > Visitors and Operations > Visitor Log, and the customer menu row Visitors.
-- Nothing existing is renamed, moved or changed. No triggers.
--
-- attendees.sinceUtc is set to the moment this script runs: attendee-list reminders and the "who is coming" prompt
-- are only for meeting room bookings made from now on, so existing customers are not all messaged on day one.
--
-- Idempotent; one transaction. ASCII only.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261214120000_Visitors.sql
-- Rollback: 20261214120000_Visitors_Rollback.sql
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @now datetime2(3) = SYSUTCDATETIME();

-- 1. Tables (document 16) -----------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.MST_Visitor', N'U') IS NULL
    CREATE TABLE dbo.MST_Visitor
    (
        VisitorId      bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_Visitor PRIMARY KEY,
        MobileNumber   nvarchar(15)  NOT NULL,     -- digits only; "X<id>" once stripped
        FullName       nvarchar(120) NOT NULL,
        Company        nvarchar(120) NULL,
        Email          nvarchar(160) NULL,
        FirstSeenUtc   datetime2     NOT NULL,
        LastSeenUtc    datetime2     NOT NULL,
        VisitCount     int           NOT NULL CONSTRAINT DF_MST_Visitor_VisitCount DEFAULT (0),
        OptedOutUtc    datetime2     NULL,
        AnonymisedUtc  datetime2     NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_MST_Visitor_Mobile' AND object_id = OBJECT_ID(N'dbo.MST_Visitor'))
    CREATE UNIQUE INDEX UX_MST_Visitor_Mobile ON dbo.MST_Visitor (MobileNumber);

IF OBJECT_ID(N'dbo.TRN_VisitorVisit', N'U') IS NULL
    CREATE TABLE dbo.TRN_VisitorVisit
    (
        VisitId              bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_VisitorVisit PRIMARY KEY,
        LocationId           int           NOT NULL,
        PassMonth            int           NOT NULL,   -- yyyyMM (IST); the pass number restarts every month
        PassSeq              int           NOT NULL,
        Code                 nvarchar(12)  NOT NULL,   -- V-0394
        PassToken            nvarchar(48)  NOT NULL,   -- random; the public pass page /v/pass/{token}
        VisitorId            bigint        NOT NULL CONSTRAINT FK_TRN_VisitorVisit_Visitor REFERENCES dbo.MST_Visitor (VisitorId),
        VisitorName          nvarchar(120) NOT NULL,
        VisitorMobile        nvarchar(15)  NULL,
        VisitorCompany       nvarchar(120) NULL,
        VisitorEmail         nvarchar(160) NULL,
        HostKind             tinyint       NOT NULL,   -- 1 Member, 2 FrontDesk, 3 MeetingRoom
        HostMemberId         bigint        NULL,
        BookingId            bigint        NULL,
        Purpose              tinyint       NOT NULL,   -- 1 Meeting .. 7 Other
        State                tinyint       NOT NULL,   -- 1 Expected, 2 Waiting, 3 Arrived, 4 Departed, 5 Unclosed, 6 NoShow, 7 Cancelled, 8 Refused
        RegisteredVia        tinyint       NOT NULL,   -- 1 Desk, 2 SelfScan, 3 Attendees, 4 Invitation
        RegisteredByUserId   bigint        NULL,
        RegisteredByMemberId bigint        NULL,
        VisitDate            date          NOT NULL,   -- IST
        ExpectedUtc          datetime2     NULL,
        ExpectedUntilUtc     datetime2     NULL,
        ArrivedUtc           datetime2     NULL,       -- the only thing that puts somebody inside
        ArrivedByUserId      bigint        NULL,
        DepartedUtc          datetime2     NULL,       -- NULL on an Unclosed visit, on purpose
        DepartedByUserId     bigint        NULL,
        ClosedUtc            datetime2     NULL,
        NeverCheckedOut      bit           NOT NULL CONSTRAINT DF_TRN_VisitorVisit_NeverCheckedOut DEFAULT (0),
        DeskNote             nvarchar(140) NULL,
        RejectReason         nvarchar(200) NULL,
        PhotoFileId          bigint        NULL,
        AnonymisedUtc        datetime2     NULL,
        CreatedUtc           datetime2     NOT NULL,
        UpdatedUtc           datetime2     NOT NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_TRN_VisitorVisit_Pass' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE UNIQUE INDEX UX_TRN_VisitorVisit_Pass ON dbo.TRN_VisitorVisit (PassMonth, PassSeq);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_TRN_VisitorVisit_PassToken' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE UNIQUE INDEX UX_TRN_VisitorVisit_PassToken ON dbo.TRN_VisitorVisit (PassToken);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorVisit_Date_State' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE INDEX IX_TRN_VisitorVisit_Date_State ON dbo.TRN_VisitorVisit (VisitDate, State);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorVisit_Visitor' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE INDEX IX_TRN_VisitorVisit_Visitor ON dbo.TRN_VisitorVisit (VisitorId);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorVisit_Host' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE INDEX IX_TRN_VisitorVisit_Host ON dbo.TRN_VisitorVisit (HostMemberId);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorVisit_Booking' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorVisit'))
    CREATE INDEX IX_TRN_VisitorVisit_Booking ON dbo.TRN_VisitorVisit (BookingId);

IF OBJECT_ID(N'dbo.TRN_VisitorEvent', N'U') IS NULL
    CREATE TABLE dbo.TRN_VisitorEvent
    (
        EventId     bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_VisitorEvent PRIMARY KEY,
        VisitId     bigint        NULL,      -- NULL for a do-not-admit alert with no visit
        Kind        nvarchar(40)  NOT NULL,
        AtUtc       datetime2     NOT NULL,
        ByUserId    bigint        NULL,
        ByMemberId  bigint        NULL,
        ByLabel     nvarchar(120) NULL,
        Field       nvarchar(60)  NULL,
        OldValue    nvarchar(400) NULL,
        NewValue    nvarchar(400) NULL,
        Detail      nvarchar(1000) NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorEvent_Visit' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorEvent'))
    CREATE INDEX IX_TRN_VisitorEvent_Visit ON dbo.TRN_VisitorEvent (VisitId);

IF OBJECT_ID(N'dbo.TRN_VisitorInvitation', N'U') IS NULL
    CREATE TABLE dbo.TRN_VisitorInvitation
    (
        InvitationId     bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_VisitorInvitation PRIMARY KEY,
        VisitId          bigint        NOT NULL CONSTRAINT FK_TRN_VisitorInvitation_Visit REFERENCES dbo.TRN_VisitorVisit (VisitId),
        Token            nvarchar(48)  NOT NULL,
        Channel          nvarchar(20)  NOT NULL,   -- whatsapp (click-to-chat link) / none
        EmailToo         bit           NOT NULL CONSTRAINT DF_TRN_VisitorInvitation_EmailToo DEFAULT (0),
        EmailState       nvarchar(20)  NULL,       -- sent / failed / skipped / opted_out (what the mail server said)
        FailureReason    nvarchar(400) NULL,
        EmailSentUtc     datetime2     NULL,
        LinkPreparedUtc  datetime2     NULL,
        SendCount        int           NOT NULL CONSTRAINT DF_TRN_VisitorInvitation_SendCount DEFAULT (0),
        LastSentUtc      datetime2     NULL,
        OpenedUtc        datetime2     NULL,
        ConfirmedUtc     datetime2     NULL,
        DeclinedUtc      datetime2     NULL,
        CreatedUtc       datetime2     NOT NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_TRN_VisitorInvitation_Token' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorInvitation'))
    CREATE UNIQUE INDEX UX_TRN_VisitorInvitation_Token ON dbo.TRN_VisitorInvitation (Token);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorInvitation_Visit' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorInvitation'))
    CREATE INDEX IX_TRN_VisitorInvitation_Visit ON dbo.TRN_VisitorInvitation (VisitId);

IF OBJECT_ID(N'dbo.TRN_VisitorReceptionToken', N'U') IS NULL
    CREATE TABLE dbo.TRN_VisitorReceptionToken
    (
        TokenId         bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_VisitorReceptionToken PRIMARY KEY,
        LocationId      int           NOT NULL,
        Token           nvarchar(48)  NOT NULL,
        ShortCode       nvarchar(4)   NOT NULL,
        MintedUtc       datetime2     NOT NULL,
        ExpiresUtc      datetime2     NOT NULL,
        MintedByUserId  bigint        NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_TRN_VisitorReceptionToken_Token' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorReceptionToken'))
    CREATE UNIQUE INDEX UX_TRN_VisitorReceptionToken_Token ON dbo.TRN_VisitorReceptionToken (Token);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_VisitorReceptionToken_Short' AND object_id = OBJECT_ID(N'dbo.TRN_VisitorReceptionToken'))
    CREATE INDEX IX_TRN_VisitorReceptionToken_Short ON dbo.TRN_VisitorReceptionToken (ShortCode, ExpiresUtc);

IF OBJECT_ID(N'dbo.MST_VisitorDoNotAdmit', N'U') IS NULL
    CREATE TABLE dbo.MST_VisitorDoNotAdmit
    (
        DoNotAdmitId     bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_VisitorDoNotAdmit PRIMARY KEY,
        MobileNumber     nvarchar(15)  NOT NULL,
        Reason           nvarchar(300) NOT NULL,
        AddedByUserId    bigint        NOT NULL,
        AddedUtc         datetime2     NOT NULL,
        RemovedUtc       datetime2     NULL,
        RemovedByUserId  bigint        NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'UX_MST_VisitorDoNotAdmit_Mobile' AND object_id = OBJECT_ID(N'dbo.MST_VisitorDoNotAdmit'))
    CREATE UNIQUE INDEX UX_MST_VisitorDoNotAdmit_Mobile ON dbo.MST_VisitorDoNotAdmit (MobileNumber) WHERE RemovedUtc IS NULL;

IF OBJECT_ID(N'dbo.TRN_BookingAttendee', N'U') IS NULL
    CREATE TABLE dbo.TRN_BookingAttendee
    (
        AttendeeId    bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_BookingAttendee PRIMARY KEY,
        BookingId     bigint        NOT NULL,
        Kind          tinyint       NOT NULL,   -- 1 Member, 2 Guest
        MemberUserId  bigint        NULL,
        FullName      nvarchar(120) NOT NULL,
        MobileNumber  nvarchar(15)  NULL,
        Company       nvarchar(120) NULL,
        Email         nvarchar(160) NULL,
        VisitId       bigint        NULL,
        AddedUtc      datetime2     NOT NULL,
        RemovedUtc    datetime2     NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_BookingAttendee_Booking' AND object_id = OBJECT_ID(N'dbo.TRN_BookingAttendee'))
    CREATE INDEX IX_TRN_BookingAttendee_Booking ON dbo.TRN_BookingAttendee (BookingId);

IF OBJECT_ID(N'dbo.TRN_BookingAttendeeStatus', N'U') IS NULL
    CREATE TABLE dbo.TRN_BookingAttendeeStatus
    (
        BookingId        bigint    NOT NULL CONSTRAINT PK_TRN_BookingAttendeeStatus PRIMARY KEY,
        IsComplete       bit       NOT NULL CONSTRAINT DF_TRN_BookingAttendeeStatus_IsComplete DEFAULT (0),
        NamedCount       int       NOT NULL CONSTRAINT DF_TRN_BookingAttendeeStatus_Named DEFAULT (0),
        Seats            int       NOT NULL CONSTRAINT DF_TRN_BookingAttendeeStatus_Seats DEFAULT (0),
        PromptedUtc      datetime2 NULL,
        EveReminderUtc   datetime2 NULL,
        LateReminderUtc  datetime2 NULL,
        UpdatedUtc       datetime2 NOT NULL
    );

IF OBJECT_ID(N'dbo.TRN_VisitorContactHidden', N'U') IS NULL
    CREATE TABLE dbo.TRN_VisitorContactHidden
    (
        MemberUserId  bigint    NOT NULL,
        VisitorId     bigint    NOT NULL,
        HiddenUtc     datetime2 NOT NULL,
        CONSTRAINT PK_TRN_VisitorContactHidden PRIMARY KEY (MemberUserId, VisitorId)
    );

IF OBJECT_ID(N'dbo.MST_VisitorSetting', N'U') IS NULL
    CREATE TABLE dbo.MST_VisitorSetting
    (
        SettingKey    nvarchar(80)  NOT NULL CONSTRAINT PK_MST_VisitorSetting PRIMARY KEY,
        SettingValue  nvarchar(400) NULL,
        UpdatedBy     bigint        NULL,
        UpdatedUtc    datetime2     NOT NULL
    );

-- 2. Settings (document 12; defaults are section 23 "Built as") ---------------------------------------
DECLARE @set TABLE (K nvarchar(80), V nvarchar(400));
INSERT INTO @set VALUES
 (N'fields.name', N'true'), (N'fields.mobile', N'true'), (N'fields.company', N'true'), (N'fields.email', N'false'),
 (N'fields.photo', N'false'), (N'fields.idPhoto', N'false'), (N'fields.reason', N'true'),
 (N'code.refreshMinutes', N'2'), (N'code.validMinutes', N'15'), (N'code.typedFallback', N'true'),
 (N'code.guessLimit', N'10'), (N'code.guessWindowMinutes', N'5'), (N'code.lockMinutes', N'60'),
 (N'pass.prefix', N'V-'), (N'day.noShowAt', N'20:00'), (N'day.closeAt', N'00:00'), (N'day.amberHours', N'3'),
 (N'invite.maxDaysAhead', N'60'), (N'invite.maxGuests', N'6'),
 (N'rooms.requireAttendees', N'true'), (N'rooms.cancelIfEmpty', N'false'), (N'cabins.inviteRequired', N'true'),
 (N'cabins.standingList', N'false'), (N'rooms.warnOverSeats', N'true'), (N'rooms.eveReminderAt', N'18:00'), (N'rooms.lateReminderHours', N'2'),
 (N'msg.arrival', N'true'), (N'msg.noShow', N'true'), (N'msg.waiting', N'true'), (N'msg.invite', N'true'),
 (N'msg.attendeeReminder', N'true'), (N'msg.blocklist', N'true'),
 (N'retention.months', N'12'), (N'retention.photoDays', N'30'),
 (N'desk.canReject', N'true'), (N'pass.wifiLine', N'Ask at the desk'), (N'public.subtitle', N'2nd floor - Bengaluru'), (N'public.baseUrl', N'');
INSERT INTO dbo.MST_VisitorSetting (SettingKey, SettingValue, UpdatedBy, UpdatedUtc)
SELECT s.K, s.V, NULL, @now FROM @set s
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_VisitorSetting x WHERE x.SettingKey = s.K);
INSERT INTO dbo.MST_VisitorSetting (SettingKey, SettingValue, UpdatedBy, UpdatedUtc)
SELECT N'attendees.sinceUtc', CONVERT(nvarchar(40), @now, 126) + N'Z', NULL, @now
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_VisitorSetting x WHERE x.SettingKey = N'attendees.sinceUtc');

-- 3. Permissions (document 18) ------------------------------------------------------------------------
DECLARE @perm TABLE (Code nvarchar(100), Act nvarchar(50), Descr nvarchar(400), Ord int);
INSERT INTO @perm VALUES
 (N'VISITOR.VIEW', N'VIEW', N'Visitors: the reception screen, the log, one visitor record, the reception code.', 1),
 (N'VISITOR.EDIT', N'EDIT', N'Visitors: register, check in, check out, turn away, edit, send the host message again.', 2),
 (N'VISITOR.EXPORT', N'EXPORT', N'Visitors: download the log (every download is recorded).', 3),
 (N'VISITOR.SETTINGS', N'SETTINGS', N'Visitors: the settings screen.', 4),
 (N'VISITOR.BLOCKLIST', N'BLOCKLIST', N'Visitors: the do-not-admit list and its alerts; removing a visitor''s details early.', 5);
INSERT INTO dbo.MST_Permission (PermissionCode, ModuleName, ActionName, Description, DisplayOrder, CreatedDate, IsActive, IsDeleted)
SELECT p.Code, N'VISITOR', p.Act, p.Descr, p.Ord, @now, 1, 0 FROM @perm p
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Permission x WHERE x.PermissionCode = p.Code);

-- Administrator (owner): all five. Operations Manager: all but the do-not-admit list (granted by exception).
-- Sales / Front desk: look and act. As the CRM kit did, by role code.
DECLARE @grant TABLE (RoleCode nvarchar(50), Code nvarchar(100));
INSERT INTO @grant SELECT N'ADMIN', Code FROM @perm;
INSERT INTO @grant SELECT N'MANAGER', Code FROM @perm WHERE Code <> N'VISITOR.BLOCKLIST';
INSERT INTO @grant VALUES (N'SALES', N'VISITOR.VIEW'), (N'SALES', N'VISITOR.EDIT');
INSERT INTO dbo.MAP_RolePermission (RoleId, PermissionId)
SELECT DISTINCT r.RoleId, p.PermissionId
FROM @grant g
JOIN dbo.MST_Role r ON r.RoleCode = g.RoleCode
JOIN dbo.MST_Permission p ON p.PermissionCode = g.Code
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RolePermission x WHERE x.RoleId = r.RoleId AND x.PermissionId = p.PermissionId);

-- 4. Menus (document 2): Operations > Visitors and Visitor Log; customer portal Visitors --------------
DECLARE @ops int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_SEC_OPERATIONS' AND IsDeleted = 0);
INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT @ops, N'ADM_VISITORS', N'Visitors', N'Visitors', N'/admin/visitors', N'ScanLine', 55,
       (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'VISITOR.VIEW'), 2, 1, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_VISITORS' AND IsDeleted = 0);
INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT @ops, N'ADM_VISITOR_LOG', N'Visitor Log', N'Visitor Log', N'/admin/visitors/log', N'History', 56,
       (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'VISITOR.VIEW'), 2, 1, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_VISITOR_LOG' AND IsDeleted = 0);

-- Both rows and the Operations band go to every staff role holding VISITOR.VIEW (this gives Sales / Front desk
-- the Operations band; the rollback takes it back).
INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT DISTINCT rp.RoleId, m.MenuId
FROM dbo.MAP_RolePermission rp
JOIN dbo.MST_Permission p ON p.PermissionId = rp.PermissionId AND p.PermissionCode = N'VISITOR.VIEW'
JOIN dbo.MST_Role r ON r.RoleId = rp.RoleId AND r.RoleCode <> N'CUSTOMER'
JOIN dbo.MST_Menu m ON m.MenuCode IN (N'ADM_VISITORS', N'ADM_VISITOR_LOG', N'ADM_SEC_OPERATIONS') AND m.IsDeleted = 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = rp.RoleId AND x.MenuId = m.MenuId);

-- Customer portal: Visitors, after My Bookings. No permission row: the API serves only the signed-in member's own.
INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT NULL, N'CUST_VISITORS', N'Visitors', N'Visitors', N'/visitors', N'UsersRound', 35, NULL, 1, 1, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'CUST_VISITORS' AND IsDeleted = 0);
INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT r.RoleId, m.MenuId
FROM dbo.MST_Role r
JOIN dbo.MST_Menu m ON m.MenuCode = N'CUST_VISITORS' AND m.IsDeleted = 0
WHERE r.RoleCode = N'CUSTOMER'
  AND NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = r.RoleId AND x.MenuId = m.MenuId);

COMMIT TRANSACTION;
PRINT 'Visitors migration applied.';
