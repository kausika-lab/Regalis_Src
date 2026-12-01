# Customer Portal: booking started / ended pop-ups (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit that the local Dev API carries, and **the welcome-popup kit** first: the compile tree
links every kit up to welcome-popup, and the front-end anchors are the welcome kit's gate in `index-DI5X4c9f.js` and
its chunk `WelcomePopup-WP1.js`. Also the shared `Modal-BtdVDo1B.js`.

## What was asked

Automatic in-app pop-ups in the Customer Portal, from each booking's start and end times. Informational, not
reminders or warnings: never shown before the time is reached.

- Start reached: **Your Booking Has Started!** "Your booked workspace is now ready. Enjoy your time at Regalis Workspace!"
- End reached: **Your Booking Has Ended!** "Your scheduled booking time has ended. Thank you for choosing Regalis
  Workspace. We hope you had a great experience!"
- Clean pop-up in the Regalis theme, no warning styling, an **OK** button, desktop and mobile, once per booking, the
  actual booking times, every workspace booking type.

User decisions (1 Dec 2026):

- Live while the portal is open (check every 60 s and on focus / visibility, without hammering the API). Missed while
  away: **Started** on the next visit only while the booking is still running; **Ended** on the next visit only
  within 7 days after the end; older ones skipped silently.
- "Once per booking" is stored in the database. Existing bookings must not flood customers at release: everything
  that already started or ended before the migration is marked as shown.
- Customer-only endpoints; staff get 403.
- All booking types including Virtual Office; date-only bookings use the centre's opening / closing time.
- Several due at once: one after another (a queue), with the workspace name and date / time as a small subtitle;
  the title and text exactly as given.
- The Welcome pop-up first, then the booking pop-ups.

## What the customer sees

- The app's Modal (dimmed, blurred overlay, cream card, gold primary button), the Regalis crown, a small grey subtitle
  `Hot Desk 01 · 01 Dec 2026, 08:00 am` (the workspace or plan name, and the start time for "Started" or the end
  time for "Ended", in IST as the app formats dates), the text exactly as above, and **OK** in the footer.
- **OK** marks it seen and shows the next one, if any. The close button (X), Escape and a click outside do the same
  (the customer is never trapped; same choice as the welcome pop-up).
- Several due: one pop-up at a time, oldest time first.
- If the "seen" call fails, the pop-up still closes and does not come back in that browser session
  (`sessionStorage`); the server has no row then, so it shows again in a new session if still inside its window.
- Mobile (390 px): the modal fits the screen and OK is full width. Desktop: OK sits right in the footer.
- Staff never see it: the gate lives in the customer portal's routes only, checks `userType === 1`, and the API
  answers 403 to staff. The admin portal makes no call to the endpoint.

## How start and end are worked out, per booking type

| Booking type | Stored in | Start | End |
|---|---|---|---|
| Meeting Room (incl. Board Room) | `TRN_Booking` | `StartUtc`: the exact slot start | `EndUtc`: the exact slot end |
| Hot Desk, Dedicated Desk, Cabin (hourly, daily or monthly) | `TRN_Booking` | `StartUtc` as stored | `EndUtc` as stored |
| Virtual Office booked as a workspace (type `VIRTUAL_WORKSPACE`) | `TRN_Booking` | `StartUtc` | `EndUtc` |
| Day pass, day-pass packs | `TRN_CustomerPass` (dates only) | `ValidFrom` at the centre's opening time, IST | `ValidTo` at the centre's closing time, IST |
| Monthly memberships: hot desk, dedicated desk, cabin, **Virtual Office plans** | `TRN_CustomerPass` (dates only) | same | same |

- Every `TRN_Booking` row already holds full UTC times. Day and month bookings were written by the booking engine at
  the centre's working hours (Dev data: 08:00 to 21:00 IST), so "the actual booking start and end times" are the
  stored ones; nothing is re-derived.
