# Quotations: the last saved terms & conditions become the default (3 Dec 2026)

Local Dev only. Not on UAT or production. Not committed.

## What was asked

Admin Portal → Billing & Finance → Quotations:

1. When someone enters terms & conditions on a quotation and saves it, those terms become the default.
2. A new quotation is pre-filled with that default.
3. The pre-filled text can be edited on the quotation.
4. When the edited quotation is saved, the edited text becomes the default for the next new quotation.
5. The quotation PDF shows that quotation's own saved terms.

Rules: nobody has to type the terms again; a default change applies only to new quotations; existing
quotations and their PDFs keep their own terms (nothing is back-filled or rewritten); the quotation screens
and their other behaviour stay as they are.

## What was already there, and the root cause

Found by decompiling `Regalis.Infrastructure.dll` from `D:\Regalis\local-dev\api` and by reading the bundle.

- Every quotation already stores its own terms (`TRN_Quotation.TermsAndConditions`, nvarchar(4000)).
- The new-quotation form already pre-fills the box from `GET /api/quotations/form-options` →
  `defaultTermsAndConditions`, which `QuotationService.GetFormOptionsAsync` reads from the setting
  `Quotation.TermsAndConditions` (MST_AppSetting, group Quotation).
- `QuotationService.CreateAsync` already copies that setting onto a new quotation when the request has no terms.
- The PDF (`QuotationPdfGenerator`) already prints `quotation.TermsAndConditions`, the quotation's own column,
  never the setting. A sent quotation is served from its stored PDF file.
- **Root cause:** nothing ever wrote the setting except Settings → Quotation (admin only, `PUT /api/settings`).
  Saving a quotation never updated the default. On Dev the setting was empty, so new quotations started blank.

## Decisions

Confirmed by the user (3 Dec): saving with empty terms keeps the old default; any quotation save, create or
edit, moves the default when its terms are not empty.

- The default is written by the **backend**, in the same save as the quotation (create: inside its
  transaction; edit: in its one SaveChanges), following deploy/po-last-used-defaults. A frontend call to
  `PUT /api/settings` would fail for Finance and Operations Manager, who may create and edit quotations but
  have no SETTING.EDIT.
- The default stays the ordinary `Quotation.TermsAndConditions` row, so it is still visible and editable
  under Settings. Nothing new in the database.

| When | What happens to the default |
|---|---|
| `POST /api/quotations` with terms | becomes those terms (as stored on the quotation: trimmed) |
| `POST /api/quotations` without terms | unchanged; the quotation gets the default (existing behaviour) |
| `PUT /api/quotations/{id}` (only drafts can be edited, existing rule) with terms | becomes those terms |
| any save with empty or whitespace-only terms | unchanged |
| terms equal to the default | nothing written (ModifiedDate does not move) |
| a refused save (validation error, not found, not a draft) | unchanged (nothing is saved) |
| Clone, Revise, Send, decisions, cancel | unchanged (not a terms entry; behaviour as before) |

- A missing setting row is created on the first save (group Quotation, string, same description as the
  seed). A soft-deleted row is left alone.
- ModifiedBy / ModifiedDate and the `UPDATE AppSetting` audit row come from the save-changes interceptor,
  as for the Settings screen. No quotation timeline event is added (the timeline is about the quotation).
- The settings read cache (`appsetting:Quotation.TermsAndConditions`, 60 s) is evicted after the save, so the
  next new quotation gets the new default at once.

## Coverage

| Item | Where | What it does |
|---|---|---|
| 1, 4 Default moves on save | backend | create + edit of a draft write `Quotation.TermsAndConditions`; blank never overwrites |
| 2 Pre-fill | form (unchanged code) | new quotation shows form-options `defaultTermsAndConditions` |
| 3 Editable | form (unchanged code) | the box is a normal editable textarea (max 2000 characters) |
| Hint | form | "Pre-filled with the terms saved on the last quotation. Edit them for this quotation; the terms you save become the default for the next new quotation." (was "Pre-filled from Settings; editable for this quotation.") |
| 5 PDF | backend (unchanged code) | prints the quotation's own column; checked by the tests |
| Old quotations | — | never touched: no back-fill, no update of any other row |

