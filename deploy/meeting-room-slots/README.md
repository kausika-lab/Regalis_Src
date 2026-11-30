# Meeting Room: one date, whole hours, an "hour + gap" grid and a gap between bookings (30 Nov 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit that the local Dev API carries (the compile tree links billing-finance, profile-email,
customer-portal, admin-customer, customer-10, crm, wifi, offers, coupons, quotation-invoice, quotation-account,
admin-booking, quotation-payment and po-last-used-defaults), and the earlier kits' `BookWorkspacePage-MB2.js`
(customer-ux, past-dates, admin-booking, quotation-payment): its text is this kit's anchors.

## What was asked

Customer Portal > Book Workspace > Meeting Room:

1. One **Date** field instead of From date / To date. A Meeting Room booking covers one date (no multi-day
   whole-day ranges).
2. **Duration**: no 30 minutes and no 1.5 hours. 1, 2, 3, 4, 5, 6, 7, 8 hours stay.
3. A **10-minute gap** between every Meeting Room booking, shown in the slots and enforced by the server.
4. **Timings** (user decision): an "hour + 10 minutes" grid. Start times are the location's opening time (IST),
   then every 70 minutes: 08:00, 09:10, 10:20, 11:30, 12:40, 13:50, 15:00 ... A booking is N whole hours and ends
   at start + N hours. No other Meeting Room booking or block on the same room may fall within 10 minutes before
   the start or 10 minutes after the end. A start is shown only if the booking ends by closing time.

Only the Meeting Room type. Desk, Cabin (monthly), Virtual Office and everything else behave as before.
User decision: **Admin > Bookings > New booking** follows the same rules (it renders the same page), and the
server gap applies to every Meeting Room path: customer hold, staff on-behalf hold, the old `/bookings/admin`, and
extensions.

## How Meeting Room is recognised

By its workspace type code, **`MST_WorkspaceType.TypeCode = 'MEETING_ROOM'`** (Dev: type 3, "Meeting Room";
rooms 19 Meeting Room 01 and 21 Board Room at RR Nagar). Never by the display name. The code is
`MeetingRoomRules.TypeCode` on the server and `/^MEETING_ROOM$/` on the page (the page already reads `typeCode`
for Desk and Cabin the same way).

## The rules, and where the server checks them

| Rule | Where |
|---|---|
| Start times: opening time, then every (60 + gap) minutes, while the booking ends by closing | `AvailabilityService.GetSlotsAsync` (new private `GetMeetingRoomSlotsAsync`) draws them; `BookingService.ValidateBookingRulesAsync` refuses any other start (422) on quote, customer hold, staff on-behalf hold and `/bookings/admin`; `BookingMutationService.ValidateWindowAsync` on reschedule |
| Whole hours (60 ... `Booking.MaxMinutes`, 480 on Dev) | `ValidateBookingRulesAsync` (422 "booked by the whole hour"); the existing min / max checks still run; extensions must be whole hours (`ExtendAsync`, 422) |
| The gap before and after | **`BookingEngineLocks.CountConflictsAsync`**, the one locking conflict check every write goes through (hold, confirm, gateway completion, staff booking, reschedule, extension): for a Meeting Room the window is widened by the gap on both sides, under the same UPDLOCK / HOLDLOCK range locks (409 `The selected slot is no longer available`). Shown in `GetSlotsAsync` (slot available only while some room is free from start - gap to end + gap), `GetAvailableWorkspacesAsync` (the room greyed out) and `CheckAsync` |
| Every other type | Gap 0 and the slot granularity, exactly as before. The global `Booking.SlotGranularityMinutes` (30) is not touched |

The gap is the new setting **`Booking.MeetingRoomGapMinutes`** (10; admin-editable on the Settings screen). The grid
step follows it (60 + gap). Setting it to 0 gives an hourly grid and no gap. "Whole hours" is the rule itself, not a
setting. The quote endpoint stays advisory, as before: it checks the grid and hours but does not reserve; the hold
is where the gap is enforced.

## Front end (`BookWorkspacePage-MB2.js`, customer portal and admin New booking)

- Meeting Room: the date field is labelled **Date**, the To date field is gone, and the To date follows the Date,
  so the page never builds a whole-day range for a meeting room.
