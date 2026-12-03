// purchase-workflow kit (3 Dec 2026): static checks on the shipped front end.
//   node --test deploy/purchase-workflow/tests/purchase-workflow.test.mjs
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
const read = (f) => fs.readFileSync(path.join(FRONT, "assets", f), "utf8");
const count = (hay, needle) => hay.split(needle).length - 1;
const checkModule = (file) => execFileSync(process.execPath, ["--input-type=module", "--check"], { input: fs.readFileSync(file) });

test("1 the new chunk is in frontend/assets, byte-identical to the kit copy, and parses", () => {
  const p = path.join(FRONT, "assets", "PurchaseWorkflow-PW1.js");
  assert.ok(fs.readFileSync(p).equals(fs.readFileSync(path.join(KIT, "frontend", "assets", "PurchaseWorkflow-PW1.js"))));
  for (const f of ["PurchaseWorkflow-PW1.js", "index-DI5X4c9f.js", "AdminPurchaseOrderPages-C1FTHC0p.js", "BillingPayables-BF1.js", "AdminExpensesPage-EX3.js"]) {
    checkModule(path.join(FRONT, "assets", f));
  }
});

test("2 index: two lazy loaders and the routes, once each, inside their permission guards", () => {
  const index = read("index-DI5X4c9f.js");
  assert.equal(count(index, `PW_supplier=fe(()=>import("./PurchaseWorkflow-PW1.js"),"AdminSupplierDetailPage")`), 1);
  assert.equal(count(index, `PW_dashboard=fe(()=>import("./PurchaseWorkflow-PW1.js"),"AdminPurchaseDashboardPage")`), 1);
  assert.equal(count(index, `g.jsx(P,{path:"suppliers/:id",element:g.jsx(PW_supplier,{})})`), 1);
  assert.equal(count(index, `g.jsx(Ne,{permission:"BILL.VIEW"}),children:g.jsx(P,{path:"purchase-dashboard",element:g.jsx(PW_dashboard,{})})`), 1);
  assert.equal(count(index, `path:"suppliers",element:g.jsx(BF_suppliers,{})`), 1);
});

test("3 patched chunks import the new chunk once and keep their own markers", () => {
  const po = read("AdminPurchaseOrderPages-C1FTHC0p.js");
  const bf = read("BillingPayables-BF1.js");
  const ex = read("AdminExpensesPage-EX3.js");
  for (const t of [po, bf, ex]) assert.equal(count(t, `from "./PurchaseWorkflow-PW1.js";`), 1);
  assert.equal(count(po, "pwApi.updatePo(editId, payload)"), 1);
  assert.equal(count(po, "e.jsx(EmailPoButton, { order, onDone: () => load() })"), 1);
  assert.equal(count(bf, "idempotencyKey: paymentKey"), 1);
  assert.equal(count(bf, `api.postWithMessage("/vendor-payments"`), 0, "the dialog no longer posts to the old endpoint");
  assert.equal(count(bf, "pwApi.billPrefill("), 3);
  assert.equal(count(ex, "e.jsx(ExpenseExtras, {"), 1);
  assert.equal(count(po, `canCreateBill && [S.approved, S.sent, S.partial, S.received].includes(order.status)`), 1, "Create bill needs BILL.CREATE");
  assert.equal(count(bf, "const paymentKey = React.useMemo(() => newPaymentKey(), ["), 1, "a new key whenever the payment changes");
});

test("3b dashboard and expense report ignore stale answers; sidebar draws Purchase Management as a group", () => {
  const pw = read("PurchaseWorkflow-PW1.js");
  assert.equal(count(pw, "useLatestLoad(() => pwApi.dashboard("), 1);
  assert.equal(count(pw, "useLatestLoad(() => pwApi.expenseReport("), 1);
  assert.equal(count(pw, "if (mine === seq.current) setData(result);"), 1);
  const index = read("index-DI5X4c9f.js");
  assert.equal(count(index, `const RGgrouped=new Set(["/admin/reports","/admin/billing","/admin/billing/purchase-dashboard",`), 1);
  assert.equal(count(index, `t.route==="/admin/billing"&&RGpurchase.some(x=>RGmatch(r.pathname,x))`), 1);
});

test("4 sw.js: the new chunk is precached and every patched file carries this kit's revision", () => {
  const sw = fs.readFileSync(path.join(FRONT, "sw.js"), "utf8");
  for (const u of ["index.html", "assets/index-DI5X4c9f.js", "assets/AdminPurchaseOrderPages-C1FTHC0p.js", "assets/BillingPayables-BF1.js",
    "assets/AdminExpensesPage-EX3.js", "assets/PurchaseWorkflow-PW1.js"]) {
    assert.equal(count(sw, `{url:"${u}",revision:"purchase-workflow-1"}`), 1, u);
  }
});

test("5 apply.mjs is idempotent on a copy of the patched front end, and stops on a missing anchor", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pw-apply-"));
  fs.mkdirSync(path.join(tmp, "assets"));
  for (const f of ["index-DI5X4c9f.js", "AdminPurchaseOrderPages-C1FTHC0p.js", "BillingPayables-BF1.js", "AdminExpensesPage-EX3.js"]) {
    fs.copyFileSync(path.join(FRONT, "assets", f), path.join(tmp, "assets", f));
  }
  fs.copyFileSync(path.join(FRONT, "sw.js"), path.join(tmp, "sw.js"));
  const before = fs.readFileSync(path.join(tmp, "assets", "BillingPayables-BF1.js"));
  const out = execFileSync(process.execPath, [APPLY, tmp], { encoding: "utf8" });
  assert.ok(!/OK  - [^\n]*: (?!.*already)/.test(out.split("\n").filter((l) => l.includes(".js:")).join("\n")), out);
  assert.ok(fs.readFileSync(path.join(tmp, "assets", "BillingPayables-BF1.js")).equals(before));
  fs.writeFileSync(path.join(tmp, "assets", "AdminExpensesPage-EX3.js"), "// anchors gone\n");
  assert.throws(() => execFileSync(process.execPath, [APPLY, tmp], { stdio: "pipe" }));
  fs.rmSync(tmp, { recursive: true, force: true });
});
