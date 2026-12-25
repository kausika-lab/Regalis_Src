-- Documents module (Regalis_WorkSpace_Documents_Build_Document v2.0; kit deploy/documents).
-- Customer documents (what we need from you / what we have sent you), the virtual office hold, and our own company
-- document register with versions and the reminder ladder. Customer and company documents share no table (1.1).
--
-- Tables: the document's six (16) - MST_DocRequiredItem, TRN_CustomerDocument, TRN_DocumentVersion,
-- TRN_DocumentAccessLog, MST_CompanyDocument + TRN_CompanyDocumentVersion, TRN_DocumentReminder - plus
-- TRN_DocumentEvent (the customer history, 6.4), MST_DocCustomerPref (reminders off, hold released, complete
-- announced), MST_CompanyDocCategory (8.4), MST_DocTemplate (7.2) and MST_DocumentSetting (the settings tab).
-- Seeds: the lists of sections 9 and 10 as written (Open question 3), nine categories (figure 8.5), the six
-- send-back chips (12.2), four on-screen templates (Open question 7), seven permissions (14.3) and two menu rows.
-- Nothing existing is renamed, moved or changed. No triggers.
--
-- Idempotent; one transaction. ASCII only.
--   sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b -i 20261224120000_Documents.sql
-- Rollback: 20261224120000_Documents_Rollback.sql
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET NOCOUNT ON;
GO
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @now datetime2(3) = SYSUTCDATETIME();
-- Seeded list lines are "always on the list": a line added later on screen gets its real time, and existing
-- customers who joined before it see it only as a note on the admin screen (9.5).
DECLARE @seed datetime2(3) = '2000-01-01';

-- 1. Tables -------------------------------------------------------------------------------------------
IF OBJECT_ID(N'dbo.MST_DocRequiredItem', N'U') IS NULL
    CREATE TABLE dbo.MST_DocRequiredItem
    (
        RequiredItemId  int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_DocRequiredItem PRIMARY KEY,
        MembershipType  tinyint       NOT NULL,   -- 1 Cabin, 2 DedicatedDesk, 3 MonthlyPass, 4 VirtualOffice
        Side            tinyint       NOT NULL,   -- 1 the customer gives us (section 9), 2 we give them (section 10)
        Name            nvarchar(160) NOT NULL,
        HelpText        nvarchar(400) NULL,
        AppliesWhen     nvarchar(120) NULL,       -- null = everyone
        IsSensitive     bit           NOT NULL CONSTRAINT DF_DocReq_Sens DEFAULT 0,
        IssuedByUs      bit           NOT NULL CONSTRAINT DF_DocReq_Issued DEFAULT 0,   -- we send it, they return it signed
        IsDeclaration   bit           NOT NULL CONSTRAINT DF_DocReq_Decl DEFAULT 0,     -- a short form, not an upload (9.4)
        Kind            tinyint       NULL,       -- side 2: the send-screen kind (7.2)
        PurposeText     nvarchar(120) NULL,       -- side 2: "your contract with us" (3.4)
        IsHeld          bit           NOT NULL CONSTRAINT DF_DocReq_Held DEFAULT 0,     -- side 2: held for a virtual office (11)
        SortOrder       int           NOT NULL CONSTRAINT DF_DocReq_Sort DEFAULT 0,
        IsActive        bit           NOT NULL CONSTRAINT DF_DocReq_Active DEFAULT 1,
        CreatedUtc      datetime2(3)  NOT NULL,
        UpdatedUtc      datetime2(3)  NULL,
        UpdatedBy       bigint        NULL
    );

