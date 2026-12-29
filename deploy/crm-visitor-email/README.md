# CRM > Website Visitors: visitor's email (16 Dec 2026)

Installed on the **local Dev database only** (migration run, backup taken). The local Dev API on :81 still runs
the previous DLLs until it is restarted with this kit's build (see *Local Dev install*). Not on UAT or production.
Not committed, not pushed.

**Needs** the CRM kit (`deploy/crm`: `TRN_CrmVisitor`, `crm-track.js`, `CrmPages-CRM1.js`).

## What was asked

"In the Admin Portal > CRM > Website Visitors section, display the visitor's Email ID along with the existing
visitor details. Add an Email ID column to identify visitors who access our website. If a visitor is anonymous,
display their email ID once they log in or submit their details through an enquiry or callback form."

## What the admin sees

- Sessions table: a new **Email** column right after *Visitor*. It shows the email and, under it in small grey text,
  where it came from: **signed in** or **from enquiry**. An anonymous visitor shows "—".
- *Did they enquire?*: a visitor whose email is known but who has not enquired reads "Not yet" instead of
  "Anonymous". "Yes — <lead>" and the cream "Not yet — visit N" are unchanged.
- The visitor pop-up (click a row) has an **Email** line: "<email> (signed in)", "<email> (from enquiry)" or
  "Not known".
- The grey "What a visit can and cannot tell you" panel now says the email shows only once they sign in to the
  portal on that browser, or give it in the enquiry or callback form.
- Nothing else on the page changed (figures, sources table, filters, paging, the note under the table).

## Where the email comes from

1. **Sign-in (customers).** The tracker (`crm-track.js`) already gives each browser a random visitor id (cookie
   `rg_vid`). When a customer signs in on that browser, the tracker sends the id once, with the customer's token, to
   `POST /api/public/visits/identify`. The server stores the account on the visitor (`TRN_CrmVisitor.UserId`,
   `IdentifiedUtc`), and the list reads the account's **current** email from `MST_User`. Earlier anonymous pages of that
   browser therefore show the email too.
2. **Enquiry / callback / quote form.** These already create a lead and link the visitor to it (`LeadId`). The list
   shows the lead's email. A callback request often has only a phone number: then the row still shows "—" in Email
   (and "Yes — <lead>" in *Did they enquire?*).
   If both are known, the signed-in account's email is shown.

