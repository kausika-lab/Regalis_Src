# A pass that holds a desk (17 Dec 2026)

Four dedicated desks at RR Nagar. Three booked for a month from 18 Dec. One day pass
bought for the same day. Book Workspace still offered the fourth desk.

It was right to. Buying a pass wrote **one row** to `TRN_CustomerPass` — a customer, a
location, a plan and two dates. That table has no `WorkspaceId`. No booking was written.
So no desk anywhere was marked, and every screen that asks "is this desk taken?" — which
asks only `TRN_Booking` and `TRN_WorkspaceBlock` — correctly answered no.

This kit makes a pass hold a real desk, and counts the ones that do not.

Installed on the **local Dev stack only**. Not on UAT or production.

## What changed

| # | Requirement | Decision | What was done | Where |
|---|---|---|---|---|
| 1 | Pick a desk when buying a pass | The buyer chooses; the desk is held for the whole pass. | A **Pick your desk** grid on Book Pass, under the first visit date. Taken desks stay on the list, greyed and unclickable with a "Booked" badge, and hot desks with a **"Walk-in only"** badge, like the Book Workspace picker. Payment is refused until a desk is chosen. The desk goes out as `workspaceId` on the purchase. | `PassesPage-CxAkHUg-.js`, `PassDeskService` (new), `PassesController` |
| 2 | Track it properly | Reuse bookings. Do not invent a second kind of reservation. | The purchase writes a `TRN_Booking` row with **`BookingSource = 3 (Pass)`** and **`CustomerPassId`** set — two columns that have existed since the first migration and were NULL in **every row in the database**. Availability, the calendar, occupancy, the conflict rule and its range locks all understand it with no new code path. | `PassDeskService.HoldDeskAsync` |
| 3 | Do not sell the same desk twice | Check under the booking engine's own range locks, inside the purchase transaction. | `CountConflictsWithRangeLocksAsync` with `UPDLOCK, HOLDLOCK`. Two members paying at the same instant cannot both get the desk; the loser is refused with `WORKSPACE_NOT_AVAILABLE` and, because it is one transaction, is not charged. | `PassDeskService` |
| 4 | Give the desk back | Cancelling the pass cancels the booking. | `ReleaseDeskAsync` on pass cancellation and on an unpaid pay-later pass being released. The desk returns to sale the moment the pass dies. | `PassService` |
| 5 | A full day must grey out the pass | Grey the plan cards, not only the pay buttons. | When the chosen date has no free desk, all four plan cards grey out and read "No desk free on 18 Dec 2026". The date field stays live, so another date brings them back. | `PassesPage-CxAkHUg-.js` |
| 6 | Count passes that hold nothing | New `GET /availability/day-capacity`. | Desks − busy − passes-with-no-desk. **Passes that hold a booking are excluded**, because that booking is already in the busy count; charging the floor twice for one member would report a full house at half capacity. Covers passes sold before this kit. | `DeskCapacityService` (new) |
| 7 | The waiting-list button failed on click | Hide it until the API offers one. | `GET /waitlist/my` answering 404 now means "this API has no waiting list" and the join button and My waiting list card stay hidden. It reappears by itself once the `admin-customer` backend is deployed. | `PassesPage-CxAkHUg-.js` |
| 8 | My Passes should say which desk | — | A **Desk** row on the pass card, shown when the API reports one. | `PassesPage-CxAkHUg-.js` |

## Decisions that are yours to overturn

**Which desks a pass may take — only the dedicated ones.** A hot desk has no monthly
price because it is not anybody's desk: `DEK-D-01…05` are walk-in seating, first come
first served, so there is nothing to hold. The picker therefore offers the four dedicated
`DDK-*` desks and shows the five hot ones greyed, badged **"Walk-in only"** — on the list,
because the buyer should see the branch has them and why they are not on offer, greyed
the same way Book Workspace greys a desk it cannot sell. The rule is `PricePerMonth is
null`, the same column the monthly view draws its line from, and it is enforced twice:
when the list is drawn, and again in `HoldDeskAsync` (`WORKSPACE_WALK_IN_ONLY`), because
the workspace id arrives from the client and a greyed card in a browser is not a rule.

