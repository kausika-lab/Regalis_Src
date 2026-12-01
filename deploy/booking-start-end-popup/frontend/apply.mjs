// booking-start-end-popup kit (1 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Copies the new chunk and patches two existing files. Each string edit must match exactly once; an edit already
// present is skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the file uses. Any anchor
// not found stops the script before that file is written.
//
// Needs the welcome-popup kit first (its gate and chunk are the anchors).
//
//   assets/BookingPopups-BP1.js   new: the "Your Booking Has Started!" / "Your Booking Has Ended!" pop-ups
//                                 (GET /api/customer/booking-popups, POST /api/customer/booking-popups/seen)
//   index-DI5X4c9f.js             the onboarding guard (RGonbGuard) also renders RGbookingPopGate, which lazy-loads
//                                 the pop-ups for a signed-in customer (userType 1) only
//   WelcomePopup-WP1.js           exports whenWelcomeDone(userId): settles once the welcome pop-up is not needed, or
//                                 has been closed, so the booking pop-ups always come after it
//   sw.js                         precache revisions for the three files and index.html
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "booking-start-end-popup-1";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();

// ---- new chunk ----------------------------------------------------------------------------------------------
const NEW = ["BookingPopups-BP1.js"];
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

// ---- index-DI5X4c9f.js: the gate beside the welcome gate -----------------------------------------------------
// The welcome-popup kit made RGonbGuard render [<Outlet/>, <RGwelcomeGate/>]. The booking gate goes after it: customer
// portal only, never on the onboarding form, mounted once for the whole session of pages.
const GUARD_FROM = "g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{})]})}";
const GUARD_TO = "g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{}),g.jsx(RGbookingPopGate,{})]})}";
const GATE_FROM = 'const RGwelcomePop=fe(()=>ce(()=>import("./WelcomePopup-WP1.js")),"WelcomePopup");';
const GATE_TO =
  GATE_FROM +
  "/* booking-start-end-popup kit (1 Dec 2026): booking started / ended pop-ups, after the welcome pop-up. */" +
  'const RGbookingPop=fe(()=>ce(()=>import("./BookingPopups-BP1.js")),"BookingPopups");' +
  "function RGbookingPopGate(){const u=Fn(r=>r.user);" +
  "return u&&u.userType===1&&u.userId?g.jsx(M.Suspense,{fallback:null,children:g.jsx(RGbookingPop,{userId:u.userId},u.userId)}):null}";

// ---- WelcomePopup-WP1.js: whenWelcomeDone(userId) ------------------------------------------------------------
const WP_STATE_FROM = "const asked = new Set(); // user ids already asked in this page load\n";
const WP_STATE_TO =
  WP_STATE_FROM +
  "\n" +
  "// booking-start-end-popup kit (1 Dec 2026): the booking pop-ups wait for this, so the welcome pop-up always comes first.\n" +
  "// Settled when the welcome pop-up is not needed (show false, already done this session, or the check failed) or closed.\n" +
  "const welcomeSettled = new Set();\n" +
  "const welcomeWaiters = new Map();\n" +
  "function settleWelcome(userId) {\n" +
  "  welcomeSettled.add(userId);\n" +
  "  (welcomeWaiters.get(userId) || []).forEach((f) => f());\n" +
  "  welcomeWaiters.delete(userId);\n" +
  "}\n" +
  "export function whenWelcomeDone(userId) {\n" +
  "  if (welcomeSettled.has(userId)) return Promise.resolve();\n" +
  "  return new Promise((resolve) => welcomeWaiters.set(userId, [...(welcomeWaiters.get(userId) || []), resolve]));\n" +
  "}\n";
const WP_SESSION_FROM = "      if (sessionStorage.getItem(doneKey(userId))) return;\n";
const WP_SESSION_TO = "      if (sessionStorage.getItem(doneKey(userId))) return settleWelcome(userId);\n";
const WP_STATUS_FROM =
  "        if (d && d.show === true) setOpen(true);\n      })\n      .catch(() => {});\n";
const WP_STATUS_TO =
  "        if (d && d.show === true) setOpen(true);\n        else settleWelcome(userId);\n      })\n      .catch(() => settleWelcome(userId));\n";
const WP_CLOSE_FROM = "      setOpen(false);\n      setBusy(false);\n";
const WP_CLOSE_TO = "      setOpen(false);\n      setBusy(false);\n      settleWelcome(userId);\n";

const EDITS = {
  "index-DI5X4c9f.js": [
    ["onboarding guard renders the booking pop-up gate", GUARD_FROM, GUARD_TO],
    ["booking pop-up gate after the welcome gate", GATE_FROM, GATE_TO]
  ],
  "WelcomePopup-WP1.js": [
    ["whenWelcomeDone export", WP_STATE_FROM, WP_STATE_TO],
    ["settled when already done this session", WP_SESSION_FROM, WP_SESSION_TO],
    ["settled when not shown or the check failed", WP_STATUS_FROM, WP_STATUS_TO],
    ["settled when closed", WP_CLOSE_FROM, WP_CLOSE_TO]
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
console.log(changed.size ? `changed: ${[...changed].join(", ")}` : "nothing to change");
