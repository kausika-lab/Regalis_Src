/**
 * invoice-edit kit (16 Dec 2026) - Admin -> Billing & Finance -> Invoices.
 *
 *   + New invoice   an invoice typed by the admin, with no quotation behind it  (POST /api/invoices/manual)
 *   Edit            change a quotation or manual invoice while nothing is paid   (PUT  /api/invoices/{id}/edit)
 *
 * Decisions (user, 16 Dec 2026): editable only while no payment has been made; a new invoice may be
 * billed to an existing customer or to a new person (the server creates the account); the customer gets
 * the in-app "Your invoice is ready" notice on create, nothing on edit.
 *
 * The totals panel is the server's own calculation (POST /api/invoices/edit-preview), so what is shown
 * is what will be saved. BillingMoneyIn-BF2.js opens this screen with ?new=1 (list) or ?edit=1 (detail).
 *
 * Hand-maintained (this repo ships the built SPA). A change ships under a NEW file name (IE2 ...).
 */
import {
  useToast, React, e, Button, Select, Input, PageHeader, EmptyState, Spinner, api, money, Crumbs, pill, useStyles,
  useDebounced, errorText, istToday, addDays
} from "./BillingShared-BF1.js";

const STYLE_ID = "ie-styles";
const STYLES = `
.ie-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:var(--space-3) var(--space-4)}
.ie-lines{width:100%;min-width:760px;border-collapse:collapse;table-layout:fixed;font-size:var(--font-size-sm)}
.ie-lines th{text-align:left;font-size:var(--font-size-xs);color:var(--text-muted);text-transform:uppercase;letter-spacing:.04em;padding:6px 4px;border-bottom:1px solid var(--border-subtle)}
.ie-lines td{padding:6px 4px;vertical-align:top;border-bottom:1px solid var(--border-subtle)}
.ie-lines input{width:100%;min-width:0;box-sizing:border-box;padding:6px 6px;border:1px solid var(--border-subtle);border-radius:var(--radius-sm);background:var(--surface-input,transparent);color:inherit;font:inherit}
.ie-lines td.ie-num,.ie-lines th.ie-num{text-align:right;font-variant-numeric:tabular-nums}
.ie-lines .ie-err input{border-color:var(--color-danger)}
.ie-wrap{overflow-x:auto}
.ie-two{display:grid;grid-template-columns:minmax(0,1fr);gap:var(--space-5);align-items:start}
@media (min-width:1500px){.ie-two{grid-template-columns:minmax(0,1fr) 340px}}
.ie-results{border:1px solid var(--border-subtle);border-radius:var(--radius-md);margin-top:6px;max-height:260px;overflow:auto}
.ie-results button{display:block;width:100%;text-align:left;padding:8px 12px;background:none;border:0;border-bottom:1px solid var(--border-subtle);color:inherit;cursor:pointer;font:inherit}
.ie-results button:hover{background:rgb(var(--accent-rgb) / 9%)}
.ie-picked{display:flex;justify-content:space-between;align-items:center;gap:var(--space-3);padding:10px 12px;border-radius:var(--radius-md);background:rgb(var(--accent-rgb) / 9%);border:1px solid rgb(var(--accent-rgb) / 22%)}
.ie-foot{display:flex;justify-content:flex-end;gap:var(--space-3);margin-top:var(--space-5)}
.ie-field-label{display:block;font-size:var(--font-size-sm);font-weight:600;margin-bottom:6px}
`;
function useEditorStyles() {
  useStyles();
  React.useEffect(() => {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = STYLES;
    document.head.appendChild(style);
  }, []);
}

const num = (text) => {
  const t = String(text ?? "").replace(/[,₹\s]/g, "");
  if (t === "") return null;
  const v = Number(t);
  return Number.isFinite(v) ? v : NaN;
};
const blank = (s) => (String(s ?? "").trim() === "" ? null : String(s).trim());
const newLine = (opts) => ({ key: Math.random().toString(36).slice(2), description: "", hsnSacCode: opts?.defaultSacCode ?? "", quantity: "1", period: "1", unitPrice: "", discountAmount: "", taxPercent: String(opts?.defaultGstPercent ?? 18) });
const lineFrom = (l) => ({ key: `l${l.lineNumber}`, description: l.description, hsnSacCode: l.hsnSacCode ?? "", quantity: String(l.quantity), period: String(l.period ?? 1), unitPrice: String(l.unitPrice), discountAmount: l.discountAmount ? String(l.discountAmount) : "", taxPercent: String(l.taxPercent) });

