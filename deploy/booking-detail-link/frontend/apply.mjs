// booking-detail-link kit (3 Dec 2026): frontend only.
//   node apply.mjs <frontend dir>
// Copies the new chunk and patches the entry bundle. Each string edit must match exactly once; an edit already
// present is skipped (idempotent). Anchors are matched with LF or CRLF line ends, whichever the file uses. Any
// anchor not found stops the script before that file is written.
//
//   assets/BookingDetailPage-BD1.js  new: the customer booking details page (GET /api/bookings/{id})
//   index-DI5X4c9f.js                lazy loader RGbookingDetail + route /bookings/:id inside the same
//                                    BOOKING.VIEW guard as /bookings (the notification "View booking" link
//                                    points at /bookings/{id}, which had no route and hit the 404 page)
//   sw.js                            precache entry for the new chunk; index.html and index revisions bumped
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "booking-detail-link-1";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);

// ---- new chunk ----------------------------------------------------------------------------------------------
for (const f of ["BookingDetailPage-BD1.js"]) {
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

const MBP = `Pz=fe(()=>ce(()=>import("./MyBookingsPage-Jm2rP9kD.js"),__vite__mapDeps([21,17,6,7,22,23,12,13,10,14,18,8])),"MyBookingsPage")`;
const ROUTE = `g.jsx(P,{element:g.jsx(Ne,{permission:"BOOKING.VIEW"}),children:g.jsx(P,{path:"/bookings",element:g.jsx(Pz,{})})})`;

patch(A("index-DI5X4c9f.js"), "index-DI5X4c9f.js", [
  ["lazy loader", MBP, `${MBP},RGbookingDetail=fe(()=>import("./BookingDetailPage-BD1.js"),"BookingDetailPage")`],
  [
    "route /bookings/:id",
    ROUTE,
    `g.jsxs(P,{element:g.jsx(Ne,{permission:"BOOKING.VIEW"}),children:[g.jsx(P,{path:"/bookings",element:g.jsx(Pz,{})}),g.jsx(P,{path:"/bookings/:id",element:g.jsx(RGbookingDetail,{})})]})`,
  ],
]);

// ---- sw.js: precache the new chunk, bump index + index.html so installed PWAs pick up the new route ----------
const swPath = path.join(front, "sw.js");
let sw = fs.readFileSync(swPath, "utf8");
const swStart = sw;
const entry = `{url:"assets/BookingDetailPage-BD1.js",revision:"${REV}"}`;
if (!sw.includes(`{url:"assets/BookingDetailPage-BD1.js",`)) {
  const anchor = `{url:"index.html",revision:`;
  if (sw.split(anchor).length - 1 !== 1) throw new Error("sw.js: index.html entry not found exactly once");
  sw = sw.replace(anchor, `${entry},${anchor}`);
}
for (const u of ["index.html", "assets/index-DI5X4c9f.js"]) {
  const re = new RegExp(`\\{url:"${u.replace(/[.\/-]/g, "\\$&")}",revision:"[^"]*"\\}`);
  if (!re.test(sw)) throw new Error(`sw.js: ${u} entry not found`);
  sw = sw.replace(re, `{url:"${u}",revision:"${REV}"}`);
}
if (sw !== swStart) fs.writeFileSync(swPath, sw, "utf8");
console.log(`OK  - sw.js${sw === swStart ? " (already done)" : " updated"}`);
console.log("Done.");
