# Visitor Management (14 Dec 2026)

Local Dev only. Not on UAT or production. Committed on branch DHK/Visitor, not pushed.

Built from `Regalis_WorkSpace_Visitor_Management_Build_Document.docx` (repository root, not committed).
All six build stages of the document are in this kit:

1. Data model and settings.
2. Door 1: the front desk types a visitor in; the reception "Today" screen.
3. The visit record with its timeline, the visitor log and the Excel export.
4. Door 2: a rotating QR code on a reception screen, the walk-in form on the visitor's phone, the pass page.
5. Door 4: members invite guests from the customer portal (cabins, desks, a visit to the member), with saved contacts.
6. Door 3: the attendee list of a meeting room booking.

Plus the 8 PM no-show job, the midnight close job, retention stripping and the do-not-admit list.

## Decisions (user, before the build)

- **No WhatsApp or SMS provider.** Members are told in the app (the existing Notifications; the existing
  customer-notification email job emails them when `Notifications.CustomerEmailEnabled` is on). Guests get an
  email when they have an address, and the member gets a WhatsApp click-to-chat link (`https://wa.me/91…`) to send
  from their own phone, as in the Wi-Fi kit. Sending goes through a small channel interface
  (`IVisitorMessageChannel`): a real provider can be added later under the key `whatsapp` without changing the
  services. The record only says what really happened: "email sent" / "email failed" from the mail server, and
  "WhatsApp link ready". Nothing is ever marked "delivered".
- **No outside visitor system** (no webhook, no API key).
- **Permissions:** `VISITOR.VIEW`, `VISITOR.EDIT`, `VISITOR.EXPORT`, `VISITOR.SETTINGS`, `VISITOR.BLOCKLIST`.
  ADMIN gets all five, MANAGER all but BLOCKLIST, SALES (the front desk on Dev) VIEW + EDIT.
- **Open questions answered with the document's "Built as" defaults:** details kept 12 months; photo and ID photo
  capture off (and not built); the desk can turn a visitor away with a reason; the do-not-admit list starts empty;
  "member in the building" comes from today's attendance check-in; the Wi-Fi line on the pass is "Ask at the desk".

## Decisions taken while building (the document was silent or could not be followed literally)

- **Pass numbers** restart every month (`V-0001`…) but must stay unique, so the visit stores month + sequence.
  Because a pass number is guessable, the admin pages and API use the visit id (`/admin/visitors/{id}`), and the
  visitor's pass page uses a random token (`/v/pass/{token}`). The pass page stops working at midnight IST.