Rules:
- **Every active account** (changed 22 Dec 2026 at the user's request; it was customers only). A staff sign-in
  (admin, manager, sales…) is recorded the same way, so a browser used by an admin shows the admin's email. Inactive
  accounts are ignored (`identified: false`).
- **Latest sign-in wins.** If a second customer signs in on the same browser, the row shows the second customer.
- The tracker calls identify on each route change and again 1.5 s later (a sign-in saves the session just after the
  route change), and stops once the server says `identified` for that browser session and account (sessionStorage
  `rg-vid-id2`; the old `rg-vid-id` was set even when nothing was stored), only when it has a
  visitor cookie and a token, and only on the Regalis app itself (not with `data-all` on another site). Signed-in pages
  are **still not tracked** as page views.
- A lead's email is shown only to staff who can open that lead (the existing `Visible()` rule; a SALES user sees
  "a lead you cannot open" and no email for other people's leads). A signed-in customer's email is shown to everyone
  with `CRM.VISITORS.VIEW`.
- Visitors from before this change were never linked: they stay "—" until that browser signs in again.
- Retention is unchanged: the CRM job still deletes anonymous sessions after the CRM Settings period; a row linked to
  an account is deleted on the same schedule (the account itself is untouched).

**Privacy note.** The CRM build document listed "no visitor identification" as not built on purpose, and the CRM
privacy text said a visit never gives an email. This kit changes that on request: a customer's browsing on the public
pages is now tied to their account. Consider adding a line to the privacy notice.

## API

| Call | Change |
|---|---|
| `POST /api/public/visits/identify` | **New.** Needs a token (any signed-in user; 401 without). Body `{ visitorKey }`. 200 `{ identified: true/false }`. Any active account is stored (staff too since 22 Dec); unknown / blank key, inactive account -> `false`, nothing stored. |
| `GET /api/crm/visitors`, `GET /api/crm/visitors/{id}` | Each row gains `email` and `emailSource` (`"Signed in"`, `"Enquiry"` or null). Nothing removed. |

## Database

`db/20261216120000_CrmVisitorEmail.sql` (also in `db/migrations`): `TRN_CrmVisitor.UserId bigint NULL`,
`IdentifiedUtc datetime2 NULL`, filtered index `IX_CrmVisitor_User`. No foreign key (users are soft-deleted only).
Idempotent, one transaction. **Run it before the new API goes live**: the new API reads both columns on every visitor
query. Rollback: `20261216120000_CrmVisitorEmail_Rollback.sql` (put the old API back first).

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Crm/VisitorEmail/CrmVisitorIdentifyContracts.cs` (request, result, `ICrmVisitorIdentifyService`)
  - `Regalis.Infrastructure/Services/Crm/VisitorEmail/CrmVisitorIdentifyService.cs`
  - `Regalis.API/Controllers/CrmVisitorIdentifyController.cs` (`[Authorize]`, `api/public/visits/identify`)
- Backend existing, `backend/existing-files.diff` (apply by hand; made against the decompiled build, so the server
  source's syntax differs, the change is the same):
  - `CrmVisitor` entity: `UserId`, `IdentifiedUtc` (EF maps them by name; no configuration change)
  - `CrmVisitorRowDto`: `Email`, `EmailSource` added at the end with defaults
  - `CrmService` `ShapeVisitorsAsync` (in `CrmService.Insights.cs`): lead emails with the lead names, account emails
    for linked visitors
  - `DependencyInjection.cs`: one registration
  - API DLLs that change: `Regalis.API`, `Regalis.Application`, `Regalis.Domain`, `Regalis.Infrastructure`.
- Front end `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`): `crm-track.js` (identify), `assets/CrmPages-CRM1.js` (column, pop-up line, wording),
  `sw.js` revision `crm-visitor-email-1` for both.
- Tests: `tests/e2e_crm_visitor_email.py`, `tests/ui_crm_visitor_email.py`, `tests/qa_accounts.py` (copied from
  admin-add-customer, plus `make_customer`).

## Tests (local Dev, 16 Dec 2026)

Run against a copy of the Dev API with this build on :82 and the repo front end on :8082 (`local-dev/web-server.mjs`
with `REGALIS_WEB_PORT=8082 REGALIS_API_PORT=82`), Dev database migrated.

| Script | Result |
|---|---|
| `tests/e2e_crm_visitor_email.py` | **18 / 18**: identify without token 401, nothing stored; customer -> linked (UserId, IdentifiedUtc), repeat is a no-op; staff token / unknown key / blank key -> false, nothing stored; list row and pop-up show the email "Signed in"; anonymous row none; filters still work; enquiry form with email -> row shows it "Enquiry"; a second customer replaces the first; page views unchanged |
| `tests/ui_crm_visitor_email.py` (headless Chrome, 1366 and 390 px) | **14 / 14**: anonymous visit on /login sets the cookie and row; customer signs in -> tracker links the visitor; signed-in pages not tracked; admin sign-in on the same browser does not replace the customer; Email column after Visitor; the row shows email + "signed in" and "Not yet"; anonymous row "—"; pop-up Email line; 390 px no page-wide scroll; no script errors |
| `deploy/crm/tests/e2e_crm.py` (regression, same build) | **101 / 101** |

The first UI run had one failure in the test itself (the page has two tables; the header check read both); fixed in
the test, not the code.

Test data: temporary admin / customer sign-ins `qa-cve-*-<run>@example.test` are inserted into `RegalisWorkSpace_Dev`
and soft-deleted at the end; test visitor rows and the test lead are deleted. Nothing is left active.

```
set REGALIS_API_BASE=http://127.0.0.1:81& set REGALIS_WEB_BASE=http://localhost:8080& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\crm-visitor-email\tests\e2e_crm_visitor_email.py
python -I deploy\crm-visitor-email\tests\ui_crm_visitor_email.py
```

## Local Dev install

- Done: backup `RegalisWorkSpace_Dev_20261216_before_crm-visitor-email.bak` (SQL Server backup folder); migration run
  (twice, second run changed nothing); `node deploy\crm-visitor-email\frontend\apply.mjs frontend`.
- 22 Dec 2026 (reported: "email id is not saved"): the four DLLs were never installed, so :81 had no identify
  endpoint and every row showed "—". Rebuilt from the tree that built :81's DLLs (crm-lead-source-edit build) plus this
  kit, copied `Regalis.API/Application/Domain/Infrastructure.dll` into `D:\Regalis\local-dev\api` (originals in
  `local-dev\replaced-dlls\20261222-before-crm-visitor-email`), restarted :81. On :81/:8080: e2e 18/18, UI 14/14
  (first UI run right after the restart failed 5 checks, then 14/14 on rerun), `deploy/crm/tests/e2e_crm.py` 101/101.

## Server deploy order (when asked; not done)

1. Database: back up, then run `20261216120000_CrmVisitorEmail.sql`.
2. API (`Regalis-live\backend`): add the three new files, apply `backend/existing-files.diff`, build, publish; copy the
   `Regalis.*` DLLs.
3. Front end: `node deploy\crm-visitor-email\frontend\apply.mjs <site frontend folder>` (or copy `crm-track.js`,
   `assets/CrmPages-CRM1.js`, `sw.js` from the repo).
4. Check: sign in as a customer in a private window after opening the sign-in page, then as an admin open CRM >
   Website Visitors: that row shows the email.

## Rollback

API first (previous DLLs), then `20261216120000_CrmVisitorEmail_Rollback.sql`, then the previous `crm-track.js`,
`CrmPages-CRM1.js` and `sw.js`.

## 22 Dec 2026 change: staff recorded too

Reported: V-4 still showed no email. The only sign-in on that browser since the install was admin@regalis.in, and
the kit ignored staff. User decision: show staff emails too. Changes: `CrmVisitorIdentifyService` accepts any active
account; `crm-track.js` retries 1.5 s after a route change and remembers a browser only when `identified` is true;
`sw.js` revision `crm-visitor-email-3`. Tests updated (staff -> identified and stored; the UI admin uses its own visitor
cookie). On :81/:8080: e2e 19/19, UI 15/15 (twice), `deploy/crm/tests/e2e_crm.py` 101/101.
