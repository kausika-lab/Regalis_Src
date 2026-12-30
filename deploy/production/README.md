# Production site (myregalis.com)

Production runs on the same server as UAT, fully separate from it.

| | UAT | Production |
|---|---|---|
| UI site | `regalis-ui`, http :8080 | `regalis-prod-ui`, http :80 `myregalis.com` + `www.` (443 after `06-https.ps1`) |
| API site | `regalis-api`, http :81 | `regalis-prod-api`, http `127.0.0.1:82` (local only) |
| Files | `C:\inetpub\wwwroot\Regalis_Src` | `C:\inetpub\wwwroot\Regalis_Prod` |
| Database | `RegalisWorkSpace_UAT` | `RegalisWorkSpace_PROD` |
| Uploads | `C:\ProgramData\Regalis\uploads` | `C:\ProgramData\Regalis\uploads_prod` |
| Pool recycle | every 29 h | daily 03:00 |
| DB backup | per deploy | nightly 02:00, 14 days (task "Regalis PROD nightly backup") |

Production has its own JWT signing key, so a UAT sign-in does not work on production.

**No online payments on production.** Customers pay at the front desk (cash,
UPI or card); staff credit their wallet with Admin > Wallet > "Add money";
customers then pay bookings, passes and memberships from the wallet. Staff can
also settle desk bookings and passes in cash. Production's `env.js` hides every
"Pay online" / "Pay now" / "Add funds" option (`deploy/offline-payments`), and
its web.config refuses the online-payment API calls, because the API's sandbox
gateway would otherwise accept a payment without any money. UAT keeps the
sandbox checkout for testing. Gap: there is no admin screen to record a desk
payment against an existing unpaid invoice (for example one raised from a
quotation); customers see "Pay at the front desk" on it.

## Setup (done 14 Oct 2026, kept for a rebuild)

