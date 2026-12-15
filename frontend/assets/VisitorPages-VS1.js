/**
 * Visitor Management (14 Dec 2026, kit deploy/visitors) - staff and member screens.
 *
 * Admin / staff (VISITOR.VIEW; actions need VISITOR.EDIT, export VISITOR.EXPORT, settings VISITOR.SETTINGS,
 * do-not-admit list VISITOR.BLOCKLIST):
 *   /admin/visitors            Today at reception: waiting, inside, expected, short attendee lists
 *   /admin/visitors/new        door 1 - the desk types a visitor in
 *   /admin/visitors/:id        one visit: details, timeline, host messages, previous visits
 *   /admin/visitors/log        the visitor log with filters and the Excel export
 *   /admin/visitors/settings   switches and the do-not-admit list
 *   /admin/visitors/kiosk      the reception screen: rotating QR code and the 4-digit code (door 2)
 * Customer portal (signed-in members):
 *   /visitors                  my visitors: here now, expected, history
 *   /visitors/invite           door 4 - invite guests (cabin, desk or a visit to the member)
 *   /bookings/:id/attendees    door 3 - who is coming to a meeting room booking
 *   VisitorAttendeePrompt      mounted once for customers: asks for names after a meeting room booking
 *   VisitorAttendeeLink        the "Who is coming" row on the booking details page
 *
 * Data: /api/admin/visitors/* and /api/portal/visitors/*, /api/portal/bookings/{id}/attendees.
 * Hand-maintained chunk: index-DI5X4c9f.js and BookingDetailPage-BD1.js import it by name; bump its
 * revision in sw.js when it changes. Times come from the API in UTC and are shown in IST.
 */
import {
  a as useToast,
  R as usePermission,
  r as React,
  A as ApiError,
  j as X,
  p as Button,
  I as Input,
  F as Select,
  D as unwrap,
  E as http,
  u as useNavigate,
  Y as useParams,
  G as Spinner,
  g as Link
} from "./index-DI5X4c9f.js";
import { B as Badge } from "./Badge-BU5iAxex.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";
import { P as PageHeader } from "./PageHeader-Y96MMVry.js";
import { C as Checkbox } from "./Checkbox-CO1-Cn20.js";
import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";

/* ---------------------------------------------------------------------------------------- */
/* helpers                                                                                    */
/* ---------------------------------------------------------------------------------------- */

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

const CSS = `
.vs-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:var(--space-3);margin-bottom:var(--space-4)}
.vs-card{background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:var(--space-3) var(--space-4);box-shadow:var(--shadow-sm);min-width:0}
.vs-card__label{font-size:var(--font-size-sm);color:var(--text-secondary)}
.vs-card__value{font-size:1.8rem;font-weight:800;margin:2px 0;font-family:var(--font-display);line-height:1.2}
.vs-card__sub{font-size:var(--font-size-xs);color:var(--text-muted)}
.vs-card--amber .vs-card__value{color:var(--color-warning)}
.vs-card--green .vs-card__value{color:var(--color-success)}
.vs-panel{background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:var(--radius-lg);padding:var(--space-4);box-shadow:var(--shadow-sm);min-width:0;margin-bottom:var(--space-4)}
.vs-panel h3{margin:0 0 var(--space-3);font-size:1.05rem;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.vs-panel h3 .vs-count{font-size:var(--font-size-xs);color:var(--text-muted);font-weight:600}
.vs-grid2{display:grid;grid-template-columns:1fr 1fr;gap:var(--space-4)}
.vs-group{border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:8px 12px;margin:8px 0}
.vs-group__head{display:flex;flex-direction:column;gap:2px;padding-bottom:6px;border-bottom:1px dashed var(--border-subtle)}
.vs-group__head b{margin-right:6px}
@media (max-width:900px){.vs-grid2{grid-template-columns:1fr}}
.vs-row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--border-subtle);flex-wrap:wrap}
.vs-row:last-child{border-bottom:0}
.vs-row__main{min-width:0;flex:1 1 220px}
.vs-row__name{font-weight:700;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.vs-row__name a{color:inherit}
.vs-row__sub{font-size:var(--font-size-sm);color:var(--text-secondary);margin-top:2px}
.vs-row__acts{display:flex;gap:6px;flex-wrap:wrap}
.vs-mono{font-family:var(--font-mono,monospace);font-size:.9em}
.vs-amber{color:var(--color-warning);font-weight:700}
.vs-muted{color:var(--text-muted);font-size:var(--font-size-sm)}
.vs-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:var(--space-3);margin-bottom:var(--space-3);align-items:end}
.vs-table{width:100%;border-collapse:collapse;font-size:var(--font-size-sm)}
.vs-table th{text-align:left;color:var(--text-secondary);font-weight:600;padding:8px;border-bottom:1px solid var(--border-subtle);white-space:nowrap}
.vs-table td{padding:8px;border-bottom:1px solid var(--border-subtle);vertical-align:top}
.vs-table tr[data-click]{cursor:pointer}
.vs-table tr[data-click]:hover td{background:var(--surface-inset)}
.vs-scroll{overflow-x:auto}
.vs-dl{display:grid;grid-template-columns:minmax(110px,auto) 1fr;gap:8px 16px;margin:0}
.vs-dl dt{color:var(--text-secondary);font-size:var(--font-size-sm)}
.vs-dl dd{margin:0;font-weight:600;min-width:0;overflow-wrap:anywhere}
.vs-tl{list-style:none;margin:0;padding:0}
.vs-tl li{padding:8px 0 8px 18px;border-left:2px solid var(--border-subtle);position:relative}
.vs-tl li:before{content:"";position:absolute;left:-6px;top:13px;width:10px;height:10px;border-radius:50%;background:var(--accent)}
.vs-tl__when{font-size:var(--font-size-xs);color:var(--text-muted)}
.vs-form{display:grid;grid-template-columns:1fr 1fr;gap:var(--space-3)}
@media (max-width:640px){.vs-form{grid-template-columns:1fr}}
.vs-form .vs-span{grid-column:1/-1}
.vs-alert{border-radius:var(--radius-md);padding:12px 14px;margin-bottom:var(--space-3);line-height:1.45}
.vs-alert--danger{background:rgb(220 38 38 / 10%);border:1px solid rgb(220 38 38 / 40%)}
.vs-alert--warn{background:rgb(217 119 6 / 10%);border:1px solid rgb(217 119 6 / 40%)}
.vs-alert--ok{background:rgb(22 163 74 / 10%);border:1px solid rgb(22 163 74 / 40%)}
.vs-alert--info{background:var(--surface-inset);border:1px solid var(--border-subtle)}
.vs-hosts{list-style:none;margin:6px 0 0;padding:0;border:1px solid var(--border-subtle);border-radius:var(--radius-md);max-height:260px;overflow:auto}
.vs-hosts button{all:unset;display:block;width:100%;box-sizing:border-box;padding:9px 12px;cursor:pointer;border-bottom:1px solid var(--border-subtle)}
.vs-hosts button:hover,.vs-hosts button:focus{background:var(--surface-inset)}
.vs-chips{display:flex;gap:6px;flex-wrap:wrap}
.vs-chip{all:unset;cursor:pointer;padding:7px 12px;border:1px solid var(--border-strong);border-radius:999px;font-size:var(--font-size-sm);font-weight:600}
.vs-chip[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:var(--text-on-gold)}
.vs-textarea{font:inherit;width:100%;box-sizing:border-box;min-height:72px;padding:10px 12px;border:1px solid var(--border-strong);border-radius:var(--radius-md);background:var(--surface-card);color:var(--text-primary)}
.vs-kiosk{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;padding:28px 16px;background:var(--surface-card);border-radius:var(--radius-lg);border:1px solid var(--border-subtle);text-align:center;min-height:70vh}
.vs-kiosk:fullscreen{min-height:100vh;border-radius:0}
.vs-kiosk h2{font-family:var(--font-display);font-size:clamp(1.6rem,4vw,2.6rem);margin:0}
.vs-kiosk__qr svg{width:min(60vh,78vw);height:min(60vh,78vw);max-width:420px;max-height:420px}
.vs-kiosk__code{font-family:var(--font-mono,monospace);font-size:clamp(2.4rem,7vw,4rem);font-weight:800;letter-spacing:.3em}
.vs-guest{border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:var(--space-3);margin-bottom:var(--space-3)}
.vs-guest__head{display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-weight:700}
.vs-settings-group{margin-bottom:var(--space-4)}
.vs-settings-group h4{margin:0 0 8px;font-size:.95rem}
.vs-set{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 0;border-bottom:1px solid var(--border-subtle);flex-wrap:wrap}
.vs-set__label{flex:1 1 260px;min-width:0}
.vs-set__label small{display:block;color:var(--text-muted);font-size:var(--font-size-xs)}
.vs-set__ctl{flex:0 0 200px;max-width:100%}
.vs-pager{display:flex;gap:6px;align-items:center;justify-content:flex-end;margin-top:var(--space-3)}
@media (max-width:640px){.vs-hide-sm{display:none}.vs-panel{padding:var(--space-3)}}
`;
function useCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-visitors-css")) return;
    const s = document.createElement("style");
    s.id = "rg-visitors-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

