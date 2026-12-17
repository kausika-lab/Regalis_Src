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

// ---- availability details (click a tile) ----

test("mins reads HH:mm, 24:00 is the end of the day, junk is null", () => {
  assert.equal(m.mins("08:00"), 480);
  assert.equal(m.mins("21:30"), 1290);
  assert.equal(m.mins("24:00"), 1440);
  for (const bad of ["", null, "8:00", "25:00", "10:75", "x"]) assert.equal(m.mins(bad), null, String(bad));
});

test("summaryText: the panel header", () => {
  assert.equal(m.summaryText("desk", { total: 9, available: 1, partly: 0, booked: 8, notAvailable: 0, closed: 0 }), "9 desks: 1 available, 0 partly, 8 booked");
  assert.equal(m.summaryText("meetingRoom", { total: 1, available: 0, partly: 1, booked: 0, notAvailable: 0, closed: 0 }), "1 meeting room: 0 available, 1 partly, 0 booked");
  assert.equal(m.summaryText("cabin", { total: 3, available: 1, partly: 0, booked: 1, notAvailable: 1, closed: 0 }), "3 cabins: 1 available, 0 partly, 1 booked, 1 not available");
});

test("statusOf: green when there is free time, red when none", () => {
  assert.deepEqual(m.statusOf("available"), { label: "Available", tone: "success" });
  assert.deepEqual(m.statusOf("partly"), { label: "Partly available", tone: "success" });
  assert.deepEqual(m.statusOf("booked"), { label: "Booked", tone: "danger" });
  assert.deepEqual(m.statusOf("notBookable"), { label: "Not available", tone: "danger" });
  assert.equal(m.statusOf("closed").tone, "neutral");
});

test("freeText lists the free ranges", () => {
  const r = { status: "partly", freeRanges: [{ from: "08:00", to: "10:00" }, { from: "14:00", to: "21:00" }], busy: [] };
  assert.equal(m.freeText(r, false), "Free 08:00-10:00, 14:00-21:00");
  assert.equal(m.freeText({ status: "available", freeRanges: [{ from: "08:00", to: "21:00" }] }, false), "Free all day");
  assert.equal(m.freeText({ status: "available", freeRanges: [{ from: "10:00", to: "12:00" }] }, true), "Free 10:00-12:00");
  assert.equal(m.freeText({ status: "booked", freeRanges: [] }, false), "No free time in opening hours");
});

test("timelineOf places free and busy parts on the opening hours", () => {
  const r = { opens: "08:00", closes: "20:00", freeRanges: [{ from: "08:00", to: "09:50" }, { from: "11:10", to: "20:00" }],
    busy: [{ kind: "booking", from: "10:00", to: "11:00", who: "A" }] };
  const p = m.timelineOf(r);
  assert.equal(p.length, 3);
  const busy = p.find((x) => x.cls === "b booking");
  assert.ok(Math.abs(busy.left - (120 * 100) / 720) < 1e-9 && Math.abs(busy.width - (60 * 100) / 720) < 1e-9);
  const f0 = p.find((x) => x.cls === "f");
  assert.equal(f0.left, 0);
  // a From / To window shades the hours outside it
  const q = m.timelineOf(r, "10:00", "14:00");
  assert.equal(q.filter((x) => x.cls === "o").length, 2);
});

test("spanDays shows the term of a booking longer than the day", () => {
  assert.equal(m.spanDays({ startUtc: "2026-11-30T18:30:00Z", endUtc: "2026-12-31T18:30:00Z" }), "01 Dec 2026 - 31 Dec 2026");
  assert.equal(m.spanDays({ startUtc: "2026-12-17T04:30:00Z", endUtc: "2026-12-17T06:30:00Z" }), null);
});

test("differenceText explains only when the tile and the list disagree", () => {
  const a = { summary: { booked: 3, partly: 0, notAvailable: 0 }, passesWithoutResource: 0, terms: [] };
  assert.equal(m.differenceText("desk", 3, a), null);
  assert.match(m.differenceText("desk", 4, { ...a, passesWithoutResource: 1 }), /passes do not hold/);
  assert.equal(m.differenceText("virtualOffice", 2, { ...a, terms: [{}, {}] }), null);
  assert.ok(m.differenceText("virtualOffice", 1, { ...a, terms: [{}, {}] }));
});

test("sharedNoteOf: a note on several rows is shown once", () => {
  const hot = "Hot desks are not sold by the month.";
  assert.equal(m.sharedNoteOf([{ note: hot, status: "available" }, { note: hot, status: "booked" }, { note: null, status: "available" }]), hot);
  assert.equal(m.sharedNoteOf([{ note: hot, status: "available" }]), null);
  assert.equal(m.sharedNoteOf([{ note: "Not bookable.", status: "notBookable" }, { note: "Not bookable.", status: "notBookable" }]), null);
});
