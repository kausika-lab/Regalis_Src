// booking-start-end-popup kit (1 Dec 2026): static checks on the shipped front end.
//   node --test deploy/booking-start-end-popup/tests/booking-start-end-popup.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "fs";
import os from "os";
import path from "path";
import { execFileSync } from "child_process";
import { fileURLToPath } from "url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const KIT = path.join(HERE, "..");
const FRONT = path.join(KIT, "..", "..", "frontend");
const WELCOME_KIT_CHUNK = path.join(KIT, "..", "welcome-popup", "frontend", "assets", "WelcomePopup-WP1.js");
const chunk = fs.readFileSync(path.join(KIT, "frontend", "assets", "BookingPopups-BP1.js"), "utf8");
const index = fs.readFileSync(path.join(FRONT, "assets", "index-DI5X4c9f.js"), "utf8");
const welcome = fs.readFileSync(path.join(FRONT, "assets", "WelcomePopup-WP1.js"), "utf8");
const sw = fs.readFileSync(path.join(FRONT, "sw.js"), "utf8");

test("the pop-up text is exactly the brief's", () => {
  assert.ok(chunk.includes('title: "Your Booking Has Started!"'));
  assert.ok(chunk.includes('body: "Your booked workspace is now ready. Enjoy your time at Regalis Workspace!"'));
  assert.ok(chunk.includes('title: "Your Booking Has Ended!"'));
  assert.ok(
    chunk.includes(
      'body: "Your scheduled booking time has ended. Thank you for choosing Regalis Workspace. We hope you had a great experience!"'
    )
  );
  assert.ok(chunk.includes('"OK"'));
});

test("the chunk calls the two endpoints, waits for the welcome pop-up, polls gently, closes even when the call fails", () => {
  assert.ok(chunk.includes('http.get("/customer/booking-popups")'));
  assert.ok(chunk.includes('http.post("/customer/booking-popups/seen", { bookingId: it.bookingId, kind: it.kind, source: it.source })'));
  assert.ok(chunk.includes('import { whenWelcomeDone } from "./WelcomePopup-WP1.js";'));
  assert.match(chunk, /whenWelcomeDone\(userId\)\.then\(/);
  assert.ok(chunk.includes("export const POLL_MS = 60000;"));
  assert.ok(chunk.includes("export const MIN_GAP_MS = 15000;"));
  assert.ok(chunk.includes('document.visibilityState === "hidden"'));
  assert.match(chunk, /try \{\s*await bookingPopupsApi\.seen\(current\);\s*\} catch \{[\s\S]*?\}\s*setQueue\(/);
  assert.ok(chunk.includes("markDone(userId, popupKey(current));"));
});

test("subtitle: workspace name and IST time; naive times are read as UTC", async () => {
  const src = chunk.replace(/^import .*$/gm, "").replace(/export function BookingPopups[\s\S]*$/, "");
  const mod = await import("data:text/javascript," + encodeURIComponent(src));
  assert.equal(mod.subtitleOf({ workspaceName: "Hot Desk 01", atUtc: "2026-12-01T03:05:00.000Z" }), "Hot Desk 01 · 01 Dec 2026, 08:35 am");
  assert.equal(mod.parseUtc("2026-12-01T03:05:00").toISOString(), "2026-12-01T03:05:00.000Z");
  assert.equal(mod.popupKey({ source: "pass", bookingId: 7, kind: "ended" }), "pass:7:ended");
});

test("the repo's bundles carry the gate once, after the welcome gate, customers only; the welcome chunk exports whenWelcomeDone", () => {
  assert.equal(index.split("function RGbookingPopGate(").length - 1, 1);
  assert.ok(index.includes("g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{}),g.jsx(RGbookingPopGate,{})]})"));
  assert.ok(index.includes('import("./BookingPopups-BP1.js")'));
  assert.match(index, /function RGbookingPopGate\(\)\{const u=Fn\(r=>r\.user\);return u&&u\.userType===1&&u\.userId\?/);
  assert.ok(fs.readFileSync(path.join(FRONT, "assets", "BookingPopups-BP1.js")).equals(Buffer.from(chunk)));
  assert.ok(welcome.includes("export function whenWelcomeDone(userId)"));
  assert.equal(welcome.split("settleWelcome(userId)").length - 1, 5); // its definition + already done, not shown, failed check, closed
  for (const f of ["index-DI5X4c9f.js", "WelcomePopup-WP1.js", "BookingPopups-BP1.js"]) {
    execFileSync(process.execPath, ["--check", path.join(FRONT, "assets", f)]);
  }
});

test("sw.js revisions", () => {
  for (const u of ["assets/BookingPopups-BP1.js", "assets/WelcomePopup-WP1.js", "assets/index-DI5X4c9f.js", "index.html"]) {
    assert.ok(sw.includes(`{url:"${u}",revision:"booking-start-end-popup-1"}`), u);
  }
});

test("apply.mjs: works on CRLF copies of the welcome-popup state, is idempotent, stops on a missing anchor", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bp-apply-"));
  fs.mkdirSync(path.join(tmp, "assets"));
  // Rebuild the bundle as the welcome-popup kit left it.
  const GATE_START = "/* booking-start-end-popup kit (1 Dec 2026)";
  let orig = index.replace(",g.jsx(RGbookingPopGate,{})]})", "]})");
  const a = orig.indexOf(GATE_START);
  const b = orig.indexOf("function RGwelcomeGate(", a);
  orig = orig.slice(0, a) + orig.slice(b);
  assert.equal(orig.includes("RGbookingPop"), false);
  fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), orig.replace(/\r?\n/g, "\r\n") + "\r\n");
  fs.writeFileSync(path.join(tmp, "assets", "WelcomePopup-WP1.js"), fs.readFileSync(WELCOME_KIT_CHUNK, "utf8").replace(/\r?\n/g, "\r\n"));
  fs.writeFileSync(path.join(tmp, "sw.js"), sw.replace(/"booking-start-end-popup-1"/g, '"welcome-popup-1"').replace('{url:"assets/BookingPopups-BP1.js",revision:"welcome-popup-1"},', ""));
  const run = () => execFileSync(process.execPath, [path.join(KIT, "frontend", "apply.mjs"), tmp], { encoding: "utf8" });
  const first = run();
  assert.match(first, /onboarding guard renders the booking pop-up gate\n/);
  assert.match(first, /settled when closed\n/);
  const once = fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8");
  assert.equal(once.split("function RGbookingPopGate(").length - 1, 1);
  assert.equal(once.replace(/\r\n/g, "\n").trimEnd(), index.replace(/\r\n/g, "\n").trimEnd());
  assert.equal(fs.readFileSync(path.join(tmp, "assets", "WelcomePopup-WP1.js"), "utf8").replace(/\r\n/g, "\n"), welcome.replace(/\r\n/g, "\n"));
  assert.match(run(), /nothing to change/);
  assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), once);
  assert.ok(fs.readFileSync(path.join(tmp, "sw.js"), "utf8").includes('{url:"assets/BookingPopups-BP1.js",revision:"booking-start-end-popup-1"}'));
  // missing anchor -> throws, nothing written
  fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "const x=1;");
  assert.throws(() => execFileSync(process.execPath, [path.join(KIT, "frontend", "apply.mjs"), tmp], { stdio: "pipe" }));
  assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), "const x=1;");
  fs.rmSync(tmp, { recursive: true, force: true });
});
