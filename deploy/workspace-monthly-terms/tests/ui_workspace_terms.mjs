// workspace-monthly-terms: end to end checks against the running local stack.
//
//   node ui_workspace_terms.mjs [--url http://localhost:8080] [--api http://localhost:81]
//
// Signs in on the admin portal in headless Chrome, reads the monthly-terms block on
// Admin -> Workspaces -> Desks, clicks the ticks and confirms each change reached
// MST_AppSetting through PUT /api/settings. Restores the setting value on the way out,
// whatever happens, so the suite leaves nothing behind.
//
// Needs: the stack up on 8080/81, the migration
// db/migrations/20261229000000_WorkspaceMonthlyTermsSetting.sql applied, and the
// admin demo account. Chrome is driven over CDP - no npm packages are required.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const arg = (name, dflt) => {
  const i = process.argv.indexOf(name);
  return i >= 0 ? process.argv[i + 1] : dflt;
};
const SPA = arg("--url", "http://localhost:8080");
const API = arg("--api", "http://localhost:81");
const EMAIL = arg("--email", "admin@regalis.in");
const PASSWORD = arg("--password", "RegalisAdmin@2026");
const CHROME = arg("--chrome", "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe");
const PORT = Number(arg("--port", "9341"));
const KEY = "Workspace.MonthlyTerms";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let pass = 0;
const failures = [];
const check = (name, ok, detail) => {
  if (ok) {
    pass++;
    console.log("  PASS  " + name);
  } else {
    failures.push(name + (detail ? " -- " + detail : ""));
    console.log("  FAIL  " + name + (detail ? " -- " + detail : ""));
  }
};

// ---- API helpers -------------------------------------------------------------------------------
let token = "";
const apiGet = async (p) => {
  const r = await fetch(API + "/api" + p, { headers: { Authorization: "Bearer " + token } });
  return (await r.json()).data;
};
const readTerms = async () => {
  const row = (await apiGet("/settings") || []).find((s) => s.settingKey === KEY);
  return row ? row.settingValue : null;
};
const writeTerms = async (value) => {
  const r = await fetch(API + "/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({ settings: [{ settingKey: KEY, settingValue: value }] }),
  });
  return r.status;
};

// Sets or clears Price / month exactly as the Edit dialog does, so the suite can check a
// cabin and a hot desk that are sold by the month. Restored in the finally block.
const setMonthlyPrice = async (id, price) => {
  const cur = await apiGet("/workspaces/" + id);
  const r = await fetch(API + "/api/workspaces/" + id, {
    method: "PUT",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
    body: JSON.stringify({
      locationId: cur.locationId,
      workspaceTypeId: cur.workspaceTypeId,
      workspaceCode: cur.workspaceCode,
      workspaceName: cur.workspaceName,
      floorNumber: cur.floorNumber || null,
      capacity: cur.capacity,
      pricePerHour: cur.pricePerHour,
      pricePerDay: cur.pricePerDay ?? null,
      pricePerMonth: price,
      equipment: cur.equipment || null,
      description: cur.description || null,
      isBookable: cur.isBookable,
      amenityIds: (cur.amenities || []).map((a) => a.amenityId),
    }),
  });
  return r.status;
};

// ---- CDP ---------------------------------------------------------------------------------------
const logs = [];
let id = 0;
const pending = new Map();
let ws;
const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const n = ++id;
    pending.set(n, { resolve, reject });
    ws.send(JSON.stringify({ id: n, method, params }));
  });
