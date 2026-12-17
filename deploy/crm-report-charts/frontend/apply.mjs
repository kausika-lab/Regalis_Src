// crm-report-charts kit (16 Dec 2026): Admin -> CRM -> CRM Reports gets a "Leads over time" line chart and
// Source / Owner filters that apply to the whole page (chart, four tables, Excel export).
//
//   node deploy/crm-report-charts/frontend/apply.mjs <site frontend folder>
//
// In place, idempotent, LF or CRLF; stops on a missing anchor:
//   assets/CrmTrendChart-CR1.js   copied from this kit (the chart)
//   assets/CrmPages-CRM1.js       CRM Reports page: filters, chart card, filtered calls and export
//   sw.js                         precache entry for the new chunk, revisions for both
import { readFileSync, writeFileSync, existsSync, copyFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(process.argv[2] ?? "frontend");
const HERE = dirname(fileURLToPath(import.meta.url));
const REV = "crm-report-charts-2";

function load(rel) {
  const p = join(ROOT, rel);
  if (!existsSync(p)) throw new Error(`missing ${p}`);
  const raw = readFileSync(p, "utf8");
  return { p, nl: raw.includes("\r\n") ? "\r\n" : "\n", text: raw.replace(/\r\n/g, "\n") };
}
function save(f, text) {
  writeFileSync(f.p, f.nl === "\r\n" ? text.replace(/\n/g, "\r\n") : text, "utf8");
}
function patch(rel, edits) {
  const f = load(rel);
  let t = f.text;
  let changed = 0;
  for (const [a, b, marker] of edits) {
    if (t.includes(marker)) continue;
    const n = t.split(a).length - 1;
    if (n !== 1) throw new Error(`${rel}: anchor found ${n} times: ${a.slice(0, 100)}`);
    t = t.replace(a, () => b);
    changed++;
  }
  if (changed) save(f, t);
  console.log(`OK  - ${rel}${changed ? ` (${changed} edits)` : " (already done)"}`);
}

// ---- the chart chunk ----------------------------------------------------------------------------------
const src = join(HERE, "assets", "CrmTrendChart-CR1.js");
const dst = join(ROOT, "assets", "CrmTrendChart-CR1.js");
if (resolve(src) !== resolve(dst)) copyFileSync(src, dst);
console.log("OK  - assets/CrmTrendChart-CR1.js copied");

// ---- CRM Reports page ---------------------------------------------------------------------------------
const OLD_TOP = `export function CrmReportsPage() {
  useCss();
  const toast = useToast();
  const today = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  const ago = new Date(Date.now() + 330 * 60000 - 89 * 864e5).toISOString().slice(0, 10);
  const [range, setRange] = React.useState({ from: ago, to: today });
  const [rep, setRep] = React.useState(null);
  React.useEffect(() => {
    const p = { params: range };
    Promise.all(["sources", "funnel", "response-times", "owners"].map((k) => unwrap(http.get(\`/crm/reports/\${k}\`, p))))
      .then(([sources, funnel, response, owners]) => setRep({ sources, funnel, response, owners }))
      .catch((e) => toast.error(errMsg(e, "Could not load the reports.")));
  }, [range.from, range.to]);`;

const NEW_TOP = `export function CrmReportsPage() {
  useCss();
  const toast = useToast();
  const today = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  const ago = new Date(Date.now() + 330 * 60000 - 89 * 864e5).toISOString().slice(0, 10);
  const [range, setRange] = React.useState({ from: ago, to: today });
  const [rep, setRep] = React.useState(null);
  // crm-report-charts kit (16 Dec 2026): Source / Owner filters for the whole page, "Leads over time" chart.
  const [sourceId, setSourceId] = React.useState("");
  const [ownerId, setOwnerId] = React.useState("");
  const [step, setStep] = React.useState("auto");
  const [lists, setLists] = React.useState(null);
  const [trend, setTrend] = React.useState(null);
  const [trendErr, setTrendErr] = React.useState(null);
  const params = { ...range, ...(sourceId !== "" ? { sourceId } : {}), ...(ownerId !== "" ? { ownerId } : {}) };
  React.useEffect(() => {
    unwrap(http.get("/crm/reports/filters")).then(setLists).catch(() => setLists({ sources: [], owners: [] }));
  }, []);
  React.useEffect(() => {
    let live = true;
    const p = { params };
    Promise.all(["sources", "funnel", "response-times", "owners"].map((k) => unwrap(http.get(\`/crm/reports/\${k}\`, p))))
      .then(([sources, funnel, response, owners]) => live && setRep({ sources, funnel, response, owners }))
      .catch((e) => live && toast.error(errMsg(e, "Could not load the reports.")));
    return () => {
      live = false;
    };
  }, [range.from, range.to, sourceId, ownerId]);
  React.useEffect(() => {
    let live = true;
    setTrendErr(null);
    unwrap(http.get("/crm/reports/trend", { params: { ...params, step } }))
      .then((t) => live && setTrend(t))
      .catch((e) => {
        if (!live) return;
        setTrend(null);
        setTrendErr(errMsg(e, "Could not load the chart."));
      });
    return () => {
      live = false;
    };
  }, [range.from, range.to, sourceId, ownerId, step]);
  const opts = (list, all) => [{ value: "", label: all }, ...(list || []).map((o) => ({ value: String(o.id), label: o.name }))];`;

const OLD_FILTERS = `      actions: el(Button, { variant: "outline", onClick: () => download("/crm/reports/export", range, "crm_reports.xlsx").catch(() => toast.error("Export failed.")) }, "Export to Excel")
    }),
    el(
      "div",
      { className: "crm-filters", style: { gridTemplateColumns: "repeat(2, minmax(0, 200px))" } },
      el(Input, { label: "From", type: "date", value: range.from, onChange: (e) => setRange((r) => ({ ...r, from: e.target.value })) }),
      el(Input, { label: "To", type: "date", value: range.to, onChange: (e) => setRange((r) => ({ ...r, to: e.target.value })) })
    ),`;

const NEW_FILTERS = `      actions: el(Button, { variant: "outline", onClick: () => download("/crm/reports/export", params, "crm_reports.xlsx").catch(() => toast.error("Export failed.")) }, "Export to Excel")
    }),
    el(
      "div",
      { className: "crm-filters", style: { gridTemplateColumns: "repeat(auto-fit, minmax(150px, 210px))" }, "data-testid": "crm-report-filters" },
      el(Input, { label: "From", type: "date", value: range.from, onChange: (e) => setRange((r) => ({ ...r, from: e.target.value })) }),
      el(Input, { label: "To", type: "date", value: range.to, onChange: (e) => setRange((r) => ({ ...r, to: e.target.value })) }),
      el(Select, { label: "Source", name: "sourceId", value: sourceId, options: opts(lists?.sources, "All sources"), onChange: (e) => setSourceId(e.target.value) }),
      el(Select, { label: "Owner", name: "ownerId", value: ownerId, options: opts(lists?.owners, "Everyone"), onChange: (e) => setOwnerId(e.target.value) })
    ),
    el(
      Card,
      { title: "Leads over time" },
      el(LeadsTrend, { trend, step, onStep: setStep, error: trendErr }),
      el("p", { className: "crm-note" }, "Each line counts what happened in that period: New = leads created, Won = leads converted to customers, Lost = leads closed as lost. The tables below count the leads created in the dates chosen, so a lead created earlier and won inside them is on the Won line but not in the tables.")
    ),
    el("div", { style: { height: 12 } }),`;

patch("assets/CrmPages-CRM1.js", [
  [`import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";`, `import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";\nimport { LeadsTrend } from "./CrmTrendChart-CR1.js";`, `from "./CrmTrendChart-CR1.js"`],
  [OLD_TOP, NEW_TOP, "crm-report-charts kit (16 Dec 2026): Source / Owner filters"],
  [OLD_FILTERS, NEW_FILTERS, `title: "Leads over time"`],
  [
    `"The third step matters most: leads that never got a reply had already asked. It is the cheapest number on this page to fix.")`,
    `"The third step matters most: leads that never got a reply had already asked. It is the cheapest number on this page to fix." + (ownerId !== "" ? " Website visits belong to no owner, so the Owner filter does not change the first row." : ""))`,
    "Website visits belong to no owner"
  ]
]);

// ---- sw.js --------------------------------------------------------------------------------------------
{
  const f = load("sw.js");
  let t = f.text;
  const page = /\{url:"assets\/CrmPages-CRM1\.js",revision:(null|"[^"]*")\}/;
  if (!page.test(t)) throw new Error("sw.js: no entry for assets/CrmPages-CRM1.js");
  t = t.replace(page, `{url:"assets/CrmPages-CRM1.js",revision:"${REV}"}`);
  const chart = /\{url:"assets\/CrmTrendChart-CR1\.js",revision:(null|"[^"]*")\}/;
  if (chart.test(t)) t = t.replace(chart, `{url:"assets/CrmTrendChart-CR1.js",revision:"${REV}"}`);
  else t = t.replace(`{url:"assets/CrmPages-CRM1.js",revision:"${REV}"}`, `{url:"assets/CrmPages-CRM1.js",revision:"${REV}"},{url:"assets/CrmTrendChart-CR1.js",revision:"${REV}"}`);
  if (t !== f.text) save(f, t);
  console.log(`OK  - sw.js revisions ${REV}${t === f.text ? " (already done)" : ""}`);
}
