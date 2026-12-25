# saas-tenancy kit (29 Nov 2026)

Turns Regalis into a multi-tenant product: many workspace operators on one
system, each unable to reach the others' data, each paying a subscription.

**The database half is built, applied and tested.** It lives in `db\saas` and
runs against a new database, `RegalisWorkSpace_SaaS`. The single-tenant
databases are untouched.

**The backend half is source only.** `api\` in this repository is compiled
assemblies, not source, so nothing here can be compiled or run from this
machine. These files are written against the architecture recorded in
`architecture.md` and follow the same kit convention every previous backend
change used: source here, built and deployed by whoever holds the solution.

## What is done, and what is not

| | State |
|---|---|
| `RegalisWorkSpace_SaaS` database, 118 tables + 11 platform tables | **Applied and verified** |
| `TenantId` on 113 tables, backfilled, FK'd, indexed, no defaults | **Applied** |
| 64 unique indexes rescoped to the tenant | **Applied** |
| Row-Level Security over 117 tables, filter + insert/update block | **Applied** |
| Tenant provisioning procedure, routing table, plans, platform account | **Applied** |
| Gold and Premium packages, feature catalogue, per-tenant branding | **Applied** |
| Six-check isolation self-test | **Passing** |
| Backend: tenant context, interceptors, filters, middleware, controllers | Source written, **not compiled** |
| Frontend: branded tenant sign-in, sign-up, package comparison | **Applied**, served by a dev stub |
| Tenant dashboard (`/tenant/dashboard`): members, occupancy, revenue, package usage | **Applied**, served by a dev stub |
| A password chosen at sign-up, and shown/hidden on every password field | **Applied** |
| Platform console screens, billing gateway, usage metering job | Not started |

## The packages

Two, and the difference between them is data, not code:

```
MST_Feature        what the product can do          19 capabilities
MAP_PlanFeature    which package includes what      Gold 8, Premium 19
MAP_FeatureMenu    which screens a capability brings
MAP_TenantFeature  a grant or revoke for ONE tenant, off-plan
```

`Platform.usp_ApplyPlanToTenant` recomputes a tenant's `MAP_RoleMenu` as "the
template, intersected with what the package allows", so upgrading Gold to
Premium is one call and the new screens appear at the next sign-in. Gold is
missing exactly the Premium modules: branches, door access and attendance,
housekeeping and services, inventory, assets, advanced finance, advanced
reporting, administration.

A menu follows its **nearest mapped ancestor** — hiding `ADM_FINANCE` takes
every screen beneath it — and a menu mapped to nothing is allowed, so a screen
added later is never silently hidden.

`MAP_TenantFeature` exists because sales promises things. Without it the only
way to honour "we'll throw in inventory" is a third package, and after a year
there are eleven nobody can price.

**Prices in `006` are placeholders** (Gold ₹7,999, Premium ₹19,999 a month).
They are rows; set them to your real ones.

## What a tenant customises

Each operator's own prices were already theirs — `MST_PassPlan`,
`MST_Workspace`, `MST_ServiceItem` and `MST_AppSetting` all carry `TenantId`
from `002`, behind row-level security. `006` adds the identity around them:
display name, logo, two brand colours, tagline and support contact. The colour
scheme is itself a Premium capability (`BRANDING.THEME`); Gold keeps its logo
and the house palette.

## The design in six sentences

1. Every tenant-owned row carries `TenantId`; nothing derives it through a parent.
2. The API resolves the tenant from the **host name** before sign-in and from
   the access token's `tid` claim after it — never from a header, query string
   or body.
3. On every connection open, the API tells SQL Server which tenant it is
   working for (`sp_set_session_context`).
4. Row-Level Security filters every table against that value and **blocks**
   inserts and updates that would cross a tenant.
5. EF Core global query filters do the same in the application, so a mistake
   has to get past both.
6. Platform staff live in their own table and their own authentication scheme,
   so no role on any tenant account can reach across tenants.

Layers 3–4 exist because layer 5 will be forgotten somewhere across 118 tables
and several hundred endpoints. Layer 5 exists because a clear exception beats
an empty result set when you are debugging.

## Files

```
backend/src/Regalis.Domain/Common/ITenantOwned.cs
backend/src/Regalis.Application/Tenancy/ITenantContext.cs
backend/src/Regalis.Infrastructure/Tenancy/TenantSessionInterceptor.cs
backend/src/Regalis.Infrastructure/Tenancy/TenantSaveChangesInterceptor.cs
backend/src/Regalis.Infrastructure/Persistence/TenantModelBuilderExtensions.cs
backend/src/Regalis.API/Middleware/TenantResolutionMiddleware.cs
backend/src/Regalis.API/Controllers/TenantAuthController.cs
backend/src/Regalis.API/Controllers/PlatformController.cs
backend/src/Regalis.API/Controllers/TenantSignupController.cs
backend/src/Regalis.API/Controllers/TenantDashboardController.cs
frontend/TenantLoginPage-TL1.js       -> /tenant/login,     branded per tenant
frontend/TenantPlansPage-TL1.js       -> /tenant/plans,     Gold vs Premium
frontend/TenantSignupPage-TL1.js      -> /tenant/signup,    a new operator
frontend/TenantDashboardPage-TL1.js   -> /tenant/dashboard, where sign-in lands
frontend/TenantShared-TL1.js          -> the password field and the session helpers
```

## Signing a tenant up

Three ways in, and they all end at the same place —
`Platform.usp_ProvisionTenant`, which does the whole thing in one transaction:

| | |
|---|---|
| `/tenant/signup` | self-service, the page above |
| `POST /api/platform/tenants` | the platform console, for a sales-led signup |
| the procedure, in SQL | how you add one today |

**The sign-up form collects a password; nothing else does.** The person
filling that form IS the first administrator, so they choose their own
password and can sign in the moment the workspace exists. None of the
reasoning that kept the field out survives being wrong about this - all of it
still holds:

| | |
|---|---|
| nothing is invented | no default password exists anywhere, so there is none to guess |
| nothing is emailed | the password is typed by its owner and goes nowhere else |
| nothing is stored | the API hashes it; `usp_ProvisionTenant` refuses a value that is not already a hash |
| the invitation lives | an admin created FOR somebody - platform staff, or their own admin later - still gets no password and a single-use invitation |

So `POST /api/platform/tenants` passes no hash and `POST /api/tenant/signup`
does. Both end at the same procedure.

Every password field on these pages can be unmasked. It starts masked, the
toggle is a `type="button"` so it cannot submit the form, and nothing records
that it was used.

The subdomain is validated before it reaches the database: 3–32 characters,
no leading or trailing hyphen, no double hyphen, and a reserved list
(`www`, `api`, `admin`, `app`, `platform`, `login`, `billing`…) so a tenant
can never sit in front of the real site. The availability check answers about
**one** name the person already typed; it never lists what is taken, because
that is a customer list.

Proven end to end on the dev stub: a sign-up created Nimbus Works on Premium
with its own 8 roles, 239 menu mappings, 19 number sequences starting at zero,
one branch and one passwordless admin — and `nimbus.localhost:8081` served its
sign-in page immediately.

All four pages are live in `frontend/assets` with routes in the **public** group
beside `/login` — a sign-in page must not sit behind the guard that redirects
to a sign-in page. They are served on the dev stub
(`REGALIS_SAAS_STUB=1`, port 8081): `http://acme.localhost:8081/tenant/login`.
Signing in now lands on **/tenant/dashboard**, which reads real figures from
the real database through `dbo.usp_TenantDashboard`: members, staff, desks in
use right now, revenue taken, what is outstanding, bookings today, and how
much of the package's limits are used. The member portal behind it is still
the real API's job.

