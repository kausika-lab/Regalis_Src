/* expiring-bookings kit: the Expiring Bookings card's helpers, lifted out of the published dashboard chunk
 * (the chunk imports the whole SPA), so the test runs the shipped code.
 *   node --test deploy/expiring-bookings/tests/expiring-bookings.test.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const chunk = readFileSync(new URL("../../../frontend/assets/AdminDashboardPage-DgTMoJ1J.js", import.meta.url), "utf8");
const lift = (start) => {
  const at = chunk.indexOf(start);
  assert.ok(at >= 0, `${start} not found in the dashboard chunk`);
  let depth = 0;
  for (let k = chunk.indexOf("{", at); k < chunk.length; k++) {
    if (chunk[k] === "{") depth++;
    else if (chunk[k] === "}" && --depth === 0) return chunk.slice(at, k + 1);
  }
  throw new Error(`${start} is not balanced`);
};
const line = (start) => chunk.slice(chunk.indexOf(start), chunk.indexOf(";", chunk.indexOf(start)) + 1);
const { expiryBadge, expiryLink, expiryDay, ROWS, DAYS } = new Function(
  `${line("const EXPIRING_ROWS=")}${line("const EXPDAY=")}${lift("function expiryDay(")}${lift("function expiryBadge(")}${lift("function expiryLink(")}` +
    "return{expiryBadge,expiryLink,expiryDay,ROWS:EXPIRING_ROWS,DAYS:EXPIRING_DAYS};"
)();

test("badge text and tone follow the server's level", () => {
  assert.deepEqual(expiryBadge(0, "danger"), { label: "Ends today", tone: "danger" });
  assert.deepEqual(expiryBadge(1, "danger"), { label: "1 day left", tone: "danger" });
  assert.deepEqual(expiryBadge(2, "danger"), { label: "2 days left", tone: "danger" });
  assert.deepEqual(expiryBadge(7, "warning"), { label: "7 days left", tone: "warning" });
  assert.deepEqual(expiryBadge(30, "neutral"), { label: "30 days left", tone: "neutral" });
  assert.equal(expiryBadge(5, "something-new").tone, "neutral");
});

test("a booking row opens the booking; a Virtual Office pass opens the memberships page", () => {
  assert.equal(expiryLink({ kind: "Booking", id: 20170 }), "/admin/bookings?booking=20170");
  assert.equal(expiryLink({ kind: "Pass", id: 20159 }), "/admin/passes/monthly");
});

test("dates are the IST calendar days the server sends, not shifted by the browser's zone", () => {
  assert.equal(expiryDay("2026-12-31"), "31 Dec 2026");
  assert.equal(expiryDay("2027-01-01"), "01 Jan 2027");
  assert.equal(expiryDay(null), "");
});

test("the card shows 6 rows and keeps the server's window", () => {
  assert.equal(ROWS, 6);
  assert.equal(DAYS, null);
});

test("the Workspace Availability card is gone and Today's Bookings is still there", () => {
  assert.ok(!chunk.includes('title:"Workspace Availability"'));
  assert.ok(chunk.includes('title:"Expiring Bookings"'));
  assert.ok(chunk.includes(`title:"Today's Bookings"`));
});