- Duration: the shared list (`bookings-CeZsOhV5.js`, 30 ... 480) is filtered on this page to whole hours for a
  Meeting Room only. The shared list is unchanged.
- Start times come from `GET /availability/slots?...&durationMinutes=<chosen>`, so a longer duration shows fewer
  starts (8 hours: 08:00 ... 12:40) and a start is greyed out when the booking plus the gap does not fit. The slots
  reload when the duration changes; a chosen start that is still free stays chosen.
- Hint: "Booked by the whole hour on one date · pick a start time below · start times leave a 10-minute gap
  between bookings". The number is read from the spacing of the server's start times, not written into the page.
- Desk, Cabin, Virtual Office and Customisation: unchanged (Customisation keeps From date / To date).

## Existing bookings that are off the new grid

Dev has 18 active Meeting Room bookings, 11 in the future (30 Nov), e.g. REG-000187 Board Room 9 Dec 10:00-11:00,
and whole-day ones (08:00-21:00, 780 minutes) on 10, 11 and 12 Dec. They are **not changed**. They still show in
every list and still block: a grid start is unavailable on that room when the booking falls inside start - gap to
end + gap (for 9 Dec, Board Room 09:10 and 10:20 are taken by the 10:00-11:00 booking, 11:30 is free). The e2e
checks every future confirmed one (section 5). Rescheduling one moves it to a grid start and keeps its duration;
extending one needs whole hours. A Pending hold made before the install and next to another booking with less than
the gap would be refused at confirmation (409); holds last 10 minutes, so this only matters at the moment of install.

## Where this differs from the brief, or needs a decision

- **Slots without a duration** (`GET /availability/slots` for a meeting room with no `durationMinutes`) now return
  the 1-hour grid instead of 30-minute slots. Only this page asks for meeting-room slots; the seat waiting list
  reads desks only.
- **Reschedule** (API only; no screen opens it): the new start must be a grid start; the booking keeps its duration
  even when it is not whole hours (old bookings). Say if old bookings should be refused instead.
- **Blocks** (housekeeping / admin) are not refused when created inside a booking's gap; a block only stops new
  bookings. Not asked.
- The **setting is read twice**: through `ISettingService` (60-second cache) for the slot lists, and straight from
  `MST_AppSetting` in the lock SQL (like `Booking.PendingHoldMinutes` there). After a change of the gap, the screen
  can disagree with the lock for up to a minute.

## Database

`db/migrations/20261130120000_MeetingRoomGap.sql` (rollback `_Rollback.sql`): inserts
`Booking.MeetingRoomGapMinutes` = 10 (group Booking, int, admin-editable) when missing. One transaction, idempotent.
No table, column, permission or menu change. Dev was backed up first:
`RegalisWorkSpace_Dev_20261130_before_meeting_room_slots.bak` (SQL Server backup folder of `SQLEXPRESS2025`).
No booking data was changed.

## API

| Call | Change |
|---|---|
| `GET /api/availability/slots` | New optional `durationMinutes` (read for meeting rooms only; whole hours, otherwise 1 hour). Meeting room: grid starts, `endUtc` = start + duration, available only with the gap free. Other types: unchanged. |
| `GET /api/availability/workspaces`, `POST /api/availability/check` | Meeting room: busy when anything falls inside the gap. |
| `POST /api/bookings/quote`, `POST /api/bookings`, `POST /api/admin/on-behalf/{customerId}/bookings`, `POST /api/bookings/admin` | Meeting room: whole hours and a grid start (422), the gap (409 on the hold / staff booking). |
| `POST /api/bookings/{id}/confirm`, gateway completion | The gap, through the same lock. |
| `PUT /api/bookings/{id}` (reschedule), `POST /api/bookings/{id}/extend` | Meeting room: grid start (reschedule), whole hours (extend), the gap (both). |

## Files

- Backend new: `backend/src/Regalis.Infrastructure/Services/Bookings/MeetingRoomRules.cs` (type code, setting key,
  grid, whole-hour and grid checks). No registration needed (static helper).
