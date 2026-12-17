# Admin > Reports & Analysis > Daily Booking Report (17 Dec 2026)

Status: installed on the **local Dev stack only** (17 Dec, user approved). Not on UAT or production. Committed on
DHK/schedule, not pushed.

- Dev database: the menu migration is applied (backup first:
  `RegalisWorkSpace_Dev_20261217_before_daily_booking_report.bak`, in the SQL Server backup folder of `SQLEXPRESS2025`).
- Repo `frontend/` (what :8080 serves): `apply.mjs` has been run (sw revision `daily-booking-report-4`).
- API :81 (`D:\Regalis\local-dev\api`): the four Regalis DLLs are swapped; the previous ones are in
  `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`. Restarted with the same settings as
  `local-dev\start-local.cmd` + `local.env.cmd` (including `mail-settings.cmd`).
- Availability details (second brief, same day): installed on :81 the same way. The DLLs it replaced (the first
  version of this report) are in `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-availability`.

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

## Availability details (second brief, 17 Dec 2026)

### What was asked

Make each tile (Desk, Cabin, Meeting Room, Virtual Office) clickable. A click lists every workspace of that kind for
the chosen date, each marked Available (green) or Booked / Not available (red). The status must come from the real
booking start and end times, so a workspace booked for part of the day is not shown as fully booked, and its free
times are shown. The list follows the date. Same look as the admin screens, real data, nothing duplicated, no change
to how booking works.

### Decisions (given by the coordinator for the user)

- **Booked means anything that stops a customer booking the workspace at that time**, read the way `/book` reads it
  (`AvailabilityService`): Confirmed and CheckedIn bookings, Pending bookings younger than
  `Booking.PendingHoldMinutes` (shown as "Payment pending"), and active calendar blocks (shown as "Blocked", with the
  block's notes). Bookings by staff (internal) or deleted accounts occupy too, and are labelled. Overlap is half-open:
  a booking ending exactly at 08:00 does not touch an 08:00 start.
- **One addition to the `/book` rule:** Completed and NoShow bookings also show as booked time. They only exist once a
  booking's time has passed, so `/book` never meets them, but without them a past day would show every finished
  booking as free. This changes nothing for today or the future.
- **Meeting rooms** keep `Booking.MeetingRoomGapMinutes` (10 on Dev) free before and after each booking, as `/book`
  does. That changeover is not offered as free time (a 10:00-11:00 booking gives "Free 08:00-09:50, 11:10-21:00").
- **One row per workspace**, over the location's opening hours (`MST_Location` WorkingHoursStart / End,
  WorkingDays). Status chip: green **Available** (free all day), green **Partly available** (lists the free ranges),
  red **Booked** (no free time), red **Not available** (the workspace is not bookable or its status is not Available),
  grey **Closed** (the location does not open that day). A bar shows
  the day: green free, red booked (striped for payment pending and for blocks).
- **No time filter.** The panel always judges the whole opening-hours day. A From / To filter was built first and
  removed the same day at the user's request ("remove that marked"); an old link with `&from=` / `&to=` opens the
  whole-day panel and drops them from the address. The endpoint still accepts `from` / `to` (see API) but the page
  does not send them.
- **Monthly desks and cabins** are booked for the whole day on every day their term covers; the row shows the term
  dates.
- **Virtual Office:** Dev has **no Virtual Office workspaces** (type VIRTUAL_WORKSPACE has none; VO is sold as
  `MEM-VIRTUAL-*` passes). So the panel lists the VO terms active on the day (customer, plan, term dates, status),
  every one as Booked, with a note that Virtual Office has no fixed number of slots. Terms by staff or deleted
  accounts are listed and labelled. If VO workspaces are ever added, they are listed like desks.
- **Passes without a workspace:** day passes and hot-desk / dedicated / cabin memberships do not hold a particular
  workspace in the data, so they are not drawn against one. The panel says how many there are.
- **The tile counts did not change.** The panel shows a one-line note when its numbers differ from the tile (the tile
  counts bookings and passes; the panel marks workspaces and includes blocks, holds and internal bookings).
