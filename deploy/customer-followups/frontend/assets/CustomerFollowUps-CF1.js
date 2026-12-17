/**
 * Customer follow-ups on CRM -> Follow-ups (16 Dec 2026, kit deploy/customer-followups).
 *
 * Admin -> Customers -> "Follow-ups" opens /admin/crm/follow-ups?customer=<id>. This chunk gives that page:
 *   useCustomerFollowUps(scope)  the selected customer (from ?customer=, kept in sessionStorage so it survives
 *                                moving about the admin) and the customer follow-ups for the board columns
 *   CustomerFollowUpsSection     pick / change / clear the customer; their details, Add follow-up, what is
 *                                pending (with Done), what was done, and any old CRM lead of theirs (read only)
 *   CustomerFuCard               a customer follow-up card for the Overdue / Today / Next 7 days columns
 *   CustomerDoneDialog           mark a customer follow-up done (outcome, note, optional next one)
 *
 * Customer follow-ups are their own list (/api/crm/customer-follow-ups, table TRN_CrmCustomerFollowUp), not leads:
 * a customer never shows in Leads, Pipeline or the CRM reports. The CSS classes are CrmPages-CRM1.js's (crm-*),
 * which the page injects before this renders. Hand-maintained chunk: bump its revision in sw.js when it changes.
 */
import {
  a as useToast,
  r as React,
  A as ApiError,
  j as X,
  p as Button,
  I as Input,
  F as Select,
  D as unwrap,
  E as http,
  u as useNavigate,
  g as Link,
  G as Spinner
} from "./index-DI5X4c9f.js";
import { B as Badge } from "./Badge-BU5iAxex.js";
import { C as Card } from "./Card-CNXipofE.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";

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

const IST = "Asia/Kolkata";
const fmtDT = (u) =>
  u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(u)) : "—";
const fmtD = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", year: "numeric" }).format(new Date(u)) : "—");
const fromIstInput = (v) => (v ? new Date(v + ":00+05:30").toISOString() : null);
const istTodayInput = (days, hh) => {
  const d = new Date(Date.now() + 330 * 60000 + days * 864e5);
  return d.toISOString().slice(0, 10) + "T" + (hh || "10:00");
};
const mins = (m) => {
  if (m == null) return "";
  if (m < 60) return `${m} min`;
  if (m < 1440) return `${Math.floor(m / 60)} h ${m % 60 ? (m % 60) + " min" : ""}`.trim();
  const d = Math.floor(m / 1440);
  return `${d} day${d === 1 ? "" : "s"}`;
};
const errMsg = (e, fallback) => (e instanceof ApiError ? e.message : fallback);
const MUTED = { color: "var(--text-muted)", fontSize: "var(--font-size-xs)" };
const STATUS = { 1: ["Active", "success"], 2: ["Inactive", "neutral"], 3: ["Locked", "danger"], 4: ["Pending verification", "warning"] };
const KINDS = [{ value: "call", label: "Call" }, { value: "email", label: "Email" }];
const OUTCOMES = [
  { value: "spoke", label: "Spoke to them" },
  { value: "no-answer", label: "No answer" },
  { value: "left-message", label: "Left a message" },
  { value: "sent-email", label: "Sent an email" },
  { value: "other", label: "Other" }
];
const KEY = "rg.crm.fu.customer";
const PATH = "/admin/crm/follow-ups";

const urlCustomer = () => {
  const v = new URLSearchParams(window.location.search).get("customer");
  return v && /^\d+$/.test(v) ? Number(v) : null;
};

/* The page re-renders on every location change (it calls useNavigate), so the URL is read on each render. */
export function useCustomerFollowUps(scope) {
  const navigate = useNavigate();
  const toast = useToast();
  const customerId = urlCustomer();
  const [board, setBoard] = React.useState(null);
  const [tick, setTick] = React.useState(0);

  React.useEffect(() => {
    // Opened from the menu with no customer: carry on with the one chosen earlier in this tab.
    if (customerId == null) {
      const saved = sessionStorage.getItem(KEY);
      if (saved && /^\d+$/.test(saved)) navigate(`${PATH}?customer=${saved}`, { replace: true });
    } else sessionStorage.setItem(KEY, String(customerId));
  }, [customerId]);

  React.useEffect(() => {
    let live = true;
    unwrap(http.get("/crm/customer-follow-ups/board", { params: { scope } }))
      .then((b) => live && setBoard(b))
      .catch((e) => {
        if (!live) return;
        setBoard({ overdue: [], today: [], week: [] });
        toast.error(errMsg(e, "Could not load the customer follow-ups."));
      });
    return () => {
      live = false;
    };
  }, [scope, tick]);

  const select = (id) => {
    if (id == null) {
      sessionStorage.removeItem(KEY);
      navigate(PATH, { replace: true });
    } else navigate(`${PATH}?customer=${id}`);
  };
  return { customerId, select, board, tick, reload: () => setTick((t) => t + 1) };
}