That leaves a gap you may want to close: a Single Day pass at **₹800** holds a dedicated
desk that sells at **₹1,000/day** or **₹2,000/month**, and a 20-Day Pack at ₹12,800 holds
one for twenty days. Either price the passes against the desk they now hold, or let a
pass hold nothing and go back to walk-in seating only — in which case this kit's picker
should not ship. **Decide this before it leaves Dev.**

It also leaves the Single Day plan's own words wrong: `MST_PassPlan.Description` still
reads "One day credit for walk-in shared seating", which is no longer what the buyer gets.
That is seeded data and a pricing statement, so this kit does not rewrite it.

**A pack holds its desk for its whole run.** A 20-Day Pack holds one desk for twenty
consecutive days, closed days included. The alternative — a desk per visit, chosen at
check-in — needs a check-in screen that does not exist yet.

**The booking carries no money.** Amounts are zero and the pass holds the invoice and the
payment. A booking priced at its own rate would double-count the sale in every revenue
report. Reports that count *bookings* rather than money will now see pass bookings; that
is the point, but it does change booking counts.

**Desk selection is optional in the API.** `WorkspaceId` is the last parameter of
`PurchasePassRequest` and nullable, so existing callers compile and keep working, and a
pass bought without one behaves exactly as passes do today.

## API

| Method | Route | Auth | Notes |
|---|---|---|---|
| GET | `/api/passes/desk-options?locationId&passPlanId&date` | PASS.CREATE | The desks a day pass may hold for its whole run, taken ones flagged. Empty list for a plan that takes no desk. |
| GET | `/api/availability/day-capacity?locationId&workspaceTypeId&date` | BOOKING.VIEW | `{date, locationId, workspaceTypeId, isClosed, deskCount, desksBusy, passesSold, free}`. `free` is never below zero. |

`POST /api/passes/purchase` gains optional `workspaceId`, and the refusals
`WORKSPACE_NOT_AVAILABLE`, `WORKSPACE_WRONG_LOCATION`, `WORKSPACE_NOT_BOOKABLE`,
`NO_DESK_FREE`, `LOCATION_CLOSED` (HTTP 400, the usual envelope).

No new permission codes. **No schema change and no migration** — the two columns this
turns on were already there.

## Files

```
frontend/apply.mjs                 idempotent patch of the Book Pass chunk + sw.js
frontend/assets/PassesPage-CxAkHUg-.js            the patched chunk, as applied
backend/src/Regalis.Application/Availability/DeskDayCapacityDto.cs    new
backend/src/Regalis.Application/Availability/IDeskCapacityService.cs  new
backend/src/Regalis.Application/Passes/PassDeskOptionDto.cs           new
backend/src/Regalis.Application/Passes/IPassDeskService.cs            new
backend/src/Regalis.Infrastructure/Services/DeskCapacityService.cs    new
backend/src/Regalis.Infrastructure/Services/PassDeskService.cs        new
backend/existing-files.diff        hand edits: AvailabilityController, PassesController,
                                   PurchasePassRequest, CustomerPassDto, PassService,
                                   DependencyInjection
shots/                             the screenshots named below
```

## Deploy order (when asked; not done)

1. **Front end alone is safe** and is what runs in Dev now: `node frontend/apply.mjs <frontend dir>`.
   `/passes/desk-options` 404s on the current API, so the picker never renders and the
   screen behaves exactly as it did. Changes 5, 7 and 8 work regardless.
2. **Backend**: copy `backend/src/**`, apply `backend/existing-files.diff` by hand,
   rebuild, deploy. The picker appears by itself the moment the endpoint answers.

There is no step 3: no SQL to run.

## Trying it before the API is built

**There is no .NET SDK on this machine** (runtime 8.0.31 only), so nothing here can
compile the C# above, and the screen hides its picker while `/passes/desk-options`
answers 404.

`local-dev/pass-desk-shim.mjs` stands in for the three routes, straight from SQL, so the
flow can be used and tested now. Set `REGALIS_PASS_DESK_SHIM=1` in
`local-dev/local.env.cmd` and restart the website window. See `local-dev/README.md`.

It is test scaffolding, not this kit. It re-implements these rules in SQL and the two can
drift: a test that passes against it proves the screen, the payload and the data design,
not the API that will ship. Re-run the checks below after the real build, and delete the
shim then.