- **The top-bar location and "Include internal bookings" apply to the tiles only.** The panel always shows real
  occupancy at every active location (Dev has one, RR Nagar). The location name appears on each row only when there
  is more than one location.
- **Placement:** the panel opens below the tiles and the clicked tile is highlighted. Clicking it again closes the
  panel. The open category is kept in the address (`&view=desk`), so it survives a date change and a reload.
- The note that hot desks are never sold by the month (see below) is shown once under the desk list.

### Why /book showed 8 of 9 desks as Booked (17 Dec 2026, 1 month)

The monthly picker (`GET /api/availability/monthly`) judges a desk over the whole term, 17 Dec 2026 to 16 Jan 2027,
not over one day:

- **Hot Desk 01-05:** the monthly picker always lists hot desks as Booked (`MonthlyTerm.IsHotDesk`: hot desks are not
  sold by the month). That is not occupancy. On single days they are mostly free (Hot Desk 03 has a 2-hour booking on
  17 Dec).
- **Dedicated Desk 10:** booked by a customer for 1-31 Dec 2026 (monthly, confirmed).
- **Dedicated Desk 11:** booked by the same customer for six months, 26 Nov 2026 - 25 May 2027 (pay later).
- **Dedicated Desk 12:** booked by a test customer (`@example.test`) for 13 Dec 2026 - 12 Jan 2027.
- **Dedicated Desk 09** has nothing in the term, so it is the one free desk.

None of them is a block, a hold, a pass or an internal booking. The test checks this every run: the monthly picker's
Booked list equals the hot desks plus the desks that have booked time on some day of the term in this view.

### API

`GET /api/reports/daily-bookings/availability?date=yyyy-MM-dd&category=desk|cabin|meetingRoom|virtualOffice&from=HH:mm&to=HH:mm&locationId=`
— `[HasPermission("REPORT.VIEW")]`, read-only, staff only (customers 403). `date` defaults to today (IST); `category`
is required (any letter case); `from` / `to` are optional 24-hour times (`24:00` allowed for To). 400
`VALIDATION_ERROR` on `date`, `category`, `from` or `to` (From must be before To). `locationId` narrows to one
location; the page sends neither `locationId` nor `from` / `to`.

```json
{ "date": "2026-12-16", "category": "meetingRoom", "locationId": null, "from": null, "to": null,
  "summary": { "total": 2, "available": 1, "partly": 1, "booked": 0, "notAvailable": 0, "closed": 0 },
  "resources": [ { "workspaceId": 21, "code": "BDR-M-03", "name": "Board Room", "locationId": 2, "locationName": "RR Nagar",
      "opens": "08:00", "closes": "21:00", "status": "partly",
      "freeRanges": [ { "from": "08:00", "to": "09:50" }, { "from": "11:10", "to": "13:40" }, { "from": "15:00", "to": "21:00" } ],
      "busy": [ { "kind": "booking", "from": "10:00", "to": "11:00", "startUtc": "...", "endUtc": "...", "wholeDay": false,
                  "bookingId": 123, "bookingNumber": "REG-...", "who": "Customer name", "customerName": "Customer name", "note": null } ],
      "note": null } ],
  "terms": [], "passesWithoutResource": 0, "meetingRoomGapMinutes": 10, "calculatedUtc": "..." }
```

