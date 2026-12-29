# CRM > one lead: change the lead's Source (21 Dec 2026)

Built and tested on a copy of the Dev API (:84) and a copy of the front end (:8084). **Not installed** on the shared
Dev API (:81) and **not applied** to the repo `frontend/`. No database change. Not on UAT or production. Not committed,
not pushed.

**Needs** the CRM kit (`deploy/crm`). Works on top of the uncommitted change of the same day that removed the
"Delete this lead on request" button from `CrmPages-CRM1.js` (that removal is kept; `apply.mjs` does not touch it).

## What was asked

"Make the 'Where did this lead come from?' field editable and provide an edit option to update the lead source
whenever required." The user then marked the place: the top right of the "Where this lead came from" card.

Decisions (given with the brief):
- An **Edit** button in the **header of the "Where this lead came from" card, top right** (the card's actions slot,
  same small ghost button as **Edit** on "About this lead"). Shown to anyone with `CRM.LEAD.EDIT`.
- The card now starts with a **Lead source** line (source name, details in small grey text under it), so the card
  shows what the button edits. Both for hand-entered leads and for website leads.
- "Whenever required": also on **closed (lost) and converted (won) leads**. The source is reporting data, so this does
  not go through "Reopen it first". The existing "Edit lead details" dialog is unchanged (still open leads only).
- Only the **lead's** source changes. The website visitor's own source and journey (Website Visitors, funnel) are not
  changed.

## What the admin sees

- Lead page > Overview > card **Where this lead came from**: **Edit** at the top right; first line
  **Lead source: Walk-in** (+ details).
- **Edit** opens **Change lead source**:
  - **Where did this lead come from?** (required): every switched-on source, website ones included, the current one
    picked. If the lead's current source has been switched off since, it is still listed as "<name> (switched off)".
  - **Details (optional)**: free text, at most 300 characters, prefilled with the current details.
  - Note: "The change is written to the activity log. The reports by source count this lead under the new source.
    The website history below is not changed."
  - **Save** is greyed out until something changes. After saving: toast "Source changed.", the page shows the new
    source (in this card and in "About this lead"), and the activity list has a new "Details edited" row.

## Rules (server)

- `CRM.LEAD.EDIT`; staff only. A lead held by someone else is "not found" unless the user has `CRM.LEAD.VIEWALL`
  (same visibility rule as every other lead action).
- The source must exist and be switched on, **except** when it is the lead's current source (so the details of such a
  lead can still be corrected). Otherwise 422 "Choose how they reached us." (the Add-lead message).
- Details are trimmed; blank clears them; over 300 characters is refused (column is `nvarchar(300)`).
- Nothing changed = 422 "Nothing changed. Pick another source or change the details.", nothing written.
- One activity, kind `Edited` (shown as "Details edited"), by the signed-in user, e.g.
  `Source changed from "Phone call" to "Walk-in". Source details added: "saw the board outside".`
  Details-only changes say `Source details changed from "…" to "…".` or `Source details removed (were "…").`
- Nothing else on the lead changes: status, closed / converted dates, customer, owner, walk-in time, shown-by,
  referred-by, response due date, first-contact time.

## Where this differs from, or adds to, the brief

- 422 rather than 400 for refusals: that is how the API answers every business rule (`BusinessRuleException`),
  e.g. the closed-lead refusal of `PUT /api/crm/leads/{id}`.
- Switched-off current source: allowed to stay (see Rules); the brief only said "active sources".
- **Open questions, not built** (no rule given): moving a lead to **Walk-in** does not ask for a walk-in time or who
  showed them around, and moving to **Referral** does not ask who referred them; moving away from Walk-in / Referral
  leaves those old fields as they were. The response-time target of the lead was fixed when it was created and is
  not recalculated.

## API

