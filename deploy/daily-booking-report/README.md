# Admin > Reports & Analysis > Daily Booking Report (17 Dec 2026)

Status: installed on the **local Dev stack only** (17 Dec, user approved). Not on UAT or production. Committed on
DHK/schedule, not pushed.

- Dev database: the menu migration is applied (backup first:
  `RegalisWorkSpace_Dev_20261217_before_daily_booking_report.bak`, in the SQL Server backup folder of `SQLEXPRESS2025`).
- Repo `frontend/` (what :8080 serves): `apply.mjs` has been run (sw revision `daily-booking-report-2`).
- API :81 (`D:\Regalis\local-dev\api`): the four Regalis DLLs are swapped; the previous ones are in
  `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`. Restarted with the same settings as
  `local-dev\start-local.cmd` + `local.env.cmd` (including `mail-settings.cmd`).

## What was asked

A new menu item, **Daily Booking Report**, under the admin **Reports** menu. For one chosen date (a date filter), it
shows the total number of bookings and separate counts for Desk, Cabin, Meeting Room and Virtual bookings. The counts
come live from the real booking records. No new tables, no duplicate data, no change to what already exists, and the
same look as the other admin report screens.

## Decisions

From the user (asked by popup, 17 Dec):

1. **Which bookings count on a date: those active on that date.** A booking counts on every IST day it covers. A desk
   booked 1-31 Dec counts on 17 Dec. A meeting room booked 17 Dec 10:00-12:00 counts on 17 Dec.
2. **Cancelled bookings are left out.**
3. **"Show all"** (second popup, 17 Dec): keep no-shows and unpaid confirmed bookings, and **also count passes and
   memberships** under their category, shown as a split inside the tile ("4 bookings · 18 passes").

Taken here, by reusing rules the code already has (none is new):

| Question | Answer | Where the rule comes from (decompiled from the Dev API) |
|---|---|---|
| Which statuses count | **Confirmed, CheckedIn, Completed, NoShow** (enum 2, 3, 4, 7). Not counted: **Pending** (an unpaid hold, 1), **Cancelled** (5), **Expired** (a hold that timed out, 6) | `BookingRules.Kept` in Reports & Analysis: "Counted as a booking ... including no-shows. Pending holds and expired holds were never bookings" |
| Bookings awaiting payment | A **pay-later** booking and an admin booking without payment are **Confirmed**, so they **count**. The status decides, not the payment | Same rule; the Reports' Booking Report and the Expiring Bookings card count them too |
| "Active on the date" | `StartUtc < end of the IST day AND start of the IST day < EndUtc`. The IST day is 00:00-24:00 IST. The end is exclusive, so a booking ending exactly at IST midnight does not count on the next day | The one-calendar overlap predicate (Invariant 1), as the dashboard's occupancy uses it |
| Desk / Cabin / Meeting Room | The booking's own workspace type: `DESK`, `CABIN`, `MEETING_ROOM` (`MST_WorkspaceType.TypeCode`). Hot desks and dedicated desks are both `DESK` | - |
| Passes and memberships | A pass (`TRN_CustomerPass`) counts on every day of `ValidFrom..ValidTo` (IST days, both inclusive) when it is **Active, Used, or Expired and fully paid** (`AmountPaid >= TotalAmount`). Not counted: **AwaitingPayment**, **Cancelled**, and **Expired but never paid** | The real-term test of the booking start/end pop-ups (`BookingPopupService`) |
| Pass category | By plan code: `DAYPASS-*` (day passes), `MEM-HOT-*` (open / hot desk) and `MEM-DEDICATED-*` (dedicated desk) under **Desk**; `MEM-CABIN*` under **Cabin**; `MEM-VIRTUAL-*` under **Virtual**; any other plan under **Other**. No plan exists for a meeting room | Plan names in `MST_PassPlan`; Virtual prefix: `ExpiringBookingRules.VirtualOfficePlanPrefix` |
| A pass used to make a booking | When a counted booking made with a pass (`TRN_Booking.CustomerPassId`) covers the day, the booking counts and the pass is **not counted again** that day. No Dev booking is linked to a pass today | So one use is never counted twice |
| Virtual bookings | **Virtual Office terms** (the `MEM-VIRTUAL-*` passes above; Virtual Office is sold that way, no Dev workspace has the `VIRTUAL_WORKSPACE` type) plus any booking of the `VIRTUAL_WORKSPACE` type | - |
| Workspace type or plan none of the four | Counted as **Other**. An "Other Bookings" tile appears only when the number is above 0. None exist today | So the total is always the sum of the tiles shown |
| Total | Desk + Cabin + Meeting Room + Virtual + Other; each of them is its bookings + its passes | - |
| Calendar blocks | **Not counted.** A block (`TRN_WorkspaceBlock`) is not a booking. For example, the always-booked cabin The Throne (CAB-C-03) is a block | - |
| Internal bookings | **Left out by default**: a booking or pass whose "customer" is a staff account. The tick box **Include internal bookings** adds them. Bookings and passes of a deleted account are left out too, as in the Reports (with the tick box they count). On Dev, 17 of the 18 active `MEM-HOT-1M` passes belong to deleted test accounts, so they are not in the default numbers | `BookingRules.ExcludeInternal` and the Booking Report's "Include internal bookings" filter |
| Location | The location picked in the admin top bar, as on the dashboard. With no location picked, all locations | - |
| Soft-deleted rows | Not counted (the EF query filter) | - |
| Who can see it | **REPORT.VIEW**: the same permission as the Reports & Analysis routes. The menu row goes to the roles that have the parent Reports & Analysis menu (Dev: ADMIN, MANAGER, FINANCE). SUPPORT, ACCOUNTANT and AUDITOR hold REPORT.VIEW but have no Reports menu, so they can open the page only by its address, the same as the other report pages. Customers get 403 | Existing menu and role mapping |

