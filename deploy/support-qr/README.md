# Support & Contact on its own page (25 Dec 2026)

Local Dev only. Not on UAT or production. Branch `support_qr`, not pushed.

What was asked: a separate Support & Contact page with its own sign-in; keep the one inside
the portal as well, both doing the same job. A QR card was built onto My Workspace and then
**withdrawn on request (25 Dec)** — nothing of this kit appears in the member portal.

What it is: a public route **`/help`**, outside the portal shell, that signs the member in
itself and then raises tickets, lists them and carries the conversation — against the same
endpoints the portal screen uses. It is reached by its URL or by a QR printed off-site;
the portal does not link to it.

**Frontend only. The API and the database are untouched.** Everything the page needs
already exists: `/settings/public` (anonymous), `/auth/login`, `/ticket-categories`,
`/tickets`, `/tickets/{id}`, `/tickets/{id}/messages`, `/tickets/{id}/attachments`. Adding a
second way in did not need a second way to store anything, and a ticket raised at `/help` is
indistinguishable from one raised at a desk — same table, same number series, same queue.

## What changed

| # | Requirement | Decision | What was done | Where |
|---|---|---|---|---|
| 1 | A separate Support & Contact page | A public route, not a portal screen. | `/help` renders with no session and no sidebar: the support number, email and hours (anonymous `GET /settings/public`), and a sign-in card. Phone-first, 560px column, follows the light/dark theme. | `SupportDeskPage-SQ1.js` (new), `index-DI5X4c9f.js` |
| 2 | …with login | The portal's own login, in a card. | Same `POST /auth/login` with `portal: "customer"`, the same session store, the same Google button, the same detour to `/verify-otp` when the address was never verified. **No second credential path.** | `SupportDeskPage-SQ1.js` |
| 3 | Keep Support & Contact in the portal, both doing the same job | Leave `/support` alone; give `/help` the same three jobs. | Raise a ticket (category → subject, description, priority), read your tickets, open one and reply or attach a photo. The portal screen is not edited at all. | `SupportDeskPage-SQ1.js` |
| 4 | Store the ticket raised by whom | Take it from the session, never from the URL. | The ticket is created with the member's bearer token; the API fills `CustomerId` from `ICurrentUser`. A QR carries no identity, so a photographed code grants nothing. | the existing `POST /tickets` |
| 5 | ~~A QR on My Workspace~~ **withdrawn 25 Dec** | Asked for, built, then removed on request: no QR and no link to `/help` anywhere in the member portal. | `SupportQr-SQ1.js` deleted, `MyBookingsPage-Jm2rP9kD.js` reverted to its committed state. The sidebar's own **Support & Contact** row is older than this kit and was not touched. | — |
| 6 | Match the user panel's theme | A self-contained cream/gold palette. | The page read the global theme tokens, so it went near-black under `data-theme=dark` while the sign-in page stayed cream. It now carries the sign-in page's own `--auth-*` values as `--sd-*`, the Regalis logo instead of a text wordmark, and an autofill override so Chrome cannot grey the inputs. | `SupportDeskPage-SQ1.js` |

## Decisions that are yours to overturn

**The address is `/help`.** Short, because it is read off a screen and sometimes typed:
`myregalis.com/help`. It is the route line in `apply.mjs` and nothing else. Worth settling
**before anyone prints it on a sticker**, because a printed QR cannot be edited.

**Nothing about the member would be in a printed code.** Any QR made for this page encodes
one URL and no token, so the page has to ask who they are. That is the trade: one sign-in on
the phone, against a code that would otherwise be a bearer token printed on a desk, working
for anyone who photographed it.

**The page is unreachable from inside the portal.** By your instruction of 25 Dec. A member
already signed in uses the sidebar's Support & Contact screen; `/help` is for the phone.

**Staff are sent away.** A staff account cannot sign in at the customer portal (the API
refuses it), and a staff session that is already open sees a line pointing at
`/admin/tickets` instead of the form. Staff work tickets; they have never raised them here,
and `/help` does not change that.

**The issue type is picked the way the portal picks it** — the category's "other/general"
type, else its first — so the two screens write the same row. If the issue type should be a
real choice, it should become one on both screens at once, not just this one.

