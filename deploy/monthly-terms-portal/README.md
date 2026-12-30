# monthly-terms-portal (30 Dec 2026)

Makes the "On sale" ticks on Admin > Workspaces take effect for customers. Needs `workspace-monthly-terms`
(its `Workspace.MonthlyTerms` row). No new migration.

- **API** (`backend/changes.diff`, on `release-20261229`; built in `C:\RegalisBuild\publish_20261230`)
  - New `GET /api/availability/monthly-terms`: the terms at least one desk / cabin of the type offers.
  - `GET /api/availability/monthly` marks a workspace `TermOffSale`, or `WalkIn` for a hot desk with no monthly price.
  - Quote, booking and staff booking refuse an off-sale term (`MONTHLY_TERM_NOT_OFFERED`).
  - The rule that always showed a "Hot Desk" as Booked is gone: a hot desk with a monthly price follows its ticks.
- **Admin** (`WorkspacesPage-WC5.js`): four ticks on every hot desk, and on Virtual Office. Virtual Office ticks switch the
  `MEM-VIRTUAL-*` Membership plans. Without a Price / month, ticking opens Edit instead.
- **Customer** (`BookWorkspacePage-MB2.js`): off-sale terms and workspaces stay on screen, greyed out.
- `index-DI5X4c9f.js` points at WC5; `sw.js` revision `monthly-terms-portal-1`. Do not use the name WC4: Cloudflare may have
  the site's HTML cached under it.

Release the API before the frontend. Test (PRODTEST only): `node tests/e2e_monthly_terms_portal.mjs` - 42 passed; smoke 36/36.
