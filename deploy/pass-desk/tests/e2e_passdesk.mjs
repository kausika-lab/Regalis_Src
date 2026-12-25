/* End-to-end through the shim on :8082 — buy a day pass with a desk and watch the
   desk become unbookable, then cancel and watch it come back. Cleans up after itself. */
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";

const Q = process.env.RG_SQL_HELPER ?? "local-dev/q.ps1"; // PowerShell + System.Data.SqlClient; sqlcmd cannot reach SQLEXPRESS
const WEB = (process.env.RG_WEB ?? "http://127.0.0.1:8080") + "/api"; // the website with REGALIS_PASS_DESK_SHIM=1
const DATE = "2026-12-22";
const DESK = 12; // DDK-D-12

const sql = (s) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Q, "-Sql", s], { encoding: "utf8", maxBuffer: 1 << 24 }).trim();
const hash = (pwd) => {
  const salt = crypto.randomBytes(16);
  return `v1.210000.${salt.toString("base64")}.${crypto.pbkdf2Sync(pwd, salt, 210000, 32, "sha256").toString("base64")}`;
};
const api = async (method, path, { token, body } = {}) => {
  const r = await fetch(WEB + path, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await r.text();
  try { return { status: r.status, json: text ? JSON.parse(text) : null }; }
  catch { return { status: r.status, json: { _raw: text.slice(0, 200) } }; }
};

let pass = 0, fail = 0;
const check = (name, ok, detail = "") => {
  (ok ? pass++ : fail++);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail && !ok ? "  :: " + detail : ""}`);
};

const mkUser = (type, role) => {
  const run = crypto.randomBytes(4).toString("hex");
  const email = `qa-pd-${run}@example.test`;
  const password = crypto.randomBytes(12).toString("base64url").replace(/[-_]/g, "a") + "Qa7#";
  const mobile = "9" + String(Math.floor(Math.random() * 1e9)).padStart(9, "0");
  const uid = sql(
    "SET NOCOUNT ON; INSERT INTO MST_User (UserType, FullName, Email, MobileNumber, PasswordHash, IsEmailVerified," +
    " IsMobileVerified, Status, FailedLoginCount, MustChangePassword, CreatedDate, IsActive, IsDeleted, PayLaterAllowed," +
    ` DefaultLocationId) OUTPUT inserted.UserId VALUES (${type}, N'QA pd ${run}', N'${email}', N'${mobile}',` +
    ` N'${hash(password)}', 1, 1, 1, 0, 0, SYSUTCDATETIME(), 1, 0, 0, 2)`
  ).split(/\s+/).filter(Boolean).pop();
  sql(`INSERT INTO MAP_UserRole (UserId, RoleId, AssignedDateUtc) SELECT ${uid}, RoleId, SYSUTCDATETIME() FROM MST_Role WHERE RoleCode = '${role}'`);
  return { uid: Number(uid), email, password, mobile };
};
const drop = (uid) => sql(`DELETE FROM MAP_UserRole WHERE UserId = ${uid}; UPDATE MST_User SET IsDeleted = 1, IsActive = 0 WHERE UserId = ${uid}`);

const cust = mkUser(1, "CUSTOMER");
const admin = mkUser(2, "ADMIN");
let passId = null, hotPassId = null;

try {
  let r = await api("POST", "/auth/login", { body: { email: cust.email, password: cust.password, portal: "customer" } });
  const token = r.json?.data?.accessToken;
  await api("POST", "/profile/onboarding", { token, body: { fullName: "QA pd", mobileNumber: cust.mobile, companyName: "QA Co", addressLine1: "217, 8th Cross Rd", addressLine2: "BHEL", city: "Bengaluru", state: "Karnataka", country: "India", postalCode: "560098", dateOfBirth: "2001-07-21", gender: 2, gstin: "" } });

  r = await api("POST", "/auth/login", { body: { email: admin.email, password: admin.password, portal: "admin" } });
  const adminToken = r.json?.data?.accessToken;

  /* 1 — the endpoint the built API does not have */
  r = await api("GET", `/passes/desk-options?locationId=2&passPlanId=1&date=${DATE}`, { token });
  const before = r.json?.data ?? [];
  check("desk-options answers 200", r.status === 200, JSON.stringify(r.json).slice(0, 160));
  const walkIn = before.filter((d) => d.unavailableReason === "WalkIn");
  const holdable = before.filter((d) => d.unavailableReason !== "WalkIn");
  check("it lists all nine desks, walk-in ones included", before.length === 9, "got " + before.length);
  check("the five hot desks are walk-in only", walkIn.length === 5 && walkIn.every((d) => d.isAvailable === false), JSON.stringify(walkIn.map((d) => d.workspaceCode + ":" + d.isAvailable)));
  check("the four dedicated desks start free", holdable.length === 4 && holdable.every((d) => d.isAvailable), JSON.stringify(holdable.filter((d) => !d.isAvailable)));
  check("DDK-D-12 is on the list", before.some((d) => d.workspaceId === DESK && d.workspaceCode === "DDK-D-12"));

  /* 2 — buy a Single Day pass holding DDK-D-12 */
  const order = await api("POST", "/passes/order", { token, body: { passPlanId: 1, offerIds: null, couponCode: null } });
  const gatewayOrderId = order.json?.data?.gatewayOrderId;
  const done = await api("POST", "/payments/sandbox-complete", { token, body: { gatewayOrderId } });
  const pay = done.json?.data ?? {};
  const bought = await api("POST", "/passes/purchase", {
    token,
    body: { passPlanId: 1, validFrom: DATE, workspaceId: DESK, paymentMethod: "gateway", gatewayOrderId, gatewayPaymentId: pay.gatewayPaymentId, gatewaySignature: pay.gatewaySignature },
  });
  passId = bought.json?.data?.pass?.customerPassId ?? null;
  check("purchase succeeded", bought.status === 200 && passId !== null, JSON.stringify(bought.json).slice(0, 220));

  /* 3 — the holding booking */
  const held = sql(
    "SET NOCOUNT ON; SELECT b.BookingNumber, b.WorkspaceId, b.BookingSource, b.Status, b.TotalAmount," +
    ` CONVERT(varchar(19), b.StartUtc, 126) AS StartUtc, CONVERT(varchar(19), b.EndUtc, 126) AS EndUtc` +
    ` FROM TRN_Booking b WHERE b.CustomerPassId = ${passId}`);
  console.log("\nholding booking:\n" + held + "\n");
  check("a booking was written for the pass", /REG-\d+/.test(held), held.slice(0, 160));
  check("it is BookingSource 3 (Pass)", /\s3\s/.test(held), held.slice(0, 160));
  check("it holds DDK-D-12", held.includes(" " + DESK + " "), held.slice(0, 160));
  check("it carries no money", /0\.00/.test(held), held.slice(0, 160));
  check("its window is the IST day", held.includes("2026-12-21T18:30") && held.includes("2026-12-22T18:30"), held.slice(0, 200));

  /* 4 — the desk is now taken, for passes AND for ordinary bookings */
  r = await api("GET", `/passes/desk-options?locationId=2&passPlanId=1&date=${DATE}`, { token });
  const after = r.json?.data ?? [];
  const d12 = after.find((d) => d.workspaceId === DESK);
  check("the picker now shows DDK-D-12 as taken", d12 && d12.isAvailable === false && d12.unavailableReason === "Booked", JSON.stringify(d12));
  check("the other three dedicated desks are still free", after.filter((d) => d.isAvailable).length === 3, String(after.filter((d) => d.isAvailable).length));

  r = await api("GET", `/availability/workspaces?locationId=2&workspaceTypeId=1&startUtc=${encodeURIComponent("2026-12-22T04:30:00Z")}&durationMinutes=60&includeBusy=true`, { token });
  const hourly = r.json?.data ?? [];
  const h12 = hourly.find((w) => w.workspaceCode === "DDK-D-12");
  check("Book Workspace sees it as booked too", h12 && h12.isAvailable === false, JSON.stringify(h12));
  check("and the rest stay bookable", hourly.filter((w) => w.isAvailable).length === 8, String(hourly.filter((w) => w.isAvailable).length));

  /* 5 — a second buyer cannot take the same desk */
  const second = await api("GET", `/passes/desk-options?locationId=2&passPlanId=1&date=${DATE}`, { token: adminToken });
  check("a second buyer is offered it greyed, not hidden", (second.json?.data ?? []).length === 9);

  /* 6 — cancelling gives the desk back */
  const cancelled = await api("POST", `/passes/${passId}/cancel`, { token: adminToken });
  check("pass cancelled", cancelled.status === 200, JSON.stringify(cancelled.json).slice(0, 200));
  const afterCancel = sql(`SET NOCOUNT ON; SELECT Status FROM TRN_Booking WHERE CustomerPassId = ${passId}`);
  check("the holding booking is cancelled (5)", /\b5\b/.test(afterCancel), afterCancel);

  r = await api("GET", `/passes/desk-options?locationId=2&passPlanId=1&date=${DATE}`, { token });
  const back = (r.json?.data ?? []).filter((d) => d.unavailableReason !== "WalkIn");
  check("the desk is free again", back.length === 4 && back.every((d) => d.isAvailable), JSON.stringify(back.filter((d) => !d.isAvailable)));

  /* 7 — a hot desk is walk-in seating, so a pass can never hold one. The kit's C#
     refuses the purchase outright (WORKSPACE_WALK_IN_ONLY); the shim cannot, because it
     only runs after the API has committed - so it refuses the hold and shouts. Either
     way the invariant is the same: no booking. */
  const hot = walkIn[0] ?? {};
  const hotOrder = await api("POST", "/passes/order", { token, body: { passPlanId: 1, offerIds: null, couponCode: null } });
  const hotGateway = hotOrder.json?.data?.gatewayOrderId;
  const hotPay = (await api("POST", "/payments/sandbox-complete", { token, body: { gatewayOrderId: hotGateway } })).json?.data ?? {};
  const hotBuy = await api("POST", "/passes/purchase", {
    token,
    body: { passPlanId: 1, validFrom: DATE, workspaceId: hot.workspaceId, paymentMethod: "gateway", gatewayOrderId: hotGateway, gatewayPaymentId: hotPay.gatewayPaymentId, gatewaySignature: hotPay.gatewaySignature },
  });
  hotPassId = hotBuy.json?.data?.pass?.customerPassId ?? null;
  const hotHeld = hotPassId === null ? "0" : sql(`SET NOCOUNT ON; SELECT COUNT(*) AS N FROM TRN_Booking WHERE CustomerPassId = ${hotPassId} AND IsDeleted = 0`);
  const hotErr = JSON.stringify(hotBuy.json ?? {});
  check(
    "a hot desk is never held by a pass",
    hotBuy.status === 200 ? /(^|\s)0(\s|$)/.test(hotHeld) : /WALK_IN|walk-in|hot desk/i.test(hotErr),
    `status ${hotBuy.status}, bookings ${hotHeld.replace(/\s+/g, " ")}, ${hotErr.slice(0, 160)}`,
  );

} finally {
  /* Every row this test made, gone - unconditionally. This used to run only when a pass
     id had been captured, so a run that died after the purchase committed but before the
     id was read left its booking behind. One such row (REG-000033) blocked every booking
     on Dev from 17 to 25 Dec. */
  {
    sql(
      `DELETE FROM TRN_Booking WHERE CustomerId = ${cust.uid};` +
      ` DELETE FROM TRN_WalletTransaction WHERE CustomerId = ${cust.uid};` +
      ` DELETE FROM TRN_Payment WHERE CustomerId = ${cust.uid};` +
      ` DELETE FROM TRN_InvoiceLine WHERE InvoiceId IN (SELECT InvoiceId FROM TRN_Invoice WHERE CustomerId = ${cust.uid});` +
      ` DELETE FROM TRN_Invoice WHERE CustomerId = ${cust.uid};` +
      ` DELETE FROM TRN_CustomerPass WHERE CustomerId = ${cust.uid};` +
      ` DELETE FROM MST_Wallet WHERE CustomerId = ${cust.uid};`
    );
  }
  drop(cust.uid);
  drop(admin.uid);
  console.log(`\n${pass} passed, ${fail} failed`);
  console.log("left behind: " + sql(
    `SET NOCOUNT ON; SELECT (SELECT COUNT(*) FROM TRN_Booking WHERE CustomerId = ${cust.uid}) AS Bookings,` +
    ` (SELECT COUNT(*) FROM TRN_CustomerPass WHERE CustomerId = ${cust.uid}) AS Passes,` +
    ` (SELECT COUNT(*) FROM MST_User WHERE UserId IN (${cust.uid}, ${admin.uid}) AND IsDeleted = 0) AS LiveUsers`).replace(/\s+/g, " "));
  process.exit(fail ? 1 : 0);
}