## Rules and behaviour worth knowing

- "Last saved" is literal: re-saving an older draft whose terms differ from the current default makes **its**
  terms the default again.
- Edit is allowed only for drafts (existing `EnsureDraft` rule), so only draft saves can move the default.
- One default for the whole app (not per location or per customer), as before.

## Where it differs from the brief

Nothing in behaviour. The only screen change is the hint text, because "Pre-filled from Settings" is no
longer the whole story.

## Database

No migration and no rollback script: the setting row already exists (seeded; on Dev `AppSettingId` 38, empty
value), and the code creates it if missing. The Dev database was backed up before testing:
`RegalisWorkSpace_Dev_20261203_before_quotation-terms-default.bak` (SQLEXPRESS2025 default backup folder).

## API

No new endpoint, no new permission, no contract change. `POST /api/quotations` and `PUT /api/quotations/{id}`
now also move the default; `GET /api/quotations/form-options` returns it as before.

## Files

- `backend/src/Regalis.Infrastructure/Services/QuotationDefaults/QuotationTermsDefault.cs` (new)
- `backend/existing-files.diff`: `QuotationService.cs` only — `IMemoryCache cache` added to the primary
  constructor (already registered by `AddMemoryCache`, no DI change), two lines in `CreateAsync`, two lines in
  `UpdateAsync`.
- `frontend/apply.mjs`: patches `AdminQuotationPages-COWOrOkL.js` (the hint, 1 edit, idempotent, CRLF-safe) and
  sets the `sw.js` revision of that chunk to `quotation-terms-default-1`. Applied to the repository `frontend/`.
- `tests/qtd_common.py`, `tests/e2e_quotation_terms_default.py`, `tests/ui_quotation_terms_default.py`

## Tests (3 Dec 2026, local Dev)

| Suite | Result |
|---|---|
| `python -I tests/e2e_quotation_terms_default.py` (needs `PDFLIB` = a folder with pypdf) | 46/46 |
| `python -I tests/ui_quotation_terms_default.py` (needs `PYLIB` = websocket-client), 1366 + 390 px | 19/19 |
| `node --test frontend/tests/*.test.mjs` | 24/24 |

The e2e runs as a temporary **Finance** user (no SETTING.EDIT) and covers: create with terms → default and
form-options at once; create without terms (gets the default, row untouched); edit → default; the older
quotation keeps its terms in the database, the detail API and its PDF text, and the PDF of the edited one
shows the new terms; empty, whitespace-only and equal terms; refused create (no lines) and edit of a missing
quotation; trimming; a 2000-character text; Clone leaves the default alone; a count + checksum over every
other quotation row (terms, ModifiedDate) is unchanged; the audit row; and a few billing endpoints of the
rebuilt Dev DLL. The UI test signs in as a temporary Finance user, checks the pre-fill, the hint and that the
box is editable, edits a draft's terms in the form and presses **Save as draft**, checks the next new
quotation, and the detail page of the older quotation.

Test data: the tests create their own user `qtd-<tag>-<run>@example.test` straight in the database with a
random password that is never printed or stored (hashed the way the API's PasswordHasher does), and lead
quotations "QTD e2e lead <run>". At the end the quotations are deleted (soft delete; their numbers stay
used), the user is soft-deleted and the setting is put back exactly as found (value, ModifiedDate,
ModifiedBy). With `REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` set the cache is evicted through
`PUT /api/settings`; without them the tests wait 61 s for it to expire.

## Deploy to UAT / production (when asked; not done)

1. Server source: copy the new file, apply `backend/existing-files.diff` by hand, build, deploy the API.
2. Frontend: `node deploy/quotation-terms-default/frontend/apply.mjs <site frontend>`.
3. Check: save a quotation with terms → New quotation shows them; edit them on a draft and save → the next
   New quotation shows the edited text; an older quotation and its PDF keep their own terms.

## Rollback

Backend: previous build. Frontend: restore the chunk + `sw.js` from git and bump the `sw.js` revision.
Database: nothing to roll back; set the default back under Settings if wanted.
