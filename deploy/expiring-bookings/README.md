# Admin dashboard: "Expiring Bookings" replaces "Workspace Availability" (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit that the local Dev API carries (the compile tree links billing-finance ... po-last-used-defaults,
meeting-room-slots and admin-add-customer). The front-end anchors are in `AdminDashboardPage-DgTMoJ1J.js` as the crm
kit left it. Nothing here touches the always-booked-cabin or invoice-pdf-layout kits; `sw.js` is patched on top of
their current content.

## What was asked

Admin > Dashboard: remove the **Workspace Availability** card (Desks / Cabins / Meeting Rooms occupied today, Virtual
Office active) and put an **Expiring Bookings** card in the same place. Each row: customer name, booking ID
(REG-xxxxxx), workspace type, booked space, start date, expiry date, days left; soon-to-expire rows highlighted;
soonest first; live data that follows the location picked in the top bar. Same design. Today's Bookings and the
stat tiles stay as they are.

## The rules (defaults chosen with the brief; easy to change)

| Rule | Value | Where to change |
|---|---|---|
| Which bookings | Desk or Cabin booked **by the month** (`TRN_Booking.BillingMonths` set), status **Confirmed** or **CheckedIn**, not yet ended (`EndUtc` > now). Not Pending holds, Cancelled, Expired, Completed or NoShow; not ordinary hourly / daily bookings; never a Meeting Room (type code `MEETING_ROOM`) | `ExpiringBookingsService` |
| Virtual Office | An **Active** pass on a `MEM-VIRTUAL-*` plan (that is how a Virtual Office is sold). Type shows "Virtual Office", the booking ID column shows the **pass number** (MEM-000123), the space column shows the **plan name** ("Virtual Office - Monthly"). Not passes awaiting payment, cancelled or expired, and not other memberships (MEM-HOT-*, MEM-CABIN*-*) | `ExpiringBookingRules.VirtualOfficePlanPrefix` |
| Expiry date | The last IST day of the term: for a booking the IST date of `EndUtc` (exclusive, so an end at IST midnight belongs to the day before; Dev monthly bookings end at 21:00 IST); for a pass its `ValidTo` | `ExpiringBookingRules.ExpiryDateOf` |
| Window | Expiry date from today (IST) to today + **30** days | setting `Dashboard.ExpiringBookingsWindowDays` |
| Amber badge | **7** days left or fewer | setting `Dashboard.ExpiringBookingsWarnDays` |
| Red badge | **2** days left or fewer; the last day reads "Ends today" | setting `Dashboard.ExpiringBookingsUrgentDays` |
| Order | Expiry date, then end time, then reference | |
| Rows on the card | **6**, with "Showing 6 of N expiring in the next 30 days" under them when there are more | `EXPIRING_ROWS` in the dashboard chunk |
| Location | The location picked in the top bar (`locationId`), all locations when none | |

The three settings are in `MST_AppSetting` (group Dashboard, admin-editable on the Settings screen; read through
`ISettingService`, so a change shows within 60 seconds). A missing row means the built-in number above.

## Screen (`AdminDashboardPage-DgTMoJ1J.js`)

- Same card component, same place (second card of the row under the tiles), title **Expiring Bookings**, a
  **View All** link styled like Today's Bookings' (to Admin > Bookings; that page has no URL filters to pre-set).
- Rows reuse Today's Bookings' row markup (`.booking-row`): customer name; `REG-000123 · Desk · Hot Desk 01`;
  `Starts 02 Nov 2026 · Expires 01 Dec 2026`; and a badge with the app's classes: `badge--danger` (Ends today,
  1 day left, 2 days left), `badge--warning` (3-7 days), `badge--neutral` (more). Contrast checked >= 4.5 in light
  and dark themes.
- A booking row opens that booking (`/admin/bookings?booking=<id>`, the detail the Bookings page already opens from
  the URL). A Virtual Office row opens Passes > Membership (that page has no deep link to one pass). Today's
  Bookings rows still go to the Bookings list, unchanged.
- Empty: "No bookings expire in the next 30 days" in the app's empty-state style. Loading and error lines like the
  other card.
- A role that has the dashboard but neither BOOKING.VIEW nor PASS.VIEW (Dev: ACCOUNTANT, AUDITOR, SALES) sees
  "Your role cannot view bookings or passes." instead of rows.
- Today's Bookings now fetches only the bookings: the workspaces and workspace types it also fetched were for the
  availability card. Its rows and numbers are unchanged. `availability-Bq7nK2xR.js` is not changed (the page still
  imports its `istDate`; its unit test still passes).

## Where this differs from the brief, or needs a decision

- **Permission.** The endpoint is gated by `DASHBOARD.VIEW`, as asked. But ACCOUNTANT, AUDITOR and SALES hold
  DASHBOARD.VIEW without BOOKING.VIEW / PASS.VIEW, and the card shows customer names and booking numbers. So the
  server returns booking rows only with BOOKING.VIEW and Virtual Office rows only with PASS.VIEW (an empty list
  otherwise). Customers get 403, as on `/dashboard/admin`. Say if those roles should see the rows.
- **Pay-later Virtual Office passes** (status AwaitingPayment) are left out: the brief lists active terms only. A
  pay-later *booking* is Confirmed, so it is in. Say if unpaid Virtual Office terms should be listed too.
- **Other memberships** (MEM-HOT-*, MEM-DEDICATED-*, MEM-CABIN*-* passes) are not listed: the brief names monthly
  Desk / Cabin *bookings* and Virtual Office. Dev has 17 active MEM-HOT-1M passes. Easy to add the same way as
  Virtual Office if wanted.
- A booking whose last day is today drops off once its `EndUtc` passes (21:00 IST for Dev monthly bookings).