const IST = "Asia/Kolkata";
const fmtDT = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(u)) : "—");
const fmtD = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", year: "numeric" }).format(new Date(u)) : "—");
const fmtDay = (d) => (d ? new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" }).format(new Date(d)) : "—");
const fmtT = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, hour: "numeric", minute: "2-digit" }).format(new Date(u)) : "");
const mins = (fromIso) => Math.max(0, Math.round((Date.now() - new Date(fromIso).getTime()) / 60000));
const dur = (m) => (m == null ? "—" : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`);
const errMsg = (e, fallback) => (e instanceof ApiError && e.message ? e.message : fallback);
const fieldErrs = (e) => {
  const m = {};
  const list = e instanceof ApiError && e.response && Array.isArray(e.response.errors) ? e.response.errors : [];
  list.forEach((x) => x && x.field && (m[x.field.charAt(0).toLowerCase() + x.field.slice(1)] = x.message));
  return m;
};
const istToday = () => new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
const istDate = (offsetDays) => new Date(Date.now() + 330 * 60000 + offsetDays * 864e5).toISOString().slice(0, 10);
const fromIst = (date, time) => (date && time ? new Date(`${date}T${time}:00+05:30`).toISOString() : null);
const istHm = (u) => (u ? new Date(new Date(u).getTime() + 330 * 60000).toISOString().slice(11, 16) : "");
const istYmd = (u) => (u ? new Date(new Date(u).getTime() + 330 * 60000).toISOString().slice(0, 10) : "");
const digitsOnly = (s) => (s || "").replace(/\D/g, "").replace(/^(91|0)(?=\d{10}$)/, "");

const PURPOSES = [
  [1, "Meeting"],
  [2, "Interview"],
  [3, "Delivery"],
  [4, "Vendor"],
  [5, "Maintenance"],
  [6, "Personal"],
  [7, "Other"]
];
const STATE_TONE = { 1: "info", 2: "warning", 3: "success", 4: "neutral", 5: "danger", 6: "neutral", 7: "neutral", 8: "danger" };
const StateBadge = ({ row }) => el(Badge, { tone: STATE_TONE[row.state] || "neutral" }, row.stateLabel);

async function download(path, params, name) {
  const r = await http.get(path, { params, responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function openWhatsApp(url) {
  const w = window.open(url, "_blank", "noopener");
  if (!w) window.location.href = url;
}

function Card({ label, value, sub, tone, testId }) {
  return el(
    "div",
    { className: "vs-card" + (tone ? " vs-card--" + tone : ""), "data-testid": testId },
    el("div", { className: "vs-card__label" }, label),
    el("div", { className: "vs-card__value" }, value),
    sub ? el("div", { className: "vs-card__sub" }, sub) : null
  );
}

function Textarea({ label, value, onChange, maxLength, placeholder }) {
  const id = React.useId();
  return el(
    "div",
    { className: "field" },
    el("label", { className: "field__label", htmlFor: id }, label),
    el("textarea", { id, className: "vs-textarea", value, onChange, maxLength, placeholder })
  );
}

function Confirm({ title, children, okLabel, danger, onOk, onClose, needReason, reasonLabel }) {
  const [busy, setBusy] = React.useState(false);
  const [reason, setReason] = React.useState("");
  return el(
    Modal,
    {
      open: true,
      title,
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", disabled: busy, onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: danger ? "danger" : "primary",
            loading: busy,
            disabled: needReason && !reason.trim(),
            onClick: async () => {
              setBusy(true);
              try {
                await onOk(reason.trim());
              } finally {
                setBusy(false);
              }
            }
          },
          okLabel
        )
      )
    },
    children,
    needReason ? el(Input, { label: reasonLabel || "Reason", value: reason, maxLength: 300, onChange: (e) => setReason(e.target.value), "data-testid": "vs-reason" }) : null
  );
}

function QrSvg({ text, label }) {
  const [path, setPath] = React.useState(null);
  React.useEffect(() => {
    let live = true;
    if (!text) return;
    import("./AssetQr-AS1.js")
      .then((m) => live && setPath(m.qrPath(text, "M", 2)))
      .catch(() => live && setPath(null));
    return () => {
      live = false;
    };
  }, [text]);
  if (!path) return el("div", { style: { width: 300, height: 300 } });
  return el(
    "svg",
    { viewBox: `0 0 ${path.viewBox} ${path.viewBox}`, role: "img", "aria-label": label || "QR code", shapeRendering: "crispEdges" },
    el("rect", { width: path.viewBox, height: path.viewBox, fill: "#fff" }),
    el("path", { d: path.d, fill: "#241F19" })
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: Today at reception                                                                   */
/* ---------------------------------------------------------------------------------------- */

function useLive(load) {
  // Long poll: the API answers /stream when something changed or after 25 s, then the page reloads.
  const ref = React.useRef(load);
  ref.current = load;
  React.useEffect(() => {
    let live = true;
    let version = 0;
    (async () => {
      while (live) {
        try {
          const r = await unwrap(http.get("/admin/visitors/stream", { params: { since: version }, timeout: 40000 }));
          if (!live) break;
          if (r.changed && version !== 0) await ref.current(true);
          version = r.version;
        } catch {
          await new Promise((res) => setTimeout(res, 10000));
        }
      }
    })();
    return () => {
      live = false;
    };
  }, []);
}

export function VisitorTodayPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const canEdit = usePermission("VISITOR.EDIT");
  const canSettings = usePermission("VISITOR.SETTINGS");
  const [data, setData] = React.useState(null);
  const [busy, setBusy] = React.useState("");
  const [dialog, setDialog] = React.useState(null);
  const [, tick] = React.useState(0);

  const load = React.useCallback(async (quiet) => {
    try {
      setData(await unwrap(http.get("/admin/visitors/today")));
    } catch (e) {
      if (!quiet) toast.error(errMsg(e, "Could not load today's visitors."));
    }
  }, []);
  React.useEffect(() => {
    load();
    const t = setInterval(() => tick((n) => n + 1), 60000);
    return () => clearInterval(t);
  }, [load]);
  useLive(load);

  const act = async (row, path, done, body) => {
    setBusy(row.id + path);
    try {
      const r = await http.post(`/admin/visitors/${row.id}/${path}`, body || {});
      toast.success((r.data && r.data.message) || done);
      await load(true);
      return true;
    } catch (e) {
      toast.error(errMsg(e, "That did not work."));
      return false;
    } finally {
      setBusy("");
    }
  };

  if (!data) return el(Spinner, { center: true });
  const f = data.figures;
  const amber = data.amberHours * 60;
  const who = (r) => [r.company, r.hostName ? "for " + r.hostName : null, r.hostWhere].filter(Boolean).join(" · ");

  const groups = {};
  (data.bookings || []).forEach((g) => (groups[g.bookingId] = g));
  const row = (r, kind, g) =>
    g
      ? el(
          "div",
          { className: "vs-row", key: r.id, "data-testid": `vs-${kind}-row`, "data-code": r.code, "data-booking": g.bookingId },
          el(
            "div",
            { className: "vs-row__main" },
            el("div", { className: "vs-row__name" }, el(Link, { to: `/admin/visitors/${r.id}` }, r.name), el("span", { className: "vs-mono vs-muted" }, r.code)),
            el(
              "div",
              { className: "vs-row__sub" },
              [r.mobile, r.company].filter(Boolean).join(" · ") || r.purposeLabel,
              r.expectedUtc ? ` · expected ${fmtT(r.expectedUtc)}` : null,
              el("span", { "data-testid": "vs-registered-by" }, ` · Registered by ${r.viaLabel}${g.namedNote ? " (" + g.namedNote + ")" : ""}`)
            )
          ),
          canEdit
            ? el("div", { className: "vs-row__acts" }, el(Button, { size: "sm", variant: "primary", loading: busy === r.id + "checkin", onClick: () => act(r, "checkin", "Checked in."), "data-testid": "vs-checkin" }, "Check in"))
            : null
        )
      : el(
      "div",
      { className: "vs-row", key: r.id, "data-testid": `vs-${kind}-row`, "data-code": r.code },
      el(
        "div",
        { className: "vs-row__main" },
        el("div", { className: "vs-row__name" }, el(Link, { to: `/admin/visitors/${r.id}` }, r.name), el("span", { className: "vs-mono vs-muted" }, r.code), r.via === 2 ? el(Badge, { tone: "info" }, "Scanned the QR") : null),
        el(
          "div",
          { className: "vs-row__sub" },
          who(r) || r.purposeLabel,
          kind === "inside" && r.arrivedUtc
            ? el("span", { className: mins(r.arrivedUtc) >= amber ? "vs-amber" : "" }, ` · in since ${fmtT(r.arrivedUtc)} (${dur(mins(r.arrivedUtc))})`)
            : null,
          kind === "expected" && r.expectedUtc ? ` · expected ${fmtT(r.expectedUtc)}${r.expectedUntilUtc ? "–" + fmtT(r.expectedUntilUtc) : ""}` : null,
          kind === "waiting" ? ` · waiting since ${fmtT(r.createdUtc)}` : null,
          r.roomName ? ` · ${r.roomName}` : null,
          r.deskNote ? el("div", null, "Note: " + r.deskNote) : null
        )
      ),
      canEdit
        ? el(
            "div",
            { className: "vs-row__acts" },
            kind === "inside"
              ? el(Button, { size: "sm", variant: "outline", loading: busy === r.id + "checkout", onClick: () => act(r, "checkout", "Checked out."), "data-testid": "vs-checkout" }, "Check out")
              : el(Button, { size: "sm", variant: "primary", loading: busy === r.id + "checkin", onClick: () => act(r, "checkin", "Checked in."), "data-testid": "vs-checkin" }, "Check in"),
            kind === "waiting" && data.canReject
              ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "reject", row: r }) }, "Turn away")
              : null
          )
        : null
    );

  /* Who is coming: the guests of one meeting room booking are grouped, in time order with everybody else. */
  const expectedItems = () => {
    const done = new Set();
    const out = [];
    data.expected.forEach((r) => {
      const g = r.bookingId ? groups[r.bookingId] : null;
      if (!g) return void out.push(row(r, "expected"));
      if (done.has(g.bookingId)) return;
      done.add(g.bookingId);
      out.push(
        el(
          "div",
          { className: "vs-group", key: "g" + g.bookingId, "data-testid": "vs-group", "data-booking": g.bookingId },
          el(
            "div",
            { className: "vs-group__head" },
            el(
              "div",
              null,
              el("b", { "data-testid": "vs-group-room" }, `Meeting room — ${g.roomName}`),
              g.unpaid ? el(Badge, { tone: "danger", "data-testid": "vs-group-unpaid" }, "Unpaid") : null,
              g.namedNote ? el(Badge, { tone: "warning" }, g.namedNote) : null
            ),
            el("div", { className: "vs-row__sub", "data-testid": "vs-group-sub" }, [`Booked by ${g.bookedBy}`, `${fmtT(g.startUtc)}–${fmtT(g.endUtc)}`, g.bookingNumber, g.membersNote].filter(Boolean).join(" · ")),
            g.unpaid ? el("div", { className: "vs-row__sub" }, "Pay later: take the payment before checking them in.") : null
          ),
          data.expected.filter((x) => x.bookingId === g.bookingId).map((x) => row(x, "expected", g))
        )
      );
    });
    return out;
  };
  const list = (title, rows, kind, empty) =>
    el(
      "div",
      { className: "vs-panel", "data-testid": `vs-list-${kind}` },
      el("h3", null, title, el("span", { className: "vs-count" }, String(rows.length))),
      rows.length ? (kind === "expected" ? expectedItems() : rows.map((r) => row(r, kind))) : el("div", { className: "vs-muted" }, empty)
    );

  return el(
    F,
    null,
    el(PageHeader, {
      title: "Visitors",
      description: "Who is waiting, who is inside and who is expected today. The list updates by itself.",
      actions: el(
        F,
        null,
        el(Button, { variant: "outline", onClick: () => navigate("/admin/visitors/kiosk") }, "Reception screen"),
        el(Button, { variant: "outline", onClick: () => navigate("/admin/visitors/log") }, "Visitor log"),
        canSettings ? el(Button, { variant: "outline", onClick: () => navigate("/admin/visitors/settings") }, "Settings") : null,
        canEdit ? el(Button, { variant: "primary", onClick: () => navigate("/admin/visitors/new"), "data-testid": "vs-new" }, "New visitor") : null
      )
    }),
    el(
      "div",
      { className: "vs-cards" },
      el(Card, { label: "In the building", value: f.inBuilding, sub: f.inBuildingNote, tone: "green", testId: "vs-fig-inside" }),
      el(Card, { label: "Expected today", value: f.expectedToday, sub: `${f.stillToArrive} still to arrive` }),
      el(Card, { label: "Walked in", value: f.walkedIn, sub: `${f.walkedInSelf} scanned the QR, ${f.walkedInDesk} at the desk` }),
      el(Card, { label: "Left today", value: f.departed, sub: f.averageStayMinutes != null ? `Average stay ${dur(f.averageStayMinutes)}` : "No one has left yet" }),
      data.yesterday.neverCheckedOut + data.yesterday.noShows > 0
        ? el(Card, { label: "Yesterday", value: data.yesterday.total, sub: `${data.yesterday.noShows} did not turn up, ${data.yesterday.neverCheckedOut} never checked out`, tone: "amber" })
        : null
    ),
    data.waiting.length ? list("Waiting at reception", data.waiting, "waiting", "") : null,
    el(
      "div",
      { className: "vs-grid2" },
      list("In the building now", data.inside, "inside", "Nobody is inside."),
      list("Expected today, still to arrive", data.expected, "expected", "Nobody else is expected today.")
    ),
    data.shortLists.length
      ? el(
          "div",
          { className: "vs-panel", "data-testid": "vs-shortlists" },
          el("h3", null, "Meeting rooms with names missing"),
          data.shortLists.map((s) =>
            el(
              "div",
              { className: "vs-row", key: s.bookingId },
              el(
                "div",
                { className: "vs-row__main" },
                el("div", { className: "vs-row__name" }, `${s.roomName} at ${fmtT(s.startUtc)}`),
                el("div", { className: "vs-row__sub" }, `${s.named} of ${s.seats} named · booked by ${s.bookedBy}${s.lastRemindedUtc ? " · reminded " + fmtT(s.lastRemindedUtc) : ""}`)
              )
            )
          )
        )
      : null,
    dialog && dialog.kind === "reject"
      ? el(
          Confirm,
          {
            title: `Turn away ${dialog.row.name}?`,
            okLabel: "Turn away",
            danger: true,
            needReason: true,
            reasonLabel: "Why (kept on the record)",
            onClose: () => setDialog(null),
            onOk: async (reason) => (await act(dialog.row, "reject", "Turned away.", { reason })) && setDialog(null)
          },
          el("p", null, "They are not let in. The reason stays on the visit record.")
        )
      : null
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: New visitor (door 1)                                                                 */
/* ---------------------------------------------------------------------------------------- */

function HostPicker({ value, onChange, error }) {
  const [q, setQ] = React.useState("");
  const [hits, setHits] = React.useState([]);
  const [detail, setDetail] = React.useState(null);
  React.useEffect(() => {
    if (value) return;
    let live = true;
    const t = setTimeout(() => {
      unwrap(http.get("/admin/visitors/hosts", { params: { q: q.trim() || void 0 } }))
        .then((d) => live && setHits(d))
        .catch(() => live && setHits([]));
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q, value]);
  React.useEffect(() => {
    setDetail(null);
    if (!value || value.kind !== "member") return;
    unwrap(http.get(`/admin/visitors/hosts/${value.memberId}`))
      .then(setDetail)
      .catch(() => setDetail(null));
  }, [value]);
  if (value)
    return el(
      "div",
      { className: "vs-alert vs-alert--info", "data-testid": "vs-host-picked" },
      el("div", { style: { display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" } }, el("b", null, value.name), el(Button, { size: "sm", variant: "ghost", onClick: () => onChange(null) }, "Change")),
      value.company ? el("div", { className: "vs-muted" }, value.company) : null,
      detail
        ? el(
            "div",
            { className: "vs-muted" },
            [detail.where ? "Sits at " + detail.where : "No desk or cabin booked now", detail.inBuilding === true ? "in the building now" : detail.inBuilding === false ? "not checked in today" : null]
              .filter(Boolean)
              .join(" · ")
          )
        : null
    );
  return el(
    "div",
    null,
    el(Input, { label: "Who are they visiting?", placeholder: "Type a member's name or company", value: q, onChange: (e) => setQ(e.target.value), error, "data-testid": "vs-host-search" }),
    el(
      "ul",
      { className: "vs-hosts" },
      hits.map((h) =>
        el(
          "li",
          { key: h.kind + (h.memberId || "") },
          el(
            "button",
            { type: "button", onClick: () => onChange(h), "data-testid": "vs-host-hit" },
            el("b", null, h.name),
            h.company ? el("span", { className: "vs-muted" }, " · " + h.company) : null
          )
        )
      )
    )
  );
}

export function VisitorNewPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const [f, setF] = React.useState({ mobile: "", fullName: "", company: "", email: "", purpose: 1, now: true, date: istToday(), from: "", until: "", deskNote: "" });
  const [host, setHost] = React.useState(null);
  const [look, setLook] = React.useState(null);
  const [errs, setErrs] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  React.useEffect(() => {
    const d = digitsOnly(f.mobile);
    setLook(null);
    if (!/^[6-9]\d{9}$/.test(d)) return;
    let live = true;
    unwrap(http.get("/admin/visitors/lookup", { params: { mobile: d } }))
      .then((r) => {
        if (!live) return;
        setLook(r);
        if (r.found) setF((x) => ({ ...x, fullName: x.fullName || r.fullName || "", company: x.company || r.company || "", email: x.email || r.email || "" }));
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [f.mobile]);

  const save = async () => {
    setBusy(true);
    setErrs({});
    try {
      const body = {
        mobile: digitsOnly(f.mobile) || null,
        fullName: f.fullName.trim(),
        company: f.company.trim() || null,
        email: f.email.trim() || null,
        hostKind: host ? host.kind : null,
        hostMemberId: host && host.kind === "member" ? host.memberId : null,
        purpose: Number(f.purpose),
        now: f.now,
        expectedUtc: f.now ? null : fromIst(f.date, f.from || "09:00"),
        expectedUntilUtc: f.now || !f.until ? null : fromIst(f.date, f.until),
        deskNote: f.deskNote.trim() || null
      };
      const r = await http.post("/admin/visitors", body);
      toast.success(r.data.message);
      navigate(f.now ? "/admin/visitors" : `/admin/visitors/${r.data.data.id}`);
    } catch (e) {
      const m = fieldErrs(e);
      setErrs(m);
      if (!Object.keys(m).length) toast.error(errMsg(e, "Could not save the visitor."));
    } finally {
      setBusy(false);
    }
  };

  return el(
    F,
    null,
    el(PageHeader, {
      title: "New visitor",
      description: "Type the visitor in at the desk. Start with the mobile number: a returning visitor's details fill in by themselves.",
      actions: el(Button, { variant: "ghost", onClick: () => navigate("/admin/visitors") }, "Back to today")
    }),
    el(
      "div",
      { className: "vs-panel", style: { maxWidth: 860 } },
      look && look.blocked
        ? el("div", { className: "vs-alert vs-alert--danger", "data-testid": "vs-blocked" }, el("b", null, "Do not admit. "), "This number is on the do-not-admit list. Please call a manager; do not tell the visitor why.")
        : null,
      look && look.openVisit
        ? el(
            "div",
            { className: "vs-alert vs-alert--warn" },
            `Already in the building on pass ${look.openVisit.code}. `,
            el(Link, { to: `/admin/visitors/${look.openVisit.id}` }, "Open that visit")
          )
        : null,
      look && look.found && !look.blocked
        ? el("div", { className: "vs-alert vs-alert--info", "data-testid": "vs-returning" }, `Returning visitor: ${look.visitCount} visit${look.visitCount === 1 ? "" : "s"}, last on ${fmtD(look.lastVisitUtc)}.`, look.optedOut ? " Asked not to be messaged." : "")
        : null,
      el(
        "div",
        { className: "vs-form" },
        el(Input, { label: "Mobile number", value: f.mobile, onChange: set("mobile"), inputMode: "tel", maxLength: 16, error: errs.mobile, "data-testid": "vs-mobile" }),
        el(Input, { label: "Full name", value: f.fullName, onChange: set("fullName"), maxLength: 120, error: errs.fullName, required: true, "data-testid": "vs-name" }),
        el(Input, { label: "Company (optional)", value: f.company, onChange: set("company"), maxLength: 120 }),
        el(Input, { label: "Email (optional)", value: f.email, onChange: set("email"), maxLength: 200, error: errs.email }),
        el("div", { className: "vs-span" }, el(HostPicker, { value: host, onChange: setHost, error: errs.host })),
        el(Select, {
          label: "Reason for the visit",
          value: String(f.purpose),
          options: PURPOSES.map(([v, l]) => ({ value: String(v), label: l })),
          onChange: set("purpose"),
          error: errs.purpose
        }),
        el(
          "div",
          null,
          el("div", { className: "field__label", style: { marginBottom: 6 } }, "When"),
          el(
            "div",
            { className: "vs-chips" },
            el("button", { type: "button", className: "vs-chip", "aria-pressed": String(f.now), onClick: () => setF({ ...f, now: true }) }, "They are standing here now"),
            el("button", { type: "button", className: "vs-chip", "aria-pressed": String(!f.now), onClick: () => setF({ ...f, now: false }), "data-testid": "vs-later" }, "Coming later")
          )
        ),
        f.now
          ? null
          : el(
              F,
              null,
              el(Input, { label: "Date", type: "date", value: f.date, min: istToday(), onChange: set("date"), error: errs.expectedUtc }),
              el(
                "div",
                { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 } },
                el(Input, { label: "From", type: "time", value: f.from, onChange: set("from") }),
                el(Input, { label: "Until (optional)", type: "time", value: f.until, onChange: set("until"), error: errs.expectedUntilUtc })
              )
            ),
        el("div", { className: "vs-span" }, el(Textarea, { label: "Note for the desk (optional)", value: f.deskNote, maxLength: 300, onChange: set("deskNote") }))
      ),
      el(
        "div",
        { style: { display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16, flexWrap: "wrap" } },
        el(Button, { variant: "ghost", onClick: () => navigate("/admin/visitors") }, "Cancel"),
        el(Button, { variant: "primary", loading: busy, disabled: look && look.blocked, onClick: save, "data-testid": "vs-save" }, f.now ? "Check in" : "Save for later")
      )
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: one visit                                                                            */
/* ---------------------------------------------------------------------------------------- */

export function VisitorRecordPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams();
  const canEdit = usePermission("VISITOR.EDIT");
  const [rec, setRec] = React.useState(null);
  const [missing, setMissing] = React.useState(false);
  const [dialog, setDialog] = React.useState(null);
  const [busy, setBusy] = React.useState("");

  const load = React.useCallback(async () => {
    try {
      setRec(await unwrap(http.get(`/admin/visitors/${id}`)));
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 400)) setMissing(true);
      else toast.error(errMsg(e, "Could not load the visit."));
    }
  }, [id]);
  React.useEffect(() => {
    setRec(null);
    setMissing(false);
    load();
  }, [load]);

  const post = async (path, done, body) => {
    setBusy(path);
    try {
      const r = await http.post(path, body || {});
      const d = r.data && r.data.data;
      toast.success(typeof d === "string" ? d : (r.data && r.data.message) || done);
      await load();
      return true;
    } catch (e) {
      toast.error(errMsg(e, "That did not work."));
      return false;
    } finally {
      setBusy("");
    }
  };

  if (missing) return el(F, null, el(PageHeader, { title: "Visit not found" }), el(EmptyState, { title: "No such visit", description: "It may have been typed wrong. Search the visitor log instead." }));
  if (!rec) return el(Spinner, { center: true });
  const v = rec.visit;
  const open = v.state === 1 || v.state === 2 || v.state === 6;
  const inside = v.state === 3;
  const sameDayAgain = v.state === 4 && istYmd(v.departedUtc) === istToday();

  return el(
    F,
    null,
    el(PageHeader, {
      title: v.name,
      description: `Pass ${v.code} · ${v.stateLabel}`,
      actions: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: () => navigate(-1) }, "Back"),
        canEdit && (open || sameDayAgain)
          ? el(Button, { variant: "primary", loading: busy.endsWith("checkin"), onClick: () => post(`/admin/visitors/${v.id}/checkin`, "Checked in."), "data-testid": "vs-rec-checkin" }, sameDayAgain ? "Check in again" : "Check in")
          : null,
        canEdit && inside ? el(Button, { variant: "primary", loading: busy.endsWith("checkout"), onClick: () => post(`/admin/visitors/${v.id}/checkout`, "Checked out."), "data-testid": "vs-rec-checkout" }, "Check out") : null,
        canEdit && !v.anonymised ? el(Button, { variant: "outline", onClick: () => setDialog({ kind: "edit" }), "data-testid": "vs-rec-edit" }, "Edit") : null
      )
    }),
    rec.blocked ? el("div", { className: "vs-alert vs-alert--danger" }, el("b", null, "Do not admit. "), "This number is on the do-not-admit list.") : null,
    v.rejectReason ? el("div", { className: "vs-alert vs-alert--warn" }, el("b", null, "Turned away: "), v.rejectReason) : null,
    el(
      "div",
      { className: "vs-grid2" },
      el(
        "div",
        { className: "vs-panel", "data-testid": "vs-rec-details" },
        el("h3", null, "Visit", el(StateBadge, { row: v })),
        el(
          "dl",
          { className: "vs-dl" },
          el("dt", null, "Mobile"),
          el("dd", null, v.mobile || "—"),
          el("dt", null, "Company"),
          el("dd", null, v.company || "—"),
          el("dt", null, "Email"),
          el("dd", null, v.email || "—"),
          el("dt", null, "Visiting"),
          el("dd", null, v.hostName + (v.hostWhere ? ` (${v.hostWhere})` : "")),
          rec.booking
            ? el(
                F,
                null,
                el("dt", null, "Booking"),
                el(
                  "dd",
                  { "data-testid": "vs-rec-booking" },
                  el(Link, { to: `/admin/bookings?booking=${rec.booking.bookingId}` }, rec.booking.bookingNumber),
                  ` · ${rec.booking.roomName} · ${fmtDay(istYmd(rec.booking.startUtc))}, ${fmtT(rec.booking.startUtc)}–${fmtT(rec.booking.endUtc)} · booked by ${rec.booking.bookedBy}`,
                  rec.booking.unpaid ? el(F, null, " ", el(Badge, { tone: "danger" }, "Unpaid")) : null
                )
              )
            : v.roomName ? el(F, null, el("dt", null, "Meeting room"), el("dd", null, v.roomName + (v.bookedBy ? `, booked by ${v.bookedBy}` : ""))) : null,
          el("dt", null, "Reason"),
          el("dd", null, v.purposeLabel),
          el("dt", null, "Registered"),
          el("dd", null, `${v.viaLabel}, ${v.registeredByLabel}, ${fmtDT(v.createdUtc)}`),
          el("dt", null, "Day"),
          el("dd", null, fmtDay(v.visitDate) + (v.expectedUtc ? `, expected ${fmtT(v.expectedUtc)}${v.expectedUntilUtc ? "–" + fmtT(v.expectedUntilUtc) : ""}` : "")),
          el("dt", null, "Arrived"),
          el("dd", null, v.arrivedUtc ? `${fmtDT(v.arrivedUtc)}${v.arrivedBy ? " by " + v.arrivedBy : ""}` : "—"),
          el("dt", null, "Left"),
          el("dd", null, v.departedUtc ? fmtDT(v.departedUtc) : v.neverCheckedOut ? "Never checked out" : "—"),
          v.deskNote ? el(F, null, el("dt", null, "Desk note"), el("dd", null, v.deskNote)) : null,
          el("dt", null, "Visits"),
          el("dd", null, `${rec.visitCount} in total${rec.optedOut ? " · asked not to be messaged" : ""}`)
        ),
        rec.invitation
          ? el(
              "div",
              { className: "vs-alert vs-alert--info", style: { marginTop: 12 } },
              el("b", null, "Invitation: "),
              rec.invitation.label,
              rec.invitation.emailState ? ` · email ${rec.invitation.emailState}` : "",
              rec.invitation.openedUtc ? ` · opened ${fmtDT(rec.invitation.openedUtc)}` : ""
            )
          : null,
        canEdit
          ? el(
              "div",
              { style: { display: "flex", gap: 6, flexWrap: "wrap", marginTop: 12 } },
              v.hostMemberId && (inside || v.state === 2)
                ? el(Button, { size: "sm", variant: "outline", loading: busy.endsWith("resend"), onClick: () => post(`/admin/visitors/${v.id}/resend`, "Message sent again.") }, "Message the host again")
                : null,
              v.state === 2 ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "reject" }) }, "Turn away") : null,
              !rec.optedOut && !v.anonymised ? el(Button, { size: "sm", variant: "outline", onClick: () => setDialog({ kind: "optout" }) }, "Stop messages to this visitor") : null,
              rec.canBlock && v.mobile && !rec.blocked ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "block" }) }, "Add to do-not-admit list") : null,
              rec.canStrip && !v.anonymised ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "strip" }) }, "Delete their details") : null
            )
          : null
      ),
      el(
        "div",
        { className: "vs-panel" },
        el("h3", null, "What happened"),
        el(
          "ul",
          { className: "vs-tl", "data-testid": "vs-timeline" },
          rec.timeline.map((t) =>
            el(
              "li",
              { key: t.id },
              el("div", null, el("b", null, t.label), t.detail ? " — " + t.detail : "", t.field ? el("div", { className: "vs-muted" }, `${t.field}: ${t.oldValue || "—"} → ${t.newValue || "—"}`) : null),
              el("div", { className: "vs-tl__when" }, fmtDT(t.atUtc), t.by ? " · " + t.by : "")
            )
          )
        )
      )
    ),
    rec.hostMessages.length
      ? el(
          "div",
          { className: "vs-panel" },
          el("h3", null, "Messages to the host"),
          rec.hostMessages.map((m, i) =>
            el(
              "div",
              { className: "vs-row", key: i },
              el("div", { className: "vs-row__main" }, el("div", null, m.text), el("div", { className: "vs-row__sub" }, `${fmtDT(m.sentUtc)} to ${m.to} by ${m.channel}${m.resend ? " (sent again)" : ""}`)),
              el(Badge, { tone: m.read ? "success" : "neutral" }, m.read ? "Read " + fmtT(m.readUtc) : "Not read yet")
            )
          )
        )
      : null,
    rec.previousVisits.length
      ? el(
          "div",
          { className: "vs-panel" },
          el("h3", null, "Earlier visits"),
          el(
            "div",
            { className: "vs-scroll" },
            el(
              "table",
              { className: "vs-table" },
              el("thead", null, el("tr", null, el("th", null, "Day"), el("th", null, "Pass"), el("th", null, "Visiting"), el("th", null, "Outcome"))),
              el(
                "tbody",
                null,
                rec.previousVisits.map((p) =>
                  el(
                    "tr",
                    { key: p.id, "data-click": "1", onClick: () => navigate(`/admin/visitors/${p.id}`) },
                    el("td", null, fmtDay(p.visitDate)),
                    el("td", { className: "vs-mono" }, p.code),
                    el("td", null, p.hostName),
                    el("td", null, el(StateBadge, { row: p }))
                  )
                )
              )
            )
          )
        )
      : null,
    dialog && dialog.kind === "edit" ? el(EditVisitDialog, { visit: v, onClose: () => setDialog(null), onSaved: () => (setDialog(null), load()) }) : null,
    dialog && dialog.kind === "reject"
      ? el(
          Confirm,
          {
            title: `Turn away ${v.name}?`,
            okLabel: "Turn away",
            danger: true,
            needReason: true,
            reasonLabel: "Why (kept on the record)",
            onClose: () => setDialog(null),
            onOk: async (reason) => (await post(`/admin/visitors/${v.id}/reject`, "Turned away.", { reason })) && setDialog(null)
          },
          el("p", null, "They are not let in. The reason stays on the visit record.")
        )
      : null,
    dialog && dialog.kind === "optout"
      ? el(
          Confirm,
          { title: "Stop messages to this visitor?", okLabel: "Stop messages", onClose: () => setDialog(null), onOk: async () => (await post(`/admin/visitors/${v.id}/opt-out`, "Done.")) && setDialog(null) },
          el("p", null, "Members can still invite them, but no email or WhatsApp link is prepared for this person again.")
        )
      : null,
    dialog && dialog.kind === "block"
      ? el(
          Confirm,
          {
            title: "Add to the do-not-admit list?",
            okLabel: "Add",
            danger: true,
            needReason: true,
            reasonLabel: "Reason (seen by managers only)",
            onClose: () => setDialog(null),
            onOk: async (reason) => (await post("/admin/visitors/blocklist", "Added.", { mobile: v.mobile, reason })) && setDialog(null)
          },
          el("p", null, `Anyone using ${v.mobile} is stopped at the desk, on the QR form and on invitations, and managers are told.`)
        )
      : null,
    dialog && dialog.kind === "strip"
      ? el(
          Confirm,
          { title: "Delete this person's details?", okLabel: "Delete details", danger: true, onClose: () => setDialog(null), onOk: async () => (await post(`/admin/visitors/${v.id}/strip`, "Details removed.")) && setDialog(null) },
          el("p", null, "Name, mobile, company and email are removed from every visit of this person. The visits stay as counts. This cannot be undone.")
        )
      : null
  );
}

function EditVisitDialog({ visit, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState({
    fullName: visit.name || "",
    mobile: visit.mobile || "",
    company: visit.company || "",
    email: visit.email || "",
    purpose: String(visit.purpose),
    deskNote: visit.deskNote || "",
    date: istYmd(visit.expectedUtc) || "",
    from: istHm(visit.expectedUtc),
    until: istHm(visit.expectedUntilUtc)
  });
  const [host, setHost] = React.useState(null);
  const [errs, setErrs] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setBusy(true);
    try {
      const body = {
        fullName: f.fullName.trim() !== (visit.name || "") ? f.fullName.trim() : null,
        mobile: digitsOnly(f.mobile) !== (visit.mobile || "") ? digitsOnly(f.mobile) : null,
        company: f.company.trim() !== (visit.company || "") ? f.company.trim() : null,
        email: f.email.trim() !== (visit.email || "") ? f.email.trim() : null,
        purpose: Number(f.purpose) !== visit.purpose ? Number(f.purpose) : null,
        deskNote: f.deskNote.trim() !== (visit.deskNote || "") ? f.deskNote.trim() : null,
        hostKind: host ? host.kind : null,
        hostMemberId: host && host.kind === "member" ? host.memberId : null,
        expectedUtc: visit.state === 1 && f.date && f.from && fromIst(f.date, f.from) !== visit.expectedUtc ? fromIst(f.date, f.from) : null,
        expectedUntilUtc: visit.state === 1 && f.date && f.until ? fromIst(f.date, f.until) : null
      };
      const r = await http.patch(`/admin/visitors/${visit.id}`, body);
      toast.success(r.data.message);
      onSaved();
    } catch (e) {
      const m = fieldErrs(e);
      setErrs(m);
      if (!Object.keys(m).length) toast.error(errMsg(e, "Could not save."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    Modal,
    {
      open: true,
      title: "Change this visit",
      onClose,
      size: "lg",
      footer: el(F, null, el(Button, { variant: "ghost", disabled: busy, onClick: onClose }, "Cancel"), el(Button, { variant: "primary", loading: busy, onClick: save, "data-testid": "vs-edit-save" }, "Save"))
    },
    el("p", { className: "vs-muted" }, "Every change is kept on the timeline with your name."),
    el(
      "div",
      { className: "vs-form" },
      el(Input, { label: "Full name", value: f.fullName, onChange: set("fullName"), error: errs.fullName, "data-testid": "vs-edit-name" }),
      el(Input, { label: "Mobile", value: f.mobile, onChange: set("mobile"), error: errs.mobile }),
      el(Input, { label: "Company", value: f.company, onChange: set("company") }),
      el(Input, { label: "Email", value: f.email, onChange: set("email"), error: errs.email }),
      el(Select, { label: "Reason", value: f.purpose, options: PURPOSES.map(([v, l]) => ({ value: String(v), label: l })), onChange: set("purpose") }),
      visit.state === 1
        ? el(
            "div",
            { style: { display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6 } },
            el(Input, { label: "Date", type: "date", value: f.date, onChange: set("date"), error: errs.expectedUtc }),
            el(Input, { label: "From", type: "time", value: f.from, onChange: set("from") }),
            el(Input, { label: "Until", type: "time", value: f.until, onChange: set("until") })
          )
        : el("div"),
      el("div", { className: "vs-span" }, el("div", { className: "vs-muted", style: { marginBottom: 4 } }, `Host now: ${visit.hostName}. Pick another only to change it.`), el(HostPicker, { value: host, onChange: setHost, error: errs.host })),
      el("div", { className: "vs-span" }, el(Textarea, { label: "Desk note", value: f.deskNote, maxLength: 300, onChange: set("deskNote") }))
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: visitor log                                                                          */
/* ---------------------------------------------------------------------------------------- */

const OUTCOMES = [
  ["", "Any outcome"],
  ["inside", "Still in the building"],
  ["departed", "Departed"],
  ["unclosed", "Never checked out"],
  ["noshow", "Did not turn up"],
  ["waiting", "Waiting"],
  ["expected", "Expected"],
  ["refused", "Turned away"],
  ["cancelled", "Cancelled"]
];
const VIAS = [
  ["", "Any way in"],
  ["1", "Typed at the desk"],
  ["2", "Scanned the QR"],
  ["3", "Attendee list"],
  ["4", "Cabin invitation"]
];

export function VisitorLogPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const canExport = usePermission("VISITOR.EXPORT");
  const [f, setF] = React.useState({ from: istToday().slice(0, 8) + "01", to: istToday(), outcome: "", via: "", search: "", host: "" });
  const [page, setPage] = React.useState(1);
  const [data, setData] = React.useState(null);
  const [term, setTerm] = React.useState("");
  React.useEffect(() => {
    const t = setTimeout(() => setTerm(f.search.trim()), 350);
    return () => clearTimeout(t);
  }, [f.search]);
  const params = { from: f.from || void 0, to: f.to || void 0, outcome: f.outcome || void 0, via: f.via || void 0, search: term || void 0, host: f.host || void 0 };
  React.useEffect(() => {
    let live = true;
    unwrap(http.get("/admin/visitors/log", { params: { ...params, page, pageSize: 50 } }))
      .then((d) => live && setData(d))
      .catch((e) => live && toast.error(errMsg(e, "Could not load the log.")));
    return () => {
      live = false;
    };
  }, [f.from, f.to, f.outcome, f.via, term, f.host, page]);
  const set = (k) => (e) => (setF({ ...f, [k]: e.target.value }), setPage(1));
  const pages = data ? Math.max(1, Math.ceil(data.total / data.pageSize)) : 1;
  return el(
    F,
    null,
    el(PageHeader, {
      title: "Visitor log",
      description: "Every visit, newest first. Click a row for the whole story.",
      actions: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: () => navigate("/admin/visitors") }, "Today"),
        canExport
          ? el(
              Button,
              {
                variant: "outline",
                "data-testid": "vs-export",
                onClick: () => download("/admin/visitors/log/export", params, `visitors-${f.from}-to-${f.to}.xlsx`).catch(() => toast.error("Export failed."))
              },
              "Export to Excel"
            )
          : null
      )
    }),
    data
      ? el(
          "div",
          { className: "vs-cards" },
          el(Card, { label: "Visits", value: data.figures.visits }),
          el(Card, { label: "Different people", value: data.figures.people }),
          el(Card, { label: "Average stay", value: data.figures.averageStayMinutes != null ? dur(data.figures.averageStayMinutes) : "—" }),
          el(Card, { label: "Never checked out", value: data.figures.neverCheckedOut, tone: data.figures.neverCheckedOut ? "amber" : null }),
          el(Card, { label: "Did not turn up", value: data.figures.noShows })
        )
      : null,
    el(
      "div",
      { className: "vs-panel" },
      el(
        "div",
        { className: "vs-filters" },
        el(Input, { label: "From", type: "date", value: f.from, onChange: set("from") }),
        el(Input, { label: "To", type: "date", value: f.to, onChange: set("to") }),
        el(Select, { label: "Outcome", value: f.outcome, options: OUTCOMES.map(([v, l]) => ({ value: v, label: l })), onChange: set("outcome") }),
        el(Select, { label: "How they came in", value: f.via, options: VIAS.map(([v, l]) => ({ value: v, label: l })), onChange: set("via") }),
        el(Input, { label: "Search", placeholder: "Name, mobile, company or pass", value: f.search, onChange: set("search"), "data-testid": "vs-log-search" })
      ),
      !data
        ? el(Spinner, { center: true })
        : data.rows.length === 0
          ? el(EmptyState, { title: "No visits here", description: "Nothing matches these filters." })
          : el(
              F,
              null,
              el(
                "div",
                { className: "vs-scroll" },
                el(
                  "table",
                  { className: "vs-table", "data-testid": "vs-log-table" },
                  el(
                    "thead",
                    null,
                    el("tr", null, el("th", null, "Day"), el("th", null, "Visitor"), el("th", { className: "vs-hide-sm" }, "Visiting"), el("th", { className: "vs-hide-sm" }, "In"), el("th", { className: "vs-hide-sm" }, "Out"), el("th", null, "Outcome"))
                  ),
                  el(
                    "tbody",
                    null,
                    data.rows.map((r) =>
                      el(
                        "tr",
                        { key: r.id, "data-click": "1", onClick: () => navigate(`/admin/visitors/${r.id}`) },
                        el("td", null, fmtDay(r.visitDate)),
                        el("td", null, el("b", null, r.name), el("div", { className: "vs-muted" }, [r.code, r.company].filter(Boolean).join(" · "))),
                        el("td", { className: "vs-hide-sm" }, r.hostName),
                        el("td", { className: "vs-hide-sm" }, fmtT(r.arrivedUtc) || "—"),
                        el("td", { className: "vs-hide-sm" }, r.neverCheckedOut ? "never" : fmtT(r.departedUtc) || "—"),
                        el("td", null, el(StateBadge, { row: r }))
                      )
                    )
                  )
                )
              ),
              el(
                "div",
                { className: "vs-pager" },
                el("span", { className: "vs-muted" }, `${data.total} visits · page ${data.page} of ${pages}`),
                el(Button, { size: "sm", variant: "outline", disabled: page <= 1, onClick: () => setPage(page - 1), "aria-label": "Previous page" }, "‹"),
                el(Button, { size: "sm", variant: "outline", disabled: page >= pages, onClick: () => setPage(page + 1), "aria-label": "Next page" }, "›")
              )
            )
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: settings and the do-not-admit list                                                   */
/* ---------------------------------------------------------------------------------------- */

const SETTING_GROUPS = [
  [
    "What the walk-in form asks",
    [
      ["fields.name", "Name", "Always asked"],
      ["fields.mobile", "Mobile number", ""],
      ["fields.company", "Company", ""],
      ["fields.email", "Email", ""],
      ["fields.reason", "Reason for the visit", ""],
      ["fields.photo", "Photo of the visitor", "Not built yet"],
      ["fields.idPhoto", "Photo of an ID", "Not built yet"]
    ]
  ],
  [
    "Reception QR code",
    [
      ["code.refreshMinutes", "Draw a new code every (minutes)", ""],
      ["code.validMinutes", "A scanned code works for (minutes)", ""],
      ["code.typedFallback", "Show the 4-digit code too", "For phones that cannot scan"],
      ["code.guessLimit", "Wrong codes allowed", "Per phone, within the window below"],
      ["code.guessWindowMinutes", "Window for wrong codes (minutes)", ""],
      ["code.lockMinutes", "Lock-out after too many wrong codes (minutes)", ""],
      ["pass.prefix", "Pass number starts with", "Numbers restart every month"]
    ]
  ],
  [
    "The day",
    [
      ["day.noShowAt", "Mark expected visitors as did not turn up at", "IST, every evening"],
      ["day.closeAt", "Close visits still open at", "IST; 00:00 is midnight"],
      ["day.amberHours", "Show a visitor in amber after (hours inside)", ""],
      ["desk.canReject", "Desk staff can turn visitors away", "Managers always can"]
    ]
  ],
  [
    "Invitations and meeting rooms",
    [
      ["invite.maxDaysAhead", "Members can invite up to (days ahead)", ""],
      ["invite.maxGuests", "Guests per invitation", ""],
      ["cabins.inviteRequired", "Cabin and desk members invite their guests", ""],
      ["cabins.standingList", "Standing guest list for cabins", "Not built yet"],
      ["rooms.requireAttendees", "Ask meeting room bookers for names", ""],
      ["rooms.attendeesRequiredToPay", "Names needed before paying for a meeting room", "Off: the step can be skipped · Soft: \"I don't know everyone yet\" lets them pay · Hard: one name besides the booker"],
      ["rooms.warnOverSeats", "Warn when more names than seats", "A warning, never a refusal"],
      ["rooms.cancelIfEmpty", "Cancel a meeting room booking with no names", "Not built"],
      ["rooms.eveReminderAt", "Evening-before reminder at", "IST"],
      ["rooms.lateReminderHours", "Last reminder (hours before the start)", ""]
    ]
  ],
  [
    "Messages",
    [
      ["msg.arrival", "Tell the member when their guest arrives", ""],
      ["msg.waiting", "Tell the member when their guest is waiting", ""],
      ["msg.noShow", "Tell the member when their guest did not turn up", ""],
      ["msg.invite", "Send invitations to guests", "Email, and a WhatsApp link for the member to send"],
      ["msg.attendeeReminder", "Remind bookers to name their attendees", ""],
      ["msg.blocklist", "Tell managers when a do-not-admit number is used", "Always on"]
    ]
  ],
  [
    "Pass, privacy and the public pages",
    [
      ["pass.wifiLine", "Wi-Fi line on the pass", ""],
      ["public.subtitle", "Line under the name on the visitor's phone", ""],
      ["public.baseUrl", "Website address for links", "Empty: the customer portal address"],
      ["retention.months", "Keep visitor details for (months)", "Then the name, mobile and email are removed"],
      ["retention.photoDays", "Keep photos for (days)", "Photos are not built yet"]
    ]
  ]
];
const isBool = (v) => v === "true" || v === "false";

export function VisitorSettingsPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const canBlock = usePermission("VISITOR.BLOCKLIST");
  const [data, setData] = React.useState(null);
  const [vals, setVals] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => {
    unwrap(http.get("/admin/visitors/settings"))
      .then((d) => (setData(d), setVals(d.values)))
      .catch((e) => toast.error(errMsg(e, "Could not load the settings.")));
  }, []);
  if (!data) return el(Spinner, { center: true });
  const locked = new Set(data.locked);
  const dirty = Object.keys(vals).some((k) => vals[k] !== data.values[k]);
  const save = async () => {
    setBusy(true);
    try {
      const changed = {};
      Object.keys(vals).forEach((k) => vals[k] !== data.values[k] && (changed[k] = vals[k]));
      const d = await unwrap(http.put("/admin/visitors/settings", { values: changed }));
      setData(d);
      setVals(d.values);
      toast.success("Settings saved.");
    } catch (e) {
      toast.error(errMsg(e, "Could not save."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    F,
    null,
    el(PageHeader, {
      title: "Visitor settings",
      description: "Set once. Every change is kept in the audit log.",
      actions: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: () => navigate("/admin/visitors") }, "Today"),
        el(Button, { variant: "primary", disabled: !dirty, loading: busy, onClick: save, "data-testid": "vs-settings-save" }, "Save")
      )
    }),
    el("div", { className: "vs-alert vs-alert--info" }, data.noShowJob, " ", data.closeJob),
    el(
      "div",
      { className: "vs-panel" },
      SETTING_GROUPS.map(([title, rows]) =>
        el(
          "div",
          { className: "vs-settings-group", key: title },
          el("h4", null, title),
          rows
            .filter(([k]) => k in vals)
            .map(([k, label, hint]) =>
              el(
                "div",
                { className: "vs-set", key: k, "data-key": k },
                el("div", { className: "vs-set__label" }, label, hint || locked.has(k) ? el("small", null, [hint, locked.has(k) ? "Fixed in this version" : ""].filter(Boolean).join(" · ")) : null),
                el(
                  "div",
                  { className: "vs-set__ctl" },
                  k === "rooms.attendeesRequiredToPay"
                    ? el(Select, {
                        "aria-label": label,
                        value: vals[k] ?? "soft",
                        options: [
                          { value: "off", label: "Off" },
                          { value: "soft", label: "Soft (default)" },
                          { value: "hard", label: "Hard" }
                        ],
                        onChange: (e) => setVals({ ...vals, [k]: e.target.value }),
                        "data-testid": "vs-set-required-to-pay"
                      })
                    : isBool(data.values[k])
                    ? el(Checkbox, { label: vals[k] === "true" ? "On" : "Off", checked: vals[k] === "true", disabled: locked.has(k), onChange: (e) => setVals({ ...vals, [k]: e.target.checked ? "true" : "false" }) })
                    : el(Input, { "aria-label": label, value: vals[k] ?? "", disabled: locked.has(k), maxLength: 200, onChange: (e) => setVals({ ...vals, [k]: e.target.value }) })
                )
              )
            )
        )
      )
    ),
    canBlock ? el(BlocklistPanel, null) : null
  );
}

function BlocklistPanel() {
  const toast = useToast();
  const [rows, setRows] = React.useState(null);
  const [f, setF] = React.useState({ mobile: "", reason: "" });
  const [busy, setBusy] = React.useState(false);
  const [remove, setRemove] = React.useState(null);
  const load = () =>
    unwrap(http.get("/admin/visitors/blocklist"))
      .then(setRows)
      .catch((e) => toast.error(errMsg(e, "Could not load the list.")));
  React.useEffect(() => {
    load();
  }, []);
  const add = async () => {
    setBusy(true);
    try {
      await unwrap(http.post("/admin/visitors/blocklist", { mobile: digitsOnly(f.mobile), reason: f.reason.trim() }));
      toast.success("Added to the do-not-admit list.");
      setF({ mobile: "", reason: "" });
      load();
    } catch (e) {
      toast.error(errMsg(e, "Could not add."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    "div",
    { className: "vs-panel", "data-testid": "vs-blocklist" },
    el("h3", null, "Do-not-admit list"),
    el("p", { className: "vs-muted" }, "A number here is stopped at the desk, on the QR form and on invitations. The visitor is only asked to see the front desk; managers get an email. Only you and other list holders see the reasons."),
    el(
      "div",
      { className: "vs-filters" },
      el(Input, { label: "Mobile number", value: f.mobile, inputMode: "tel", maxLength: 16, onChange: (e) => setF({ ...f, mobile: e.target.value }), "data-testid": "vs-block-mobile" }),
      el(Input, { label: "Reason", value: f.reason, maxLength: 300, onChange: (e) => setF({ ...f, reason: e.target.value }), "data-testid": "vs-block-reason" }),
      el(Button, { variant: "danger", loading: busy, disabled: !f.mobile.trim() || !f.reason.trim(), onClick: add, "data-testid": "vs-block-add" }, "Add")
    ),
    !rows
      ? el(Spinner, { center: true })
      : rows.length === 0
        ? el("div", { className: "vs-muted" }, "Nobody is on the list.")
        : rows.map((r) =>
            el(
              "div",
              { className: "vs-row", key: r.id },
              el("div", { className: "vs-row__main" }, el("div", { className: "vs-row__name vs-mono" }, r.mobile), el("div", { className: "vs-row__sub" }, `${r.reason} · added by ${r.addedBy}, ${fmtD(r.addedUtc)}`)),
              el(Button, { size: "sm", variant: "outline", onClick: () => setRemove(r) }, "Remove")
            )
          ),
    remove
      ? el(
          Confirm,
          {
            title: `Remove ${remove.mobile} from the list?`,
            okLabel: "Remove",
            onClose: () => setRemove(null),
            onOk: async () => {
              try {
                await http.delete(`/admin/visitors/blocklist/${remove.id}`);
                toast.success("Removed.");
                setRemove(null);
                load();
              } catch (e) {
                toast.error(errMsg(e, "Could not remove."));
              }
            }
          },
          el("p", null, "They can register as a visitor again. The removal is kept in the audit log.")
        )
      : null
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Admin: reception screen (door 2)                                                            */
/* ---------------------------------------------------------------------------------------- */

export function VisitorKioskPage() {
  useCss();
  const toast = useToast();
  const box = React.useRef(null);
  const [tok, setTok] = React.useState(null);
  const [err, setErr] = React.useState("");
  React.useEffect(() => {
    let live = true;
    let timer;
    const mint = async () => {
      try {
        const t = await unwrap(http.get("/admin/visitors/token"));
        if (!live) return;
        setTok(t);
        setErr("");
        timer = setTimeout(mint, Math.max(30, t.refreshSeconds) * 1000);
      } catch (e) {
        if (!live) return;
        setErr(errMsg(e, "Could not draw a code. Trying again."));
        timer = setTimeout(mint, 15000);
      }
    };
    mint();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, []);
  const origin = window.location.origin;
  const full = () => {
    const n = box.current;
    if (n && n.requestFullscreen) n.requestFullscreen().catch(() => toast.error("Full screen is not allowed here."));
  };
  return el(
    F,
    null,
    el(PageHeader, {
      title: "Reception screen",
      description: "Put this on the screen at the desk. A new code is drawn every few minutes, so a photo of it stops working.",
      actions: el(Button, { variant: "outline", onClick: full }, "Full screen")
    }),
    el(
      "div",
      { className: "vs-kiosk", ref: box, "data-testid": "vs-kiosk" },
      el("h2", null, "Visiting someone? Scan to sign in"),
      tok ? el("div", { className: "vs-kiosk__qr", "data-token": tok.token }, el(QrSvg, { text: `${origin}/v/${tok.token}`, label: "Visitor sign-in QR code" })) : el(Spinner, null),
      tok && tok.typedFallback
        ? el(
            F,
            null,
            el("div", { className: "vs-muted", style: { fontSize: "1.05rem" } }, "Cannot scan? Go to ", el("b", null, origin.replace(/^https?:\/\//, "") + "/v"), " and type"),
            el("div", { className: "vs-kiosk__code", "data-testid": "vs-kiosk-code" }, tok.shortCode)
          )
        : null,
      err ? el("div", { className: "vs-alert vs-alert--warn" }, err) : null,
      el("div", { className: "vs-muted" }, "Then show your pass to the front desk.")
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Customer portal: my visitors                                                                */
/* ---------------------------------------------------------------------------------------- */

function InvitePill({ inv }) {
  if (!inv) return null;
  const tone = inv.state === "confirmed" ? "success" : inv.state === "declined" ? "danger" : inv.state === "failed" ? "danger" : "neutral";
  return el(Badge, { tone }, inv.label);
}

export function PortalVisitorsPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const [data, setData] = React.useState(null);
  const [dialog, setDialog] = React.useState(null);
  const [busy, setBusy] = React.useState("");
  const load = React.useCallback(
    () =>
      unwrap(http.get("/portal/visitors"))
        .then(setData)
        .catch((e) => toast.error(errMsg(e, "Could not load your visitors."))),
    []
  );
  React.useEffect(() => {
    load();
  }, [load]);
  if (!data) return el(Spinner, { center: true });
  const f = data.figures;
  const resend = async (r) => {
    setBusy("r" + r.id);
    try {
      const x = await unwrap(http.post(`/portal/visitors/${r.id}/resend`, {}));
      if (x.whatsAppUrl) openWhatsApp(x.whatsAppUrl);
      toast.success(x.whatsAppUrl ? "WhatsApp opened with the invitation. Tap send." : x.emailState === "sent" ? "Invitation emailed again." : "Ready to send again.");
      load();
    } catch (e) {
      toast.error(errMsg(e, "Could not send again."));
    } finally {
      setBusy("");
    }
  };
  const visitRow = (r, here) =>
    el(
      "div",
      { className: "vs-row", key: r.id, "data-testid": here ? "pv-here-row" : "pv-expected-row" },
      el(
        "div",
        { className: "vs-row__main" },
        el("div", { className: "vs-row__name" }, r.name, el("span", { className: "vs-mono vs-muted" }, r.code), here ? null : el(InvitePill, { inv: r.invitation })),
        el(
          "div",
          { className: "vs-row__sub" },
          [
            r.company,
            here ? `arrived ${fmtT(r.arrivedUtc)}` : fmtDay(r.visitDate) + (r.expectedUtc ? `, ${fmtT(r.expectedUtc)}${r.expectedUntilUtc ? "–" + fmtT(r.expectedUntilUtc) : ""}` : ""),
            r.roomName,
            r.purposeLabel
          ]
            .filter(Boolean)
            .join(" · ")
        )
      ),
      here || !r.canChange
        ? null
        : el(
            "div",
            { className: "vs-row__acts" },
            r.whatsAppUrl ? el(Button, { size: "sm", variant: "primary", onClick: () => openWhatsApp(r.whatsAppUrl), "data-testid": "pv-wa" }, "Send on WhatsApp") : null,
            el(Button, { size: "sm", variant: "outline", loading: busy === "r" + r.id, onClick: () => resend(r) }, "Send again"),
            el(Button, { size: "sm", variant: "outline", onClick: () => setDialog({ kind: "edit", row: r }) }, "Change"),
            el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "cancel", row: r }), "data-testid": "pv-cancel" }, "Cancel")
          )
    );
  return el(
    F,
    null,
    el(PageHeader, {
      title: "My visitors",
      description: "Invite guests so the front desk expects them. You hear the moment they arrive.",
      actions: el(
        F,
        null,
        el(Button, { variant: "outline", onClick: () => download("/portal/visitors/export", null, "my-visitors.xlsx").catch(() => toast.error("Export failed.")) }, "Export"),
        el(Button, { variant: "primary", onClick: () => navigate("/visitors/invite"), "data-testid": "pv-invite" }, "Invite a guest")
      )
    }),
    el(
      "div",
      { className: "vs-cards" },
      el(Card, { label: "Here now", value: f.hereNow, sub: f.hereNowNote, tone: "green" }),
      el(Card, { label: "Expected today", value: f.expectedToday, sub: f.nextExpectedNote }),
      el(Card, { label: "This month", value: f.thisMonth }),
      el(Card, { label: "Did not turn up (30 days)", value: f.noShows30, tone: f.noShows30 ? "amber" : null })
    ),
    el(
      "div",
      { className: "vs-grid2" },
      el(
        "div",
        { className: "vs-panel" },
        el("h3", null, "Here now", el("span", { className: "vs-count" }, String(data.hereNow.length))),
        data.hereNow.length ? data.hereNow.map((r) => visitRow(r, true)) : el("div", { className: "vs-muted" }, "None of your guests is in the building.")
      ),
      el(
        "div",
        { className: "vs-panel", "data-testid": "pv-expected" },
        el("h3", null, "Expected", el("span", { className: "vs-count" }, String(data.expected.length))),
        data.expected.length ? data.expected.map((r) => visitRow(r, false)) : el("div", { className: "vs-muted" }, "Nobody is expected. Invite a guest and the desk will have their name.")
      )
    ),
    el(
      "div",
      { className: "vs-panel" },
      el("h3", null, "People who visited you"),
      data.history.length
        ? el(
            "div",
            { className: "vs-scroll" },
            el(
              "table",
              { className: "vs-table" },
              el("thead", null, el("tr", null, el("th", null, "Name"), el("th", { className: "vs-hide-sm" }, "Company"), el("th", null, "Last visit"), el("th", { className: "vs-hide-sm" }, "Visits"), el("th", null, ""))),
              el(
                "tbody",
                null,
                data.history.map((h) =>
                  el(
                    "tr",
                    { key: h.visitorId },
                    el("td", null, el("b", null, h.name), el("div", { className: "vs-muted" }, h.mobile || "")),
                    el("td", { className: "vs-hide-sm" }, h.company || "—"),
                    el("td", null, fmtD(h.lastVisitUtc), el("div", { className: "vs-muted" }, h.lastState)),
                    el("td", { className: "vs-hide-sm" }, String(h.visits)),
                    el("td", null, h.mobile ? el(Button, { size: "sm", variant: "outline", onClick: () => navigate("/visitors/invite", { state: { guest: h } }) }, "Invite again") : null)
                  )
                )
              )
            )
          )
        : el("div", { className: "vs-muted" }, "Your guests will be listed here after their first visit.")
    ),
    dialog && dialog.kind === "cancel"
      ? el(
          Confirm,
          {
            title: `Cancel ${dialog.row.name}'s visit?`,
            okLabel: "Cancel the visit",
            danger: true,
            onClose: () => setDialog(null),
            onOk: async () => {
              try {
                await http.post(`/portal/visitors/${dialog.row.id}/cancel`, {});
                toast.success("Cancelled. They are off the arrivals list and were sent nothing.");
                setDialog(null);
                load();
              } catch (e) {
                toast.error(errMsg(e, "Could not cancel."));
              }
            }
          },
          el("p", null, "The front desk stops expecting them. We do not message your guest; tell them yourself if you need to.")
        )
      : null,
    dialog && dialog.kind === "edit" ? el(EditInviteDialog, { row: dialog.row, max: data.maxDaysAhead, onClose: () => setDialog(null), onSaved: () => (setDialog(null), load()) }) : null
  );
}

