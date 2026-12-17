// daily-booking-report kit (17 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Idempotent; every edit must match exactly once or that file is not written. CRLF line ends are kept.
// Only ADDS; no existing screen changes:
//   assets/DailyBookingReport-DB1.js   new chunk (copied): Admin -> Reports & Analysis -> Daily Booking Report
//   assets/index-DI5X4c9f.js           lazy import of the chunk, and the route /admin/reports/daily-bookings inside
//                                      the existing REPORT.VIEW route group (next to /admin/reports/library). The
//                                      static path wins over the existing /admin/reports/:key route.
//   sw.js                              precache: the new chunk added, index.html and the index chunk revisions bumped
// The menu row itself is data: db/migrations/20261217120000_DailyBookingReportMenu.sql.
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "daily-booking-report-4";
const here = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const NEW_FILES = ["DailyBookingReport-DB1.js"];

for (const f of NEW_FILES) {
  const src = path.join(here, "assets", f);
  const same = fs.existsSync(A(f)) && fs.readFileSync(A(f), "utf8") === fs.readFileSync(src, "utf8");
  if (!same) fs.copyFileSync(src, A(f));
  console.log(`OK  - assets/${f} ${same ? "(already there)" : "copied"}`);
}

function patch(file, edits) {
  const p = A(file);
  let t = fs.readFileSync(p, "utf8");
  const crlf = t.includes("\r\n");
  const eol = (s) => (crlf ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    if (t.includes(to)) {
      console.log(`OK  - ${file}: ${name} (already done)`);
      continue;
    }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${file}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.replace(from, () => to);
    console.log(`OK  - ${file}: ${name}`);
  }
  fs.writeFileSync(p, t, "utf8");
}

const LAZY_ANCHOR = 'RGraDownload=fe(()=>ce(()=>import("./ReportsAnalysis-RA1.js")),"ReportDownloadPage"),';
const LAZY = 'RGdailyBookings=fe(()=>ce(()=>import("./DailyBookingReport-DB1.js")),"DailyBookingReportPage"),';
const ROUTE_ANCHOR = 'g.jsx(P,{path:"/admin/reports/library",element:g.jsx(RGraLibrary,{})}),';
const ROUTE = 'g.jsx(P,{path:"/admin/reports/daily-bookings",element:g.jsx(RGdailyBookings,{})}),';

patch("index-DI5X4c9f.js", [
  ["lazy chunk DailyBookingReport-DB1.js", LAZY_ANCHOR, LAZY_ANCHOR + LAZY],
  ["route /admin/reports/daily-bookings (REPORT.VIEW)", ROUTE_ANCHOR, ROUTE_ANCHOR + ROUTE]
]);

// ---- sw.js -------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
for (const f of [...NEW_FILES, "index-DI5X4c9f.js"]) {
  const url = `assets/${f}`;
  const re = new RegExp(`\\{url:"${url.replace(/[.\-]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${url}",revision:"${REV}"}`);
  else {
    const anchor = '{url:"index.html"';
    if (!sw.includes(anchor)) throw new Error("sw.js: no index.html entry to insert before");
    sw = sw.replace(anchor, `{url:"${url}",revision:"${REV}"},${anchor}`);
  }
}
const before = sw;
sw = sw.replace(/\{url:"index\.html",revision:(null|"[^"]*")\}/, `{url:"index.html",revision:"${REV}"}`);
if (sw === before && !sw.includes(`{url:"index.html",revision:"${REV}"}`)) throw new Error("sw.js: index.html entry not found");
fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV}`);
