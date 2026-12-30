// monthly-terms-portal: the admin ticks reach the customer portal. API + two headless Chromes.
//   node e2e_monthly_terms_portal.mjs [screenshot dir]
// Runs ONLY on RegalisWorkSpace_PRODTEST (a copy of production): web 8097 -> API 5099.
// Creates a throwaway admin, customer and Virtual Office workspace; puts back every setting,
// plan and booking it touches.
import { execFileSync, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const Q = "C:/RegalisBuild/testrun/q-prodtest.ps1", WEB = "http://127.0.0.1:8097", API = "http://127.0.0.1:5099/api", OUT = process.argv[2];
const KEY = "Workspace.MonthlyTerms", ALL = [1, 3, 6, 12];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sql = (s) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Q, "-Sql", s], { encoding: "utf8" }).trim();
const val = (s) => sql("SET NOCOUNT ON; " + s).split(/\r?\n/).map((l) => l.trim()).filter(Boolean).pop();
let pass = 0; const fails = [];
const check = (n, ok, d = "") => { ok ? pass++ : fails.push(n); console.log((ok ? "PASS  " : "FAIL  ") + n + (ok ? "" : "  :: " + (typeof d === "string" ? d : JSON.stringify(d)).slice(0, 500))); };
const call = async (method, p, token, body) => {
  const r = await fetch(API + p, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) }, body: body && JSON.stringify(body) });
  const j = await r.json().catch(() => null); return { s: r.status, d: j?.data, code: j?.errors?.[0]?.code, msg: j?.errors?.[0]?.message ?? j?.message, j };
};
const run = crypto.randomBytes(4).toString("hex"), users = [];
const mkUser = (type, role) => {
  const email = `qa-mt-${role.toLowerCase()}-${run}@example.test`, pw = "Mt" + crypto.randomBytes(9).toString("hex") + "A7#";
  const salt = crypto.randomBytes(16), h = `v1.210000.${salt.toString("base64")}.${crypto.pbkdf2Sync(pw, salt, 210000, 32, "sha256").toString("base64")}`;
  const id = Number(val(`INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified, IsMobileVerified, Status, FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed, DefaultLocationId) OUTPUT inserted.UserId VALUES (${type}, N'QA terms ${role} ${run}', N'${email}', N'9${String(crypto.randomInt(1e9)).padStart(9, "0")}', N'${h}', 1, 1, 1, 0, 0, SYSUTCDATETIME(), 1, 0, 0, 2)`));
  users.push(id); sql(`INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT ${id}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = '${role}'`);
  return { id, email, pw };
};
class Browser {
  constructor(name) { this.name = name; this.errors = []; this.n = 0; this.p = new Map(); }
  async open() {
    this.dir = fs.mkdtempSync(path.join(os.tmpdir(), "rgmt-"));
    this.proc = spawn("C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${this.dir}`, "--no-first-run", "--disable-gpu", "--window-size=1366,1100", "about:blank"], { stdio: "ignore" });
    let t; for (let i = 0; i < 100 && !t; i++) { try { const port = fs.readFileSync(path.join(this.dir, "DevToolsActivePort"), "utf8").split("\n")[0].trim(); t = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((x) => x.type === "page"); } catch { await sleep(250); } }
    this.ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((r) => (this.ws.onopen = r));
    this.ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id) { this.p.get(m.id)?.(m.result ?? m); this.p.delete(m.id); return; }
      if (m.method === "Runtime.exceptionThrown") this.errors.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
      if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") this.errors.push(m.params.args.map((a) => a.value ?? a.description ?? "").join(" ")); };
    await this.send("Runtime.enable"); await this.send("Page.enable");
  }
  send(method, params = {}) { return new Promise((r) => { const i = ++this.n; this.p.set(i, r); this.ws.send(JSON.stringify({ id: i, method, params })); }); }
  async js(x) { return (await this.send("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true })).result?.value; }
  async until(x, ms = 12000) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await this.js(x); if (v) return v; await sleep(150); } return v; }
  async go(p, ready) { await this.send("Page.navigate", { url: WEB + p }); await sleep(400); return this.until(ready); }
  async shot(f) { if (!OUT) return; const r = await this.send("Page.captureScreenshot", { format: "png" }); fs.writeFileSync(path.join(OUT, f + ".png"), Buffer.from(r.data, "base64")); }
  async login(p, u) {
    await this.go(p, "!!document.querySelector('input[type=password]')");
    await this.js(`(() => { const s=(e,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,v);e.dispatchEvent(new Event('input',{bubbles:true}))}; s(document.querySelector('input[type=email],input[name=email],input[autocomplete=username]'),${JSON.stringify(u.email)}); s(document.querySelector('input[type=password]'),${JSON.stringify(u.pw)}); document.querySelector('form').requestSubmit(); })()`);
    return this.until("!/login/.test(location.pathname) && location.pathname");
  }
  async close() { try { this.ws?.close(); } catch {} this.proc?.kill(); await sleep(500); try { fs.rmSync(this.dir, { recursive: true, force: true }); } catch {} }
}
const CARD = (title) => `[...document.querySelectorAll('.choice-card')].find(c=>(c.querySelector('.choice-card__title')?.innerText??'').trim().startsWith(${JSON.stringify(title)}))`;
const info = (title) => `(()=>{const c=${CARD(title)};if(!c)return null;const b=[...c.querySelectorAll('input[type=checkbox]')];return{text:c.innerText,disabled:!!c.disabled,filter:getComputedStyle(c).filter,ticks:b.map(x=>x.checked),labels:b.map(x=>x.getAttribute('aria-label'))}})()`;
const click = (title) => `(()=>{const c=${CARD(title)};if(!c)return !1;c.click();return !0})()`;
const tick = (title, label) => `(()=>{const c=${CARD(title)};const b=[...c.querySelectorAll('input[type=checkbox]')].find(x=>x.getAttribute('aria-label')===${JSON.stringify(label + " on sale")});b.click();return !0})()`;
const term = (m) => (m === 1 ? "1 month" : m + " months");

let A, C, original, voWs, plansBefore, ab, cb;
const put = (v) => call("PUT", "/settings", A, { settings: [{ settingKey: KEY, settingValue: typeof v === "string" ? v : JSON.stringify(v) }] });
try {
  if (val("SELECT DB_NAME()") !== "RegalisWorkSpace_PRODTEST") throw new Error("not PRODTEST");
  const admin = mkUser(2, "ADMIN"), cust = mkUser(1, "CUSTOMER");
  A = (await call("POST", "/auth/login", null, { email: admin.email, password: admin.pw, portal: "admin" })).d?.accessToken;
  C = (await call("POST", "/auth/login", null, { email: cust.email, password: cust.pw, portal: "customer" })).d?.accessToken;
  if (!A || !C) throw new Error("API sign-in failed");
  const ob = await call("POST", "/profile/onboarding", C, { fullName: "QA terms", mobileNumber: "9" + String(crypto.randomInt(1e9)).padStart(9, "0"), companyName: "QA Co", addressLine1: "217, 8th Cross Rd", addressLine2: "BHEL", city: "Bengaluru", state: "Karnataka", country: "India", postalCode: "560098", dateOfBirth: "2001-07-21", gender: 2, gstin: "" });
  if (ob.s !== 200) throw new Error("onboarding: " + JSON.stringify(ob.j));
  original = (await call("GET", "/settings", A)).d.find((x) => x.settingKey === KEY)?.settingValue;
  const wss = (await call("GET", "/workspaces?page=1&pageSize=200", A)).d.items, types = (await call("GET", "/workspace-types", A)).d;
  const T = (c) => types.find((t) => t.typeCode === c).workspaceTypeId, loc = wss.find((w) => w.workspaceName === "Pinnacle").locationId;
  const id = (n) => wss.find((w) => w.workspaceName === n).workspaceId, hot1 = id("Hot Desk 01"), hot2 = id("Hot Desk 02"), pin = id("Pinnacle");
  const priced = wss.filter((w) => w.pricePerMonth > 0 && [T("DESK"), T("CABIN")].includes(w.workspaceTypeId)).map((w) => w.workspaceId);
  const one = Object.fromEntries(priced.map((i) => [i, [1]])); // exactly what is saved on live
  const terms = async (t) => (await call("GET", `/availability/monthly-terms?locationId=${loc}&workspaceTypeId=${t}`, C)).d;
  // Far enough ahead to miss the copied bookings, inside the 60-day limit.
  const start = new Date(Date.now() + 5.5 * 36e5 + 55 * 864e5).toISOString().slice(0, 10);
  const monthly = async (m) => (await call("GET", `/availability/monthly?locationId=${loc}&workspaceTypeId=${T("DESK")}&startDate=${start}&months=${m}`, C)).d ?? [];
  const quote = (w, m) => call("POST", "/bookings/monthly/quote", C, { workspaceId: w, startDate: start, months: m });

  console.log("-- API");
  await put("{}"); check("nothing unticked: all four terms", JSON.stringify(await terms(T("DESK"))) === "[1,3,6,12]", await terms(T("DESK")));
  await put("not json"); check("unreadable setting: all four terms, no error", JSON.stringify(await terms(T("CABIN"))) === "[1,3,6,12]");
  await put(one); check("as on live: desks offer 1 month only, at once", JSON.stringify(await terms(T("DESK"))) === "[1]", await terms(T("DESK")));
  check("cabins too", JSON.stringify(await terms(T("CABIN"))) === "[1]");
  check("a meeting room type has no monthly terms", JSON.stringify(await terms(T("MEETING_ROOM"))) === "[]");
  let l = await monthly(3), r = (w) => l.find((x) => x.workspaceId === w);
  check("3 months: Pinnacle is off sale", r(pin)?.isAvailable === false && r(pin).unavailableReason === "TermOffSale", r(pin));
  check("3 months: an unpriced hot desk is walk-in", r(hot2)?.unavailableReason === "WalkIn", r(hot2));
  l = await monthly(1); check("1 month: Hot Desk 01 can be booked", r(hot1)?.isAvailable === true, r(hot1));
  check("1 month: Pinnacle can be booked", r(pin)?.isAvailable === true, r(pin));
  let q = await quote(pin, 3); check("an off-sale term is refused by the quote", q.s >= 400 && q.code === "MONTHLY_TERM_NOT_OFFERED", q);
  q = await call("POST", "/bookings/monthly", C, { workspaceId: pin, startDate: start, months: 12 }); check("and by the booking itself", q.code === "MONTHLY_TERM_NOT_OFFERED", q);
  q = await call("POST", `/admin/on-behalf/${cust.id}/bookings/monthly`, A, { workspaceId: pin, startDate: start, months: 6 }); check("and for a staff booking", q.code === "MONTHLY_TERM_NOT_OFFERED", q);
  q = await quote(hot2, 1); check("an unpriced hot desk is refused", q.s >= 400 && /no monthly price/.test(q.msg), q);
  q = await quote(pin, 1); check("a term on sale is still priced", q.s === 200 && q.d.totalAmount === 10620, q);
  q = await call("POST", "/bookings/monthly", C, { workspaceId: hot1, startDate: start, months: 1 }); check("Hot Desk 01 books for 1 month", q.s === 201 && q.d.totalAmount === 8260, q);
  if (q.d?.bookingId) { l = await monthly(1); check("and then shows Booked", r(hot1).unavailableReason === "Booked", r(hot1)); const x = await call("POST", `/bookings/${q.d.bookingId}/cancel`, C, { reason: "test" }); check("the test hold is released", x.s === 200, x); }
  await put({ ...one, [hot1]: [3] }); q = await quote(hot1, 1); check("untick a hot desk's term: refused", q.code === "MONTHLY_TERM_NOT_OFFERED", q);
  await put(one);
  check("customers still cannot read the settings", (await call("GET", "/settings", C)).s === 403);

  const plans = (await call("GET", "/pass-plans", A)).d.filter((p) => /^MEM-VIRTUAL-/.test(p.planCode)); plansBefore = plans;
  const mk = await call("POST", "/workspaces", A, { locationId: loc, workspaceTypeId: T("VIRTUAL_WORKSPACE"), workspaceCode: "QA-V-" + run.toUpperCase(), workspaceName: "QA Virtual Office", floorNumber: null, capacity: 1, pricePerHour: 20, pricePerDay: null, pricePerMonth: 2500, equipment: null, description: null, isBookable: false, amenityIds: [] });
  voWs = mk.d?.workspaceId; if (!voWs) throw new Error("no VO workspace: " + JSON.stringify(mk.j));

  console.log("-- screens");
  ab = new Browser("admin"); cb = new Browser("customer"); await Promise.all([ab.open(), cb.open()]);
  const [la, lc] = await Promise.all([ab.login("/admin/login", admin), cb.login("/login", cust)]);
  check("both signed in", !!la && !!lc, [la, lc]); if (!la || !lc) throw new Error("not signed in (login limit is 5 a minute)");
  await ab.go("/admin/workspaces", `!!(${CARD("QA Virtual Office")}) && (${info("QA Virtual Office")}).ticks.length===4`);
  await ab.until(`(${info("Pinnacle")})?.ticks[1]===false`);
  for (const n of ["Hot Desk 02", "Hot Desk 03", "Hot Desk 04", "Hot Desk 05"]) { const c = await ab.js(info(n)); check(`admin: ${n} has four ticks, all inactive`, c?.ticks.length === 4 && c.ticks.every((x) => !x) && (c.text.match(/Inactive/g) ?? []).length === 4, c); }
  let c = await ab.js(info("Hot Desk 01")); check("admin: Hot Desk 01 shows its saved tick", JSON.stringify(c?.ticks) === "[true,false,false,false]", c);
  c = await ab.js(info("QA Virtual Office")); const want = ALL.map((m) => plans.find((p) => p.planCode === `MEM-VIRTUAL-${m}M`).isActive);
  check("admin: Virtual Office ticks match its plans", JSON.stringify(c?.ticks) === JSON.stringify(want), c);
  await ab.js(`${CARD("QA Virtual Office")}.scrollIntoView({block:'center'})`); await ab.shot("admin-virtual-office");
  await ab.js(`${CARD("Hot Desk 02")}.scrollIntoView({block:'center'})`); await ab.shot("admin-hot-desks");
  await ab.js(tick("Hot Desk 02", "1 month")); await sleep(600);
  check("admin: ticking an unpriced hot desk asks for the price and opens Edit", await ab.js("/Set Price \\/ month for Hot Desk 02 first/.test(document.body.innerText) && !!document.getElementById('ws-desc')"));
  check("and saves nothing", (await call("GET", "/settings", A)).d.find((x) => x.settingKey === KEY).settingValue === JSON.stringify(one));

  // Customer: Desk
  const toDesk = async () => { await cb.go("/book", `!!(${CARD("Desk")})`); await cb.js(click("Desk")); await cb.until(`!!(${CARD("12 months")})`); await sleep(900); };
  await toDesk();
  const cards = async () => { const o = {}; for (const m of ALL) o[m] = await cb.js(info(term(m))); return o; };
  let k = await cards(); check("customer: 1 month can be chosen", k[1] && !k[1].disabled && !/Not available/.test(k[1].text), k[1]);
  check("customer: 3, 6 and 12 months are greyed out", [3, 6, 12].every((m) => k[m]?.disabled && /grayscale/.test(k[m].filter) && /Not available/.test(k[m].text)), k);
  await cb.js(`${CARD("12 months")}.scrollIntoView({block:'center'})`); await cb.shot("customer-desk-terms");

  // The admin ticks 3 months on for one desk only, on the screen.
  await ab.go("/admin/workspaces", `!!(${CARD("Pinnacle")})`); await ab.until(`(${info("Pinnacle")})?.ticks[1]===false`);
  await ab.js(tick("Pinnacle", "3 months")); await ab.until("/3 months is on sale/.test(document.body.innerText)");
  await toDesk(); k = await cards(); check("customer: ticking 3 months in admin opens it", !k[3].disabled && k[6].disabled && k[12].disabled, k);
  await cb.js(click("3 months")); await sleep(300);
  await cb.js("[...document.querySelectorAll('button')].find(b=>/Find available workspaces/.test(b.innerText)).click()");
  await cb.until(`!!(${CARD("Pinnacle")})`);
  c = await cb.js(info("Pinnacle")); check("customer: Pinnacle is not greyed for its term", c && !/Not offered/.test(c.text), c);
  c = await cb.js(info("Aurelia")); check("customer: another desk is greyed 'Not offered'", c?.disabled && /Not offered/.test(c.text), c);
  c = await cb.js(info("Hot Desk 01")); check("customer: Hot Desk 01 is greyed for 3 months", c?.disabled && /Not offered/.test(c.text), c);
  c = await cb.js(info("Hot Desk 02")); check("customer: an unpriced hot desk is greyed 'Walk-in only'", c?.disabled && /Walk-in only/.test(c.text), c);
  await cb.shot("customer-desk-list");
  await toDesk(); await cb.js(click("1 month")); await sleep(300);
  await cb.js("[...document.querySelectorAll('button')].find(b=>/Find available workspaces/.test(b.innerText)).click()"); await cb.until(`!!(${CARD("Hot Desk 01")})`);
  c = await cb.js(info("Hot Desk 01")); check("customer: Hot Desk 01 is open for its ticked term", c && !c.disabled, c);

  // Virtual Office: untick / tick 3 months in admin, look as the customer
  const toVo = async () => { await cb.go("/book", `!!(${CARD("Virtual")})`); await cb.js(click("Virtual")); await cb.until(`!!(${CARD("12 months")})`); await sleep(400); return cards(); };
  const p3 = plans.find((p) => p.planCode === "MEM-VIRTUAL-3M"), s3 = p3.isActive;
  for (const on of [!s3, s3]) {
    await ab.go("/admin/workspaces", `(${info("QA Virtual Office")})?.ticks.length===4`); await ab.js(tick("QA Virtual Office", "3 months"));
    await ab.until(`/Virtual Office 3 months is ${on ? "on" : "off"} sale/.test(document.body.innerText)`);
    k = await toVo(); check(`Virtual Office 3 months ${on ? "ticked: open" : "unticked: greyed"} for the customer`, k[3] && k[3].disabled === !on && /Not available/.test(k[3].text) === !on, k[3]);
    if (!on) { await cb.js(`${CARD("12 months")}.scrollIntoView({block:'center'})`); await cb.shot("customer-virtual-office"); const x = await call("POST", "/passes/purchase", C, { passPlanId: p3.passPlanId, validFrom: start, paymentMethod: "wallet" }); check("and the server refuses it", x.s >= 400 && x.s < 500, x); }
  }
  const after = (await call("GET", "/pass-plans", A)).d.find((p) => p.passPlanId === p3.passPlanId); check("the plan is otherwise unchanged", JSON.stringify(after) === JSON.stringify(p3), after);
  check("admin: no console errors", ab.errors.length === 0, ab.errors); check("customer: no console errors", cb.errors.length === 0, cb.errors);
} catch (e) { fails.push("suite: " + e.message); console.log("FAIL  suite :: " + e.stack); } finally {
  await Promise.all([ab?.close(), cb?.close()]);
  if (A && original != null) console.log("setting restored:", (await put(original)).s);
  if (A && plansBefore) for (const p of (await call("GET", "/pass-plans", A)).d) { const b = plansBefore.find((x) => x.passPlanId === p.passPlanId); if (b && b.isActive !== p.isActive) sql(`UPDATE MST_PassPlan SET IsActive=${b.isActive ? 1 : 0} WHERE PassPlanId=${p.passPlanId}`); }
  if (voWs) console.log("test workspace removed:", (await call("DELETE", `/workspaces/${voWs}`, A)).s);
  for (const u of users) sql(`DELETE FROM TRN_RefreshToken WHERE UserId=${u}; DELETE FROM TRN_LoginHistory WHERE UserId=${u}; DELETE FROM MAP_UserRole WHERE UserId=${u}; UPDATE MST_User SET IsDeleted=1, IsActive=0, Email=CONCAT('deleted-',UserId,'@example.test') WHERE UserId=${u};`);
  console.log("test users removed");
}
console.log(`\n${pass} passed, ${fails.length} failed`); process.exit(fails.length ? 1 : 0);