| Call | |
|---|---|
| `PUT /api/crm/leads/{id}/source` | **New**, `CRM.LEAD.EDIT`. Body `{ "sourceId": 10, "sourceDetail": "saw the board outside" }` (`sourceDetail` optional / null). 200 = the lead, same shape as `GET /api/crm/leads/{id}`, message "Source changed.". 401 / 403 / 404 / 422 as above. |

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Crm/LeadSource/CrmLeadSourceContracts.cs` (`CrmChangeLeadSourceRequest`, `ICrmLeadSourceService`)
  - `Regalis.Infrastructure/Services/Crm/LeadSource/CrmLeadSourceService.cs`
  - `Regalis.API/Controllers/CrmLeadSourceController.cs`
- Backend existing, `backend/existing-files.diff`: one registration line in `DependencyInjection.cs`. Nothing else.
  `CrmService`, `CrmController` and the DTOs are not changed.
- DLLs that change: `Regalis.API.dll`, `Regalis.Application.dll`, `Regalis.Infrastructure.dll`.
- Front end `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor):
  - `assets/CrmPages-CRM1.js`: new `SourceDialog`; the card's Edit button and Lead source line; the dialog on the
    lead page
  - `sw.js`: revision `crm-lead-source-edit-1` for `assets/CrmPages-CRM1.js`
- Tests: `tests/e2e_crm_lead_source_edit.py`, `tests/ui_crm_lead_source_edit.py`, `tests/qa_accounts.py`.

## Tests (local Dev, 21 Dec 2026)

Compile tree: a copy of the tree that built the DLLs now in `D:\Regalis\local-dev\api` (checked byte-for-byte), with
this kit's `backend/src` linked in and the one DI line added; kept in a session scratchpad, not in the repo. Build =
:81's DLLs + this kit (the crm-visitor-email and crm-report-charts backends are not in it, as they are not on :81).
API copy on `127.0.0.1:84`, front end copy (repo `frontend/` + this `apply.mjs`) on `localhost:8084`, mail to the
local SMTP sink.

| Script | Result |
|---|---|
| `tests/e2e_crm_lead_source_edit.py` | **32 / 32**: 401; 403 for SUPPORT and a customer; 404 for SALES on someone else's lead and an unknown lead; change Phone call -> Walk-in with details (message, reply, trimmed details, exact activity text, activity list, nothing else changed, list filter by source); refusals (same values, no / unknown / switched-off source, 301 characters) write nothing; 300 characters ok; details-only change and clearing; closed lead (changed, stays closed, old Edit still refused); converted lead (stays won, same customer); switched-off current source; SALES on its own lead; existing `PUT /crm/leads/{id}` unchanged |
| `tests/ui_crm_lead_source_edit.py` (headless Chrome, 1366 / 390 px) | **25 / 25**: Edit is in the "Where this lead came from" card header, top right, same row as the title, same style as About > Edit; Lead source line; "No website history" kept; Delete button stays removed; dialog (current source picked, every active source, Save disabled until a change, 300 max, note); Cancel; Save -> toast, card and About show Walk-in, DB has one activity; closed lead: Edit there (About Edit not), change saved, stays closed; 390 px: button inside the card header and screen, card does not overflow, dialog fits; no script errors |
| Regression, same build | `deploy/crm/tests/e2e_crm.py` **101 / 101** |

At 390 px the lead page is already wider than the screen before this kit (the page-header buttons such as "Convert
to customer" make it about 520 px); the same with and without this change. Not fixed here.

Test data: temporary sign-ins `qa-cls-*-<run>@example.test` (soft-deleted at the end), leads `QA CLS … <run>` and one
switched-off source `QA CLS OFF <run>` (deleted at the end). Nothing is left.

```
set REGALIS_API_BASE=http://127.0.0.1:81& set REGALIS_WEB_BASE=http://localhost:8080& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\crm-lead-source-edit\tests\e2e_crm_lead_source_edit.py
python -I deploy\crm-lead-source-edit\tests\ui_crm_lead_source_edit.py
```

## Local Dev install (when asked; not done)

1. Stop the :81 API, keep a copy of the three DLLs, copy `Regalis.API.dll`, `Regalis.Application.dll`,
   `Regalis.Infrastructure.dll` from the build into `D:\Regalis\local-dev\api`, start it again.
2. `node deploy\crm-lead-source-edit\frontend\apply.mjs frontend`

## Server deploy order (when asked; not done)

1. API (`Regalis-live\backend`): add the three new files, apply `backend/existing-files.diff`, build, publish, copy the
   `Regalis.*` DLLs. No database step.
2. Front end: `node deploy\crm-lead-source-edit\frontend\apply.mjs <site frontend folder>`. API first: the dialog calls
   the new endpoint.
3. Check: CRM > a lead > "Where this lead came from" > Edit, pick another source, Save; the activity list has
   "Details edited".

## Rollback

Previous API DLLs, then the previous `CrmPages-CRM1.js` and `sw.js`. No data to undo (changed sources stay as saved;
the activity rows say what they were).
