/**
 * Admin -> Reports & Analysis -> Daily Booking Report (daily-booking-report kit, 17 Dec 2026).
 *
 *   DailyBookingReportPage  /admin/reports/daily-bookings[?date=yyyy-mm-dd]
 *
 * One IST day: the total and the Desk, Cabin, Meeting Room and Virtual bookings and passes active on it. Every number
 * comes from GET /api/reports/daily-bookings, counted live from the booking records; this file only draws.
 * The total is the sum of the tiles shown (an "Other" tile appears only when a booking has a workspace type
 * that is none of the four). Follows the location picked in the admin top bar, like the dashboard.
 *
 * Clicking a tile (?view=desk|cabin|meetingRoom|virtualOffice, optional &from=HH:mm&to=HH:mm) opens the
 * availability details below the tiles, from GET /api/reports/daily-bookings/availability: every workspace of the
 * category with its free and booked hours (the /book rules), or for Virtual Office the terms active on the day.
 *
 * Hand-maintained (this repo ships the built SPA). A later fix ships as DailyBookingReport-DB2.js with the
 * import in index-DI5X4c9f.js repointed.
 */
import { r as React, D as unwrap, E as http, m as useUiStore, p as Button } from "./index-DI5X4c9f.js";

const h = React.createElement;

const STYLE_ID = "dbr-styles";
const STYLES = `
.dbr{display:flex;flex-direction:column;gap:var(--space-5);min-width:0}
.dbr *{box-sizing:border-box}
.dbr-head{display:flex;justify-content:space-between;align-items:flex-start;gap:var(--space-4);flex-wrap:wrap}
.dbr-title{margin:0;font-family:var(--font-display);font-size:var(--font-size-2xl);color:var(--text-primary);font-weight:700}
.dbr-sub{margin:4px 0 0;color:var(--text-secondary);font-size:var(--font-size-sm);max-width:780px}
.dbr-quiet{color:var(--text-muted);font-size:var(--font-size-xs);font-style:italic}
.dbr-controls{display:flex;align-items:center;gap:var(--space-3);flex-wrap:wrap}
.dbr-day{display:inline-flex;align-items:center;gap:6px}
.dbr-step{height:34px;min-width:34px;border:1px solid var(--border-strong);border-radius:var(--radius-md);background:var(--surface-card);color:var(--text-primary);font:inherit;font-size:var(--font-size-md);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0 8px}
.dbr-step:hover{background:var(--surface-hover)}
.dbr-step:focus-visible,.dbr-input:focus-visible{outline:2px solid var(--focus-ring, var(--accent));outline-offset:2px}
.dbr-input{height:34px;border:1px solid var(--border-strong);border-radius:var(--radius-md);background:var(--surface-card);color:var(--text-primary);font:inherit;font-size:var(--font-size-sm);padding:0 6px}
.dbr-check{display:inline-flex;align-items:center;gap:6px;font-size:var(--font-size-sm);color:var(--text-primary);cursor:pointer;user-select:none}
.dbr-check input{width:16px;height:16px;accent-color:var(--text-primary)}
.dbr-card{background:var(--surface-card);background-image:var(--card-sheen);border:1px solid var(--border-subtle);border-radius:var(--radius-lg);box-shadow:var(--shadow-raised);padding:var(--space-5);min-width:0;position:relative}
.dbr-total{display:flex;align-items:center;justify-content:space-between;gap:var(--space-4);flex-wrap:wrap}
.dbr-total__label{font-size:var(--font-size-sm);color:var(--text-secondary);font-weight:600}
.dbr-total__value{font-size:44px;line-height:1.05;font-weight:700;color:var(--text-primary);font-variant-numeric:tabular-nums;margin-top:4px}
.dbr-total__date{font-size:var(--font-size-sm);color:var(--text-secondary);margin-top:4px}
.dbr-bar{display:flex;gap:2px;height:10px;width:min(420px,100%);border-radius:var(--radius-full);overflow:hidden;background:var(--surface-inset)}
.dbr-bar span{display:block;height:100%}
.dbr-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:var(--space-4)}
.dbr-tile{display:flex;flex-direction:column;gap:6px;border-top:4px solid var(--dbr-c)}
.dbr-tile__label{font-size:var(--font-size-sm);color:var(--text-secondary);font-weight:600;display:flex;align-items:center;gap:8px}
.dbr-swatch{width:10px;height:10px;border-radius:3px;background:var(--dbr-c);flex:none}
.dbr-tile__value{font-size:32px;line-height:1.1;font-weight:700;color:var(--text-primary);font-variant-numeric:tabular-nums}
.dbr-tile__sub{font-size:var(--font-size-xs);color:var(--text-muted)}
.dbr-note{margin:0;font-size:var(--font-size-sm);color:var(--text-secondary);line-height:1.5}
.dbr-note ul{margin:6px 0 0;padding-left:18px}
.dbr-note__title{margin:0 0 4px;font-size:var(--font-size-md);font-weight:700;color:var(--text-primary)}
.dbr-error{display:flex;align-items:center;gap:var(--space-3);color:var(--color-danger);font-size:var(--font-size-sm);flex-wrap:wrap}
.dbr-skel{height:34px;width:60px;border-radius:var(--radius-sm);background:var(--surface-inset)}
button.dbr-tile{font:inherit;text-align:left;color:inherit;cursor:pointer;border-left:1px solid var(--border-subtle);border-right:1px solid var(--border-subtle);border-bottom:1px solid var(--border-subtle);transition:box-shadow .15s,transform .15s}
button.dbr-tile:hover{box-shadow:var(--shadow-raised),0 0 0 1px var(--dbr-c)}
button.dbr-tile:focus-visible{outline:2px solid var(--focus-ring, var(--accent));outline-offset:2px}
.dbr-tile--on{box-shadow:var(--shadow-raised),0 0 0 2px var(--dbr-c)!important;background:color-mix(in srgb,var(--dbr-c) 7%,var(--surface-card))}
.dbr-tile__more{font-size:var(--font-size-xs);color:var(--text-secondary);font-weight:600;margin-top:2px}
.dbr-av{display:flex;flex-direction:column;gap:var(--space-4);border-top:4px solid var(--dbr-c)}
.dbr-av__head{display:flex;justify-content:space-between;align-items:flex-start;gap:var(--space-3);flex-wrap:wrap}
.dbr-av__title{margin:0;font-size:var(--font-size-lg);font-weight:700;color:var(--text-primary)}
.dbr-av__sum{margin:4px 0 0;font-size:var(--font-size-sm);color:var(--text-secondary)}
.dbr-av__win{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:var(--font-size-sm);color:var(--text-secondary)}
.dbr-av__msg{margin:0;font-size:var(--font-size-xs);color:var(--text-muted);line-height:1.5}
.dbr-legend{display:flex;gap:var(--space-4);flex-wrap:wrap;font-size:var(--font-size-xs);color:var(--text-secondary)}
.dbr-legend span{display:inline-flex;align-items:center;gap:6px}
.dbr-legend i{display:inline-block;width:14px;height:10px;border-radius:2px}
.dbr-rows{display:flex;flex-direction:column;border:1px solid var(--border-subtle);border-radius:var(--radius-md);overflow:hidden}
.dbr-row{display:grid;grid-template-columns:minmax(170px,230px) minmax(0,1fr);gap:var(--space-4);padding:var(--space-3) var(--space-4);border-top:1px solid var(--border-subtle);align-items:start}
.dbr-row:first-child{border-top:0}
.dbr-row__name{font-weight:600;color:var(--text-primary);font-size:var(--font-size-sm)}
.dbr-row__code{font-size:var(--font-size-xs);color:var(--text-muted);margin-left:6px;font-weight:400}
.dbr-row__chip{margin-top:6px}
.dbr-row__body{display:flex;flex-direction:column;gap:6px;min-width:0}
.dbr-tl{position:relative;height:18px;border-radius:var(--radius-sm);background:var(--surface-inset);overflow:hidden}
.dbr-tl span{position:absolute;top:0;bottom:0}
.dbr-tl .f{background:var(--color-success)}
.dbr-tl .b{background:var(--color-danger)}
.dbr-tl .b.hold{background:repeating-linear-gradient(135deg,var(--color-danger) 0 6px,color-mix(in srgb,var(--color-danger) 55%,transparent) 6px 12px)}
.dbr-tl .b.block{background:repeating-linear-gradient(45deg,var(--color-danger) 0 3px,color-mix(in srgb,var(--color-danger) 70%,#000) 3px 6px)}
.dbr-tl .o{background:color-mix(in srgb,var(--surface-card) 65%,transparent)}
.dbr-ticks{display:flex;justify-content:space-between;font-size:10px;color:var(--text-muted);font-variant-numeric:tabular-nums}
.dbr-free{font-size:var(--font-size-xs);color:var(--text-secondary)}
.dbr-busy{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:2px;font-size:var(--font-size-xs);color:var(--text-primary)}
.dbr-busy li{display:flex;gap:6px;flex-wrap:wrap;align-items:baseline}
.dbr-busy b{font-variant-numeric:tabular-nums;font-weight:600;color:var(--color-danger)}
.dbr-busy a{color:var(--text-link, var(--accent));text-decoration:underline}
.dbr-muted{color:var(--text-muted)}
.dbr-table{width:100%;border-collapse:collapse;font-size:var(--font-size-sm)}
.dbr-table th{text-align:left;font-size:var(--font-size-xs);color:var(--text-secondary);font-weight:600;padding:8px;border-bottom:1px solid var(--border-subtle)}
.dbr-table td{padding:8px;border-bottom:1px solid var(--border-subtle);color:var(--text-primary);vertical-align:top}
@media (max-width:600px){.dbr-total__value{font-size:36px}.dbr-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.dbr-tile__value{font-size:26px}
.dbr-row{grid-template-columns:minmax(0,1fr);gap:8px}.dbr-table thead{display:none}.dbr-table tr{display:block;border-bottom:1px solid var(--border-subtle);padding:6px 0}.dbr-table td{display:block;border:0;padding:2px 8px}}
@media print{.portal__sidebar,.portal__topbar,.dbr-controls{display:none!important}}
`;

