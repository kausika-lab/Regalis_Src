// invoice-edit kit (16 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Copies the new editor chunk and patches the Invoices pages. Idempotent; every edit must
// match exactly once or the file is not written. CRLF line ends are kept.
//
//   assets/InvoiceEditor-IE1.js     NEW  the New invoice / Edit invoice screen (live totals from the server)
//   assets/BillingMoneyIn-BF1.js    Invoices list: "+ New invoice" (INVOICE.CREATE) opens ?new=1;
//                                   row "Edit" and detail-page "Edit" (INVOICE.EDIT) open /invoices/:id?edit=1,
//                                   shown only while the invoice is Due, nothing is paid and it is not a
//                                   booking invoice (the server decides finally and says why when locked);
//                                   the page description no longer says "never an edit"
//   sw.js                           precache: BillingMoneyIn-BF1 revision bumped, InvoiceEditor-IE1 added
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const here = path.dirname(fileURLToPath(import.meta.url));

for (const name of ["InvoiceEditor-IE1.js"]) {
  fs.copyFileSync(path.join(here, "assets", name), path.join(front, "assets", name));
  console.log(`OK  - assets/${name} copied`);
}

function patch(rel, edits) {
  const p = path.join(front, rel);
  if (!fs.existsSync(p)) throw new Error(`${rel} not found in ${front}`);
  const raw = fs.readFileSync(p, "utf8");
  const crlf = raw.includes("\r\n");
  let t = crlf ? raw.replace(/\r\n/g, "\n") : raw;
  for (const [name, from, to] of edits) {
    if (t.split(to).length - 1 === 1) { console.log(`OK  - ${rel}: ${name} (already done)`); continue; }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${rel}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${rel}: ${name}`);
  }
  fs.writeFileSync(p, crlf ? t.replace(/\n/g, "\r\n") : t, "utf8");
}

patch("assets/BillingMoneyIn-BF1.js", [
  [
    "import the editor",
    `import { QuotationPaymentsPanel } from "./QuotationPayments-QP1.js";`,
    `import { QuotationPaymentsPanel } from "./QuotationPayments-QP1.js";
/* invoice-edit kit: + New invoice and Edit. */
import { InvoiceEditor } from "./InvoiceEditor-IE1.js";
const ieQuery = (name) => new URLSearchParams(window.location.search).get(name) === "1";
/** Edit is offered while the invoice is Due, nothing is paid and it is not a booking invoice; the server has the last word. */
const ieEditable = (inv) => (inv.status === 1 || inv.status === 6) && Number(inv.paidAmount) === 0 && !inv.bookingId;`,
  ],
  [
    "row Edit action",
    `    canEdit && inv.status === 1 ? e.jsx(Button, { size: "sm", variant: "ghost", loading: busy, disabled: busy, onClick: send, children: "Mark sent" }) : null,`,
    `    canEdit && ieEditable(inv) ? e.jsx(Button, { size: "sm", variant: "ghost", onClick: () => navigate(\`/admin/billing/invoices/\${inv.invoiceId}?edit=1\`), children: "Edit" }) : null,
    canEdit && inv.status === 1 ? e.jsx(Button, { size: "sm", variant: "ghost", loading: busy, disabled: busy, onClick: send, children: "Mark sent" }) : null,`,
  ],
  [
    "list: create permission",
    `  const canEdit = usePermission("INVOICE.EDIT");
  const [search, setSearch] = React.useState("");`,
    `  const canEdit = usePermission("INVOICE.EDIT");
  const canCreate = usePermission("INVOICE.CREATE"); // invoice-edit kit
  const [search, setSearch] = React.useState("");`,
  ],
  [
    "list: editor on ?new=1",
    `  const missingGstin = data?.items?.some((i) => !i.companyGstin);
`,
    `  const missingGstin = data?.items?.some((i) => !i.companyGstin);
  if (canCreate && ieQuery("new")) return e.jsx(InvoiceEditor, { invoiceId: null,
    onCancel: () => navigate("/admin/billing/invoices"), onDone: (saved) => navigate(\`/admin/billing/invoices/\${saved.invoiceId}\`) });
`,
  ],
  [
    "list: description",
    `description: "Every GST invoice issued by the system. An issued invoice is a snapshot — corrections are a cancellation, never an edit. Payments taken at the desk or by bank are recorded here.",`,
    `description: "Every GST invoice issued by the system. An invoice raised from a quotation, or typed in with + New invoice, can be edited until a payment is recorded; after that, corrections are a cancellation. Payments taken at the desk or by bank are recorded here.",`,
  ],
  [
    "list: + New invoice button",
    `        canEdit ? e.jsx(Button, { variant: "outline", onClick: () => setTerms(true), children: "Terms & Conditions" }) : null
      ] })`,
    `        canEdit ? e.jsx(Button, { variant: "outline", onClick: () => setTerms(true), children: "Terms & Conditions" }) : null,
        canCreate ? e.jsx(Button, { className: "btn--gold", onClick: () => navigate("/admin/billing/invoices?new=1"), "data-testid": "ie-new", children: "+ New invoice" }) : null
      ] })`,
  ],
  [
    "detail: edit permission",
    `  const canPrint = usePermission("INVOICE.PRINT");
  const seesReminders = usePermission("COMPLIANCE.VIEW");`,
    `  const canPrint = usePermission("INVOICE.PRINT");
  const canEditInvoice = usePermission("INVOICE.EDIT"); // invoice-edit kit
  const seesReminders = usePermission("COMPLIANCE.VIEW");`,
  ],
  [
    "detail: editor on ?edit=1",
    `  if (!inv) return loading ? e.jsx(Spinner, { center: true }) : e.jsx(EmptyState, { title: "Invoice not found" });
  const cancelled = inv.status === 4 || inv.status === 5;`,
    `  if (canEditInvoice && ieQuery("edit")) return e.jsx(InvoiceEditor, { key: id, invoiceId: Number(id),
    onCancel: () => navigate(\`/admin/billing/invoices/\${id}\`), onDone: () => { navigate(\`/admin/billing/invoices/\${id}\`); setTick((t) => t + 1); } });
  if (!inv) return loading ? e.jsx(Spinner, { center: true }) : e.jsx(EmptyState, { title: "Invoice not found" });
  const cancelled = inv.status === 4 || inv.status === 5;`,
  ],
  [
    "detail: Edit button",
    `        e.jsx(Button, { variant: "outline", onClick: () => navigate(\`/admin/billing/ledger/customer/\${inv.customerId}\`), children: "Customer ledger" }),`,
    `        canEditInvoice && ieEditable(inv) ? e.jsx(Button, { variant: "outline", onClick: () => navigate(\`/admin/billing/invoices/\${inv.invoiceId}?edit=1\`), "data-testid": "ie-edit", children: "Edit" }) : null,
        e.jsx(Button, { variant: "outline", onClick: () => navigate(\`/admin/billing/ledger/customer/\${inv.customerId}\`), children: "Customer ledger" }),`,
  ],
]);

patch("sw.js", [
  [
    "precache revisions",
    `{url:"assets/BillingMoneyIn-BF1.js",revision:"quotation-payment-1"},`,
    `{url:"assets/BillingMoneyIn-BF1.js",revision:"invoice-edit-1"},{url:"assets/InvoiceEditor-IE1.js",revision:"invoice-edit-1"},`,
  ],
]);