- Backend existing, `backend/existing-files.diff` (apply by hand on the server source; 94 changed lines):
  `IAvailabilityService.cs` (optional `durationMinutes`), `AvailabilityController.cs` (query parameter),
  `AvailabilityService.cs` (meeting-room slots, gap in workspace list and check), `BookingEngineLocks.cs` (gap in
  the lock SQL, three extra parameters), `BookingService.cs` (`ValidateBookingRulesAsync`),
  `BookingMutationService.cs` (`ValidateWindowAsync`, `ExtendAsync`). The diff is against the decompiled local-dev
  build with all earlier kits; check each hunk against the server source, which has drifted.
- Frontend: `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`): patches `BookWorkspacePage-MB2.js`; `sw.js` revision `meeting-room-slots-1` (that chunk and
  `index.html`).
- Database: the two migration scripts above.
- Tests: `tests/e2e_meeting_room_slots.py`, `tests/ui_meeting_room_slots.py`.

## Tests (local Dev, mail to the SMTP sink on 127.0.0.1:2525)

| Script | Result |
|---|---|
| `tests/e2e_meeting_room_slots.py` | **42 / 42**, section 6 (staff paths: on-behalf off-grid, 1.5 hours, gap, on-grid, old `/bookings/admin`) skipped: no admin credentials were available. Those paths call the same `ValidateBookingRulesAsync` and lock as the customer hold. |
| `tests/ui_meeting_room_slots.py` (1366 and 390 px) | **17 / 17**; the admin New booking part skipped for the same reason (same page, same code as the customer view). |
| `node --test frontend/tests/` | 24 / 24 |
| Regression of earlier kits' scripts | **Not run**: each needs `REGALIS_ADMIN_EMAIL` / `PASSWORD` (and some a known customer password). The e2e covers the unchanged paths this kit touches: Desk and Cabin slots (30-minute grid), monthly availability, desk holds back to back. |

The e2e covers: the grid for 1, 2 and 8 hours; quote / hold refusals (off grid, 30 / 90 / 150 minutes, past closing,
over the maximum); holds exactly one gap apart allowed; an off-grid booking or a block inside the gap refuses the
hold and shows the room taken (slots, workspace list, check); desks without a gap; confirm through the sandbox
gateway; extend (30 minutes refused, into the next booking or a block's gap refused); reschedule (off grid refused,
grid accepted); every future confirmed Dev meeting-room booking still blocks.

```
set SINK_MAIL_DIR=<folder the SMTP sink writes .eml files to>& set PYLIB=<websocket-client>& set SHOTS_DIR=<optional>
set REGALIS_ADMIN_EMAIL=...& set REGALIS_ADMIN_PASSWORD=...      (optional: runs the staff checks)
python -I deploy\meeting-room-slots\tests\e2e_meeting_room_slots.py
python -I deploy\meeting-room-slots\tests\ui_meeting_room_slots.py
```

Test data: each run signs up `mrs-<run>@example.test` / `mrsui-<run>@example.test` through the normal sign-up
(the code is read from the sink), books on a free day 3-8 weeks ahead, and cancels every booking at the end
(the confirmed one refunds to that customer's wallet). Test blocks are deleted. The customers stay: account
deletion refuses an account with wallet money.

## Deploy order (when asked; not done)

1. The earlier kits first, if not on the server.
2. Database: `20261130120000_MeetingRoomGap.sql`.
3. Backend source (Regalis-live): copy `backend/src/**`, apply `existing-files.diff`, build, publish.
4. Frontend: `node deploy/meeting-room-slots/frontend/apply.mjs <site frontend folder>`, after the earlier kits'
   `apply.mjs`.
5. Check: Book Workspace > Meeting Room shows Date, 1-8 hours, 08:00 / 09:10 / 10:20 ...; Desk still by the month.

## Rollback

- Backend: restore the previous DLLs (Dev copy: `D:\Regalis\local-dev\replaced-dlls\before-meeting-room-slots`),
  or revert the diff and delete `MeetingRoomRules.cs`. Bookings made on the grid stay valid under the old rules.
- Frontend: `git checkout <previous> -- frontend/assets/BookWorkspacePage-MB2.js frontend/sw.js`, then bump the
  `sw.js` revision again.
- Database: `20261130120000_MeetingRoomGap_Rollback.sql`, after the DLLs (with the kit installed, a missing row
  means the built-in 10 minutes).
