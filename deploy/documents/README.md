# Documents (24-25 Dec 2026)

Built from `Regalis_WorkSpace_Documents_Build_Document.docx` (repository root, not committed). The user asked for the
whole module: all seven build stages of section 21, the document's own "Built as" answers to its open questions, and
customer messages by email, in-app notice and a WhatsApp click-to-chat link. Local Dev only.

One sidebar item in each portal:

- **Customer portal, Documents** (`/documents`): what we need from you (the list for what they took, with an upload
  slot on every line), what we have sent you (Open and Download on every row), the amber count in the sidebar, and
  for a virtual office the hold on the no-objection certificate, rent agreement and electricity bill.
- **Admin portal, Operations > Documents** (`/admin/documents`): four tabs - Customer documents, Our own documents,
  Required lists, Settings - plus one customer, Send a document and one company document.

## Decisions (user, before the build)

| Question | Answer |
|---|---|
| How much | All 7 stages |
| Open questions (section 22) | The document's defaults: 7 years then identity papers destroyed; build private storage; seed the section 9 lists, editable; DOC.SENSITIVE for manager and owner; one shared electricity bill referenced; hot desk 2-item list, day pass nothing; templates on screen |
| Customer messages | Email + in-app notice + wa.me link (no WhatsApp/SMS provider) |
| Where | Local Dev, branch DHK/Documents |

## Decisions taken while building (the document was silent or could not be followed literally)

1. **Routes.** Customer pages are `/documents` and `/documents/:key` (with a `/portal/documents` redirect), because
   every other customer page lives at the root (`/visitors`, `/wifi`). Admin routes are as in section 2.2.
2. **Twelve tables, not six.** The six of section 16, plus history (events), per-customer preferences (reminders
   off, hold released), company categories, templates and a settings table, as other kits do. Customer and company
   documents still share no table.
3. **What a customer "took"** (section 2.3) is read from what exists: a monthly membership pass (active or awaiting
   payment, not past its last day) whose plan code starts `MEM-CABIN`, `MEM-DEDICATED`, `MEM-HOT` or `MEM-VIRTUAL`
   (editable on the Settings tab), or a cabin / desk / virtual office booked by the month (BillingMonths set),
   confirmed or checked in, not ended. Day passes give no list.
4. **The list is generated, not stored** (16.4). A line's key is `i<item>` before anything exists and `d<document>`
   once a row exists. The union of two lists asks for a line once (by name).
5. **Counting.** "x of y" counts accepted and does-not-apply lines. The badge counts not sent + sent back.
6. **A line added to a list after a customer joined** is not asked of them (9.5); their admin page shows it with
   "Ask for it" (16.4 vs 9.5 reconciled this way).
7. **Replacing an accepted copy** keeps the accepted version (AcceptedVersionId) until the new one is accepted.
8. **The hold.** Released per customer, all at once: automatically inside the accept that completes the list
   (and by a 5-minute safety-net job), or early by DOC.RELEASE with a typed reason. Sending a held kind (NOC, rent
   agreement, utility bill) to a virtual office customer whose list is incomplete saves it Held, unless a manager
   gives a release reason - that is an early release.
9. **In-app notices** use category Announcement so the existing customer-notification email job does not email
   them a second time; this module sends its own email (a link, never the file) when "Tell them by email" is on.
10. **Previews.** No PDF rasteriser is available on the server, so a PDF shows its page count and an icon; images get
    a thumbnail (System.Drawing); a HEIC gets a preview only when the browser can make a JPEG of it (Safari).
11. **Virus scan** uses Windows Defender (`MpCmdRun.exe`) when present; otherwise the version is recorded
    "not scanned" (setting `scan.mode`).
12. **Company document visibility** levels 1 and 2 both need DOC.OWN (the tab itself); level 3 (owner alone) needs
    DOC.SETTINGS and those rows are absent for everybody else (14.1).
13. **Reminder timing** where the document gives none: customer weekly on Monday from 09:00 IST; admin "uploads
    waiting" once a day from 10:00 IST, only for uploads older than the start of the previous working day
    (working days Mon-Sat, setting `remind.admin.workingDays`); company ladder from 09:00 IST. A company reminder
    goes to the team's addresses (`team.<name>`), or to everyone with DOC.OWN when the team has none; the owner is
    `owner.emails`, or everyone with DOC.SETTINGS.
14. **Retention.** Identity files (lines marked restricted) of a former customer are destroyed `retention.years`
    after their last membership ended; rows, history and access log stay. A customer with no membership ever
    recorded is never destroyed (nothing says when they left). "Documents Regalis issued: seven years, the same" is
    not acted on: nothing else is destroyed.