- Passes store only dates. The centre is the pass's `LocationId` (`MST_Location.WorkingHoursStart / End`, today
  08:00 / 21:00 IST at both centres). If there were no opening time, 00:00 is used; if there were no closing time
  after the opening time, the end of `ValidTo` (00:00 the next day). The centre's working days are not considered
  (a pass that starts on a closed day still "starts" at the opening time that day).
- IST is the app's fixed UTC+05:30 (`IstClock`). The server decides what is due, on its own clock; the portal only
  asks.
- A booking made with a pass (`CustomerPassId` set, `BookingSource` Pass) is its own booking and gets its own
  pop-ups, like the pass. There are none on Dev.
- Waitlist entries (`TRN_SeatWaitlist`) are not bookings and never show.

## Statuses included

| Table | Counted | Not counted |
|---|---|---|
| `TRN_Booking` | **Confirmed (2)**, **CheckedIn (3)**, **Completed (4)**. Pay-later and admin-made bookings are Confirmed, so they count whether paid or not. | Pending (1, the unpaid hold), Cancelled (5), Expired (6, a lapsed hold), NoShow (7), soft-deleted |
| `TRN_CustomerPass` | **Active (1)**, **Used (2)**, **Expired (3) when paid in full** (`AmountPaid >= TotalAmount`) | AwaitingPayment (5, pay-later not yet paid), Cancelled (4), Expired and not paid in full (the hold sweeper, decompiled, also expires unpaid pay-later passes), soft-deleted |

The status is read when the customer's portal asks, so a booking cancelled before its time never shows; one cancelled
while running shows no "Ended".

## Rules (server)

- `GET /api/customer/booking-popups` -> `{ items[], serverNowUtc, nextAtUtc }`. Each item: `source` (`booking` or
  `pass`), `bookingId` (BookingId or CustomerPassId), `kind` (`started` / `ended`), `reference` (REG-… / MEM-…),
  `workspaceName`, `workspaceType`, `atUtc`, `startUtc`, `endUtc`. Oldest `atUtc` first.
  - **Started** is due when start <= now < end and not seen.
  - **Ended** is due when end <= now, end is at most `Booking.PopupEndedShowDays` (7) days ago, and not seen.
  - The two can never be due together, so a booking that started and ended while the customer was away shows only
    "Ended".
  - **Older ones are excluded by the window rule** and nothing is written for them (our choice, as allowed).
  - `nextAtUtc`: the next start or end time of the customer's counted bookings and passes within 24 hours; the portal
    asks again at that moment, so a pop-up appears live when its time is reached.
  - Reading never marks anything.
- `POST /api/customer/booking-popups/seen` `{ bookingId, kind, source }` (`source` defaults to `booking`; kind is not
  case-sensitive) -> 200 `{ source, bookingId, kind, seen: true }`. Idempotent. 400 for a bad kind / source;
  404 when the booking or pass is not the caller's (any status); 422 `BOOKING_POPUP_NOT_DUE` when its time is not
  reached yet.
- Both: signed in, no permission code (like `/api/customer/welcome`); always the caller's own rows through
  `ICurrentUser`; staff get **403**; 401 without a token.
- A "seen" row is a UI flag: one SQL insert into `TRN_BookingPopupSeen`, no `TRN_AuditLog` row.
- Unchanged: every existing DTO and endpoint, the booking engine, the hold sweeper. No column added to `TRN_Booking`
  or `TRN_CustomerPass`.

## Rules (portal)

- The gate `RGbookingPopGate` sits beside the welcome gate inside the customer portal's onboarding guard: signed-in
  customer with a complete profile only, never on the onboarding form, mounted once for the whole session of pages.
- It first waits for `whenWelcomeDone(userId)` (a small addition to the welcome chunk): settled when the welcome
  pop-up is not needed, already closed in this session, its check failed, or the customer closed it. Until then the
  booking pop-ups are not even asked for, so **the welcome pop-up always comes first**.
