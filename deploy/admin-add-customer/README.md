# Admin > Customers: "Add New Customer" (30 Nov 2026)

Installed on the **local Dev stack only**. Not on UAT or production. Not committed, not pushed.

**Needs** every earlier kit that the local Dev API carries (the compile tree links billing-finance, profile-email,
customer-portal, admin-customer, customer-10, crm, wifi, offers, coupons, quotation-invoice, quotation-account,
admin-booking, quotation-payment, po-last-used-defaults and meeting-room-slots). In particular: `MobileNumbers`
(admin-customer kit), the profile fields on `UserDetailDto` (customer-profile-fields) and the Customers page chunk
`AdminCustomersPages-IA5T7i_C.js` as the earlier kits left it (its text is this kit's anchors).

## 16 Dec 2026 change: profile fields optional

Asked: "When an admin manually adds a customer, make Date of Birth, Gender, Address, PIN Code, City, State and
Country optional."

- Now **required: full name, email, mobile** only. Date of birth, gender, address line 1 and 2, postal code, city,
  state and country are optional (labels say "(optional)", no star). When one is filled in, its old format rule still
  applies (6-digit PIN not starting 0, date of birth in the past, gender from the list, the length limits).
- Blank fields are sent and stored as `NULL`; `Address` is composed only from the parts given (left `NULL` if none).
- A customer added without them has an incomplete profile (`IsProfileComplete` false), so at first sign-in they go
  through Onboarding and fill those details in themselves, as a Google sign-up does.
- Changed: `AdminAddCustomerContracts.cs` (request fields nullable, required rules removed),
  `frontend/assets/AdminAddCustomer-AAC1.js` (rules, request body, labels), `sw.js` revision `admin-add-customer-2`
  (`apply.mjs` REV), the three tests. `AdminCustomerCreateService.cs` unchanged (it already handled nulls). Only
  `Regalis.Application.dll` changes in the API build.
- Tests (16 Dec, against a copy of the Dev API with the new DLL on :82 and the site on :8082):
  `admin-add-customer.test.mjs` 5/5; `ui_admin_add_customer.py` **27/27** (adds: only name / email / mobile ->
  created, DB has `NULL`s); `e2e_admin_add_customer.py` **38/39** (adds 7b-7e: bare create, `NULL`s, partial
  address composed). The one failure, 3b, is the test environment: the API was started with `Otp__Channel=Console`,
  so the Forgot-password code went to the API log ("DEV OTP ... (ForgotPassword)") instead of the mail sink.
  The scripts now take `REGALIS_API_BASE` / `REGALIS_WEB_BASE` (default :81 / :8080).
- **Production** has the 1 Dec version (required fields). To deploy: rebuild the API with the new
  `AdminAddCustomerContracts.cs` and copy `Regalis.Application.dll`; copy `AdminAddCustomer-AAC1.js` and bump its
  `sw.js` revision (or rerun `apply.mjs`). No database step. Rollback: previous DLL, chunk and `sw.js`.

## What was asked

"In the Admin Portal > Customers page, there is currently no option to manually add a new customer. Add an
"Add New Customer" button that allows the admin to create and register a new customer manually by entering their
details."

User decision: the account gets a **random password that nobody is told, and no email is sent**. The customer signs
in with *Forgot password* or Google. This is what CRM *convert* and the quotation-account kit already do.

## What the admin sees

- Customers page header: an **Add New Customer** button (right of the title, like *New user* on the Users page).
  Shown only to a user with **`CUSTOMER.CREATE`**. On Dev only the ADMIN role has it; MANAGER, SUPPORT, FINANCE,
  ACCOUNTANT, AUDITOR and HOUSEKEEPING have `CUSTOMER.VIEW` only and do not see the button.
- The button opens the **Add New Customer** dialog (the app's Modal, Input, Select, Button and PhoneField). A line at
  the top says no email is sent and the customer signs in with Forgot password or Google, using this email address.
- **Add customer** checks the form first (the Register page's rules). Each problem shows under its field and the
  first one is scrolled into view; nothing is sent. After that, each message updates as the field is typed in.
- The server's errors show under the field too: an email or mobile number that already belongs to a customer
  ("This email address already belongs to customer <name> (#id).") or to a staff account ("... belongs to a staff
  account and cannot be used for a customer."), and every validation message. An error without a field shows under
  the form.
- On success: a toast "Customer <name> added. No email was sent: they sign in with Forgot password or Google.",
  the list reloads, and the new customer's page (`/admin/customers/{id}`) opens.
- The page description now reads "All customers registered on the Customer Portal or added here by an
  administrator." Nothing else on the list or the customer page changed.

## Fields

The fields a customer gives on the Register page, with the Register page's rules and messages. No password field.

| Field | Required | Rule |
|---|---|---|
| Full name | yes | up to 150 |
| Email | yes | valid email, up to 256; not used by any account (any case) |
| Mobile | yes | PhoneField: country code + number (India: 10 digits starting 6-9), stored "+91XXXXXXXXXX"; not used by any account (+91 and 10-digit forms are the same number) |
| Company | no | up to 200 |
| Date of birth | no (16 Dec) | in the past |
| Gender | no (16 Dec) | Male, Female, Prefer not to say (1, 2, 4), as on the Register page |
| Address line 1, Address line 2 | no (16 Dec) | up to 200 |
| Postal code | no (16 Dec) | 6-digit PIN, not starting with 0 |
| City, State, Country | no (16 Dec) | up to 100 |
| GST number | no | 15-character GSTIN; stored upper-case |
| Home location | no | an active location (`DefaultLocationId`); the Register page does not ask it, `CreateUserRequest` carries it |

The account is stored as self-registration stores it: the structured address, date of birth, gender and GSTIN, and
`Address` composed "line 1, line 2, city, state, PIN, country" (cut at 500, the column's length). The account is
therefore a complete profile (`IsProfileComplete`): the customer is not sent to onboarding at first sign-in.

The Register page also looks the PIN code up (api.postalpincode.in) to fill city and state. The dialog does not:
the admin types them.

## Rules (server)

- **`POST /api/customers`**, `[HasPermission("CUSTOMER.CREATE")]` (existing permission, no new one). Without a token
  401; without the permission 403 (and the usual `AUTHORIZATION_FAILED` / Denied audit row).
- Always a **customer**: user type 1 and the CUSTOMER role are fixed in the service. The body has no user type, role
  or password; if they are sent anyway they are ignored (checked by the e2e).
- The account is created by **`IUserAdminService.CreateUserAsync`** (the path of admin *New user*, CRM *convert*
  and the quotation-account kit): duplicate check, CUSTOMER role, wallet (`MST_Wallet`), password history, email
  marked verified, `MustChangePassword`. The `CreateUserRequest` validator runs on what is passed to it. The
  password is 16 random characters + "Qa7#", never shown, logged or returned.
- **No mail to the customer.** That path sends none. The existing staff alert does fire, as for any new customer:
  `TRN_AdminNotification` "New customer registered" ("Added by an administrator with <email> · <mobile>."), which
  the existing alert mail sends to the staff recipients (on Dev, to the SMTP sink).
- **One transaction** (inside the retrying execution strategy). The profile fields are set on the new `MST_User`
  row before its first save, so the row is inserted once, complete: the audit interceptor writes **one `CREATE`
  row** (module Identity, entity User, by the signed-in admin, all fields, password hash redacted) and no `UPDATE`
  row. `CreatedBy` is the admin.
- Duplicates are checked before the create and refused with **400 field errors** (`DUPLICATE_RECORD` on `email` /
  `mobileNumber`). Soft-deleted accounts are ignored, as the unique indexes `UX_User_Email` / `UX_User_Mobile` do.
  If two creates race, the unique index stops the second and it gets a 400 on `email`, not a 500.
- 201 reply: the `UserDetailDto` (same shape as `GET /api/customers/{id}`), message "Customer created. No email was
  sent: they sign in with Forgot password or Google."

## Where this differs from the brief, or was decided here

- Date of birth and gender are **required**, as the Register page requires them (the brief: "required fields
  should follow the same rules as registration"). The self-registration API itself still takes them as optional;
  only this new endpoint requires them.
- Home location is offered (optional) because `CreateUserRequest` and the customer record carry it.
- The brief allowed "opens the detail page (or offer it)": it opens it.
- `POST /api/users` (admin *New user*, `USER.CREATE`) is unchanged and can still make customers; this kit adds the
  customer-only path on the Customers page.

## Database

No migration, no new permission, no menu row (`CUSTOMER.CREATE` already exists and is granted to ADMIN).

## API

| Call | Change |
|---|---|
| `POST /api/customers` | **New**, `CUSTOMER.CREATE`. Body `{ fullName, email, mobileNumber, companyName?, addressLine1, addressLine2, city, state, country, postalCode, dateOfBirth, gender, gstin?, defaultLocationId? }`. 201 `UserDetailDto`; 400 field errors; 403 without the permission. |
| `GET /api/customers`, `GET /api/customers/{id}` | Unchanged (still on `CustomersController`). |

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Administration/AdminAddCustomer/AdminAddCustomerContracts.cs` (request record,
    `IAdminCustomerCreateService`, `AdminCreateCustomerRequestValidator`, picked up by the validator assembly scan)
  - `Regalis.Infrastructure/Services/AdminAddCustomer/AdminCustomerCreateService.cs`
  - `Regalis.API/Controllers/AdminAddCustomerController.cs` (`[Route("api/customers")]`, POST only)
- Backend existing, `backend/existing-files.diff` (apply by hand): `DependencyInjection.cs`, one registration
  (2 lines). Nothing else.
- Frontend `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo
  `frontend/`):
  - copies **`assets/AdminAddCustomer-AAC1.js`** (new chunk: the dialog, its rules and `POST /customers`)
  - patches `AdminCustomersPages-IA5T7i_C.js` (import, `usePermission("CUSTOMER.CREATE")`, header button,
    dialog; 3 edits, list page only)
  - `sw.js` revision `admin-add-customer-1` for both chunks and index.html
- Tests: `tests/e2e_admin_add_customer.py`, `tests/ui_admin_add_customer.py`, `tests/admin-add-customer.test.mjs`,
  and `tests/qa_accounts.py` (shared sign-in helper).

## Tests (local Dev, 30 Nov 2026, mail to the SMTP sink on 127.0.0.1:2525)

| Script | Result |
|---|---|
| `tests/e2e_admin_add_customer.py` | **35 / 35**: no token 401; MANAGER 403 and nothing created; full create (type, CUSTOMER role only, wallet, password history, verified, must change, every field, GSTIN upper-cased, address composed, one CREATE audit row by the admin with the fields and no hash, no UPDATE row, no mail to the customer, staff alert once); list / detail / manager can open it; a guessed password fails and Forgot password sends the reset code; body userType / roleIds / password ignored; duplicate email (other case), mobile (10-digit form), staff email -> 400 field errors, nothing created; empty form -> error on all 11 required fields, none on the optional ones; bad email / mobile / PIN / future DOB / gender 3 / short GSTIN / unknown location; optional fields null; unchanged: `GET /customers`, `/customers/{staff id}` 404, `POST /users` create and its duplicate 422 |
| `tests/ui_admin_add_customer.py` (1366 and 390 px) | **24 / 24**: button in the header; dialog fields and stars; empty submit -> 11 inline messages, nothing sent; typing clears them; existing customer's email -> server message under Email, dialog stays; 390 px dialog fits; create -> toast, the customer's page opens with the details; DB row; list search finds it; 390 px list; MANAGER sees no button; no uncaught script errors |
| `tests/admin-add-customer.test.mjs` | **5 / 5** (form rules and request body from the shipped chunk; page wiring; sw.js) |
| `node --test frontend/tests/` | 24 / 24 (unchanged) |

One test was corrected while building, not the code: the e2e first expected `roles == ["CUSTOMER"]`, but
`UserDetailDto.Roles` carries role **names** ("Customer"); it now checks `roleIds` against the CUSTOMER role id.
The first run also counted the staff alert mails (they quote the new customer's email) as mail to the customer; the
check now reads the `To:` header.

**Sign-ins for the tests.** `REGALIS_ADMIN_EMAIL` / `REGALIS_ADMIN_PASSWORD` are used when set. They were not set,
so the scripts (`tests/qa_accounts.py`) inserted their own short-lived staff accounts into `RegalisWorkSpace_Dev`:
`qa-aac-admin-<run>@example.test` (ADMIN) and `qa-aac-mgr-<run>@example.test` (MANAGER), with a random password
generated in memory and hashed the API's way (PBKDF2-HMAC-SHA256, 210 000 iterations), never written anywhere. They
are soft-deleted at the end (inactive, refresh tokens revoked). The helper refuses any database not ending `_Dev`.
These inserts bypass the API, so they have no CREATE audit row.

Test data: customers `qa-aac-<run>-*@example.test` / `qa-aac-ui-<run>-*@example.test` are soft-deleted by the
scripts (with their wallets and the staff alerts left, as for any deleted customer); the temporary staff accounts
are soft-deleted. Nothing is left active.

```
set SINK_MAIL_DIR=<sink mail folder>& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\admin-add-customer\tests\e2e_admin_add_customer.py
python -I deploy\admin-add-customer\tests\ui_admin_add_customer.py
node --test deploy\admin-add-customer\tests\admin-add-customer.test.mjs
```

## Local Dev install (done 30 Nov 2026)

- Backup `RegalisWorkSpace_Dev_20261130_before_admin_add_customer.bak` (SQL Server backup folder).
- Built in the compile tree (scratchpad, not in the repo); `Regalis.API/Application/Domain/Infrastructure/Shared`
  DLLs + PDBs copied to `D:\Regalis\local-dev\api` (the replaced ones kept in the scratchpad), API restarted.
- `node deploy\admin-add-customer\frontend\apply.mjs frontend`.

## Server deploy order (when asked; not done)

1. In `Regalis-live\backend`: add the three files under `backend/src` to their projects; apply
   `backend/existing-files.diff` (one registration in `DependencyInjection.cs`). Build, publish the API.
2. Front end: `node deploy\admin-add-customer\frontend\apply.mjs <site frontend folder>` (or copy the repo's
   `frontend/assets/AdminAddCustomer-AAC1.js`, `frontend/assets/AdminCustomersPages-IA5T7i_C.js` and
   `frontend/sw.js`).
3. No database step. Check that the roles that should add customers hold `CUSTOMER.CREATE` (Roles screen).
4. Sign in as an admin: Customers > Add New Customer; sign in as a manager: no button.

## Rollback

- API: remove the three files and the registration line, publish again (or put back the previous DLLs). Nothing
  else depends on them.
- Front end: put back the previous `AdminCustomersPages-IA5T7i_C.js` and `sw.js` (`git checkout` of the commit
  before this kit) and delete `assets/AdminAddCustomer-AAC1.js`.
- Customers already added stay; they are ordinary customer accounts.
