// purchase-workflow kit (3 Dec 2026): the connected Purchase Management workflow, frontend part.
//   node apply.mjs <frontend dir>
// Copies the new chunk and patches four existing bundles + sw.js. Each string edit must match exactly once; an
// edit already present is skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the file
// uses. Any anchor not found stops the script before that file is written. Run after deploy/billing-finance,
// po-last-used-defaults and booking-detail-link (their text is part of some anchors).
//
//   assets/PurchaseWorkflow-PW1.js       new: supplier detail page, purchase dashboard, PO billing panel, email-PO
//                                        dialog, expense extras + report, bill / receipt PDF helpers
//   index-DI5X4c9f.js                    lazy loaders + routes /admin/billing/suppliers/:id (SUPPLIER.VIEW) and
//                                        /admin/billing/purchase-dashboard (BILL.VIEW)
//   AdminPurchaseOrderPages-C1FTHC0p.js  list: Partially / Fully Billed status; detail: bills panel, Email to supplier,
//                                        Create bill hidden once fully billed; edit also while pending approval
//   BillingPayables-BF1.js               bill form: PO picker shows what is left and hides fully billed POs, prefill
//                                        from the PO with discounts and a share; bill PDF; payment status labels +
//                                        overdue flag; payment receipt PDFs; idempotency key on vendor payments;
//                                        supplier View
//   AdminExpensesPage-EX3.js             expense form: vendor typed by hand, GST, payment reference; Report button
//   sw.js                                precache entry for the new chunk, revisions bumped for the patched files
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "purchase-workflow-1";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const NEW_CHUNKS = ["PurchaseWorkflow-PW1.js"];

// ---- new chunk ----------------------------------------------------------------------------------------------
for (const f of NEW_CHUNKS) {
  const src = path.join(HERE, "assets", f);
  const dst = A(f);
  const same = fs.existsSync(dst) && fs.readFileSync(dst).equals(fs.readFileSync(src));
  if (!same) fs.copyFileSync(src, dst);
  console.log(`OK  - ${f}${same ? " (already there)" : " copied"}`);
}

