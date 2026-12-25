/* support-qr kit - the screens, in a real browser, against the local stack.
 *
 *   node deploy/support-qr/tests/ui_support_qr.mjs
 *   RG_WEB=http://127.0.0.1:8080   the website (default)
 *   RG_SQL_HELPER=local-dev/q.ps1  PowerShell + System.Data.SqlClient
 *   RG_CHROME=...chrome.exe        if Chrome is not in the usual place
 *
 * Headless Chrome over CDP, no npm packages. It proves the three things the kit claims:
 * /help stands on its own with no session, signing in there raises a ticket filed under
 * that member (checked in the database, not on screen), and the member portal carries nothing
 * of this kit. Makes its own customer, deletes every row it wrote,
 * and fails if the page logged anything to the console.
 */
import { spawn, execFileSync, execSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const BASE = process.env.RG_WEB ?? "http://127.0.0.1:8080";
const Q = process.env.RG_SQL_HELPER ?? "local-dev/q.ps1";
const CHROME = process.env.RG_CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SHOTS = process.env.RG_SHOTS ?? path.join(HERE, "..", "shots");
fs.mkdirSync(SHOTS, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sql = (s) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Q, "-Sql", s], { encoding: "utf8", maxBuffer: 1 << 24 }).trim();
const hash = (pwd) => {
  const salt = crypto.randomBytes(16);
  return `v1.210000.${salt.toString("base64")}.${crypto.pbkdf2Sync(pwd, salt, 210000, 32, "sha256").toString("base64")}`;
};

let pass = 0,
  fail = 0;
const check = (name, ok, detail = "") => {
  ok ? pass++ : fail++;
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail && !ok ? "  :: " + detail : ""}`);
};

/* ---- a throwaway customer, onboarded through the real endpoint ------------------------ */
const run = crypto.randomBytes(4).toString("hex");
const email = `qa-squi-${run}@example.test`;
const password = crypto.randomBytes(12).toString("base64url").replace(/[-_]/g, "a") + "Qa7#";
const mobile = "9" + String(Math.floor(Math.random() * 1e9)).padStart(9, "0");
const uid = Number(
  sql(
    "SET NOCOUNT ON; INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified," +
      " IsMobileVerified, Status, FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed," +
      ` DefaultLocationId) OUTPUT inserted.UserId VALUES (1, N'QA support QR ${run}', N'${email}', N'${mobile}',` +
      ` N'${hash(password)}', 1, 1, 1, 0, 0, SYSUTCDATETIME(), 1, 0, 0, 2)`
  )
    .split(/\s+/)
    .filter(Boolean)
    .pop()
);
sql(`INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT ${uid}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = 'CUSTOMER'`);

const apiToken = await (async () => {
  const r = await fetch(`${BASE}/api/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password, portal: "customer" }) });
  return (await r.json())?.data?.accessToken ?? null;
})();
await fetch(`${BASE}/api/profile/onboarding`, {
  method: "POST",
  headers: { "Content-Type": "application/json", Authorization: "Bearer " + apiToken },
  body: JSON.stringify({
    fullName: "QA support QR",
    mobileNumber: mobile,
    companyName: "QA Co",
    addressLine1: "217, 8th Cross Rd",
    addressLine2: "BHEL",
    city: "Bengaluru",
    state: "Karnataka",
    country: "India",
    postalCode: "560098",
    dateOfBirth: "2001-07-21",
    gender: 2,
    gstin: "",
  }),
});
console.log(`customer ${uid} ready (${email})`);

/* ---- the browser ---------------------------------------------------------------------- */
const PORT = 9500 + Math.floor(Math.random() * 300);
const PROFILE = path.join(SHOTS, "profile-" + PORT);
const chrome = spawn(
  CHROME,
  ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "--window-size=420,1900", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check", "about:blank"],
  { stdio: "ignore" }
);

let ws,
  id = 0;
const pending = new Map();
const logs = [];
const send = (method, params = {}) => {
  const msg = { id: ++id, method, params };
  return new Promise((resolve, reject) => {
    pending.set(msg.id, { resolve, reject });
    ws.send(JSON.stringify(msg));
  });
};
const evaluate = async (expr) => {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error("page threw: " + JSON.stringify(r.exceptionDetails.exception?.description ?? "").slice(0, 300));
  return r.result?.value;
};
const shoot = async (name) => {
  const r = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true });
  fs.writeFileSync(path.join(SHOTS, name + ".png"), Buffer.from(r.data, "base64"));
  console.log("  shot " + path.join(SHOTS, name + ".png"));
};

/* React does not see a plain el.value = x; go through the prototype setter it patched. */
const SETVAL = `(function(sel, val){
  const el = document.querySelector(sel);
  if (!el) return "missing:" + sel;
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
              : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
              : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, val);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return "ok";
})`;
const CLICK = `(function(sel){const el=document.querySelector(sel);if(!el)return "missing:"+sel;el.click();return "clicked";})`;
const TEXT = `(function(sel){const el=document.querySelector(sel);return el?el.innerText.replace(/\\s+/g," ").trim():null;})`;