function EditInviteDialog({ row, max, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState({
    name: row.name || "",
    mobile: row.mobile || "",
    company: row.company || "",
    email: row.email || "",
    date: row.visitDate ? String(row.visitDate).slice(0, 10) : istToday(),
    from: istHm(row.expectedUtc),
    until: istHm(row.expectedUntilUtc),
    purpose: String(row.purpose),
    deskNote: row.deskNote || ""
  });
  const [busy, setBusy] = React.useState(false);
  const [errs, setErrs] = React.useState({});
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    setBusy(true);
    try {
      await http.patch(`/portal/visitors/${row.id}`, {
        name: f.name.trim(),
        mobile: digitsOnly(f.mobile) || null,
        company: f.company.trim(),
        email: f.email.trim(),
        date: f.date,
        from: f.from || null,
        until: f.until || null,
        purpose: Number(f.purpose),
        deskNote: f.deskNote.trim()
      });
      toast.success("Invitation changed.");
      onSaved();
    } catch (e) {
      const m = fieldErrs(e);
      setErrs(m);
      if (!Object.keys(m).length) toast.error(errMsg(e, "Could not save."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    Modal,
    {
      open: true,
      title: "Change the invitation",
      onClose,
      size: "lg",
      footer: el(F, null, el(Button, { variant: "ghost", disabled: busy, onClick: onClose }, "Cancel"), el(Button, { variant: "primary", loading: busy, onClick: save }, "Save"))
    },
    el(
      "div",
      { className: "vs-form" },
      el(Input, { label: "Name", value: f.name, onChange: set("name"), error: errs.name }),
      el(Input, { label: "Mobile", value: f.mobile, onChange: set("mobile"), error: errs.mobile }),
      el(Input, { label: "Company", value: f.company, onChange: set("company") }),
      el(Input, { label: "Email", value: f.email, onChange: set("email"), error: errs.email }),
      el(Input, { label: "Date", type: "date", value: f.date, min: istToday(), max: istDate(max), onChange: set("date"), error: errs.date }),
      el(
        "div",
        { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 } },
        el(Input, { label: "From", type: "time", value: f.from, onChange: set("from"), error: errs.from }),
        el(Input, { label: "Until", type: "time", value: f.until, onChange: set("until"), error: errs.until })
      ),
      el(Select, { label: "Reason", value: f.purpose, options: PURPOSES.map(([v, l]) => ({ value: String(v), label: l })), onChange: set("purpose") }),
      el("div", { className: "vs-span" }, el(Textarea, { label: "Note for the front desk", value: f.deskNote, maxLength: 300, onChange: set("deskNote") }))
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Customer portal: invite guests (door 4)                                                     */
/* ---------------------------------------------------------------------------------------- */

const blankGuest = () => ({ name: "", mobile: "", company: "", email: "" });

export function PortalInvitePage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const start = (window.history.state && window.history.state.usr && window.history.state.usr.guest) || null;
  const [guests, setGuests] = React.useState([start ? { name: start.name || "", mobile: start.mobile || "", company: start.company || "", email: start.email || "" } : blankGuest()]);
  const [f, setF] = React.useState({ date: istToday(), from: "", until: "", purpose: "1", deskNote: "", channel: "whatsapp", emailToo: true });
  const [contacts, setContacts] = React.useState([]);
  const [limits, setLimits] = React.useState({ maxGuests: 6, maxDaysAhead: 60 });
  const [errs, setErrs] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const [result, setResult] = React.useState(null);
  const loadContacts = () =>
    unwrap(http.get("/portal/visitors/contacts"))
      .then(setContacts)
      .catch(() => setContacts([]));
  React.useEffect(() => {
    loadContacts();
    unwrap(http.get("/portal/visitors"))
      .then((d) => setLimits({ maxGuests: d.maxGuests, maxDaysAhead: d.maxDaysAhead }))
      .catch(() => {});
  }, []);
  const setG = (i, k) => (e) => setGuests(guests.map((g, j) => (j === i ? { ...g, [k]: e.target.value } : g)));
  const addContact = (c) => {
    const empty = guests.findIndex((g) => !g.name.trim() && !g.mobile.trim());
    const row = { name: c.name || "", mobile: c.mobile || "", company: c.company || "", email: c.email || "" };
    if (guests.some((g) => digitsOnly(g.mobile) && digitsOnly(g.mobile) === digitsOnly(row.mobile))) return;
    if (empty >= 0) setGuests(guests.map((g, j) => (j === empty ? row : g)));
    else if (guests.length < limits.maxGuests) setGuests([...guests, row]);
  };
  const send = async () => {
    setBusy(true);
    setErrs({});
    try {
      const r = await unwrap(
        http.post("/portal/visitors/invite", {
          guests: guests
            .filter((g) => g.name.trim() || g.mobile.trim())
            .map((g) => ({ name: g.name.trim(), mobile: digitsOnly(g.mobile), company: g.company.trim() || null, email: g.email.trim() || null })),
          date: f.date,
          from: f.from || null,
          until: f.until || null,
          purpose: Number(f.purpose),
          deskNote: f.deskNote.trim() || null,
          channel: f.channel,
          emailToo: f.emailToo
        })
      );
      setResult(r);
    } catch (e) {
      const m = fieldErrs(e);
      setErrs(m);
      if (!Object.keys(m).length) toast.error(errMsg(e, "Could not send the invitation."));
    } finally {
      setBusy(false);
    }
  };
  if (result)
    return el(
      F,
      null,
      el(PageHeader, { title: "Invitation ready" }),
      el(
        "div",
        { className: "vs-panel", style: { maxWidth: 760 }, "data-testid": "pi-result" },
        el("div", { className: "vs-alert vs-alert--ok" }, result.message),
        result.visits.map((v) =>
          el(
            "div",
            { className: "vs-row", key: v.id },
            el(
              "div",
              { className: "vs-row__main" },
              el("div", { className: "vs-row__name" }, v.name, el("span", { className: "vs-mono vs-muted" }, v.code)),
              el(
                "div",
                { className: "vs-row__sub" },
                v.optedOut
                  ? "This guest asked not to be messaged. Tell them yourself."
                  : [v.whatsAppUrl ? "WhatsApp link ready: tap to send it from your phone" : null, v.emailState ? "Email " + v.emailState : null].filter(Boolean).join(" · ") || "Not sent. The desk has the name."
              )
            ),
            v.whatsAppUrl ? el(Button, { size: "sm", variant: "primary", onClick: () => openWhatsApp(v.whatsAppUrl), "data-testid": "pi-wa" }, "Send on WhatsApp") : null
          )
        ),
        el(
          "div",
          { style: { display: "flex", gap: 8, marginTop: 16, flexWrap: "wrap" } },
          el(Button, { variant: "primary", onClick: () => navigate("/visitors") }, "Done"),
          el(Button, { variant: "outline", onClick: () => (setResult(null), setGuests([blankGuest()])) }, "Invite someone else")
        )
      )
    );
  return el(
    F,
    null,
    el(PageHeader, {
      title: "Invite a guest",
      description: "The front desk will expect them, and you hear the moment they arrive. This is not a key: the desk still checks them in.",
      actions: el(Button, { variant: "ghost", onClick: () => navigate("/visitors") }, "Back")
    }),
    contacts.length
      ? el(
          "div",
          { className: "vs-panel" },
          el("h3", null, "People you invited before"),
          el(
            "div",
            { className: "vs-chips" },
            contacts.map((c) =>
              el(
                "span",
                { key: c.visitorId, style: { display: "inline-flex", alignItems: "center", gap: 2 } },
                el("button", { type: "button", className: "vs-chip", onClick: () => addContact(c), "data-testid": "pi-contact" }, c.name),
                el(
                  "button",
                  {
                    type: "button",
                    className: "vs-chip",
                    "aria-label": `Remove ${c.name} from shortcuts`,
                    title: "Remove from shortcuts",
                    onClick: async () => {
                      try {
                        await http.delete(`/portal/visitors/contacts/${c.visitorId}`);
                        loadContacts();
                      } catch (e) {
                        toast.error(errMsg(e, "Could not remove."));
                      }
                    }
                  },
                  "×"
                )
              )
            )
          )
        )
      : null,
    el(
      "div",
      { className: "vs-panel", style: { maxWidth: 860 } },
      errs.guests ? el("div", { className: "vs-alert vs-alert--danger" }, errs.guests) : null,
      guests.map((g, i) =>
        el(
          "div",
          { className: "vs-guest", key: i, "data-testid": "pi-guest" },
          el("div", { className: "vs-guest__head" }, `Guest ${i + 1}`, guests.length > 1 ? el(Button, { size: "sm", variant: "ghost", onClick: () => setGuests(guests.filter((_, j) => j !== i)) }, "Remove") : null),
          el(
            "div",
            { className: "vs-form" },
            el(Input, { label: "Name", value: g.name, maxLength: 120, onChange: setG(i, "name"), error: errs[`guests[${i}].name`], "data-testid": "pi-name" }),
            el(Input, { label: "Mobile number", value: g.mobile, inputMode: "tel", maxLength: 16, onChange: setG(i, "mobile"), error: errs[`guests[${i}].mobile`], "data-testid": "pi-mobile" }),
            el(Input, { label: "Company (optional)", value: g.company, maxLength: 120, onChange: setG(i, "company") }),
            el(Input, { label: "Email (optional)", value: g.email, maxLength: 200, onChange: setG(i, "email"), error: errs[`guests[${i}].email`] })
          )
        )
      ),
      guests.length < limits.maxGuests ? el(Button, { variant: "outline", size: "sm", onClick: () => setGuests([...guests, blankGuest()]) }, "Add another guest") : el("div", { className: "vs-muted" }, `Up to ${limits.maxGuests} guests at a time.`),
      el(
        "div",
        { className: "vs-form", style: { marginTop: 16 } },
        el(Input, { label: "Date", type: "date", value: f.date, min: istToday(), max: istDate(limits.maxDaysAhead), onChange: (e) => setF({ ...f, date: e.target.value }), error: errs.date, "data-testid": "pi-date" }),
        el(
          "div",
          { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 } },
          el(Input, { label: "From", type: "time", value: f.from, required: true, onChange: (e) => setF({ ...f, from: e.target.value }), error: errs.from, "data-testid": "pi-from" }),
          el(Input, { label: "Until (optional)", type: "time", value: f.until, onChange: (e) => setF({ ...f, until: e.target.value }), error: errs.until })
        ),
        el(Select, { label: "Reason", value: f.purpose, options: PURPOSES.map(([v, l]) => ({ value: String(v), label: l })), onChange: (e) => setF({ ...f, purpose: e.target.value }) }),
        el(Select, {
          label: "How to tell them",
          value: f.channel,
          options: [
            { value: "whatsapp", label: "I will send it on WhatsApp" },
            { value: "none", label: "Do not message them" }
          ],
          onChange: (e) => setF({ ...f, channel: e.target.value })
        }),
        el("div", { className: "vs-span" }, el(Checkbox, { label: "Also email the invitation to guests who have an email address", checked: f.emailToo, onChange: (e) => setF({ ...f, emailToo: e.target.checked }) })),
        el("div", { className: "vs-span" }, el(Textarea, { label: "Note for the front desk (optional)", value: f.deskNote, maxLength: 300, onChange: (e) => setF({ ...f, deskNote: e.target.value }) }))
      ),
      el(
        "div",
        { style: { display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16, flexWrap: "wrap" } },
        el(Button, { variant: "ghost", onClick: () => navigate("/visitors") }, "Cancel"),
        el(Button, { variant: "primary", loading: busy, onClick: send, "data-testid": "pi-send" }, guests.length > 1 ? `Invite ${guests.length} guests` : "Invite")
      )
    )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* Customer portal: meeting room attendees (door 3)                                            */
/* ---------------------------------------------------------------------------------------- */

export function PortalAttendeesPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams();
  const [data, setData] = React.useState(null);
  const [rows, setRows] = React.useState([]);
  const [missing, setMissing] = React.useState("");
  const [members, setMembers] = React.useState([]);
  const [pick, setPick] = React.useState("");
  const [g, setG] = React.useState(blankGuest());
  const [channel, setChannel] = React.useState("whatsapp");
  const [emailToo, setEmailToo] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [saved, setSaved] = React.useState(null);
  const [errs, setErrs] = React.useState({});
  const fill = (d) => {
    setData(d);
    setRows(d.attendees.map((a) => ({ ...a })));
  };
  React.useEffect(() => {
    unwrap(http.get(`/portal/bookings/${id}/attendees`))
      .then(fill)
      .catch((e) => setMissing(errMsg(e, "This booking was not found.")));
    unwrap(http.get("/portal/visitors/company-members"))
      .then(setMembers)
      .catch(() => setMembers([]));
  }, [id]);
  if (missing)
    return el(
      F,
      null,
      el(PageHeader, { title: "Who is coming", actions: el(Button, { variant: "ghost", onClick: () => navigate("/bookings") }, "My Bookings") }),
      el(EmptyState, { title: "Not available", description: missing })
    );
  if (!data) return el(Spinner, { center: true });
  const b = data.booking;
  const readOnly = !b.isOwner || b.cancelled;
  const named = rows.filter((r) => r.kind !== 3).length;
  const over = rows.length > data.seats;
  const addMember = () => {
    const m = members.find((x) => String(x.userId) === pick);
    if (!m || rows.some((r) => r.memberUserId === m.userId)) return;
    setRows([...rows, { attendeeId: null, kind: 1, memberUserId: m.userId, name: m.name, company: m.company, canRemove: true }]);
    setPick("");
  };
  const addGuest = () => {
    const er = {};
    if (g.name.trim().length < 2) er.name = g.name.trim() ? "A name needs at least 2 characters." : "Name please.";
    if (!/^[6-9]\d{9}$/.test(digitsOnly(g.mobile))) er.mobile = "That is not a valid 10-digit Indian mobile number.";
    else if (rows.some((r) => r.mobile && digitsOnly(r.mobile) === digitsOnly(g.mobile))) er.mobile = "That number is already on this list.";
    if (!g.email.trim()) er.email = "An email address is needed: the invitation is sent there.";
    else if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(g.email.trim())) er.email = "That does not look like an email address.";
    else if (rows.some((r) => r.email && r.email.toLowerCase() === g.email.trim().toLowerCase())) er.email = "That email is already on this list.";
    setErrs(er);
    if (Object.keys(er).length) return;
    const fresh = { attendeeId: null, kind: 2, name: g.name.trim(), mobile: digitsOnly(g.mobile), company: g.company.trim() || null, email: g.email.trim(), canRemove: true };
    // A named guest takes the place of the first "name to follow" seat.
    const at = rows.findIndex((r) => r.kind === 3);
    setRows(at >= 0 ? rows.map((r, j) => (j === at ? fresh : r)) : [...rows, fresh]);
    setG(blankGuest());
  };
  const sameAsLast = async () => {
    try {
      const last = await unwrap(http.get(`/portal/bookings/${id}/attendees/last`));
      const next = [...rows];
      last.forEach((a) => {
        if (a.kind === 1 && next.some((r) => r.memberUserId === a.memberUserId)) return;
        if (a.kind === 2 && next.some((r) => r.mobile && digitsOnly(r.mobile) === digitsOnly(a.mobile))) return;
        next.push({ attendeeId: null, kind: a.kind, memberUserId: a.memberUserId, name: a.name, mobile: a.mobile, company: a.company, email: a.email, canRemove: true });
      });
      setRows(next);
      if (!last.length) toast.info ? toast.info("Your last meeting had no names to copy.") : toast.success("Your last meeting had no names to copy.");
    } catch (e) {
      toast.error(errMsg(e, "Could not copy the last list."));
    }
  };
  const save = async () => {
    setBusy(true);
    try {
      const r = await http.put(`/portal/bookings/${id}/attendees`, {
        attendees: rows.filter((r) => !r.isBooker).map((r) => (r.kind === 3 ? { kind: 3 } : { kind: r.kind, memberUserId: r.memberUserId || null, name: r.name, mobile: r.mobile || null, company: r.company || null, email: r.email || null })),
        channel,
        emailToo
      });
      fill(r.data.data);
      setSaved({ message: r.data.message, links: r.data.data.attendees.filter((a) => a.whatsAppUrl) });
    } catch (e) {
      const first = Object.values(fieldErrs(e))[0];
      toast.error(first || errMsg(e, "Could not save the list."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    F,
    null,
    el(PageHeader, {
      title: "Who is coming",
      description: `${b.roomName}${b.floor ? ", floor " + b.floor : ""} · ${fmtDay(istYmd(b.startUtc))}, ${fmtT(b.startUtc)}–${fmtT(b.endUtc)} · ${b.seats} seats`,
      actions: el(Button, { variant: "ghost", onClick: () => navigate(`/bookings/${b.bookingId}`) }, "Back to the booking")
    }),
    saved
      ? el(
          "div",
          { className: "vs-alert vs-alert--ok", "data-testid": "pa-saved" },
          saved.message,
          saved.links.length
            ? el(
                "div",
                { style: { display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 } },
                saved.links.map((a) => el(Button, { key: a.attendeeId || a.name, size: "sm", variant: "primary", onClick: () => openWhatsApp(a.whatsAppUrl) }, `Send to ${a.name} on WhatsApp`))
              )
            : null
        )
      : null,
    data.warning ? el("div", { className: "vs-alert vs-alert--warn" }, data.warning) : null,
    !saved && over && data.warnOver ? el("div", { className: "vs-alert vs-alert--warn", "data-testid": "pa-over" }, `${named} people for a ${data.seats}-seat room. You can still save; the room may be tight.`) : null,
    readOnly ? el("div", { className: "vs-alert vs-alert--info" }, b.cancelled ? "This booking is cancelled." : `Only ${b.bookedBy}, who made the booking, can change this list.`) : null,
    el(
      "div",
      { className: "vs-panel", "data-testid": "pa-list" },
      el("h3", null, "On the list", el("span", { className: "vs-count", "data-testid": "pa-count" }, `${named} of ${rows.some((r) => r.kind === 3) ? rows.length : data.seats} named`), data.complete ? el(Badge, { tone: "success" }, "Complete") : el(Badge, { tone: "warning" }, "Names to follow")),
      rows.map((r, i) =>
        el(
          "div",
          { className: "vs-row", key: (r.attendeeId || "n") + "-" + i, "data-testid": "pa-row" },
          el(
            "div",
            { className: "vs-row__main" },
            el("div", { className: "vs-row__name" }, r.name, r.isBooker ? el(Badge, { tone: "gold" }, "Booked it") : r.kind === 1 ? el(Badge, { tone: "info" }, "Member") : r.kind === 3 ? el(Badge, { tone: "warning" }, "To follow") : el(Badge, { tone: "neutral" }, "Guest"), r.code ? el("span", { className: "vs-mono vs-muted" }, r.code) : null),
            el("div", { className: "vs-row__sub" }, [r.company, r.mobile, r.stateLabel].filter(Boolean).join(" · "))
          ),
          !readOnly && r.canRemove && !r.isBooker ? el(Button, { size: "sm", variant: "ghost", onClick: () => setRows(rows.filter((_, j) => j !== i)) }, "Remove") : null
        )
      )
    ),
    readOnly
      ? null
      : el(
          "div",
          { className: "vs-panel" },
          el("h3", null, "Add people"),
          members.length
            ? el(
                "div",
                { className: "vs-filters" },
                el(Select, {
                  label: "Someone from your company",
                  value: pick,
                  options: [{ value: "", label: "Choose a colleague" }, ...members.map((m) => ({ value: String(m.userId), label: m.name }))],
                  onChange: (e) => setPick(e.target.value)
                }),
                el(Button, { variant: "outline", disabled: !pick, onClick: addMember }, "Add colleague")
              )
            : null,
          el(
            "div",
            { className: "vs-form" },
            el(Input, { label: "Guest name", value: g.name, maxLength: 120, onChange: (e) => setG({ ...g, name: e.target.value }), error: errs.name, "data-testid": "pa-name" }),
            el(Input, { label: "Mobile number", value: g.mobile, inputMode: "tel", maxLength: 16, onChange: (e) => setG({ ...g, mobile: e.target.value }), error: errs.mobile, "data-testid": "pa-mobile" }),
            el(Input, { label: "Company (optional)", value: g.company, maxLength: 120, onChange: (e) => setG({ ...g, company: e.target.value }) }),
            el(Input, { label: "Email", type: "email", value: g.email, maxLength: 160, onChange: (e) => setG({ ...g, email: e.target.value }), error: errs.email, "data-testid": "pa-email" })
          ),
          el(
            "div",
            { style: { display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" } },
            el(Button, { variant: "outline", onClick: addGuest, "data-testid": "pa-add" }, "Add guest"),
            el(Button, { variant: "ghost", onClick: sameAsLast }, "Same people as last time")
          ),
          el(
            "div",
            { className: "vs-form", style: { marginTop: 16 } },
            el(Select, {
              label: "Tell new guests",
              value: channel,
              options: [
                { value: "whatsapp", label: "I will send it on WhatsApp" },
                { value: "none", label: "Do not message them" }
              ],
              onChange: (e) => setChannel(e.target.value)
            }),
            el("div", { style: { alignSelf: "end" } }, el(Checkbox, { label: "Also email guests who have an email address", checked: emailToo, onChange: (e) => setEmailToo(e.target.checked) }))
          ),
          el(
            "div",
            { style: { display: "flex", justifyContent: "flex-end", marginTop: 16 } },
            el(Button, { variant: "primary", loading: busy, onClick: save, "data-testid": "pa-save" }, "Save the list")
          )
        )
  );
}

/* ---- prompt after a meeting room booking, and the link on the booking page ------------------ */

let promptAsked = false;
export function VisitorAttendeePrompt() {
  const navigate = useNavigate();
  const [p, setP] = React.useState(null);
  React.useEffect(() => {
    // Asked once per page load; the API marks the booking as prompted, so it never shows twice.
    if (promptAsked) return;
    promptAsked = true;
    const t = setTimeout(() => {
      unwrap(http.get("/portal/visitors/attendee-prompt"))
        .then((d) => d && setP(d))
        .catch(() => {});
    }, 2500);
    return () => clearTimeout(t);
  }, []);
  if (!p) return null;
  return el(
    Modal,
    {
      open: true,
      title: "Who is coming to your meeting?",
      onClose: () => setP(null),
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: () => setP(null) }, "Later"),
        el(Button, { variant: "primary", onClick: () => (setP(null), navigate(`/bookings/${p.bookingId}/attendees`)), "data-testid": "vs-prompt-go" }, "Add names")
      )
    },
    el("p", { "data-testid": "vs-attendee-prompt" }, `${p.roomName}, ${fmtDay(istYmd(p.startUtc))} at ${fmtT(p.startUtc)}. Give the front desk the names of your guests and they are let in without waiting. Colleagues from your company can be added too.`)
  );
}

export function VisitorAttendeeLink({ bookingId }) {
  const [info, setInfo] = React.useState(null);
  React.useEffect(() => {
    let live = true;
    // Only meeting room bookings have a list; anything else answers an error and nothing is shown.
    unwrap(http.get(`/portal/bookings/${bookingId}/attendees`))
      .then((d) => live && setInfo(d))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [bookingId]);
  if (!info) return null;
  return X.jsxs("div", {
    "data-testid": "bd-attendees",
    style: { display: "flex", justifyContent: "space-between", gap: 16, padding: "10px 0", borderBottom: "1px solid var(--border-subtle, rgba(127,127,127,.18))", flexWrap: "wrap" },
    children: [
      X.jsx("div", { style: { color: "var(--text-secondary)", fontSize: "var(--font-size-sm)" }, children: "Who is coming" }),
      X.jsxs("div", {
        style: { fontWeight: 600, textAlign: "right" },
        children: [`${info.named} of ${info.seats} named `, X.jsx(Link, { to: `/bookings/${bookingId}/attendees`, children: info.booking.isOwner && !info.booking.cancelled ? "Change" : "View" })]
      })
    ]
  });
}
