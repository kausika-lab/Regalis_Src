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

Added on 15 Dec 2026: the **"Who is coming"** step in the customer's meeting room booking (section below).

## Who is coming (15 Dec 2026)

What was asked: a step between "Pick a room" and "Review & pay" in the customer portal's Meeting Room booking, where the
member names the people coming. Nothing may exist until the booking is confirmed; on confirmation, by wallet or by
pay later at the front desk, the guests become ordinary Expected visitors on the admin Visitors screens.

How it works:

- **The step.** A card like Review & pay: "Who is coming", a Back link, the room and its real seat count from the
  chosen room ("Board Room · seats 8"), the booker (fixed), "+ Add someone from my company" (colleagues of the same
  company, no contact details, no visitor record), "+ Add a guest" (full name, mobile and email required, company
  optional), an × on every row, a running count "4 of 8 named", a warning (never a refusal) over the seat count,
  "I don't know everyone yet", and "Continue to payment". The rows live in the booking page, so Back from Review & pay
  and Change dates keep them. Continue only checks the rows with the API (`POST portal/visitors/attendees/check`);
  nothing is saved.
- **Rules on each row** (same on the step and on the edit screen): name 2-120 characters; a valid 10-digit Indian
  mobile, stored digits only; a valid email; the same mobile or email twice refuses the second row ("That number is
  already on this list." / "That email is already on this list."); a number on the do-not-admit list refuses that row
  only with "This guest cannot be added. Please call the front desk." (managers get the usual alert; the booking is not
  blocked). With "I don't know everyone yet", a guest row left empty is kept as "Guest N — name to follow".
- **The gate** is the setting `rooms.attendeesRequiredToPay` (the brief's attendees_required_to_pay) on the Visitors
  settings screen: `soft` (default) - Continue needs one person besides the booker, or the tick; `hard` - one person
  besides the booker, the tick does not replace it; `off` - the step can be skipped. A colleague counts as a person.
- **At payment** the page holds the room as before, then saves the names on that PENDING booking
  (`PUT portal/bookings/{id}/attendees`, rows with no visit), then confirms as before. If saving the names fails, the
  hold is released and nothing is paid. If a wallet payment fails, the hold and its names stay; trying again on the
  same page reuses that hold; coming back later to the same room and time offers the names again
  (`GET portal/visitors/attendee-setup?workspaceId=&startUtc=`).
- **On confirmation** (the hook is `VisitorBookingInterceptor`, an EF Core interceptor: it notes a booking whose
  Status becomes Confirmed and acts after the transaction commits - so wallet, pay later, online payment and admin
  confirmation all count, and nothing depends on a payment succeeding): `VisitorAttendeeFlow.MaterialiseAsync` makes
  one Expected visit per named guest (registered via "Attendee list", tied to the booking, expected at the booking
  start), one invitation each (email with the pass and the /i/ link; a WhatsApp link for the member on the list), one
  in-app notice to the member, nothing for colleagues; the booking is flagged incomplete (side table) while a "name to
  follow" row remains. The visit's first timeline event is "Added to the attendee list by <member>" at the time the
  name was typed. The visitor worker repeats this every 30 s for a confirmed booking whose guests still have no visit
  2 minutes later (safety net).
- **Abandoned / failed / cancelled.** Closing the tab or a failed wallet payment creates nothing. A cancelled booking,
  and an unpaid pay-later booking released after its start time by the existing `PayLaterSweeper` (it sets the
  booking Cancelled), cancels the guests' Expected visits through the same interceptor (worker sweep as a safety net)
  and messages nobody; reminders only look at confirmed bookings, so they stop.
- **Edit screen** `/bookings/{id}/attendees`: now edits a list made in the wizard. Only newly added guests get a visit
  and an invitation; nobody is messaged twice; a removed guest's visit is cancelled at once (gone from Reception
  Today); a named guest replaces the first "name to follow" seat. Email is required here too.
- **Reception Today:** "Expected today, still to arrive" groups the guests of one booking, in time order with
  everybody else: "Meeting room — <room>", "Booked by <member>", the time, the booking number, "+2 members from
  <company>" (members are context, not visitor rows), "Unpaid" for a confirmed pay-later booking not yet paid,
  and "Registered by Attendee list (4 of 6 named)" while names are to follow. Check in is per guest. "In the
  building" is now "In the building now".
- **Visitor record:** the booking (number linking to Admin > Bookings, room, date, time, who booked it, Unpaid).
- **Log:** "How registered" = "Attendee list" was already a filter value; the Excel export has two new columns,
  "Booking" (the booking number) and "Meeting room".
- **Reminders** (evening before, 2 h ahead) now go only while the list has "name to follow" rows; a fully named list
  gets none. A booking is never cancelled for an incomplete list. The headcount changes no price.

Where this differs from the brief, and why:

- **WhatsApp / SMS:** there is no provider. Invitations go by email (always possible now that email is required) plus
  an in-app notice to the member and the existing WhatsApp click-to-chat link on the member's list; the channel
  abstraction (`IVisitorMessageChannel`) is unchanged, so a provider can be added later. The invitation records say
  what really happened.
- **Where the names live before confirmation:** the wizard does not create a booking until payment (unchanged), so
  until then the names live in the page; they are written to the pending booking right before it is confirmed.
- **The `hard` gate** is enforced when the names are saved on a pending booking and by the step; a booking confirmed
  without going through the step (the admin's New booking) is not refused.
- **Admin > Bookings > New booking** (booking on behalf of a member) has no Who is coming step; the brief covers the
  customer portal. Such bookings keep the old one-time prompt to the member.
- **Door 3 as built changes** (the brief wins): the one-time "who is coming" prompt is not shown for a booking whose
  names came from the wizard; guests need an email; duplicates and do-not-admit numbers are refused per row (field
  errors, all rows at once) instead of one 409; visits are created on confirmation, not when the list is saved;
  reminders follow "name to follow" rows instead of "fewer names than seats".
- **"Meeting rooms with names missing"** on Reception Today still lists rooms with fewer names than seats (unchanged).
- If "Ask meeting room bookers for names" is switched off, the gate behaves as `off`.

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
- Who is coming adds `Services/Visitors/VisitorAttendeeFlow.cs` and `Persistence/Interceptors/VisitorBookingInterceptor.cs`.
- `backend/existing-files.diff`: `DependencyInjection.cs` - two lines (AddVisitors) and the interceptor added at the end
  of the `AddInterceptors(...)` list.
- `frontend/assets/VisitorPages-VS1.js` (staff and member pages), `VisitorPublic-VS1.js` (phone pages),
  `VisitorWho-VS2.js` (the Who is coming step).
- `frontend/apply.mjs`: copies both, patches `index-DI5X4c9f.js` (lazy chunks, routes, attendee prompt) and
  `BookingDetailPage-BD1.js` ("Who is coming" row, meeting rooms only) and `BookWorkspacePage-MB2.js` (the step,
  customer meeting room bookings only: import, list state, room -> step, names saved at payment, Back, step labels,
  reset), bumps `sw.js` to `visitors-2`.
  Idempotent, fails loudly on a missing anchor, handles CRLF.
- `tests/e2e_visitors.py`, `tests/ui_visitors.py`; `tests/e2e_visitors_who.py`, `tests/ui_visitors_who.py` (Who is coming).
- `db/migrations/20261215120000_VisitorsWhoIsComing.sql` (+ `_Rollback.sql`): the setting `rooms.attendeesRequiredToPay`
  = soft and a column note (attendee Kind 3 = name to follow). No table or column change.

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

### Who is coming tests (15 Dec 2026, local Dev, mail to the SMTP sink)

```
python -I deploy/visitors/tests/e2e_visitors_who.py   # env REGALIS_ADMIN_EMAIL/PASSWORD, VIS_MAIL_DIR
python -I deploy/visitors/tests/ui_visitors_who.py    # env as above + PYLIB (websocket-client), SHOTS_DIR
```

- **e2e: 71/71 passed.** The brief's acceptance tests by number: T1 pay later creates the records and sends the
  invitations as the wallet does; T2 names on a pending booking that is never paid create nothing (no record, no email,
  not on Reception Today); T3 after a failed wallet payment the names are on the pending booking and offered back for
  the same room and time, and the retry confirms; T5 one Expected record and one invitation per guest, nothing for
  members; T6 four guests grouped on Today with the room name and who booked it; T7 check in one, three stay Expected;
  T8 Unpaid on a pay-later group; T9 the log filter and the export's Booking / Meeting room columns; T10 a removed
  guest leaves Today at once, only the new guest is invited; T11 nine people for the eight-seat Board Room warn and
  save; T12 a fully named list gets no reminder while a list with a name to follow does; T13 no email -> refused (step
  and edit screen). Also: row validation and messages, do-not-admit row, soft / hard / off gate, setting values, the
  record's booking and first event, cancelled booking -> visits cancelled without messages, a booking cancelled outside
  the booking screens -> worker sweep, price unchanged, desk booking unchanged, clean-up.
- **UI (headless Chrome, 1366 px and 390 px): 43/43 passed.** The step on the customer's Book Workspace page (sub-line
  with the real seat count, count, gate, email error, colleague, Continue), T4 Back and Change dates keep the list,
  T3 a simulated failed wallet payment (the browser answers the confirm call with a 500) and the retry on the same
  hold, T2 leaving Review & pay creates nothing, T11 warning, "name to follow", T1 pay later, price shown = quote =
  amount booked, desk goes straight to Review & pay, phone fit; admin Today group (room, booked by, Unpaid,
  "6 of 7 named", members as context), T7 check in one, the record, T9 the log filter, the settings select; T10 the
  member removes a guest on the edit screen. No JavaScript errors.
- **Existing suites after the change:** `e2e_visitors.py` 128/128 (three door-3 checks now give guests an email, as the
  brief requires), `ui_visitors.py` 50/50 (the attendee-list check types an email), front-end unit tests 24/24, and
  the 181 parameterless admin GETs answer with the same status codes as the build before the visitors kit.

## Deploy order (when asked; not done)

1. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build.
2. Run `20261214120000_Visitors.sql`, then `20261215120000_VisitorsWhoIsComing.sql`, together with the new API.
3. Front end: run `node deploy/visitors/frontend/apply.mjs <frontend folder>` (or promote the three new chunks,
   `index-DI5X4c9f.js`, `BookingDetailPage-BD1.js`, `BookWorkspacePage-MB2.js` and `sw.js`).
4. Go-live checks:
   - Set `public.baseUrl` in Visitor settings if the customer portal address setting is not the public site,
     because invitation links and the reception QR use it.
   - Give the front-desk staff a role with `VISITOR.VIEW` + `VISITOR.EDIT` (SALES has it from the migration).
   - Put `/admin/visitors/kiosk` on the reception screen (signed in as a desk user).
   - Send one invitation to yourself and check the email.

## Rollback

`20261215120000_VisitorsWhoIsComing_Rollback.sql` removes the setting and the "name to follow" rows (run it first).
`20261214120000_Visitors_Rollback.sql` drops the ten tables, the permissions and the menu rows. Then put back the
previous DLLs and front-end files.

## Not done / open

- WhatsApp or SMS sending by a provider (only links); the SMS fallback after 2 minutes needs a provider.
- Photo and ID photo capture, cancel-if-empty, standing cabin guest list (switches fixed off).
- The retention job runs once a day after 02:00 IST; it was not run end to end in the tests (the owner's
  "Delete details" uses the same code and is tested).
