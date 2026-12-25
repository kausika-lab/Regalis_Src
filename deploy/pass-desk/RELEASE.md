# Releasing pass-desk to production

Decided 25 Dec 2026: **ship at today's pass prices and reprice later**, build on
**AMSTAGSERVER**. Read `README.md` first — this file is only the running order.

Everything below runs **on AMSTAGSERVER**. None of it can be done from the desktop: that
machine has no .NET SDK (runtime 8.0.31 only) and no route to the server.

## What you are shipping

A frontend chunk **and** an API change, together. They are not separable: the patched
Book Pass page calls `GET /api/passes/desk-options`, which production's API does not
serve. Ship the frontend alone and the picker simply never renders (that is by design and
is safe, but it is also pointless).

**No SQL. No migration.** `BookingSource` and `CustomerPassId` have existed since the
first migration.

## Known, accepted at release time

- **Pricing is deliberately unresolved.** A Single Day pass at ₹800 will hold a dedicated
  desk that sells at ₹1,000/day or ₹2,000/month. Accepted on 25 Dec; revisit before it
  matters commercially.
- **`MST_PassPlan.Description` for Single Day still reads "One day credit for walk-in
  shared seating"**, which stops being true the moment this ships. Seeded data, one
  UPDATE, not included here because it is a pricing statement.
- `/availability/monthly` reports `unavailableReason: "Booked"` for the five hot desks
  that simply have no monthly price. Pre-existing; see README "Noticed, not fixed".

## 0. Before you start

Run the read-only check against **`RegalisWorkSpace_PROD`**:

```
db\data-fixes\20261225_booking_number_sequence_CHECK_readonly.sql
```

If it says `BEHIND`, bookings on production are **already** failing on a duplicate
`UX_Booking_Number` and this release will not fix that. Run
`db\data-fixes\20261225_booking_number_sequence_resync.sql` on that database first.

Why this matters here specifically: on Dev that exact drift was caused by
`local-dev\pass-desk-shim.mjs`, this kit's own scaffolding, which minted booking numbers
with `MAX(BookingNumber)+1` and never advanced `MST_NumberSequence`. It blocked every
booking on Dev from 17 to 25 Dec. The shim has since been fixed to allocate from the
sequence, and the kit's e2e cleanup no longer skips when a run dies early — but the shim
must not reach a server either way (step 2).

## 1. Build the API

```
cd C:\RegalisBuild
git fetch && git checkout -b release-20261225 origin/main
```

Then, in the API source tree:

1. Copy `deploy\pass-desk\backend\src\**` into the matching folders.
2. Apply `deploy\pass-desk\backend\existing-files.diff` **by hand** — six files:
   `AvailabilityController`, `PassesController`, `PurchasePassRequest`, `CustomerPassDto`,
   `PassService`, `DependencyInjection`.
3. Build and publish as the 17 Dec release did (`publish_20261225`), copying only the
   `Regalis.*` dll/exe/xml.

This is the first time any of this C# has ever been compiled. Expect to fix compile
errors in the hand-applied diff; that is the step the shim was hiding.

## 2. Retest against the real API — not the shim

Everything in README "Tested" was proved against `pass-desk-shim.mjs`, which re-implements
the rules in SQL. A pass there proves the screen, the payload and the data design; it does
not prove the API you just built.

```
set REGALIS_PASS_DESK_SHIM=            REM must be OFF
node deploy\pass-desk\tests\e2e_passdesk.mjs
```

Expect 20/20, and re-check by hand the four the shim could not honestly prove:

- a hot desk is **refused at purchase** with `WORKSPACE_WALK_IN_ONLY` (the shim could only
  refuse the hold afterwards, because it runs after the API has committed)
- two simultaneous buyers: the loser gets `WORKSPACE_NOT_AVAILABLE` **and is not charged**
- cancelling the pass sets the booking to `5` and the desk returns to sale
- `/availability/workspaces` reports the desk busy, so Book Workspace cannot sell it

Then delete the shim and clear `REGALIS_PASS_DESK_SHIM` from `local-dev\local.env.cmd`.

## 3. UAT

```
cd C:\inetpub\wwwroot\Regalis_Src
git pull origin main
node deploy\pass-desk\frontend\apply.mjs frontend
```
Deploy the API build to UAT, then buy a pass end to end there and confirm the desk shows
as busy on Book Workspace.

## 4. Production

Elevated:
```
deploy\production\promote-uat-to-prod.cmd
```
No migration argument. Restarting the API signs everyone out once
(`Auth:EndSessionsOnRestart`).

## 5. Verify from outside

```
curl -s https://myregalis.com/assets/PassesPage-CxAkHUg-.js | findstr /C:"/passes/desk-options"
curl -s https://myregalis.com/sw.js | findstr /C:"PassesPage-CxAkHUg-.js"
```
The first must match; the second must read revision `pass-desk-1`, not `pass-card-trim-1`.
A 200 on its own proves nothing — production serves `index.html` for every unknown path.

## Rollback

Frontend: restore the backup `promote-uat-to-prod.cmd` took
(`C:\inetpub\wwwroot\Regalis_Prod_backup_<stamp>`). API: redeploy the previous publish
folder. Nothing to undo in the database — but any pass bought in the meantime will have
written a `TRN_Booking` row with `BookingSource = 3`, and those rows stay.