The stub issues an **opaque session id held in memory**, never a JWT. A token
signed by scaffolding would be a credential the .NET API neither issued nor
trusts, and the moment one exists somebody writes code that accepts it. The
session is bound to the subdomain it was issued at, so a session from
`acme.localhost` is answered "workspace not found" at `nimbus.localhost` -
the same rule row-level security enforces one layer down.

## Changes needed in files this kit does not contain

These are edits to existing source, which is not in this repository. They are
listed here so whoever holds the solution can make them.

| File | Change |
|---|---|
| `RegalisDbContext.OnModelCreating` | after the soft-delete filter: `modelBuilder.ApplyTenantFilters(() => tenantContext);` then `modelBuilder.AssertEveryTenantTableIsFiltered();` |
| `IPlatformService` | `ProvisionTenantAsync` gains `string? adminPasswordHash`, passed to `@AdminPasswordHash`; add `SubdomainTakenAsync`, `ApplyPlanToTenantAsync` and `SignInUrlFor` for `TenantSignupController` |
| Rate limiting | `TenantSignupController` names two policies, `"public"` and `"signup"`. An anonymous endpoint that creates tenants needs a real limit, not a comment |
| `TenantDashboardController` | needs no change elsewhere, but its connection MUST come from the DbContext - a hand-opened connection has no session context and `usp_TenantDashboard` refuses it |
| Every tenant-owned entity | add `int TenantId { get; set; }` and `: ITenantOwned` — 113 classes |
| `Program.cs` / DI | register `ITenantContext` scoped; add both interceptors to `AddDbContext`, the session one first; `app.UseMiddleware<TenantResolutionMiddleware>()` after `UseAuthentication`, before `UseAuthorization` |
| `TokenService` | add the `tid` claim beside `sub`, `loc`, `perm` |
| `AuthService.LoginAsync` | drop any tenant parameter — the context supplies it; the user lookup is already filtered |
| `SettingService` | cache key becomes `(TenantId, SettingKey)` — **a shared cache here applies one operator's booking rules to another** |
| `NumberSequenceService` | the `UPDATE … OUTPUT` takes `TenantId` in its `WHERE` |
| Every background job | no ambient request means no tenant; loop tenants explicitly and set the context per iteration |
| Connection string | the API connects as a login in `rg_app`, **not** `db_owner` — a `db_owner` can switch the security policy off |

## Testing

`db\saas\900_VerifyIsolation.sql` is the database's own proof and passes today.

The application-level equivalent is the gate for this work and is not yet
written: authenticate as Tenant A, then attempt to read and mutate Tenant B's
row by id, for every endpoint in `endpoints.md`. Every attempt must return
**404, not 403** — a 403 confirms the row exists. That suite is the definition
of done, and it runs on every change from then on.

## Known risk carried over

`SKILL.md` records a compromised retry strategy (the MARS caveat). Tenancy adds
contention on exactly the paths that depend on it. Fix that before the
enforcement work goes to UAT, rather than debugging deadlocks through a new
filter.