15. **Templates** (VO agreement, NOC, rent agreement, address proof letter) are starter wording, editable on the
    Settings tab, and marked "check with your advisor". The PDF is made with QuestPDF and must be opened before sending.
16. **Signed links**: HMAC-SHA256 with a key derived from `Jwt:SigningKey`, 10 minutes (setting), checked again
    when used (ownership for a customer, permissions from the database for staff). An expired or altered link
    answers 410 with a short page.

## Coverage, stage by stage

| Stage (section 21) | Built |
|---|---|
| 1 Data model, lists, Lists tab | Tables, 40 seeded lines (section 9 and 10), Required lists tab (add / edit / take off) |
| 2 Storage, upload, previews, links | Private folder `App_Data/uploads/documents` (outside wwwroot), GUID names, type sniffing, 25 MB, scan, thumbnails, signed links |
| 3 Customer portal (3, 4) | Screen 1 and 2: header, amber card, VO blue card, both lists, five states, rail cards, reminders switch, zip of everything, one document page |
| 4 Admin list, one customer, checking (5, 6, 12) | Four figures, ordered table, one customer: waiting card with Accept / Send back (six chips + required sentence), both directions, upload for them, does not apply, history |
| 5 Sending and templates (7) | Kind chips, line it answers, file / template / our own documents, expects return creates the return line, email / WhatsApp / keep a copy |
| 6 VO hold and early release (11) | Held state, automatic release, Release early with reason, "Your no-objection certificate is ready" |
| 7 Reminders (13) and our own documents (8) | Weekly customer reminder naming items, complete message, admin uploads waiting, register with five figures, versions / renew, archive / restore, owner delete, ladder, weekly overdue, Monday digest, Email this list |

## Database: `db/migrations/20261224120000_Documents.sql` (+ `_Rollback.sql`)

One transaction, idempotent. Tables: `MST_DocRequiredItem`, `TRN_CustomerDocument`, `TRN_DocumentVersion`,
`TRN_DocumentAccessLog`, `MST_CompanyDocCategory`, `MST_CompanyDocument`, `TRN_CompanyDocumentVersion`,
`TRN_DocumentReminder`, `TRN_DocumentEvent`, `MST_DocCustomerPref`, `MST_DocTemplate`, `MST_DocumentSetting`.
Seeds: 40 list lines, 9 categories, 4 templates, 27 settings.

Permissions (14.3): `DOC.VIEW`, `DOC.CHECK`, `DOC.SENSITIVE`, `DOC.SEND`, `DOC.RELEASE`, `DOC.OWN`, `DOC.SETTINGS`.
ADMIN all; MANAGER all but DOC.SETTINGS; SALES (front desk) VIEW + CHECK; FINANCE, SUPPORT, HOUSEKEEPING,
ACCOUNTANT, AUDITOR VIEW. Menus: `ADM_DOCUMENTS` (Operations, `/admin/documents`, DOC.VIEW) and `CUST_DOCUMENTS`
(`/documents`, CUSTOMER role). Permissions are in the token: sign out and in after the migration.
No triggers.

## API

- Customer `api/portal/documents`: `GET` overview, `GET badge`, `GET lines/{key}`, `POST lines/{key}/upload`
  (multipart `file`, optional `preview`), `POST lines/{key}/declare`, `POST {id}/link?mode=view|download|thumb`,
  `GET zip`, `PUT reminders`. No customer id is taken anywhere.
- Admin `api/admin/documents`: `customers`, `customers/{id}`, `customers/{id}/lines/{key}` (+ `/upload`,
  `/not-applicable`, `/applies-again`, `/ask`), `{id}/accept`, `{id}/reject`, `chips`, `{id}/link`,
  `customers/{id}/send` (context), `templates/{id}/draft`, `send` (multipart `data` JSON + `file`), `{id}/resend`,
  `customers/{id}/release`, `lists`, `settings`, `templates`, `categories`.
- Own documents `api/admin/documents/own`: register, `{id}`, create (multipart), update, `{id}/renew`, `archive`,
  `restore`, `delete` (owner), `{id}/link`, `email-list`.
- Signed link `api/documents/file/{token}` (anonymous; the token is the permission).
- Refused files answer 413 (too big) or 415 (format) with the usual envelope.

## Files