**No guest tickets.** Someone who is not a member gets the phone number and the email
address, and nothing else. You asked for sign-in so the ticket carries a name; a guest form
would be a second, unattributed queue and an open door for spam.

## Files

```
deploy/support-qr/
  README.md
  frontend/apply.mjs                        idempotent patcher; fails loudly on a missed anchor
  frontend/assets/SupportDeskPage-SQ1.js    the /help page
  tests/e2e_support_qr.mjs                  the endpoints, end to end (18 checks)
  tests/ui_support_qr.mjs                   the screens in headless Chrome (17 checks)
  shots/                                    what the tests saw
```

Patched in place (both already revalidate in `web.config`, so no cache change is needed):

```
frontend/assets/index-DI5X4c9f.js           the lazy chunk and the public route /help
frontend/sw.js                              revisions support-qr-4
```

The new chunk is hand-written and named, not hashed. `/assets/*` is cached for a year,
so **a later fix to either one ships as `-SQ2`**, with the name changed in `apply.mjs` — the
same rule the visitors, Wi-Fi and assets kits follow.

## Apply

```
node deploy/support-qr/frontend/apply.mjs frontend
```

Idempotent: a second run reports every edit as already done. Each edit must match exactly
once; if an anchor has moved the script writes nothing for that file and says so. No
migration, no API deploy, no `MST_Menu` row — `/help` is public and deliberately not in the
sidebar.

## Tested (local Dev stack, 25 Dec 2026)

Both suites make their own customer, clean up every row they wrote, and report what is left
behind. The API was the repo's `api/` build; no backend change was needed to pass them.

**`node deploy/support-qr/tests/e2e_support_qr.mjs` — 18 passed, 0 failed.**

- the contact block answers with no token, and carries a number and an email
- an anonymous `POST /tickets` is **401**, and so is the category list — the page cannot
  raise a ticket for a stranger even if it tried
- the member signs in; a staff account is refused at the customer portal
- the ticket is raised (`201`, `TKT-000008`) and **the row is filed under that member's
  `CustomerId`** — read back from `TRN_Ticket`, not from the screen
- it appears in `/tickets/my`, the reply lands on the thread, a PNG attaches
- another member gets 403 on it and does not see it in their list
- left behind: 0 tickets, 0 live users

**`node deploy/support-qr/tests/ui_support_qr.mjs` — 19 passed, 0 failed** (headless Chrome,
420px phone viewport, CDP):

- `/help` with no session: sign-in card, contact details, **no ticket form**, no portal
  shell, `<meta name=robots content=noindex>`, tab titled Support & Contact
  (`shots/help-signed-out.png`)
- signing in happens on the page itself; it then greets the member by name and shows the
  five categories (`shots/help-signed-in.png`)
- raising one from the form returns `TKT-000009`, and `TRN_Ticket.CustomerId` is that
  member — the whole point of the exercise (`shots/help-raised.png`)
- the thread shows the reply; the ticket is listed under Your tickets
  (`shots/help-thread.png`)
- the member portal carries **no QR card and no link to `/help`** — `/bookings` has no
  `support-qr` element and no "Need help?" text (`shots/my-workspace-clean.png`)
- the portal's own `/support` is untouched and lists the ticket raised on the phone
- the browser console logged nothing at all

Also checked by hand: `/help` at desktop width with `regalis-appearance` set to **dark** —
it stays cream/gold like the sign-in page (`shots/dark-help.png`) — and `apply.mjs` run
twice, the second run reporting every edit as already done.

## Noticed, not fixed

- **`/my-workspace` is a redirect to `/bookings`**, and the page it lands on is still titled
  "My Bookings" while the sidebar says My Workspace. Older than this kit.
- Nothing in the product generates a QR for `/help` any more. If the front desk wants a
  printed one it has to be made outside the app, from a fixed address rather than
  `window.location.origin`, so a code made on Dev cannot point at Dev.
- `/help` has no rate limit of its own. The sign-in behind it uses the API's `auth` policy,
  which is the limit that matters, but a printed public address is worth watching.
