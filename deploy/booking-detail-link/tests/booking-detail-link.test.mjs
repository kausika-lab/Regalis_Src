// booking-detail-link kit (3 Dec 2026): static checks on the shipped front end.
//   node --test deploy/booking-detail-link/tests/booking-detail-link.test.mjs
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
const APPLY = path.join(KIT, "frontend", "apply.mjs");
const kitChunk = fs.readFileSync(path.join(KIT, "frontend", "assets", "BookingDetailPage-BD1.js"));
const index = fs.readFileSync(path.join(FRONT, "assets", "index-DI5X4c9f.js"), "utf8");
const sw = fs.readFileSync(path.join(FRONT, "sw.js"), "utf8");
const count = (hay, needle) => hay.split(needle).length - 1;

const LOADER = `RGbookingDetail=fe(()=>import("./BookingDetailPage-BD1.js"),"BookingDetailPage")`;
const ROUTE_NEW = `g.jsxs(P,{element:g.jsx(Ne,{permission:"BOOKING.VIEW"}),children:[g.jsx(P,{path:"/bookings",element:g.jsx(Pz,{})}),g.jsx(P,{path:"/bookings/:id",element:g.jsx(RGbookingDetail,{})})]})`;
const ROUTE_OLD = `g.jsx(P,{element:g.jsx(Ne,{permission:"BOOKING.VIEW"}),children:g.jsx(P,{path:"/bookings",element:g.jsx(Pz,{})})})`;

test("1.1 the chunk exists in frontend/assets and is byte-identical to the kit copy", () => {
  const p = path.join(FRONT, "assets", "BookingDetailPage-BD1.js");
  assert.ok(fs.existsSync(p));
  assert.ok(fs.readFileSync(p).equals(kitChunk));
  execFileSync(process.execPath, ["--check", p]);
  execFileSync(process.execPath, ["--check", path.join(FRONT, "assets", "index-DI5X4c9f.js")]);
});

test("1.2 loader and /bookings/:id route present exactly once, inside the BOOKING.VIEW guard next to /bookings", () => {
  assert.equal(count(index, "RGbookingDetail=fe("), 1);
  assert.equal(count(index, LOADER), 1);
  assert.equal(count(index, 'path:"/bookings/:id"'), 1);
  assert.equal(count(index, ROUTE_NEW), 1);
  assert.equal(count(index, ROUTE_OLD), 0);
  assert.equal(count(index, 'path:"/bookings"'), 1);
  assert.equal(count(index, 'import("./BookingDetailPage-BD1.js")'), 1);
});

test("1.3 every named import of the chunk is exported by the file it imports from", () => {
  const src = kitChunk.toString("utf8");
  const imports = [...src.matchAll(/import\s*\{([^}]*)\}\s*from\s*"\.\/([^"]+)"/g)];
  assert.ok(imports.length >= 6);
  for (const [, names, file] of imports) {
    const text = fs.readFileSync(path.join(FRONT, "assets", file), "utf8");
    const exp = [...text.matchAll(/export\s*\{([^}]*)\}/g)].map((m) => m[1]).join(",");
    const exported = new Set(exp.split(",").map((s) => s.trim().split(/\s+as\s+/).pop()));
    for (const n of names.split(",").map((s) => s.trim()).filter(Boolean)) {
      const alias = n.split(/\s+as\s+/)[0];
      assert.ok(exported.has(alias), `${file} does not export '${alias}'`);
    }
  }
  assert.match(src, /export \{ BookingDetailPage \}/);
});

test("1.4 the chunk carries every data-testid the tests rely on", () => {
  const src = kitChunk.toString("utf8");
  for (const id of ["booking-detail", "bd-number", "bd-type", "bd-space", "bd-date", "bd-time", "bd-amount", "bd-status", "booking-detail-missing", "booking-detail-back"]) {
    assert.ok(src.includes(`"${id}"`), id);
  }
  assert.ok(src.includes('"data-booking-id": b.bookingId'));
  assert.ok(src.includes('to: "/bookings"'));
});

test("1.5 sw.js precaches the chunk once; chunk, index and index.html at revision booking-detail-link-1", () => {
  assert.equal(count(sw, '{url:"assets/BookingDetailPage-BD1.js",'), 1);
  for (const u of ["assets/BookingDetailPage-BD1.js", "assets/index-DI5X4c9f.js", "index.html"]) {
    assert.ok(sw.includes(`{url:"${u}",revision:"booking-detail-link-1"}`), u);
  }
});

test("1.6 apply.mjs on a temp copy of the pre-kit state: applies once, reproduces the repo, is idempotent, works with CRLF", () => {
  for (const crlf of [false, true]) {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bd-apply-"));
    try {
      fs.mkdirSync(path.join(tmp, "assets"));
      let orig = index.replace(`,${LOADER}`, "").replace(ROUTE_NEW, ROUTE_OLD);
      assert.equal(orig.includes("RGbookingDetail"), false);
      if (crlf) orig = orig.replace(/\r?\n/g, "\r\n");
      fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), orig);
      const preSw = sw
        .replace('{url:"assets/BookingDetailPage-BD1.js",revision:"booking-detail-link-1"},', "")
        .replace(/\{url:"index\.html",revision:"booking-detail-link-1"\}/, '{url:"index.html",revision:"old-1"}')
        .replace(/\{url:"assets\/index-DI5X4c9f\.js",revision:"booking-detail-link-1"\}/, '{url:"assets/index-DI5X4c9f.js",revision:"old-2"}');
      assert.equal(preSw.includes("BookingDetailPage"), false);
      fs.writeFileSync(path.join(tmp, "sw.js"), preSw);
      const run = () => execFileSync(process.execPath, [APPLY, tmp], { encoding: "utf8" });
      const first = run();
      assert.match(first, /BookingDetailPage-BD1\.js copied/);
      assert.match(first, /lazy loader\n/);
      assert.match(first, /route \/bookings\/:id\n/);
      const once = fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8");
      assert.equal(once.replace(/\r\n/g, "\n"), index.replace(/\r\n/g, "\n"));
      assert.ok(fs.readFileSync(path.join(tmp, "assets", "BookingDetailPage-BD1.js")).equals(kitChunk));
      const swOnce = fs.readFileSync(path.join(tmp, "sw.js"), "utf8");
      assert.equal(swOnce, sw);
      const second = run();
      assert.match(second, /already there/);
      assert.match(second, /lazy loader \(already done\)/);
      assert.match(second, /route \/bookings\/:id \(already done\)/);
      assert.match(second, /sw\.js \(already done\)/);
      assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), once);
      assert.equal(fs.readFileSync(path.join(tmp, "sw.js"), "utf8"), swOnce);
      assert.equal(count(once, 'path:"/bookings/:id"'), 1);
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  }
});

test("1.7 apply.mjs stops on a missing anchor and writes nothing to that file", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "bd-apply-"));
  try {
    fs.mkdirSync(path.join(tmp, "assets"));
    fs.writeFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "const x=1;");
    fs.writeFileSync(path.join(tmp, "sw.js"), sw);
    assert.throws(() => execFileSync(process.execPath, [APPLY, tmp], { stdio: "pipe" }));
    assert.equal(fs.readFileSync(path.join(tmp, "assets", "index-DI5X4c9f.js"), "utf8"), "const x=1;");
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
