// visitors kit (14 Dec 2026): Visitor Management, frontend part.
//   node apply.mjs <frontend dir>
// Copies assets/VisitorPages-VS1.js and assets/VisitorPublic-VS1.js and patches existing chunks with
// string edits that must each match exactly once, so it also works on copies carrying other kits'
// patches (it expects the crm, wifi, welcome-popup, booking-start-end-popup and booking-detail-link
// kits, which are in the repo frontend). Idempotent: an edit already present is skipped. CRLF chunks
// are handled. Fails loudly, and writes nothing for that file, when an anchor is not found once.
//
// Existing behaviour is untouched; every edit only ADDS:
//   index-DI5X4c9f.js        lazy chunks; public routes /v, /v/:token, /v/pass/:token, /i/:token;
//                            admin routes /admin/visitors[/new|/log|/settings|/kiosk|/:id] (VISITOR.VIEW);
//                            customer routes /visitors, /visitors/invite (and /portal/visitors[/invite]
//                            redirects), /bookings/:id/attendees; the attendee prompt for customers
//   BookingDetailPage-BD1.js a "Who is coming" row, shown only for meeting room bookings
//   sw.js                    revisions for the changed and new files
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "visitors-1";
const here = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();
const NEW_FILES = ["VisitorPages-VS1.js", "VisitorPublic-VS1.js"];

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

// ---- index: lazy chunks, routes, prompt -------------------------------------------------------
const lazy = (name, file, exp) => `${name}=fe(()=>ce(()=>import("./${file}")),"${exp}"),`;
const LAZY =
  lazy("RGvisToday", "VisitorPages-VS1.js", "VisitorTodayPage") +
  lazy("RGvisNew", "VisitorPages-VS1.js", "VisitorNewPage") +
  lazy("RGvisRecord", "VisitorPages-VS1.js", "VisitorRecordPage") +
  lazy("RGvisLog", "VisitorPages-VS1.js", "VisitorLogPage") +
  lazy("RGvisSettings", "VisitorPages-VS1.js", "VisitorSettingsPage") +
  lazy("RGvisKiosk", "VisitorPages-VS1.js", "VisitorKioskPage") +
  lazy("RGvisMine", "VisitorPages-VS1.js", "PortalVisitorsPage") +
  lazy("RGvisInvite", "VisitorPages-VS1.js", "PortalInvitePage") +
  lazy("RGvisAttendees", "VisitorPages-VS1.js", "PortalAttendeesPage") +
  lazy("RGvisPrompt", "VisitorPages-VS1.js", "VisitorAttendeePrompt") +
  lazy("RGvisCode", "VisitorPublic-VS1.js", "VisitorCodePage") +
  lazy("RGvisForm", "VisitorPublic-VS1.js", "VisitorFormPage") +
  lazy("RGvisPass", "VisitorPublic-VS1.js", "VisitorPassPage") +
  lazy("RGvisInvitation", "VisitorPublic-VS1.js", "VisitorInvitationPage");
const route = (p, c) => `g.jsx(P,{path:"${p}",element:g.jsx(${c},{})}),`;
const PUBLIC_ROUTES = route("/v", "RGvisCode") + route("/v/pass/:token", "RGvisPass") + route("/v/:token", "RGvisForm") + route("/i/:token", "RGvisInvitation");
const ADMIN_ROUTES =
  'g.jsxs(P,{element:g.jsx(Ne,{permission:"VISITOR.VIEW"}),children:[' +
  route("/admin/visitors", "RGvisToday") +
  route("/admin/visitors/new", "RGvisNew") +
  route("/admin/visitors/log", "RGvisLog") +
  route("/admin/visitors/settings", "RGvisSettings") +
  route("/admin/visitors/kiosk", "RGvisKiosk") +
  route("/admin/visitors/:id", "RGvisRecord").slice(0, -1) +
  "]}),";
