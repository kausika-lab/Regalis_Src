// admin-add-customer kit (30 Nov 2026): frontend part.
//   node apply.mjs <frontend dir>
// Copies the new chunk and patches the Customers page. String edits must each match exactly once; an edit
// already present is skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the chunk
// uses. Any anchor not found stops the script before that file is written.
//
//   assets/AdminAddCustomer-AAC1.js   new: the "Add New Customer" dialog (POST /api/customers)
//   AdminCustomersPages-IA5T7i_C.js   list page: "Add New Customer" button in the page header, shown only
//                                     with CUSTOMER.CREATE; after a create the list reloads and the new
//                                     customer's page opens. Detail page: unchanged.
//   sw.js                             precache revisions for both chunks and index.html
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "admin-add-customer-1";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();

// ---- new chunk ----------------------------------------------------------------------------------------------
const NEW = ["AdminAddCustomer-AAC1.js"];
for (const f of NEW) {
  const src = path.join(HERE, "assets", f);
  const dst = A(f);
  const same = fs.existsSync(dst) && fs.readFileSync(dst).equals(fs.readFileSync(src));
  if (!same) {
    fs.copyFileSync(src, dst);
    changed.add(f);
  }
  console.log(`OK  - ${f}${same ? " (already there)" : " copied"}`);
}

function patch(file, edits) {
  const p = A(file);
  if (!fs.existsSync(p)) throw new Error(`${file} not found in ${front}/assets`);
  let t = fs.readFileSync(p, "utf8");
  const start = t;
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    if (t.split(to).length - 1 === 1) {
      console.log(`OK  - ${file}: ${name} (already done)`);
      continue;
    }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${file}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${file}: ${name}`);
  }
  if (t !== start) {
    fs.writeFileSync(p, t, "utf8");
    changed.add(file);
  }
}

const EDITS = {
  "AdminCustomersPages-IA5T7i_C.js": [
    [
      "import the dialog",
      `import { displayPhone } from "./PhoneField-PH1.js";
`,
      `import { displayPhone } from "./PhoneField-PH1.js";
import { AddCustomerDialog } from "./AdminAddCustomer-AAC1.js";
`
    ],
    [
      "list: permission and dialog state",
      `  // No "Add Customer" here: customers register themselves on the Customer Portal.
`,
      `  // admin-add-customer kit: "Add New Customer" for CUSTOMER.CREATE (POST /api/customers refuses without it too).
  const canCreate = usePermission("CUSTOMER.CREATE");
  const [adding, setAdding] = React.useState(false);
`
    ],
    [
      "list: header button and dialog",
      `    el(PageHeader, {
      title: "Customers",
      description: "All customers registered on the Customer Portal."
    }),
`,
      `    el(PageHeader, {
      title: "Customers",
      description: "All customers registered on the Customer Portal or added here by an administrator.",
      actions: canCreate
        ? el(Button, { onClick: () => setAdding(true), "data-testid": "add-customer" }, "Add New Customer")
        : null
    }),
    canCreate && adding
      ? el(AddCustomerDialog, {
          onClose: () => setAdding(false),
          onCreated: (created) => {
            setAdding(false);
            load();
            navigate(\`/admin/customers/\${created.userId}\`);
          }
        })
      : null,
`
    ]
  ]
};

for (const [file, edits] of Object.entries(EDITS)) patch(file, edits);

// ---- sw.js --------------------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
const before = sw;
for (const f of [...NEW, ...Object.keys(EDITS)]) {
  const url = `assets/${f}`;
  const re = new RegExp(`\\{url:"${url.replace(/[.\-]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${url}",revision:"${REV}"}`);
  else {
    const anchor = '{url:"index.html"';
    if (!sw.includes(anchor)) throw new Error("sw.js: no index.html entry to insert before");
    sw = sw.replace(anchor, `{url:"${url}",revision:"${REV}"},${anchor}`);
  }
}
if (!/\{url:"index\.html",revision:(null|"[^"]*")\}/.test(sw)) throw new Error("sw.js: no index.html revision entry");
sw = sw.replace(/\{url:"index\.html",revision:(null|"[^"]*")\}/, `{url:"index.html",revision:"${REV}"}`);
if (sw !== before) fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV}${sw === before ? " (already done)" : ""}`);
