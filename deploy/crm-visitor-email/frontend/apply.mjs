// crm-visitor-email kit (16 Dec 2026): Admin -> CRM -> Website Visitors shows the visitor's email.
//
//   node deploy/crm-visitor-email/frontend/apply.mjs <site frontend folder>
//
// Patches, in place (idempotent; LF or CRLF; stops on a missing anchor and writes nothing):
//   crm-track.js                 after a sign-in, sends this browser's visitor key with the token to
//                                POST /api/public/visits/identify (once per browser session and account)
//   assets/CrmPages-CRM1.js      Website Visitors: Email column, Email in the visitor pop-up, wording
//   sw.js                        precache revisions for both files
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";

const ROOT = resolve(process.argv[2] ?? "frontend");
const REV = "crm-visitor-email-3";

function load(rel) {
  const p = join(ROOT, rel);
  if (!existsSync(p)) throw new Error(`missing ${p}`);
  const raw = readFileSync(p, "utf8");
  return { p, nl: raw.includes("\r\n") ? "\r\n" : "\n", text: raw.replace(/\r\n/g, "\n") };
}
function save(f, text) {
  writeFileSync(f.p, f.nl === "\r\n" ? text.replace(/\n/g, "\r\n") : text, "utf8");
}
/** Each edit: [anchor, replacement, marker]. Skipped when marker is already present. */
function patch(rel, edits) {
  const f = load(rel);
  let t = f.text;
  let changed = 0;
  for (const [a, b, marker] of edits) {
    if (t.includes(marker)) continue;
    const n = t.split(a).length - 1;
    if (n !== 1) throw new Error(`${rel}: anchor found ${n} times: ${a.slice(0, 90)}`);
    t = t.replace(a, () => b);
    changed++;
  }
  if (changed) save(f, t);
  console.log(`OK  - ${rel}${changed ? ` (${changed} edits)` : " (already done)"}`);
}

// ---- crm-track.js -------------------------------------------------------------------------------------
const IDENTIFY = `  // crm-visitor-email kit (16 Dec 2026): after a sign-in, tell the server which account this browser's
  // visitor id belongs to, once per browser session and account. The server records every active account
  // (customers and staff, 22 Dec 2026), so the CRM Website Visitors screen can show their email.
  // Signed-in pages are still not tracked.
  function identify() {
    try {
      var key = readCookie();
      if (!key || ALL || !signedIn()) return;
      var st = (JSON.parse(sessionStorage.getItem("regalis-auth") || "{}") || {}).state || {};
      if (!st.accessToken) return;
      var who = key + "|" + ((st.user && (st.user.userId || st.user.email)) || "");
      if (ss("rg-vid-id2") === who) return;
      fetch(API + "/public/visits/identify", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + st.accessToken },
        body: JSON.stringify({ visitorKey: key }),
        credentials: "omit"
      }).then(function (r) {
        return r.ok ? r.json() : null;
      }).then(function (d) {
        if (d && d.data && d.data.identified) ss("rg-vid-id2", who);
      }).catch(function () {});
    } catch (e) {}
  }
  function track() {`;

// 22 Dec 2026 update: staff recorded too; remember a browser only once the server said identified.
const OLD_COMMENT = "  // visitor id belongs to, once per browser session and account. The server records customers only, so\n  // the CRM Website Visitors screen can show their email. Signed-in pages are still not tracked.";
const NEW_COMMENT = "  // visitor id belongs to, once per browser session and account. The server records every active account\n  // (customers and staff, 22 Dec 2026), so the CRM Website Visitors screen can show their email.\n  // Signed-in pages are still not tracked.";
const OLD_BODY = "      if (ss(\"rg-vid-id\") === who) return;\n      fetch(API + \"/public/visits/identify\", {\n        method: \"POST\",\n        headers: { \"Content-Type\": \"application/json\", Authorization: \"Bearer \" + st.accessToken },\n        body: JSON.stringify({ visitorKey: key }),\n        credentials: \"omit\"\n      }).then(function (r) {\n        if (r.ok) ss(\"rg-vid-id\", who);\n      }).catch(function () {});";
const NEW_BODY = "      if (ss(\"rg-vid-id2\") === who) return;\n      fetch(API + \"/public/visits/identify\", {\n        method: \"POST\",\n        headers: { \"Content-Type\": \"application/json\", Authorization: \"Bearer \" + st.accessToken },\n        body: JSON.stringify({ visitorKey: key }),\n        credentials: \"omit\"\n      }).then(function (r) {\n        return r.ok ? r.json() : null;\n      }).then(function (d) {\n        if (d && d.data && d.data.identified) ss(\"rg-vid-id2\", who);\n      }).catch(function () {});";