let ticketId = null;
let ticketNumber = null;

try {
  let url = null;
  for (let i = 0; i < 40 && !url; i++) {
    try {
      const t = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      url = t.find((x) => x.type === "page")?.webSocketDebuggerUrl ?? null;
    } catch {
      /* still starting */
    }
    if (!url) await sleep(250);
  }
  if (!url) throw new Error("Chrome never opened a debugging port. Set RG_CHROME.");
  ws = new WebSocket(url);
  await new Promise((res, rej) => {
    ws.onopen = res;
    ws.onerror = rej;
  });
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.id && pending.has(m.id)) {
      const p = pending.get(m.id);
      pending.delete(m.id);
      m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result);
      return;
    }
    if (m.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(m.params.type))
      logs.push(m.params.type + ": " + m.params.args.map((a) => a.value ?? a.description ?? "").join(" ").slice(0, 200));
    if (m.method === "Runtime.exceptionThrown") logs.push("exception: " + (m.params.exceptionDetails?.exception?.description ?? "").slice(0, 200));
  };
  await send("Page.enable");
  await send("Runtime.enable");

  /* ---- 1. /help with no session ------------------------------------------------------ */
  await send("Page.navigate", { url: BASE + "/help" });
  await sleep(4000);
  const cold = await evaluate(`(function(){
    return JSON.stringify({
      signin: !!document.querySelector('[data-rg="sd-signin"]'),
      raise: !!document.querySelector('[data-rg="sd-raise"]'),
      contact: !!document.querySelector('[data-rg="sd-contact"]'),
      contactText: (document.querySelector('[data-rg="sd-contact"]')||{innerText:""}).innerText.replace(/\\s+/g," ").trim().slice(0,160),
      title: document.title,
      robots: (document.querySelector('meta[name=robots]')||{}).content ?? null
    });
  })()`);
  const coldState = JSON.parse(cold);
  console.log("\n/help, signed out: " + cold);
  const sidebar = await evaluate(`!!document.querySelector('.app-shell, .sidebar, nav.sidebar, .layout__sidebar')`);
  check("/help opens with no session and no portal shell", coldState.signin === true && sidebar === false, cold + " sidebar:" + sidebar);
  check("it will not show the ticket form until someone signs in", coldState.raise === false, cold);
  check("the contact details are there for anyone", coldState.contact === true && coldState.contactText.length > 0, cold);
  check("the tab says what the page is", /Support/i.test(coldState.title), coldState.title);
  check("search engines are asked to skip it", coldState.robots === "noindex", String(coldState.robots));
  await shoot("help-signed-out");

  /* ---- 2. sign in, on the page itself ------------------------------------------------ */
  await evaluate(`${SETVAL}('[data-testid="sd-email"]', ${JSON.stringify(email)})`);
  await evaluate(`${SETVAL}('[data-testid="sd-password"]', ${JSON.stringify(password)})`);
  await sleep(200);
  await evaluate(`${CLICK}('[data-testid="sd-signin-go"]')`);
  await sleep(3500);
  const warm = JSON.parse(
    await evaluate(`(function(){
      return JSON.stringify({
        who: (document.querySelector('[data-rg="sd-who"]')||{innerText:""}).innerText.replace(/\\s+/g," ").trim(),
        raise: !!document.querySelector('[data-rg="sd-raise"]'),
        cats: [...document.querySelectorAll('[data-rg="sd-raise"] .sd__chip')].map(c=>c.textContent),
        signin: !!document.querySelector('[data-rg="sd-signin"]')
      });
    })()`)
  );
  console.log("\nafter signing in: " + JSON.stringify(warm));
  check("signing in happens on the page, not somewhere else", warm.signin === false && /Signed in as/i.test(warm.who), JSON.stringify(warm));
  check("it greets the member by name", warm.who.includes("QA support QR"), warm.who);
  check("the ticket form appears with its categories", warm.raise === true && warm.cats.length > 0, JSON.stringify(warm.cats));
  await shoot("help-signed-in");

  /* ---- 3. raise one ------------------------------------------------------------------ */
  await evaluate(`${CLICK}('[data-rg="sd-raise"] .sd__chip')`);
  await sleep(600);
  await evaluate(`${SETVAL}('[data-testid="sd-subject"]', 'The AC in Cabin 2 is dripping')`);
  await evaluate(`${SETVAL}('[data-testid="sd-description"]', 'Scanned the QR at my desk. Water on the floor since this morning.')`);
  await sleep(300);
  await evaluate(`${CLICK}('[data-testid="sd-raise-go"]')`);
  await sleep(3500);
  const raised = await evaluate(`${TEXT}('[data-rg="sd-raised"]')`);
  console.log("\nafter raising: " + raised);
  ticketNumber = (raised ?? "").match(/TKT-\d+/)?.[0] ?? null;
  check("the ticket is raised from the page", !!ticketNumber, String(raised).slice(0, 160));
  await shoot("help-raised");

  /* the point of the whole exercise: the row knows who raised it */
  const row = ticketNumber ? sql(`SET NOCOUNT ON; SELECT TicketId, CustomerId FROM TRN_Ticket WHERE TicketNumber = '${ticketNumber}'`) : "";
  ticketId = Number((row.match(/^\s*(\d+)\s+(\d+)\s*$/m) ?? [])[1] ?? 0) || null;
  console.log("ticket row: " + row.replace(/\s+/g, " "));
  check("the database files it under the member who signed in", new RegExp(`\\s${uid}\\s*$`, "m").test(row), row.replace(/\s+/g, " "));

  /* ---- 4. it is in their list, and the conversation works --------------------------- */
  await evaluate(`${CLICK}('[data-testid="sd-open-raised"]')`);
  await sleep(2500);
  await evaluate(`${SETVAL}('[data-testid="sd-reply"]', 'It is worse this morning.')`);
  await sleep(200);
  await evaluate(`${CLICK}('[data-testid="sd-reply-go"]')`);
  await sleep(2500);
  const thread = await evaluate(`${TEXT}('[data-rg="sd-thread"]')`);
  check("the conversation shows the reply", (thread ?? "").includes("It is worse this morning."), String(thread).slice(0, 220));
  await shoot("help-thread");

  await evaluate(`${CLICK}('[data-testid="sd-thread-back"]')`);
  await sleep(2500);
  const list = await evaluate(`${TEXT}('[data-rg="sd-tickets"]')`);
  check("the ticket is listed under Your tickets", (list ?? "").includes(ticketNumber ?? "@@"), String(list).slice(0, 220));

  /* ---- 5. the member portal carries nothing of this kit ------------------------------ */
  await send("Page.navigate", { url: BASE + "/bookings" });
  await sleep(5000);
  const portalClean = JSON.parse(
    await evaluate(`(function(){
      return JSON.stringify({
        card: !!document.querySelector('[data-rg="support-qr"]'),
        anyQr: !!document.querySelector('[data-rg^="support-qr"]'),
        needHelp: /Need help\\?/i.test(document.body.innerText)
      });
    })()`)
  );
  console.log("\nMy Workspace: " + JSON.stringify(portalClean));
  check("My Workspace shows no Need help? QR card", portalClean.card === false && portalClean.needHelp === false, JSON.stringify(portalClean));
  check("and no support-qr element at all", portalClean.anyQr === false, JSON.stringify(portalClean));
  await shoot("my-workspace-clean");

  /* ---- 6. the portal screen still does its own job ----------------------------------- */
  await send("Page.navigate", { url: BASE + "/support" });
  await sleep(4500);
  const portal = await evaluate(`(function(){
    const t = document.body.innerText.replace(/\\s+/g," ");
    return JSON.stringify({ raiseButton: /Raise ticket/i.test(t), hasTicket: t.includes(${JSON.stringify(ticketNumber ?? "@@")}), head: (document.querySelector('[data-rg="ticket-head"]')||{innerText:""}).innerText.replace(/\\s+/g," ").trim().slice(0,90) });
  })()`);
  console.log("portal /support: " + portal);
  const portalState = JSON.parse(portal);
  check("the portal Support & Contact screen is untouched", portalState.raiseButton === true && /Support & Contact/i.test(portalState.head), portal);
  check("and lists the ticket raised on the phone", portalState.hasTicket === true, portal);

  console.log("\nconsole: " + (logs.length ? "\n  " + logs.join("\n  ") : "clean"));
  check("the pages logged nothing", logs.length === 0, logs.join(" | "));
} finally {
  try {
    ws?.close();
  } catch {
    /* already gone */
  }
  chrome.kill();
  await sleep(600);
  if (ticketId) sql(`DELETE FROM TRN_TicketAttachment WHERE TicketId = ${ticketId}; DELETE FROM TRN_TicketMessage WHERE TicketId = ${ticketId}; DELETE FROM TRN_Ticket WHERE TicketId = ${ticketId};`);
  sql(`DELETE FROM MAP_UserRole WHERE UserId = ${uid}; UPDATE MST_User SET IsDeleted = 1, IsActive = 0 WHERE UserId = ${uid}`);
  try {
    execSync(`powershell -NoProfile -Command "Remove-Item -Recurse -Force '${PROFILE}' -ErrorAction SilentlyContinue"`);
  } catch {
    /* the profile dir sometimes holds a lock for a moment; it is in shots/ and harmless */
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  console.log("left behind: " + sql(`SET NOCOUNT ON; SELECT (SELECT COUNT(*) FROM TRN_Ticket WHERE CustomerId = ${uid}) AS Tickets, (SELECT COUNT(*) FROM MST_User WHERE UserId = ${uid} AND IsDeleted = 0) AS LiveUsers`).replace(/\s+/g, " "));
  process.exit(fail ? 1 : 0);
}