## Database

`db/migrations/20261201100000_ExpiringBookingsSettings.sql` (rollback `_Rollback.sql`): inserts the three settings
when missing. One transaction, idempotent (run twice on Dev). No table, column, permission or menu change.
Dev was backed up first: `RegalisWorkSpace_Dev_20261201_before_expiring_bookings.bak` (SQL Server backup folder of
`SQLEXPRESS2025`).

## API

`GET /api/dashboard/expiring-bookings?locationId=&days=&take=` — `[HasPermission("DASHBOARD.VIEW")]`, read-only.
`days` 1-366 (default: the setting), `take` 1-100 (default 6); out of range = 400 `VALIDATION_ERROR` on the field.

```json
{ "todayIst": "2026-12-01", "windowDays": 30, "warnDays": 7, "urgentDays": 2, "totalCount": 16,
  "items": [ { "kind": "Booking", "id": 20170, "reference": "REG-000191", "customerId": 30187, "customerName": "...",
               "workspaceTypeName": "Desk", "spaceName": "Dedicated Desk 09", "startDate": "2026-12-09",
               "expiryDate": "2027-01-08", "daysLeft": 38, "level": "neutral", "locationId": 2 } ] }
```

`kind` is `Booking` or `Pass` (Virtual Office; `reference` is then the pass number). No existing endpoint changes.

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Reporting/ExpiringBookingsDtos.cs` — `ExpiringBookingRowDto`, `ExpiringBookingsDto`, `IExpiringBookingsService`
  - `Regalis.Infrastructure/Services/ExpiringBookingsService.cs` — `ExpiringBookingRules` (keys, defaults, expiry date, level) and the service
  - `Regalis.API/Controllers/DashboardExpiringBookingsController.cs` — a separate controller, so `DashboardController` is not edited
- Backend existing, `backend/existing-files.diff` (apply by hand on the server source; 2 added lines):
  `DependencyInjection.cs` registers `IExpiringBookingsService`.
- Frontend: `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`): patches `AdminDashboardPage-DgTMoJ1J.js`; `sw.js` revision `expiring-bookings-1` (that chunk and
  `index.html`; the other kits' entries are kept).
- Database: the two migration scripts above.
- Tests: `tests/e2e_expiring_bookings.py`, `tests/ui_expiring_bookings.py`, `tests/expiring-bookings.test.mjs`,
  helpers `tests/qa_accounts.py` (copied from admin-add-customer, can also make a customer) and `tests/eb_fixtures.py`.

## Tests (local Dev, 1 Dec 2026; SMTP sink on 127.0.0.1:2525)

| Script | Result |
|---|---|
| `tests/e2e_expiring_bookings.py` | **43 / 43** |
| `tests/ui_expiring_bookings.py` (1366 and 390 px, light and dark) | **22 / 22** |
| `node --test frontend/tests/*.test.mjs deploy/expiring-bookings/tests/expiring-bookings.test.mjs` | **29 / 29** (24 existing + 5 new) |

The e2e seeds terms ending in 0, 1, 2, 3, 7, 8, 30 and 31 days, two Virtual Office passes (0 and 4 days) and the
cases that must stay out (Pending, Cancelled, Expired, hourly, Meeting Room, already ended, pass awaiting payment,
cancelled pass, pass 31 days out, hot-desk membership), and checks: every field, days left, the level at each
threshold, the order, `take`, `days`, `locationId`, 400s, 401 / 403 / an empty list for SALES, the count against an
independent SQL over all Dev data, the window and warn settings (changed, 62-second wait, restored), and that
`/dashboard/admin`, `/bookings` and `/bookings/{id}` still answer. The UI checks the card's place and content, the
badges and their contrast in both themes, 390 px, the row click, the location sent, the empty state (an empty API
answer substituted through the DevTools protocol: Dev has only one active location) and the SALES note.

```
set PYLIB=<websocket-client>& set SHOTS_DIR=<optional>
set REGALIS_ADMIN_EMAIL=...& set REGALIS_ADMIN_PASSWORD=...      (optional; otherwise temporary sign-ins)
python -I deploy\expiring-bookings\tests\e2e_expiring_bookings.py
python -I deploy\expiring-bookings\tests\ui_expiring_bookings.py
```

Test data: the terms must have started in the past, which the booking API refuses, so `eb_fixtures.py` inserts them
straight into Dev (numbers `REG-9<run><n>` / `MEM-9<run><n>`, note `QA expiring-bookings <run>`) for the run's own
`qa-eb-cust-<run>@example.test` customer, and **deletes** them at the end: they never went through the booking
engine, so there is no payment, invoice, wallet or history to keep. The temporary sign-ins `qa-eb-*-<run>@example.test`
(ADMIN, SALES, customer) are soft-deleted with their refresh tokens revoked. No mail is sent.

## Deploy order (when asked; not done)

1. The earlier kits first, if not on the server.
2. Database: `20261201100000_ExpiringBookingsSettings.sql`.
3. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build, publish.
4. Frontend: `node deploy/expiring-bookings/frontend/apply.mjs <site frontend folder>`, after the earlier kits'
   `apply.mjs`.
5. Check: Admin > Dashboard shows Expiring Bookings beside Today's Bookings; a row opens the booking.

## Rollback

- Backend: restore the previous DLLs (Dev copy: `D:\Regalis\local-dev\replaced-dlls\before-expiring-bookings`), or
  revert the diff and delete the three new files.
- Frontend: `git checkout <previous> -- frontend/assets/AdminDashboardPage-DgTMoJ1J.js`, then bump the `sw.js`
  revision again.
- Database: `20261201100000_ExpiringBookingsSettings_Rollback.sql`, after the DLLs.
