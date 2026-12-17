# CRM > CRM Reports: "Leads over time" line chart + Source / Owner filters (16 Dec 2026)

Front end applied to the repo `frontend/`. The API change is built and tested but **not installed** on the local Dev
API (:81 still runs the previous DLLs). No database change. Not on UAT or production. Not committed, not pushed.

**Needs** the CRM kit (`deploy/crm`). Built on top of `deploy/crm-visitor-email` (same compile tree; the two kits touch
different code, but `CrmPages-CRM1.js` carries both).

## 16 Dec 2026, second brief: chart look

Asked: a multi-line chart "similar to the attached reference image" (the image did not come through), with New / Won
/ Lost lines, a Day / Week / Month timeline on X, number of leads on Y, a legend, exact counts on hover, live filters,
"smooth connecting lines, data points and a legend". Most of this was already there; changed:

- **Smooth lines**: monotone cubic curves (Fritsch-Carlson). Between two periods the curve stays between their values,
  so it never dips below 0 or bulges past a real count (checked on the control points and in the browser test).
- **Data points**: a dot on every period for every line whenever they keep their own space (>= 10 px apart; 8 px dot);
  beyond that, the hovered period still gets its dots.
- **Axis titles**: "Number of leads" (Y) and "Day" / "Week (from Monday)" / "Month" (X).
- Taller plot (320 px).
- `sw.js` revision `crm-report-charts-2`. UI test now **29 / 29** (adds: curves, 90 dots for 30 days, axis titles, no
  dip below zero).

## What was asked

"In the Admin Portal > CRM > CRM Reports section, add Line Charts to the reports page to provide a visual
representation of CRM data and track trends over time. The charts should dynamically update based on the selected
date range and report filters."

User decisions (16 Dec, pop-up):
- **Filters:** add **Source** and **Owner** next to From / To. They filter the whole page: the chart, the four
  existing tables and the Excel export, so everything on the page agrees.
- **Charts:** one chart, **Leads: new / won / lost**.
- **Time step:** **automatic, with a Day / Week / Month switch.**

## What the admin sees

- Filter row: From, To, **Source** (All sources + every source), **Owner** (Everyone + every person who holds a lead,
  + Unassigned). It wraps on a phone.
- A new card **Leads over time** above the four tables:
  - legend with a line key, the name and the period total of each line: **New** (gold), **Won** (green), **Lost** (blue);
  - switch **Auto / Day / Week / Month** (Auto shows what it picked, e.g. "Auto (week)"); **Show table** / **Show chart**;
  - the chart: one point per period, 2px lines, dots where there is room, light gridlines, whole-number axis;
  - hover or touch: a vertical line snaps to the nearest period and one tooltip lists New / Won / Lost for it
    ("Tue 3 Nov 2026", "2 – 8 Nov 2026", "November 2026", a partial month says "(1–16 only)");
  - keyboard: tab to the chart, then Left / Right / Home / End read the periods;
  - an empty period range says "No leads created, won or lost in this period.";
  - a note: each line counts what happened in that period; the tables count the leads created in the dates chosen.
- Changing From, To, Source, Owner or the step reloads the chart (and the tables for the filters) at once.
- The funnel card adds one sentence when an Owner is chosen: website visits belong to no owner, so that row does not change.
- **Export to Excel** now sends the Source / Owner filters too.

## How the numbers are counted

| Line | Counted on | Rule |
|---|---|---|
| New | the day the lead was created (IST) | every lead matching the filters |
| Won | the day it was converted to a customer (`ConvertedUtc`) | the "Won" of the Sources table |
| Lost | the day it was closed with a lost reason (`ClosedUtc` + `LostReasonId`) | the "Lost" of the Owner table |

The lines count **events in the range**. The tables count the **leads created in the range** (as before). So a lead
created in October and won on 5 November is on the November Won line, but not in the November tables. The note on the
card says so.

- Step **Auto**: day up to 31 days, week up to 186 days, month beyond. Weeks start on **Monday**; the first and last
  period are clipped to the range (a range starting on a Sunday has a one-day first "week").
- At most **400 points**: "by day" over more than about a year is refused with "pick Week or Month for a range this
  long", shown inside the card.
- Filters: Source = the lead's source. Owner = the lead's current owner; "Unassigned" = no owner.
- **The four tables now follow Source / Owner too.** In the funnel, "Website visits" follows Source (visitors whose
  first source is that one; "Direct" also counts visitors with no source) and ignores Owner. Without filters every
  report is exactly as before.

## Chart design

- Colours: the app's own chart tokens in their fixed order, `--viz-1` gold (New), `--viz-3` green (Won),
  `--viz-2` blue (Lost), with the dark-theme values the app already defines. Checked with the data-viz palette
  validator (lightness, chroma, colour-blind separation on every pair, not just neighbours, because lines cross;
  normal-vision separation; contrast) in light (surface `#fffdf8`) and dark (`#17171d`): all pass, except that
  light-mode green is 2.77:1 against the card, below 3:1. That is covered by the legend with names, the tooltip and
  the table view. Red and green were avoided as a pair (gold vs red failed the colour-blind check).
- Text never uses the line colours; one axis; no chart library (hand-written SVG, as the Bookings chart).

## API

| Call | Change |
|---|---|
| `GET /api/crm/reports/trend?from&to&sourceId&ownerId&step` | **New**, `CRM.REPORTS.VIEW`. `step` = day / week / month / empty (auto). 200 `{ from, to, step, points: [{ start, end, newLeads, won, lost }], totalNew, totalWon, totalLost }`. 400 for an unknown step, start after end, or more than 400 points. |
| `GET /api/crm/reports/filters` | **New**, `CRM.REPORTS.VIEW`. `{ sources: [{id, name}], owners: [{id, name}] }` (owners: everyone holding a lead, "(removed)" for deleted users, then `{0, "Unassigned"}`). |
| `GET /api/crm/reports/sources`, `funnel`, `response-times`, `owners`, `export` | Accept `sourceId` and `ownerId` (0 = unassigned). Without them: unchanged. |

