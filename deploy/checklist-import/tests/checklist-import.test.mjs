// checklist-import kit: unit tests for ChecklistImportCore-CI1.js.
//   node --test deploy/checklist-import/tests/checklist-import.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import zlib from "node:zlib";
import {
  parseFrequency, parseCsv, decodeText, readFile, readXlsx, extractRows, checkRows, applyImport,
  templateXlsx, templateCsv, taskKey, ImportError, MAX_BYTES
} from "../frontend/assets/ChecklistImportCore-CI1.js";

const options = {
  categories: ["Cleaning", "Electrical", "Plumbing"],
  housekeepers: [{ userId: 8, fullName: "Ravi Kumar" }, { userId: 9, fullName: "Meena S" }, { userId: 10, fullName: "Anu" }, { userId: 11, fullName: "Anu" }]
};
const existing = [
  { id: "tA", area: "Board Room", task: "Vacuum", frequency: "daily", category: "Cleaning", housekeeperId: 8 },
  { id: "tB", area: "Pantry", task: "Wipe counters", frequency: "daily", category: "Cleaning", housekeeperId: 9, extra: "kept" }
];
const enc = (s) => new TextEncoder().encode(s);

// A zip like Excel writes it: deflate-compressed entries.
function zipDeflate(files) {
  const parts = [], central = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const n = Buffer.from(name), raw = Buffer.from(text), data = zlib.deflateRawSync(raw);
    const crc = zlib.crc32 ? zlib.crc32(raw) : 0;
    const local = Buffer.alloc(30); local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4); local.writeUInt16LE(8, 8);
    local.writeUInt32LE(crc, 14); local.writeUInt32LE(data.length, 18); local.writeUInt32LE(raw.length, 22); local.writeUInt16LE(n.length, 26);
    const cen = Buffer.alloc(46); cen.writeUInt32LE(0x02014b50, 0); cen.writeUInt16LE(20, 4); cen.writeUInt16LE(20, 6); cen.writeUInt16LE(8, 10);
    cen.writeUInt32LE(crc, 16); cen.writeUInt32LE(data.length, 20); cen.writeUInt32LE(raw.length, 24); cen.writeUInt16LE(n.length, 28); cen.writeUInt32LE(offset, 42);
    parts.push(local, n, data); central.push(cen, n); offset += 30 + n.length + data.length;
  }
  const size = central.reduce((s, b) => s + b.length, 0);
  const end = Buffer.alloc(22); end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(Object.keys(files).length, 8); end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(size, 12); end.writeUInt32LE(offset, 16);
  return new Uint8Array(Buffer.concat([...parts, ...central, end]));
}

// The paper "Maintenance Sheet": title rows, S.No./Area/Cleaning Task/Frequency/1..31, section rows,
// Area merged over several rows, shared strings, x: namespace prefix, a blank Frequency under a section.
function paperSheet() {
  const strings = ["REGALIS WORKSPACE MAINTENANCE SHEET", "Month:", "S.No.", "Area", "Cleaning Task", "Frequency",
    "DAILY TASKS", "Reception", "Dust the front desk", "Daily", "Empty bins", "WEEKLY TASKS (ONCE A WEEK)", "Server Room",
    "Vacuum cleaning &amp; dusting", "Once a week", "Washrooms", "Deep clean tiles", "ALTERNATE-WEEK TASKS (ONCE EVERY TWO WEEKS)", "Windows", "Wash glass"];
  const sst = `<?xml version="1.0"?><x:sst xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main">${strings.map((s) => `<x:si><x:t>${s}</x:t></x:si>`).join("")}</x:sst>`;
  const s = (ref, i) => `<x:c r="${ref}" t="s"><x:v>${i}</x:v></x:c>`;
  const num = (ref, v) => `<x:c r="${ref}"><x:v>${v}</x:v></x:c>`;
  const rows = [
    `<x:row r="1">${s("A1", 0)}</x:row>`,
    `<x:row r="2">${s("A2", 1)}</x:row>`,
    `<x:row r="4">${s("A4", 2)}${s("B4", 3)}${s("C4", 4)}${s("D4", 5)}${num("E4", 1)}${num("F4", 2)}</x:row>`,
    `<x:row r="5">${s("A5", 6)}</x:row>`,
    `<x:row r="6">${num("A6", 1)}${s("B6", 7)}${s("C6", 8)}${s("D6", 9)}</x:row>`,
    `<x:row r="7">${num("A7", 2)}<x:c r="B7"/>${s("C7", 10)}</x:row>`,
    `<x:row r="8">${s("A8", 11)}</x:row>`,
    `<x:row r="9">${num("A9", 3)}${s("B9", 12)}${s("C9", 13)}${s("D9", 14)}</x:row>`,
    `<x:row r="10">${num("A10", 4)}${s("B10", 15)}${s("C10", 16)}</x:row>`,
    `<x:row r="11">${s("A11", 17)}</x:row>`,
    `<x:row r="12">${num("A12", 5)}${s("B12", 18)}${s("C12", 19)}</x:row>`
  ].join("");
  const sheet = `<?xml version="1.0"?><x:worksheet xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><x:sheetData>${rows}</x:sheetData><x:mergeCells count="1"><x:mergeCell ref="B6:B7"/></x:mergeCells></x:worksheet>`;
  return zipDeflate({
    "[Content_Types].xml": "<Types/>",
    "xl/workbook.xml": '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Maintenance Sheet" sheetId="1" r:id="rId7"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId7" Type="worksheet" Target="/xl/worksheets/sheet3.xml"/></Relationships>',
    "xl/sharedStrings.xml": sst,
    "xl/worksheets/sheet3.xml": sheet
  });
}