/** Client checks, in the same words as the server; the server checks again. */
function checkForm(f, isNew) {
  const errs = {};
  if (isNew && f.mode === "existing" && !f.customerId) errs.customer = "Choose the customer, or switch to New person.";
  if (!f.customerId) {
    if (!blank(f.customerName)) errs.customerName = "Enter the customer's name.";
    if (!blank(f.customerEmail)) errs.customerEmail = "Enter the customer's email.";
    else if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.customerEmail.trim())) errs.customerEmail = "Enter a valid email address.";
    if (isNew && f.mode === "new" && !blank(f.customerMobile)) errs.customerMobile = "Enter the mobile number (it signs the new account in).";
  }
  if (f.customerGstin && !/^[0-9]{2}[A-Z0-9]{13}$/i.test(f.customerGstin.trim())) errs.customerGstin = "A GSTIN is 15 letters and digits.";
  if (!f.invoiceDate) errs.invoiceDate = "Choose the invoice date.";
  if (!f.dueDate) errs.dueDate = "Choose the due date.";
  else if (f.invoiceDate && f.dueDate < f.invoiceDate) errs.dueDate = "The due date cannot be before the invoice date.";
  const d = num(f.discountAmount);
  if (Number.isNaN(d) || (d !== null && d < 0)) errs.discountAmount = "Enter the discount as a number.";
  const a = num(f.adjustmentAmount);
  if (Number.isNaN(a)) errs.adjustmentAmount = "Enter the adjustment as a number.";
  if (a && !blank(f.adjustmentLabel)) errs.adjustmentLabel = "Say what the adjustment is for.";
  const lineErrs = {};
  f.lines.forEach((l) => {
    const q = num(l.quantity), p = num(l.unitPrice), per = num(l.period), dis = num(l.discountAmount), t = num(l.taxPercent);
    let m = null;
    if (!blank(l.description)) m = "Every line needs a description.";
    else if (q === null || Number.isNaN(q) || q < 0) m = "Quantity must be 0 or more.";
    else if (p === null || Number.isNaN(p) || p < 0) m = "Rate must be 0 or more.";
    else if (per === null || Number.isNaN(per) || per <= 0) m = "Period must be more than 0.";
    else if (Number.isNaN(dis) || (dis !== null && dis < 0)) m = "Line discount must be 0 or more.";
    else if (dis && dis > q * per * p) m = "The line discount is more than the line amount.";
    else if (t === null || Number.isNaN(t) || t < 0 || t > 100) m = "GST % must be between 0 and 100.";
    if (m) lineErrs[l.key] = m;
  });
  if (!f.lines.length) errs.lines = "Add at least one line.";
  if (Object.keys(lineErrs).length) errs.lineErrs = lineErrs;
  return errs;
}

function toRequest(f) {
  return {
    customerId: f.customerId ?? null,
    customerName: blank(f.customerName),
    customerEmail: blank(f.customerEmail),
    customerMobile: blank(f.customerMobile),
    customerCompanyName: blank(f.customerCompanyName),
    customerGstin: blank(f.customerGstin)?.toUpperCase() ?? null,
    billingAddress: blank(f.billingAddress),
    locationId: f.locationId ? Number(f.locationId) : null,
    invoiceDate: f.invoiceDate || null,
    dueDate: f.dueDate || null,
    placeOfSupplyStateCode: f.placeOfSupplyStateCode || null,
    discountAmount: num(f.discountAmount) ?? 0,
    tdsCode: f.tdsCode || null,
    adjustmentLabel: blank(f.adjustmentLabel),
    adjustmentAmount: num(f.adjustmentAmount) ?? 0,
    notes: blank(f.notes),
    termsAndConditions: f.termsEditable ? blank(f.termsAndConditions) : null,
    lines: f.lines.map((l) => ({
      description: l.description.trim(),
      hsnSacCode: blank(l.hsnSacCode),
      quantity: num(l.quantity) ?? 0,
      unitPrice: num(l.unitPrice) ?? 0,
      period: num(l.period) ?? 1,
      discountAmount: num(l.discountAmount) ?? 0,
      taxPercent: num(l.taxPercent) ?? 0
    }))
  };
}

