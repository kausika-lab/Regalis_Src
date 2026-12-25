// support-qr kit (25 Dec 2026): Support & Contact on its own page at /help, reached by its
// URL or a printed QR. Nothing is added to the member portal.
//   node apply.mjs <frontend dir>
//
// Copies assets/SupportDeskPage-SQ1.js, then makes string edits
// that must each match exactly once, so it also works on a frontend carrying other kits'
// patches. Idempotent: an edit already present is skipped. CRLF chunks are handled. Fails
// loudly, and writes nothing for that file, when an anchor is not found exactly once.
//
// Nothing is removed or rewritten; every edit only ADDS:
//   index-DI5X4c9f.js          the lazy chunk and the public route /help, beside /enquire
//                              and the visitor pages. No guard: the page signs the member in
//                              itself, which is the point of scanning it on a phone.
//   sw.js                      revisions for the changed and new files
//
// The API is untouched: /settings/public, /auth/login, /ticket-categories, /tickets and
// /tickets/{id}/* already do everything the page needs.
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "support-qr-4";
const here = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();
const NEW_FILES = ["SupportDeskPage-SQ1.js"];
const PATCHED = ["index-DI5X4c9f.js"];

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

// ---- index: the lazy chunk and the public route ----------------------------------------------
const ENQUIRE_LAZY = 'RGcrmEnquire=fe(()=>ce(()=>import("./CrmEnquirePage-CRM1.js")),"CrmEnquirePage"),';
const HELP_LAZY = 'RGsupportDesk=fe(()=>ce(()=>import("./SupportDeskPage-SQ1.js")),"SupportDeskPage"),';
const ENQUIRE_ROUTE = 'g.jsx(P,{path:"/enquire",element:g.jsx(RGcrmEnquire,{})})';
const HELP_ROUTE = 'g.jsx(P,{path:"/help",element:g.jsx(RGsupportDesk,{})})';
patch("index-DI5X4c9f.js", [
  ["support desk chunk", ENQUIRE_LAZY, ENQUIRE_LAZY + HELP_LAZY],
  ["public route /help", ENQUIRE_ROUTE, ENQUIRE_ROUTE + "," + HELP_ROUTE],
]);

// ---- sw.js -------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
// The kit files always carry the kit revision, so a re-run after sw.js was restored still lists them.
for (const f of new Set([...changed, ...NEW_FILES, ...PATCHED])) {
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
console.log(`OK  - sw.js revisions ${REV} (${changed.size} files changed)`);
