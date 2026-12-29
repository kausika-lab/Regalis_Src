// documents kit (24 Dec 2026): the Documents module, frontend part.
//   node apply.mjs <frontend dir>
// Copies assets/DocumentPages-DC1.js and patches index-DI5X4c9f.js with string edits that must each match exactly
// once (it expects the crm and wifi kits, which are in the repo frontend). Idempotent: an edit already present is
// skipped. CRLF chunks are handled. Fails loudly, and writes nothing for that file, when an anchor is not found once.
//
// Existing behaviour is untouched; every edit only ADDS:
//   index-DI5X4c9f.js   lazy chunks; admin routes /admin/documents, /admin/documents/customer/:id, /admin/documents/lists
//                       (DOC.VIEW), /admin/documents/send (DOC.SEND), /admin/documents/own[/:id] (DOC.OWN),
//                       /admin/documents/settings (DOC.SETTINGS); customer routes /documents, /documents/:key and the
//                       /portal/documents redirect; the amber count beside a sidebar item whose route is /documents
//   sw.js               revisions for the changed and new files
// The sidebar items themselves are MST_Menu rows (ADM_DOCUMENTS, CUST_DOCUMENTS) added by the migration.
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "documents-2"; // documents-2 (25 Dec): Customer documents switched off
const here = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();
const NEW_FILES = ["DocumentPages-DC1.js"];

function patchFile(p, label, edits) {
  let t = fs.readFileSync(p, "utf8");
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    const n = t.split(from).length - 1;
    if (t.includes(to)) console.log(`OK  - ${label}: ${name} (already done)`);
    else if (n === 1) {
      t = t.replace(from, () => to);
      console.log(`OK  - ${label}: ${name}`);
      changed.add(label);
    } else throw new Error(`${label}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
  }
  fs.writeFileSync(p, t, "utf8");
}
const patch = (file, edits) => patchFile(A(file), file, edits);

// ---- new files ------------------------------------------------------------------------------
for (const f of NEW_FILES) {
  const src = path.join(here, "assets", f);
  const dst = A(f);
  const same = fs.existsSync(dst) && fs.readFileSync(dst, "utf8") === fs.readFileSync(src, "utf8");
  if (!same) {
    fs.copyFileSync(src, dst);
    changed.add(f);
  }
  console.log(`OK  - ${f} ${same ? "(already there)" : "copied"}`);
}

// ---- index: lazy chunks, routes, sidebar badge ------------------------------------------------
const lazy = (name, exp) => `${name}=fe(()=>ce(()=>import("./DocumentPages-DC1.js")),"${exp}"),`;
const LAZY =
  lazy("RGdocList", "AdminDocumentsPage") +
  lazy("RGdocCustomer", "AdminDocCustomerPage") +
  lazy("RGdocSend", "AdminDocSendPage") +
  lazy("RGdocOwn", "AdminOwnDocumentsPage") +
  lazy("RGdocOwnOne", "AdminOwnDocPage") +
  lazy("RGdocLists", "AdminDocListsPage") +
  lazy("RGdocSettings", "AdminDocSettingsPage") +
  lazy("RGdocMine", "PortalDocumentsPage") +
  lazy("RGdocMineOne", "PortalDocumentPage") +
  lazy("RGdocBadge", "DocNavBadge");
const route = (p, c) => `g.jsx(P,{path:"${p}",element:g.jsx(${c},{})}),`;
const guard = (perm, routes) => `g.jsxs(P,{element:g.jsx(Ne,{permission:"${perm}"}),children:[${routes.slice(0, -1)}]}),`;
const ADMIN_ROUTES =
  guard("DOC.VIEW", route("/admin/documents", "RGdocList") + route("/admin/documents/customer/:id", "RGdocCustomer") + route("/admin/documents/lists", "RGdocLists")) +
  guard("DOC.SEND", route("/admin/documents/send", "RGdocSend")) +
  guard("DOC.OWN", route("/admin/documents/own", "RGdocOwn") + route("/admin/documents/own/:id", "RGdocOwnOne")) +
  guard("DOC.SETTINGS", route("/admin/documents/settings", "RGdocSettings"));
const redirect = (from, to) => `g.jsx(P,{path:"${from}",element:g.jsx(Os,{to:"${to}",replace:!0})}),`;
const CUSTOMER_ROUTES = route("/documents", "RGdocMine") + route("/documents/:key", "RGdocMineOne") + redirect("/portal/documents", "/documents");

const ENQUIRE_LAZY = 'RGcrmEnquire=fe(()=>ce(()=>import("./CrmEnquirePage-CRM1.js")),"CrmEnquirePage"),';
const ACCESS_LOGS = 'g.jsx(P,{element:g.jsx(Ne,{permission:"ACCESS.VIEW"}),children:g.jsx(P,{path:"/admin/access/logs",element:g.jsx(m3,{})})}),';
const WIFI_REDIRECT = 'g.jsx(P,{path:"/portal/wifi",element:g.jsx(Os,{to:"/wifi",replace:!0})}),';
const NAV_LEAF = 'title:t.displayName,children:[g.jsx(i,{size:18}),g.jsx("span",{className:"portal__nav-label",children:t.displayName})]}):g.jsx(g.Fragment,{children:(t.children';
const NAV_LEAF_BADGE = NAV_LEAF.replace(
  'children:t.displayName})]})',
  'children:t.displayName}),t.route==="/documents"?g.jsx(M.Suspense,{fallback:null,children:g.jsx(RGdocBadge,{})}):null]})'
);
patch("index-DI5X4c9f.js", [
  ["Documents chunks", ENQUIRE_LAZY, ENQUIRE_LAZY + LAZY],
  ["admin routes /admin/documents", ACCESS_LOGS, ACCESS_LOGS + ADMIN_ROUTES],
  ["customer routes /documents", WIFI_REDIRECT, WIFI_REDIRECT + CUSTOMER_ROUTES],
  ["sidebar badge on /documents", NAV_LEAF, NAV_LEAF_BADGE]
]);

// ---- sw.js -------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
for (const f of new Set([...changed, ...NEW_FILES, "index-DI5X4c9f.js"])) {
  const url = `assets/${f}`;
  const re = new RegExp(`\\{url:"${url.replace(/[.\-]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${url}",revision:"${REV}"}`);
  else {
    const anchor = '{url:"index.html"';
    if (!sw.includes(anchor)) throw new Error("sw.js: no index.html entry to insert before");
    sw = sw.replace(anchor, `{url:"${url}",revision:"${REV}"},${anchor}`);
  }
}
sw = sw.replace(/\{url:"index\.html",revision:(null|"[^"]*")\}/, `{url:"index.html",revision:"${REV}"}`);
fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV} (${changed.size} files)`);