IF OBJECT_ID(N'dbo.TRN_CustomerDocument', N'U') IS NULL
    CREATE TABLE dbo.TRN_CustomerDocument
    (
        CustomerDocumentId  bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_CustomerDocument PRIMARY KEY,
        CustomerId          bigint        NOT NULL,
        RequiredItemId      int           NULL,
        Direction           tinyint       NOT NULL,   -- 1 FromCustomer, 2 ToCustomer
        State               tinyint       NOT NULL,   -- 1 NotSent 2 BeingChecked 3 Accepted 4 SentBack 5 NotApplicable 6 Held 7 Sent 8 Withdrawn
        Kind                tinyint       NULL,       -- ToCustomer: 1 agreement .. 8 something else
        Title               nvarchar(160) NULL,       -- ToCustomer, or a line not on a list
        CustomerNote        nvarchar(300) NULL,
        ExpectsReturn       bit           NOT NULL CONSTRAINT DF_CustDoc_Exp DEFAULT 0,
        ReturnForDocumentId bigint        NULL,       -- FromCustomer line created by "we expect it signed and returned"
        CompanyDocumentId   bigint        NULL,       -- ToCustomer copy referenced from our own documents (10.2)
        CurrentVersionId    bigint        NULL,
        AcceptedVersionId   bigint        NULL,       -- stays until a replacement is accepted (12.3)
        DeclarationText     nvarchar(1000) NULL,
        AcceptedDeclaration nvarchar(1000) NULL,
        RejectionReason     nvarchar(500) NULL,
        NotApplicableReason nvarchar(200) NULL,
        CheckedBy           bigint        NULL,
        CheckedUtc          datetime2(3)  NULL,
        AcceptedBy          bigint        NULL,
        AcceptedUtc         datetime2(3)  NULL,
        SentBy              bigint        NULL,
        SentUtc             datetime2(3)  NULL,
        FirstOpenedUtc      datetime2(3)  NULL,
        ReleasedEarlyBy     bigint        NULL,
        ReleasedEarlyReason nvarchar(500) NULL,
        ReleasedEarlyUtc    datetime2(3)  NULL,
        CreatedUtc          datetime2(3)  NOT NULL,
        UpdatedUtc          datetime2(3)  NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_CustomerDocument_Customer')
    CREATE INDEX IX_TRN_CustomerDocument_Customer ON dbo.TRN_CustomerDocument (CustomerId, Direction);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_CustomerDocument_State')
    CREATE INDEX IX_TRN_CustomerDocument_State ON dbo.TRN_CustomerDocument (State);

IF OBJECT_ID(N'dbo.TRN_DocumentVersion', N'U') IS NULL
    CREATE TABLE dbo.TRN_DocumentVersion
    (
        VersionId           bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_DocumentVersion PRIMARY KEY,
        CustomerDocumentId  bigint        NOT NULL,
        FileName            nvarchar(260) NOT NULL,   -- shown to people, never a path (15)
        StoredName          nvarchar(80)  NOT NULL,   -- a GUID on disk
        ContentType         nvarchar(120) NOT NULL,
        SizeBytes           bigint        NOT NULL,
        PageCount           int           NULL,
        ThumbStoredName     nvarchar(80)  NULL,
        ScanState           tinyint       NOT NULL,   -- 1 scanned clean, 2 no scanner on this server
        UploadedByUserId    bigint        NOT NULL,
        UploadedByStaff     bit           NOT NULL CONSTRAINT DF_DocVer_Staff DEFAULT 0,   -- "uploaded by Regalis on your behalf"
        UploadedUtc         datetime2(3)  NOT NULL,
        IsSuperseded        bit           NOT NULL CONSTRAINT DF_DocVer_Sup DEFAULT 0,
        DestroyedUtc        datetime2(3)  NULL        -- retention (15.1): the file is gone, the row stays
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_DocumentVersion_Doc')
    CREATE INDEX IX_TRN_DocumentVersion_Doc ON dbo.TRN_DocumentVersion (CustomerDocumentId);

IF OBJECT_ID(N'dbo.TRN_DocumentAccessLog', N'U') IS NULL
    CREATE TABLE dbo.TRN_DocumentAccessLog
    (
        AccessLogId         bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_DocumentAccessLog PRIMARY KEY,
        CustomerDocumentId  bigint        NULL,
        VersionId           bigint        NULL,
        CompanyDocumentId   bigint        NULL,
        CompanyVersionId    bigint        NULL,
        UserId              bigint        NOT NULL,
        IsCustomer          bit           NOT NULL,
        Action              tinyint       NOT NULL,   -- 1 link minted, 2 viewed, 3 downloaded, 4 in a zip
        AccessUtc           datetime2(3)  NOT NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_DocumentAccessLog_Doc')
    CREATE INDEX IX_TRN_DocumentAccessLog_Doc ON dbo.TRN_DocumentAccessLog (CustomerDocumentId);

IF OBJECT_ID(N'dbo.MST_CompanyDocCategory', N'U') IS NULL
    CREATE TABLE dbo.MST_CompanyDocCategory
    (
        CategoryId      int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_CompanyDocCategory PRIMARY KEY,
        Name            nvarchar(80)  NOT NULL,
        Visibility      tinyint       NOT NULL,   -- 1 anyone with the tab, 2 managers and the owner, 3 the owner alone
        ReminderOffsets nvarchar(60)  NULL,       -- "90,60,30,7"; null = no reminders
        WeeklyAfter     bit           NOT NULL CONSTRAINT DF_CoCat_Weekly DEFAULT 0,
        NeverExpires    bit           NOT NULL CONSTRAINT DF_CoCat_Never DEFAULT 0,
        DefaultTeam     nvarchar(60)  NULL,
        SortOrder       int           NOT NULL CONSTRAINT DF_CoCat_Sort DEFAULT 0,
        CreatedUtc      datetime2(3)  NOT NULL
    );

IF OBJECT_ID(N'dbo.MST_CompanyDocument', N'U') IS NULL
    CREATE TABLE dbo.MST_CompanyDocument
    (
        CompanyDocumentId   bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_CompanyDocument PRIMARY KEY,
        CategoryId          int           NOT NULL,
        Name                nvarchar(160) NOT NULL,
        Issuer              nvarchar(160) NULL,
        ResponsibleTeam     nvarchar(60)  NULL,
        Visibility          tinyint       NULL,       -- null = the category's
        ReminderOffsets     nvarchar(60)  NULL,       -- null = the category's
        NeverExpires        bit           NULL,       -- null = the category's
        RenewalCycleMonths  int           NULL,
        CurrentVersionId    bigint        NULL,
        ArchivedUtc         datetime2(3)  NULL,
        ArchivedBy          bigint        NULL,
        ArchiveReason       nvarchar(300) NULL,
        CreatedUtc          datetime2(3)  NOT NULL,
        CreatedBy           bigint        NULL
    );

IF OBJECT_ID(N'dbo.TRN_CompanyDocumentVersion', N'U') IS NULL
    CREATE TABLE dbo.TRN_CompanyDocumentVersion
    (
        CompanyVersionId    bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_CompanyDocumentVersion PRIMARY KEY,
        CompanyDocumentId   bigint        NOT NULL,
        DocNumber           nvarchar(80)  NULL,
        IssuedOn            date          NULL,
        ExpiresOn           date          NULL,
        FileName            nvarchar(260) NOT NULL,
        StoredName          nvarchar(80)  NOT NULL,
        ContentType         nvarchar(120) NOT NULL,
        SizeBytes           bigint        NOT NULL,
        PageCount           int           NULL,
        Note                nvarchar(300) NULL,
        UploadedBy          bigint        NOT NULL,
        UploadedUtc         datetime2(3)  NOT NULL,
        IsSuperseded        bit           NOT NULL CONSTRAINT DF_CoVer_Sup DEFAULT 0
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_CompanyDocumentVersion_Doc')
    CREATE INDEX IX_TRN_CompanyDocumentVersion_Doc ON dbo.TRN_CompanyDocumentVersion (CompanyDocumentId);

IF OBJECT_ID(N'dbo.TRN_DocumentReminder', N'U') IS NULL
    CREATE TABLE dbo.TRN_DocumentReminder
    (
        ReminderId          bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_DocumentReminder PRIMARY KEY,
        Scope               tinyint       NOT NULL,   -- 1 customer weekly, 2 complete, 3 hold released, 4 admin uploads waiting,
                                                      -- 5 company ladder, 6 company weekly overdue, 7 monday digest
        CustomerId          bigint        NULL,
        CompanyDocumentId   bigint        NULL,
        CompanyVersionId    bigint        NULL,
        OffsetDays          int           NULL,
        DueDate             date          NOT NULL,
        SentUtc             datetime2(3)  NOT NULL,
        Recipients          nvarchar(600) NULL,
        Note                nvarchar(600) NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_DocumentReminder_Key')
    CREATE INDEX IX_TRN_DocumentReminder_Key ON dbo.TRN_DocumentReminder (Scope, DueDate);

IF OBJECT_ID(N'dbo.TRN_DocumentEvent', N'U') IS NULL
    CREATE TABLE dbo.TRN_DocumentEvent
    (
        EventId             bigint IDENTITY(1,1) NOT NULL CONSTRAINT PK_TRN_DocumentEvent PRIMARY KEY,
        CustomerId          bigint        NULL,
        CustomerDocumentId  bigint        NULL,
        CompanyDocumentId   bigint        NULL,
        Kind                nvarchar(40)  NOT NULL,
        Text                nvarchar(600) NOT NULL,
        ByUserId            bigint        NULL,
        ByLabel             nvarchar(120) NULL,
        ByCustomer          bit           NOT NULL CONSTRAINT DF_DocEvt_Cust DEFAULT 0,
        EventUtc            datetime2(3)  NOT NULL
    );
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'IX_TRN_DocumentEvent_Customer')
    CREATE INDEX IX_TRN_DocumentEvent_Customer ON dbo.TRN_DocumentEvent (CustomerId, EventUtc);

IF OBJECT_ID(N'dbo.MST_DocCustomerPref', N'U') IS NULL
    CREATE TABLE dbo.MST_DocCustomerPref
    (
        CustomerId           bigint        NOT NULL CONSTRAINT PK_MST_DocCustomerPref PRIMARY KEY,
        RemindersOff         bit           NOT NULL CONSTRAINT DF_DocPref_Off DEFAULT 0,
        HoldReleasedUtc      datetime2(3)  NULL,
        HoldReleasedEarly    bit           NOT NULL CONSTRAINT DF_DocPref_Early DEFAULT 0,
        CompleteNotifiedUtc  datetime2(3)  NULL,
        UpdatedUtc           datetime2(3)  NOT NULL
    );

IF OBJECT_ID(N'dbo.MST_DocTemplate', N'U') IS NULL
    CREATE TABLE dbo.MST_DocTemplate
    (
        TemplateId  int IDENTITY(1,1) NOT NULL CONSTRAINT PK_MST_DocTemplate PRIMARY KEY,
        Kind        tinyint        NOT NULL,
        Name        nvarchar(120)  NOT NULL,
        Title       nvarchar(160)  NOT NULL,
        Body        nvarchar(max)  NOT NULL,
        IsActive    bit            NOT NULL CONSTRAINT DF_DocTpl_Active DEFAULT 1,
        UpdatedUtc  datetime2(3)   NOT NULL,
        UpdatedBy   bigint         NULL
    );

IF OBJECT_ID(N'dbo.MST_DocumentSetting', N'U') IS NULL
    CREATE TABLE dbo.MST_DocumentSetting
    (
        SettingKey    nvarchar(80)   NOT NULL CONSTRAINT PK_MST_DocumentSetting PRIMARY KEY,
        SettingValue  nvarchar(1000) NULL,
        UpdatedBy     bigint         NULL,
        UpdatedUtc    datetime2(3)   NOT NULL
    );

-- 2. The lists (sections 9 and 10), seeded once ------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM dbo.MST_DocRequiredItem)
BEGIN
    INSERT INTO dbo.MST_DocRequiredItem (MembershipType, Side, Name, HelpText, AppliesWhen, IsSensitive, IssuedByUs, IsDeclaration, Kind, PurposeText, IsHeld, SortOrder, CreatedUtc)
    VALUES
    -- 9.1 Cabin and private office
    (1, 1, N'Certificate of Incorporation', N'The certificate issued by the Registrar of Companies. One page, usually a PDF.', N'Private limited and LLP', 0, 0, 0, NULL, NULL, 0, 10, @seed),
    (1, 1, N'Partnership deed, or a proprietorship declaration', N'The signed deed, or a one-page declaration if you trade on your own.', N'Partnerships and sole proprietors only', 0, 0, 0, NULL, NULL, 0, 20, @seed),
    (1, 1, N'Company PAN', N'The PAN card of the company, not of a director.', NULL, 1, 0, 0, NULL, NULL, 0, 30, @seed),
    (1, 1, N'GST registration certificate', N'Form REG-06, usually one page with the GSTIN at the top.', N'Anyone registered for GST', 0, 0, 0, NULL, NULL, 0, 40, @seed),
    (1, 1, N'Authorised signatory - Aadhaar', N'Front and back. A clear phone photograph is fine.', NULL, 1, 0, 0, NULL, NULL, 0, 50, @seed),
    (1, 1, N'Authorised signatory - PAN', N'The PAN card of the person who signs for the company.', NULL, 1, 0, 0, NULL, NULL, 0, 60, @seed),
    (1, 1, N'Company address proof - a bank statement or a utility bill', N'From the last three months, in the company''s name.', NULL, 0, 0, 0, NULL, NULL, 0, 70, @seed),
    (1, 1, N'List of people who will use the cabin, with mobile numbers', N'Names and mobile numbers. A typed list or a photograph of a handwritten one is fine.', NULL, 0, 0, 0, NULL, NULL, 0, 80, @seed),
    (1, 1, N'Service agreement - signed copy', N'We send you the agreement. Print it, sign it, and send the scan or a photograph back here.', NULL, 0, 1, 0, NULL, NULL, 0, 90, @seed),
    -- 9.2 Dedicated desk
    (2, 1, N'Aadhaar or passport of the member', N'Front and back. A clear phone photograph is fine.', NULL, 1, 0, 0, NULL, NULL, 0, 10, @seed),
    (2, 1, N'PAN', N'Needed when your invoices go to a company.', N'Anyone whose invoices go to a company', 1, 0, 0, NULL, NULL, 0, 20, @seed),
    (2, 1, N'Photograph', N'A plain passport-style photograph. Used on the desk list and nowhere else.', NULL, 1, 0, 0, NULL, NULL, 0, 30, @seed),
    (2, 1, N'Service agreement - signed copy', N'We send you the agreement. Print it, sign it, and send the scan or a photograph back here.', NULL, 0, 1, 0, NULL, NULL, 0, 40, @seed),
    -- 9.3 Hot desk and monthly pass (Open question 6: two items; a day pass asks for nothing)
    (3, 1, N'Aadhaar or passport of the member', N'Front and back. A clear phone photograph is fine.', NULL, 1, 0, 0, NULL, NULL, 0, 10, @seed),
    (3, 1, N'Photograph', N'A plain passport-style photograph.', N'Monthly pass only', 1, 0, 0, NULL, NULL, 0, 20, @seed),
    (3, 1, N'Service agreement - signed copy', N'We send you the agreement. Print it, sign it, and send the scan or a photograph back here.', N'Monthly pass only', 0, 1, 0, NULL, NULL, 0, 30, @seed),
    -- 9.4 Virtual office (and the tenth: a declaration, not an upload)
    (4, 1, N'Certificate of Incorporation, or LLP incorporation, or name-approval letter', N'Proves the entity exists, or is about to.', NULL, 0, 0, 0, NULL, NULL, 0, 10, @seed),
    (4, 1, N'MOA and AOA, or the LLP agreement', N'The constitution of the entity.', NULL, 0, 0, 0, NULL, NULL, 0, 20, @seed),
    (4, 1, N'Company PAN', N'The PAN card of the company, not of a director.', NULL, 1, 0, 0, NULL, NULL, 0, 30, @seed),
    (4, 1, N'Director or designated partner - Aadhaar', N'The person behind the entity. Front and back.', NULL, 1, 0, 0, NULL, NULL, 0, 40, @seed),
    (4, 1, N'Director or designated partner - PAN', N'The PAN card of the same person.', NULL, 1, 0, 0, NULL, NULL, 0, 50, @seed),
    (4, 1, N'Passport photograph of that person', N'Asked for on the GST forms.', NULL, 1, 0, 0, NULL, NULL, 0, 60, @seed),
    (4, 1, N'Board resolution or authorisation letter, on your letterhead', N'Names who may use the address and receive notices there.', NULL, 0, 0, 0, NULL, NULL, 0, 70, @seed),
    (4, 1, N'Specimen signature of that person', N'The officer compares it against the forms.', NULL, 0, 0, 0, NULL, NULL, 0, 80, @seed),
    (4, 1, N'Virtual office agreement - signed copy', N'We send you the agreement. Print it, sign it, and send the scan or a photograph back here.', NULL, 0, 1, 0, NULL, NULL, 0, 90, @seed),
    (4, 1, N'What the address will be used for', N'A one-line declaration: GST registration, company registration, mail handling, or more than one.', NULL, 0, 0, 1, NULL, NULL, 0, 100, @seed),
    -- 10 What Regalis gives them (Kind: 1 agreement, 2 NOC, 3 rent agreement, 4 utility bill, 5 address proof letter,
    --    6 receipt, 7 welcome pack, 8 something else)
    (1, 2, N'Service agreement', NULL, NULL, 0, 0, 0, 1, N'your contract with us', 0, 10, @seed),
    (1, 2, N'Security deposit receipt', NULL, NULL, 0, 0, 0, 6, N'proof of your deposit', 0, 20, @seed),
    (1, 2, N'Address proof letter on letterhead', NULL, NULL, 0, 0, 0, 5, N'for your bank', 0, 30, @seed),
    (1, 2, N'Welcome letter with Wi-Fi details', NULL, NULL, 0, 0, 0, 7, N'getting started', 0, 40, @seed),
    (2, 2, N'Service agreement', NULL, NULL, 0, 0, 0, 1, N'your contract with us', 0, 10, @seed),
    (2, 2, N'Receipt', NULL, NULL, 0, 0, 0, 6, N'proof of payment', 0, 20, @seed),
    (2, 2, N'Welcome letter', NULL, NULL, 0, 0, 0, 7, N'getting started', 0, 30, @seed),
    (3, 2, N'Service agreement', NULL, NULL, 0, 0, 0, 1, N'your contract with us', 0, 10, @seed),
    (3, 2, N'Receipt', NULL, NULL, 0, 0, 0, 6, N'proof of payment', 0, 20, @seed),
    (4, 2, N'No-objection certificate', NULL, NULL, 0, 0, 0, 2, N'for your GST and company filings', 1, 10, @seed),
    (4, 2, N'Rent agreement in your name', NULL, NULL, 0, 0, 0, 3, N'the legal basis for the address', 1, 20, @seed),
    (4, 2, N'Electricity bill of the premises', NULL, NULL, 0, 0, 0, 4, N'proof the premises are real and occupied', 1, 30, @seed),
    (4, 2, N'Virtual office agreement', NULL, NULL, 0, 0, 0, 1, N'your contract with us', 0, 40, @seed),
    (4, 2, N'Mail handling instructions', NULL, NULL, 0, 0, 0, 8, N'how we handle your post', 0, 50, @seed);
END

-- 3. Company document categories (figure 8.5) ----------------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM dbo.MST_CompanyDocCategory)
    INSERT INTO dbo.MST_CompanyDocCategory (Name, Visibility, ReminderOffsets, WeeklyAfter, NeverExpires, DefaultTeam, SortOrder, CreatedUtc)
    VALUES
    (N'Company & statutory', 1, NULL, 0, 1, N'Finance', 10, @now),
    (N'Tax', 2, NULL, 0, 1, N'Finance', 20, @now),
    (N'Licences & permits', 1, N'90,60,30,7', 1, 0, N'Operations', 30, @now),
    (N'Property', 2, N'180,90,60', 0, 0, N'Operations', 40, @now),
    (N'Insurance', 2, N'60,30,7', 1, 0, N'Finance', 50, @now),
    (N'People & payroll', 3, N'30', 0, 0, N'Finance', 60, @now),
    (N'Vendors & contracts', 2, N'90,30', 0, 0, N'Operations', 70, @now),
    (N'Banking & finance', 3, NULL, 0, 0, N'Finance', 80, @now),
    (N'Brand & digital', 1, N'60,30,7', 0, 0, N'Operations', 90, @now);

-- 4. Templates (7.2; Open question 7: on-screen templates). Starter wording, editable on the Settings tab. -------
IF NOT EXISTS (SELECT 1 FROM dbo.MST_DocTemplate)
    INSERT INTO dbo.MST_DocTemplate (Kind, Name, Title, Body, UpdatedUtc)
    VALUES
    (2, N'No-objection certificate', N'No-objection certificate',
     N'Date: {{Today}}' + CHAR(10) + CHAR(10) + N'To whom it may concern' + CHAR(10) + CHAR(10) +
     N'{{CentreName}} has no objection to {{CompanyName}} using the premises at {{CentreAddress}} as its registered place of business, under the {{Membership}} agreement that started on {{StartDate}}.' + CHAR(10) + CHAR(10) +
     N'This certificate is issued at the request of {{CompanyName}} for its GST and company registration filings.', @now),
    (3, N'Rent agreement', N'Rent agreement',
     N'Date: {{Today}}' + CHAR(10) + CHAR(10) +
     N'This agreement is between {{CentreName}}, {{CentreAddress}}, and {{CompanyName}}, {{CustomerAddress}}.' + CHAR(10) + CHAR(10) +
     N'{{CentreName}} allows {{CompanyName}} to use the premises at {{CentreAddress}} as its business address from {{StartDate}}, under its {{Membership}} membership.' + CHAR(10) + CHAR(10) +
     N'Check this wording with your advisor before it is used.', @now),
    (1, N'Virtual office agreement', N'Virtual office agreement',
     N'Date: {{Today}}' + CHAR(10) + CHAR(10) +
     N'This agreement is between {{CentreName}}, {{CentreAddress}}, and {{CompanyName}}, {{CustomerAddress}}, for a {{Membership}} membership starting on {{StartDate}}.' + CHAR(10) + CHAR(10) +
     N'Please print, sign on the last page, and upload the signed copy in your Regalis documents.' + CHAR(10) + CHAR(10) +
     N'Check this wording with your advisor before it is used.', @now),
    (5, N'Address proof letter', N'Address proof letter',
     N'Date: {{Today}}' + CHAR(10) + CHAR(10) + N'To whom it may concern' + CHAR(10) + CHAR(10) +
     N'This is to confirm that {{CompanyName}} operates from {{CentreAddress}} under a {{Membership}} membership with {{CentreName}} since {{StartDate}}.' + CHAR(10) + CHAR(10) +
     N'This letter is issued at the request of {{CompanyName}}.', @now);

-- 5. Settings (the Settings tab; defaults are the document's "Built as" values) ---------------------------
DECLARE @set TABLE (K nvarchar(80), V nvarchar(1000));
INSERT INTO @set VALUES
 (N'retention.years', N'7'),
 (N'link.minutes', N'10'),
 (N'file.maxMb', N'25'),
 (N'remind.customer.on', N'true'), (N'remind.customer.hourIst', N'9'),
 (N'msg.sent.on', N'true'), (N'msg.sentBack.on', N'true'), (N'msg.complete.on', N'true'), (N'msg.released.on', N'true'),
 (N'remind.admin.on', N'true'), (N'remind.admin.hourIst', N'10'), (N'remind.admin.workingDays', N'Mon,Tue,Wed,Thu,Fri,Sat'),
 (N'remind.company.on', N'true'), (N'remind.company.hourIst', N'9'), (N'company.ownerAfterDays', N'28'), (N'company.expiringDays', N'60'),
 (N'digest.on', N'true'),
 (N'team.Operations', N''), (N'team.Finance', N''), (N'owner.emails', N''),
 (N'scan.mode', N'auto'),
 (N'chip.1', N'Not readable|The number at the top is not readable in this photograph. Please take it again in better light, or send the PDF if you have one.'),
 (N'chip.2', N'Wrong document|This is not the document we asked for. Please send the one named on this line; the grey text under it says what it usually looks like.'),
 (N'chip.3', N'Expired|This document is out of date. An address proof has to be from the last three months.'),
 (N'chip.4', N'Name does not match|The name on this document is not the name on your account. Please send the one in the company''s name, or tell us which is right and we will change our records.'),
 (N'chip.5', N'Page missing|A page is missing from this upload. Please send every page, front and back where there is one.'),
 (N'chip.6', N'Not signed|This copy is not signed. Please sign where marked and send the scan or a photograph back here.');
INSERT INTO dbo.MST_DocumentSetting (SettingKey, SettingValue, UpdatedBy, UpdatedUtc)
SELECT s.K, s.V, NULL, @now FROM @set s
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_DocumentSetting x WHERE x.SettingKey = s.K);

-- 6. Permissions (14.3) --------------------------------------------------------------------------------
DECLARE @perm TABLE (Code nvarchar(100), Act nvarchar(50), Descr nvarchar(400), Ord int);
INSERT INTO @perm VALUES
 (N'DOC.VIEW', N'VIEW', N'Documents: see customers and open ordinary customer documents.', 1),
 (N'DOC.CHECK', N'CHECK', N'Documents: accept and send back customer uploads, upload for a customer, mark a line does not apply.', 2),
 (N'DOC.SENSITIVE', N'SENSITIVE', N'Documents: open Aadhaar, PAN, passports and photographs.', 3),
 (N'DOC.SEND', N'SEND', N'Documents: send a document to a customer.', 4),
 (N'DOC.RELEASE', N'RELEASE', N'Documents: release held virtual office documents early.', 5),
 (N'DOC.OWN', N'OWN', N'Documents: our own documents (the company register).', 6),
 (N'DOC.SETTINGS', N'SETTINGS', N'Documents: required lists, reminders, file rules, templates; owner-only company documents.', 7);
INSERT INTO dbo.MST_Permission (PermissionCode, ModuleName, ActionName, Description, DisplayOrder, CreatedDate, IsActive, IsDeleted)
SELECT p.Code, N'DOC', p.Act, p.Descr, p.Ord, @now, 1, 0 FROM @perm p
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Permission x WHERE x.PermissionCode = p.Code);

-- Owner = ADMIN, manager = MANAGER, front desk = SALES. DOC.VIEW to every staff role ("everyone in the admin portal").
DECLARE @grant TABLE (RoleCode nvarchar(50), Code nvarchar(100));
INSERT INTO @grant SELECT N'ADMIN', Code FROM @perm;
INSERT INTO @grant SELECT N'MANAGER', Code FROM @perm WHERE Code <> N'DOC.SETTINGS';
INSERT INTO @grant VALUES (N'SALES', N'DOC.VIEW'), (N'SALES', N'DOC.CHECK');
INSERT INTO @grant SELECT r.RoleCode, N'DOC.VIEW' FROM dbo.MST_Role r
 WHERE r.RoleCode NOT IN (N'CUSTOMER', N'ADMIN', N'MANAGER', N'SALES') AND r.IsDeleted = 0;
INSERT INTO dbo.MAP_RolePermission (RoleId, PermissionId)
SELECT DISTINCT r.RoleId, p.PermissionId
FROM @grant g
JOIN dbo.MST_Role r ON r.RoleCode = g.RoleCode
JOIN dbo.MST_Permission p ON p.PermissionCode = g.Code
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RolePermission x WHERE x.RoleId = r.RoleId AND x.PermissionId = p.PermissionId);

