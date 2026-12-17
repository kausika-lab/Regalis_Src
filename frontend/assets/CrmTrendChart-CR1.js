/**
 * Admin -> CRM -> CRM Reports: "Leads over time" line chart (crm-report-charts kit, 16 Dec 2026).
 *
 * Data: GET /api/crm/reports/trend?from=&to=&sourceId=&ownerId=&step= (the page's filters).
 * Three lines, one point per day / week / month (auto from the range length, or the switch):
 *   New  = leads created in the period
 *   Won  = leads converted in the period
 *   Lost = leads closed as lost in the period
 * Colours are the app's chart tokens in fixed order (--viz-1 gold, --viz-3 green, --viz-2 blue),
 * validated for colour-blind separation in light and dark. Identity never rests on colour alone:
 * legend with names and totals, tooltip with names, and a table view.
 *
 * 17 Dec 2026 (user brief): smooth lines (monotone curves: never below 0, never past a real count),
 * dots on every point where they fit, axis titles "Number of leads" and Day / Week / Month, taller plot.
 *
 * Hover / touch: a crosshair snaps to the nearest period and one tooltip lists all three values.
 * Keyboard: focus the chart, then Left / Right / Home / End.
 *
 * Hand-maintained chunk, imported by CrmPages-CRM1.js; ship a fix under a new name (CR2, ...) or bump
 * its revision in sw.js.
 */
import { r as React, j as X, p as Button } from "./index-DI5X4c9f.js";

function el(type, props, ...kids) {
  const p = props ? { ...props } : {};
  let key;
  if (p.key !== void 0) {
    key = p.key;
    delete p.key;
  }
  const flat = kids.flat(Infinity).filter((k) => k !== null && k !== void 0 && k !== false && k !== "");
  if (flat.length === 1) p.children = flat[0];
  else if (flat.length > 1) p.children = flat;
  return flat.length > 1 ? X.jsxs(type, p, key) : X.jsx(type, p, key);
}
const F = React.Fragment;

/** Fixed order: the entity keeps its colour whatever the filters do. */
export const SERIES = [
  { key: "newLeads", name: "New", total: "totalNew", color: "var(--viz-1)" },
  { key: "won", name: "Won", total: "totalWon", color: "var(--viz-3)" },
  { key: "lost", name: "Lost", total: "totalLost", color: "var(--viz-2)" }
];
export const STEPS = [
  { value: "auto", label: "Auto" },
  { value: "day", label: "Day" },
  { value: "week", label: "Week" },
  { value: "month", label: "Month" }
];

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const parts = (iso) => {
  const [y, m, d] = String(iso).split("-").map(Number);
  return { y, m: m - 1, d, dow: new Date(Date.UTC(y, m - 1, d)).getUTCDay() };
};
const lastDayOf = (y, m) => new Date(Date.UTC(y, m + 1, 0)).getUTCDate();

/** Short label under the axis. */
export function axisLabel(p, step, showYear) {
  const s = parts(p.start);
  if (step === "month") return MON[s.m] + (showYear ? ` ${s.y}` : "");
  return `${s.d} ${MON[s.m]}` + (showYear ? ` ${s.y}` : "");
}

/** Full period name for the tooltip and the table. */
export function periodLabel(p, step) {
  const s = parts(p.start);
  const e = parts(p.end);
  if (step === "day") return `${DOW[s.dow]} ${s.d} ${MON[s.m]} ${s.y}`;
  if (step === "month") {
    const whole = s.d === 1 && e.d === lastDayOf(e.y, e.m);
    return `${MONTH[s.m]} ${s.y}` + (whole ? "" : ` (${s.d}–${e.d} only)`);
  }
  if (p.start === p.end) return `${s.d} ${MON[s.m]} ${s.y}`;
  const left = s.m === e.m && s.y === e.y ? `${s.d}` : s.y === e.y ? `${s.d} ${MON[s.m]}` : `${s.d} ${MON[s.m]} ${s.y}`;
  return `${left} – ${e.d} ${MON[e.m]} ${e.y}`;
}

/** Axis maximum and tick step: whole numbers, 1 / 2 / 5 x 10^n, at most about 5 ticks. */
export function niceTicks(max) {
  if (!(max > 0)) return { top: 4, step: 1 };
  const raw = max / 4;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = Math.max(1, [1, 2, 5, 10].map((k) => k * mag).find((s) => s >= raw));
  return { top: Math.ceil(max / step) * step, step };
}