`kind` is `booking`, `hold` (who = "Payment pending") or `block` (who = "Blocked", note = the block's notes or reason).
For Virtual Office, `terms` lists `customerPassId, passNumber, customerName, planName, validFrom, validTo, status, note`
(note "Internal" / "Deleted account"). No schema change; nothing is stored.

### Files (added for this part)

- `backend/src/Regalis.Infrastructure/Services/DailyBookingAvailabilityService.cs` (new).
- `DailyBookingReportDtos.cs`: the availability DTOs and `IDailyBookingAvailabilityService`.
- `DailyBookingReportService.cs`: the day parsing moved into `DailyBookingReportRules.ParseDay` (shared; same rule).
- `DailyBookingReportController.cs`: the `availability` action.
- `existing-files.diff`: now **2 added lines** in `DependencyInjection.cs` (the second registers
  `IDailyBookingAvailabilityService`). Also uses `MeetingRoomRules` (meeting-room-slots kit) and the existing
  `MonthlyTerm` class (already in the deployed build, decompiled); both are in the Dev API.
- Frontend: `DailyBookingReport-DB1.js` (tiles are buttons, the panel); `apply.mjs` revision
  `daily-booking-report-3`, then `-4` when the From / To filter was removed.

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
  route inside the REPORT.VIEW group of `index-DI5X4c9f.js`. In `sw.js` it sets revision `daily-booking-report-4` for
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
python -I deploy\daily-booking-report\tests\e2e_daily_booking_availability.py
python -I deploy\daily-booking-report\tests\ui_daily_booking_availability.py
node --test deploy\daily-booking-report\tests\daily-booking-report.test.mjs
```

### Availability details tests (17 Dec, :82/:8082 and again on :81/:8080, same results)

| Suite | Result |
|---|---|
| `e2e_daily_booking_availability.py` | 58/58 |
| `ui_daily_booking_availability.py` | 43/43; after the From / To filter was removed: 40/40 on :81/:8080 |
| `e2e_daily_booking_report.py` (re-run) | 45/45 |
| `ui_daily_booking_report.py` (re-run) | 34/34; again 34/34 on :81/:8080 after the removal |
| `daily-booking-report.test.mjs` | 13/13 |
| `frontend/tests/*.test.mjs` | 24/24 |

The e2e seeds its own rows on a far-future day (and a 2020 day for finished bookings): a monthly desk, a 2-hour
booking, a block, a live and a stale hold, bookings by a staff and a deleted account, cancelled / expired /
soft-deleted bookings, bookings ending at IST midnight and running past closing, meeting-room bookings with the
changeover, a cabin, Virtual Office terms and a day pass. It checks every status, free range and busy entry, the
From / To window of the endpoint, a Sunday, validation and access. It also checks that for every workspace and every whole hour the
panel is free exactly when `/book`'s hourly availability offers the hour (on the test day and on 18 and 22 Dec 2026),
and the monthly picker case above. It confirms the tile counts are unchanged. All rows are deleted at the end.

## Install on local Dev (done 17 Dec)

The DLLs are built on top of exactly what :81 ran: the customer-followups build plus this kit. The parallel kits
crm-visitor-email and crm-report-charts are not in this build, as they were not on :81 either.

1. Stopped the :81 API.
2. Kept the four `Regalis.{API,Application,Domain,Infrastructure}` DLLs (and PDBs) in
   `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`.
3. Copied the new four in and started the API as `start-local.cmd` does; `/health` 200.
4. Re-ran the e2e and UI tests against :81 / :8080 (results above).

Availability details: the same steps again, keeping the DLLs it replaced in
`replaced-dlls\20261217-before-daily-booking-availability`.

## Deploy order for the server (when asked; not done)

1. The earlier kits first, if not on the server (reports-analysis, expiring-bookings and meeting-room-slots at least).
2. Database: `20261217120000_DailyBookingReportMenu.sql`.
3. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build, publish.
4. Frontend: `node deploy/daily-booking-report/frontend/apply.mjs <site frontend folder>`, after the earlier kits'
   `apply.mjs`.
5. Check: Reports & Analysis > Daily Booking Report shows today's numbers; change the date; click Desk and compare
   with `/book` for the same day.

## Rollback

- Frontend: `git checkout <previous> -- frontend/assets/index-DI5X4c9f.js frontend/sw.js`, delete
  `DailyBookingReport-DB1.js`, then bump the `sw.js` revision again.
- Backend: restore the previous DLLs (Dev copy: `D:\Regalis\local-dev\api\replaced-dlls\20261217-before-daily-booking-report`),
  or revert the two-line diff and delete the four new files. To remove only the availability details, restore
  `replaced-dlls\20261217-before-daily-booking-availability`.
- Database: `20261217120000_DailyBookingReportMenu_Rollback.sql`.
