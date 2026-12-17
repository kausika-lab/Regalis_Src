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
@media (max-width:600px){.dbr-total__value{font-size:36px}.dbr-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.dbr-tile__value{font-size:26px}}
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

  React.useEffect(() => setTyped(date), [date]);

  // The chosen day stays in the address, so a refresh or a shared link shows the same day.
  React.useEffect(() => {
    try {
      const u = new URL(window.location.href);
      if (u.searchParams.get("date") !== date) {
        u.searchParams.set("date", date);
        window.history.replaceState(window.history.state, "", u.pathname + u.search + u.hash);
      }
    } catch {
      /* ignore */
    }
  }, [date]);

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
      (d ? tiles : tilesOf({ desk: 0, deskBookings: 0, deskPasses: 0, cabin: 0, cabinBookings: 0, cabinPasses: 0, meetingRoom: 0, virtualOffice: 0, virtualOfficeBookings: 0, virtualOfficePasses: 0, other: 0 })).map((t) =>
        h(
          "div",
          { key: t.key, className: "dbr-card dbr-tile", style: { "--dbr-c": t.colour, opacity: loading && d ? 0.6 : 1 }, "data-testid": `dbr-tile-${t.key}` },
          h("span", { className: "dbr-tile__label" }, h("span", { className: "dbr-swatch", "aria-hidden": "true" }), t.label),
          d ? h("span", { className: "dbr-tile__value", "data-testid": `dbr-${t.key}` }, t.value) : h("span", { className: "dbr-skel" }),
          h("span", { className: "dbr-tile__sub" }, d ? (t.sub ? `${t.sub} · ${share(t.value, d.total)}` : share(t.value, d.total)) : " ")
        )
      )
    ),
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
          h("li", null, "The location picked in the top bar applies. The total is the sum of the tiles.")
        )
      )
    )
  );
}

export default DailyBookingReportPage;