const redirect = (from, to) => `g.jsx(P,{path:"${from}",element:g.jsx(Os,{to:"${to}",replace:!0})}),`;
const CUSTOMER_ROUTES =
  route("/visitors", "RGvisMine") + route("/visitors/invite", "RGvisInvite") + redirect("/portal/visitors", "/visitors") + redirect("/portal/visitors/invite", "/visitors/invite");
const GATE =
  "function RGvisPromptGate(){const u=Fn(r=>r.user);return u&&u.userType===1&&u.userId?g.jsx(M.Suspense,{fallback:null,children:g.jsx(RGvisPrompt,{})}):null}";

const ENQUIRE_LAZY = 'RGcrmEnquire=fe(()=>ce(()=>import("./CrmEnquirePage-CRM1.js")),"CrmEnquirePage"),';
const ENQUIRE_ROUTE = 'g.jsx(P,{path:"/enquire",element:g.jsx(RGcrmEnquire,{})})';
const ACCESS_LOGS = 'g.jsx(P,{element:g.jsx(Ne,{permission:"ACCESS.VIEW"}),children:g.jsx(P,{path:"/admin/access/logs",element:g.jsx(m3,{})})}),';
const WIFI_REDIRECT = 'g.jsx(P,{path:"/portal/wifi",element:g.jsx(Os,{to:"/wifi",replace:!0})}),';
const BOOKING_DETAIL = 'g.jsx(P,{path:"/bookings/:id",element:g.jsx(RGbookingDetail,{})})';
const GATES = "g.jsx(RGwelcomeGate,{}),g.jsx(RGbookingPopGate,{})";
patch("index-DI5X4c9f.js", [
  ["Visitor chunks", ENQUIRE_LAZY, ENQUIRE_LAZY + LAZY],
  ["public routes /v and /i", ENQUIRE_ROUTE, ENQUIRE_ROUTE + "," + PUBLIC_ROUTES.slice(0, -1)],
  ["admin routes /admin/visitors", ACCESS_LOGS, ACCESS_LOGS + ADMIN_ROUTES],
  ["customer routes /visitors", WIFI_REDIRECT, WIFI_REDIRECT + CUSTOMER_ROUTES],
  ["customer route /bookings/:id/attendees", BOOKING_DETAIL, BOOKING_DETAIL + "," + route("/bookings/:id/attendees", "RGvisAttendees").slice(0, -1)],
  ["attendee prompt gate", "function RGbookingPopGate(){", GATE + "function RGbookingPopGate(){"],
  ["attendee prompt mount", GATES, GATES + ",g.jsx(RGvisPromptGate,{})"]
]);

// ---- booking details: "Who is coming" row --------------------------------------------------------
patch("BookingDetailPage-BD1.js", [
  [
    "import the attendee link",
    'import { b as money, a as timeIst, c as dateIst } from "./formatters-DFe5xCRi.js";\n',
    'import { b as money, a as timeIst, c as dateIst } from "./formatters-DFe5xCRi.js";\nimport { VisitorAttendeeLink } from "./VisitorPages-VS1.js"; // visitors kit\n'
  ],
  [
    "Who is coming row",
    '      e.jsx(Row, { label: "Status", testId: "bd-status", children: e.jsx(Badge, { tone: STATUS_TONE[b.status] ?? "neutral", children: STATUS_LABEL[b.status] ?? "—" }) }),\n',
    '      e.jsx(Row, { label: "Status", testId: "bd-status", children: e.jsx(Badge, { tone: STATUS_TONE[b.status] ?? "neutral", children: STATUS_LABEL[b.status] ?? "—" }) }),\n      e.jsx(VisitorAttendeeLink, { bookingId: b.bookingId }),\n'
  ]
]);

// ---- sw.js -------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
// The kit files always carry the kit revision, so a re-run after sw.js was restored still lists them.
for (const f of new Set([...changed, ...NEW_FILES, "index-DI5X4c9f.js", "BookingDetailPage-BD1.js"])) {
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