function CustomerPicker({ onPick }) {
  const [q, setQ] = React.useState("");
  const [rows, setRows] = React.useState(null);
  const debounced = useDebounced(q);
  React.useEffect(() => {
    const term = debounced.trim();
    if (term.length < 2) { setRows(null); return; }
    let live = true;
    api.get("/customers", { search: term, pageSize: 8 }).then((r) => { if (live) setRows(r.items ?? []); }).catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [debounced]);
  return e.jsxs("div", { children: [
    e.jsx(Input, { label: "Find the customer", placeholder: "Name, email, mobile or company", value: q, onChange: (ev) => setQ(ev.target.value), "data-testid": "ie-customer-search" }),
    rows ? e.jsx("div", { className: "ie-results", "data-testid": "ie-customer-results", children: rows.length
      ? rows.map((c) => e.jsxs("button", { type: "button", onClick: () => onPick(c), children: [
        e.jsx("div", { className: "bf-strong", children: c.fullName }),
        e.jsx("div", { className: "bf-sub", children: [c.email, c.mobileNumber, c.companyName].filter(Boolean).join(" · ") })
      ] }, c.userId))
      : e.jsx("div", { className: "bf-sub", style: { padding: 10 }, children: "No customer matches. Switch to New person to bill someone without an account." }) }) : null
  ] });
}

function Totals({ preview, previewError, previewing }) {
  if (previewError) return e.jsx("div", { className: "bf-note bf-note--warn", "data-testid": "ie-preview-error", children: previewError });
  if (!preview) return e.jsx("div", { className: "bf-sub", children: previewing ? "Working out the totals…" : "Add a line to see the totals." });
  const row = (label, value, cls) => e.jsxs("div", { className: cls, children: [e.jsx("span", { children: label }), e.jsx("span", { children: value })] });
  return e.jsxs("div", { className: "bf-sum", "data-testid": "ie-totals", children: [
    row("Sub total", money(preview.subTotal)),
    preview.discountAmount ? row("Discount", `− ${money(preview.discountAmount)}`) : null,
    row("Taxable value", money(preview.taxableAmount)),
    preview.interState
      ? row(`IGST${preview.igstPercent ? ` ${preview.igstPercent}%` : ""}`, money(preview.igstAmount))
      : e.jsxs(e.Fragment, { children: [
        row(`CGST${preview.cgstPercent ? ` ${preview.cgstPercent}%` : ""}`, money(preview.cgstAmount)),
        row(`SGST${preview.sgstPercent ? ` ${preview.sgstPercent}%` : ""}`, money(preview.sgstAmount))
      ] }),
    preview.tdsAmount ? row(preview.tdsLabel ?? "TDS", `− ${money(preview.tdsAmount)}`) : null,
    preview.adjustmentAmount ? row(preview.adjustmentLabel ?? "Adjustment", money(preview.adjustmentAmount)) : null,
    preview.roundOffAmount ? row("Round off", money(preview.roundOffAmount)) : null,
    row("Invoice total", money(preview.totalAmount), "bf-sum__total"),
    previewing ? e.jsx("div", { className: "bf-sub", children: "Updating…" }) : null
  ] });
}

/**
 * The editor page. invoiceId null = new invoice. onDone(invoice) after a save, onCancel to go back.
 */
export function InvoiceEditor({ invoiceId, onDone, onCancel }) {
  useEditorStyles();
  const toast = useToast();
  const isNew = !invoiceId;
  const [opts, setOpts] = React.useState(null);
  const [orig, setOrig] = React.useState(null);
  const [f, setF] = React.useState(null);
  const [loadError, setLoadError] = React.useState(null);
  const [errors, setErrors] = React.useState({});
  const [preview, setPreview] = React.useState(null);
  const [previewError, setPreviewError] = React.useState(null);
  const [previewing, setPreviewing] = React.useState(false);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    let live = true;
    Promise.all([api.get("/invoices/edit-options"), isNew ? Promise.resolve(null) : api.get(`/invoices/${invoiceId}/edit`)])
      .then(([o, inv]) => {
        if (!live) return;
        setOpts(o);
        if (inv) {
          setOrig(inv);
          setPreview(inv.totals);
          setF({
            mode: "existing", customerId: inv.customerId, customerName: inv.customerName ?? "", customerEmail: inv.customerEmail ?? "",
            customerMobile: inv.customerMobile ?? "", customerCompanyName: inv.customerCompanyName ?? "", customerGstin: inv.customerGstin ?? "",
            billingAddress: inv.billingAddress ?? "", locationId: String(inv.locationId ?? ""), invoiceDate: inv.invoiceDate, dueDate: inv.dueDate,
            placeOfSupplyStateCode: inv.placeOfSupplyStateCode ?? o.homeStateCode, discountAmount: inv.discountAmount ? String(inv.discountAmount) : "",
            tdsCode: inv.tdsCode ?? "", adjustmentLabel: inv.adjustmentLabel ?? "", adjustmentAmount: inv.adjustmentAmount ? String(inv.adjustmentAmount) : "",
            notes: inv.notes ?? "", termsAndConditions: inv.termsAndConditions ?? "", termsEditable: inv.source === "Manual",
            lines: inv.totals.lines.map(lineFrom)
          });
        } else {
          const today = istToday();
          setF({
            mode: "existing", customerId: null, customerName: "", customerEmail: "", customerMobile: "", customerCompanyName: "", customerGstin: "",
            billingAddress: "", locationId: String(o.defaultLocationId ?? ""), invoiceDate: today, dueDate: addDays(today, o.dueDays ?? 7),
            placeOfSupplyStateCode: o.homeStateCode, discountAmount: "", tdsCode: "", adjustmentLabel: "", adjustmentAmount: "",
            notes: "", termsAndConditions: o.defaultTerms ?? "", termsEditable: true, lines: [newLine(o)]
          });
        }
      })
      .catch((error) => { if (live) setLoadError(errorText(error, "Could not open the invoice.")); });
    return () => { live = false; };
  }, [invoiceId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Live totals from the server, a moment after the last keystroke.
  const figures = f ? JSON.stringify([f.lines.map((l) => [l.description, l.quantity, l.period, l.unitPrice, l.discountAmount, l.taxPercent]), f.discountAmount, f.tdsCode, f.adjustmentAmount, f.adjustmentLabel, f.placeOfSupplyStateCode]) : "";
  const debouncedFigures = useDebounced(figures, 450);
  React.useEffect(() => {
    if (!f || (orig && !orig.editable)) return;
    const errs = checkForm({ ...f, customerId: f.customerId ?? -1, customerName: "x", customerEmail: "x@x.x", customerMobile: "1" }, false);
    delete errs.invoiceDate; delete errs.dueDate;
    if (Object.keys(errs).length) { setPreviewError(errs.lines ?? Object.values(errs.lineErrs ?? {})[0] ?? Object.values(errs)[0]); return; }
    let live = true;
    setPreviewing(true);
    api.post(`/invoices/edit-preview${invoiceId ? `?invoiceId=${invoiceId}` : ""}`, toRequest(f))
      .then((p) => { if (live) { setPreview(p); setPreviewError(null); } })
      .catch((error) => { if (live) setPreviewError(errorText(error, "Could not work out the totals.")); })
      .finally(() => { if (live) setPreviewing(false); });
    return () => { live = false; };
  }, [debouncedFigures]); // eslint-disable-line react-hooks/exhaustive-deps

  if (loadError) return e.jsx(EmptyState, { title: "Could not open the invoice", description: loadError });
  if (!f || !opts) return e.jsx(Spinner, { center: true });

  const set = (patch) => {
    setF((old) => ({ ...old, ...patch }));
    setErrors((x) => { const y = { ...x }; for (const k of Object.keys(patch)) delete y[k]; if (patch.lines) delete y.lines; return y; });
  };
  const setLine = (key, patch) => {
    setF((old) => ({ ...old, lines: old.lines.map((l) => (l.key === key ? { ...l, ...patch } : l)) }));
    // A corrected line loses its old error straight away; the rest are checked again on save.
    setErrors((x) => (x.lineErrs?.[key] ? { ...x, lineErrs: Object.fromEntries(Object.entries(x.lineErrs).filter(([k]) => k !== key)) } : x));
  };
  const isQuotation = orig?.source === "Quotation";
  const locked = orig && !orig.editable;
  const title = isNew ? "New invoice" : `Edit invoice ${orig.invoiceNumber}`;

  const pickCustomer = async (c) => {
    try {
      const d = await api.get(`/invoices/customer-defaults/${c.userId}`);
      set({ customerId: d.customerId, customerName: d.fullName ?? "", customerEmail: d.email ?? "", customerMobile: d.mobileNumber ?? "",
        customerCompanyName: d.companyName ?? "", customerGstin: d.gstin ?? "", billingAddress: d.billingAddress ?? "",
        ...(d.locationId ? { locationId: String(d.locationId) } : {}),
        ...(d.gstin && /^[0-9]{2}/.test(d.gstin) ? { placeOfSupplyStateCode: d.gstin.slice(0, 2) } : {}) });
      setErrors((x) => ({ ...x, customer: undefined }));
    } catch (error) {
      toast.error(errorText(error, "Could not load the customer."));
    }
  };

  const save = async () => {
    const errs = checkForm(f, isNew);
    setErrors(errs);
    if (Object.keys(errs).length) { toast.error("Please correct the highlighted fields."); return; }
    setBusy(true);
    try {
      const body = toRequest(f);
      const saved = isNew ? await api.post("/invoices/manual", body) : await api.put(`/invoices/${invoiceId}/edit`, body);
      toast.success(isNew ? `Invoice ${saved.invoiceNumber} created. The customer has been notified in the app.` : `Invoice ${saved.invoiceNumber} saved.`);
      onDone?.(saved);
    } catch (error) {
      toast.error(errorText(error, "Could not save the invoice."));
    } finally {
      setBusy(false);
    }
  };

  const stateOptions = opts.states.map((s) => ({ value: s.code, label: `${s.name} (${s.code})${s.code === opts.homeStateCode ? " — same state, CGST + SGST" : ""}` }));
  const tdsOptions = [{ value: "", label: "No TDS" }, ...opts.tdsOptions.map((t) => ({ value: t.code, label: t.label }))];
  if (f.tdsCode && !opts.tdsOptions.some((t) => t.code === f.tdsCode)) tdsOptions.push({ value: f.tdsCode, label: `${f.tdsCode} (kept as issued)` });
  const lineErrs = errors.lineErrs ?? {};
  const dis = locked;

  const customerPanel = e.jsxs("div", { className: "bf-panel", children: [
    e.jsx("h3", { className: "bf-panel__title", children: "Bill to" }),
    isNew ? e.jsx("div", { style: { marginBottom: 12 }, children: e.jsx("div", { className: "bf-chips", children: [["existing", "Existing customer"], ["new", "New person"]].map(([v, l]) =>
      e.jsx("button", { type: "button", className: `bf-chip${f.mode === v ? " is-active" : ""}`, "aria-pressed": f.mode === v, "data-testid": `ie-mode-${v}`,
        onClick: () => set(v === "new" ? { mode: v, customerId: null } : { mode: v }), children: l }, v)) }) }) : null,
    isNew && f.mode === "existing" && !f.customerId ? e.jsxs("div", { children: [
      e.jsx(CustomerPicker, { onPick: pickCustomer }),
      errors.customer ? e.jsx("div", { className: "bf-red bf-sub", style: { marginTop: 6 }, children: errors.customer }) : null
    ] }) : e.jsxs("div", { className: "form-stack", children: [
      f.customerId ? e.jsxs("div", { className: "ie-picked", "data-testid": "ie-picked", children: [
        e.jsxs("div", { children: [e.jsx("div", { className: "bf-strong", children: f.customerName || "Customer" }), e.jsx("div", { className: "bf-sub", children: f.customerEmail })] }),
        isNew ? e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => set({ customerId: null }), children: "Change" })
          : isQuotation ? e.jsx("span", { className: "bf-sub", children: "Stays with the quotation's customer" }) : null
      ] }) : e.jsx("div", { className: "bf-note bf-note--info", children: "A customer account is created for this person when the invoice is saved (or the existing one is used if the email or mobile is already registered). They can sign in with Forgot password or Google." }),
      e.jsxs("div", { className: "ie-grid", children: [
        e.jsx(Input, { label: "Name on invoice", required: true, maxLength: 150, value: f.customerName, error: errors.customerName, disabled: dis, onChange: (ev) => set({ customerName: ev.target.value }), "data-testid": "ie-name" }),
        e.jsx(Input, { label: "Email", required: true, type: "email", maxLength: 256, value: f.customerEmail, error: errors.customerEmail, disabled: dis || (isQuotation && !!f.customerId), onChange: (ev) => set({ customerEmail: ev.target.value }), "data-testid": "ie-email" }),
        e.jsx(Input, { label: "Mobile", required: isNew && f.mode === "new", maxLength: 20, value: f.customerMobile, error: errors.customerMobile, disabled: dis, onChange: (ev) => set({ customerMobile: ev.target.value }), "data-testid": "ie-mobile" }),
        e.jsx(Input, { label: "Company", maxLength: 200, value: f.customerCompanyName, disabled: dis, onChange: (ev) => set({ customerCompanyName: ev.target.value }) }),
        e.jsx(Input, { label: "Customer GSTIN", maxLength: 15, value: f.customerGstin, error: errors.customerGstin, disabled: dis, onChange: (ev) => {
          const g = ev.target.value.toUpperCase();
          set({ customerGstin: g, ...(/^[0-9]{2}[A-Z0-9]{13}$/.test(g) && opts.states.some((s) => s.code === g.slice(0, 2)) ? { placeOfSupplyStateCode: g.slice(0, 2) } : {}) });
        }, "data-testid": "ie-gstin" })
      ] }),
      e.jsxs("div", { children: [
        e.jsx("label", { className: "ie-field-label", children: "Billing address" }),
        e.jsx("textarea", { className: "bf-textarea", maxLength: 500, value: f.billingAddress, disabled: dis, onChange: (ev) => set({ billingAddress: ev.target.value }), placeholder: "Printed under Bill To. Leave empty to use the customer's profile address." })
      ] })
    ] })
  ] });

  const detailsPanel = e.jsxs("div", { className: "bf-panel", children: [
    e.jsx("h3", { className: "bf-panel__title", children: "Invoice details" }),
    e.jsxs("div", { className: "ie-grid", children: [
      e.jsx(Input, { label: "Invoice date", type: "date", required: true, value: f.invoiceDate, error: errors.invoiceDate, disabled: dis, onChange: (ev) => set({ invoiceDate: ev.target.value }), "data-testid": "ie-date" }),
      e.jsx(Input, { label: "Due date", type: "date", required: true, value: f.dueDate, error: errors.dueDate, disabled: dis, onChange: (ev) => set({ dueDate: ev.target.value }), "data-testid": "ie-due" }),
      opts.locations.length > 1 ? e.jsx(Select, { label: "Location", value: f.locationId, disabled: dis, onChange: (ev) => set({ locationId: ev.target.value }), options: opts.locations.map((l) => ({ value: String(l.locationId), label: l.locationName })) }) : null,
      e.jsx(Select, { label: "Place of supply", value: f.placeOfSupplyStateCode, disabled: dis, onChange: (ev) => set({ placeOfSupplyStateCode: ev.target.value }), options: stateOptions, "data-testid": "ie-place" })
    ] })
  ] });

  const linesPanel = e.jsxs("div", { className: "bf-panel", children: [
    e.jsx("h3", { className: "bf-panel__title", children: "Lines" }),
    e.jsx("div", { className: "ie-wrap", children: e.jsxs("table", { className: "ie-lines", "data-testid": "ie-lines", children: [
      e.jsx("thead", { children: e.jsxs("tr", { children: [
        e.jsx("th", { style: { width: 28 }, children: "#" }), e.jsx("th", { children: "Description" }), e.jsx("th", { style: { width: 96 }, children: "HSN/SAC" }),
        e.jsx("th", { className: "ie-num", style: { width: 70 }, children: "Qty" }), e.jsx("th", { className: "ie-num", style: { width: 70 }, children: "Period" }),
        e.jsx("th", { className: "ie-num", style: { width: 110 }, children: "Rate ₹" }), e.jsx("th", { className: "ie-num", style: { width: 100 }, children: "Discount ₹" }),
        e.jsx("th", { className: "ie-num", style: { width: 66 }, children: "GST %" }), e.jsx("th", { className: "ie-num", style: { width: 120 }, children: "Total incl. GST" }), e.jsx("th", { style: { width: 34 } })
      ] }) }),
      e.jsx("tbody", { children: f.lines.map((l, i) => {
        const p = preview?.lines?.[i];
        const err = lineErrs[l.key];
        const cell = (field, props) => e.jsx("td", { className: props?.num ? "ie-num" : undefined, children: e.jsx("input", { value: l[field], disabled: dis, inputMode: props?.num ? "decimal" : undefined, maxLength: props?.max, "aria-label": `${field} line ${i + 1}`, "data-testid": `ie-line-${i}-${field}`, onChange: (ev) => setLine(l.key, { [field]: ev.target.value }) }) });
        return e.jsxs(React.Fragment, { children: [
          e.jsxs("tr", { className: err ? "ie-err" : undefined, children: [
            e.jsx("td", { children: i + 1 }),
            cell("description", { max: 500 }), cell("hsnSacCode", { max: 20 }), cell("quantity", { num: 1 }), cell("period", { num: 1 }),
            cell("unitPrice", { num: 1 }), cell("discountAmount", { num: 1 }), cell("taxPercent", { num: 1 }),
            e.jsx("td", { className: "ie-num", children: p ? money(p.totalAmount) : "—" }),
            e.jsx("td", { children: dis || f.lines.length === 1 ? null : e.jsx("button", { type: "button", className: "btn btn--ghost btn--sm", "aria-label": `Remove line ${i + 1}`, title: "Remove line", onClick: () => set({ lines: f.lines.filter((x) => x.key !== l.key) }), children: "✕" }) })
          ] }),
          err ? e.jsx("tr", { children: e.jsx("td", { colSpan: 10, className: "bf-red bf-sub", children: err }) }) : null
        ] }, l.key);
      }) })
    ] }) }),
    dis ? null : e.jsx("div", { style: { marginTop: 10 }, children: e.jsx(Button, { size: "sm", variant: "outline", onClick: () => set({ lines: [...f.lines, newLine(opts)] }), disabled: f.lines.length >= 200, "data-testid": "ie-add-line", children: "+ Add line" }) }),
    e.jsx("div", { className: "bf-sub", style: { marginTop: 8 }, children: "Amount = Qty × Period × Rate − Discount, plus GST. A line with Qty 0 and Rate 0 prints as a heading." }),
    errors.lines ? e.jsx("div", { className: "bf-red bf-sub", children: errors.lines }) : null
  ] });

  const extrasPanel = e.jsxs("div", { className: "bf-panel", children: [
    e.jsx("h3", { className: "bf-panel__title", children: "Discount, TDS and notes" }),
    e.jsxs("div", { className: "ie-grid", children: [
      e.jsx(Input, { label: "Discount on the total (₹)", inputMode: "decimal", value: f.discountAmount, error: errors.discountAmount, disabled: dis, onChange: (ev) => set({ discountAmount: ev.target.value }), "data-testid": "ie-discount" }),
      e.jsx(Select, { label: "TDS", value: f.tdsCode, disabled: dis, onChange: (ev) => set({ tdsCode: ev.target.value }), options: tdsOptions, "data-testid": "ie-tds" }),
      e.jsx(Input, { label: "Adjustment label", maxLength: 50, value: f.adjustmentLabel, error: errors.adjustmentLabel, disabled: dis, onChange: (ev) => set({ adjustmentLabel: ev.target.value }) }),
      e.jsx(Input, { label: "Adjustment (₹, minus to reduce)", inputMode: "decimal", value: f.adjustmentAmount, error: errors.adjustmentAmount, disabled: dis, onChange: (ev) => set({ adjustmentAmount: ev.target.value }), "data-testid": "ie-adjustment" })
    ] }),
    e.jsxs("div", { style: { marginTop: 12 }, children: [
      e.jsx("label", { className: "ie-field-label", children: "Notes" }),
      e.jsx("textarea", { className: "bf-textarea", maxLength: 500, value: f.notes, disabled: dis, onChange: (ev) => set({ notes: ev.target.value }) })
    ] }),
    e.jsxs("div", { style: { marginTop: 12 }, children: [
      e.jsx("label", { className: "ie-field-label", children: "Terms & conditions" }),
      f.termsEditable
        ? e.jsxs(e.Fragment, { children: [
          e.jsx("textarea", { className: "bf-textarea", style: { minHeight: 120 }, maxLength: 2000, value: f.termsAndConditions, disabled: dis, onChange: (ev) => set({ termsAndConditions: ev.target.value }), "data-testid": "ie-terms" }),
          e.jsx("div", { className: "bf-sub", children: `${f.termsAndConditions.length} / 2000 · leave empty to print the standard invoice terms` })
        ] })
        : e.jsx("div", { className: "bf-sub", children: "This invoice prints the standard invoice terms (Invoices → Terms & Conditions)." })
    ] })
  ] });

  return e.jsxs("div", { "data-testid": "invoice-editor", children: [
    e.jsx(Crumbs, { items: [{ label: "Billing & Finance" }, { label: "Invoices", to: "/admin/billing/invoices" }, ...(orig ? [{ label: orig.invoiceNumber, to: `/admin/billing/invoices/${orig.invoiceId}` }] : []), { label: isNew ? "New invoice" : "Edit" }] }),
    e.jsx(PageHeader, {
      title,
      description: isNew
        ? "An invoice typed in here, with no quotation behind it. It gets the next invoice number, and the customer sees it in the app straight away."
        : `${isQuotation ? `Raised from ${orig.quotationNumber}. ` : ""}An invoice can be changed until a payment is recorded against it. Every change is kept in the audit log.`,
      actions: e.jsxs("div", { className: "bf-head-actions", children: [
        orig ? pill(isQuotation ? "From quotation" : "Manual", "info") : null,
        locked ? pill("Locked", "neutral") : null
      ] })
    }),
    locked ? e.jsx("div", { className: "bf-note bf-note--warn", style: { marginBottom: 16 }, "data-testid": "ie-locked", children: orig.lockedReason ?? "This invoice can no longer be edited." }) : null,
    e.jsxs("div", { className: "ie-two", children: [
      e.jsxs("div", { children: [customerPanel, detailsPanel, linesPanel, extrasPanel] }),
      e.jsx("div", { style: { position: "sticky", top: 16 }, children: e.jsxs("div", { className: "bf-panel", children: [
        e.jsx("h3", { className: "bf-panel__title", children: "Totals" }),
        e.jsx(Totals, { preview, previewError: locked ? null : previewError, previewing }),
        orig && preview && Math.abs(preview.totalAmount - orig.totals.totalAmount) > 0.004
          ? e.jsx("div", { className: "bf-sub", style: { marginTop: 8 }, "data-testid": "ie-was", children: `Was ${money(orig.totals.totalAmount)}` }) : null,
        e.jsxs("div", { className: "ie-foot", children: [
          e.jsx(Button, { variant: "outline", onClick: onCancel, disabled: busy, children: locked ? "Back" : "Cancel" }),
          locked ? null : e.jsx(Button, { className: "btn--gold", onClick: save, loading: busy, disabled: busy, "data-testid": "ie-save", children: isNew ? "Create invoice" : "Save changes" })
        ] })
      ] }) })
    ] })
  ] });
}
