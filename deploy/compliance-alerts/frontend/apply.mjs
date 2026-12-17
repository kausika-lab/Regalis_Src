// compliance-alerts kit (16 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Idempotent; every edit must match exactly once or the file is not written. CRLF line ends are kept.
//
//   assets/AdminNotificationsPage-DMB3N4VK.js   Notifications: a "Compliance" type chip (type 9) with a calendar
//                                               icon, so compliance due / overdue reminders get their own chip,
//                                               label and count. The Notification settings tab lists the type
//                                               from the API's catalogue (no change needed there). The Needs action
//                                               card's hint mentions compliance.
//   sw.js                                       precache revision of that file bumped
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");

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

patch("assets/AdminNotificationsPage-DMB3N4VK.js", [
  [
    "calendar icon",
    `const IconMegaphone = icon("megaphone", [`,
    `/* compliance-alerts kit: icon for the Compliance type. */
const IconCalendarClock = icon("calendar-clock", [
  ["path", { d: "M21 7.5V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.5" }], ["path", { d: "M16 2v4" }], ["path", { d: "M8 2v4" }],
  ["path", { d: "M3 10h5" }], ["path", { d: "M17.5 17.5 16 16.3V14" }], ["circle", { cx: "16", cy: "16", r: "6" }],
]);
const IconMegaphone = icon("megaphone", [`,
  ],
  [
    "Compliance type chip",
    `  { value: 8, label: "Purchase", icon: IconCart, tone: "--text-secondary" },
];`,
    `  { value: 8, label: "Purchase", icon: IconCart, tone: "--text-secondary" },
  { value: 9, label: "Compliance", icon: IconCalendarClock, tone: "--color-warning" }, // compliance-alerts kit
];`,
  ],
  [
    "Needs action hint",
    `hint: "Tickets, payments and tasks", active: needsAction,`,
    `hint: "Tickets, payments, tasks and compliance", active: needsAction,`,
  ],
]);

patch("sw.js", [
  [
    "precache revision",
    `{url:"assets/AdminNotificationsPage-DMB3N4VK.js",revision:"notif-centre-3"}`,
    `{url:"assets/AdminNotificationsPage-DMB3N4VK.js",revision:"compliance-alerts-1"}`,
  ],
]);
