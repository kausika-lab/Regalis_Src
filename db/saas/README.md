# db\saas — the multi-tenant database

A **separate** database, `RegalisWorkSpace_SaaS`. The single-tenant databases
(`RegalisWorkSpace`, `_UAT`, `_Dev`, `_Test`) are not touched by anything in
this folder, and every script refuses to run unless the database name ends in
`_SaaS`.

It was created as a copy of `RegalisWorkSpace_Dev` (`BACKUP … WITH COPY_ONLY`,
then `RESTORE` under a new name), so Regalis arrives as Tenant 1 with its real
data rather than an empty shell. That is the pilot tenant.

## Run order

```
sqlcmd -S localhost\SQLEXPRESS -d RegalisWorkSpace_SaaS -E -C -I -b -i 001_PlatformFoundation.sql
sqlcmd … -i 002_TenantColumns.sql
sqlcmd … -i 003_TenantUniqueIndexes.sql
sqlcmd … -i 004_RowLevelSecurity.sql
sqlcmd … -i 005_TenantProvisioning.sql
sqlcmd … -i 006_PackagesAndBranding.sql
sqlcmd … -i 007_SignupPasswordAndDashboard.sql
sqlcmd … -i 900_VerifyIsolation.sql     -- run this after ANY schema change
```

All of them are idempotent, and **in order**: 007 replaces the procedure 005
creates, so re-running 005 afterwards would put the old one back. 900 is the
test, not a migration: it creates a throwaway tenant, tries six ways to cross
the boundary, and removes it again.

## What each script does

| | |
|---|---|
| 001 | The platform control plane: tenants, plans, subscriptions, platform invoices, usage metering, platform users, impersonation records, platform audit and login history, billing webhook events. |
| 002 | `TenantId` on all 113 tenant-owned tables, backfilled to Tenant 1, foreign-keyed and indexed, **then the default dropped** so a forgotten tenant is an error rather than a silent write into Regalis. Records the classification in `SYS_TenantTable`. |
| 003 | Rebuilds 64 unique indexes with `TenantId` leading. Four stay global on purpose — see the header of that file. |
| 004 | Row-Level Security over 117 tables: a filter predicate plus block predicates on insert and update. |
| 005 | `MST_TenantRoute` (subdomain → tenant), `Platform.usp_ProvisionTenant`, the plan catalogue, Regalis's own subscription, the first platform account, and the database roles. |
| 006 | The Gold and Premium packages: the feature catalogue, which screens each capability brings, per-tenant branding, and `Platform.usp_ApplyPlanToTenant`. |
| 007 | `@AdminPasswordHash` on provisioning (the sign-up form now collects a password), and `dbo.usp_TenantDashboard` — the figures behind /tenant/dashboard, in one row, with **no `WHERE TenantId` anywhere in it**. |

## How the tenant reaches the database

The API calls `sp_set_session_context N'TenantId'` when it opens a connection
for an authenticated request. Every RLS predicate compares that to the row.

- **Not set → nothing is visible.** The database fails closed.
- Connection pooling resets `SESSION_CONTEXT`, so a pooled connection cannot
  carry one tenant's id into another tenant's request. The API sets it on
  every open regardless.
- `N'PlatformAccess' = 1` lifts the filter. It is for the platform console and
  for these scripts. The application role is denied the platform schema, and
  any use of it against tenant data belongs in `TRN_PlatformAuditLog`.
- **RLS applies to `db_owner` and `sysadmin` too.** There is no "admin sees
  everything" escape, which is what makes the isolation testable on a laptop.

To query the database by hand you must therefore say who you are:

```sql
EXEC sys.sp_set_session_context @key = N'PlatformAccess', @value = 1;  -- everything
-- or
EXEC sys.sp_set_session_context @key = N'TenantId', @value = 1;        -- as Regalis
```

## Adding a tenant

```sql
DECLARE @id int;
EXEC Platform.usp_ProvisionTenant
     @TenantCode = N'ACME', @LegalName = N'Acme Coworking Private Limited',
     @DisplayName = N'Acme Coworking', @Subdomain = N'acme',
     @BillingEmail = N'billing@acme.example', @PlanCode = N'GROWTH',
     @AdminFullName = N'Acme Admin', @AdminEmail = N'admin@acme.example',
     @AdminMobile = N'9000000111', @LocationName = N'Acme Koramangala',
     @NewTenantId = @id OUTPUT;
```

The new tenant receives its **own copies** of the 8 roles, 498 role-permission
rows, 244 role-menu rows, 105 settings and 19 number sequences (all starting at
zero), plus one location and one admin account. Copies, not references: a
platform change must never silently rewrite a live tenant's booking rules.

Called this way, with no `@AdminPasswordHash`, the admin is created **with no
password** and the API sends a single-use invitation. That is the right call
for a tenant somebody else is opening — platform staff must not choose a
customer's password.

Self-service sign-up passes the hash of the password that person typed into
the form, so they can sign in immediately:

```sql
     @AdminPasswordHash = N'v1.210000.<salt base64>.<key base64>',
```

The procedure takes the **hash**, never a password, and refuses a value that
is not in that shape — so a caller that forgets to hash gets an error instead
of writing a plain-text password into `MST_User`. What has not changed is
that no password is ever invented: there is no default credential anywhere in
provisioning, with or without that parameter.

## Three identity tiers

| Tier | Table | Scope |
|---|---|---|
| Platform staff | `MST_PlatformUser` | every tenant, through `PlatformAccess` |
| Tenant admin | `MST_User` + ADMIN role | one tenant |
| Tenant's users | `MST_User` | one tenant, and their own rows within it |

Platform staff are a **separate table** on purpose. If they were rows in
`MST_User` with a special role, "can see every tenant" would be one role
assignment away from any tenant admin.

## Before this goes near production

- **Rotate the platform password.** `005` copies `admin@regalis.in`'s hash into
  `platform@regalis.in` so the console opens on a developer machine. On UAT and
  production, create the owner with a `NULL` hash and send an invitation.
- **Give the API its own SQL login in `rg_app`, not `db_owner`.** A `db_owner`
  can switch the security policy off, which would make every guarantee here a
  comment. `rg_app` is explicitly denied `ALTER ANY SECURITY POLICY`, the
  `Platform` schema and `MST_PlatformUser`.
- **Turn `MST_PlatformUser.MfaEnabled` on.** The column exists and defaults to
  0; the sign-in path should refuse a platform login without it.
- **Never expose `MST_TenantRoute` as a list.** It is the one table outside RLS,
  because resolving `acme.regalis.app` happens before anyone has authenticated.
  It answers "who is acme?", never "who are all of you?".
