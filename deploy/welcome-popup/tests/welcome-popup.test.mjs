// welcome-popup kit (1 Dec 2026): static checks on the shipped front end.
//   node --test deploy/welcome-popup/tests/welcome-popup.test.mjs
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
const chunk = fs.readFileSync(path.join(KIT, "frontend", "assets", "WelcomePopup-WP1.js"), "utf8");
const index = fs.readFileSync(path.join(FRONT, "assets", "index-DI5X4c9f.js"), "utf8");
const sw = fs.readFileSync(path.join(FRONT, "sw.js"), "utf8");

test("the pop-up text is exactly the brief's", () => {
  assert.ok(chunk.includes('export const WELCOME_TITLE = "Welcome to Regalis Workspace!";'));
  assert.ok(chunk.includes(`"Thank you for registering with Regalis Workspace. We're delighted to have you with us!"`));
  assert.ok(chunk.includes('"Explore our workspace solutions and enjoy a seamless booking experience."'));
  assert.ok(chunk.includes('"Get Started"'));
});

test("the chunk calls the two endpoints and closes even when the call fails", () => {
  assert.ok(chunk.includes('http.get("/customer/welcome")'));
  assert.ok(chunk.includes('http.post("/customer/welcome-seen")'));
  assert.match(chunk, /try \{\s*await welcomeApi\.seen\(\);\s*\} catch \{[\s\S]*?\}\s*setOpen\(false\);/);
  assert.ok(chunk.includes("sessionStorage.setItem(doneKey(userId)"));
});

test("the repo's index bundle carries the gate once, inside the onboarding guard, customers only", () => {
  assert.equal(index.split("function RGwelcomeGate(").length - 1, 1);
  assert.ok(index.includes('g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{})]})'));
  assert.ok(index.includes("u&&u.userType===1&&u.userId?"));
  assert.ok(index.includes('import("./WelcomePopup-WP1.js")'));
  assert.ok(fs.readFileSync(path.join(FRONT, "assets", "WelcomePopup-WP1.js")).equals(Buffer.from(chunk)));
  execFileSync(process.execPath, ["--check", path.join(FRONT, "assets", "index-DI5X4c9f.js")]);
});

test("sw.js revisions", () => {
  assert.ok(sw.includes('{url:"assets/WelcomePopup-WP1.js",revision:"welcome-popup-1"}'));
  assert.ok(sw.includes('{url:"assets/index-DI5X4c9f.js",revision:"welcome-popup-1"}'));
  assert.ok(sw.includes('{url:"index.html",revision:"welcome-popup-1"}'));
});

test("apply.mjs: works on a CRLF copy of the unpatched bundle, is idempotent, stops on a missing anchor", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "wp-apply-"));
  fs.mkdirSync(path.join(tmp, "assets"));
  const GATE_START = "/* welcome-popup kit (1 Dec 2026)";
  // Rebuild the unpatched bundle from the patched one.
  let orig = index.replace('g.jsxs(g.Fragment,{children:[g.jsx(zr,{}),g.jsx(RGwelcomeGate,{})]})', "g.jsx(zr,{})");
  const a = orig.indexOf(GATE_START);
  const b = orig.indexOf("function P3(){", a);
  orig = orig.slice(0, a) + orig.slice(b);
  assert.equal(orig.includes("RGwelcome"), false);
  fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), orig.replace(/\n/g, "\r\n") + "\r\n");
  fs.writeFileSync(path.join(tmp, "sw.js"), sw.replace(/"welcome-popup-1"/g, '"x"').replace('{url:"assets/WelcomePopup-WP1.js",revision:"x"},', ""));
  const run = () => execFileSync(process.execPath, [path.join(KIT, "frontend", "apply.mjs"), tmp], { encoding: "utf8" });
  const first = run();
  assert.match(first, /onboarding guard renders the welcome gate\n/);
  const once = fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8");
  assert.equal(once.split("function RGwelcomeGate(").length - 1, 1);
  assert.match(run(), /nothing to change/);
  assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), once);
  assert.ok(fs.readFileSync(path.join(tmp, "sw.js"), "utf8").includes('{url:"assets/WelcomePopup-WP1.js",revision:"welcome-popup-1"}'));
  // missing anchor -> throws, nothing written
  fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "const x=1;");
  assert.throws(() => execFileSync(process.execPath, [path.join(KIT, "frontend", "apply.mjs"), tmp], { stdio: "pipe" }));
  assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), "const x=1;");
  fs.rmSync(tmp, { recursive: true, force: true });
});