## Where this differs from the brief, or needs a decision

- **Statuses.** "Count only confirmed/completed" was taken as the Reports' existing rule, which also counts
  **CheckedIn** and **NoShow**; the user's "show all" keeps both. No Dev booking is NoShow today.
- **Pay-later and unpaid admin bookings count**, because they are Confirmed (kept by "show all"). On Dev, 4 confirmed
  meeting-room bookings have payment status Pending.
- **Passes.** The brief says "bookings"; on "show all" passes and memberships are counted too, split out in each tile.
  Dedicated-desk and cabin memberships were added by the same reading (the request named day passes and hot-desk
  memberships; the plan names say Desk and Cabin). Say if they should stay out.
- **Day-pass packs** (`DAYPASS-5/10/20`) count on every day of their validity, not only the days used, because a pass
  records no per-day use. Only single day passes exist on Dev.
- The Reports & Analysis overview counts a booking on the day it was **made** or the day it **starts**. This report
  counts every day a booking or pass **covers**, as the user chose. The two numbers can differ for the same date.
- **Additions not in the brief:** previous / next day buttons, a Today button, the date kept in the address (`?date=`),
  and the Include internal bookings tick box.

## Screen

`/admin/reports/daily-bookings` (new chunk `DailyBookingReport-DB1.js`, styles from the app's tokens, light and dark):

- Heading "Daily Booking Report", the day in words, and "Counted live from the booking records".
- Controls: ‹ / date picker / › (previous and next day), **Today**, and **Include internal bookings**. The date starts
  on today in IST.
- A **Total bookings** card, with a thin bar split by category.
- Four tiles: **Desk Bookings**, **Cabin Bookings**, **Meeting Room Bookings**, **Virtual Bookings**. Each shows its
  count, what it is made of ("4 bookings · 1 pass", "1 booking · 0 memberships", "0 bookings · 4 Virtual Office
  terms") and its share of the day. The tile colours are the app's chart tokens `--viz-1..4`, checked with the colour
  validator in light and dark mode. Every tile also has a text label, so the colour is never the only cue.
- A "What is counted" card that explains the rules above in plain words.
- Loading dims the numbers. An error shows a Retry button. At 390 px the tiles are in two columns, with no sideways
  scroll.

## Database

`db/migrations/20261217120000_DailyBookingReportMenu.sql` (rollback `_Rollback.sql`). It adds one `MST_Menu` row,
`ADM_REPORTS_DAILY_BOOKINGS`, under `ADM_REPORTS`: display order 35 (between Occupancy and Customers), route
`/admin/reports/daily-bookings`, icon `CalendarDays`, permission REPORT.VIEW. It also adds `MAP_RoleMenu` rows copied
from the parent menu's roles.

The script runs in one transaction and is idempotent (it was run twice on Dev). It adds no table, column, permission
or setting. The rollback deletes the row and its role mappings.

## API

`GET /api/reports/daily-bookings?date=yyyy-MM-dd&locationId=&includeInternal=` — `[HasPermission("REPORT.VIEW")]`,
read-only, staff only (customers get 403).

- `date` is optional and defaults to today in IST. It must be `yyyy-MM-dd` and fall in 2000-2100. Anything else gets
  400 `VALIDATION_ERROR` on the `date` field.
- The literal route takes precedence over ReportsController's `api/reports/{key}`, so `GET /api/reports/booking`
  and the rest still answer as before.

```json
{ "date": "2026-12-17", "todayIst": "2026-12-17", "locationId": null, "includeInternal": false, "total": 10,
  "desk": 5, "deskBookings": 4, "deskPasses": 1, "cabin": 1, "cabinBookings": 1, "cabinPasses": 0, "meetingRoom": 0,
  "virtualOffice": 4, "virtualOfficeBookings": 0, "virtualOfficePasses": 4,
  "other": 0, "otherBookings": 0, "otherPasses": 0, "calculatedUtc": "2026-12-17T04:12:00.597Z" }
```

Bookings are counted in one grouped SQL query (per workspace type) and passes in another (per plan). Type and plan
codes are read in their own small queries, so a soft-deleted type or plan does not hide old rows. Nothing is stored or
cached.

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Reporting/DailyBookingReportDtos.cs` — `DailyBookingReportDto`, `IDailyBookingReportService`
  - `Regalis.Infrastructure/Services/DailyBookingReportService.cs` — `DailyBookingReportRules` (type and plan categories, IST day bounds) and the service
  - `Regalis.API/Controllers/DailyBookingReportController.cs` — a separate controller, so `ReportsController` is not edited
- Backend existing, `backend/existing-files.diff` (apply by hand on the server source): **1 added line** in
  `DependencyInjection.cs`, registering `IDailyBookingReportService`.
- **Needs these kits on the server source:** reports-analysis (`BookingRules`) and expiring-bookings
  (`ExpiringBookingRules.VirtualOfficePlanPrefix`). Both are in the Dev API.
- Frontend: `frontend/apply.mjs`. It is idempotent, keeps CRLF line endings, stops on a missing anchor, and has
  already been run on the repo `frontend/`. It copies `DailyBookingReport-DB1.js` and adds the lazy import and the
  route inside the REPORT.VIEW group of `index-DI5X4c9f.js`. In `sw.js` it sets revision `daily-booking-report-2` for
  the new chunk, the index chunk and `index.html`. No existing screen is changed.
- Database: the two migration scripts above.
- Tests: `tests/e2e_daily_booking_report.py`, `tests/ui_daily_booking_report.py`,
  `tests/daily-booking-report.test.mjs`, and the helpers `tests/dbr_fixtures.py` and `tests/qa_accounts.py` (copied
  from expiring-bookings).

## Tests (17 Dec 2026, Dev DB, SMTP sink on 127.0.0.1:2525)

Run first on a copy of the API (:82) and website (:8082), then again after the install on :81 / :8080, with the same
results.

| Script | :82 / :8082 | :81 / :8080 |
|---|---|---|
| `tests/e2e_daily_booking_report.py` | **45 / 45** | **45 / 45** |
| `tests/ui_daily_booking_report.py` (1366 and 390 px, light and dark) | **34 / 34** | **34 / 34** |
| `node --test deploy/daily-booking-report/tests/daily-booking-report.test.mjs` | **5 / 5** | |
| `node --test frontend/tests/` (existing) | **24 / 24** | |

One UI run on :8082 failed at the first sign-in (the page never signed in) and passed unchanged on the next run; the
cause was not found.

**e2e.** The fixtures sit around one far-future day D (in 2098, where Dev has no other bookings). The test checks the
exact counts, split into bookings and passes, on D-1, D and D+1, both as a difference from before seeding and against
an independent SQL count. The fixtures cover:

- a monthly desk and a quarterly cabin
- starts and ends exactly at IST midnight, and one minute after
- every status: pending, cancelled, expired, checked-in, completed and no-show bookings
- a soft-deleted booking, an internal (staff) booking, a booking at another location, a `VIRTUAL_WORKSPACE` booking
- Virtual Office terms: active, used, expired paid, expired unpaid, awaiting payment, cancelled, starting the next
  day, ended the day before, and an internal one
- desk passes: a day pass, a used day pass the day before, a hot-desk and a dedicated-desk membership (expired, paid),
  hot-desk memberships awaiting payment, cancelled and expired unpaid, an internal one; a cabin membership
- a desk booking made with a hot-desk pass: the pass counts on the days around it but not on the booking's day

It also checks:

- access: 401 with no token; 403 for a customer and for SALES; 200 for SUPPORT and ADMIN
- `locationId` and `includeInternal`
- that the total equals the sum, and each category its bookings + passes, in every answer
- live data: a booking cancelled in the database drops out at once; cancelling the booking made with a pass makes the
  pass count instead
- date validation
- **real Dev data: the API equals independent SQL** for 7 dates
- that `/reports`, `/reports/booking`, `/dashboard/admin`, `/dashboard/expiring-bookings` and `/bookings` still
  answer, and that `/menus/my` has the new row

**UI.**

- The menu row sits between Occupancy and Customers and opens the page.
- The page starts on today, and its numbers equal the API's; each tile shows its bookings / passes split.
- Typing a date, previous / next, Today and a reload with `?date=` all show the right day.
- The tick box adds the internal bookings and passes.
- Text contrast is at least 4.5 in light and dark mode.
- At 390 px there is no sideways scroll.
- The Overview, Library and Booking Report pages still open.
- SUPPORT can open the page by its address but has no menu row. SALES cannot open the page.
- There are no script errors.

Two test assumptions were wrong in the first runs and were corrected:

- The Booking Report's key is `booking`, not `bookings`.
- The page sends the top-bar location (RR Nagar), so the UI test now expects the location-2 numbers.

Real Dev numbers (all locations, internal left out; API = SQL):

| Date | Total | Desk (bookings + passes) | Cabin (bookings + memberships) | Meeting Room | Virtual (bookings + terms) |
|---|---|---|---|---|---|
| 2026-11-16 | 14 | 6 (0 + 6) | 0 (0 + 0) | 3 | 5 (0 + 5) |
| 2026-11-30 | 14 | 4 (1 + 3) | 0 (0 + 0) | 3 | 7 (0 + 7) |
| 2026-12-01 | 10 | 2 (2 + 0) | 0 (0 + 0) | 1 | 7 (0 + 7) |
| 2026-12-16 | 11 | 4 (3 + 1) | 1 (1 + 0) | 2 | 4 (0 + 4) |
| 2026-12-17 | 10 | 5 (4 + 1) | 1 (1 + 0) | 0 | 4 (0 + 4) |
| 2026-12-31 | 7 | 4 (3 + 1) | 1 (1 + 0) | 0 | 2 (0 + 2) |
| 2027-01-10 | 3 | 2 (2 + 0) | 1 (1 + 0) | 0 | 0 (0 + 0) |

**Test data.** Fixture bookings and passes are inserted straight into Dev, because they need exact times and statuses
the booking engine reaches only over time. They are numbered `QA-DBR-<run>-…` and **deleted** at the end: they never
went through the booking engine, so there is no payment, invoice, wallet or history to keep. No pass is marked
pay-later, so the pay-later reminder job never picks them up. Temporary sign-ins
`qa-dbr-*-<run>@example.test` are soft-deleted and their refresh tokens revoked. No mail is sent.

```
set REGALIS_API=http://127.0.0.1:81& set REGALIS_WEB=http://localhost:8080& set PYLIB=<websocket-client>
set REGALIS_ADMIN_EMAIL=...& set REGALIS_ADMIN_PASSWORD=...      (optional; otherwise a temporary ADMIN sign-in)
python -I deploy\daily-booking-report\tests\e2e_daily_booking_report.py
python -I deploy\daily-booking-report\tests\ui_daily_booking_report.py
node --test deploy\daily-booking-report\tests\daily-booking-report.test.mjs
```

## Install on local Dev (done 17 Dec)

The DLLs are built on top of exactly what :81 ran: the customer-followups build plus this kit. The parallel kits
crm-visitor-email and crm-report-charts are not in this build, as they were not on :81 either.

1. Stopped the :81 API.
2. Kept the four `Regalis.{API,Application,Domain,Infrastructure}` DLLs (and PDBs) in
   `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`.
3. Copied the new four in and started the API as `start-local.cmd` does; `/health` 200.
4. Re-ran the e2e and UI tests against :81 / :8080 (results above).

## Deploy order for the server (when asked; not done)

1. The earlier kits first, if not on the server (reports-analysis and expiring-bookings at least).
2. Database: `20261217120000_DailyBookingReportMenu.sql`.
3. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build, publish.
4. Frontend: `node deploy/daily-booking-report/frontend/apply.mjs <site frontend folder>`, after the earlier kits'
   `apply.mjs`.
5. Check: Reports & Analysis > Daily Booking Report shows today's numbers; change the date.

## Rollback

- Frontend: `git checkout <previous> -- frontend/assets/index-DI5X4c9f.js frontend/sw.js`, delete
  `DailyBookingReport-DB1.js`, then bump the `sw.js` revision again.
- Backend: restore the previous DLLs (Dev copy: `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`),
  or revert the one-line diff and delete the three new files.
- Database: `20261217120000_DailyBookingReportMenu_Rollback.sql`.