-- 7. Menus (2.1, 2.2): one item in each sidebar ----------------------------------------------------------
DECLARE @ops int = (SELECT MenuId FROM dbo.MST_Menu WHERE MenuCode = N'ADM_SEC_OPERATIONS' AND IsDeleted = 0);
INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT @ops, N'ADM_DOCUMENTS', N'Documents', N'Documents', N'/admin/documents', N'FileText', 57,
       (SELECT PermissionId FROM dbo.MST_Permission WHERE PermissionCode = N'DOC.VIEW'), 2, 1, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'ADM_DOCUMENTS' AND IsDeleted = 0);

INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT DISTINCT rp.RoleId, m.MenuId
FROM dbo.MAP_RolePermission rp
JOIN dbo.MST_Permission p ON p.PermissionId = rp.PermissionId AND p.PermissionCode = N'DOC.VIEW'
JOIN dbo.MST_Role r ON r.RoleId = rp.RoleId AND r.RoleCode <> N'CUSTOMER'
JOIN dbo.MST_Menu m ON m.MenuCode IN (N'ADM_DOCUMENTS', N'ADM_SEC_OPERATIONS') AND m.IsDeleted = 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = rp.RoleId AND x.MenuId = m.MenuId);

-- Customer portal: Documents, after Invoices. No permission row: the API serves only the signed-in customer's own.
INSERT INTO dbo.MST_Menu (ParentMenuId, MenuCode, MenuName, DisplayName, Route, Icon, DisplayOrder, PermissionId, PortalType, MenuLevel, IsVisible, CreatedDate, IsActive, IsDeleted)
SELECT NULL, N'CUST_DOCUMENTS', N'Documents', N'Documents', N'/documents', N'FileText', 72, NULL, 1, 1, 1, @now, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM dbo.MST_Menu WHERE MenuCode = N'CUST_DOCUMENTS' AND IsDeleted = 0);
INSERT INTO dbo.MAP_RoleMenu (RoleId, MenuId)
SELECT r.RoleId, m.MenuId
FROM dbo.MST_Role r
JOIN dbo.MST_Menu m ON m.MenuCode = N'CUST_DOCUMENTS' AND m.IsDeleted = 0
WHERE r.RoleCode = N'CUSTOMER'
  AND NOT EXISTS (SELECT 1 FROM dbo.MAP_RoleMenu x WHERE x.RoleId = r.RoleId AND x.MenuId = m.MenuId);

COMMIT TRANSACTION;
PRINT 'Documents migration applied.';