- Then it asks once, every **60 s** while the tab is visible, on window focus / tab visible again (at most once per
  **15 s**), and at `nextAtUtc` (timed on the server's clock, plus 1.5 s). Nothing is asked while the tab is hidden.
  It stops after a 401 / 403.

## Where this differs from the brief, or was decided here

- **Passes count as bookings.** Day passes and monthly memberships, including Virtual Office plans, live in
  `TRN_CustomerPass`, not `TRN_Booking`, so the endpoints carry `source` (`booking` / `pass`) beside `bookingId`.
- **A small table, not columns** on the booking table (`TRN_BookingPopupSeen`, keyed by source + id + kind): it
  covers both tables and leaves the EF model and every existing insert untouched.
- **Older than 7 days: excluded by the window rule**, nothing written (allowed by the brief).
- **The 7 days is a setting**, `MST_AppSetting` `Booking.PopupEndedShowDays` (editable by an admin), not a constant.
  The 60 s / 15 s portal timings are front-end constants.
- **Close / Escape / outside click also count as OK** (consistent with the welcome pop-up).
- **Release settling covers every status** (also cancelled ones): harmless, and the SQL stays simple.

## Database

`db/migrations/20261201150000_BookingPopupSeen.sql` (rollback `20261201150000_BookingPopupSeen_Rollback.sql`).
One transaction, idempotent, no trigger, no permission, no menu row.

- `TRN_BookingPopupSeen`: `BookingPopupSeenId` bigint identity PK, `CustomerId` bigint, `SourceType` tinyint
  (1 booking, 2 pass), `SourceId` bigint, `Kind` tinyint (1 started, 2 ended), `Origin` tinyint (1 the customer
  closed it, 2 settled at release), `SeenUtc` datetime2 default `SYSUTCDATETIME()`. Unique
  `UX_BookingPopupSeen_Source_Kind (SourceType, SourceId, Kind)`, index on `CustomerId`, check constraints on the
  three codes. No foreign key (the id points at one of two tables). Insert-only from the API.
- Release settling, **only in the run that creates the table**: a row (Origin 2) for every booking and pass whose
  start (or end) time was already reached, using the same time rules as the API. A second run never settles again,
  so it can never hide a pop-up that became due after release.
- `MST_AppSetting` `Booking.PopupEndedShowDays = 7` (group Booking, int, editable by admin), inserted only if missing.
- Not mapped in the EF model: the service reads and writes the table with SQL. No `RegalisDbContext` change.

Local Dev: backup `RegalisWorkSpace_Dev_20261201_before_booking_start_end_popup.bak` (SQL Server backup folder), then
applied; run twice (second: "already exists; nothing created or settled"), rollback twice, applied again. Settled at
release on Dev: bookings 83 started / 78 ended, passes 74 started / 23 ended.

## API

| Call | Change |
|---|---|
| `GET /api/customer/booking-popups` | **New**, signed in, customers only (403 for staff). |
| `POST /api/customer/booking-popups/seen` | **New**, signed in, customers only (403 for staff). |

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Bookings/BookingPopups/BookingPopupContracts.cs` (DTOs, request, `IBookingPopupService`)
  - `Regalis.Infrastructure/Services/BookingPopups/BookingPopupService.cs` (the rules; SQL on the unmapped table)
  - `Regalis.API/Controllers/BookingPopupsController.cs` (`[Route("api/customer/booking-popups")]`, `[Authorize]`)
- Backend existing, `backend/existing-files.diff` (apply by hand): `DependencyInjection.cs`, one registration
  (2 lines with its comment). Nothing else.
- Frontend `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`):
  - copies **`assets/BookingPopups-BP1.js`** (new chunk: the pop-ups, the queue, the polling, the two calls)
  - patches `index-DI5X4c9f.js`: the onboarding guard also renders `RGbookingPopGate`, which lazy-loads the chunk
    for a signed-in customer only (2 edits)
  - patches `WelcomePopup-WP1.js`: exports `whenWelcomeDone(userId)` and settles it in the four places the welcome
    pop-up finishes (4 edits)
  - `sw.js` revision `booking-start-end-popup-1` for the three files and index.html
- Tests: `tests/e2e_booking_start_end_popup.py`, `tests/ui_booking_start_end_popup.py`,
  `tests/booking-start-end-popup.test.mjs`, `tests/bp_fixtures.py` (test customers, bookings, passes) and
  `tests/qa_accounts.py` (sign-in helper, copied from welcome-popup).

**Order with the welcome-popup kit.** Run welcome-popup's `apply.mjs` first, then this one. Run after this kit, the
welcome kit's script stops on its anchor (the guard now carries this gate too), and its chunk copy would undo this
kit's edit to `WelcomePopup-WP1.js`; run this kit's script again afterwards if that ever happens. For the same reason
`deploy/welcome-popup/tests/welcome-popup.test.mjs` now fails 3 of its 5 static checks (they pin the exact bundle
and `sw.js` revisions that kit left); its behaviour checks are covered by the UI test below (section C).

## Tests (local Dev, 1 Dec 2026, mail to the SMTP sink on 127.0.0.1:2525)

| Script | Result |
|---|---|
| `tests/e2e_booking_start_end_popup.py` | **44 / 44**: table, unique key, setting = 7; release settling (every older booking already started / ended has its row, nothing settled for a time not reached, passes settled); no token 401 (both); staff 403 (both), nothing written; due list exactly right across types and statuses: started for desk, dedicated desk (monthly), checked-in, pay-later confirmed, day pass; ended for meeting room, cabin 6 days ago, completed, paid expired Virtual Office plan; none for Cancelled (running and ended), Pending, Expired, NoShow, soft-deleted, ended 8 days ago, not yet started, unpaid expired pass, awaiting-payment pass, cancelled pass, pass ended 10 days ago; exact times (stored booking times; pass = opening / closing time IST); oldest first; names, type, booking number; `nextAtUtc`; missed start + end -> only ended; reading does not consume; seen -> 200, Origin 1, gone, again harmless; pass seen; kind not case-sensitive; still gone after a new sign-in; 422 not started / not ended; 400 bad kind / source; another customer's booking and pass 404, nothing written, lists separate; live: a booking starting 70 s later is not due, `nextAtUtc` = its start, due once reached; unchanged: `/customer/welcome` (200, show false), `/bookings/my?tab=upcoming`, `/passes/my`, `/auth/me` (no new field) |
| `tests/ui_booking_start_end_popup.py` (1366 and 390 px) | **41 / 41**: missed end and missed start show one after another, oldest first, one modal at a time; exact titles and texts; subtitle = workspace name and IST time; crown, OK in the footer, the app's modal, no alert / warning styling; OK marks each seen (Origin 1); the cancelled and 8-days-old bookings never show and get no row; with the portal open, a booking starting ~2.5 min after sign-in shows "Started" live (2 s after its start, never before); reload and a new sign-in: nothing again; 390 px: inside the viewport, no sideways scroll, OK full width, the X marks it seen; a newly registered customer gets the Welcome pop-up alone (no booking pop-up, not even the request) and the booking pop-up after Get Started; admin portal: no pop-up and no call; no uncaught script errors |
| `tests/booking-start-end-popup.test.mjs` | **6 / 6** (exact text; endpoints, welcome wait, polling constants, close-on-failure; subtitle format and UTC parsing; gate once after the welcome gate, customers only, `whenWelcomeDone`, syntax checks; sw.js; apply.mjs on CRLF copies of the welcome-popup state, idempotent, stops on a missing anchor) |
| `node --test frontend/tests/` | 24 / 24 (unchanged) |

One test correction while building, not code: e2e check 9.2 first called `GET /bookings/my` without a query and got
400 "The tab field is required"; that is the existing endpoint's validation (the SPA always sends `tab`), so the
check now sends `tab=upcoming`.

**What the scripts cannot do.** Bookings and passes are inserted with SQL at chosen times instead of being bought
through the booking and payment flow, because the checks need times in the past and a start a minute or two away;
the booking flow itself is unchanged. The live check covers "Started" only (an "Ended" works the same way through
`nextAtUtc`, and is covered by the missed-end checks). A real phone was not used; 390 px is Chrome's device
emulation. A tab left in the background is not exercised (the portal simply does not ask while hidden).

**Sign-ins for the tests.** `REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` when set; otherwise `tests/qa_accounts.py`
inserts a short-lived ADMIN `qa-bp-admin-<run>@example.test` with a random in-memory password and soft-deletes it at
the end.

**Test data.** Customers `qa-bp-<run>-*@example.test` (inserted, or registered through the real flow for the UI);
bookings and passes numbered `QA-BP-<run>-<n>`. At the end of each script the bookings and passes are set to
Cancelled and soft-deleted (`IsDeleted = 1`), their `TRN_BookingPopupSeen` rows deleted, and the customers
soft-deleted (inactive, refresh tokens revoked; wallets and staff "new customer" alerts of registered ones stay, as
for any deleted customer).

```
set SINK_MAIL_DIR=<sink mail folder>& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\booking-start-end-popup\tests\e2e_booking_start_end_popup.py
python -I deploy\booking-start-end-popup\tests\ui_booking_start_end_popup.py
node --test deploy\booking-start-end-popup\tests\booking-start-end-popup.test.mjs
```

## Local Dev install (done 1 Dec 2026)

- Database backup and migration as above.
- Built in the welcome-popup session's compile tree (session scratchpad, not in the repo; it links every kit up to
  welcome-popup, and its last build was byte-identical to the DLLs then on Dev) plus this kit's three links and the
  DI line. `Regalis.API/Application/Domain/Infrastructure/Shared` DLLs + PDBs copied to `D:\Regalis\local-dev\api`
  (the replaced ones, which carried welcome-popup, kept in the scratchpad), API restarted with mail to the sink.
  `GET /api/customer/welcome` checked afterwards.
- `node deploy\booking-start-end-popup\frontend\apply.mjs frontend`.

## Server deploy order (when asked; not done)

1. Welcome-popup kit first (its database, API and front-end parts), if not already there.
2. Database: back up, then `sqlcmd -S <server> -d <database> -E -C -I -b -i db\migrations\20261201150000_BookingPopupSeen.sql`.
   Run it **once, just before** the new API goes live: everything that started or ended before it is settled.
3. In `Regalis-live\backend`: add the three files under `backend/src` to their projects; apply
   `backend/existing-files.diff` (one registration in `DependencyInjection.cs`). Build, publish the API.
4. Front end: `node deploy\booking-start-end-popup\frontend\apply.mjs <site frontend folder>` (or copy the repo's
   `frontend/assets/BookingPopups-BP1.js`, `frontend/assets/WelcomePopup-WP1.js`, `frontend/assets/index-DI5X4c9f.js`
   and `frontend/sw.js`).
5. Check: a test customer with a booking starting a few minutes later sees "Your Booking Has Started!" at the start
   time with the portal open, once; an admin sees nothing.

## Rollback

- Front end: put back the previous `index-DI5X4c9f.js`, `WelcomePopup-WP1.js` and `sw.js` (the welcome-popup
  commit's copies) and delete `assets/BookingPopups-BP1.js`. With only this step the pop-ups are gone; the API part
  is harmless.
- API: remove the three files and the registration line, publish again (or put back the previous DLLs).
- Database (after the API part is out): `20261201150000_BookingPopupSeen_Rollback.sql`.