## Files

- Backend new (`backend/src`):
  - `Regalis.Application/Crm/ReportCharts/CrmReportChartsContracts.cs` (`CrmTrendRequest`, DTOs, `ICrmReportChartsService`)
  - `Regalis.Infrastructure/Services/Crm/ReportCharts/CrmReportChartsService.cs` (trend, filter lists, and the shared
    `ApplyFilters` / `Range` / step helpers)
  - `Regalis.API/Controllers/CrmReportChartsController.cs` (`api/crm/reports/trend`, `api/crm/reports/filters`)
- Backend existing, `backend/existing-files.diff` (apply by hand; made against the decompiled build):
  - `CrmReportRequest`: `SourceId`, `OwnerId`
  - `CrmService` (in `CrmService.Insights.cs`): `LeadsCreatedAsync` takes the request and applies the filters (its four
    callers pass `request`); funnel website visits follow Source
  - `DependencyInjection.cs`: one registration
  - API DLLs that change: `Regalis.API`, `Regalis.Application`, `Regalis.Infrastructure`.
- Front end `frontend/apply.mjs` (idempotent, LF / CRLF, stops on a missing anchor; already run on the repo `frontend/`):
  - copies **`assets/CrmTrendChart-CR1.js`** (new chunk: the chart, legend, switch, table view)
  - patches `assets/CrmPages-CRM1.js` (CRM Reports page only: import, state + loading, filter row, chart card,
    export params, funnel sentence)
  - `sw.js`: precache entry for the new chunk, revision `crm-report-charts-1` for both
- Tests: `tests/e2e_crm_report_charts.py`, `tests/ui_crm_report_charts.py`, `tests/qa_accounts.py`.

## Tests (local Dev, 16 Dec 2026)

Against a copy of the Dev API with this build on :82 and the repo front end on :8082. The tests give five leads to a
temporary admin, with fixed November 2026 dates (L1 new 3 Nov; L2 new 4 Nov, won 20 Nov; L3 new 10 Nov, lost 12 Nov; L4 new
28 Oct, won 5 Nov; L5 Email, new 25 Nov), and filter on that owner so every number is exact.

| Script | Result |
|---|---|
| `tests/e2e_crm_report_charts.py` | **26 / 26**: 401 / 403 (SALES) on trend and filters; auto day / week / month by range length; totals 4 / 2 / 1; each event on its day; Monday weeks clipped at both ends; one month point; Source filter (Phone 3/2/1, Email 1/0/0); Unassigned; refusals (3 years by day, unknown step, start after end); the Sources, Owners, Response and Funnel reports follow the filters; export with filters has only Email; filter lists |
| `tests/ui_crm_report_charts.py` (headless Chrome, 1366 / 390 px, light + dark) | **25 / 25**: filter row; chart card above the tables; Auto (week) by default, Auto (day) for November; legend 4 / 2 / 1; three 2px lines; hover tooltips (3 Nov, 20 Nov), tooltip leaves with the pointer; keyboard (focus = last day, Home, Right); Week = 6 points; table view rows; Month = November 2026 4 / 2 / 1; Source = Email changes chart and both tables; Owner sentence in the funnel note; 390 px no page-wide scroll; dark tokens; empty-range message; no script errors |
| Regression, same build | `deploy/crm/tests/e2e_crm.py` **101 / 101**; `deploy/crm-visitor-email/tests/e2e_crm_visitor_email.py` **18 / 18** |

Corrected while testing (the tests, not the code): the lead-create reply nests the id under `row`; the week
expectation assumed 3 Nov 2026 was a Monday (it is a Tuesday). After looking at the screenshots, dots are now drawn
only when points are at least 14 px apart (30 daily dots crowded together at 390 px).

Test data: temporary sign-ins `qa-crc-*-<run>@example.test` (soft-deleted at the end) and leads `QA CRC … <run>`
(deleted at the end, with their activities). Nothing is left.

```
set REGALIS_API_BASE=http://127.0.0.1:81& set REGALIS_WEB_BASE=http://localhost:8080& set PYLIB=<websocket-client>& set SHOTS_DIR=<folder outside the repo>
python -I deploy\crm-report-charts\tests\e2e_crm_report_charts.py
python -I deploy\crm-report-charts\tests\ui_crm_report_charts.py
```

## Local Dev install

- Done: `node deploy\crm-report-charts\frontend\apply.mjs frontend`.
- Not done: copying `Regalis.API/Application/Infrastructure` DLLs (and `Regalis.Domain` from the visitor-email kit)
  into `D:\Regalis\local-dev\api` and restarting the :81 API. Until then the page on :8080 shows the filters but the
  chart card shows "Could not load the chart." (the old API has no trend endpoint) and the Source / Owner lists are
  empty.

## Server deploy order (when asked; not done)

1. API (`Regalis-live\backend`): add the three new files, apply `backend/existing-files.diff`, build, publish, copy the
   `Regalis.*` DLLs. No database step.
2. Front end: `node deploy\crm-report-charts\frontend\apply.mjs <site frontend folder>` (or copy
   `assets/CrmTrendChart-CR1.js`, `assets/CrmPages-CRM1.js`, `sw.js` from the repo). Deploy the API first: the new page
   calls the trend endpoint.
3. Check: CRM > CRM Reports shows the chart; pick a Source and an Owner, the chart and the tables change.

## Rollback

Previous API DLLs, then the previous `CrmPages-CRM1.js` and `sw.js`; delete `assets/CrmTrendChart-CR1.js`.