## Tested (local Dev stack, 17 Dec 2026)

Every result below is the front end against the real API, with the new endpoints served
by the shim or stubbed in the browser over CDP. Each run made its own customer and
deleted it afterwards; the end-to-end run deleted every row it wrote.

**End-to-end through the shim** (`e2e_passdesk.mjs`, a Single Day pass for 22 Dec holding
`DDK-D-12`, bought with the sandbox gateway): **20 passed, 0 failed**.

- `desk-options` answers 200 and lists all nine desks: the four dedicated ones free, the
  five hot ones `WalkIn` and not selectable
- the purchase wrote `REG-000033`: `WorkspaceId 12`, `BookingSource 3`, `Status 2`,
  `TotalAmount 0.00`, window `2026-12-21T18:30` → `2026-12-22T18:30` — the IST day, to the
  minute
- the picker then shows `DDK-D-12` as `Booked` and the other three dedicated desks free
- **`/availability/workspaces` shows it booked too** — the point of the whole exercise:
  Book Workspace can no longer sell the desk a pass holder is coming for
- a second buyer is offered it greyed rather than hidden
- cancelling the pass set the booking to `5` and freed the desk again
- **buying a pass against a hot desk holds nothing.** The shim cannot refuse the
  purchase — it only runs after the API has committed — so it refused the hold and said
  so loudly (`pass 10028 -> REJECTED`); the kit's C# refuses the purchase itself with
  `WORKSPACE_WALK_IN_ONLY`. The invariant the test asserts is the same either way: no
  booking
- nothing left behind: 0 bookings, 0 passes, 0 live users

The live screen against the shim renders "Pick your desk — 4 of 4 free. 5 hot desks are
walk-in seating and cannot be held.", the four dedicated desks selectable and the five hot
ones greyed and badged "Walk-in only", pay buttons disabled until one is chosen, console
clean. (`shots/desk-picker-walkin-greyed.png`)

Desk picker (`deskpick.mjs`, headless Chrome):

- **Against the real API** (`/passes/desk-options` → 404): picker absent, "Pay online"
  enabled, console clean — today's behaviour, unchanged. (`shots/deskpick-live-before.png`)
- **With the endpoint stubbed** (9 desks, 3 taken): picker renders; both pay buttons
  disabled before a desk is chosen; clicking a taken desk selects nothing (it is
  `disabled`); choosing Dedicated Desk 12 selects it and enables "Pay online".
  (`shots/deskpick-stub-before.png`, `shots/deskpick-stub-after.png`)
- The purchase body on the wire carried the desk:
  `{"passPlanId":1,"validFrom":"2026-12-21","workspaceId":12,"paymentMethod":"gateway",…}`.
  The purchase itself was intercepted and failed, so nothing was created; the one
  sandbox payment row the gateway step left behind was deleted.

Full-day greying (nine `TRN_WorkspaceBlock` rows over every desk for 18 Dec, removed after):

- All four plan cards `disabled`, each reading "No desk free on 18 Dec 2026"; line
  "Every desk is taken that day. Pick another date."; waiting-list button gone; console
  clean. (`shots/passes-full-after.png`, and `shots/passes-full-before.png` for the before)
- Switching the date to 19 Dec in place re-enabled all four cards and "Pay online" — no
  dead end. (`shots/recover-after-date-change.png`)
- `POST /api/waitlist` confirmed 404 on this build, which is what the hiding is for.
- `apply.mjs` run twice: the second run reports every edit as already applied.
- `node --input-type=module --check` passes on the patched chunk.

Book Workspace was checked and needed no change: flipping booking 10027 to Confirmed made
`/availability/workspaces?includeBusy=true` return `isAvailable: false` for `DDK-D-12`
alone, and the pick list greys and badges it. Restored to Cancelled afterwards.

## Noticed, not fixed

`/availability/monthly` returns `unavailableReason: "Booked"` for the five hot desks
`DEK-D-01…05`, which have no booking at all — they are simply not sold by the month
(`PricePerMonth` is NULL). The front end already has the right label (`NoMonthlyPrice` →
"No monthly price"); the API never sends it, so a half-empty floor reads as fully booked.
One line in the monthly availability service.