function useStyles() {
  React.useEffect(() => {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = STYLES;
    document.head.appendChild(style);
  }, []);
}

/** Today's date in IST as yyyy-mm-dd. */
export function istToday(now = new Date()) {
  return new Date(now.getTime() + 330 * 60000).toISOString().slice(0, 10);
}

/** yyyy-mm-dd plus n days (calendar arithmetic, no time zone involved). */
export function addDays(iso, n) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

export function isIsoDay(s) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s || "")) return false;
  const [y, m, d] = s.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d && y >= 2000 && y <= 2100;
}

/** "Wednesday, 17 Dec 2026" for a yyyy-mm-dd. */
export function longDay(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { weekday: "long", day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** "4 bookings · 18 passes": what a tile is made of, so every part is visible. */
export function splitText(bookings, passes, passWord = ["pass", "passes"]) {
  return `${plural(bookings, "booking", "bookings")} \u00b7 ${plural(passes, passWord[0], passWord[1])}`;
}

/** The tiles, in a fixed order; colour follows the category, never its rank. Other only when > 0.
    Desk and Cabin include their passes / memberships, Virtual its Virtual Office terms (see the API). */
export function tilesOf(d) {
  const tiles = [
    { key: "desk", label: "Desk Bookings", value: d.desk, colour: "var(--viz-1)", sub: splitText(d.deskBookings ?? d.desk, d.deskPasses ?? 0) },
    { key: "cabin", label: "Cabin Bookings", value: d.cabin, colour: "var(--viz-2)", sub: splitText(d.cabinBookings ?? d.cabin, d.cabinPasses ?? 0, ["membership", "memberships"]) },
    { key: "meetingRoom", label: "Meeting Room Bookings", value: d.meetingRoom, colour: "var(--viz-3)", sub: plural(d.meetingRoom, "booking", "bookings") },
    { key: "virtualOffice", label: "Virtual Bookings", value: d.virtualOffice, colour: "var(--viz-4)", sub: splitText(d.virtualOfficeBookings, d.virtualOfficePasses, ["Virtual Office term", "Virtual Office terms"]) }
  ];
  if (d.other > 0) tiles.push({ key: "other", label: "Other Bookings", value: d.other, colour: "var(--text-muted)", sub: splitText(d.otherBookings ?? d.other, d.otherPasses ?? 0) + " (types outside the four above)" });
  return tiles;
}

/* ---------- Availability details (click a tile) ---------- */

export const VIEWS = ["desk", "cabin", "meetingRoom", "virtualOffice"];
const NOUN = { desk: ["desk", "desks"], cabin: ["cabin", "cabins"], meetingRoom: ["meeting room", "meeting rooms"], virtualOffice: ["Virtual Office", "Virtual Office"] };

/** "HH:mm" -> minutes after midnight ("24:00" -> 1440); null when not a time. */
export function mins(hm) {
  const m = /^(\d{2}):(\d{2})$/.exec(hm || "");
  if (!m) return null;
  const v = Number(m[1]) * 60 + Number(m[2]);
  return Number(m[2]) < 60 && v <= 1440 ? v : null;
}

/** "9 desks: 1 available, 0 partly, 8 booked" (+ not available / closed only when there are any). */
export function summaryText(category, s) {
  const n = NOUN[category] || ["resource", "resources"];
  let t = `${plural(s.total, n[0], n[1])}: ${s.available} available, ${s.partly} partly, ${s.booked} booked`;
  if (s.notAvailable > 0) t += `, ${s.notAvailable} not available`;
  if (s.closed > 0) t += `, ${s.closed} closed`;
  return t;
}

/** The chip: label and tone (green for free time, red for none). */
export function statusOf(status) {
  switch (status) {
    case "available": return { label: "Available", tone: "success" };
    case "partly": return { label: "Partly available", tone: "success" };
    case "booked": return { label: "Booked", tone: "danger" };
    case "notBookable": return { label: "Not available", tone: "danger" };
    case "closed": return { label: "Closed", tone: "neutral" };
    default: return { label: String(status || ""), tone: "neutral" };
  }
}

const rangeText = (list) => list.map((r) => `${r.from}-${r.to}`).join(", ");

/** The free-time line under a resource. */
export function freeText(r, windowed) {
  if (r.status === "available") return windowed ? `Free ${rangeText(r.freeRanges)}` : "Free all day";
  if (r.status === "partly") return `Free ${rangeText(r.freeRanges)}`;
  if (r.status === "booked") return windowed ? "No free time in the chosen hours" : "No free time in opening hours";
  return r.note || "";
}

/** Timeline pieces as % of the opening hours: free (green), busy (red) and, with a From/To window, the hours outside it. */
export function timelineOf(r, from, to) {
  const o = mins(r.opens), c = mins(r.closes);
  if (o == null || c == null || c <= o) return [];
  const pct = (a, b) => {
    const l = Math.max(a, o), rr = Math.min(b, c);
    return rr > l ? { left: ((l - o) * 100) / (c - o), width: ((rr - l) * 100) / (c - o) } : null;
  };
  const end = (s, e) => (e <= s ? 1440 : e);
  const out = [];
  for (const f of r.freeRanges || []) { const s = mins(f.from), p = pct(s, end(s, mins(f.to)));
    if (p) out.push({ cls: "f", ...p, title: `Free ${f.from}-${f.to}` }); }
  for (const b of r.busy || []) { const s = mins(b.from), p = pct(s, end(s, mins(b.to)));
    if (p) out.push({ cls: "b " + b.kind, ...p, title: `${b.from}-${b.to} ${b.who}` }); }
  const wf = mins(from), wt = mins(to);
  if (wf != null && wf > o) out.push({ cls: "o", ...pct(o, wf), title: "Outside the chosen hours" });
  if (wt != null && wt < c && wt > 0) out.push({ cls: "o", ...pct(wt, c), title: "Outside the chosen hours" });
  return out.filter((x) => x.width > 0);
}

/** IST calendar day of a UTC instant, "17 Dec". */
function istShort(utc) {
  const d = new Date(new Date(utc).getTime() + 330 * 60000);
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
}

/** "1 Dec 2026 - 31 Dec 2026" when a busy span runs over more than this day; else null. */
export function spanDays(b) {
  if (!b.startUtc || !b.endUtc) return null;
  const s = istShort(b.startUtc), e = istShort(new Date(new Date(b.endUtc).getTime() - 60000).toISOString());
  return s === e ? null : `${s} - ${e}`;
}

function readParam(name) {
  try { return new URLSearchParams(window.location.search).get(name); } catch { return null; }
}

function Chip({ status }) {
  const s = statusOf(status);
  return h("span", { className: `badge badge--${s.tone}`, "data-testid": "dbr-chip" }, s.label);
}

function ResourceRow({ r, from, to, multiLoc, sharedNote }) {
  const windowed = !!(from || to);
  const pieces = timelineOf(r, from, to);
  const mid = (() => { const o = mins(r.opens), c = mins(r.closes); if (o == null || c == null) return ""; const m = Math.round((o + c) / 2 / 30) * 30; return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`; })();
  return h(
    "div",
    { className: "dbr-row", "data-testid": "dbr-res", "data-code": r.code, "data-status": r.status },
    h(
      "div",
      null,
      h("div", { className: "dbr-row__name" }, r.name, h("span", { className: "dbr-row__code" }, r.code)),
      multiLoc ? h("div", { className: "dbr-muted", style: { fontSize: "var(--font-size-xs)" } }, r.locationName) : null,
      h("div", { className: "dbr-row__chip" }, h(Chip, { status: r.status }))
    ),
    h(
      "div",
      { className: "dbr-row__body" },
      r.status === "closed" && !r.busy.length
        ? null
        : h(
            "div",
            null,
            h("div", { className: "dbr-tl", role: "img", "aria-label": `${r.name}: ${freeText(r, windowed)}`, "data-testid": "dbr-timeline" },
              pieces.map((p, i) => h("span", { key: i, className: p.cls, style: { left: `${p.left}%`, width: `${p.width}%` }, title: p.title }))),
            h("div", { className: "dbr-ticks", "aria-hidden": "true" }, h("span", null, r.opens), h("span", null, mid), h("span", null, r.closes))
          ),
      h("div", { className: "dbr-free", "data-testid": "dbr-free" }, freeText(r, windowed)),
      r.busy.length
        ? h(
            "ul",
            { className: "dbr-busy" },
            r.busy.map((b, i) =>
              h(
                "li",
                { key: i, "data-testid": "dbr-busy", "data-kind": b.kind },
                h("b", null, b.wholeDay ? "All day" : `${b.from}-${b.to}`),
                h("span", null, b.who),
                b.kind === "hold" && b.customerName ? h("span", { className: "dbr-muted" }, `(${b.customerName})`) : null,
                b.bookingId ? h("a", { href: `/admin/bookings?booking=${b.bookingId}`, "data-testid": "dbr-busy-link" }, b.bookingNumber || "View booking") : null,
                spanDays(b) ? h("span", { className: "dbr-muted" }, spanDays(b)) : null,
                b.note ? h("span", { className: "dbr-muted" }, `- ${b.note}`) : null
              )
            )
          )
        : null,
      r.note && r.note !== sharedNote && r.status !== "closed" && r.status !== "notBookable" ? h("div", { className: "dbr-muted", style: { fontSize: "var(--font-size-xs)" } }, r.note) : null
    )
  );
}

/** A note several rows carry (the hot-desk one) is shown once under the list instead of on each row. */
export function sharedNoteOf(resources) {
  const n = {};
  for (const r of resources || []) if (r.note && r.status !== "closed" && r.status !== "notBookable") n[r.note] = (n[r.note] || 0) + 1;
  const hit = Object.entries(n).find(([, c]) => c > 1);
  return hit ? hit[0] : null;
}

/** One line when the tile count and the per-resource view do not agree, so the difference is not a surprise. */
export function differenceText(category, tileValue, a) {
  if (!a) return null;
  if (category === "virtualOffice") {
    return tileValue === a.terms.length ? null
      : "The tile leaves out internal accounts unless you include them; this list shows every Virtual Office term active on the day.";
  }
  const held = a.summary.booked + a.summary.partly + a.summary.notAvailable;
  if (tileValue === held && !a.passesWithoutResource) return null;
  return "The tile counts bookings and passes; this list marks each workspace by what stops it being booked now - blocks, payment-pending holds and internal bookings count here, and passes do not hold a particular workspace.";
}

function AvailabilityPanel({ category, date, tile, from, to, setWindow }) {
  const [a, setA] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [failed, setFailed] = React.useState(null);
  const [tick, setTick] = React.useState(0);
  const [f, setF] = React.useState(from || "");
  const [t, setT] = React.useState(to || "");
  React.useEffect(() => { setF(from || ""); setT(to || ""); }, [from, to]);

  React.useEffect(() => {
    let live = true;
    setLoading(true);
    setFailed(null);
    // Real occupancy: every active location, internal bookings included (the top-bar location and the
    // "Include internal" tick shape the counts only).
    unwrap(http.get("/reports/daily-bookings/availability", { params: { date, category, from: from || void 0, to: to || void 0 } }))
      .then((d) => live && setA(d))
      .catch((e) => live && setFailed(e?.message || "Could not load the availability."))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [category, date, from, to, tick]);

  const bad = f && t && mins(f) != null && mins(t) != null && mins(f) >= mins(t);
  const apply = () => { if (!bad) setWindow(f || null, t || null); };
  const cur = a && a.date === date && a.category === category ? a : null;
  const multiLoc = cur ? new Set(cur.resources.map((r) => r.locationId)).size > 1 : false;
  const sharedNote = cur ? sharedNoteOf(cur.resources) : null;
  const diff = cur ? differenceText(category, tile ? tile.value : 0, cur) : null;
  const title = `${tile ? tile.label.replace(/ Bookings$/, "") : ""} availability - ${longDay(date)}`;

  return h(
    "section",
    { className: "dbr-card dbr-av", style: { "--dbr-c": tile ? tile.colour : "var(--border-strong)" }, "data-testid": "dbr-panel", "data-view": category, "aria-label": title, "aria-busy": loading ? "true" : "false" },
    h(
      "div",
      { className: "dbr-av__head" },
      h(
        "div",
        null,
        h("h2", { className: "dbr-av__title" }, title),
        h("p", { className: "dbr-av__sum", "data-testid": "dbr-panel-summary" },
          cur ? (category === "virtualOffice" ? `${plural(cur.terms.length, "Virtual Office term", "Virtual Office terms")} active` + (cur.resources.length ? `; ${summaryText(category, cur.summary)}` : "") : summaryText(category, cur.summary)) : "Loading...")
      ),
      category === "virtualOffice" && !(cur && cur.resources.length)
        ? null
        : h(
            "div",
            { className: "dbr-av__win" },
            "From",
            h("input", { type: "time", step: 600, className: "dbr-input", value: f, onChange: (e) => setF(e.target.value), "aria-label": "From time", "data-testid": "dbr-from" }),
            "To",
            h("input", { type: "time", step: 600, className: "dbr-input", value: t, onChange: (e) => setT(e.target.value), "aria-label": "To time", "data-testid": "dbr-to" }),
            h(Button, { variant: "outline", size: "sm", onClick: apply, disabled: !!bad || ((f || null) === (from || null) && (t || null) === (to || null)), "data-testid": "dbr-apply" }, "Apply"),
            from || to ? h(Button, { variant: "ghost", size: "sm", onClick: () => setWindow(null, null), "data-testid": "dbr-whole-day" }, "Whole day") : null,
            bad ? h("span", { style: { color: "var(--color-danger)" }, role: "alert" }, "From must be before To.") : null
          )
    ),
    failed
      ? h("div", { className: "dbr-error", role: "alert", "data-testid": "dbr-panel-error" }, "Could not load the availability. ", failed,
          h(Button, { variant: "outline", size: "sm", onClick: () => setTick((x) => x + 1) }, "Retry"))
      : null,
    !cur
      ? (failed ? null : h("div", { className: "dbr-skel", style: { width: "100%", height: 60 } }))
      : h(
          React.Fragment,
          null,
          cur.resources.length
            ? h(
                React.Fragment,
                null,
                h("div", { className: "dbr-legend", "aria-hidden": "true" },
                  h("span", null, h("i", { style: { background: "var(--color-success)" } }), "Free"),
                  h("span", null, h("i", { style: { background: "var(--color-danger)" } }), "Booked"),
                  h("span", null, h("i", { style: { background: "repeating-linear-gradient(135deg,var(--color-danger) 0 4px,transparent 4px 8px)" } }), "Payment pending"),
                  h("span", null, h("i", { style: { background: "repeating-linear-gradient(45deg,var(--color-danger) 0 2px,#000 2px 4px)" } }), "Blocked"),
                  category === "meetingRoom" && cur.meetingRoomGapMinutes > 0 ? h("span", null, h("i", { style: { background: "var(--surface-inset)", border: "1px solid var(--border-subtle)" } }), `${cur.meetingRoomGapMinutes}-min changeover`) : null),
                h("div", { className: "dbr-rows", style: { opacity: loading ? 0.6 : 1 } },
                  cur.resources.map((r) => h(ResourceRow, { key: r.workspaceId, r, from: cur.from, to: cur.to, multiLoc, sharedNote }))),
                sharedNote ? h("p", { className: "dbr-av__msg", "data-testid": "dbr-shared-note" }, sharedNote) : null
              )
            : category !== "virtualOffice"
              ? h("p", { className: "dbr-note" }, `No active ${NOUN[category][1]}.`)
              : null,
          category === "virtualOffice"
            ? h(
                React.Fragment,
                null,
                cur.resources.length ? null : h("p", { className: "dbr-av__msg", "data-testid": "dbr-vo-note" }, "Virtual Office has no fixed number of slots, so nothing here is available or full. Each term active on this day is listed as booked."),
                cur.terms.length
                  ? h("table", { className: "dbr-table", "data-testid": "dbr-terms" },
                      h("thead", null, h("tr", null, h("th", null, "Customer"), h("th", null, "Plan"), h("th", null, "Term"), h("th", null, "Status"))),
                      h("tbody", null, cur.terms.map((x) => h("tr", { key: x.customerPassId, "data-testid": "dbr-term" },
                        h("td", null, x.customerName, x.note ? h("span", { className: "dbr-muted" }, ` (${x.note})`) : null),
                        h("td", null, x.planName, h("div", { className: "dbr-muted", style: { fontSize: "var(--font-size-xs)" } }, x.passNumber)),
                        h("td", null, `${longDay(x.validFrom).replace(/^[A-Za-z]+, /, "")} - ${longDay(x.validTo).replace(/^[A-Za-z]+, /, "")}`),
                        h("td", null, h("span", { className: "badge badge--danger" }, "Booked"), x.status !== "Active" ? h("span", { className: "dbr-muted" }, ` ${x.status}`) : null)))))
                  : h("p", { className: "dbr-note" }, "No Virtual Office terms are active on this day.")
              )
            : null,
          cur.passesWithoutResource > 0
            ? h("p", { className: "dbr-av__msg", "data-testid": "dbr-passes-note" },
                `${plural(cur.passesWithoutResource, category === "cabin" ? "membership" : "pass or membership", category === "cabin" ? "memberships" : "passes and memberships")} active on this day ${cur.passesWithoutResource === 1 ? "does" : "do"} not hold a particular ${NOUN[category][0]}, so ${cur.passesWithoutResource === 1 ? "it is" : "they are"} not shown against one.`)
            : null,
          diff ? h("p", { className: "dbr-av__msg", "data-testid": "dbr-diff" }, diff) : null
        )
  );
}

const share = (v, total) => (total > 0 ? `${Math.round((v * 100) / total)}% of the day's total` : "No bookings");

function readDateFromUrl() {
  try {
    const v = new URLSearchParams(window.location.search).get("date");
    return isIsoDay(v) ? v : null;
  } catch {
    return null;
  }
}

export function DailyBookingReportPage() {
  useStyles();
  const loc = useUiStore((s) => s.locationId);
  const [date, setDate] = React.useState(() => readDateFromUrl() ?? istToday());
  const [typed, setTyped] = React.useState(date);
  const [internal, setInternal] = React.useState(false);
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const [failed, setFailed] = React.useState(null);
  const [tick, setTick] = React.useState(0);
  const [view, setView] = React.useState(() => (VIEWS.includes(readParam("view")) ? readParam("view") : null));
  const [win, setWin] = React.useState(() => ({ from: mins(readParam("from")) != null ? readParam("from") : null, to: mins(readParam("to")) != null ? readParam("to") : null }));

  React.useEffect(() => setTyped(date), [date]);

  // The chosen day, the open category and the From / To hours stay in the address, so a refresh or a
  // shared link shows the same thing.
  React.useEffect(() => {
    try {
      const u = new URL(window.location.href);
      const want = { date, view, from: view ? win.from : null, to: view ? win.to : null };
      let changed = false;
      for (const [k, v] of Object.entries(want)) {
        if ((u.searchParams.get(k) || null) !== (v || null)) {
          if (v) u.searchParams.set(k, v); else u.searchParams.delete(k);
          changed = true;
        }
      }
      if (changed) window.history.replaceState(window.history.state, "", u.pathname + u.search + u.hash);
    } catch {
      /* ignore */
    }
  }, [date, view, win]);

  React.useEffect(() => {
    let live = true;
    setLoading(true);
    setFailed(null);
    unwrap(http.get("/reports/daily-bookings", { params: { date, locationId: loc ?? void 0, includeInternal: internal || void 0 } }))
      .then((d) => live && setData(d))
      .catch((e) => live && setFailed(e?.message || "Could not load the report."))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [date, loc, internal, tick]);

  const pick = (v) => {
    setTyped(v);
    if (isIsoDay(v)) setDate(v);
  };
  const today = istToday();
  const d = data && data.date === date ? data : null;
  const tiles = d ? tilesOf(d) : [];

  return h(
    "div",
    { className: "dbr", "data-testid": "dbr-page" },
    h(
      "div",
      { className: "dbr-head" },
      h(
        "div",
        null,
        h("h1", { className: "dbr-title" }, "Daily Booking Report"),
        h("p", { className: "dbr-sub" }, `Bookings active on ${longDay(date)} (IST)${date === today ? " - today" : ""}.`),
        h("span", { className: "dbr-quiet" }, "Counted live from the booking records.")
      ),
      h(
        "div",
        { className: "dbr-controls" },
        h(
          "div",
          { className: "dbr-day" },
          h("button", { type: "button", className: "dbr-step", onClick: () => setDate(addDays(date, -1)), "aria-label": "Previous day", title: "Previous day", "data-testid": "dbr-prev" }, "‹"),
          h("input", {
            type: "date", className: "dbr-input", value: typed, min: "2000-01-01", max: "2100-12-31",
            onChange: (e) => pick(e.target.value), "aria-label": "Date", "data-testid": "dbr-date"
          }),
          h("button", { type: "button", className: "dbr-step", onClick: () => setDate(addDays(date, 1)), "aria-label": "Next day", title: "Next day", "data-testid": "dbr-next" }, "›")
        ),
        h(Button, { variant: "outline", size: "sm", onClick: () => setDate(today), disabled: date === today, "data-testid": "dbr-today" }, "Today"),
        h(
          "label",
          { className: "dbr-check" },
          h("input", { type: "checkbox", checked: internal, onChange: (e) => setInternal(e.target.checked), "data-testid": "dbr-internal" }),
          "Include internal bookings"
        )
      )
    ),
    failed
      ? h(
          "div",
          { className: "dbr-card dbr-error", role: "alert", "data-testid": "dbr-error" },
          "Could not load the report. ",
          failed,
          h(Button, { variant: "outline", size: "sm", onClick: () => setTick((t) => t + 1) }, "Retry")
        )
      : null,
    h(
      "div",
      { className: "dbr-card dbr-total", style: { opacity: loading && d ? 0.6 : 1 }, "aria-busy": loading ? "true" : "false" },
      h(
        "div",
        null,
        h("div", { className: "dbr-total__label" }, "Total bookings"),
        d ? h("div", { className: "dbr-total__value", "data-testid": "dbr-total" }, d.total) : h("div", { className: "dbr-skel", style: { height: 46, marginTop: 4 } }),
        h("div", { className: "dbr-total__date" }, longDay(date))
      ),
      d && d.total > 0
        ? h(
            "div",
            { className: "dbr-bar", role: "img", "aria-label": tiles.map((t) => `${t.label} ${t.value}`).join(", ") },
            tiles.filter((t) => t.value > 0).map((t) => h("span", { key: t.key, style: { width: `${(t.value * 100) / d.total}%`, background: t.colour }, title: `${t.label}: ${t.value}` }))
          )
        : null
    ),
    h(
      "div",
      { className: "dbr-grid" },
      (d ? tiles : tilesOf({ desk: 0, deskBookings: 0, deskPasses: 0, cabin: 0, cabinBookings: 0, cabinPasses: 0, meetingRoom: 0, virtualOffice: 0, virtualOfficeBookings: 0, virtualOfficePasses: 0, other: 0 })).map((t) => {
        const clickable = VIEWS.includes(t.key);
        const on = view === t.key;
        return h(
          clickable ? "button" : "div",
          Object.assign(
            { key: t.key, className: `dbr-card dbr-tile${on ? " dbr-tile--on" : ""}`, style: { "--dbr-c": t.colour, opacity: loading && d ? 0.6 : 1 }, "data-testid": `dbr-tile-${t.key}` },
            clickable ? { type: "button", "aria-pressed": on ? "true" : "false", "aria-controls": "dbr-panel", onClick: () => setView(on ? null : t.key), title: on ? "Hide the details" : "Show each workspace for this day" } : {}
          ),
          h("span", { className: "dbr-tile__label" }, h("span", { className: "dbr-swatch", "aria-hidden": "true" }), t.label),
          d ? h("span", { className: "dbr-tile__value", "data-testid": `dbr-${t.key}` }, t.value) : h("span", { className: "dbr-skel" }),
          h("span", { className: "dbr-tile__sub" }, d ? (t.sub ? `${t.sub} · ${share(t.value, d.total)}` : share(t.value, d.total)) : " "),
          clickable ? h("span", { className: "dbr-tile__more" }, on ? "Hide details \u25b4" : (t.key === "virtualOffice" ? "View terms \u25be" : "View availability \u25be")) : null
        );
      })
    ),
    view
      ? h("div", { id: "dbr-panel" }, h(AvailabilityPanel, {
          category: view, date, tile: tilesOf(d || { desk: 0, cabin: 0, meetingRoom: 0, virtualOffice: 0, other: 0 }).find((t) => t.key === view),
          from: win.from, to: win.to, setWindow: (from, to) => setWin({ from, to })
        }))
      : null,
    h(
      "div",
      { className: "dbr-card" },
      h("p", { className: "dbr-note__title" }, "What is counted"),
      h(
        "div",
        { className: "dbr-note" },
        h(
          "ul",
          null,
          h("li", null, "A booking counts on every day it covers: a desk booked for a month counts on each day of that month; a meeting room booked for an hour counts on that day."),
          h("li", null, "Confirmed, checked-in, completed and no-show bookings count, paid or not yet paid. Cancelled bookings, unpaid holds and holds that expired are left out."),
          h("li", null, "Passes count on every day they are valid, when active, used, or expired after being paid in full: day passes and hot-desk / dedicated-desk memberships under Desk, cabin memberships under Cabin, Virtual Office terms under Virtual. Passes waiting for payment and cancelled ones are left out. A pass is not counted again on a day its own booking already counts."),
          h("li", null, "Blocked workspaces are not bookings. Internal bookings and passes (made for a staff account) are left out unless you include them."),
          h("li", null, "The location picked in the top bar applies. The total is the sum of the tiles."),
          h("li", null, "Click a tile to see each workspace on that day: free time in green, booked time in red. That view shows real occupancy at every location - blocks, payment-pending holds and internal bookings included - so its numbers can differ from the tile.")
        )
      )
    )
  );
}

export default DailyBookingReportPage;
