// welcome-popup kit (1 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Copies the new chunk and patches the entry bundle. Each string edit must match exactly once; an edit already
// present is skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the file uses. Any
// anchor not found stops the script before that file is written.
//
//   assets/WelcomePopup-WP1.js   new: the "Welcome to Regalis Workspace!" pop-up (GET /api/customer/welcome,
//                                POST /api/customer/welcome-seen)
//   index-DI5X4c9f.js            the customer portal's onboarding guard (RGonbGuard) also renders RGwelcomeGate,
//                                which lazy-loads the pop-up for a signed-in customer (userType 1) only
//   sw.js                        precache revisions for both files and index.html
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "welcome-popup-1";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();

// ---- new chunk ----------------------------------------------------------------------------------------------
const NEW = ["WelcomePopup-WP1.js"];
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

// RGonbGuard wraps every customer-portal page except /onboarding. Rendering the gate beside its <Outlet/> means:
// customers only (the portal guard above it already sends staff to /admin, and the gate checks userType 1 too),
// never on the onboarding form (the guard redirects there first), mounted once for the whole session of pages.
const GUARD_FROM =
  'function RGonbGuard(){const c=Fn(r=>r.user?.isProfileComplete);return c===!1?g.jsx(Os,{to:"/onboarding",replace:!0}):g.jsx(zr,{})}';
const GUARD_TO =
  'function RGonbGuard(){const c=Fn(r=>r.user?.isProfileComplete);return c===!1?g.jsx(Os,{to:"/onboarding",replace:!0}):g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{})]})}' +
  "/* welcome-popup kit (1 Dec 2026): one-time welcome pop-up for a newly registered customer. */" +
  'const RGwelcomePop=fe(()=>ce(()=>import("./WelcomePopup-WP1.js")),"WelcomePopup");' +
  'function RGwelcomeGate(){const u=Fn(r=>r.user),n=xs(),go=M.useCallback(()=>n("/"),[n]);' +
  "return u&&u.userType===1&&u.userId?g.jsx(M.Suspense,{fallback:null,children:g.jsx(RGwelcomePop,{userId:u.userId,onGetStarted:go})}):null}";

const EDITS = {
  "index-DI5X4c9f.js": [["onboarding guard renders the welcome gate", GUARD_FROM, GUARD_TO]]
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
console.log(changed.size ? `changed: ${[...changed].join(", ")}` : "nothing to change");