- `backend/src/Regalis.Domain/Documents/DocumentEntities.cs` - enums and entities
- `backend/src/Regalis.Application/Documents/` - DTOs and the four service interfaces
- `backend/src/Regalis.Infrastructure/Persistence/Configurations/DocumentConfigurations.cs`
- `backend/src/Regalis.Infrastructure/Services/Documents/` - `DocumentEngine` (settings, memberships, list
  resolution, storage, links, messages, the hold), `DocumentWriter`, `DocumentPortalService`,
  `DocumentAdminService`, `DocumentPdf`, `CompanyDocumentService`, `DocumentFileService`, `DocumentJobs` (+ worker),
  `DocumentRegistration`
- `backend/src/Regalis.API/Controllers/DocumentsController.cs` - four controllers and the file filter
- `backend/existing-files.diff` - the one line in `DependencyInjection.cs`
- `frontend/assets/DocumentPages-DC1.js` - every screen; `frontend/apply.mjs` patches `index-DI5X4c9f.js`
  (routes, lazy chunks, sidebar badge) and `sw.js` (revision `documents-1`)
- `tests/smoke_documents.py`, `tests/ui_documents.py`

## Tests (25 Dec 2026, local Dev, mail to the SMTP sink on 127.0.0.1:2525)

- `smoke_documents.py` - **43/43**: menus and permissions, VO list and hold, badge, a held NOC the customer cannot
  open, an .exe refused (415), upload -> sent back (reason word for word, email) -> upload again -> accepted with
  name, signed links (own opens, no-store; another customer refused; altered link 410), restricted line (front desk
  cannot open or accept, still sees the row), finishing the list releases the NOC automatically and emails "ready"
  and "complete", our own documents add / renew / link / archive.
- `ui_documents.py` - **24/24**: every admin tab, one customer (accept from the card), Send (held warning), customer
  page (amber card, VO card, lists, sidebar badge), one document page, `/portal/documents` redirect; no script
  errors; no sideways scroll at 390 px on every page.
- Existing behaviour: all 186 parameterless admin GET endpoints answer the same status as before (the 2 that fail
  before, `/api/admin/items/serial-check` and `/api/calendar` without parameters, fail the same way).
- The company ladder was checked by hand: a document expiring in 5 days got its 7-day reminder from the job.

Run: `python -I deploy/documents/tests/smoke_documents.py` (env `REGALIS_API`, `DOC_MAIL_DIR`, `DOC_UPLOAD_ROOT`,
admin credentials) and `python -I deploy/documents/tests/ui_documents.py` (also `PYLIB`, `SHOTS_DIR`, `REGALIS_WEB`).

## Deploy order (when asked; not done)

1. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build.
2. Run `20261224120000_Documents.sql` with the new API.
3. Front end: `node deploy/documents/frontend/apply.mjs <frontend folder>`.
4. IIS: raise `requestLimits maxAllowedContentLength` to at least 60 MB on the API site (default 30 MB) so a 25 MB
   upload with its preview fits. Include `App_Data/uploads/documents` in the backup with the database (15).
5. Go-live checks: fill `team.Operations`, `team.Finance` and `owner.emails` on the Settings tab (otherwise company
   reminders go to everyone with DOC.OWN); check the plan-code prefixes; settle the retention period with an advisor;
   read the four templates; upload one file as a customer and open it.

## Rollback

`20261224120000_Documents_Rollback.sql` drops the twelve tables, the permissions and the menu rows. Files under
`App_Data/uploads/documents` stay on disk. Then put back the previous DLLs and front-end files.

## Not done / open

- PDF first-page images (no rasteriser on the server; page count and icon instead).
- WhatsApp is a click-to-chat link opened by staff; nothing is sent by a provider.
- Retention of "documents Regalis issued" (the document says "the same"; nothing is destroyed for them).
- The weekly customer reminder runs on Mondays only and was not run end to end (its sentence code is shared with the
  customer page); the admin "uploads waiting" notice was not run end to end either.

## 25 Dec 2026: Customer documents switched off (user request)

- Admin > Documents has no Customer documents tab; `/admin/documents`, `/admin/documents/customer/:id` and `/admin/documents/send` go to Our own documents (Required lists without DOC.OWN). Customer `/documents` pages go to the dashboard; the sidebar badge shows nothing. The old screens stay in `DocumentPages-DC1.js` as `...Off`, unused. sw revision `documents-2`.
- `db/migrations/20261225120000_DocumentsCustomerOff.sql` (+ `_Rollback.sql`): hides menu `CUST_DOCUMENTS`, sets `remind.customer.on` and `remind.admin.on` to `false`. Nothing deleted; the API endpoints are still there.
