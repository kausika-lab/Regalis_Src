# Compliance tasks: due-date and overdue reminders in the admin notification panel (16 Dec 2026)

Status: installed on local Dev only (16 Dec, user approved). The Dev database is migrated (start date 2026-12-16).
The four DLLs are swapped into D:\Regalis\local-dev\api; the previous ones are kept in
local-dev\replaced-dlls\20261216-before-compliance-alerts. apply.mjs was run on the repo frontend/ that :8080
serves. Not on UAT or production.

## What was asked

For compliance tasks:

- Send a notification on each task's due date.
- Show it in the Admin Portal notification panel, with the task name and due date.
- Trigger it automatically on the due date.
- While a task is overdue and not completed, keep showing overdue reminders until it is marked completed.

## What was already there

Found by decompiling the Dev API.

- **Compliance tasks** are the Billing & Finance → **Compliance Calendar**: recurring obligations
  (`MST_ComplianceObligation`: TDS challan, GSTR-1, GSTR-3B, professional tax, TDS 26Q) with a status per period
  (`TRN_ComplianceStatus`). "Completed" is the status **Filed** (4).
- **GST returns** filed on the GST screen, and months with no TDS to pay, already count as Filed in the calendar.
- **Existing reminders**: `FinanceReminderService` already sends compliance reminders, but only by **email**, only
  7, 2 and 0 days before the due date, never after it, and only when `Reminders.Enabled` is on (it is off on Dev).
  Nothing reached the admin notification panel.
- **The panel** is Engagement → **Notifications** (`TRN_AdminNotification`), reached from the header bell. It has type
  chips, a "Needs action" count, and per-admin email/WhatsApp copies (Notification settings).

## Decisions (user, 16 Dec)

- **Overdue**: a new reminder **every day** until the task is marked Filed.
- **Backlog**: only tasks **due on or after a start date** are reminded. The start date is the setting
  `Reminders.ComplianceInApp.StartDate`; the migration sets it to the day it runs (16 Dec 2026 on Dev). On Dev no
  task had ever been marked done, so without this about 60 old items would have appeared at once. Move the date
  back in Settings → Reminders to include older overdue tasks.

## What the admin sees

Notifications page, new type chip **Compliance**:

- **On the due date**, just after midnight IST, the panel shows:
  - title: "Compliance due today — GSTR-3B and the GST payment (Nov 2026), due 20 Dec 2026"
  - body: the due date, the amount when the calendar knows it, the owner, and "Mark it Filed on the Compliance Calendar once it is done"
- **Every day after it** while the task is not Filed, a new reminder appears:
  - title: "Compliance overdue — … , due 20 Dec 2026"
  - body: "… was due on 20 Dec 2026 and is 3 days overdue (Not done). … A reminder comes every day until it is marked Filed"
- **Needs action and the button**: each reminder is marked **Needs action** and has an **Open compliance calendar**
  button. Only the newest reminder of a task counts as needing action, so the count does not grow by one every day.
- **When the task is marked Filed**, its reminders stop needing action:
  - straight away, when marked on the Compliance Calendar
  - on the next pass (within 15 minutes), when the calendar marks it Filed by itself, e.g. a GST return filed
  - the same happens when an obligation is switched off
- **Notification settings** lists a **Compliance** row. In-app is always on; email and WhatsApp are off by default
  and each admin can turn them on there.
- The Needs action card's hint now reads "Tickets, payments, tasks and compliance".

## How it runs

`ComplianceAlertWorker` (a hosted service) runs a pass 1 minute after the API starts, then every 15 minutes.

Each pass (`ComplianceAlertJobs.RunAsync`):

1. Reads the Compliance Calendar from the start date (at most about 14 months back) up to today.
2. Takes the tasks that are not Filed and are due between the start date and today.
3. Raises the due-today reminder once per task, and the overdue reminder once per task per IST day.
4. Moves the reminders of tasks no longer waiting to Info.

A pass can run any number of times. An SQL app lock stops two API processes from raising the same reminder twice.
`POST /api/compliance/alerts/run` (COMPLIANCE.MANAGE) runs a pass straight away.

Each task has one reference number, `TRN_AdminNotification.ReferenceId` = obligation × 1,000,000 + period
(yyyyMM; yyyy20+quarter for quarterly; yyyy00 for yearly), with ReferenceType "Compliance".

These reminders are in-app and do not depend on `Reminders.Enabled`. They can be switched off with
`Reminders.ComplianceInApp.Enabled`. The existing email reminders are unchanged.

## Files

| Part | File |
|---|---|
| DB | `db/migrations/20261216180000_ComplianceAlerts.sql` (+ `_Rollback.sql`): settings `Reminders.ComplianceInApp.Enabled` = true and `.StartDate` = the day it runs. Safe to run more than once; no schema change |
| Backend, new | `backend/src/Regalis.Infrastructure/Services/Billing/ComplianceAlerts.cs`, `backend/src/Regalis.API/Controllers/ComplianceAlertsController.cs` |
| Backend, existing | `backend/existing-files.diff`: AdminNotificationType (Compliance = 9), AdminNotificationCatalogue, ComplianceService.SetStatusAsync, BillingFinanceRegistration |
| Frontend | `frontend/apply.mjs`: `AdminNotificationsPage-DMB3N4VK.js` gets the Compliance chip and icon and the hint text; `sw.js` revision |
| Tests | `tests/e2e_compliance_alerts.py` (API + DB, 28 checks), `tests/ui_compliance_alerts.py` (headless Chrome, 9 checks) |

## Install (local Dev)

1. Back up the database, then run the migration.
2. Build the API with the new files and the diff applied. This kit's baseline already includes deploy/invoice-edit.
3. Stop the API, replace the Domain, Application, Infrastructure and API DLLs, then start the API.
4. Run `node deploy/compliance-alerts/frontend/apply.mjs <frontend dir>`. It can be run more than once safely.

## Test results (16 Dec)

The tests ran first against a test copy (API :83, website :8083), then again after install against the shared
Dev (API :81, website :8080), with the same results. Both use the Dev database. After the install, the
invoice-edit e2e also still passes (51/51).

- `e2e_compliance_alerts.py`: **28/28**. The test makes its own obligations, one due today and one due 3 days ago.
  It covers:
  - the due-today reminder and its text
  - the start date
  - no duplicates
  - the next day (simulated by moving earlier reminders back a day): a new reminder, only the newest needing action
  - Ready to file still being reminded
  - Filed stopping the reminders straight away and for good
  - the feed, type count, Needs action filter and settings
  - switching the reminders off, and switching an obligation off
  - 401 without a token
- `ui_compliance_alerts.py`: **9/9** at 1366 px and 390 px, with no script errors. It checks the chip, both reminder
  texts, Open compliance calendar, the reminder after Filed, settings, and the phone width.
- Screenshots are in `evidence/` (not in git).

Both tests remove their obligations, statuses and reminders, and put the settings back.

Run commands:

```
REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/compliance-alerts/tests/e2e_compliance_alerts.py
PYLIB=<websocket-client dir> REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/compliance-alerts/tests/ui_compliance_alerts.py
```