test("frequency words people write", () => {
  const cases = {
    Daily: "daily", "every day": "daily", "DAILY TASKS": "daily", "Alternate days": "alternate-days", "alternate-days": "alternate-days",
    "Every other day": "alternate-days", Weekly: "weekly", "Once a week": "weekly", "WEEKLY TASKS (ONCE A WEEK)": "weekly",
    "Alternate weeks": "alternate-weeks", Fortnightly: "alternate-weeks", "Bi-weekly": "alternate-weeks", "once every two weeks": "alternate-weeks",
    "ALTERNATE-WEEK TASKS (ONCE EVERY TWO WEEKS)": "alternate-weeks", Monthly: null, "": null, Sometimes: null
  };
  for (const [text, want] of Object.entries(cases)) assert.equal(parseFrequency(text), want, text);
});

test("CSV: quotes, embedded commas and new lines, BOM, semicolons, Windows-1252", () => {
  assert.deepEqual(parseCsv('﻿Area,Task\r\n"Board Room, 1","Say ""hi""\nthen go"\r\nX,Y'), [["Area", "Task"], ["Board Room, 1", 'Say "hi"\nthen go'], ["X", "Y"]]);
  assert.deepEqual(parseCsv("Area;Task;Frequency\nA;B;Daily\n"), [["Area", "Task", "Frequency"], ["A", "B", "Daily"]]);
  assert.equal(decodeText(new Uint8Array([0x43, 0x61, 0x66, 0xe9])), "Café");
});

test("CSV file -> rows -> checks", async () => {
  const csv = "Area,Cleaning Task,Frequency,Category,Housekeeper\n" +
    "Board Room,vacuum,Daily,cleaning,ravi kumar\n" +       // same as tA (case-insensitive): unchanged
    "Pantry,Wipe counters,Weekly,,Meena S\n" +              // tB: frequency changes
    "Lobby,Mop floor,Alternate days,,\n" +                  // new, defaults
    "Lobby,Mop floor,Daily,,\n" +                           // duplicate of the row above
    "Roof,Check tank,Monthly,Plumbing,Ravi Kumar\n" +        // bad frequency
    "Store,Count stock,Daily,Gardening,Nobody\n" +          // bad category + unknown person
    "Desk,Dust,Daily,,Anu\n" +                              // two housekeepers called Anu
    ",,,,\n";
  const found = extractRows(await readFile("tasks.csv", enc(csv)));
  assert.equal(found.headerLine, 1);
  assert.equal(found.rows.length, 7);
  const rows = checkRows(found.rows, { options, defaults: { category: "Cleaning", housekeeperId: "9" }, existing });
  assert.deepEqual(rows.map((r) => r.status), ["Unchanged", "Update", "New", "Duplicate", "Error", "Error", "Error"]);
  assert.deepEqual(rows[1].changed, ["frequency"]);
  assert.equal(rows[2].task, "Mop floor");
  assert.deepEqual(rows[2].item, { area: "Lobby", task: "Mop floor", frequency: "alternate-days", category: "Cleaning", housekeeperId: 9 });
  assert.match(rows[3].issues[0], /row 4/);
  assert.match(rows[4].issues.join(), /Monthly/);
  assert.equal(rows[5].issues.length, 2);
  assert.match(rows[6].issues[0], /Two active housekeepers/);
  const noDefaults = checkRows(found.rows, { options, defaults: {}, existing });
  assert.equal(noDefaults[2].status, "Error");
  assert.match(noDefaults[2].issues.join(), /default category.*\n?|default housekeeper/);
});

