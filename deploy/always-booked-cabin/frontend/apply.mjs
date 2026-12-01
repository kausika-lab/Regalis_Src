// always-booked-cabin kit (30 Nov 2026): frontend part.
//   node apply.mjs <frontend dir>
// Idempotent string edits; each must match exactly once or the file is not written.
//
//   BookWorkspacePage-MB2.js   Book Workspace (customer portal and Admin > Bookings > New booking,
//                              same page): a workspace that the server reports as "Blocked" for a
//                              monthly term now reads "Booked" (was "Not available"). This covers the
//                              permanent block on "The Throne" (CAB-C-03) and every other block
//                              (maintenance, housekeeping, ...), as agreed on 30 Nov 2026. Hourly and
//                              daily lists already show a blocked workspace greyed out as "Booked".
//   sw.js                      precache revision for the changed chunk
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "always-booked-cabin-1";

function patch(rel, edits) {
  const p = path.join(front, rel);
  if (!fs.existsSync(p)) throw new Error(`${rel} not found in ${front}`);
  let t = fs.readFileSync(p, "utf8");
  for (const [name, from, to] of edits) {
    if (typeof from === "string" && t.split(to).length - 1 === 1) {
      console.log(`OK  - ${rel}: ${name} (already done)`);
      continue;
    }
    const n = typeof from === "string" ? t.split(from).length - 1 : (t.match(from) || []).length;
    if (n !== 1) throw new Error(`${rel}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = typeof from === "string" ? t.split(from).join(to) : t.replace(from, to);
    console.log(`OK  - ${rel}: ${name}`);
  }
  fs.writeFileSync(p, t, "utf8");
}

patch("assets/BookWorkspacePage-MB2.js", [
  [
    "blocked workspaces read Booked",
    `Blocked: "Not available"`,
    `Blocked: "Booked" /* always-booked-cabin kit */`,
  ],
]);

patch("sw.js", [
  [
    "precache revision",
    /\{url:"assets\/BookWorkspacePage-MB2\.js",revision:"[^"]*"\}/,
    `{url:"assets/BookWorkspacePage-MB2.js",revision:"${REV}"}`,
  ],
]);