/* Board numbers for the page's stat cards: due today counts what fell due earlier today too, as the lead board does. */
const istDay = (u) => new Date(new Date(u).getTime() + 330 * 60000).toISOString().slice(0, 10);
export function customerBoardStats(board) {
  const b = board || { overdue: [], today: [], week: [] };
  const today = istDay(Date.now());
  const dueToday = [...b.overdue.filter((f) => istDay(f.dueUtc) === today), ...b.today];
  return {
    overdue: b.overdue.length,
    oldestLate: b.overdue.reduce((m, f) => Math.max(m, f.lateMinutes || 0), 0) || null,
    dueToday: dueToday.length,
    calls: dueToday.filter((f) => f.kind !== "email").length,
    emails: dueToday.filter((f) => f.kind === "email").length,
    next7: b.today.length + b.week.length
  };
}

function useAction(onDone) {
  const toast = useToast();
  const [busy, setBusy] = React.useState(false);
  const run = async (fn, ok) => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast.success(ok);
      onDone && onDone(r);
      return r;
    } catch (e) {
      toast.error(errMsg(e, "That did not work."));
      return null;
    } finally {
      setBusy(false);
    }
  };
  return [busy, run];
}

/* ------------------------------------------------------------------------------------------ */

function CustomerPicker({ onPick, autoFocus }) {
  const [q, setQ] = React.useState("");
  const [list, setList] = React.useState(null);
  React.useEffect(() => {
    const term = q.trim();
    if (term.length < 2) {
      setList(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      unwrap(http.get("/crm/customer-follow-ups/customers", { params: { search: term } }))
        .then((r) => live && setList(r))
        .catch(() => live && setList([]));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q]);
  return el(
    "div",
    { className: "cfu-pick" },
    el(Input, { label: "Customer", placeholder: "Type a name, email, mobile or company", value: q, autoFocus, onChange: (e) => setQ(e.target.value), "data-testid": "cfu-search" }),
    list &&
      el(
        "ul",
        { className: "crm-rowlist cfu-picklist" },
        list.length
          ? list.map((c) =>
              el(
                "li",
                { key: c.customerId },
                el("button", { type: "button", className: "cfu-pickbtn", onClick: () => onPick(c.customerId) }, el("b", null, c.fullName), el("span", { style: MUTED }, [c.company, c.email, c.mobile].filter(Boolean).join(" · ")))
              )
            )
          : el("li", { style: MUTED }, "No customer matches.")
      )
  );
}

const CSS = `
.cfu-pick{max-width:520px}
.cfu-picklist{margin-top:6px;max-height:260px;overflow:auto}
.cfu-pickbtn{all:unset;cursor:pointer;display:flex;flex-direction:column;gap:2px;width:100%;padding:4px 2px}
.cfu-pickbtn:hover b{text-decoration:underline}
.cfu-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.cfu-name{font-size:var(--font-size-lg,1.125rem);font-weight:700;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.cfu-links{display:flex;gap:8px;flex-wrap:wrap}
.cfu-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;margin-top:12px}
@media (max-width:1000px){.cfu-grid{grid-template-columns:1fr}}
.cfu-add{display:grid;grid-template-columns:minmax(0,1fr) 140px;gap:10px}
.cfu-item{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}
.cfu-tag{display:inline-block;font-size:var(--font-size-xs);border:1px solid var(--border-color,#ddd);border-radius:999px;padding:0 8px;margin-left:6px;color:var(--text-muted)}
.cfu-cust{border-left:3px solid var(--color-primary,#555)}
`;
function useCfuCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-cfu-css")) return;
    const s = document.createElement("style");
    s.id = "rg-cfu-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

/* ------------------------------------------------------------------------------------------ */

export function CustomerFollowUpsSection({ cfu, opt }) {
  useCfuCss();
  const toast = useToast();
  const navigate = useNavigate();
  const me = opt?.me;
  const team = opt?.team || [];
  const [data, setData] = React.useState(null);
  const [missing, setMissing] = React.useState(false);
  const [changing, setChanging] = React.useState(false);
  const [at, setAt] = React.useState(istTodayInput(1, "10:00"));
  const [what, setWhat] = React.useState("");
  const [kind, setKind] = React.useState("call");
  const [owner, setOwner] = React.useState("");
  const [dlg, setDlg] = React.useState(null);
  const [busy, run] = useAction((r) => {
    if (r) {
      setData(r);
      setWhat("");
      cfu.reload();
    }
  });
  const id = cfu.customerId;
  const shown = React.useRef(null);

  React.useEffect(() => {
    // A new customer starts blank; a board change (Done on a card) just refreshes the one shown.
    if (shown.current !== id) {
      shown.current = id;
      setChanging(false);
      setData(null);
      setMissing(false);
    }
    if (id == null) return;
    let live = true;
    unwrap(http.get(`/crm/customer-follow-ups/customers/${id}`))
      .then((r) => live && setData(r))
      .catch((e) => {
        if (!live) return;
        setMissing(true);
        toast.error(errMsg(e, "Could not load that customer."));
      });
    return () => {
      live = false;
    };
  }, [id, cfu.tick]);

  if (id == null || changing)
    return el(
      Card,
      { title: "A customer's follow-ups" },
      el("p", { style: { ...MUTED, marginTop: 0 } }, "Choose a customer to see and add their follow-ups. Or use Follow-ups on a customer in Admin → Customers."),
      el(CustomerPicker, { onPick: (cid) => (cid === id ? setChanging(false) : cfu.select(cid)), autoFocus: changing }),
      changing && el("div", { style: { marginTop: 8 } }, el(Button, { size: "sm", variant: "ghost", onClick: () => setChanging(false) }, "Cancel"))
    );

  if (missing)
    return el(
      Card,
      { title: "A customer's follow-ups" },
      el("p", null, "That customer could not be found."),
      el(Button, { size: "sm", variant: "outline", onClick: () => cfu.select(null) }, "Choose another customer")
    );

  if (!data) return el(Card, null, el(Spinner, { center: true }));

  const c = data.customer;
  const st = STATUS[c.status] || ["Unknown", "neutral"];
  const canMark = (f) => me?.canEdit && (!f.ownerUserId || f.ownerUserId === me.userId || me.canAssign);
  const add = () =>
    run(
      () => unwrap(http.post(`/crm/customer-follow-ups/customers/${c.customerId}`, { dueUtc: fromIstInput(at), whatToDo: what, kind, ownerUserId: owner ? Number(owner) : null })),
      "Follow-up set."
    );

  return el(
    "div",
    { "data-testid": "cfu-section" },
    el(
      Card,
      null,
      el(
        "div",
        { className: "cfu-head" },
        el(
          "div",
          null,
          el("div", { className: "cfu-name" }, el("span", { "data-testid": "cfu-name" }, c.fullName), el(Badge, { tone: st[1] }, st[0]), el("span", { className: "cfu-tag" }, "Customer")),
          el("div", { style: MUTED }, [c.company, c.email, c.mobile].filter(Boolean).join(" · ")),
          el("div", { style: MUTED }, "Customer since " + fmtD(c.customerSince))
        ),
        el(
          "div",
          { className: "cfu-links" },
          el(Button, { size: "sm", variant: "outline", onClick: () => navigate(`/admin/customers/${c.customerId}`) }, "Back to customer"),
          el(Button, { size: "sm", variant: "ghost", onClick: () => navigate("/admin/customers") }, "Back to Customers"),
          el(Button, { size: "sm", variant: "ghost", onClick: () => setChanging(true) }, "Change customer"),
          el(Button, { size: "sm", variant: "ghost", onClick: () => cfu.select(null) }, "Clear")
        )
      )
    ),
    el(
      "div",
      { className: "cfu-grid" },
      el(
        Card,
        { title: `Pending for ${c.fullName} (${data.pending.length})` },
        data.pending.length
          ? el(
              "ul",
              { className: "crm-rowlist" },
              data.pending.map((f) =>
                el(
                  "li",
                  { key: f.customerFollowUpId, className: "cfu-item", "data-testid": "cfu-pending" },
                  el(
                    "div",
                    { className: "crm-grow" },
                    el("div", null, el("b", { className: f.isOverdue ? "crm-red" : "" }, fmtDT(f.dueUtc)), el("span", { className: "cfu-tag" }, f.kind === "email" ? "Email" : "Call"), f.isOverdue && f.lateMinutes ? el("span", { className: "crm-red", style: { fontSize: "var(--font-size-xs)" } }, ` · ${mins(f.lateMinutes)} late`) : null),
                    el("div", null, f.whatToDo),
                    el("div", { style: MUTED }, f.ownerName ? "Owner: " + f.ownerName : "Unassigned", f.createdByName ? ` · set by ${f.createdByName}` : "")
                  ),
                  canMark(f) && el(Button, { size: "sm", variant: "primary", onClick: () => setDlg(f) }, "Done")
                )
              )
            )
          : el("p", { style: MUTED }, "Nothing pending for this customer."),
        me?.canEdit &&
          el(
            "div",
            { className: "form-stack", style: { marginTop: 14 } },
            el("div", { className: "crm-section-title" }, "Add a follow-up"),
            el("div", { className: "cfu-add" }, el(Input, { label: "When", type: "datetime-local", required: true, value: at, onChange: (e) => setAt(e.target.value), "data-testid": "cfu-when" }), el(Select, { label: "By", value: kind, options: KINDS, onChange: (e) => setKind(e.target.value) })),
            el(Input, { label: "What to do", required: true, maxLength: 500, value: what, placeholder: "e.g. Call about renewing the cabin from January", onChange: (e) => setWhat(e.target.value), "data-testid": "cfu-what" }),
            me.canAssign &&
              el(Select, {
                label: "Owner",
                value: owner,
                options: [{ value: "", label: "Me" }, ...team.filter((t) => t.userId !== me.userId).map((t) => ({ value: String(t.userId), label: t.name }))],
                onChange: (e) => setOwner(e.target.value)
              }),
            el("div", null, el(Button, { variant: "primary", loading: busy, disabled: !at || !what.trim(), onClick: add, "data-testid": "cfu-add" }, "Add follow-up"))
          )
      ),
      el(
        Card,
        { title: `Done (${data.done.length})` },
        data.done.length
          ? el(
              "ul",
              { className: "crm-rowlist" },
              data.done.map((f) =>
                el(
                  "li",
                  { key: f.customerFollowUpId, className: "cfu-item", "data-testid": "cfu-done" },
                  el(
                    "div",
                    { className: "crm-grow" },
                    el("div", null, el("b", null, f.outcome || "Done"), el("span", { className: "cfu-tag" }, f.kind === "email" ? "Email" : "Call")),
                    el("div", null, f.whatToDo),
                    el("div", { style: MUTED }, `Due ${fmtDT(f.dueUtc)} · done ${fmtDT(f.doneUtc)}${f.doneByName ? " by " + f.doneByName : ""}`)
                  )
                )
              )
            )
          : el("p", { style: MUTED }, "No follow-up done yet."),
        data.leads.length > 0 &&
          el(
            F,
            null,
            el("div", { className: "crm-section-title", style: { marginTop: 14 } }, "Before they were a customer (CRM lead)"),
            el(
              "ul",
              { className: "crm-rowlist" },
              data.leads.map((l) =>
                el(
                  "li",
                  { key: l.leadId, style: { display: "block" }, "data-testid": "cfu-lead" },
                  el("div", null, el(Link, { to: `/admin/crm/leads/${l.leadId}` }, `${l.leadNumber} · ${l.leadName}`), el("span", { className: "cfu-tag" }, l.statusName)),
                  l.followUps.length
                    ? l.followUps.map((x, i) => el("div", { key: i, style: MUTED }, `${fmtDT(x.dueUtc)} · ${x.whatToDo}${x.isDone ? " — " + (x.outcome || "done") : " — pending"}`))
                    : el("div", { style: MUTED }, "No follow-ups on this lead.")
                )
              )
            )
          )
      )
    ),
    dlg && el(CustomerDoneDialog, { followUp: dlg, onClose: () => setDlg(null), onDone: (r) => { setDlg(null); if (r) { setData(r); cfu.reload(); } } })
  );
}

/* ------------------------------------------------------------------------------------------ */

export function CustomerFuCard({ f, me, onOpen, onDone }) {
  const canMark = me?.canEdit && (!f.ownerUserId || f.ownerUserId === me.userId || me.canAssign);
  return el(
    "div",
    { className: "crm-fucard cfu-cust" + (f.isOverdue ? " crm-fucard--late" : ""), "data-testid": "cfu-card" },
    el(
      "div",
      { style: { display: "flex", justifyContent: "space-between", gap: 8 } },
      el("a", { href: `${PATH}?customer=${f.customerId}`, style: { fontWeight: 700, color: "inherit" }, onClick: (e) => { e.preventDefault(); onOpen(f.customerId); } }, f.customerName),
      el("span", { className: f.isOverdue ? "crm-red" : "", style: { fontSize: "var(--font-size-xs)", whiteSpace: "nowrap" } }, fmtDT(f.dueUtc))
    ),
    el("div", { style: MUTED }, "Customer", f.company ? " · " + f.company : ""),
    el("p", { style: { margin: "6px 0" } }, f.whatToDo),
    el(
      "div",
      { style: { display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 } },
      el("span", { style: MUTED }, f.ownerName ? "Owner: " + f.ownerName : el("span", { className: "crm-red" }, "Unassigned"), f.isOverdue && f.lateMinutes ? ` · ${mins(f.lateMinutes)} late` : ""),
      canMark ? el(Button, { size: "sm", variant: "primary", onClick: () => onDone(f) }, "Done") : null
    )
  );
}

export function CustomerDoneDialog({ followUp, onClose, onDone }) {
  const [outcome, setOutcome] = React.useState("");
  const [note, setNote] = React.useState("");
  const [next, setNext] = React.useState(false);
  const [at, setAt] = React.useState(istTodayInput(2, "10:00"));
  const [what, setWhat] = React.useState("");
  const [kind, setKind] = React.useState("call");
  const [busy, run] = useAction(onDone);
  const ok = outcome && (!next || (at && what.trim()));
  return el(
    Modal,
    {
      open: true,
      title: `Done: ${followUp.customerName}`,
      onClose: () => busy || onClose(),
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", disabled: busy, onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: "primary",
            loading: busy,
            disabled: !ok,
            onClick: () =>
              run(
                () => unwrap(http.post(`/crm/customer-follow-ups/${followUp.customerFollowUpId}/done`, { outcome, note: note || null, next: next ? { dueUtc: fromIstInput(at), whatToDo: what, kind } : null })),
                next ? "Done. The next follow-up is set." : "Marked as done."
              )
          },
          "Mark as done"
        )
      )
    },
    el(
      "div",
      { className: "form-stack crm-mid" },
      el("div", { style: MUTED }, followUp.whatToDo),
      el("div", { className: "crm-section-title" }, "What happened?"),
      el("div", { className: "crm-chips" }, OUTCOMES.map((o) => el("button", { key: o.value, type: "button", className: "crm-chip" + (outcome === o.value ? " crm-chip--on" : ""), onClick: () => setOutcome(o.value) }, o.label))),
      el(Input, { label: "Note (optional)", value: note, maxLength: 400, onChange: (e) => setNote(e.target.value) }),
      el("div", { className: "crm-section-title" }, "And next?"),
      el(
        "div",
        { className: "crm-toggle" },
        el("button", { type: "button", className: !next ? "on" : "", onClick: () => setNext(false) }, "Nothing more for now"),
        el("button", { type: "button", className: next ? "on" : "", onClick: () => setNext(true) }, "Set the next follow-up")
      ),
      next &&
        el(
          F,
          null,
          el("div", { className: "crm-grid2" }, el(Input, { label: "When", type: "datetime-local", required: true, value: at, onChange: (e) => setAt(e.target.value) }), el(Select, { label: "By", value: kind, options: KINDS, onChange: (e) => setKind(e.target.value) })),
          el(Input, { label: "What to do", required: true, maxLength: 500, value: what, onChange: (e) => setWhat(e.target.value) })
        )
    )
  );
}
