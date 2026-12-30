# workspace-monthly-terms

29 December 2026. The monthly terms on the admin Workspaces screen become **four separate
options** — 1, 3, 6 and 12 months — each with its own **On sale** tick, the same way
Membership plans are switched on and off.

Before, the block was a read-only price list: all four terms, always, for any desk or
cabin with a Price / month. Now each one can be switched off on its own; an off-sale term
keeps its price on the card, struck through, with a neutral **Inactive** badge beside it —
the same treatment an inactive Membership plan gets.

![Desks screen: dedicated desks and hot desks on monthly terms, 6 months off sale on Hot Desk 01](shots/desks-terms.png)

![Cabins screen with the four terms on each cabin](shots/cabins-terms.png)

---

## What it changes

| | |
|---|---|
| Screens | Admin → Workspaces (Desks, Cabins, Meeting Rooms, and the combined list) |
| Files | `frontend/assets/WorkspacesPage-WC2.js`, `frontend/sw.js` |
| Database | one row in `MST_AppSetting` |
| API | **nothing** — `GET`/`PUT /api/settings` already do all of it |
| Permission | the ticks only show with `WORKSPACE.EDIT`; saving needs `SETTING.EDIT` |

## Which workspaces get the ticks

Desks, cabins and hot desks alike — **any workspace with a Price / month**. One rule
decides it, and it is the server's own rule: a workspace is walk-in only while it has no
monthly price. `PassDeskService` reads `PricePerMonth` exactly that way
(`PricePerMonth == null` → `"WalkIn"`).

This kit removes a second, weaker copy of that rule from the screen. The block used to
test the *name* — `/^\s*hot desk/i` against `workspaceName` — and refuse monthly terms to
anything matching, so a hot desk could not be sold by the month even with a price set, and
a hot desk named something else slipped through. Now:

| | |
|---|---|
| Desk, cabin or hot desk **with** a Price / month | four ticks |
| Hot desk **without** one | "Walk-in only while it has no monthly price. Set Price / month in Edit to offer monthly terms." |
| Any other workspace without one | "No monthly price — set Price / month in Edit to offer monthly terms." |
| Meeting rooms | unchanged — they are sold by the hour |
| Virtual offices | unchanged — they point at Membership |

So to put a cabin or a hot desk on monthly terms, give it a Price / month in **Edit**; its
four ticks appear immediately. Clear the price again and it goes back to walk-in.

On 29 Dec 2026 the Dev data was given monthly prices on the house ratio the dedicated
desks already used — month = 2 × day: **hot desks ₹1,600**, **cabins ₹4,400**. UAT and
production carry their own prices and are untouched by this kit; set them there the same
way, in Edit.

## Where the setting lives

One key, `Workspace.MonthlyTerms`, in `MST_AppSetting`. The value is a JSON object keyed
by `WorkspaceId`, holding the months still on sale:

```json
{"9": [1, 3, 12], "14": [1, 12]}
```

A workspace **absent** from the object has all four terms on sale, so `{}` is exactly the
old behaviour. That is what the migration seeds, and it is why the row can be added before
the screen is updated without changing anything anyone sees.

Deciding this with a settings key rather than a new table is deliberate: it needs no EF
model, no entity, no controller and no API release, which is what makes the admin half
shippable on its own. If the server side later grows a real table, the same JSON is easy
to read once and migrate.

## Install

Run the migration **first** — `PUT /api/settings` refuses a key that is not already in
`MST_AppSetting`, so without it the ticks draw but saving fails with a toast.

```
sqlcmd -S localhost -d RegalisWorkSpace_UAT -E -C -I -b ^
  -i db\migrations\20261229000000_WorkspaceMonthlyTermsSetting.sql

deploy-workspace-monthly-terms.cmd
```

The `.cmd` backs up the two files it touches to
`C:\inetpub\wwwroot\Regalis_backup_20261229_workspace_terms`, then applies the kit.
Re-running is safe: every edit reports `already done`.

**Undo:** copy the backup back over `frontend\`, then run
`db\migrations\20261229000000_WorkspaceMonthlyTermsSetting_Rollback.sql`. Deleting the row
puts every workspace back on all four terms.

## Tests

```
node deploy\workspace-monthly-terms\tests\ui_workspace_terms.mjs
```

34 checks against the running stack, driving headless Chrome over CDP — no npm packages.
It signs in on the admin portal, reads the block, clicks ticks, and confirms each change
reached the database through the API. It restores `Workspace.MonthlyTerms`, and any
Price / month it set, to whatever it found on the way out — including after a failure.

Last run: **34 passed, 0 failed.**

Covered: four ticks with the right labels; all on sale by default; no badge while all are
on; turning a term off clears the tick, shows the badge and reaches the database; it
survives a reload; the last remaining term cannot be turned off; turning one back on
works; cabins show the block; no console errors.

For walk-in seating it checks both halves of the rule: an unpriced hot desk has no ticks
and says how to enable them, the same hot desk given a Price / month shows four ticks and
its terms can be switched off, and clearing the price puts it back to walk-in.

---

## What still needs the API

**This kit is the admin half.** An administrator can set the terms and they persist, but
customers do not yet see the effect: the Book Workspace screen still offers all four
terms, and `POST /api/bookings/monthly` still accepts any of them.

That half cannot be built from this repository:

- Customers cannot read the setting. `SETTING.VIEW` and `SETTING.EDIT` belong to
  **Administrator only**, and `GET /api/settings/public` returns a fixed DTO
  (company and support details), not arbitrary keys.
- The C# source is not here. This is the deployment repo; the source lives on the build
  machine at `C:\Users\Administrator\Downloads\Regalis` — and this workstation has the
  .NET **runtime only**, so nothing can be compiled or tested against it here.

To finish it, on the build machine:

1. **Expose the terms to customers.** Either add `monthlyTerms` (an `int[]`) to the
   workspace DTO that `GET /api/workspaces` already returns, or add the parsed key to the
   `/api/settings/public` DTO. The first is better: the Book Workspace screen already has
   the workspace in hand when it draws the term cards.
2. **Enforce it.** `POST /api/bookings/monthly` and `/api/bookings/monthly/quote` should
   refuse a `months` value that is off sale for that workspace, with a
   `BusinessRuleException` in the style of `PassDeskService`'s `WORKSPACE_WALK_IN_ONLY`.
   A tick in a browser is not a rule — the workspace id and month count arrive from the
   client.
3. **Hide it.** In `BookWorkspacePage-MB2.js`, filter `MONTH_TERMS` (line 178) by the
   terms the chosen workspace offers.

Until then, treat the ticks as a catalogue the front desk honours, not one the booking
engine enforces.

## Not included: a price per term

Each term still costs `Price / month × months`, plus GST, exactly as before — the figures
on the cards are unchanged.

Per-term pricing was left out on purpose. The client sends only
`{workspaceId, startDate, months}`; the **server** returns the price. A custom price
entered here would show on the admin card but would not be what the customer is charged or
invoiced, so the two would disagree on money. It needs the same API release as the
enforcement above, and belongs with it.

Membership does have its own ladder — ×2.85 / ×5.40 / ×10.20 for 3, 6 and 12 months, a
5/10/15% discount — across all five plan families. If Workspaces should discount longer
terms the same way, that is the shape to copy, and it needs the server to price it.