test("apply: merge keeps ids, order and extra fields; replace drops missing tasks", async () => {
  const found = extractRows(await readFile("t.csv", enc("Area,Task,Frequency\nPantry,Wipe counters,Weekly\nLobby,Mop,Daily\nBad,,\nX,Y,Never\n")));
  const rows = checkRows(found.rows, { options, defaults: { category: "Cleaning", housekeeperId: 8 }, existing });
  const merged = applyImport(existing, rows, "merge");
  assert.deepEqual(merged.map((t) => t.id).slice(0, 2), ["tA", "tB"]);
  assert.equal(merged[1].frequency, "weekly");
  assert.equal(merged[1].extra, "kept");
  assert.equal(merged.length, 3);
  assert.equal(merged[2].area, "Lobby");
  assert.match(merged[2].id, /^t[0-9a-z]+$/);
  const replaced = applyImport(existing, rows, "replace");
  assert.deepEqual(replaced.map((t) => t.area), ["Pantry", "Lobby"]);
  assert.equal(replaced[0].id, "tB");
  // a fresh list that gained a task since the preview: merge keeps it
  const fresh = [...existing, { id: "tC", area: "Gym", task: "Wipe", frequency: "daily", category: "Cleaning", housekeeperId: 8 }];
  assert.ok(applyImport(fresh, rows, "merge").some((t) => t.id === "tC"));
  const ids = applyImport([], checkRows(Array.from({ length: 50 }, (_, i) => ({ line: i + 2, area: "A", task: `T${i}`, frequency: "Daily", category: "", housekeeper: "" })),
    { options, defaults: { category: "Cleaning", housekeeperId: 8 }, existing: [] }), "merge").map((t) => t.id);
  assert.equal(new Set(ids).size, 50);
});

test("Excel template round trip (stored zip) gives back the current tasks", async () => {
  const bytes = templateXlsx(existing, options);
  const sheets = await readXlsx(bytes);
  assert.deepEqual(sheets.map((s) => s.name), ["Checklist tasks", "How to fill"]);
  const found = extractRows(sheets);
  assert.equal(found.sheet, "Checklist tasks");
  const rows = checkRows(found.rows, { options, defaults: {}, existing });
  assert.deepEqual(rows.map((r) => r.status), ["Unchanged", "Unchanged"]);
  const empty = extractRows(await readXlsx(templateXlsx([], options)));
  assert.equal(empty.rows.length, 2);
  const csvRows = extractRows(await readFile("t.csv", enc(templateCsv(existing, options)))).rows;
  assert.deepEqual(csvRows.map((r) => r.housekeeper), ["Ravi Kumar", "Meena S"]);
});

test("paper maintenance sheet layout (deflate, shared strings, x: prefix, merged Area, section rows)", async () => {
  const found = extractRows(await readFile("Maintenance.xlsx", paperSheet()));
  assert.equal(found.headerLine, 4);
  assert.deepEqual(found.rows.map((r) => [r.line, r.area, r.task]), [
    [6, "Reception", "Dust the front desk"], [7, "Reception", "Empty bins"], [9, "Server Room", "Vacuum cleaning & dusting"],
    [10, "Washrooms", "Deep clean tiles"], [12, "Windows", "Wash glass"]
  ]);
  const rows = checkRows(found.rows, { options, defaults: { category: "Cleaning", housekeeperId: 8 }, existing: [] });
  assert.deepEqual(rows.map((r) => r.item.frequency), ["daily", "daily", "weekly", "weekly", "alternate-weeks"]);
  assert.ok(rows.every((r) => r.status === "New"));
});

test("bad files are refused with a plain message", async () => {
  await assert.rejects(readFile("a.xls", enc("x")), (e) => e instanceof ImportError && /Save As/.test(e.message));
  await assert.rejects(readFile("a.pdf", enc("x")), (e) => e instanceof ImportError && /\.xlsx/.test(e.message));
  await assert.rejects(readFile("a.xlsx", enc("not a zip at all, just text")), (e) => e instanceof ImportError && /not a valid/.test(e.message));
  await assert.rejects(readFile("a.csv", new Uint8Array(MAX_BYTES + 1)), /5 MB/);
  assert.throws(() => extractRows([{ name: "S", grid: [["Name", "Value"], ["a", "b"]] }]), /No header row/);
});

test("taskKey ignores case and extra spaces", () => {
  assert.equal(taskKey(" Board  Room ", "VACUUM"), taskKey("board room", "vacuum"));
});
