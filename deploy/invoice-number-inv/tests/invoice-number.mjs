// invoice-number-inv: API test against a COPY of production (never production itself).
//   node invoice-number.mjs            (API at http://127.0.0.1:5099/api, DB RegalisWorkSpace_PRODTEST_INV)
// Raises invoices through the real Quotation -> approval -> Invoice path and checks the numbers.
import { execFileSync } from "node:child_process";
const B = process.env.API ?? "http://127.0.0.1:5099/api";
const DB = process.env.DB ?? "RegalisWorkSpace_PRODTEST_INV";
if (/_PROD$/i.test(DB)) throw new Error("refusing to run against production");
const PW = process.env.PW; if (!PW) { console.error("Set PW (and ADMIN_EMAIL) in the environment."); process.exit(2); }
const ADMIN_EMAIL = process.env.ADMIN_EMAIL ?? "admin@example.test";
const SQLCMD = "C:\\Program Files\\Microsoft SQL Server\\Client SDK\\ODBC\\180\\Tools\\Binn\\sqlcmd.exe";
const sql = q => execFileSync(SQLCMD, ["-S", "localhost\\SQLEXPRESS", "-d", DB, "-E", "-C", "-I", "-b", "-W", "-h-1", "-Q", "SET NOCOUNT ON; " + q]).toString().trim();
let pass = 0, fail = 0;
const ok = (n, c, i = "") => { c ? pass++ : fail++; console.log(`${c ? "PASS" : "FAIL"} ${n}${c ? "" : "  -> " + String(i).slice(0, 400)}`); };
async function call(method, path, token, body) {
  const r = await fetch(B + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) }, body: body ? JSON.stringify(body) : undefined });
  let j = null; try { j = await r.json(); } catch {}
  return { s: r.status, j, d: j?.data };
}
const ist = d => new Date(Date.now() + 5.5 * 3600e3 + d * 86400e3).toISOString().slice(0, 10);
const a = await call("POST", "/auth/login", null, { email: ADMIN_EMAIL, password: PW, portal: "admin" });
ok("admin login", a.s === 200, JSON.stringify(a.j)); const A = a.d?.accessToken;
const CID = Number(sql("SELECT TOP 1 CustomerId FROM TRN_Invoice WHERE CustomerId IS NOT NULL ORDER BY InvoiceId DESC"));
const LOC = Number(sql("SELECT TOP 1 LocationId FROM MST_Location WHERE IsDeleted=0 ORDER BY LocationId"));
let n = 0;
async function raiseInvoice() {
  n++;
  const qc = await call("POST", "/quotations", A, { customerId: CID, locationId: LOC, quotationDate: ist(0), validUntil: ist(15), subject: "INV number test " + n,
    placeOfSupplyStateCode: "29", referenceNumber: null, customerName: null, billingAddress: null, discountType: null, discountValue: null, termsAndConditions: null,
    advanceInvoiceEnabled: null, advanceType: null, advanceValue: null,
    lines: [{ lineType: 2, serviceType: 5, description: "INV number test " + n, quantity: 1, unitPrice: 100, discountAmount: 0, taxPercent: 18, isNonTaxable: false }] });
  const qid = qc.d?.quotationId; if (!qid) return { err: JSON.stringify(qc.j) };
  sql(`UPDATE TRN_Quotation SET Status=2, SentUtc=SYSUTCDATETIME() WHERE QuotationId=${qid}`); // sent, without emailing anyone
  const dec = await call("POST", `/quotations/${qid}/record-decision`, A, { approved: true, mode: 2, confirmedBy: "INV test", note: "test", reasonCode: null });
  const iid = dec.d?.invoiceId; if (!iid) return { err: JSON.stringify(dec.j) };
  return { iid, num: sql(`SELECT InvoiceNumber FROM TRN_Invoice WHERE InvoiceId=${iid}`) };
}
ok("sequence row is INV- with no year", sql("SELECT CONCAT(Prefix,'|',ISNULL(FinancialYear,'-')) FROM MST_NumberSequence WHERE SequenceKey='Invoice'") === "INV-|-");
const r1 = await raiseInvoice(); ok("next invoice is INV-000005", r1.num === "INV-000005", r1.num ?? r1.err);
const r2 = await raiseInvoice(); ok("then INV-000006", r2.num === "INV-000006", r2.num ?? r2.err);
// A deleted invoice's number is not reused
sql(`UPDATE TRN_Invoice SET IsDeleted=1 WHERE InvoiceId=${r2.iid}`);
const r3 = await raiseInvoice(); ok("after deleting INV-000006 the next is INV-000007 (no reuse)", r3.num === "INV-000007", r3.num ?? r3.err);
// A number put on an invoice by hand, higher than the counter, is continued from
sql(`UPDATE TRN_Invoice SET InvoiceNumber='INV-000020' WHERE InvoiceId=${r3.iid}`);
const r4 = await raiseInvoice(); ok("after a hand-set INV-000020 the next is INV-000021", r4.num === "INV-000021", r4.num ?? r4.err);
// Concurrency: five at once, all different and consecutive
const many = await Promise.all([1, 2, 3, 4, 5].map(() => raiseInvoice()));
const nums = many.map(x => x.num).filter(Boolean).sort();
ok("5 parallel invoices: all created", nums.length === 5, JSON.stringify(many));
ok("5 parallel invoices: no duplicates, INV-000022..26", JSON.stringify(nums) === JSON.stringify(["INV-000022", "INV-000023", "INV-000024", "INV-000025", "INV-000026"]), JSON.stringify(nums));
// Existing invoices untouched
ok("existing invoices keep their numbers", sql("SELECT STRING_AGG(InvoiceNumber, ',') WITHIN GROUP (ORDER BY InvoiceId) FROM TRN_Invoice WHERE InvoiceId <= 53")
  === "INV-000003,INV-000001,REG/INV/2026-27/00051,INV-000004", sql("SELECT STRING_AGG(InvoiceNumber, ',') FROM TRN_Invoice WHERE InvoiceId <= 53"));
// The Invoices screen lists and finds the new number; the PDF prints
const list = await call("GET", "/invoices?page=1&pageSize=10&search=INV-000005", A);
ok("Invoices screen search finds INV-000005", list.s === 200 && JSON.stringify(list.d).includes("INV-000005"), JSON.stringify(list.j).slice(0, 300));
const pdf = await fetch(B + `/invoices/${r1.iid}/pdf`, { headers: { Authorization: "Bearer " + A } });
ok("invoice PDF renders", pdf.status === 200 && (pdf.headers.get("content-type") ?? "").includes("pdf"), pdf.status);
// Other sequences unchanged in shape
ok("quotation numbers still REG/QTN/2026-27/nnnnn", /^REG\/QTN\/2026-27\/\d{5}$/.test(sql("SELECT TOP 1 QuotationNumber FROM TRN_Quotation ORDER BY QuotationId DESC")));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