function patch(p, label, edits) {
  if (!fs.existsSync(p)) throw new Error(`${label} not found: ${p}`);
  let t = fs.readFileSync(p, "utf8");
  const start = t;
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    if (t.split(to).length - 1 === 1) {
      console.log(`OK  - ${label}: ${name} (already done)`);
      continue;
    }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${label}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${label}: ${name}`);
  }
  if (t !== start) fs.writeFileSync(p, t, "utf8");
}

// ---- index: lazy loaders + routes ------------------------------------------------------------------------------
const BF_SUP = `BF_suppliers=fe(()=>ce(()=>import("./BillingPayables-BF1.js"),__vite__mapDeps([52,17,29,6,7,23,12,13,10,14,41,25,8,20])),"AdminSuppliersPageBF")`;
const SUP_ROUTE = `g.jsx(P,{element:g.jsx(Ne,{permission:"SUPPLIER.VIEW"}),children:g.jsx(P,{path:"suppliers",element:g.jsx(BF_suppliers,{})})})`;
patch(A("index-DI5X4c9f.js"), "index-DI5X4c9f.js", [
  ["lazy loaders", BF_SUP,
    `${BF_SUP},PW_supplier=fe(()=>import("./PurchaseWorkflow-PW1.js"),"AdminSupplierDetailPage"),PW_dashboard=fe(()=>import("./PurchaseWorkflow-PW1.js"),"AdminPurchaseDashboardPage")`],
  // Sidebar: the "Purchase Management" menu group (MST_Menu ADM_PURCHASE, route = its Dashboard) is drawn as a group,
  // and Billing & Finance (route /admin/billing) no longer lights up for the purchase pages that moved out of it.
  ["sidebar: Purchase Management is a group", `const RGgrouped=new Set(["/admin/reports","/admin/billing",`,
    `const RGpurchase=["/admin/billing/purchase-dashboard","/admin/billing/purchase-orders","/admin/billing/purchase-bills","/admin/billing/vendor-payments","/admin/billing/expenses","/admin/billing/suppliers"];const RGgrouped=new Set(["/admin/reports","/admin/billing","/admin/billing/purchase-dashboard",`],
  ["sidebar: Billing & Finance does not claim the purchase pages", `d=RGmatch(r.pathname,t.route)||s.some(n=>RGmatch(r.pathname,n.route))`,
    `d=(RGmatch(r.pathname,t.route)&&!(t.route==="/admin/billing"&&RGpurchase.some(x=>RGmatch(r.pathname,x))))||s.some(n=>RGmatch(r.pathname,n.route))`],
  ["sidebar: group highlight follows the same rule", `className:({isActive:n})=>"portal__nav-parent"+(n||d?" is-active":"")`,
    `className:()=>"portal__nav-parent"+(d?" is-active":"")`],
  ["routes suppliers/:id + purchase-dashboard", SUP_ROUTE,
    `g.jsxs(P,{element:g.jsx(Ne,{permission:"SUPPLIER.VIEW"}),children:[g.jsx(P,{path:"suppliers",element:g.jsx(BF_suppliers,{})}),g.jsx(P,{path:"suppliers/:id",element:g.jsx(PW_supplier,{})})]}),g.jsx(P,{element:g.jsx(Ne,{permission:"BILL.VIEW"}),children:g.jsx(P,{path:"purchase-dashboard",element:g.jsx(PW_dashboard,{})})})`]
]);

// ---- purchase orders -----------------------------------------------------------------------------------------
patch(A("AdminPurchaseOrderPages-C1FTHC0p.js"), "AdminPurchaseOrderPages-C1FTHC0p.js", [
  ["import", `import "./chevron-right-BikENMwC.js";\n`,
    `import "./chevron-right-BikENMwC.js";\n/* PW: deploy/purchase-workflow */\nimport { PoStatusBadge, usePoBillingMap, usePoBillingDetail, PoBillingPanel, EmailPoButton, pwApi } from "./PurchaseWorkflow-PW1.js";\n`],
  ["edit while pending approval", `      edit: st === S.draft && perms.edit,`,
    `      edit: (st === S.draft || st === S.pending) && perms.edit, /* PW: pending POs are editable too */`],
  ["list billing map", `  const { actions, run, modals, perms } = useWorkflow(() => load());\n`,
    `  const { actions, run, modals, perms } = useWorkflow(() => load());\n  const billingMap = usePoBillingMap(result?.items); /* PW */\n`],
  ["list status column", `{ key: "status", header: "Status", render: (n) => e.jsx(StatusBadge, { status: n.status }) },`,
    `{ key: "status", header: "Status", render: (n) => e.jsx(PoStatusBadge, { order: n, billing: billingMap[n.purchaseOrderId], fallback: e.jsx(StatusBadge, { status: n.status }) }) },`],
  ["detail billing hook", `  const { actions, run, modals } = useWorkflow((updated) => (updated ? setOrder(updated) : load()));\n`,
    `  const { actions, run, modals } = useWorkflow((updated) => (updated ? setOrder(updated) : load()));\n  const pw = usePoBillingDetail(order); /* PW */\n  const canCreateBill = usePermission("BILL.CREATE");\n`],
  ["detail email button", `            can.send && e.jsx(x, { onClick: () => run.send(order), children: "Send to supplier" }),\n`,
    `            can.send && e.jsx(x, { onClick: () => run.send(order), children: "Send to supplier" }),\n            e.jsx(EmailPoButton, { order, onDone: () => load() }), /* PW */\n`],
  ["create bill only with BILL.CREATE and while something is left", `[S.approved, S.sent, S.partial, S.received].includes(order.status) && e.jsx(x, { variant: "outline", onClick: () => navigate(\`/admin/billing/purchase-bills/new?po=\${order.purchaseOrderId}\`), children: "Create bill" }),`,
    `canCreateBill && [S.approved, S.sent, S.partial, S.received].includes(order.status) && !(pw.detail && pw.detail.billing.remaining <= 0) && e.jsx(x, { variant: "outline", onClick: () => navigate(\`/admin/billing/purchase-bills/new?po=\${order.purchaseOrderId}\`), children: "Create bill" }),`],
  ["detail status shows billing", `e.jsx(C, { label: "Status", children: e.jsx(StatusBadge, { status: order.status }) }),`,
    `e.jsx(C, { label: "Status", children: e.jsxs("span", { style: { display: "inline-flex", gap: 6, flexWrap: "wrap" }, children: [e.jsx(StatusBadge, { status: order.status }), pw.detail && order.status !== S.cancelled && pw.detail.billing.billingStatus !== 1 ? e.jsx(PoStatusBadge, { order, billing: pw.detail.billing, fallback: null }) : null] }) }),`],
  ["pending banner", `. It is locked until an approver approves it or sends it back to draft."`,
    `. It can still be edited (it stays waiting for approval) until an approver approves it or sends it back to draft."`],
  ["bills panel", `                  (order.history ?? []).length > 0 &&\n                    e.jsx(Card, {`,
    `                  pw.detail && e.jsx(PoBillingPanel, { detail: pw.detail }),\n                  (order.history ?? []).length > 0 &&\n                    e.jsx(Card, {`],
  ["form saves through the workflow edit", `order = editId ? await $.update(editId, payload) : await $.create(payload);`,
    `order = editId ? await pwApi.updatePo(editId, payload) : await $.create(payload);`],
  ["form opens a pending PO", `  if (existing && existing.status !== S.draft)\n`,
    `  if (existing && existing.status !== S.draft && existing.status !== S.pending)\n`],
  ["form keeps a pending PO pending", `      if (mode === "submit") {\n        order = await poApi.submit(order.purchaseOrderId);`,
    `      if (order.status === S.pending) {\n        toast.success(\`\${order.poNumber} saved. It is still waiting for approval.\`);\n      } else if (mode === "submit") {\n        order = await poApi.submit(order.purchaseOrderId);`]
]);

// ---- bills, vendor payments, suppliers ----------------------------------------------------------------------
patch(A("BillingPayables-BF1.js"), "BillingPayables-BF1.js", [
  ["import", `} from "./BillingShared-BF1.js";\n`,
    `} from "./BillingShared-BF1.js";\n/* PW: deploy/purchase-workflow */\nimport { pwApi, billPdf, receiptPdf, newPaymentKey } from "./PurchaseWorkflow-PW1.js";\n`],
  ["payment status labels", `  3: ["Approved", "info"],\n  4: ["Part paid", "warning"],\n  5: ["Paid", "success"],`,
    `  3: ["Approved · Unpaid", "info"],\n  4: ["Partially paid", "warning"],\n  5: ["Fully paid", "success"],`],
  ["overdue flag next to the status", `  if (overdue) return pill(\`Overdue · \${daysLate} day\${daysLate === 1 ? "" : "s"}\`, "danger");`,
    `  if (overdue) return e.jsxs("span", { style: { display: "inline-flex", gap: 6, flexWrap: "wrap" }, children: [pill((BILL_STATUS[status] ?? ["—"])[0], (BILL_STATUS[status] ?? ["", "neutral"])[1]), pill(\`Overdue · \${daysLate} day\${daysLate === 1 ? "" : "s"}\`, "danger")] }); /* PW */`],
  ["form state", `  const [duplicate, setDuplicate] = React.useState(null);\n  const [busy, setBusy] = React.useState(false);\n`,
    `  const [duplicate, setDuplicate] = React.useState(null);\n  const [busy, setBusy] = React.useState(false);\n  const [poBilling, setPoBilling] = React.useState({}); /* PW */\n  const [poInfo, setPoInfo] = React.useState(null);\n  const [share, setShare] = React.useState("100");\n`],
  ["prefill keeps the PO figures", `    setPoId(String(p.purchaseOrderId));\n    setSupplierId(String(p.supplierId));\n`,
    `    setPoId(String(p.purchaseOrderId));\n    setSupplierId(String(p.supplierId));\n    setPoInfo(p.billableValue != null ? p : null); /* PW */\n    if (p.sharePercent != null) setShare(String(p.sharePercent));\n`],
  ["prefill from the workflow (query)", `if (q.get("po")) applyPrefill(await api.get(\`/purchase-bills/from-po/\${q.get("po")}\`));`,
    `if (q.get("po")) applyPrefill(await pwApi.billPrefill(q.get("po")));`],
  ["prefill from the workflow (picker)", `try { applyPrefill(await api.get(\`/purchase-bills/from-po/\${v}\`)); }`,
    `try { applyPrefill(await pwApi.billPrefill(v)); }`],
  ["PO list with what is left", `      .then((r) => setPos((r.items ?? []).filter((p) => ![1, 5, 6].includes(p.status))))`,
    `      .then((r) => { const list = (r.items ?? []).filter((p) => ![1, 5, 6].includes(p.status)); setPos(list); if (list.length) pwApi.poBilling(list.map((p) => p.purchaseOrderId)).then((rows) => setPoBilling(Object.fromEntries((rows ?? []).map((b) => [b.purchaseOrderId, b])))).catch(() => {}); })`],
  ["PO options hide fully billed", `...pos.map((p) => ({ value: String(p.purchaseOrderId), label: \`\${p.poNumber} · \${money(p.totalAmount)}\` }))]`,
    `...pos.filter((p) => !(poBilling[p.purchaseOrderId] && poBilling[p.purchaseOrderId].remaining <= 0) || String(p.purchaseOrderId) === poId).map((p) => ({ value: String(p.purchaseOrderId), label: \`\${p.poNumber} · \${money(p.totalAmount)}\${poBilling[p.purchaseOrderId] ? \` · \${money(poBilling[p.purchaseOrderId].remaining)} left to bill\` : ""}\` }))]`],
  ["PO note with share", `          onChange: (ev) => setTdsSection(ev.target.value) })\n      ] })\n    ] }),`,
    `          onChange: (ev) => setTdsSection(ev.target.value) })\n      ] }),\n      /* PW: what this PO is worth, what is billed already, rescale the lines */\n      poInfo && poId === String(poInfo.purchaseOrderId) ? e.jsxs("div", { className: "bf-note bf-note--info", "data-testid": "pw-po-note", style: { marginTop: 12, display: "flex", gap: 12, flexWrap: "wrap", alignItems: "flex-end" }, children: [\n        e.jsx("span", { style: { flex: "1 1 260px" }, children: \`\${poInfo.poNumber} is worth \${money(poInfo.billableValue)} before TDS. \${money(poInfo.alreadyBilled)} is billed already, so \${money(poInfo.remaining)} is left to bill. The lines below are \${poInfo.sharePercent}% of the PO (discounts included); edit them or rescale. Bills can never take the PO past its value.\` }),\n        e.jsx("div", { style: { width: 150 }, children: e.jsx(Input, { label: "Bill % of the PO", inputMode: "decimal", value: share, onChange: (ev) => setShare(ev.target.value) }) }),\n        e.jsx(Button, { variant: "outline", size: "sm", onClick: async () => { const n = Number(share); if (!(n > 0 && n <= 100)) { toast.error("Enter a share above 0 and up to 100."); return; } try { applyPrefill(await pwApi.billPrefill(poId, n)); } catch (error) { toast.error(errorText(error, "Could not rescale the lines.")); } }, children: "Rescale lines" })\n      ] }) : null\n    ] }),`],
  ["bill PDF button", `        statusPill(bill.status, bill.isOverdue, bill.daysLate),\n`,
    `        statusPill(bill.status, bill.isOverdue, bill.daysLate),\n        e.jsx(Button, { variant: "outline", onClick: () => billPdf(bill).catch((x) => toast.error(errorText(x, "Could not download the bill PDF."))), children: "Download bill PDF" }), /* PW */\n`],
  ["receipt per payment on the bill", `pill("Not reconciled", "warning")) }\n  ];\n  const livePays`,
    `pill("Not reconciled", "warning")) },\n    { key: "rc", header: "", render: (p) => e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => receiptPdf(p).catch((x) => toast.error(errorText(x, "Could not download the receipt."))), children: "Receipt" }) } /* PW */\n  ];\n  const livePays`],
  ["payment idempotency key", `  const toPay = ticked.length ? r2(allocTotal - advUsed) : (amountOf(advancePay) ?? 0);\n`,
    `  const toPay = ticked.length ? r2(allocTotal - advUsed) : (amountOf(advancePay) ?? 0);\n  /* PW: one key per intended payment; a new key as soon as what is paid changes (supplier, date, mode, account, reference, amount, bills) */\n  const paymentKey = React.useMemo(() => newPaymentKey(), [supplierId, paidOn, mode, from, reference.trim(), toPay, ticked.map((b) => \`\${b.purchaseBillId}:\${rows[b.purchaseBillId].allocate}:\${rows[b.purchaseBillId].tds ?? 0}\`).join(",")]);\n`],
  ["payment posts with the key", `    if (Object.keys(errs).length) return;\n    setBusy(true);\n    try {\n      const r = await api.postWithMessage("/vendor-payments", {\n`,
    `    if (Object.keys(errs).length || busy) return;\n    setBusy(true);\n    try {\n      const r = await pwApi.recordPayment({\n        idempotencyKey: paymentKey,\n`],
  ["no bank account hint", `e.jsx(Select, { label: "Pay from", required: true, value: from, error: errors.from, options: fromOptions, onChange: (ev) => setFrom(ev.target.value) }),`,
    `e.jsx(Select, { label: "Pay from", required: true, value: from, error: errors.from, options: fromOptions, hint: accounts.length ? undefined : "No bank account is set up yet. Add one under Bank Accounts, or choose Petty cash.", onChange: (ev) => setFrom(ev.target.value) }),`],
  ["receipt in the payments list", `    { key: "x", header: "", render: (p) => (p.canReverse ? e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => setReversing(p), children: "Reverse" }) : null) }`,
    `    { key: "x", header: "", render: (p) => e.jsxs("div", { className: "bf-actions", children: [e.jsx(Button, { size: "sm", variant: "outline", onClick: () => receiptPdf(p).catch((x) => toast.error(errorText(x, "Could not download the receipt."))), children: "Receipt" }), p.canReverse ? e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => setReversing(p), children: "Reverse" }) : null] }) }`],
  ["supplier View", `      canLedger ? e.jsx(Button, { size: "sm", variant: "outline", onClick: () => navigate(\`/admin/billing/ledger/supplier/\${s.supplierId}\`), children: "Ledger" }) : null,\n`,
    `      e.jsx(Button, { size: "sm", variant: "outline", onClick: () => navigate(\`/admin/billing/suppliers/\${s.supplierId}\`), children: "View" }), /* PW */\n      canLedger ? e.jsx(Button, { size: "sm", variant: "outline", onClick: () => navigate(\`/admin/billing/ledger/supplier/\${s.supplierId}\`), children: "Ledger" }) : null,\n`],
  ["supplier delete text", `children: "A supplier with purchase orders or bills cannot be deleted." })`,
    `children: "A supplier with purchase orders, bills or payments cannot be deleted. Open it (View) to see what it has." })`]
]);

// ---- expenses ----------------------------------------------------------------------------------------------
patch(A("AdminExpensesPage-EX3.js"), "AdminExpensesPage-EX3.js", [
  ["import", `import { api as bf, ReasonModal, DropZone, pill as bfPill, useStyles as useBfStyles } from "./BillingShared-BF1.js";\n`,
    `import { api as bf, ReasonModal, DropZone, pill as bfPill, useStyles as useBfStyles } from "./BillingShared-BF1.js";\n/* PW: deploy/purchase-workflow */\nimport { ExpenseExtras, useExpenseExtras, saveExpenseExtras, ExpenseReportButton } from "./PurchaseWorkflow-PW1.js";\n`],
  ["report button", `              e.jsx(Button, { variant: "outline", onClick: () => expensesApi.exportCsv(filters), children: "Export CSV" }),`,
    `              e.jsx(ExpenseReportButton, {}), /* PW */\n              e.jsx(Button, { variant: "outline", onClick: () => expensesApi.exportCsv(filters), children: "Export CSV" }),`],
  ["form extras state", `  const [files, setFiles] = React.useState([]);\n  const [rules, setRules] = React.useState(null);\n`,
    `  const [files, setFiles] = React.useState([]);\n  const extras = useExpenseExtras(expense); /* PW */\n  const [rules, setRules] = React.useState(null);\n`],
  ["form saves the extras", `      toast.success(expense ? "Expense updated." : "Expense recorded.");\n`,
    `      if (id) { try { await saveExpenseExtras(id, extras.value); } catch (error) { toast.error(errorText(error, "The expense is saved, but its vendor, GST or payment reference could not be saved.")); } } /* PW */\n      toast.success(expense ? "Expense updated." : "Expense recorded.");\n`],
  ["form extras fields", `e.jsx(Input, { label: "Remarks", required: true, value: form.remarks,`,
    `e.jsx(ExpenseExtras, { extras, hasSupplier: Boolean(form.supplierId), amount: form.amount }), /* PW */\n        e.jsx(Input, { label: "Remarks", required: true, value: form.remarks,`]
]);

// ---- sw.js -------------------------------------------------------------------------------------------------
const swPath = path.join(front, "sw.js");
let sw = fs.readFileSync(swPath, "utf8");
const swStart = sw;
// The new chunk and the payables / expenses chunks (which had no precache entry) get one; every file this
// script touches gets this kit's revision.
const anchor = `{url:"index.html",revision:`;
if (sw.split(anchor).length - 1 !== 1) throw new Error("sw.js: index.html entry not found exactly once");
for (const u of ["index.html", "assets/index-DI5X4c9f.js", "assets/AdminPurchaseOrderPages-C1FTHC0p.js", "assets/BillingPayables-BF1.js", "assets/AdminExpensesPage-EX3.js", ...NEW_CHUNKS.map((f) => `assets/${f}`)]) {
  const re = new RegExp(`\\{url:"${u.replace(/[.\/-]/g, "\\$&")}",revision:"[^"]*"\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${u}",revision:"${REV}"}`);
  else if (u !== "index.html") sw = sw.replace(anchor, `{url:"${u}",revision:"${REV}"},${anchor}`);
  else throw new Error("sw.js: index.html entry not found");
}
if (sw !== swStart) fs.writeFileSync(swPath, sw, "utf8");
console.log(`OK  - sw.js${sw === swStart ? " (already done)" : " updated"}`);
console.log("Done.");
