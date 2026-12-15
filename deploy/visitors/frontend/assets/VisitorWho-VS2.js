/**
 * Who is coming (15 Dec 2026, kit deploy/visitors) - the step between "Pick a room" and "Review & pay" in the
 * customer's meeting room booking (BookWorkspacePage-MB2.js renders it inside its own card, with the Back link).
 *
 * Nothing is saved while the member is on this step: the rows live in the booking page's state, so Back from
 * Review & pay and Change dates keep them. "Continue to payment" only checks the rows
 * (POST /api/portal/visitors/attendees/check). At payment the page holds the room and calls saveAttendeeDraft(),
 * which puts the names on the PENDING booking (PUT /api/portal/bookings/{id}/attendees). Visitor records and
 * invitations are created by the API only when the booking is confirmed (wallet or pay later).
 *
 * Rows: the member booking (fixed), colleagues from the same company (no contact details, no visitor record), guests
 * (full name, mobile and email required, company optional). With "I don't know everyone yet" a guest row left empty
 * is kept as "Guest N - name to follow". The headcount never changes a price.
 * Hand-maintained chunk; bump its revision in sw.js when it changes.
 */
import {
  r as React,
  A as ApiError,
  j as X,
  p as Button,
  I as Input,
  F as Select,
  D as unwrap,
  E as http
} from "./index-DI5X4c9f.js";
import { B as Badge } from "./Badge-BU5iAxex.js";
import { C as Checkbox } from "./Checkbox-CO1-Cn20.js";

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

const CSS = `
.wc-sub{color:var(--text-secondary);font-size:var(--font-size-sm);margin:0 0 var(--space-3)}
.wc-count{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:var(--space-2);font-weight:600}
.wc-list{border:1px solid var(--border-subtle);border-radius:var(--radius-md);margin-bottom:var(--space-3)}
.wc-row{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-bottom:1px solid var(--border-subtle)}
.wc-row:last-child{border-bottom:0}
.wc-row__main{flex:1;min-width:0}
.wc-row__name{font-weight:600;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.wc-row__sub{color:var(--text-muted);font-size:var(--font-size-xs)}
.wc-fields{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
@media (max-width:900px){.wc-fields{grid-template-columns:1fr 1fr}}
@media (max-width:520px){.wc-fields{grid-template-columns:1fr}}
.wc-x{background:none;border:0;color:var(--text-muted);font-size:20px;line-height:1;cursor:pointer;padding:4px 6px;border-radius:var(--radius-sm)}
.wc-x:hover{color:var(--color-danger);background:var(--surface-hover, rgba(127,127,127,.12))}
.wc-adds{display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;margin-bottom:var(--space-3)}
.wc-warn{background:var(--color-warning-subtle, rgba(201,162,39,.12));border:1px solid var(--color-warning);border-radius:var(--radius-md);padding:8px 12px;font-size:var(--font-size-sm);margin-bottom:var(--space-3)}
.wc-err{color:var(--color-danger);font-size:var(--font-size-sm);margin-bottom:var(--space-2)}
.wc-foot{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;border-top:1px solid var(--border-subtle);padding-top:var(--space-3)}
`;
function useCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-visitor-who-css")) return;
    const s = document.createElement("style");
    s.id = "rg-visitor-who-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

let seq = 0;
const key = () => "w" + ++seq + "-" + Date.now();
const blankGuest = () => ({ key: key(), kind: 2, name: "", mobile: "", email: "", company: "" });
const isBlank = (r) => r.kind === 2 && !(r.name || "").trim() && !(r.mobile || "").trim() && !(r.email || "").trim() && !(r.company || "").trim();
const hasName = (r) => r.kind === 1 || (r.kind === 2 && !isBlank(r));

/** The value kept by the booking page: { rows, unknown }. */
export const emptyWho = () => ({ rows: [], unknown: false });

function payloadOf(value) {
  const sent = [];
  const body = [];
  (value.rows || []).forEach((r) => {
    if (r.kind === 1) {
      sent.push(r.key);
      body.push({ kind: 1, memberUserId: r.memberUserId });
    } else if (isBlank(r)) {
      if (value.unknown) {
        sent.push(r.key);
        body.push({ kind: 3 });
      }
    } else {
      sent.push(r.key);
      body.push({ kind: 2, name: (r.name || "").trim(), mobile: (r.mobile || "").trim(), email: (r.email || "").trim(), company: (r.company || "").trim() || null });
    }
  });
  return { sent, body };
}

