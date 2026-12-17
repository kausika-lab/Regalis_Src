// daily-booking-report kit: unit tests of the page's pure helpers (IST today, day arithmetic, date check, tiles).
//   node --test deploy/daily-booking-report/tests/daily-booking-report.test.mjs
// The chunk imports the app bundle, which needs a browser, so its import line is swapped for stubs here.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(here, "..", "frontend", "assets", "DailyBookingReport-DB1.js"), "utf8");
const IMPORT = /^import \{[^}]*\} from "\.\/index-DI5X4c9f\.js";$/m;
assert.ok(IMPORT.test(src), "the chunk's import line changed; update this test");
const stubbed = src.replace(IMPORT, "const React={createElement(){},useEffect(){},useState(){}},unwrap=null,http=null,useUiStore=null,Button=null;");
const m = await import("data:text/javascript;base64," + Buffer.from(stubbed).toString("base64"));

test("istToday is the IST calendar day", () => {
  assert.equal(m.istToday(new Date("2026-12-16T18:29:59Z")), "2026-12-16");
  assert.equal(m.istToday(new Date("2026-12-16T18:30:00Z")), "2026-12-17");
});

test("addDays crosses months and years", () => {
  assert.equal(m.addDays("2026-12-31", 1), "2027-01-01");
  assert.equal(m.addDays("2027-03-01", -1), "2027-02-28");
  assert.equal(m.addDays("2028-03-01", -1), "2028-02-29");
});

test("isIsoDay accepts real days 2000-2100 only", () => {
  for (const ok of ["2026-12-17", "2000-01-01", "2100-12-31", "2028-02-29"]) assert.equal(m.isIsoDay(ok), true, ok);
  for (const bad of ["", null, "17-12-2026", "2026-02-30", "2027-02-29", "1999-12-31", "2101-01-01", "2026-1-1"]) assert.equal(m.isIsoDay(bad), false, String(bad));
});

test("tiles: four in a fixed order with fixed colours; Other only when > 0; totals and splits add up", () => {
  const d = { total: 28, desk: 22, deskBookings: 4, deskPasses: 18, cabin: 1, cabinBookings: 1, cabinPasses: 0, meetingRoom: 1,
    virtualOffice: 4, virtualOfficeBookings: 0, virtualOfficePasses: 4, other: 0, otherBookings: 0, otherPasses: 0 };
  const t = m.tilesOf(d);
  assert.deepEqual(t.map((x) => x.label), ["Desk Bookings", "Cabin Bookings", "Meeting Room Bookings", "Virtual Bookings"]);
  assert.deepEqual(t.map((x) => x.colour), ["var(--viz-1)", "var(--viz-2)", "var(--viz-3)", "var(--viz-4)"]);
  assert.equal(t.reduce((s, x) => s + x.value, 0), d.total);
  assert.deepEqual(t.map((x) => x.sub), ["4 bookings \u00b7 18 passes", "1 booking \u00b7 0 memberships", "1 booking", "0 bookings \u00b7 4 Virtual Office terms"]);
  const t2 = m.tilesOf({ ...d, total: 30, other: 2, otherBookings: 1, otherPasses: 1 });
  assert.equal(t2.length, 5);
  assert.equal(t2[4].label, "Other Bookings");
  assert.match(t2[4].sub, /^1 booking \u00b7 1 pass/);
  assert.equal(t2.reduce((s, x) => s + x.value, 0), 30);
});

test("longDay names the weekday", () => {
  assert.equal(m.longDay("2026-12-17"), "Thursday, 17 Dec 2026");
});