1. `01-create-database.sql`: copy UAT to `RegalisWorkSpace_PROD` (refuses to overwrite).
2. `02-clean-data.sql`: keep staff + master data, remove customers and all transactions.
3. `04-create-sites.ps1`: folders, pools, sites, API web.config (from UAT's, new key).
4. `03-database-access.sql`: only `IIS APPPOOL\regalis-prod-api` can use the database (needs the pool from step 3).
5. `05-backup-task.ps1`: nightly backup.
6. `06-https.ps1 -Email <address>`: Let's Encrypt certificate once public DNS points here.
   The server sits behind Jio CGNAT, so a plain A record likely can't reach it;
   a Cloudflare Tunnel is the route instead: `09-go-public-cloudflare.ps1`
   (browser steps at the top of the script). `08-go-public-tailscale.ps1` is the
   fallback address on `*.ts.net`.
7. `07-move-to-sqlexpress.ps1`: moves the production database off the Developer
   edition (not licensed for production) onto SQL Server 2025 Express,
   `localhost\SQLEXPRESS`. Because this server is a domain controller, it first
   needs one AD group created by hand (the command is at the top of the script).
   `05-backup-task.ps1` and `promote-uat-to-prod.cmd` read the instance from the
   production API's connection string, so they follow the move.

## Shipping a change

Deploy and test on UAT as usual (`deploy-*.cmd`), then from an elevated prompt:

```
deploy\production\promote-uat-to-prod.cmd db\migrations\<the change's migration>.sql
```

It backs up production, applies the listed migrations, copies UAT's API and
frontend, checks `/health`, and rebuilds the frontend web.config
(`sync-frontend-config.ps1`). Never pass `_Rollback` or `_UAT_ONLY` scripts.

## 16 Nov 2026: all kits deployed straight to production (UAT skipped)

UAT could not be updated: `REGALIS\Administrator` has no login on the default SQL instance
that holds `RegalisWorkSpace_UAT`. Production was therefore released directly, after testing
on a restored copy of the production database.

- **API**: rebuilt on this server from `Downloads\Regalis-live\backend` plus the kits, in
  this order: profile-email, customer-portal, billing-finance, customer-ux, admin-customer,
  customer-10. The source with one git commit per kit is in `C:\RegalisBuild` (`git log`);
  the published build is `C:\RegalisBuild\publish`.
- **Database**: the 8 migrations from `20261101165945_BillingFinance` to
  `20261114150000_CustomerTenItems` (oldest first), plus
  `Notifications.CustomerEmailPortalUrl = https://myregalis.com`.
- **Frontend**: repo `frontend/` plus `deploy\billing-finance\frontend\apply.mjs`.
- **Tests** (on the copy): API smoke tests (Role on the profile, dashboard by location,
  payment history, delete-account check, waiting list, pay-later pass → Awaiting payment →
  desk payment → Active, a pay-later booking, double booking refused, billing endpoints), and
  a headless Chrome tour of 13 customer and 50 admin pages with no errors.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261116_1308_all_kits` and
  `RegalisWorkSpace_PROD_20261116_1308_all_kits.bak` (SQLEXPRESS Backup folder). To roll back,
  run the eight `_Rollback.sql` scripts newest first, then restore both folders.

## 20 Nov 2026: CRM and Wi-Fi kits deployed straight to production (UAT skipped)

- **API**: `C:\RegalisBuild` commit `kit: crm + wifi` (the two kits' `backend/src` plus their
  DI lines), published to `C:\RegalisBuild\publish_crm_wifi` and copied to `Regalis_Prod\api`.
- **Database**: `20261119120000_Crm.sql`, then `20261119180000_Wifi.sql`.
- **Config**: production API web.config now has `Wifi__EncryptionKey` (new random key). Keep a
  copy of that value somewhere safe: without it the stored Wi-Fi passwords cannot be read.
- **Frontend**: repo `frontend/` (CRM + Wi-Fi pages, `crm-track.js`), then `sync-frontend-config.ps1`.
- **Wi-Fi runs on the simulated controller** (no hardware yet). Paying customers are issued
  access and emailed from now on (only payments after the migration, `issue.sinceUtc`).
- **Tests** (on `RegalisWorkSpace_PRODTEST`, a fresh copy of production): `testrun\smoke.mjs`
  36/36, `testrun\crm-wifi.mjs` 21/21; a desk-paid day pass was issued Wi-Fi within seconds.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261120_1041_crm_wifi` and
  `RegalisWorkSpace_PROD_20261120_1041_crm_wifi.bak`. To roll back: run `20261119180000_Wifi_Rollback.sql`
  then `20261119120000_Crm_Rollback.sql`, and restore both folders.

**Until UAT is brought up to the same build, `promote-uat-to-prod.cmd` refuses to run**
(UAT's API is older). To bring UAT level: give an admin a login on the default instance,
apply the same 8 migrations to `RegalisWorkSpace_UAT`, then copy `C:\RegalisBuild\publish`
(without web.config) to `Regalis_Src\api` and the production frontend files to
`Regalis_Src\frontend`.

## 25 Nov 2026: Offers kit deployed straight to production (UAT skipped)

- **API**: `C:\RegalisBuild` commit `kit: offers` (the kit's `backend/src` plus the edits in
  `deploy\offers\backend\existing-files.diff`, applied by hand to the real source), published to
  `C:\RegalisBuild\publish_offers`; the `Regalis.*` files were copied to `Regalis_Prod\api`.
- **Database**: `20261123120000_Offers.sql`.
- **Frontend**: the two new chunks (`OffersKit-OF1.js`, `OffersAdminPage-OF1.js`), the four patched
  ones (`index`, `BookWorkspacePage-MB2`, `PassesPage`, `MembershipPage`) and `sw.js` (`offers-4`).
  `env.js` and `web.config` were not touched.
- **Nothing changes for customers until an admin creates and activates an offer** (Sales > Offers).
  Production takes no online payments, so offers apply to wallet and pay-later purchases.
- **Tests** (on `RegalisWorkSpace_PRODTEST` with the migration, new build on port 5099):
  `testrun\offers.mjs` 26/26 (admin CRUD, permissions, portal lists, preview arithmetic, a pay-later
  day pass with an offer, delete refused once used), `testrun\offers-booking.mjs` (a booking with a
  20% offer: 200.00 - 40.00, GST on 160.00, total 188.80, invoice names the offer; a plain booking
  still 236.00; the use is given back on cancel), `smoke.mjs` 35/36 (the one miss was "open cash
  register": a session was already open from an earlier run that day), `crm-wifi.mjs` 21/21, and
  the headless Chrome tour of 13 customer and 70 admin pages with no errors.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261125_1204_offers` and
  `RegalisWorkSpace_PROD_20261125_1204_offers.bak`. To roll back: restore both folders, then run
  `20261123120000_Offers_Rollback.sql` (it drops the offer tables).

## 25 Nov 2026: past dates in the customer portal (frontend only)

`deploy/past-dates`: customers can pick past dates in Book a Workspace and Passes and see that day,
but cannot book or buy on it (view only; server rules unchanged). Files: `BookWorkspacePage-MB2.js`,
`PassesPage-CxAkHUg-.js`, `sw.js` (`past-dates-1`). Backup:
`C:\inetpub\wwwroot\Regalis_Prod_backup_20261125_2341_past_dates_frontend`.

## 1 Dec 2026: 11 kits deployed straight to production (UAT and PRODTEST skipped, on request)

Kits: PDF header email, meeting-room-slots, admin-add-customer, invoice-pdf-layout,
invoice-pdf-gst-details, invoice-pdf-more-details, invoice-pdf-no-payment-rows, always-booked-cabin,
expiring-bookings, welcome-popup, booking-start-end-popup.

- **API**: `C:\RegalisBuild` branch `release-20261201` (one commit per kit, on top of `release-20261128`),
  published to `C:\RegalisBuild\publish_20261201`; only the `Regalis.*` dll/exe/xml files were copied to
  `Regalis_Prod\api` (web.config and appsettings untouched).
- **Database** (in this order): `20261130120000_MeetingRoomGap`, `20261130130000_CompanyEmailAccounts`,
  `20261130140000_AlwaysBookedCabin`, `20261201090000_CompanyWebsiteSetting`, `invoice-pdf-layout\db\company-details.sql`,
  `20261201100000_ExpiringBookingsSettings`, `20261201110000_InvoiceDefaultSacCode`, `invoice-pdf-gst-details\db\invoice-terms.sql`,
  `20261201120000_CompanyBankAccountType`, `invoice-pdf-more-details\db\bank-details.sql`, `invoice-pdf-more-details\db\centre-address.sql`,
  `20261201130000_UserWelcomeShown`, `20261201150000_BookingPopupSeen`. Output: `C:\inetpub\wwwroot\prod_migrations_20261201.log`.
- **Invoice terms**: production already had its own 10 terms (bookings / wallet wording), so `invoice-terms.sql`
  left them; they now also print on invoices raised from quotations. The kit's approved invoice terms were not applied.
- **Frontend**: `sw.js` and 7 chunks (`index`, `AdminAddCustomer-AAC1`, `AdminCustomersPages`, `AdminDashboardPage`,
  `BookWorkspacePage-MB2`, `BookingPopups-BP1`, `WelcomePopup-WP1`). `env.js` and `web.config` not touched.
- **Checks**: `/health` Healthy, new chunks served, https://myregalis.com 200. No signed-in tests were run.
- **Values before**: `C:\inetpub\wwwroot\prod_values_before_20261201.txt`.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261201_1717_dec01_kits` and
  `RegalisWorkSpace_PROD_20261201_1717_dec01_kits.bak`. To roll back: restore both (simplest), or run the
  `_Rollback.sql` scripts newest first and restore the folder; put old company values back from the "values before" file.

## 7 Dec 2026: the 3 Dec changes deployed straight to production (UAT and PRODTEST skipped, on request)

Kits / changes: purchase-workflow (Purchase Management), quotation-terms-default, booking-detail-link,
Date of Birth optional on Register / Onboarding, Membership page and Book Pass card tweaks.

- **API**: `C:\RegalisBuild` branch `release-20261207` (from `release-20261201`; commits `kit: quotation-terms-default`,
  `kit: purchase-workflow`), published to `C:\RegalisBuild\publish_20261207`; only the `Regalis.*` dll/exe/xml copied.
- **Database**: `20261203120000_PurchaseWorkflow.sql` (3 new tables, `Purchase.DuplicatePaymentWindowSeconds`,
  Purchase Management menu; the PURCHASE.APPROVE grant added no rows on production). Output: `C:\inetpub\wwwroot\prod_migrations_20261207.log`.
- **Frontend**: `sw.js` and 11 chunks (`index`, `AdminExpensesPage-EX3`, `AdminPurchaseOrderPages`, `AdminQuotationPages`,
  `BillingPayables-BF1`, `BookingDetailPage-BD1`, `MembershipPage`, `OnboardingPage`, `PassesPage`, `PurchaseWorkflow-PW1`,
  `RegisterPage`). `env.js` and `web.config` not touched.
- **Checks**: `/health` Healthy, new chunk served over https. No signed-in tests were run.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261207_1101_dec03_kits` and
  `RegalisWorkSpace_PROD_20261207_1101_dec03_kits.bak`. To roll back: restore both, or restore the folder and run
  `20261203120000_PurchaseWorkflow_Rollback.sql`.

## 16 Dec 2026: invoice data fixes and INV- invoice numbering (UAT skipped, on request)

- **Data fixes** (`db/data-fixes/20261216_prod_invoice_quotation_fix.sql`, `20261216b_prod_quotation_14_renumber.sql`):
  invoices REG/INV/2026-27/00048 -> INV-000003 and REG/INV/2026-27/00052 -> INV-000004; invoice REG/INV/2026-27/00051
  and quotation REG/QTN/2026-27/00013 soft-deleted; quotations 00010 -> 00003 and 00014 -> 00004 (the deleted test
  quotation 4 became 00004-DEL). Backup before: `RegalisWorkSpace_PROD_20261216_before_inv_qtn_fix.bak`.
- **Kit invoice-number-inv** (`deploy/invoice-number-inv`): new invoices are numbered INV-000005, INV-000006, ...
  API from `C:\RegalisBuild` branch `release-20261216` (commit `kit: invoice-number-inv`), published to
  `publish_20261216`, `Regalis.*` copied. Database: `20261216120000_InvoiceNumberInv.sql` (run with the pool stopped).
  Tested 12/12 on `RegalisWorkSpace_PRODTEST_INV`. Log: `C:\inetpub\wwwroot\prod_deploy_20261216_invoice_number.log`.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261216_1302_invoice_number` and
  `RegalisWorkSpace_PROD_20261216_1302_invoice_number.bak`. Rollback: see the kit README.

## 17 Dec 2026: Visitors and the 14-17 Dec kits (UAT skipped; tested on a fresh production copy)

Kits: visitors (incl. "Who is coming"), invoice-edit, compliance-alerts, customer-followups, admin-add-customer
(optional fields), crm-visitor-email, crm-report-charts, daily-booking-report, block-date-range, checklist-import.
**Not released: `deploy/pass-desk`** (open decisions; tested only against a local shim). Production keeps its Passes
page (`PassesPage-CxAkHUg-.js`, sw.js revision `pass-card-trim-1`).

- **Tests** on `RegalisWorkSpace_PRODTEST` (fresh copy, migrations run twice, API on 5099, mail to a local sink):
  smoke 36/36, crm-wifi 21/21, targeted release checks 43/43, kit e2e suites all pass apart from test-environment
  artefacts (details and logs in `C:\RegalisBuild\testrun`, `*-20261217*`). No worker exceptions over 27 minutes.
- **API**: `C:\RegalisBuild` branch `release-20261217` (from `release-20261216`, one commit per kit), published to
  `publish_20261217`; only the `Regalis.*` dll/exe/xml copied.
- **Database** (pool stopped): `20261214120000_Visitors`, `20261215120000_VisitorsWhoIsComing`, `20261216120000_CrmVisitorEmail`,
  `20261216160000_InvoicePlaceOfSupply`, `20261216180000_ComplianceAlerts`, `20261216200000_CrmCustomerFollowUp`,
  `20261217120000_DailyBookingReportMenu`. Output: `C:\inetpub\wwwroot\prod_migrations_20261217.log`.
- **Frontend**: `C:\RegalisBuild\frontend_20261217` (repo `frontend/` with production's Passes page), robocopy without
  `env.js` / `web.config`.
- **Checks**: `/health` Healthy, https site and new chunks 200, no errors in the API log after restart.
- **Go-live to-dos (Visitors)**: give front-desk staff VISITOR.VIEW + VISITOR.EDIT; put `/admin/visitors/kiosk` on the
  reception screen; send one invitation to yourself and check the email.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261217_1224_dec17_kits` and
  `RegalisWorkSpace_PROD_20261217_1224_dec17_kits.bak`. To roll back: restore both (simplest), or restore the folder
  and run the seven `_Rollback.sql` scripts newest first.

## 25 Dec 2026: Support & Contact at /help (frontend only)

- **Kit** `deploy/support-qr`: public page https://myregalis.com/help (member signs in there and raises / reads tickets).
  Files: new `assets/SupportDeskPage-SQ1.js`, repo `index-DI5X4c9f.js`, and repo `sw.js` with the Passes page entry kept
  at `pass-card-trim-1` (pass-desk is still not on production). No API, database or menu change.
- **Booking-number check** (`db/data-fixes/20261225_booking_number_sequence_CHECK_readonly.sql`): production "ok"
  (counter 39 = highest REG- number), so the resync script was **not** run. Invoice, pass and payment counters also match.
  Do not run that kit's `_Rollback.sql` on production: it holds Dev's values.
- **Checks**: `/help`, the new chunk and `/api/settings/public` answer 200 over https. Not signed-in tested.
- **Backup**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261225_1255_support_qr_frontend` (`sw.js`, `index-DI5X4c9f.js`).
  To roll back: copy both back and delete `assets\SupportDeskPage-SQ1.js`.

## 25 Dec 2026 (afternoon): pass-desk (a day pass holds a real desk) + sign-in/sign-up redesign
- **API**: `C:\RegalisBuild` branch `release-20261225` (commit `8c242cd`) = `release-20261217` + kit `deploy/pass-desk`, applied by hand and built here for the first time (`publish_20261225`); `Regalis.*` dll/exe/xml only. Fixes over the kit as shipped: real types (DateOnly pass dates, `BookingPaymentStatus`, `INumberSequenceService`), conflict check through `BookingEngineLocks`, the holding booking is never `IsPayLater` (PayLaterSweeper would have cancelled it 30 min after start), status history on hold/release, desk released on upgrade and by PayLaterSweeper, My Passes shows the desk. New routes `GET /api/passes/desk-options`, `GET /api/availability/day-capacity`; `POST /api/passes/purchase` takes optional `workspaceId`. **No SQL, no migration.**
- **Frontend**: `PassesPage-CxAkHUg-.js` (desk picker), `index-DI5X4c9f.js` + `index-BgQ7mK4p.css` (Praveenkumar's sign-in/sign-up two-column split, main `6376b5e`; then at 15:49 main `2060d3e` (`RegisterPage-ClfJATK5.js`, index js/css, sw.js `login-split-6`; backup `Regalis_Prod_backup_20261225_1549_login_split_6`)), `sw.js` from main (Passes page `pass-desk-1`). env.js, web.config and `AdminMaintenancePage-MT4.js` untouched.
- **Tested** against the real build on a fresh `RegalisWorkSpace_PRODTEST` (prod copy 14:56), shim off: e2e 20/20 (adapted to prod data: 5-day pack, DDK-D-02, 28 Dec), hot desk refused at purchase `WORKSPACE_WALK_IN_ONLY` (HTTP 422), two simultaneous wallet buyers -> loser `WORKSPACE_NOT_AVAILABLE` and not charged, cancel -> booking 5 and desk back on sale, Book Workspace sees the desk busy all pass days, pay-later release and upgrade free the desk. All test rows deleted.
- **Known, accepted**: pass prices unchanged (decided 25 Dec). On prod the Single Day plan is inactive; packs are 5/10/20 days. HOT-D-01 has a monthly price (7,000) so the picker offers it as holdable. **Online payment race**: the loser gets `WORKSPACE_NOT_AVAILABLE` but the gateway has already taken the money - payment row left Pending, refund by hand. Pre-existing: concurrent `/passes/order` calls can deadlock in `NumberSequenceService`.
- **Checks**: live chunk contains `/passes/desk-options`, live sw.js reads `pass-desk-1`, `/`, `/login`, `/passes`, `/help`, `/api/settings/public` 200, API Healthy, no errors in the log. Restart signed everyone out once. Not signed-in tested on live.
- **UAT**: `Regalis_Src` pulled to main `6376b5e`; its earlier local changes are in `git stash` ("UAT local state before pass-desk pull 20261225_1536") and copied to `C:\inetpub\wwwroot\Regalis_Src_backup_20261225_1536_before_pull`. UAT's API (28 Oct build, default SQL instance, `RegalisWorkSpace_UAT`) was **not** updated - its database is months of migrations behind.
- **Backup / rollback**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261225_1537_pass_desk` (api + frontend) and `RegalisWorkSpace_PROD_20261225_1537_pass_desk.bak`. Roll back: stop `regalis-prod-api`, robocopy the backup `api` back, start; copy the four frontend files back. Passes bought meanwhile keep their `TRN_Booking` rows (`BookingSource = 3`).

## 30 Dec 2026 (morning): monthly terms ticks on the admin Workspaces screen (UAT skipped)

- **Kit** `deploy/workspace-monthly-terms` (main `2166bce`), admin half. **Database**: `20261229000000_WorkspaceMonthlyTermsSetting.sql`.
- **Frontend**: released as `WorkspacesPage-WC3.js`, because Cloudflare had the old `WC2` cached for a year. **Rename a chunk when
  changing it** unless `web.config` lists it as no-cache. Do not re-run that kit's `.cmd`: it only knows WC2.
- The `Tenant*-TL1.js` chunks (saas-tenancy, unfinished, not linked from the app) are **not** on production.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261230_1126_monthly_terms_frontend` and `RegalisWorkSpace_PROD_20261230_1126_monthly_terms.bak`.

## 30 Dec 2026 (evening): the monthly terms ticks take effect for customers (UAT skipped)

- **Kit** `deploy/monthly-terms-portal`: off-sale terms are greyed out on Book a Workspace and refused by the API; ticks on every hot
  desk and on Virtual Office (these switch the `MEM-VIRTUAL-*` plans); a hot desk with a monthly price is bookable by the month.
- **API**: `C:\RegalisBuild` branch `release-20261230`, published to `publish_20261230`; `Regalis.*` dll/exe/xml only. No migration.
- **Frontend**: `WorkspacesPage-WC5.js` (new), `BookWorkspacePage-MB2.js`, `index-DI5X4c9f.js`, `sw.js` (`monthly-terms-portal-1`).
  `env.js` and `web.config` not touched.
- **Tests** on `RegalisWorkSpace_PRODTEST`: kit suite 42/42, smoke 36/36. Not signed-in tested on live. The restart signed everyone out once.
- **Backups**: `C:\inetpub\wwwroot\Regalis_Prod_backup_20261230_2231_monthly_terms_portal` (api + frontend) and
  `RegalisWorkSpace_PROD_20261230_2231_monthly_terms_portal.bak`. To roll back: stop `regalis-prod-api`, copy the backup's `Regalis.*`
  api files back, start it, then copy back `BookWorkspacePage-MB2.js`, `index-DI5X4c9f.js` and `sw.js`. No database step.