const fmtInt = (n) => Number(n || 0).toLocaleString("en-IN");
const f1 = (v) => v.toFixed(1);

/**
 * Smooth line through the points (monotone cubic, Fritsch-Carlson): between two periods the curve stays
 * between their values, so it never dips below zero or bulges past a real count.
 */
export function smoothPath(xs, ys) {
  const n = xs.length;
  if (n < 2) return "";
  if (n === 2) return `M${f1(xs[0])},${f1(ys[0])}L${f1(xs[1])},${f1(ys[1])}`;
  const d = [];
  for (let i = 0; i < n - 1; i++) d.push((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));
  const m = new Array(n);
  m[0] = d[0];
  m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (d[i] === 0) {
      m[i] = 0;
      m[i + 1] = 0;
      continue;
    }
    const a = m[i] / d[i];
    const b = m[i + 1] / d[i];
    const q = a * a + b * b;
    if (q > 9) {
      const t = 3 / Math.sqrt(q);
      m[i] = t * a * d[i];
      m[i + 1] = t * b * d[i];
    }
  }
  let path = `M${f1(xs[0])},${f1(ys[0])}`;
  for (let i = 0; i < n - 1; i++) {
    const h = (xs[i + 1] - xs[i]) / 3;
    path += `C${f1(xs[i] + h)},${f1(ys[i] + m[i] * h)} ${f1(xs[i + 1] - h)},${f1(ys[i + 1] - m[i + 1] * h)} ${f1(xs[i + 1])},${f1(ys[i + 1])}`;
  }
  return path;
}

const STEP_TITLE = { day: "Day", week: "Week (from Monday)", month: "Month" };

function LineKey({ color }) {
  return el("svg", { width: 14, height: 4, "aria-hidden": true, style: { flex: "none" } }, el("line", { x1: 1, y1: 2, x2: 13, y2: 2, stroke: color, strokeWidth: 2, strokeLinecap: "round" }));
}

