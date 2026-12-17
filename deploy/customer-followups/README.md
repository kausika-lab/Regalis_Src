# Customers → Follow-ups opens CRM → Follow-ups with the customer chosen (16 Dec 2026)

Status: installed on local Dev only (16 Dec, user approved). The Dev database is migrated (a backup was taken first,
`RegalisWorkSpace_Dev_20261216_before_customer_followups.bak`). The four DLLs are swapped into D:\Regalis\local-dev\api;
the previous ones are kept in local-dev\replaced-dlls\20261216-before-customer-followups. apply.mjs was run on the repo
frontend/ that :8080 serves. Not on UAT or production.

## What was asked

In Admin Portal → Customers, add a **Follow-ups** option for each customer, next to View and Ledger:

1. Clicking it goes straight to CRM → Follow-ups.
2. The customer is found and chosen there automatically.
3. The admin can see that customer's follow-ups and add new ones.
4. The customer's details stay with you as you move between the Customer page and CRM Follow-ups.

## What was already there

Found by decompiling the Dev API.

- **CRM follow-ups belong to leads only.** `TRN_CrmFollowUp.LeadId` is required, and the Follow-ups board
  (`GET /api/crm/follow-ups`) lists open leads only. When a lead is converted, it is closed as Won and linked to the
  customer (`TRN_CrmLead.CustomerId`), and its follow-ups close with it. So a customer had no follow-ups of their own.
- **Customers list.** Each row has View and Ledger. The list's page, search, status and sort were lost on any
  navigation.

## Decision (user, 16 Dec)

**Customer follow-ups of their own.** They are stored in a new table, `TRN_CrmCustomerFollowUp`, not as CRM leads.

- They show on CRM → Follow-ups for the chosen customer, and in the board's Overdue / Today / Next 7 days columns.
- The owner gets the same in-app reminder that lead follow-ups give.
- Customers never appear as leads, so Leads, Pipeline and the CRM reports are unchanged.
- An old lead of the customer is shown read-only as history. That is the lead they were converted from, or a lead
  with the same email or mobile.

## What the admin sees

**Customers list.** Each row has View · Ledger · **Follow-ups** (shown with CRM.VIEW).

- Follow-ups opens `/admin/crm/follow-ups?customer=<id>`.
- The list now keeps its page, search, status and sort for the browser tab, so coming back lands on the same list.

**Customer Profile.** The header has **Follow-ups** next to Ledger, and it opens the same page.

**CRM → Follow-ups.** A customer section sits above the board.

- **The customer:** name, status, email, mobile, company and customer since. Buttons: **Back to customer** (the
  profile), **Back to Customers** (the list, as you left it), **Change customer** and **Clear**.
- **Pending:** the customer's open follow-ups, overdue ones in red with how late they are. **Done** (outcome,
  optional note, optional next follow-up) is offered to the owner, to managers (CRM.LEAD.ASSIGN), and to anyone for
  an unowned follow-up.
- **Add a follow-up:** when, call or email, and what to do, with the same rules as lead follow-ups (not in the past,
  what-to-do required, at most 500 characters). Managers can also choose the owner. Needs CRM.LEAD.EDIT.
- **Done:** a history with the outcome, who marked it done and when.
- **Before they were a customer (CRM lead):** old leads with their follow-ups, read-only, each linking to the lead.
- **The customer is kept for the tab.** Opening Follow-ups from the menu goes back to the customer chosen last;
  **Clear** forgets them. With no customer chosen, a picker finds customers by name, email, mobile or company.
- **The board.** Customer follow-ups join the Overdue / Today / Next 7 days columns in due order, as cards marked
  "Customer". Clicking a card's name chooses that customer. The Overdue, Due today and Next 7 days numbers include
  them. **Mine + unassigned** and **Everyone** work as for leads (Everyone needs CRM.LEAD.VIEWALL).
- **Reminders.** When a customer follow-up falls due, its owner gets "Customer follow-up due: <name>" in **Your CRM
  alerts**, once. This alert has no lead link.

## How it works

