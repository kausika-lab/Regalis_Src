/**
 * Admin -> Billing & Finance -> MONEY OUT: the connected purchase workflow (deploy/purchase-workflow, Dec 2026).
 *
 *   AdminSupplierDetailPage     /admin/billing/suppliers/:id        one supplier: its POs, bills, payments, totals
 *   AdminPurchaseDashboardPage  /admin/billing/purchase-dashboard   POs, bills, paid, outstanding, expenses, overdue
 *   PoStatusBadge / usePoBillingMap      PO list: one status, Partially / Fully Billed once bills exist
 *   usePoBillingDetail / PoBillingPanel  PO detail: billed against the PO, what is left, its bills, its history
 *   EmailPoButton                PO detail: email the PO PDF to the supplier (an approved PO is then marked Sent)
 *   ExpenseExtras / useExpenseExtras / saveExpenseExtras   expense form: vendor typed by hand, GST, payment reference
 *   ExpenseReportButton          Expenses: totals by category, vendor and month for a date / category / vendor filter
 *   receiptPdf / billPdf / newPaymentKey   used by the patched BillingPayables-BF1.js
 *
 * API: /api/purchase-workflow/* (PurchaseWorkflowController). Partial billing is tracked BY AMOUNT against the
 * PO's value before TDS; every bill that is not cancelled counts. The server enforces it (also on the old screens).
 * Hand-maintained (this repo ships the built SPA): index-DI5X4c9f.js lazy-loads the two pages by name and the
 * PO, payables and expenses chunks import the rest (deploy/purchase-workflow/frontend/apply.mjs).
 */
import {
  React, e, Button, Select, Input, Modal, PageHeader, EmptyState, Spinner, useToast, usePermission, useNavigate, useParams,
  api, money, fmtDate, fmtDateTime, StatCard, Tabs, Table, Crumbs, pill, useStyles, useLoad, errorText, istToday, IconDownload
} from "./BillingShared-BF1.js";
import { B as Badge } from "./Badge-BU5iAxex.js";

const PW = "/purchase-workflow";
const PO_ROUTE = "/admin/billing/purchase-orders";
const BILL_ROUTE = "/admin/billing/purchase-bills";

const STYLE_ID = "pw-styles";
const STYLES = `
.pw-head{display:flex;justify-content:space-between;gap:var(--space-4);flex-wrap:wrap;align-items:flex-start}
.pw-meter{height:8px;border-radius:var(--radius-full);background:var(--surface-inset);overflow:hidden;margin:var(--space-2) 0}
.pw-meter > span{display:block;height:100%;background:var(--regalis-gold,#b8954a)}
.pw-grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--space-5);margin-bottom:var(--space-3);align-items:start}
.pw-grid2 > .bf-panel{margin-top:0}
@media(max-width:900px){.pw-grid2{grid-template-columns:minmax(0,1fr)}}
.pw-filters{display:flex;gap:var(--space-3);flex-wrap:wrap;align-items:flex-end}
.pw-filters > *{flex:1 1 160px;min-width:0}
.pw-events{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:var(--space-2);font-size:var(--font-size-sm)}
.pw-events li{border-left:3px solid rgb(var(--accent-rgb) / 45%);padding-left:var(--space-3)}
.pw-badges{display:inline-flex;gap:6px;flex-wrap:wrap;align-items:center}
.pw-check{display:flex;gap:8px;align-items:center;font-size:var(--font-size-sm)}
`;
function usePwStyles() {
  useStyles();
  React.useEffect(() => {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = STYLES;
    document.head.appendChild(s);
  }, []);
}

/** Like useLoad (BillingShared), but only the answer to the LAST request is used: changing a filter quickly
 *  can never leave the figures of an older filter on screen. Scoped to this chunk; BillingShared is unchanged. */
function useLatestLoad(loader, deps) {
  const toast = useToast();
  const seq = React.useRef(0);
  const [data, setData] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const load = React.useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    try {
      const result = await loader();
      if (mine === seq.current) setData(result);
    } catch (error) {
      if (mine === seq.current) toast.error(errorText(error, "Could not load this page."));
    } finally {
      if (mine === seq.current) setLoading(false);
    }
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { load(); }, [load]);
  return { data, loading, reload: load };
}

export const pwApi = {
  poBilling: (ids) => api.get(`${PW}/purchase-orders/billing`, { ids: ids.join(",") }),
  poBillingDetail: (id) => api.get(`${PW}/purchase-orders/${id}/billing`),
  billPrefill: (id, share) => api.get(`${PW}/purchase-orders/${id}/bill-prefill`, share ? { share } : undefined),
  updatePo: (id, body) => api.put(`${PW}/purchase-orders/${id}`, body),
  emailPo: (id, body) => api.postWithMessage(`${PW}/purchase-orders/${id}/email`, body),
  supplier: (id) => api.get(`${PW}/suppliers/${id}/overview`),
  recordPayment: (body) => api.postWithMessage(`${PW}/vendor-payments`, body),
  paymentHistory: (id) => api.get(`${PW}/vendor-payments/${id}/history`),
  dashboard: (params) => api.get(`${PW}/dashboard`, params),
  expenseDetails: (ids) => api.get(`${PW}/expenses/details`, { ids: ids.join(",") }),
  saveExpenseDetail: (id, body) => api.put(`${PW}/expenses/${id}/details`, body),
  expenseReport: (params) => api.get(`${PW}/expenses/report`, params)
};

