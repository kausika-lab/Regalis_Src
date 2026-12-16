# block-date-range kit (16 Dec 2026)

Admin > Calendar > **+ Block Workspace** gets **From Date** and **To Date** fields, so an admin can block a workspace for a range of dates.

## What it does

- The dialog has four fields: **From Date**, **From (IST)**, **To Date** and **To (IST)**. Both dates start as the date shown on the calendar.
- The block is **one continuous window** from the From date and time to the To date and time. For example, 16 Dec 09:00 to 20 Dec 12:00 is one block, and releasing it frees the whole range. The user chose this on 16 Dec 2026, over the other option of the same hours on each day.
- If To is not after From, the dialog shows an error and **Block** is disabled. Moving From Date past To Date moves To Date along with it. The To Date picker cannot go earlier than From Date.
- The title shows the range, for example `Block workspace · 2026-12-16 to 2026-12-20`.
- **Timeline fix:** the day timeline used to measure each item from the date it started. A block that began on an earlier day was drawn on later days as starting at its first day's start time. Every item is now measured from the viewed day's 07:00, so on its middle days a multi-day block fills the whole day.

## Backend

There is no backend change and no migration. `POST /calendar/block` already accepts any `startUtc`/`endUtc` (`CreateBlockRequestValidator` only requires End > Start). `CalendarService.BlockAsync` already refuses a window that overlaps occupying bookings, across the whole range.

## Files

| File | Change |
|---|---|
| `frontend/assets/AdminCalendarPage-Cw-YZzwr.js` | dialog fields, range check, `itemStyle(item, viewDate)` |
| `frontend/sw.js` | precache revision `block-date-range-1` for the chunk |

## Apply

```
node deploy/block-date-range/frontend/apply.mjs <frontend dir>
```

The script is idempotent: each edit must match exactly once, or that file is not written. It keeps the chunk's CRLF line endings. On a server, copy the two changed files over or run the script against the site's frontend folder. Users get the new chunk on their next visit, through the service worker.

## Tests

`tests/ui_block_date_range.py` runs headless Chrome against the local stack only (`PYLIB`, `REGALIS_ADMIN_EMAIL`, `REGALIS_ADMIN_PASSWORD`). The 16 Dec 2026 run passed **12/12**, with screenshots in `evidence/`. The test blocks DEK-D-01 about 40 days ahead and deletes its blocks afterwards (ReasonNotes `bdr-test-<run>`).
