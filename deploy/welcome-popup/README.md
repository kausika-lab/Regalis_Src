# Customer Portal: one-time Welcome pop-up (1 Dec 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit that the local Dev API carries (the compile tree links billing-finance through
invoice-pdf-more-details), the customer portal's onboarding guard `RGonbGuard` in `index-DI5X4c9f.js` as the
earlier kits left it (its text is this kit's anchor), and the shared `Modal-BtdVDo1B.js`.

## What was asked

After a new customer registers and signs in, show a Welcome pop-up inside the Customer Portal (not email or
WhatsApp):

- Title **Welcome to Regalis Workspace!**
- "Thank you for registering with Regalis Workspace. We're delighted to have you with us!"
- "Explore our workspace solutions and enjoy a seamless booking experience."
- A **Get Started** button closes it and opens the customer's dashboard.
- Only once per newly registered customer; never for existing customers; the app's own look; desktop and mobile.

User decision: a **database flag** on the customer record. Existing customers are set to already welcomed; new
customers start at not welcomed (normal registration and Google sign-up); admin-created customers: our choice.
An endpoint marks it seen. If that call fails, the pop-up still closes for this session. Customers only.

## What the customer sees

- Register -> enter the emailed code -> sign in (the existing flow). The customer lands on the customer home and
  the pop-up opens over it: the app's Modal (dimmed, blurred overlay, cream card, gold primary button), the Regalis
  crown, the title and the two lines exactly as above, and **Get Started** in the footer.
- **Get Started**: marks it seen, closes it, opens the customer home (`/`) from whatever page the customer is on.
- The close button (X), Escape and a click outside also mark it seen and close it, without changing page. (The
  brief allowed this; the customer is never trapped.)
- If the "seen" call fails, the pop-up still closes, Get Started still opens the home page, and it does not come
  back in that browser session (`sessionStorage`). The server flag is still 0 then, so it shows again at the next
  sign-in in a new session. That is the brief's "close it for this session".
- A first Google sign-in creates the account with an incomplete profile, so the existing onboarding form comes
  first; the pop-up opens when the customer reaches the portal after onboarding.
- Mobile (390 px): the modal fits the screen and Get Started is full width. Desktop: the button sits right in the
  footer like every other dialog.
- Staff never see it: the gate lives inside the customer portal's routes only, checks `userType === 1`, and the API
  answers `show: false` to staff anyway. The admin portal makes no call to the new endpoint.

## How the flag is set, per account-creation path

`MST_User.WelcomeShown bit NOT NULL`, default constraint `DF_User_WelcomeShown = 0`. The EF model does **not**
map the column, so no existing insert or update changes: EF never sends it, and every new row gets the default.

| Path | On insert | Pop-up |
|---|---|---|
| Every row that existed when the migration ran (all customers and staff) | set to **1** by the migration | never |
| Self-registration (`POST /api/auth/register`, then verify, then sign in) | 0, `CreatedBy` NULL (anonymous) | **yes**, once |
| First Google sign-in (`AuthService.CreateGoogleCustomerAsync`, decompiled) | 0, `CreatedBy` NULL (anonymous) | **yes**, once, after onboarding |
| Admin -> Customers -> Add New Customer (`POST /api/customers`) | 0, `CreatedBy` = the admin | no: settled to 1 at the customer's first check |
| Admin -> Users -> New user as a customer (`POST /api/users`), CRM convert, quotation account, Excel import | 0, `CreatedBy` = the staff user | no: settled to 1 at the customer's first check |
| Staff accounts | 0 (new) / 1 (existing) | never (customers only) |

**Our choice for admin-created customers: no pop-up**, as the brief suggested: they did not register themselves.
They are told apart by `CreatedBy`: the audit interceptor (decompiled) stamps it with the signed-in user, which is
NULL on the two anonymous self-service paths and the staff member on every staff path. Rather than edit each
admin path, `GET /api/customer/welcome` sets the flag to 1 the first time such a customer is checked and answers
`show: false`. (On Dev all 3 Google-linked customers have `CreatedBy` NULL, as the decompiled code predicts.)

A customer who started registering before the migration but had not entered the code yet (status
PendingVerification) was an existing row, so the migration set them to 1 too and they will not see the pop-up when
they finish. That follows the rule "all existing customers = 1"; there were none on Dev (no customer row in that
status).

## Rules (server)

- `GET /api/customer/welcome` -> `{ show }`. Signed in, no permission code (like `/api/profile`); always the
  caller's own row through `ICurrentUser`, no id parameter. `show` is true only for a customer (user type 1) whose
  row has `WelcomeShown = 0` and `CreatedBy` NULL. Reading does not consume it.
- `POST /api/customer/welcome-seen` -> `{ show: false }`, sets `WelcomeShown = 1` for the caller. Idempotent.
  Staff get **403** (`AUTHORIZATION_FAILED`); nothing changes.
- Both: 401 without a token.
- The flag is a UI preference, written with one SQL `UPDATE ... WHERE UserId = @me AND WelcomeShown = 0`: no
  `TRN_AuditLog` row, `ModifiedDate` / `ModifiedBy` untouched.
- Unchanged: the sign-in reply, `/auth/me`, `/profile` and every DTO (no new field). Registration, Google sign-in,
  onboarding and every admin create path run exactly as before.

## Where this differs from the brief, or was decided here

- The brief suggested exposing the flag "in the profile/me or login response". It is a separate
  `GET /api/customer/welcome` instead, so no existing DTO or service changes (smaller server diff: one DI line).
- Admin-created customers: no pop-up (above).
- Close button / Escape / outside click count as "seen" (the brief allowed closing other ways).

## Database

`db/migrations/20261201130000_UserWelcomeShown.sql` (rollback `20261201130000_UserWelcomeShown_Rollback.sql`).
One transaction, idempotent: when the column is missing it is added with a temporary default of 1 (SQL Server fills
the existing rows), that default is dropped and `DF_User_WelcomeShown DEFAULT (0)` added. No `UPDATE` runs, so a
second run can never mark a newly registered customer as welcomed. No trigger, no permission, no menu row, no
setting. Rollback drops the constraint and the column (take the API part out first; nothing else reads it).

Local Dev: backup `RegalisWorkSpace_Dev_20261201_before_welcome_popup.bak` (SQL Server backup folder), then applied
(run twice: second run "already exists; nothing changed"; rollback run twice and the migration applied again).
Result: 317 rows, all `WelcomeShown = 1`.

## API

| Call | Change |
|---|---|
| `GET /api/customer/welcome` | **New**, signed in. 200 `{ show: bool }`. |
| `POST /api/customer/welcome-seen` | **New**, signed in, customers only (403 for staff). 200 `{ show: false }`. |

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Auth/WelcomePopup/WelcomePopupContracts.cs` (`WelcomeStatusDto`, `IWelcomePopupService`)
  - `Regalis.Infrastructure/Services/WelcomePopup/WelcomePopupService.cs` (the rules; SQL on the unmapped column)
  - `Regalis.API/Controllers/WelcomePopupController.cs` (`[Route("api/customer")]`, `[Authorize]`)
- Backend existing, `backend/existing-files.diff` (apply by hand): `DependencyInjection.cs`, one registration
  (2 lines with its comment). Nothing else.
- Frontend `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`):
  - copies **`assets/WelcomePopup-WP1.js`** (new chunk: the pop-up, its two calls, the session fallback)
  - patches `index-DI5X4c9f.js`: `RGonbGuard` renders `RGwelcomeGate` beside its `<Outlet/>`; the gate lazy-loads
    the chunk for a signed-in customer only (1 edit)
  - `sw.js` revision `welcome-popup-1` for both files and index.html
- Tests: `tests/e2e_welcome_popup.py`, `tests/ui_welcome_popup.py`, `tests/welcome-popup.test.mjs`,
  `tests/wp_fixtures.py` (test customers) and `tests/qa_accounts.py` (sign-in helper, copied from
  admin-add-customer).

## Tests (local Dev, 1 Dec 2026, mail to the SMTP sink on 127.0.0.1:2525)

| Script | Result |
|---|---|
| `tests/e2e_welcome_popup.py` | **34 / 34**: column, type and default; every pre-migration row = 1; no token 401 (both); real self-registration (register, code from the sink, verify, sign in): flag 0 / CreatedBy NULL, show true, reading does not consume it, seen -> 200 and 1, then false also after a new sign-in, seen again harmless; Google-style row: true, then seen; Add New Customer and New user (customer): flag 0 with CreatedBy = admin, first check false and settled to 1; existing customer false on two sign-ins; admin false, seen 403, admin flag unchanged; one customer's seen does not touch another's; sign-in reply, `/auth/me`, `/profile` unchanged (no new field), `/menus/my`, duplicate register still the generic 200, `/customers` 200 |
| `tests/ui_welcome_popup.py` (1366 and 390 px) | **36 / 36**: new customer signs in -> pop-up over the home page, exact title and lines, crown, Get Started in the footer, the app's modal; Get Started closes it, home open, flag 1; reload and a new sign-in: none; My Bookings opens; 390 px: inside the viewport, no sideways scroll, Get Started full width; the X closes it, flag 1, page unchanged; seen call blocked: still closes and Get Started goes from /bookings to /, flag stays 0, no repeat in the session; existing customer and admin-added customer: none (admin-added settled to 1); admin portal: none and no call to the endpoint; no uncaught script errors |
| `tests/welcome-popup.test.mjs` | **5 / 5** (exact text; endpoints and close-on-failure; gate in the bundle once, customers only, syntax check; sw.js; apply.mjs on a CRLF copy, idempotent, stops on a missing anchor) |
| `node --test frontend/tests/` | 24 / 24 (unchanged) |

Two test corrections while building, not code: the Google-style rows first shared one `GoogleId`, which the
unique index `UX_User_GoogleId` refused; and the UI script's sign-in now waits and retries when the API's sign-in
rate limit (5 a minute per IP) refuses it. The first UI run had 8 failures, all from that rate limit (the sign-in
never happened); one of them (B.6) had passed falsely because the pop-up never opened, so B.6 now requires B.2.

What the scripts cannot do: a real Google sign-in needs a Google ID token. The Google path is covered by inserting
a row exactly as `CreateGoogleCustomerAsync` does (anonymous, so `CreatedBy` NULL, flag left to the default), plus
a password so the script can sign in. Self-registration is the real API flow; the Register *page* itself is not
driven in the browser (it is unchanged; after the code the customer signs in on the normal sign-in page, which the
UI script does).

**Sign-ins for the tests.** `REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` when set; otherwise
`tests/qa_accounts.py` inserts a short-lived ADMIN `qa-wp-admin-<run>@example.test` with a random in-memory
password and soft-deletes it at the end. Admin-created test customers get a known password set by SQL so the script
can sign in as them.

Test data: customers `qa-wp-<run>-*@example.test` are soft-deleted by the scripts (inactive, refresh tokens
revoked; their wallets and the staff "new customer" alerts stay, as for any deleted customer).

```
set SINK_MAIL_DIR=<sink mail folder>& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\welcome-popup\tests\e2e_welcome_popup.py
python -I deploy\welcome-popup\tests\ui_welcome_popup.py
node --test deploy\welcome-popup\tests\welcome-popup.test.mjs
```

## Local Dev install (done 1 Dec 2026)

- Database backup and migration as above.
- Built in a compile tree in the session scratchpad (a copy of the invoice-pdf session's tree plus this kit's
  links; not in the repo); `Regalis.API/Application/Domain/Infrastructure/Shared` DLLs + PDBs copied to
  `D:\Regalis\local-dev\api` (the replaced ones kept in the scratchpad), API restarted with mail to the sink.
- `node deploy\welcome-popup\frontend\apply.mjs frontend`.

## Server deploy order (when asked; not done)

1. Database: back up, then `sqlcmd -S <server> -d <database> -E -C -I -b -i db\migrations\20261201130000_UserWelcomeShown.sql`.
   Run it **once, before** the new API goes live and before anyone registers on the new build: rows created after
   it are "new customers".
2. In `Regalis-live\backend`: add the three files under `backend/src` to their projects; apply
   `backend/existing-files.diff` (one registration in `DependencyInjection.cs`). Build, publish the API.
3. Front end: `node deploy\welcome-popup\frontend\apply.mjs <site frontend folder>` (or copy the repo's
   `frontend/assets/WelcomePopup-WP1.js`, `frontend/assets/index-DI5X4c9f.js` and `frontend/sw.js`).
4. Check: register a test customer -> pop-up once; sign in as an existing customer and as an admin -> none.

## Rollback

- Front end: put back the previous `index-DI5X4c9f.js` and `sw.js` (`git checkout` of the commit before this kit)
  and delete `assets/WelcomePopup-WP1.js`. With only this step the pop-up is gone; the API part is harmless.
- API: remove the three files and the registration line, publish again (or put back the previous DLLs).
- Database (after the API part is out): `20261201130000_UserWelcomeShown_Rollback.sql`.