patch("crm-track.js", [
  [" * Records ANONYMOUS visits:", " * Records ANONYMOUS visits (crm-visitor-email kit, 16 Dec 2026: a customer who signs in on this\n * browser is linked to its visitor id, see identify()):", "crm-visitor-email kit, 16 Dec 2026: a customer who signs in"],
  ["  function track() {", IDENTIFY, "function identify()"],
  [OLD_COMMENT, NEW_COMMENT, "customers and staff, 22 Dec 2026"],
  [OLD_BODY, NEW_BODY, "rg-vid-id2"],
  ["    closeCurrent(false);\n    if (!ALL && (!PUBLIC.test(path) || signedIn())) return;", "    closeCurrent(false);\n    identify();\n    if (!ALL && (!PUBLIC.test(path) || signedIn())) return;", "    identify();\n"],
  // 22 Dec 2026: a sign-in saves the session just after the route change, so check again a moment later.
  ["    identify();\n    if (!ALL", "    identify();\n    setTimeout(identify, 1500);\n    if (!ALL", "setTimeout(identify, 1500)"]
]);

// ---- CrmPages-CRM1.js ---------------------------------------------------------------------------------
const EMAIL_CELL = `el("td", null, v.email ? el(F, null, el("span", { style: { overflowWrap: "anywhere" } }, v.email), el("div", { style: MUTED }, v.emailSource === "Signed in" ? "signed in" : "from enquiry")) : el("span", { style: MUTED }, "—")),`;

patch("assets/CrmPages-CRM1.js", [
  [
    `It never gives a name, an email, a phone number or the words they typed into Google. A visitor becomes a person only when they fill in the enquiry form, ask for a callback, tap the WhatsApp button or book."`,
    `It never gives a name, a phone number or the words they typed into Google. The email shows only once they sign in to the portal on that browser, or give it in the enquiry or callback form. A visitor becomes a person only when they fill in the enquiry form, ask for a callback, tap the WhatsApp button or book."`,
    "The email shows only once they sign in"
  ],
  [
    `["Visitor", "First seen", "Came from", "Landed on", "Pages", "Device · city", "Visits", "Did they enquire?"]`,
    `["Visitor", "Email", "First seen", "Came from", "Landed on", "Pages", "Device · city", "Visits", "Did they enquire?"]`,
    `["Visitor", "Email", "First seen"`
  ],
  [
    `                          el("td", null, v.visitorCode),\n                          el("td", null, fmtDT(v.firstSeenUtc)),`,
    `                          el("td", null, v.visitorCode),\n                          ${EMAIL_CELL}\n                          el("td", null, fmtDT(v.firstSeenUtc)),`,
    `v.emailSource === "Signed in"`
  ],
  [
    `: v.highlight ? el("b", null, \`Not yet — visit \${v.visits}\`) : el("span", { style: MUTED }, "Anonymous"))`,
    `: v.highlight ? el("b", null, \`Not yet — visit \${v.visits}\`) : el("span", { style: MUTED }, v.email ? "Not yet" : "Anonymous"))`,
    `v.email ? "Not yet" : "Anonymous"`
  ],
  [
    `          el("dt", null, "First seen"), el("dd", null, fmtDT(detail.row.firstSeenUtc)),`,
    `          el("dt", null, "Email"), el("dd", null, detail.row.email ? \`\${detail.row.email} (\${detail.row.emailSource === "Signed in" ? "signed in" : "from enquiry"})\` : "Not known"),\n          el("dt", null, "First seen"), el("dd", null, fmtDT(detail.row.firstSeenUtc)),`,
    `el("dt", null, "Email"), el("dd", null, detail.row.email`
  ]
]);

// ---- sw.js --------------------------------------------------------------------------------------------
{
  const f = load("sw.js");
  let t = f.text;
  for (const url of ["crm-track.js", "assets/CrmPages-CRM1.js"]) {
    const re = new RegExp(`\\{url:"${url.replace(/[.\-/]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
    if (!re.test(t)) throw new Error(`sw.js: no entry for ${url}`);
    t = t.replace(re, `{url:"${url}",revision:"${REV}"}`);
  }
  if (t !== f.text) save(f, t);
  console.log(`OK  - sw.js revisions ${REV}${t === f.text ? " (already done)" : ""}`);
}