/** At payment: the names go on the PENDING booking. Nothing is created or sent until it is confirmed. */
export async function saveAttendeeDraft(bookingId, value) {
  const { body } = payloadOf(value || emptyWho());
  await http.put(`/portal/bookings/${bookingId}/attendees`, { attendees: body, channel: "whatsapp", emailToo: true, unknown: !!(value && value.unknown) });
}

export function WhoIsComing({ room, startUtc, value, onChange, onContinue }) {
  useCss();
  const [setup, setSetup] = React.useState(null);
  const [pick, setPick] = React.useState("");
  const [errs, setErrs] = React.useState({});
  const [topErr, setTopErr] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const v = value || emptyWho();
  const set = (next) => onChange({ ...v, ...next });

  React.useEffect(() => {
    let live = true;
    const q = room && startUtc ? `?workspaceId=${room.workspaceId}&startUtc=${encodeURIComponent(startUtc)}` : "";
    unwrap(http.get("/portal/visitors/attendee-setup" + q))
      .then((d) => {
        if (!live) return;
        setSetup(d);
        // A retry of the same room and time: the names typed last time are offered back (kept on that booking).
        if ((!value || !value.rows.length) && d.draft && d.draft.length) {
          const rows = d.draft.map((a) =>
            a.kind === 1
              ? { key: key(), kind: 1, memberUserId: a.memberUserId, name: a.name, company: a.company }
              : a.kind === 3
                ? blankGuest()
                : { key: key(), kind: 2, name: a.name || "", mobile: a.mobile || "", email: a.email || "", company: a.company || "" }
          );
          onChange({ rows, unknown: d.draft.some((a) => a.kind === 3) });
        }
      })
      .catch(() => live && setSetup({ requiredToPay: "soft", warnOverSeats: true, bookerName: "You", members: [], draft: [] }));
    return () => {
      live = false;
    };
  }, [room && room.workspaceId, startUtc]);

  if (!setup) return el("p", { className: "wc-sub" }, "Loading…");
  const seats = Math.max(1, (room && room.capacity) || 1);
  const rule = setup.requiredToPay || "soft";
  const rows = v.rows || [];
  const named = 1 + rows.filter(hasName).length;
  const listed = 1 + rows.filter((r) => r.kind === 1 || !isBlank(r) || v.unknown).length;
  const beyond = named - 1;
  const canGo = rule === "off" || beyond > 0 || (rule === "soft" && v.unknown);
  const free = (setup.members || []).filter((m) => !rows.some((r) => r.kind === 1 && r.memberUserId === m.userId));
  const over = setup.warnOverSeats && listed > seats;

  const update = (k, patch) => {
    set({ rows: rows.map((r) => (r.key === k ? { ...r, ...patch } : r)) });
    if (errs[k]) setErrs({ ...errs, [k]: undefined });
    setTopErr("");
  };
  const remove = (k) => {
    set({ rows: rows.filter((r) => r.key !== k) });
    setTopErr("");
  };
  const addMember = (id) => {
    const m = free.find((x) => String(x.userId) === String(id));
    if (m) set({ rows: [...rows, { key: key(), kind: 1, memberUserId: m.userId, name: m.name, company: m.company }] });
    setPick("");
  };
  const go = async () => {
    setTopErr("");
    const { sent, body } = payloadOf(v);
    setBusy(true);
    try {
      await unwrap(http.post("/portal/visitors/attendees/check", { attendees: body, unknown: !!v.unknown, workspaceId: room ? room.workspaceId : null }));
      setErrs({});
      onContinue();
    } catch (e) {
      const list = e instanceof ApiError && e.response && Array.isArray(e.response.errors) ? e.response.errors : [];
      const next = {};
      let top = "";
      list.forEach((x) => {
        const m = /^attendees\[(\d+)\](?:\.(\w+))?$/i.exec((x && x.field) || "");
        if (m && sent[+m[1]]) {
          const k = sent[+m[1]];
          next[k] = { ...(next[k] || {}), [m[2] ? m[2].toLowerCase() : "row"]: x.message };
        } else if (x && x.message) top = top || x.message;
      });
      setErrs(next);
      setTopErr(top || (Object.keys(next).length ? "Please check the rows marked below." : e instanceof ApiError && e.message ? e.message : "Could not check the list."));
    } finally {
      setBusy(false);
    }
  };

  let guestNo = 1;
  return el(
    "div",
    { "data-testid": "who-step" },
    el("p", { className: "wc-sub", "data-testid": "who-room" }, `${room ? room.workspaceName : "Meeting room"} · seats ${seats}`),
    el(
      "div",
      { className: "wc-count" },
      el("span", { "data-testid": "who-count" }, `${named} of ${seats} named`),
      rows.some((r) => r.kind === 2 && isBlank(r)) && v.unknown ? el(Badge, { tone: "warning" }, "Some names to follow") : null
    ),
    over
      ? el("div", { className: "wc-warn", "data-testid": "who-over" }, `${listed} people for a ${seats}-seat room. That is fine if you are bringing chairs: the list still saves and the front desk is told.`)
      : null,
    topErr ? el("div", { className: "wc-err", "data-testid": "who-error" }, topErr) : null,
    el(
      "div",
      { className: "wc-list", "data-testid": "who-list" },
      el(
        "div",
        { className: "wc-row", "data-testid": "who-booker" },
        el("div", { className: "wc-row__main" }, el("div", { className: "wc-row__name" }, setup.bookerName, el(Badge, { tone: "gold" }, "Booking")), el("div", { className: "wc-row__sub" }, setup.bookerCompany || "You"))
      ),
      rows.map((r) => {
        guestNo++;
        const er = errs[r.key] || {};
        if (r.kind === 1)
          return el(
            "div",
            { className: "wc-row", key: r.key, "data-testid": "who-member" },
            el("div", { className: "wc-row__main" }, el("div", { className: "wc-row__name" }, r.name, el(Badge, { tone: "info" }, "Member")), el("div", { className: "wc-row__sub" }, er.row || "From your company · already allowed in")),
            el("button", { type: "button", className: "wc-x", "aria-label": `Remove ${r.name}`, onClick: () => remove(r.key), "data-testid": "who-remove" }, "×")
          );
        const ph = isBlank(r) && v.unknown ? `Guest ${guestNo} — name to follow` : "Full name";
        return el(
          "div",
          { className: "wc-row", key: r.key, "data-testid": "who-guest" },
          el(
            "div",
            { className: "wc-row__main" },
            el(
              "div",
              { className: "wc-fields" },
              el(Input, { label: "Full name", placeholder: ph, value: r.name, maxLength: 120, error: er.name, onChange: (e) => update(r.key, { name: e.target.value }), "data-testid": "who-name" }),
              el(Input, { label: "Mobile number", value: r.mobile, inputMode: "tel", maxLength: 16, error: er.mobile, onChange: (e) => update(r.key, { mobile: e.target.value }), "data-testid": "who-mobile" }),
              el(Input, { label: "Email", type: "email", value: r.email, maxLength: 160, error: er.email, onChange: (e) => update(r.key, { email: e.target.value }), "data-testid": "who-email" }),
              el(Input, { label: "Company (optional)", value: r.company, maxLength: 120, onChange: (e) => update(r.key, { company: e.target.value }) })
            )
          ),
          el("button", { type: "button", className: "wc-x", "aria-label": "Remove this guest", onClick: () => remove(r.key), "data-testid": "who-remove" }, "×")
        );
      })
    ),
    el(
      "div",
      { className: "wc-adds" },
      free.length
        ? el(Select, {
            label: "+ Add someone from my company",
            value: pick,
            options: [{ value: "", label: "Choose a colleague" }, ...free.map((m) => ({ value: String(m.userId), label: m.name }))],
            onChange: (e) => addMember(e.target.value),
            "data-testid": "who-pick"
          })
        : null,
      el(Button, { variant: "outline", onClick: () => set({ rows: [...rows, blankGuest()] }), "data-testid": "who-add-guest" }, "+ Add a guest")
    ),
    el(
      "div",
      { className: "wc-foot" },
      rule === "off"
        ? el("span", { className: "wc-row__sub" }, "Names are optional. You can add them later from the booking.")
        : el(Checkbox, {
            label: "I don't know everyone yet",
            checked: !!v.unknown,
            onChange: (e) => set({ unknown: e.target.checked }),
            "data-testid": "who-unknown"
          }),
      el(Button, { variant: "primary", disabled: !canGo || busy, loading: busy, onClick: go, "data-testid": "who-continue" }, "Continue to payment")
    ),
    !canGo
      ? el("p", { className: "wc-row__sub", style: { marginTop: 8 } }, rule === "hard" ? "Name at least one person besides you." : "Name at least one person besides you, or tick \"I don't know everyone yet\".")
      : null
  );
}