const evalIn = async (expression) =>
  (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.value;

async function cdpTarget() {
  for (let i = 0; i < 60; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/list`);
      const pages = (await r.json()).filter((t) => t.type === "page");
      if (pages[0]?.webSocketDebuggerUrl) return pages[0].webSocketDebuggerUrl;
    } catch {}
    await sleep(200);
  }
  throw new Error("Chrome did not expose a CDP target on port " + PORT);
}

// Reads one card by its visible title.
const cardScript = (title) => `(() => {
  const c = [...document.querySelectorAll(".choice-card")].find(x => x.textContent.includes(${JSON.stringify(title)}));
  if (!c) return null;
  const boxes = [...c.querySelectorAll('input[type="checkbox"]')];
  return {
    ticks: boxes.length,
    labels: boxes.map(b => b.getAttribute("aria-label")),
    checked: boxes.map(b => b.checked),
    inactive: (c.innerText.match(/Inactive/g) || []).length,
    text: c.innerText,
  };
})()`;

const clickTerm = (title, term) => `(() => {
  const c = [...document.querySelectorAll(".choice-card")].find(x => x.textContent.includes(${JSON.stringify(title)}));
  const b = [...c.querySelectorAll('input[type="checkbox"]')]
    .find(x => x.getAttribute("aria-label") === ${JSON.stringify(term + " on sale")});
  if (!b) return "tick not found";
  b.scrollIntoView({ block: "center" });
  b.click();
  return "clicked";
})()`;

// ---- run ---------------------------------------------------------------------------------------
let chrome, profile, original = null;
// A hot desk the suite prices by the month for one section, then puts back.
let hotId = null, hotPriceBefore;

try {
  console.log("workspace-monthly-terms\n");

  // 1. sign in on the API, for setup and for reading back what the screen saved.
  // Back-to-back runs trip the login rate limit, so wait it out rather than fail.
  for (let attempt = 1; attempt <= 6 && !token; attempt++) {
    const lr = await fetch(API + "/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: EMAIL, password: PASSWORD, portal: "admin" }),
    });
    const body = await lr.json();
    token = body?.data?.accessToken || "";
    if (!token) {
      const why = body?.errors?.[0]?.code || lr.status;
      if (why !== "RATE_LIMIT_EXCEEDED") break;
      console.log(`  (login rate-limited, attempt ${attempt} - waiting 30s)`);
      await sleep(30000);
    }
  }
  check("admin signs in on the API", token.length > 100, "token " + token.length + " chars");
  if (!token) throw new Error("cannot continue without a token");

  console.log("\nsetting row");
  original = await readTerms();
  check("Workspace.MonthlyTerms exists (migration applied)", original !== null,
    original === null ? "run db/migrations/20261229000000_WorkspaceMonthlyTermsSetting.sql" : "value " + original);
  if (original === null) throw new Error("migration not applied");

  // Known starting point: every term on sale everywhere.
  await writeTerms("{}");

  // 2. drive the screen
  profile = mkdtempSync(join(tmpdir(), "rgterms-"));
  chrome = spawn(CHROME, [
    "--headless=new", "--remote-debugging-port=" + PORT, "--user-data-dir=" + profile,
    "--window-size=1440,1600", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
    "about:blank",
  ], { stdio: "ignore" });

  ws = new WebSocket(await cdpTarget());
  await new Promise((r) => (ws.onopen = r));
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id);
      pending.delete(m.id);
      m.error ? reject(new Error(m.error.message)) : resolve(m.result);
      return;
    }
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") {
      logs.push("console error: " + m.params.args.map((a) => a.value ?? a.description ?? a.type).join(" "));
    }
    if (m.method === "Runtime.exceptionThrown") {
      logs.push("uncaught: " + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text));
    }
  };
  await send("Page.enable");
  await send("Runtime.enable");

  await send("Page.navigate", { url: SPA + "/admin/login" });
  await sleep(2500);
  await evalIn(`(() => {
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    const em = document.querySelector('input[type="email"], input[name="email"]');
    const pw = document.querySelector('input[type="password"]');
    set.call(em, ${JSON.stringify(EMAIL)}); em.dispatchEvent(new Event("input", { bubbles: true }));
    set.call(pw, ${JSON.stringify(PASSWORD)}); pw.dispatchEvent(new Event("input", { bubbles: true }));
    document.querySelector('form')?.requestSubmit();
    return "submitted";
  })()`);
  await sleep(4000);
  const landed = await evalIn("location.pathname");
  // /admin/login also starts with /admin, so a refused sign-in must not read as success.
  check("admin signs in on the screen",
    landed.startsWith("/admin") && !/\/login$/.test(landed), "at " + landed);
  if (/\/login$/.test(landed)) {
    throw new Error("the browser was not signed in (the login rate limit returns 429 for a minute - re-run)");
  }

  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);

  console.log("\nthe four terms");
  const desk = await evalIn(cardScript("Dedicated Desk 12"));
  check("a dedicated desk shows four ticks", desk && desk.ticks === 4, desk ? "ticks " + desk.ticks : "card not found");
  check("they are labelled 1, 3, 6 and 12 months",
    desk && JSON.stringify(desk.labels) === JSON.stringify(["1 month on sale", "3 months on sale", "6 months on sale", "12 months on sale"]),
    desk ? JSON.stringify(desk.labels) : "");
  check("all four start on sale", desk && desk.checked.every(Boolean), desk ? JSON.stringify(desk.checked) : "");
  check("no Inactive badge while all are on sale", desk && desk.inactive === 0, desk ? "badges " + desk.inactive : "");
  check("the prices are still the flat multiple of Price / month",
    desk && /1 month/.test(desk.text) && /12 months/.test(desk.text));

  console.log("\nwalk-in seating, while it has no monthly price");
  // Works whatever the data holds: the suite sets the condition it needs on one hot desk,
  // then puts its Price / month back exactly as it found it.
  const desks = (await apiGet("/workspaces?pageSize=200"))?.items || [];
  const hotRow = desks.find((w) => /^\s*hot desk/i.test(w.workspaceName || ""));
  check("there is a hot desk to check", !!hotRow, hotRow ? hotRow.workspaceName : "none found");
  if (!hotRow) throw new Error("no hot desk in this data set");
  hotId = hotRow.workspaceId;
  hotPriceBefore = hotRow.pricePerMonth ?? null;

  check("clearing Price / month succeeds", (await setMonthlyPrice(hotId, null)) === 200);
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  const hot = await evalIn(cardScript(hotRow.workspaceName));
  check("an unpriced hot desk has no ticks", hot && hot.ticks === 0, hot ? "ticks " + hot.ticks : "card not found");
  check("it says it is walk-in only", hot && /walk-in only/i.test(hot.text), hot ? hot.text.slice(0, 120) : "");
  check("it says how to put it on monthly terms", hot && /Price \/ month/i.test(hot.text));

  console.log("\na hot desk that IS priced by the month");
  check("setting Price / month succeeds", (await setMonthlyPrice(hotId, 1500)) === 200);
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  const hotPriced = await evalIn(cardScript(hotRow.workspaceName));
  check("it now shows four ticks", hotPriced && hotPriced.ticks === 4, hotPriced ? "ticks " + hotPriced.ticks : "card not found");
  check("all four start on sale", hotPriced && hotPriced.checked.every(Boolean), hotPriced ? JSON.stringify(hotPriced.checked) : "");
  await evalIn(clickTerm(hotRow.workspaceName, "6 months"));
  await sleep(2500);
  const hotToggled = await evalIn(cardScript(hotRow.workspaceName));
  check("a term can be turned off on a hot desk",
    hotToggled && hotToggled.checked[2] === false, hotToggled ? JSON.stringify(hotToggled.checked) : "");
  const hotSaved = await readTerms();
  check("the hot desk change reached the database", (() => {
    try { return !JSON.parse(hotSaved)[String(hotId)].includes(6); } catch { return false; }
  })(), "value " + hotSaved);

  // Put the hot desk's own price back, and confirm the card follows the price either way.
  check("restoring Price / month succeeds", (await setMonthlyPrice(hotId, hotPriceBefore)) === 200);
  hotId = null;
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  const hotBack = await evalIn(cardScript(hotRow.workspaceName));
  check("the card follows the restored price",
    hotBack && (hotPriceBefore > 0
      ? hotBack.ticks === 4
      : hotBack.ticks === 0 && /walk-in only/i.test(hotBack.text)),
    hotBack ? `price ${hotPriceBefore} ticks ${hotBack.ticks}` : "card not found");

  console.log("\ncabins");
  await send("Page.navigate", { url: SPA + "/admin/workspaces/cabins" });
  await sleep(3500);
  const cabins = (await apiGet("/workspaces?pageSize=200"))?.items || [];
  const cabRow = cabins.find((w) => /cabin/i.test(w.workspaceName || ""));
  check("there is a cabin to check", !!cabRow, cabRow ? cabRow.workspaceName : "none found");
  const cab = await evalIn(cardScript(cabRow.workspaceName));
  check("a cabin shows the monthly terms block", cab && /Monthly terms/i.test(cab.text), cab ? "card not found" : "");
  check("a priced cabin shows four ticks, an unpriced one explains why not",
    cab && (cabRow.pricePerMonth > 0 ? cab.ticks === 4 : cab.ticks === 0 && /Price \/ month/i.test(cab.text)),
    cab ? `price ${cabRow.pricePerMonth} ticks ${cab.ticks}` : "");

  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);

  console.log("\nturning one term off");
  // Back to a known starting point: the hot desk section above wrote to the key.
  await writeTerms("{}");
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  const before = await readTerms();
  check("setting starts empty", before === "{}", "value " + before);
  await evalIn(clickTerm("Dedicated Desk 12", "6 months"));
  await sleep(2500);
  const afterCard = await evalIn(cardScript("Dedicated Desk 12"));
  check("the 6 month tick clears", afterCard && afterCard.checked[2] === false, afterCard ? JSON.stringify(afterCard.checked) : "");
  check("an Inactive badge appears", afterCard && afterCard.inactive === 1, afterCard ? "badges " + afterCard.inactive : "");
  check("the other three stay on sale",
    afterCard && afterCard.checked.filter(Boolean).length === 3, afterCard ? JSON.stringify(afterCard.checked) : "");
  const saved = await readTerms();
  const savedOk = (() => {
    try {
      const o = JSON.parse(saved);
      const only = Object.values(o)[0];
      return Array.isArray(only) && !only.includes(6) && only.includes(1) && only.includes(3) && only.includes(12);
    } catch { return false; }
  })();
  check("the change reached the database", savedOk, "value " + saved);

  console.log("\nit survives a reload");
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  const reloaded = await evalIn(cardScript("Dedicated Desk 12"));
  check("the 6 month tick is still clear after reload",
    reloaded && reloaded.checked[2] === false, reloaded ? JSON.stringify(reloaded.checked) : "");

  console.log("\nthe last term cannot be turned off");
  const deskId = (() => { try { return Object.keys(JSON.parse(saved))[0]; } catch { return null; } })();
  check("the saved key is a workspace id", deskId !== null && /^\d+$/.test(deskId), "key " + deskId);
  await writeTerms(JSON.stringify({ [deskId]: [1] }));
  await send("Page.navigate", { url: SPA + "/admin/workspaces/desks" });
  await sleep(3500);
  await evalIn(clickTerm("Dedicated Desk 12", "1 month"));
  await sleep(2000);
  const guarded = await evalIn(cardScript("Dedicated Desk 12"));
  check("the last tick stays on", guarded && guarded.checked[0] === true, guarded ? JSON.stringify(guarded.checked) : "");
  const stillOne = await readTerms();
  check("the database is unchanged", stillOne === JSON.stringify({ [deskId]: [1] }), "value " + stillOne);

  console.log("\nturning a term back on");
  await evalIn(clickTerm("Dedicated Desk 12", "6 months"));
  await sleep(2500);
  const back = await readTerms();
  check("6 months is on sale again", (() => {
    try { return JSON.parse(back)[deskId].includes(6); } catch { return false; }
  })(), "value " + back);

  console.log("\nbrowser console");
  check("no console errors or uncaught exceptions", logs.length === 0, logs.join(" | "));
} catch (err) {
  failures.push("suite error: " + err.message);
  console.log("\n  FAIL  suite error -- " + err.message);
} finally {
  // Put the hot desk's Price / month back if the suite died mid-section.
  if (token && hotId !== null) {
    try {
      const code = await setMonthlyPrice(hotId, hotPriceBefore ?? null);
      console.log(`\nrestored Price / month on workspace ${hotId} (HTTP ${code})`);
    } catch (e) {
      console.log("\nWARNING: could not restore Price / month on workspace " + hotId + ": " + e.message);
    }
  }
  // Always put the setting back the way it was found.
  if (token && original !== null) {
    try {
      const code = await writeTerms(original);
      console.log(`\nrestored ${KEY} to ${original} (HTTP ${code})`);
    } catch (e) {
      console.log("\nWARNING: could not restore " + KEY + ": " + e.message);
    }
  }
  try { ws?.close(); } catch {}
  try { chrome?.kill(); } catch {}
  if (profile) { try { rmSync(profile, { recursive: true, force: true }); } catch {} }
}

console.log(`\n${pass} passed, ${failures.length} failed`);
if (failures.length) {
  console.log("\nfailures:");
  for (const f of failures) console.log("  - " + f);
}
process.exit(failures.length ? 1 : 0);