export const billPdf = (bill) => api.download(`${PW}/purchase-bills/${bill.purchaseBillId}/pdf`, {}, `${String(bill.billNumber ?? "bill").replace(/\//g, "-")}.pdf`);
export const receiptPdf = (payment) => api.download(`${PW}/vendor-payments/${payment.vendorPaymentId}/receipt`, {}, `${String(payment.paymentNumber ?? "receipt").replace(/\//g, "-")}.pdf`);

/** One key per intended payment: the server returns the first payment for a repeated key. */
export const newPaymentKey = () =>
  "vp-" + (globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`);

// ── Statuses ──────────────────────────────────────────────────────────────────

const BILLING_TONE = { 1: "neutral", 2: "gold", 3: "success" };
const PAYMENT_TONE = { "Unpaid": "warning", "Partially paid": "gold", "Fully paid": "success", "On hold": "danger", "Rejected": "danger", "Cancelled": "neutral" };
const paymentPill = (name, overdue) => e.jsxs("span", { className: "pw-badges", children: [
  pill(name, PAYMENT_TONE[name] === "gold" ? "warning" : PAYMENT_TONE[name] ?? "neutral"),
  overdue ? pill("Overdue", "danger") : null
] });

/** PO list: billing figures for the rows on screen. */
export function usePoBillingMap(items) {
  const [map, setMap] = React.useState({});
  const key = (items ?? []).map((p) => p.purchaseOrderId).join(",");
  React.useEffect(() => {
    if (!key) { setMap({}); return; }
    let live = true;
    pwApi.poBilling(key.split(",")).then((rows) => {
      if (live) setMap(Object.fromEntries((rows ?? []).map((r) => [r.purchaseOrderId, r])));
    }).catch(() => {});
    return () => { live = false; };
  }, [key]);
  return map;
}

/** The PO's own status badge, or Partially / Fully Billed once bills exist (Cancelled always wins). */
export function PoStatusBadge({ order, billing, fallback }) {
  if (!billing || order.status === 5 || billing.billingStatus === 1) return fallback;
  return e.jsx("span", { title: `${money(billing.billed)} of ${money(billing.billableValue)} billed`, children:
    e.jsx(Badge, { tone: BILLING_TONE[billing.billingStatus] ?? "neutral", children: billing.billingStatusName }) });
}

export function usePoBillingDetail(order) {
  const [detail, setDetail] = React.useState(null);
  const id = order?.purchaseOrderId;
  const stamp = order ? `${order.status}|${order.totalAmount}` : "";
  const load = React.useCallback(() => {
    if (!id) return;
    pwApi.poBillingDetail(id).then(setDetail).catch(() => setDetail(null));
  }, [id, stamp]); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { load(); }, [load]);
  return { detail, reload: load };
}

export function PoBillingPanel({ detail }) {
  usePwStyles();
  const navigate = useNavigate();
  if (!detail) return null;
  const b = detail.billing;
  const pct = b.billableValue > 0 ? Math.min(100, Math.round((b.billed / b.billableValue) * 100)) : 0;
  const cols = [
    { key: "n", header: "Bill", render: (r) => e.jsxs("div", { children: [
      e.jsx("button", { type: "button", className: "bf-link", onClick: () => navigate(`${BILL_ROUTE}/${r.purchaseBillId}`), children: r.supplierBillNo }),
      e.jsx("div", { className: "bf-sub", children: `${r.billNumber} · ${fmtDate(r.billDate)}` })
    ] }) },
    { key: "t", header: "Total", num: true, render: (r) => money(r.billTotal) },
    { key: "p", header: "Paid", num: true, render: (r) => money(r.paid) },
    { key: "b", header: "Balance", num: true, render: (r) => e.jsx("span", { className: "bf-strong", children: money(r.balance) }) },
    { key: "s", header: "Status", render: (r) => r.status === 8 ? pill("Cancelled", "neutral") : [1, 2, 6].includes(r.status) ? pill(r.statusName, r.status === 6 ? "danger" : "warning") : paymentPill(r.paymentStatusName, r.isOverdue) }
  ];
  return e.jsxs("div", { className: "bf-panel", "data-testid": "pw-po-billing", children: [
    e.jsxs("div", { className: "pw-head", children: [
      e.jsx("h3", { className: "bf-panel__title", children: "Bills against this PO" }),
      e.jsx(Badge, { tone: BILLING_TONE[b.billingStatus] ?? "neutral", children: b.billingStatusName })
    ] }),
    e.jsxs("div", { className: "bf-band", children: [
      e.jsxs("div", { children: [e.jsx("b", { children: money(b.billed) }), e.jsx("span", { children: `billed of ${money(b.billableValue)}` })] }),
      e.jsxs("div", { children: [e.jsx("b", { children: money(b.remaining) }), e.jsx("span", { children: "left to bill" })] }),
      e.jsxs("div", { children: [e.jsx("b", { children: money(b.outstanding) }), e.jsx("span", { children: `outstanding · ${money(b.paid)} paid` })] })
    ] }),
    e.jsx("div", { className: "pw-meter", "aria-label": `${pct}% billed`, children: e.jsx("span", { style: { width: `${pct}%` } }) }),
    e.jsx("p", { className: "bf-sub", style: { margin: "0 0 var(--space-3)" }, children:
      "Bills are counted against the PO's value before TDS (TDS is held back when a bill is paid). Every bill that is not cancelled counts." }),
    detail.bills.length ? e.jsx(Table, { columns: cols, rows: detail.bills, rowKey: (r) => r.purchaseBillId, rowClass: (r) => (r.status === 8 ? "bf-row--muted" : "") })
      : e.jsx("p", { className: "bf-sub", style: { margin: 0 }, children: "No bills yet." }),
    detail.events.length ? e.jsxs("div", { style: { marginTop: "var(--space-4)" }, children: [
      e.jsx("div", { className: "bf-strong", style: { marginBottom: 6 }, children: "Billing and email history" }),
      e.jsx("ol", { className: "pw-events", children: detail.events.slice().reverse().map((ev, i) => e.jsxs("li", { children: [
        e.jsx("strong", { children: ev.eventType }), " · ", ev.userName ?? "System", " · ", e.jsx("span", { className: "bf-sub", children: fmtDateTime(ev.eventUtc) }),
        ev.detail ? e.jsx("div", { className: "bf-sub", children: ev.detail }) : null
      ] }, i)) })
    ] }) : null
  ] });
}

// ── Email the PO to the supplier ─────────────────────────────────────────────

export function EmailPoButton({ order, onDone }) {
  const canSend = usePermission("PURCHASE.APPROVE");
  const [open, setOpen] = React.useState(false);
  if (!canSend || ![7, 2, 3, 4].includes(order.status)) return null;
  return e.jsxs(e.Fragment, { children: [
    e.jsx(Button, { variant: "outline", onClick: () => setOpen(true), children: "Email to supplier" }),
    open ? e.jsx(EmailPoDialog, { order, onClose: () => setOpen(false), onDone: (r) => { setOpen(false); onDone?.(r); } }) : null
  ] });
}

function EmailPoDialog({ order, onClose, onDone }) {
  usePwStyles();
  const toast = useToast();
  const [to, setTo] = React.useState(order.supplierEmail ?? "");
  const [cc, setCc] = React.useState("");
  const [subject, setSubject] = React.useState("");
  const [message, setMessage] = React.useState("");
  const [markSent, setMarkSent] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);
  const approved = order.status === 7;
  const send = async () => {
    if (busy) return;
    if (!to.trim()) { setError("Enter the supplier's email address."); return; }
    setBusy(true);
    setError(null);
    try {
      const r = await pwApi.emailPo(order.purchaseOrderId, { to: to.trim(), cc: cc.trim() || null, subject: subject.trim() || null, message: message.trim() || null, markAsSent: approved && markSent });
      toast.success(r.message || "Purchase order emailed.");
      onDone?.(r.data);
    } catch (err) {
      setError(errorText(err, "The email could not be sent."));
    } finally {
      setBusy(false);
    }
  };
  return e.jsx(Modal, {
    open: true,
    title: `Email ${order.poNumber} to ${order.supplierName}`,
    onClose,
    footer: e.jsxs(e.Fragment, { children: [
      e.jsx(Button, { variant: "outline", onClick: onClose, disabled: busy, children: "Cancel" }),
      e.jsx(Button, { className: "btn--gold", onClick: send, loading: busy, disabled: busy, children: "Send email" })
    ] }),
    children: e.jsxs("div", { className: "form-stack bf-modal", children: [
      error ? e.jsx("div", { className: "bf-note bf-note--danger", role: "alert", children: error }) : null,
      e.jsx(Input, { label: "To", type: "email", required: true, value: to, maxLength: 256, hint: order.supplierEmail ? "The supplier's email on record." : "This supplier has no email on record.", onChange: (ev) => setTo(ev.target.value) }),
      e.jsx(Input, { label: "Cc", value: cc, maxLength: 256, hint: "Optional; separate addresses with a comma.", onChange: (ev) => setCc(ev.target.value) }),
      e.jsx(Input, { label: "Subject", value: subject, maxLength: 200, placeholder: `Purchase order ${order.poNumber}`, onChange: (ev) => setSubject(ev.target.value) }),
      e.jsxs("label", { className: "field", children: [
        e.jsx("span", { className: "field__label", children: "Message" }),
        e.jsx("textarea", { className: "bf-textarea", maxLength: 2000, value: message, placeholder: "Please find our purchase order attached. Kindly confirm receipt and the delivery date.", onChange: (ev) => setMessage(ev.target.value) })
      ] }),
      e.jsx("p", { className: "bf-sub", style: { margin: 0 }, children: "The PO PDF is attached." }),
      approved ? e.jsxs("label", { className: "pw-check", children: [
        e.jsx("input", { type: "checkbox", checked: markSent, onChange: (ev) => setMarkSent(ev.target.checked) }),
        "Mark the purchase order as sent once the email has gone"
      ] }) : null
    ] })
  });
}

// ── Supplier detail ──────────────────────────────────────────────────────────

export function AdminSupplierDetailPage() {
  usePwStyles();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams();
  const canDelete = usePermission("SUPPLIER.DELETE");
  const canBills = usePermission("BILL.VIEW");
  const canPay = usePermission("BILL.PAY");
  const canBill = usePermission("BILL.CREATE");
  const [tab, setTab] = React.useState("pos");
  const [deleting, setDeleting] = React.useState(false);
  const { data: s, loading } = useLoad(() => pwApi.supplier(id), [id]);
  if (!s) return loading ? e.jsx(Spinner, { center: true }) : e.jsx(EmptyState, { title: "Supplier not found" });
  const t = s.totals;

  const poCols = [
    { key: "n", header: "PO", render: (p) => e.jsxs("div", { children: [
      e.jsx("button", { type: "button", className: "bf-link", onClick: () => navigate(`${PO_ROUTE}/${p.purchaseOrderId}`), children: p.poNumber }),
      e.jsx("div", { className: "bf-sub", children: fmtDate(p.poDate) })
    ] }) },
    { key: "a", header: "Amount", num: true, render: (p) => money(p.totalAmount) },
    { key: "b", header: "Billed", num: true, render: (p) => money(p.billed) },
    { key: "r", header: "Left to bill", num: true, render: (p) => (p.status === 5 ? "—" : money(p.remaining)) },
    { key: "s", header: "Status", render: (p) => pill(p.workflowStatusName, p.status === 5 ? "neutral" : p.billingStatus === 3 ? "success" : p.billingStatus === 2 ? "warning" : "info") }
  ];
  const billCols = [
    { key: "n", header: "Bill", render: (b) => e.jsxs("div", { children: [
      e.jsx("button", { type: "button", className: "bf-link", onClick: () => navigate(`${BILL_ROUTE}/${b.purchaseBillId}`), children: b.supplierBillNo }),
      e.jsx("div", { className: "bf-sub", children: [b.billNumber, b.poNumber].filter(Boolean).join(" · ") })
    ] }) },
    { key: "d", header: "Due", render: (b) => e.jsx("span", { className: b.isOverdue ? "bf-red" : undefined, children: fmtDate(b.dueDate) }) },
    { key: "t", header: "Total", num: true, render: (b) => money(b.billTotal) },
    { key: "p", header: "Paid", num: true, render: (b) => money(b.paid) },
    { key: "o", header: "Outstanding", num: true, render: (b) => e.jsx("span", { className: "bf-strong", children: money(b.balance) }) },
    { key: "s", header: "Status", render: (b) => b.status === 8 ? pill("Cancelled", "neutral") : [1, 2, 6].includes(b.status) ? pill(b.statusName, b.status === 6 ? "danger" : "warning") : paymentPill(b.paymentStatusName, b.isOverdue) }
  ];
  const payCols = [
    { key: "d", header: "Date", render: (p) => fmtDate(p.paidOn) },
    { key: "n", header: "Payment", render: (p) => e.jsxs("div", { children: [e.jsx("div", { className: "bf-strong", children: p.paymentNumber }), e.jsx("div", { className: "bf-sub", children: p.bills })] }) },
    { key: "m", header: "Mode", render: (p) => [p.modeName, p.reference].filter(Boolean).join(" · ") },
    { key: "a", header: "Amount", num: true, render: (p) => money(p.amount) },
    { key: "t", header: "TDS", num: true, render: (p) => money(p.tdsAmount) },
    { key: "s", header: "", render: (p) => e.jsxs("div", { className: "bf-actions", children: [
      p.isReversed ? pill("Reversed", "neutral") : null,
      e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => receiptPdf(p).catch((x) => toast.error(errorText(x, "Could not download the receipt."))), children: "Receipt" })
    ] }) }
  ];
  const del = async () => {
    try {
      await api.del(`/suppliers/${s.supplierId}`);
      toast.success(`${s.supplierName} deleted.`);
      navigate("/admin/billing/suppliers");
    } catch (error) {
      toast.error(errorText(error, "Could not delete the supplier."));
    }
  };
  const address = [s.addressLine, s.city, [s.state, s.pincode].filter(Boolean).join(" ")].filter(Boolean).join(", ");

  return e.jsxs("div", { className: "page", children: [
    e.jsx(Crumbs, { items: [{ label: "Purchase Management" }, { label: "Suppliers", to: "/admin/billing/suppliers" }, { label: s.supplierName }] }),
    e.jsx(PageHeader, {
      title: s.supplierName,
      description: [s.supplierCode, s.isActive ? null : "Inactive"].filter(Boolean).join(" · "),
      actions: e.jsxs("div", { className: "bf-head-actions", children: [
        e.jsx(Button, { variant: "ghost", onClick: () => navigate("/admin/billing/suppliers"), children: "Back" }),
        canBills ? e.jsx(Button, { variant: "outline", onClick: () => navigate(`/admin/billing/ledger/supplier/${s.supplierId}`), children: "Ledger" }) : null,
        canBill ? e.jsx(Button, { variant: "outline", onClick: () => navigate(`${BILL_ROUTE}/new?supplier=${s.supplierId}`), children: "New bill" }) : null,
        canPay ? e.jsx(Button, { className: "btn--gold", onClick: () => navigate(`/admin/billing/vendor-payments?supplier=${s.supplierId}`), children: "Record payment" }) : null,
        canDelete ? e.jsx(Button, { variant: "ghost", onClick: () => setDeleting(true), children: "Delete" }) : null
      ] })
    }),
    e.jsx("div", { className: "bf-panel", children: e.jsxs("dl", { className: "bf-kv", style: { margin: 0 }, children: [
      e.jsxs("div", { children: [e.jsx("dt", { children: "Contact person" }), e.jsx("dd", { children: s.contactPerson ?? "—" })] }),
      e.jsxs("div", { children: [e.jsx("dt", { children: "Email" }), e.jsx("dd", { children: s.email ?? "—" })] }),
      e.jsxs("div", { children: [e.jsx("dt", { children: "Mobile" }), e.jsx("dd", { children: s.mobileNumber ?? "—" })] }),
      e.jsxs("div", { children: [e.jsx("dt", { children: "GSTIN" }), e.jsx("dd", { children: s.gstin ?? "—" })] }),
      e.jsxs("div", { children: [e.jsx("dt", { children: "PAN" }), e.jsx("dd", { children: s.pan ?? "—" })] }),
      e.jsxs("div", { children: [e.jsx("dt", { children: "Payment terms" }), e.jsx("dd", { children: s.paymentTerms ?? "—" })] }),
      e.jsxs("div", { style: { gridColumn: "1 / -1" }, children: [e.jsx("dt", { children: "Address" }), e.jsx("dd", { children: address || "—" })] })
    ] }) }),
    e.jsxs("div", { className: "bf-cards", children: [
      e.jsx(StatCard, { label: "Total purchase (PO value)", value: money(t.poValue), sub: `${t.poCount} purchase order${t.poCount === 1 ? "" : "s"}, not cancelled` }),
      e.jsx(StatCard, { label: "Billed", value: money(t.billed), sub: `${t.billCount} approved bill${t.billCount === 1 ? "" : "s"}` }),
      e.jsx(StatCard, { label: "Paid", value: money(t.paid), sub: "Cash + TDS against those bills" }),
      e.jsx(StatCard, { label: "Outstanding", value: money(t.outstanding), danger: t.overdue > 0, sub: t.overdue > 0 ? `${money(t.overdue)} overdue` : "Nothing overdue" }),
      t.awaitingCount ? e.jsx(StatCard, { label: "Awaiting approval", value: money(t.awaitingValue), sub: `${t.awaitingCount} bill${t.awaitingCount === 1 ? "" : "s"}, not payable yet` }) : null,
      t.advanceAvailable > 0 ? e.jsx(StatCard, { label: "Advance with supplier", value: money(t.advanceAvailable) }) : null
    ] }),
    e.jsx(Tabs, { value: tab, onChange: setTab, tabs: [
      { value: "pos", label: `Purchase orders (${s.purchaseOrders.length})` },
      { value: "bills", label: `Bills (${s.bills.length})` },
      { value: "payments", label: `Payments (${s.payments.length})` }] }),
    e.jsx("div", { className: "bf-panel", children:
      tab === "pos" ? e.jsx(Table, { columns: poCols, rows: s.purchaseOrders, rowKey: (p) => p.purchaseOrderId, rowClass: (p) => (p.status === 5 ? "bf-row--muted" : ""), empty: e.jsx(EmptyState, { title: "No purchase orders" }) })
      : tab === "bills" ? e.jsx(Table, { columns: billCols, rows: s.bills, rowKey: (b) => b.purchaseBillId, rowClass: (b) => (b.isOverdue ? "bf-row--overdue" : b.status === 8 ? "bf-row--muted" : ""), empty: e.jsx(EmptyState, { title: "No bills" }) })
      : e.jsx(Table, { columns: payCols, rows: s.payments, rowKey: (p) => p.vendorPaymentId, rowClass: (p) => (p.isReversed ? "bf-row--muted" : ""), empty: e.jsx(EmptyState, { title: "No payments" }) }) }),
    deleting ? e.jsx(Modal, {
      open: true,
      title: `Delete ${s.supplierName}`,
      onClose: () => setDeleting(false),
      footer: e.jsxs(e.Fragment, { children: [
        e.jsx(Button, { variant: "outline", onClick: () => setDeleting(false), children: "Keep" }),
        s.canDelete ? e.jsx(Button, { variant: "danger", onClick: del, children: "Delete" }) : null
      ] }),
      children: e.jsx("p", { style: { margin: 0 }, children: s.canDelete ? "This supplier has no purchase orders, bills or payments. It will be removed from the lists." : s.deleteBlockedReason })
    }) : null
  ] });
}

// ── Purchase dashboard ───────────────────────────────────────────────────────

const monthStart = () => `${istToday().slice(0, 7)}-01`;

export function AdminPurchaseDashboardPage() {
  usePwStyles();
  const navigate = useNavigate();
  const canExpenses = usePermission("EXPENSE.VIEW");
  const [from, setFrom] = React.useState("");
  const [to, setTo] = React.useState("");
  const [supplierId, setSupplierId] = React.useState("");
  const { data: suppliers } = useLoad(() => api.get("/suppliers", { page: 1, pageSize: 200 }).then((r) => r.items ?? []).catch(() => []), []);
  const { data: d, loading } = useLatestLoad(() => pwApi.dashboard({ from: from || undefined, to: to || undefined, supplierId: supplierId || undefined }), [from, to, supplierId]);
  const supplierOptions = [{ value: "", label: "All suppliers" }, ...(suppliers ?? []).map((s) => ({ value: String(s.supplierId), label: s.supplierName }))];
  const sq = supplierId ? `?supplier=${supplierId}` : "";
  const supCols = [
    { key: "s", header: "Supplier", render: (r) => e.jsx("button", { type: "button", className: "bf-link", onClick: () => navigate(`/admin/billing/suppliers/${r.supplierId}`), children: r.supplierName }) },
    { key: "b", header: "Billed", num: true, render: (r) => money(r.billed) },
    { key: "p", header: "Paid", num: true, render: (r) => money(r.paid) },
    { key: "o", header: "Outstanding", num: true, render: (r) => e.jsx("span", { className: "bf-strong", children: money(r.outstanding) }) },
    { key: "d", header: "Overdue", num: true, render: (r) => (r.overdue > 0 ? e.jsx("span", { className: "bf-red", children: money(r.overdue) }) : "—") }
  ];
  const overdueCols = [
    { key: "b", header: "Bill", render: (r) => e.jsxs("div", { children: [
      e.jsx("button", { type: "button", className: "bf-link", onClick: () => navigate(`${BILL_ROUTE}/${r.purchaseBillId}`), children: r.supplierBillNo }),
      e.jsx("div", { className: "bf-sub", children: r.supplierName })
    ] }) },
    { key: "d", header: "Due", render: (r) => e.jsx("span", { className: "bf-red", children: `${fmtDate(r.dueDate)} · ${r.daysLate} day${r.daysLate === 1 ? "" : "s"} late` }) },
    { key: "a", header: "Balance", num: true, render: (r) => e.jsx("span", { className: "bf-strong", children: money(r.balance) }) }
  ];
  return e.jsxs("div", { className: "page", children: [
    e.jsx(Crumbs, { items: [{ label: "Purchase Management" }, { label: "Dashboard" }] }),
    e.jsx(PageHeader, { title: "Purchase Dashboard", description: "Purchase orders, supplier bills, payments and expenses in one place. Outstanding and overdue are as of today." }),
    e.jsx("div", { className: "bf-panel", children: e.jsxs("div", { className: "pw-filters", children: [
      e.jsx(Input, { label: "From", type: "date", value: from, max: to || undefined, onChange: (ev) => setFrom(ev.target.value) }),
      e.jsx(Input, { label: "To", type: "date", value: to, min: from || undefined, onChange: (ev) => setTo(ev.target.value) }),
      e.jsx(Select, { label: "Supplier", value: supplierId, options: supplierOptions, onChange: (ev) => setSupplierId(ev.target.value) }),
      e.jsxs("div", { className: "bf-actions", style: { justifyContent: "flex-start" }, children: [
        e.jsx(Button, { variant: "outline", onClick: () => { setFrom(monthStart()); setTo(istToday()); }, children: "This month" }),
        e.jsx(Button, { variant: "ghost", onClick: () => { setFrom(""); setTo(""); setSupplierId(""); }, children: "Clear" })
      ] })
    ] }) }),
    !d ? (loading ? e.jsx(Spinner, { center: true }) : null) : e.jsxs(e.Fragment, { children: [
      e.jsxs("div", { className: "bf-cards", "data-testid": "pw-dashboard-cards", children: [
        e.jsx(StatCard, { label: "Total POs", value: String(d.totalPos), sub: "Not cancelled", onClick: () => navigate(PO_ROUTE) }),
        e.jsx(StatCard, { label: "Total PO value", value: money(d.totalPoValue) }),
        e.jsx(StatCard, { label: "Total bills", value: String(d.totalBills), sub: d.awaitingApprovalBills ? `+ ${d.awaitingApprovalBills} awaiting approval` : "Approved bills", onClick: () => navigate(`${BILL_ROUTE}${sq}`) }),
        e.jsx(StatCard, { label: "Total billed", value: money(d.totalBilled) }),
        e.jsx(StatCard, { label: "Total paid", value: money(d.totalPaid), sub: "Cash + TDS, reversals excluded", onClick: () => navigate("/admin/billing/vendor-payments") }),
        e.jsx(StatCard, { label: "Outstanding payables", value: money(d.totalOutstanding), danger: d.overdueAmount > 0 }),
        canExpenses ? e.jsx(StatCard, { label: "Total expenses", value: money(d.totalExpenses), sub: "Net of adjustments", onClick: () => navigate("/admin/billing/expenses") }) : null,
        e.jsx(StatCard, { label: "Overdue bills", value: String(d.overdueBills), danger: d.overdueBills > 0, sub: money(d.overdueAmount) })
      ] }),
      e.jsxs("div", { className: "pw-grid2", children: [
        e.jsxs("div", { className: "bf-panel", children: [
          e.jsx("h3", { className: "bf-panel__title", children: "Suppliers by outstanding" }),
          e.jsx(Table, { columns: supCols, rows: d.suppliers, rowKey: (r) => r.supplierId, empty: e.jsx(EmptyState, { title: "No bills in this filter" }) })
        ] }),
        e.jsxs("div", { className: "bf-panel", children: [
          e.jsx("h3", { className: "bf-panel__title", children: "Overdue bills" }),
          e.jsx(Table, { columns: overdueCols, rows: d.overdue, rowKey: (r) => r.purchaseBillId, empty: e.jsx(EmptyState, { title: "Nothing overdue" }) })
        ] })
      ] }),
      e.jsx("p", { className: "bf-sub", children: "Dates filter POs by PO date, bills by bill date, payments by payment date and expenses by expense date. Bills count once approved; bills not yet approved are shown apart." })
    ] })
  ] });
}

// ── Expenses: vendor typed by hand, GST, payment reference, report ───────────

const blankExtras = { vendorName: "", gstRate: "", gstAmount: "", paymentReference: "", touched: false, manual: false };
const autoGst = (amount, rate) => (rate && Number(amount) > 0 ? Math.round((Number(amount) * rate / (100 + rate)) * 100) / 100 : 0);

export function useExpenseExtras(expense) {
  const [value, setValue] = React.useState(blankExtras);
  React.useEffect(() => {
    if (!expense?.expenseId) return;
    pwApi.expenseDetails([expense.expenseId]).then((rows) => {
      const d = (rows ?? [])[0];
      if (!d) return;
      // A GST typed by hand stays; GST worked out from the rate is worked out again from the amount on save.
      const manual = d.gstRate == null ? d.gstAmount > 0 : Math.abs(autoGst(expense.amount, Number(d.gstRate)) - d.gstAmount) > 0.005;
      setValue({ vendorName: d.vendorName ?? "", gstRate: d.gstRate == null ? "" : String(d.gstRate), gstAmount: manual && d.gstAmount ? String(d.gstAmount) : "", paymentReference: d.paymentReference ?? "", touched: false, manual });
    }).catch(() => {});
  }, [expense?.expenseId]);
  return { value, set: (k, v) => setValue((x) => ({ ...x, [k]: v, touched: true, manual: k === "gstAmount" ? v !== "" : k === "gstRate" ? false : x.manual })) };
}

/** Saves the extras after the expense itself; nothing is written for a new expense left blank. */
export async function saveExpenseExtras(expenseId, value) {
  const blank = !value.vendorName.trim() && !value.gstRate && !value.gstAmount && !value.paymentReference.trim();
  if (blank && !value.touched) return null;
  return pwApi.saveExpenseDetail(expenseId, {
    vendorName: value.vendorName.trim() || null,
    gstRate: value.gstRate === "" ? null : Number(value.gstRate),
    // Only a GST typed by hand is sent; otherwise the server works it out from the rate and the saved amount.
    gstAmount: value.manual && value.gstAmount !== "" ? Number(value.gstAmount) : null,
    paymentReference: value.paymentReference.trim() || null
  });
}

const GST_RATES = ["", "0", "5", "12", "18", "28"];

export function ExpenseExtras({ extras, hasSupplier, amount }) {
  const v = extras.value;
  const amt = Number(amount) || 0;
  const rate = v.gstRate === "" ? null : Number(v.gstRate);
  const auto = autoGst(amt, rate);
  return e.jsxs("div", { className: "form-grid", "data-testid": "pw-expense-extras", children: [
    hasSupplier ? null : e.jsx(Input, { label: "Vendor", value: v.vendorName, maxLength: 200, hint: "Not a supplier on record? Type who was paid.", onChange: (ev) => extras.set("vendorName", ev.target.value) }),
    e.jsx(Select, { label: "GST rate", value: v.gstRate, options: GST_RATES.map((r) => ({ value: r, label: r === "" ? "No GST" : `${r}%` })),
      onChange: (ev) => { extras.set("gstRate", ev.target.value); extras.set("gstAmount", ""); } }),
    e.jsx(Input, { label: "GST in the amount (₹)", type: "number", min: "0", step: "0.01", value: v.gstAmount, placeholder: auto ? String(auto) : "0.00",
      hint: auto ? `Worked out from the rate: ${money(auto)} of ${money(amt)}. Type to change it.` : "The GST included in the amount above.", onChange: (ev) => extras.set("gstAmount", ev.target.value) }),
    e.jsx(Input, { label: "Payment reference", value: v.paymentReference, maxLength: 100, hint: "UTR, cheque or card slip number.", onChange: (ev) => extras.set("paymentReference", ev.target.value) })
  ] });
}

export function ExpenseReportButton() {
  const [open, setOpen] = React.useState(false);
  return e.jsxs(e.Fragment, { children: [
    e.jsx(Button, { variant: "outline", onClick: () => setOpen(true), children: "Report" }),
    open ? e.jsx(ExpenseReportDialog, { onClose: () => setOpen(false) }) : null
  ] });
}

function ExpenseReportDialog({ onClose }) {
  usePwStyles();
  const [from, setFrom] = React.useState(monthStart());
  const [to, setTo] = React.useState(istToday());
  const [category, setCategory] = React.useState("");
  const [supplierId, setSupplierId] = React.useState("");
  const [vendor, setVendor] = React.useState("");
  const [view, setView] = React.useState("category");
  const { data: categories } = useLoad(() => api.get("/expenses/categories").catch(() => []), []);
  const { data: suppliers } = useLoad(() => api.get("/suppliers", { page: 1, pageSize: 200 }).then((r) => r.items ?? []).catch(() => []), []);
  const { data: r, loading } = useLatestLoad(() => pwApi.expenseReport({ from: from || undefined, to: to || undefined, category: category || undefined, supplierId: supplierId || undefined, vendor: vendor.trim() || undefined }),
    [from, to, category, supplierId, vendor]);
  const groups = !r ? [] : view === "category" ? r.byCategory : view === "vendor" ? r.byVendor : r.byMonth;
  return e.jsx(Modal, {
    open: true,
    title: "Expense report",
    onClose,
    footer: e.jsx(Button, { variant: "outline", onClick: onClose, children: "Close" }),
    children: e.jsxs("div", { className: "form-stack bf-modal--wide", "data-testid": "pw-expense-report", children: [
      e.jsxs("div", { className: "pw-filters", children: [
        e.jsx(Input, { label: "From", type: "date", value: from, max: to || undefined, onChange: (ev) => setFrom(ev.target.value) }),
        e.jsx(Input, { label: "To", type: "date", value: to, min: from || undefined, onChange: (ev) => setTo(ev.target.value) }),
        e.jsx(Select, { label: "Category", value: category, options: [{ value: "", label: "All categories" }, ...(categories ?? []).map((c) => ({ value: c, label: c }))], onChange: (ev) => setCategory(ev.target.value) }),
        e.jsx(Select, { label: "Supplier", value: supplierId, options: [{ value: "", label: "All suppliers" }, ...(suppliers ?? []).map((s) => ({ value: String(s.supplierId), label: s.supplierName }))], onChange: (ev) => setSupplierId(ev.target.value) }),
        e.jsx(Input, { label: "Vendor", value: vendor, placeholder: "Name contains", onChange: (ev) => setVendor(ev.target.value) })
      ] }),
      !r ? (loading ? e.jsx(Spinner, { center: true }) : null) : e.jsxs(e.Fragment, { children: [
        e.jsxs("div", { className: "bf-band", children: [
          e.jsxs("div", { children: [e.jsx("b", { children: money(r.total) }), e.jsx("span", { children: "total, net of adjustments" })] }),
          e.jsxs("div", { children: [e.jsx("b", { children: money(r.gstTotal) }), e.jsx("span", { children: "GST in it" })] }),
          e.jsxs("div", { children: [e.jsx("b", { children: String(r.count) }), e.jsx("span", { children: `expense${r.count === 1 ? "" : "s"}` })] })
        ] }),
        e.jsx(Tabs, { value: view, onChange: setView, tabs: [{ value: "category", label: "By category" }, { value: "vendor", label: "By vendor" }, { value: "month", label: "By month" }, { value: "rows", label: "Expenses" }] }),
        view === "rows"
          ? e.jsx(Table, { columns: [
              { key: "d", header: "Date", render: (x) => fmtDate(x.expenseDate) },
              { key: "c", header: "Category", render: (x) => e.jsxs("div", { children: [e.jsx("div", { children: x.category }), e.jsx("div", { className: "bf-sub", children: x.expenseNumber })] }) },
              { key: "v", header: "Vendor", render: (x) => x.vendor ?? "—" },
              { key: "p", header: "Paid by", render: (x) => [x.paymentMode, x.paymentReference].filter(Boolean).join(" · ") },
              { key: "g", header: "GST", num: true, render: (x) => money(x.gstAmount) },
              { key: "a", header: "Amount", num: true, render: (x) => e.jsx("span", { className: "bf-strong", children: money(x.amount) }) }
            ], rows: r.rows, rowKey: (x) => x.expenseId, empty: e.jsx(EmptyState, { title: "No expenses in this filter" }) })
          : e.jsx(Table, { columns: [
              { key: "n", header: view === "month" ? "Month" : view === "vendor" ? "Vendor" : "Category", render: (g) => g.name },
              { key: "c", header: "Entries", num: true, render: (g) => g.count },
              { key: "g", header: "GST", num: true, render: (g) => money(g.gstAmount) },
              { key: "a", header: "Amount", num: true, render: (g) => e.jsx("span", { className: "bf-strong", children: money(g.amount) }) }
            ], rows: groups, rowKey: (g) => g.name, empty: e.jsx(EmptyState, { title: "No expenses in this filter" }) })
      ] })
    ] })
  });
}

export { IconDownload };