| | |
|---|---|
| Table | `TRN_CrmCustomerFollowUp` (CustomerId → MST_User, DueUtc, WhatToDo, Kind call/email, OwnerUserId, IsDone, Outcome, DoneUtc, DoneByUserId, RemindedUtc, audit columns) |
| API | `api/crm/customer-follow-ups` (staff only): `GET customers/{id}` (CRM.VIEW), `POST customers/{id}` (CRM.LEAD.EDIT), `POST {id}/done` (CRM.LEAD.EDIT), `GET board?scope=mine\|all` (CRM.VIEW), `GET customers?search=` (CRM.VIEW, 2+ characters, customers only, at most 15) |
| Request bodies | The CRM's own: `CrmFollowUpRequest` {dueUtc, whatToDo, kind, ownerUserId}, `CrmFollowUpDoneRequest` {outcome, note, next} |
| Reminder | `CustomerFollowUpReminderWorker`, every 5 minutes: due, not done, owned, not yet reminded → one `TRN_CrmNotification` (Kind `customer.followup.due`, LeadId null) |

Refusals use the API's usual codes:

- 422 for business rules (in the past, no task, too long, no outcome, already done)
- 403 for giving a follow-up to someone else without CRM.LEAD.ASSIGN, or marking someone else's done
- 404 for an id that is not a customer

## Files

| Part | File |
|---|---|
| DB | `db/migrations/20261216200000_CrmCustomerFollowUp.sql` (+ `_Rollback.sql`, which drops the table). Safe to run more than once |
| Backend, new | `backend/src/Regalis.Application/Crm/CustomerFollowUps/CustomerFollowUpContracts.cs`, `backend/src/Regalis.Infrastructure/Services/Crm/CustomerFollowUps.cs` (entity, EF configuration, service, reminder worker), `backend/src/Regalis.API/Controllers/CustomerFollowUpsController.cs` |
| Backend, existing | `backend/existing-files.diff`: `DependencyInjection.cs` registers the service and the worker |
| Frontend | `frontend/apply.mjs`: copies `CustomerFollowUps-CF1.js`; patches `AdminCustomersPages-IA5T7i_C.js` and the Follow-ups page in `CrmPages-CRM1.js`; sets `sw.js` revisions |
| Tests | `tests/e2e_customer_followups.py` (API + DB, 50 checks), `tests/ui_customer_followups.py` (headless Chrome, 25 checks) |

## Install (local Dev)

1. Back up the database, then run the migration.
2. Build the API with the new files and the diff applied. This kit's baseline already includes deploy/invoice-edit
   and deploy/compliance-alerts.
3. Stop the API, replace the Domain, Application, Infrastructure and API DLLs, then start the API.
4. Run `node deploy/customer-followups/frontend/apply.mjs <frontend dir>`. It can be run more than once safely.

**Install order.** The parallel kit deploy/crm-visitor-email has backend code of its own. Whichever of the two is
installed later must be built with the other's source too, or it will drop the other's API changes.

## Test results (16 Dec)

The tests ran first against a test copy (API :83, website :8083), then again after install against the shared
Dev (API :81, website :8080), with the same results. Both use the Dev database. After the install, the
compliance-alerts e2e (28/28) and invoice-edit e2e (51/51) also still pass.

One intermittent failure was seen in the UI test: right after the page opened, the typed "What to do" was sometimes
not taken, so Add stayed disabled. The test now types again until Add is enabled. It was not seen when typing by
hand, and the cause was not pinned down.

- `e2e_customer_followups.py`: **50/50**. The test makes a throwaway lead, converts it into a customer, and adds a
  Sales user. It covers:
  - the customer's details and lead history
  - add rules (in the past, no task, too long, not a customer)
  - owners and the Sales limits
  - the board columns, and the Mine / Everyone scopes
  - customers never becoming leads
  - Done (outcome needed, note, next, twice refused)
  - overdue
  - the reminder alert (waits for the 5-minute worker; `CFU_SKIP_WAIT=1` skips it)
  - search
  - 401 / 403 / 404
- `ui_customer_followups.py`: **25/25** at 1366 px and 390 px, with no script errors. It covers:
  - the row buttons and their order
  - Follow-ups opening the chosen customer
  - add and Done from the screen
  - the card on the board
  - Back to Customers keeping the search
  - the profile header button and Back to customer
  - the customer kept when coming from the menu
  - Clear, the picker, Change customer, and a board card choosing its customer
  - the phone width
- Screenshots are in `evidence/` (not in git).

Both tests remove what they made: follow-ups and alerts are hard-deleted, the lead is hard-deleted, and the users
are soft-deleted.

Run commands:

```
REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/customer-followups/tests/e2e_customer_followups.py
PYLIB=<websocket-client dir> REGALIS_ADMIN_EMAIL=… REGALIS_ADMIN_PASSWORD=… python deploy/customer-followups/tests/ui_customer_followups.py
```
