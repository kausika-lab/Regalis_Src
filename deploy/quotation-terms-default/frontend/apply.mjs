// quotation-terms-default kit (3 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// The quotation form already pre-fills a new quotation from form-options
// defaultTermsAndConditions, and each quotation already stores its own terms. The backend now
// makes the terms of the last saved quotation the default, so only the hint under the
// "Terms & conditions" box changes ("Pre-filled from Settings" is no longer the whole story).
// Each edit must match exactly once; an edit already present is skipped (idempotent).
// Anchors are written with \n and matched as \r\n when the file uses CRLF.
//
//   AdminQuotationPages-COWOrOkL.js  the hint text
//   sw.js                            precache revision for that chunk
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "quotation-terms-default-1";
const CHUNK = "AdminQuotationPages-COWOrOkL.js";

function patch(p, edits) {
  if (!fs.existsSync(p)) throw new Error(`${p} not found`);
  let t = fs.readFileSync(p, "utf8");
  const crlf = t.includes("\r\n");
  const eol = (s) => (crlf ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom), to = eol(rawTo);
    if (t.split(to).length - 1 === 1) { console.log(`OK  - ${name} (already done)`); continue; }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`'${name}' expected 1 match, found ${n}; nothing written for ${p}`);
    t = t.split(from).join(to);
    console.log(`OK  - ${name}`);
  }
  fs.writeFileSync(p, t, "utf8");
}

patch(path.join(front, "assets", CHUNK), [
  ["form: terms hint",
   'children: "Pre-filled from Settings; editable for this quotation.",',
   'children: "Pre-filled with the terms saved on the last quotation. Edit them for this quotation; the terms you save become the default for the next new quotation.",'],
]);

// sw.js: bump the precache revision of the chunk (whatever revision it had before).
const sw = path.join(front, "sw.js");
let s = fs.readFileSync(sw, "utf8");
const re = new RegExp(`(\\{url:"assets/${CHUNK.replace(/[.]/g, "\\.")}",revision:)("[^"]*"|null)`);
const m = s.match(re);
if (!m) throw new Error(`sw.js: no precache entry for ${CHUNK}`);
if (m[2] === `"${REV}"`) console.log("OK  - sw.js revision (already done)");
else { s = s.replace(re, `$1"${REV}"`); fs.writeFileSync(sw, s, "utf8"); console.log(`OK  - sw.js revision ${m[2]} -> "${REV}"`); }
