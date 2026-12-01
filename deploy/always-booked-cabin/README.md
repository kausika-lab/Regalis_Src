# always-booked-cabin (30 Nov 2026)

"The Throne", the 1-seater cabin with workspace code **CAB-C-03**, is always shown as **Booked** and can never be
booked, in the customer portal (Book Workspace) and in Admin > Bookings > New booking, for any date, hour or
monthly term.

## How it works

No API change. The kit uses the existing workspace-block feature:

- **Database:** `db/migrations/20261130140000_AlwaysBookedCabin.sql` adds one block on CAB-C-03, from the time
  it is run until 31 Dec 2099 (`BlockReason` 2 = InternalUse, note `Always booked`). The API already treats an
  active block as occupied:
  - the monthly list reports the cabin as unavailable with reason `Blocked`;
  - the hourly and daily list reports it as unavailable;
  - monthly bookings, hourly holds and admin on-behalf bookings are refused ("The selected slot is no longer
    available").
- **Front end:** `frontend/apply.mjs` changes `BookWorkspacePage-MB2.js` so that a monthly card with reason
  `Blocked` reads **Booked** (it read "Not available"). Agreed on 30 Nov 2026: this applies to **every** blocked
  workspace, including maintenance and housekeeping blocks. In the hourly and daily lists a taken workspace was
  already greyed out and labelled "Booked". The script also bumps the precache revision in `sw.js`.

Things that do not change:

- Existing bookings on CAB-C-03 are not cancelled. The migration lists any that end in the future.
- Admin > Calendar shows the block as "Blocked · InternalUse — Always booked". An admin can release it there to
  make the cabin bookable again.
- Occupancy reports leave blocked hours out of the available hours, so the cabin drops out of the figures
  instead of looking empty.
- The price quote endpoint (`POST /bookings/monthly/quote`) still prices the cabin. The page never asks for a
  quote on a taken card, and the booking itself is refused.

## Install (UAT, then production)

1. Back up the database.
2. Run `db/migrations/20261130140000_AlwaysBookedCabin.sql` against the database. It prints
   `Always-booked block added on CAB-C-03: 1`, or "not found" if the code differs on that server. In that case,
   change `@code` at the top of the script to The Throne's workspace code and run it again. Re-running it adds
   nothing. Review any bookings it lists in its last result.
3. Run `node deploy/always-booked-cabin/frontend/apply.mjs <site frontend folder>` and copy the changed
   `assets/BookWorkspacePage-MB2.js` and `sw.js` if you patch a copy. Each edit says `OK`, and a second run
   says `already done`.
4. No API restart is needed.
5. Check: in the customer portal, Book Workspace > Cabin > 1 month: The Throne is greyed out, reads "Booked"
   and can't be clicked. Repeat in Admin > Bookings > New booking.

## Rollback

- **Database:** run `db/migrations/20261130140000_AlwaysBookedCabin_Rollback.sql`. It releases the block and the
  cabin is bookable again.
- **Front end:** in `BookWorkspacePage-MB2.js`, put back `Blocked: "Not available"` in place of
  `Blocked: "Booked" /* always-booked-cabin kit */`, and the previous revision of that chunk in `sw.js`.

## Tests (local Dev)

- `tests/e2e_always_booked_cabin.py` runs API checks. It needs the SMTP sink on :2525 and these environment
  variables: `SINK_MAIL_DIR`, `REGALIS_ADMIN_EMAIL`, `REGALIS_ADMIN_PASSWORD`. It covers:
  - the block row;
  - the monthly list for 1, 3 and 12 months from 2 start dates;
  - the hourly and daily lists for 3 days × 3 hours × 1 h and 8 h;
  - monthly and hourly bookings refused, for the customer and the admin on-behalf;
  - no booking row created;
  - the front-end label.

  Dev's CAB-C-03 has no monthly price, so the test gives it one for the run and then restores it. That way only
  the block can refuse the monthly booking. Result on 30 Nov 2026: **65/65 passed**.
- `tests/ui_always_booked_cabin.py` is the headless Chrome check of the cabin cards, in the customer portal and
  Admin > New booking, at 1366 px and 390 px. The page books cabins by the month only, so it has no hourly step
  to check. Result on 30 Nov 2026: **67/67 passed**. Screenshots are in `evidence/`.