- **Wrong, expired and unknown codes** all answer 410 with the same body ("This code has expired. Please scan the
  one on the reception screen again."); the page says "That code is not right" when four digits were typed.
  Ten wrong codes in five minutes from one phone (IP) lock it for 60 minutes: 429 "Please ask at the front desk."
  All three numbers are settings.
- **Live updates** on the Today screen use a long poll (`GET /api/admin/visitors/stream?since=`, answers within 25 s),
  which works through proxies with the normal bearer token.
- **"Read"** for a host message is the Notification's own read flag.
- **Do-not-admit alerts** go by email to every ADMIN and MANAGER and every holder of `VISITOR.BLOCKLIST`, at most
  once per number and door every 2 minutes, plus a row in the visitor events. Not an admin notification, because
  those are shown to every staff member. The visitor is only told "Please see the front desk"; the member is told
  "This invitation cannot be sent. Please call the front desk."
- **A complete attendee list** = the booker plus the names on the list reach the room's seats
  (`MST_Workspace.Capacity`). The flag and count live in a side table (`TRN_BookingAttendeeStatus`); `TRN_Booking`
  is not changed. More names than seats is saved with a warning, never refused.
- **Attendee reminders and the prompt** only apply to meeting room bookings made after the migration
  (`attendees.sinceUtc`), so existing customers are not reminded about old bookings. The reminder times are settings
  (`rooms.eveReminderAt` 18:00, `rooms.lateReminderHours` 2).
- **A no-show who turns up later** gets a new visit with a new pass; the old record keeps "Did not turn up".
  A visitor checked out by mistake can be checked back in the same day (the host is not messaged again).
- **An invited guest who scans the QR the same day** joins their invitation: the Expected visit moves to Waiting.
- **Waiting visits nobody checked in** (user decision, 14 Dec): at the close time (midnight) the job turns them away
  by itself: state Turned away, reason "Not checked in by end of day", a `closed_not_checked_in` event on the
  timeline recorded as the system (no user), and no message to anyone. The Today screen only ever lists today's
  Waiting visits, so nothing from an earlier day is left over. Departed and never-checked-out handling is unchanged.
- **"Delete my details" before the retention date** needs `VISITOR.BLOCKLIST` (the owner), like the list.
- **Photo, ID photo, cancel-if-empty and the standing cabin guest list** are shown in Settings as switches fixed
  off ("Fixed in this version"); their behaviour is not built.
- **Member notification preferences** do not exist in the app, so there is nothing to honour.

## Coverage, stage by stage

| Stage | Built |
|---|---|
| 1 Data | 10 new tables, 39 settings in `MST_VisitorSetting`, 5 permissions, 3 menu rows. |
| 2 Door 1 + Today | `/admin/visitors`: figures, Waiting / In the building (amber after 3 h) / Expected lists, meeting rooms with names missing, yesterday; Check in, Check out, Turn away (reason). `/admin/visitors/new`: mobile first, returning visitor filled in, do-not-admit warning, host search with where they sit and whether they are in, reason, now or later. Host told in the app. |
| 3 Record, log, export | `/admin/visitors/{id}`: details, timeline (every change with who and when), host messages with read state, earlier visits, invitation state; edit, message the host again, stop messages, add to the list, delete details. `/admin/visitors/log`: date, outcome, way in and text filters, figures, paging, Excel export `visitors-<from>-to-<to>.xlsx` (written to the audit log). |
| 4 Door 2 | `/admin/visitors/kiosk`: QR redrawn every 2 minutes, valid 15 minutes, 4-digit code under it, full-screen button. Phone: `/v` (type the code), `/v/{token}` (name, mobile, optional company/email, host by name only after 3 letters, five reasons), `/v/pass/{token}`. Nothing is stored on the phone. |
| 5 Door 4 | `/visitors`: here now, expected (WhatsApp link, send again, change, cancel), history with "Invite again", export. `/visitors/invite`: up to 6 guests, date up to 60 days ahead, from time and optional until, reason, desk note, WhatsApp link and/or email, saved contacts (8, can be hidden). Guest page `/i/{token}`: confirm, correct details, decline; the member is told. |
| 6 Door 3 | `/bookings/{id}/attendees` (and a "Who is coming" row on the booking page): booker, colleagues from the same company, guests, "same people as last time", seat warning, complete flag. Prompt once after a new meeting room booking. Reminders the evening before and 2 hours before when the list is short. Guests removed from the list get their visit cancelled. |
| Jobs | Every 30 s: 8 PM no-show (host told once), midnight close (inside -> Never checked out, leaving time blank; still Waiting -> Turned away "Not checked in by end of day", silently), attendee reminders. Daily after 02:00 IST: retention stripping (name becomes "Name removed", mobile/email/company cleared), old reception tokens swept, visit counts recalculated. |

## Database: `db/migrations/20261214120000_Visitors.sql` (+ `_Rollback.sql`)

One transaction, idempotent (applied twice on Dev). No triggers.

| Table | What |
|---|---|
| `MST_Visitor` | one row per person (mobile unique), opt-out, visit count |
| `TRN_VisitorVisit` | one row per visit: pass month/sequence/code, pass token, snapshot of name/mobile/company/email, host, booking, reason, state, way in, times, who checked in/out, desk note, reject reason |
| `TRN_VisitorEvent` | append-only timeline (and do-not-admit alerts) |
| `TRN_VisitorInvitation` | invitation link token, channel, email state, opened / confirmed / declined |
| `TRN_VisitorReceptionToken` | the rotating reception codes |
| `MST_VisitorDoNotAdmit` | the list (one live row per mobile; removals kept) |
| `TRN_BookingAttendee`, `TRN_BookingAttendeeStatus` | meeting room attendee list and its count / complete / prompted flags |
| `TRN_VisitorContactHidden` | contacts a member hid from their shortcuts |
| `MST_VisitorSetting` | the 39 settings |

Permissions `VISITOR.*` with grants as above; menus `ADM_VISITORS` (/admin/visitors) and `ADM_VISITOR_LOG`
(/admin/visitors/log) under Operations for roles holding `VISITOR.VIEW`, `CUST_VISITORS` (/visitors) for CUSTOMER.

## API

- `api/admin/visitors` (staff): `today`, `stream?since=`, `POST /`, `lookup?mobile=`, `hosts?q=`, `hosts/{memberId}`,
  `{id}`, `{id}/checkin|checkout|reject|resend|opt-out|strip`, `PATCH {id}`, `log`, `log/export` (EXPORT), `token`,
  `settings` GET/PUT (SETTINGS), `blocklist` GET/POST/DELETE (BLOCKLIST).
- `api/portal` (signed-in member): `visitors`, `visitors/contacts`, `DELETE visitors/contacts/{visitorId}`,
  `visitors/invite`, `PATCH visitors/{id}`, `visitors/{id}/cancel|resend`, `visitors/export`, `visitors/company-members`,
  `visitors/attendee-prompt`, `bookings/{id}/attendees` GET/PUT, `bookings/{id}/attendees/last`.
- `api` anonymous (no-store): `v/{token}`, `v/hosts?token=&q=`, `v/{token}/register`, `v/pass/{passToken}`,
  `i/{token}`, `i/{token}/confirm|correct|decline`.

## Files

- `backend/src/**` (11 new files): Domain `Visitors/VisitorEntities.cs`; Application `Visitors/VisitorDtos.cs`,
  `IVisitorServices.cs`; Infrastructure `Persistence/Configurations/VisitorConfigurations.cs`,
  `Services/Visitors/VisitorEngine.cs`, `VisitorAdminService.cs`, `VisitorPublicService.cs`, `VisitorPortalService.cs`,
  `VisitorRegistration.cs`, `BackgroundJobs/VisitorWorker.cs`; API `Controllers/VisitorsController.cs`.
- `backend/existing-files.diff`: two lines in `DependencyInjection.cs`.
- `frontend/assets/VisitorPages-VS1.js` (staff and member pages), `VisitorPublic-VS1.js` (phone pages).
- `frontend/apply.mjs`: copies both, patches `index-DI5X4c9f.js` (lazy chunks, routes, attendee prompt) and
  `BookingDetailPage-BD1.js` ("Who is coming" row, meeting rooms only), bumps `sw.js` to `visitors-1`.
  Idempotent, fails loudly on a missing anchor, handles CRLF.
- `tests/e2e_visitors.py`, `tests/ui_visitors.py`.

## Tests (14 Dec 2026, local Dev, mail to the SMTP sink on 127.0.0.1:2525)

```
python -I deploy/visitors/tests/e2e_visitors.py     # env REGALIS_ADMIN_EMAIL/PASSWORD, VIS_MAIL_DIR
python -I deploy/visitors/tests/ui_visitors.py      # env as above + PYLIB (websocket-client), SHOTS_DIR
```

- **e2e: 128/128 passed.** Existing endpoints still answer (bookings, tickets, payments, expenses, purchase bills,
  compliance, reports, notifications); menus and permissions per role; door 1 rules (validation, already inside,
  check in twice, out, back in, wrong day, past date, turn away); door 2 (form, five reasons, host search by name only,
  register, pass, desk check-in, joining the open visit, expired = unknown 410 bodies, lock-out 429, other phones not
  locked); do-not-admit (lookup, desk, QR form, invitation, owner email, throttle, audit); door 4 (two guests, wa.me
  links, email with the /i/ link, confirm, correct, other member cannot see or change, move time, cancel, 7 guests,
  60 days, past date, same-day scan, contacts hide, export); door 3 (prompt once, booker + seats, colleagues only from
  the company, save list, side table, over seats warning, removals cancelled, only the booker, desk booking refused,
  booking unchanged); jobs (no-show, never checked out, host told once, new visit later; a Waiting walk-in from an earlier day is not on Today, then turned away by the midnight job with the reason, a system event and no message); log, export filename +
  audit, locked and nonsense settings refused; strip details owner only; clean-up.
- **UI (headless Chrome, 1366 px and 390 px): 50/50 passed.** Admin Today, New visitor with host search, record + check out, reception screen QR and code, log, settings (locked switches disabled), phone fit of the four admin pages; walk-in form from the QR, pass, nothing stored on the phone, code page, expired and wrong code wording, invitation confirm; member prompt, My visitors, invite with WhatsApp link, "Who is coming" row, attendee list save; existing admin and customer pages, no JavaScript errors. Front-end unit tests: 24/24.
- **Existing behaviour:** before installing, every parameterless admin GET in Swagger (181) was recorded on the old
  build and again on the new one: same status codes on all 181 (bodies differ only where data or the new menus and
  permissions appear).

## Deploy order (when asked; not done)

1. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build.
2. Run `20261214120000_Visitors.sql` together with the new API.
3. Front end: run `node deploy/visitors/frontend/apply.mjs <frontend folder>` (or promote the two new chunks,
   `index-DI5X4c9f.js`, `BookingDetailPage-BD1.js` and `sw.js`).
4. Go-live checks:
   - Set `public.baseUrl` in Visitor settings if the customer portal address setting is not the public site,
     because invitation links and the reception QR use it.
   - Give the front-desk staff a role with `VISITOR.VIEW` + `VISITOR.EDIT` (SALES has it from the migration).
   - Put `/admin/visitors/kiosk` on the reception screen (signed in as a desk user).
   - Send one invitation to yourself and check the email.

## Rollback

`20261214120000_Visitors_Rollback.sql` drops the ten tables, the permissions and the menu rows. Then put back the
previous DLLs and front-end files.

## Not done / open

- WhatsApp or SMS sending by a provider (only links); the SMS fallback after 2 minutes needs a provider.
- Photo and ID photo capture, cancel-if-empty, standing cabin guest list (switches fixed off).
- The retention job runs once a day after 02:00 IST; it was not run end to end in the tests (the owner's
  "Delete details" uses the same code and is tested).