const CSS = `
.crm-trend__bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:var(--space-2);margin-bottom:var(--space-2)}
.crm-trend__legend{display:flex;flex-wrap:wrap;gap:var(--space-4);font-size:var(--font-size-sm);color:var(--text-secondary)}
.crm-trend__legend span{display:inline-flex;align-items:center;gap:6px}
.crm-trend__legend b{color:var(--text-primary);font-weight:700}
.crm-trend__steps{display:inline-flex;gap:4px;flex-wrap:wrap;align-items:center}
.crm-trend__plot{position:relative;width:100%}
.crm-trend__svg{display:block;width:100%;height:320px;overflow:visible;touch-action:pan-y}
.crm-trend__svg:focus{outline:none}
.crm-trend__svg:focus-visible{outline:2px solid var(--border-strong);outline-offset:4px;border-radius:4px}
.crm-trend__tip{position:absolute;top:4px;pointer-events:none;background:var(--surface-card);border:1px solid var(--border-strong);border-radius:var(--radius-sm,6px);box-shadow:var(--shadow-sm);padding:8px 10px;font-size:var(--font-size-xs);color:var(--text-secondary);min-width:140px;z-index:2}
.crm-trend__tip-title{font-weight:600;color:var(--text-primary);margin-bottom:4px;white-space:nowrap}
.crm-trend__tip-row{display:flex;align-items:center;gap:6px;white-space:nowrap}
.crm-trend__tip-row b{color:var(--text-primary);font-size:var(--font-size-sm);min-width:2ch;text-align:right}
.crm-trend__empty{position:absolute;inset:0 0 48px 56px;display:flex;align-items:center;justify-content:center;color:var(--text-muted);font-size:var(--font-size-sm);pointer-events:none}
`;
let cssDone = false;
function useTrendCss() {
  React.useEffect(() => {
    if (cssDone) return;
    cssDone = true;
    const s = document.createElement("style");
    s.setAttribute("data-crm-trend", "1");
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

function useWidth(ref) {
  const [w, setW] = React.useState(800);
  React.useEffect(() => {
    if (!ref.current) return;
    const measure = () => ref.current && setW(Math.max(260, Math.round(ref.current.getBoundingClientRect().width)));
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const ro = new ResizeObserver(measure);
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return w;
}

/** The chart itself (SVG + tooltip). */
export function TrendChart({ trend }) {
  const wrap = React.useRef(null);
  const W = useWidth(wrap);
  const H = 320;
  const M = { l: 56, r: 16, t: 16, b: 48 };
  const pw = Math.max(10, W - M.l - M.r);
  const ph = H - M.t - M.b;
  const pts = trend.points || [];
  const n = pts.length;
  const [hover, setHover] = React.useState(null);
  React.useEffect(() => setHover(null), [trend]);

  const max = Math.max(0, ...pts.flatMap((p) => SERIES.map((s) => p[s.key] || 0)));
  const { top, step: tick } = niceTicks(max);
  const x = (i) => M.l + (n <= 1 ? pw / 2 : (i * pw) / (n - 1));
  const y = (v) => M.t + ph - (ph * (v || 0)) / top;
  const ticks = [];
  for (let v = 0; v <= top; v += tick) ticks.push(v);

  // X labels: as many as fit about 64 px apart, always the first and the last.
  const minGap = trend.step === "month" ? 48 : 64;
  const every = n <= 1 ? 1 : Math.max(1, Math.ceil(minGap / (pw / (n - 1))));
  const labelIdx = [];
  for (let i = 0; i < n; i += every) labelIdx.push(i);
  if (n > 1 && labelIdx[labelIdx.length - 1] !== n - 1) {
    if (x(n - 1) - x(labelIdx[labelIdx.length - 1]) < minGap) labelIdx.pop();
    labelIdx.push(n - 1);
  }
  const years = new Set(pts.map((p) => p.start.slice(0, 4)));
  const multiYear = years.size > 1;

  // Markers only where they keep their own space (>= 14 px apart); the crosshair still marks the hovered point.
  // A dot on every point while they keep their own space (8 px dot + 2 px gap); otherwise the hovered one only.
  const markers = n <= 1 || pw / (n - 1) >= 10;
  const xs = pts.map((p, i) => x(i));
  const path = (key) => smoothPath(xs, pts.map((p) => y(p[key])));
  const empty = (trend.totalNew || 0) + (trend.totalWon || 0) + (trend.totalLost || 0) === 0;

  const pick = (clientX) => {
    const r = wrap.current.getBoundingClientRect();
    const px = ((clientX - r.left) / r.width) * W;
    if (n <= 1) return 0;
    return Math.min(n - 1, Math.max(0, Math.round(((px - M.l) / pw) * (n - 1))));
  };
  const onKey = (e) => {
    if (!n) return;
    const cur = hover ?? n - 1;
    const next = e.key === "ArrowLeft" ? cur - 1 : e.key === "ArrowRight" ? cur + 1 : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : null;
    if (next === null) return;
    e.preventDefault();
    setHover(Math.min(n - 1, Math.max(0, next)));
  };

  const hp = hover != null ? pts[hover] : null;
  const tipLeft = hover != null ? (x(hover) / W) * 100 : 0;
  const tipStyle = hover != null ? (tipLeft > 60 ? { right: `${100 - tipLeft + 2}%` } : { left: `calc(${tipLeft}% + 12px)` }) : null;
  const summary =
    `Leads over time, ${n} ${trend.step === "day" ? "days" : trend.step === "week" ? "weeks" : "months"}: ` +
    SERIES.map((s) => `${s.name} ${fmtInt(trend[s.total])}`).join(", ") +
    ". Use the left and right arrow keys to read each period.";

  return el(
    "div",
    { className: "crm-trend__plot", ref: wrap },
    el(
      "svg",
      {
        className: "crm-trend__svg",
        viewBox: `0 0 ${W} ${H}`,
        preserveAspectRatio: "none",
        role: "img",
        tabIndex: 0,
        "aria-label": summary,
        "data-testid": "crm-trend-chart",
        "data-plot-left": M.l,
        "data-plot-width": pw,
        onPointerMove: (e) => setHover(pick(e.clientX)),
        onPointerDown: (e) => setHover(pick(e.clientX)),
        onPointerLeave: (e) => e.pointerType === "mouse" && setHover(null),
        onKeyDown: onKey,
        onFocus: () => setHover((h) => (h == null && n ? n - 1 : h)),
        onBlur: () => setHover(null)
      },
      // grid + y axis
      ticks.map((v) =>
        el(
          "g",
          { key: "t" + v },
          el("line", { x1: M.l, x2: W - M.r, y1: y(v), y2: y(v), stroke: "var(--border-subtle)", strokeWidth: 1, shapeRendering: "crispEdges" }),
          el("text", { x: M.l - 8, y: y(v), dy: "0.32em", textAnchor: "end", fontSize: 11, fill: "var(--text-muted)" }, fmtInt(v))
        )
      ),
      // x labels
      labelIdx.map((i) =>
        el(
          "text",
          { key: "x" + i, x: x(i), y: H - 26, textAnchor: n === 1 ? "middle" : i === 0 ? "start" : i === n - 1 ? "end" : "middle", fontSize: 11, fill: "var(--text-muted)" },
          axisLabel(pts[i], trend.step, multiYear && (i === 0 || pts[i].start.slice(0, 4) !== pts[labelIdx[labelIdx.indexOf(i) - 1]]?.start.slice(0, 4)))
        )
      ),
      // axis titles
      el("text", { x: 14, y: M.t + ph / 2, textAnchor: "middle", fontSize: 11, fill: "var(--text-secondary)", transform: `rotate(-90 14 ${M.t + ph / 2})` }, "Number of leads"),
      el("text", { x: M.l + pw / 2, y: H - 4, textAnchor: "middle", fontSize: 11, fill: "var(--text-secondary)" }, STEP_TITLE[trend.step] || ""),
      // crosshair (under the lines)
      hp ? el("line", { x1: x(hover), x2: x(hover), y1: M.t, y2: M.t + ph, stroke: "var(--text-muted)", strokeWidth: 1, shapeRendering: "crispEdges" }) : null,
      // lines, then markers with a 2px surface ring
      SERIES.map((s) =>
        n > 1 ? el("path", { key: "l" + s.key, d: path(s.key), fill: "none", stroke: s.color, strokeWidth: 2, strokeLinejoin: "round", strokeLinecap: "round", "data-series": s.key }) : null
      ),
      SERIES.map((s) =>
        pts.map((p, i) =>
          markers || i === hover || n === 1
            ? el("circle", { key: `m${s.key}${i}`, cx: x(i), cy: y(p[s.key]), r: i === hover ? 5 : 4, fill: s.color, stroke: "var(--surface-card)", strokeWidth: 2 })
            : null
        )
      )
    ),
    empty ? el("div", { className: "crm-trend__empty" }, "No leads created, won or lost in this period.") : null,
    hp
      ? el(
          "div",
          { className: "crm-trend__tip", style: tipStyle, role: "status", "aria-live": "polite", "data-testid": "crm-trend-tip" },
          el("div", { className: "crm-trend__tip-title" }, periodLabel(hp, trend.step)),
          SERIES.map((s) => el("div", { key: s.key, className: "crm-trend__tip-row" }, el(LineKey, { color: s.color }), el("b", null, fmtInt(hp[s.key])), s.name))
        )
      : null
  );
}

/** The whole card body: legend with totals, step switch, chart or table, note. */
export function LeadsTrend({ trend, step, onStep, error }) {
  useTrendCss();
  const [asTable, setAsTable] = React.useState(false);
  const picked = trend?.step;
  return el(
    F,
    null,
    el(
      "div",
      { className: "crm-trend__bar" },
      el(
        "div",
        { className: "crm-trend__legend", "data-testid": "crm-trend-legend" },
        SERIES.map((s) => el("span", { key: s.key }, el(LineKey, { color: s.color }), s.name, " ", el("b", null, trend ? fmtInt(trend[s.total]) : "…")))
      ),
      el(
        "div",
        { className: "crm-trend__steps", role: "group", "aria-label": "Time step" },
        STEPS.map((o) =>
          el(
            Button,
            {
              key: o.value,
              size: "sm",
              variant: step === o.value ? "primary" : "ghost",
              "aria-pressed": step === o.value,
              onClick: () => onStep(o.value)
            },
            o.value === "auto" && step === "auto" && picked ? `Auto (${picked})` : o.label
          )
        ),
        el(Button, { size: "sm", variant: "outline", onClick: () => setAsTable((v) => !v), "aria-pressed": asTable }, asTable ? "Show chart" : "Show table")
      )
    ),
    error
      ? el("p", { role: "alert", className: "field__error", style: { margin: "var(--space-3) 0" } }, error)
      : !trend
        ? el("div", { style: { height: 320 } })
        : asTable
          ? el(
              "div",
              { className: "crm-scroll", style: { maxHeight: 320, overflowY: "auto" } },
              el(
                "table",
                { className: "crm-table", "data-testid": "crm-trend-table" },
                el("thead", null, el("tr", null, ["Period", "New", "Won", "Lost"].map((h) => el("th", { key: h }, h)))),
                el("tbody", null, trend.points.map((p) => el("tr", { key: p.start }, el("td", null, periodLabel(p, trend.step)), SERIES.map((s) => el("td", { key: s.key }, fmtInt(p[s.key]))))))
              )
            )
          : el(TrendChart, { trend })
  );
}
