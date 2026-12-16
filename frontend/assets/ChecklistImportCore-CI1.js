/* Monthly checklist import, the part with no React (checklist-import kit, 16 Dec 2026).
   Used by ChecklistImport-CI1.js; also loaded by the kit's Node tests, so it imports nothing.

   The checklist task list is one JSON setting written by the browser (see the Monthly sheet
   in AdminMaintenancePage-MT5.js), so the file is read here, in the browser, too:
     .xlsx  a zip: read with DecompressionStream("deflate-raw"), XML read with regexes
     .csv   comma, semicolon or tab separated, UTF-8 (a Windows-1252 file is retried)
   The header row is found by its titles (Area + Task), anywhere in the first 30 rows, so
   both the template and the paper "Maintenance Sheet" layout (S.No., Area, Cleaning Task,
   Frequency, 1..31) can be read. On the paper layout a section row such as "Weekly tasks"
   gives the frequency to the rows under it, and a blank or merged Area repeats the one above. */

export const MAX_BYTES = 5 * 1024 * 1024;
export const MAX_ROWS = 500;
export const AREA_MAX = 100;
export const TASK_MAX = 150;

export const FREQUENCIES = [
  { value: "daily", label: "Daily" },
  { value: "alternate-days", label: "Alternate days" },
  { value: "weekly", label: "Weekly" },
  { value: "alternate-weeks", label: "Alternate weeks" }
];

export class ImportError extends Error {}

const clean = (v) => String(v ?? "").replace(/ /g, " ").replace(/\s+/g, " ").trim();
const words = (v) => clean(v).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
export const taskKey = (area, task) => `${clean(area).toLowerCase()}|${clean(task).toLowerCase()}`;

/** A frequency as written by people ("Once a week", "Fortnightly", "Alternate-week tasks") -> key, or null. */
export function parseFrequency(text) {
  const w = words(text);
  if (!w) return null;
  const exact = FREQUENCIES.find((f) => w === f.value.replace("-", " ") || w === words(f.label));
  if (exact) return exact.value;
  const twice = /\b(alternate|alt|other|two|2|bi|fortnight|fortnightly)\b/.test(w) || /\bbi ?weekly\b/.test(w);
  if (/\bfortnight(ly)?\b/.test(w)) return "alternate-weeks";
  if (/\bweek(s|ly)?\b/.test(w)) return twice ? "alternate-weeks" : "weekly";
  if (/\b(day|days|daily)\b/.test(w)) return twice ? "alternate-days" : "daily";
  return null;
}

/* ------------------------------------------------------------------ CSV */

export function parseCsv(text) {
  text = text.replace(/^﻿/, "");
  const first = text.split(/\r?\n/, 1)[0] || "";
  const count = (ch) => first.split(ch).length - 1;
  const sep = [",", ";", "\t"].sort((a, b) => count(b) - count(a))[0];
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false;
      } else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === sep) { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += ch;
  }
  if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

export function decodeText(bytes) {
  const utf8 = new TextDecoder("utf-8").decode(bytes);
  return utf8.includes("�") ? new TextDecoder("windows-1252").decode(bytes) : utf8;
}

/* ----------------------------------------------------------------- XLSX */

const unescapeXml = (s) =>
  s.replace(/&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-f]+);/gi, (m, e) =>
    e[0] === "#"
      ? String.fromCodePoint(e[1] === "x" || e[1] === "X" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10))
      : { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" }[e.toLowerCase()]
  ).replace(/_x000[dD]_/g, "");
const textRuns = (xml) => {
  let out = "";
  const noPhonetic = xml.replace(/<(?:\w+:)?rPh\b[\s\S]*?<\/(?:\w+:)?rPh>/g, "");
  for (const m of noPhonetic.matchAll(/<(?:\w+:)?t\b[^>]*?(?:\/>|>([\s\S]*?)<\/(?:\w+:)?t>)/g)) out += m[1] ?? "";
  return unescapeXml(out);
};
const attr = (tag, name) => {
  const m = tag.match(new RegExp(`(?:^|\\s)${name}\\s*=\\s*"([^"]*)"`));
  return m ? unescapeXml(m[1]) : null;
};
const colIndex = (letters) => [...letters].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
const splitRef = (ref) => {
  const m = /^\$?([A-Z]+)\$?(\d+)$/.exec(ref || "");
  return m ? { c: colIndex(m[1]), r: Number(m[2]) - 1 } : null;
};

async function unzip(buffer) {
  const u8 = new Uint8Array(buffer);
  const v = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  let end = -1;
  for (let i = u8.length - 22; i >= Math.max(0, u8.length - 65557); i--) {
    if (v.getUint32(i, true) === 0x06054b50) { end = i; break; }
  }
  if (end < 0) throw new ImportError("This file is not a valid .xlsx workbook. Save it from Excel as .xlsx or .csv and try again.");
  const total = v.getUint16(end + 10, true);
  let p = v.getUint32(end + 16, true);
  const entries = new Map();
  const dec = new TextDecoder();
  for (let k = 0; k < total; k++) {
    if (v.getUint32(p, true) !== 0x02014b50) throw new ImportError("This .xlsx file is damaged. Open it in Excel, save it again and retry.");
    const method = v.getUint16(p + 10, true);
    const size = v.getUint32(p + 20, true);
    const nameLen = v.getUint16(p + 28, true);
    const extraLen = v.getUint16(p + 30, true);
    const commentLen = v.getUint16(p + 32, true);
    const offset = v.getUint32(p + 42, true);
    const name = dec.decode(u8.subarray(p + 46, p + 46 + nameLen)).replace(/^\//, "").toLowerCase();
    entries.set(name, { method, size, offset });
    p += 46 + nameLen + extraLen + commentLen;
  }
  return async (path) => {
    const e = entries.get(path.replace(/^\//, "").toLowerCase());
    if (!e) return null;
    const start = e.offset + 30 + v.getUint16(e.offset + 26, true) + v.getUint16(e.offset + 28, true);
    const data = u8.subarray(start, start + e.size);
    if (e.method === 0) return dec.decode(data);
    if (e.method !== 8) throw new ImportError("This .xlsx file uses a compression this page cannot read. Save it again from Excel, or as .csv.");
    if (typeof DecompressionStream === "undefined") throw new ImportError("This browser cannot read .xlsx files. Use a current Chrome, Edge, Firefox or Safari, or save the file as .csv.");
    const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    return await new Response(stream).text();
  };
}

function sheetGrid(xml, shared) {
  const grid = [];
  let nextRow = 0;
  for (const rm of xml.matchAll(/<(?:\w+:)?row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?row>)/g)) {
    const r = attr(rm[1], "r") ? Number(attr(rm[1], "r")) - 1 : nextRow;
    nextRow = r + 1;
    const cells = [];
    let nextCol = 0;
    for (const cm of (rm[2] || "").matchAll(/<(?:\w+:)?c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?c>)/g)) {
      const pos = splitRef(attr(cm[1], "r"));
      const c = pos ? pos.c : nextCol;
      nextCol = c + 1;
      const type = attr(cm[1], "t");
      const body = cm[2] || "";
      const vm = body.match(/<(?:\w+:)?v\b[^>]*>([\s\S]*?)<\/(?:\w+:)?v>/);
      const raw = vm ? unescapeXml(vm[1]) : "";
      cells[c] = type === "s" ? shared[Number(raw)] ?? ""
        : type === "inlineStr" ? textRuns(body)
          : type === "b" ? (raw === "1" ? "TRUE" : "FALSE")
            : raw;
    }
    grid[r] = cells;
  }
  for (const mm of xml.matchAll(/<(?:\w+:)?mergeCell\b[^>]*?ref="([^"]+)"/g)) {
    const [a, b] = mm[1].split(":").map(splitRef);
    if (!a || !b) continue;
    const value = grid[a.r]?.[a.c];
    if (value === undefined || value === "") continue;
    for (let r = a.r; r <= b.r; r++) for (let c = a.c; c <= b.c; c++) {
      grid[r] = grid[r] || [];
      if (grid[r][c] === undefined || grid[r][c] === "") grid[r][c] = value;
    }
  }
  return Array.from(grid, (row) => Array.from(row || [], (c) => c ?? ""));
}

/** Every worksheet of an .xlsx, in workbook order: [{ name, grid }]. */
export async function readXlsx(buffer) {
  const read = await unzip(buffer);
  const sharedXml = (await read("xl/sharedStrings.xml")) || "";
  const shared = [...sharedXml.matchAll(/<(?:\w+:)?si\b[^>]*>([\s\S]*?)<\/(?:\w+:)?si>/g)].map((m) => textRuns(m[1]));
  const workbook = (await read("xl/workbook.xml")) || "";
  const rels = (await read("xl/_rels/workbook.xml.rels")) || "";
  const targets = new Map([...rels.matchAll(/<(?:\w+:)?Relationship\b[^>]*>/g)].map((m) => [attr(m[0], "Id"), attr(m[0], "Target")]));
  const sheets = [];
  for (const m of workbook.matchAll(/<(?:\w+:)?sheet\b[^>]*>/g)) {
    const id = (m[0].match(/\s[\w]+:id\s*=\s*"([^"]+)"/) || [])[1];
    let target = targets.get(id);
    if (!target) continue;
    target = target.startsWith("/") ? target.slice(1) : `xl/${target}`;
    const xml = await read(target);
    if (xml) sheets.push({ name: attr(m[0], "name") || target, grid: sheetGrid(xml, shared) });
  }
  if (!sheets.length) {
    const xml = await read("xl/worksheets/sheet1.xml");
    if (xml) sheets.push({ name: "Sheet1", grid: sheetGrid(xml, shared) });
  }
  if (!sheets.length) throw new ImportError("No worksheet was found in this file.");
  return sheets;
}

/** The grids of an uploaded File (or { name, bytes } in tests). */
export async function readFile(name, bytes) {
  const lower = String(name || "").toLowerCase();
  if (bytes.byteLength > MAX_BYTES) throw new ImportError("The file is larger than 5 MB.");
  if (lower.endsWith(".csv") || lower.endsWith(".txt")) return [{ name, grid: parseCsv(decodeText(bytes)) }];
  if (lower.endsWith(".xlsx") || lower.endsWith(".xlsm")) return readXlsx(bytes);
  if (lower.endsWith(".xls")) throw new ImportError("Old .xls files cannot be read. In Excel use File > Save As > Excel Workbook (.xlsx), or CSV, and upload that.");
  throw new ImportError("Choose an Excel (.xlsx) or CSV (.csv) file.");
}

/* ------------------------------------------------------------- rows */

const HEADS = {
  area: (w) => /^area\b/.test(w) || w === "location" || w === "zone",
  task: (w) => /\btasks?\b/.test(w) || /\bactivity\b/.test(w) || w === "description",
  frequency: (w) => /^freq/.test(w) || w === "how often",
  category: (w) => /^categor/.test(w),
  housekeeper: (w) => /^(house ?keep|staff|assigned|assignee|done by|responsible)/.test(w)
};

/** Finds the header row and returns the raw rows under it: [{ line, area, task, frequency, category, housekeeper, frequencyFromSection }]. */
export function extractRows(sheets) {
  for (const sheet of sheets) {
    const grid = sheet.grid;
    for (let h = 0; h < Math.min(grid.length, 30); h++) {
      const heads = (grid[h] || []).map(words);
      const col = {};
      for (const [field, test] of Object.entries(HEADS)) {
        const i = heads.findIndex((w, idx) => w && test(w) && !Object.values(col).includes(idx));
        if (i >= 0) col[field] = i;
      }
      if (col.area === undefined || col.task === undefined) continue;
      const rows = [];
      let lastArea = "", section = null;
      for (let r = h + 1; r < grid.length; r++) {
        const cells = grid[r] || [];
        if (!cells.some((c) => clean(c))) continue;
        const get = (f) => (col[f] === undefined ? "" : clean(cells[col[f]]));
        const task = get("task");
        if (!task) {
          const label = cells.map(clean).find((c) => c && parseFrequency(c) && /task|daily|week|day|fortnight/i.test(c));
          if (label) section = parseFrequency(label);
          continue;
        }
        const area = get("area") || lastArea;
        lastArea = area;
        rows.push({
          line: r + 1,
          area,
          task,
          frequency: get("frequency"),
          category: get("category"),
          housekeeper: get("housekeeper"),
          frequencyFromSection: section
        });
      }
      return { sheet: sheet.name, headerLine: h + 1, columns: Object.keys(col), rows };
    }
  }
  throw new ImportError("No header row was found. The first row should name the columns: Area, Cleaning Task, Frequency, Category, Housekeeper (download the template to see).");
}

/**
 * Checks every row against the settings and the current list.
 *   options    { categories: [string], housekeepers: [{ userId, fullName }] }
 *   defaults   { category, housekeeperId } used where a row leaves the cell blank
 *   existing   the current task list
 * Each row gets status New | Update | Unchanged | Duplicate | Error, issues [string] and item, the task it would save
 * (row.task stays the text from the file).
 */
export function checkRows(rows, { options, defaults, existing }) {
  const cats = new Map(options.categories.map((c) => [c.toLowerCase(), c]));
  const people = new Map();
  for (const h of options.housekeepers) {
    const k = clean(h.fullName).toLowerCase();
    people.set(k, people.has(k) ? null : h);
  }
  const current = new Map(existing.map((t) => [taskKey(t.area, t.task), t]));
  const seen = new Map();
  return rows.map((row) => {
    const issues = [];
    const frequency = row.frequency ? parseFrequency(row.frequency) : row.frequencyFromSection;
    if (!row.frequency && !frequency) issues.push("Frequency is blank");
    else if (!frequency) issues.push(`Frequency "${row.frequency}" is not Daily, Alternate days, Weekly or Alternate weeks`);
    if (!row.area) issues.push("Area is blank");
    if (row.area.length > AREA_MAX) issues.push(`Area is longer than ${AREA_MAX} characters`);
    if (row.task.length > TASK_MAX) issues.push(`Task is longer than ${TASK_MAX} characters`);

    let category = null;
    if (row.category) {
      category = cats.get(row.category.toLowerCase()) ?? null;
      if (!category) issues.push(`Category "${row.category}" is not one of: ${options.categories.join(", ")}`);
    } else if (defaults.category) category = defaults.category;
    else issues.push("Category is blank; choose a default category above");

    let housekeeperId = null;
    if (row.housekeeper) {
      const h = people.get(row.housekeeper.toLowerCase());
      if (h === null) issues.push(`Two active housekeepers are called "${row.housekeeper}"; leave it blank and use the default, or set it after import`);
      else if (!h) issues.push(`"${row.housekeeper}" is not an active housekeeper`);
      else housekeeperId = h.userId;
    } else if (defaults.housekeeperId) housekeeperId = Number(defaults.housekeeperId);
    else issues.push("Housekeeper is blank; choose a default housekeeper above");

    const key = taskKey(row.area, row.task);
    const item = { area: row.area, task: row.task, frequency, category, housekeeperId };
    if (issues.length) return { ...row, key, item, issues, status: "Error" };
    if (seen.has(key)) return { ...row, key, item, issues: [`Same area and task as row ${seen.get(key)}; this row is skipped`], status: "Duplicate" };
    seen.set(key, row.line);
    const was = current.get(key);
    if (!was) return { ...row, key, item, issues, status: "New" };
    const changed = ["frequency", "category", "housekeeperId"].filter((f) => String(was[f] ?? "") !== String(item[f] ?? ""));
    return { ...row, key, item, issues, changed, status: changed.length ? "Update" : "Unchanged" };
  });
}

let idSeq = 0;
export const newTaskId = () => `t${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}${(idSeq++).toString(36)}`;

/**
 * The list to save, worked out again on a FRESH copy of the list at save time.
 *   merge    tasks keep their place; a row with the same Area + Task (case and spaces ignored) updates its frequency,
 *            category and housekeeper (id and wording kept, so ticks stay); other rows are added
 *   replace  the list becomes the file's rows; a row matching a current task keeps that task's id
 */
export function applyImport(fresh, checked, mode) {
  const rows = checked.filter((r) => r.status === "New" || r.status === "Update" || r.status === "Unchanged");
  const byKey = new Map(fresh.map((t) => [taskKey(t.area, t.task), t]));
  if (mode === "replace") return rows.map((r) => { const was = byKey.get(r.key); return was ? { ...was, ...r.item, area: was.area, task: was.task, id: was.id } : { id: newTaskId(), ...r.item }; });
  const incoming = new Map(rows.map((r) => [r.key, r.item]));
  const next = fresh.map((t) => {
    const k = taskKey(t.area, t.task);
    const r = incoming.get(k);
    if (!r) return t;
    incoming.delete(k);
    return { ...t, ...r, area: t.area, task: t.task, id: t.id };
  });
  for (const r of incoming.values()) next.push({ id: newTaskId(), ...r });
  return next;
}

/* ------------------------------------------------------------ template */

const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
  return t;
})();
const crc32 = (u8) => { let c = 0xffffffff; for (const b of u8) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };

/** A zip with stored (uncompressed) entries: [{ name, text }] -> Uint8Array. */
export function zipStore(files) {
  const enc = new TextEncoder();
  const chunks = [], central = [];
  let offset = 0;
  for (const f of files) {
    const name = enc.encode(f.name), data = enc.encode(f.text), crc = crc32(data);
    const local = new Uint8Array(30 + name.length), lv = new DataView(local.buffer);
    lv.setUint32(0, 0x04034b50, true); lv.setUint16(4, 20, true); lv.setUint16(6, 0x0800, true);
    lv.setUint16(12, 0x21, true); lv.setUint32(14, crc, true); lv.setUint32(18, data.length, true);
    lv.setUint32(22, data.length, true); lv.setUint16(26, name.length, true); local.set(name, 30);
    const cen = new Uint8Array(46 + name.length), cv = new DataView(cen.buffer);
    cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 20, true); cv.setUint16(6, 20, true); cv.setUint16(8, 0x0800, true);
    cv.setUint16(14, 0x21, true); cv.setUint32(16, crc, true); cv.setUint32(20, data.length, true); cv.setUint32(24, data.length, true);
    cv.setUint16(28, name.length, true); cv.setUint32(42, offset, true); cen.set(name, 46);
    chunks.push(local, data); central.push(cen); offset += local.length + data.length;
  }
  const size = central.reduce((s, c) => s + c.length, 0);
  const end = new Uint8Array(22), ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, files.length, true); ev.setUint16(10, files.length, true);
  ev.setUint32(12, size, true); ev.setUint32(16, offset, true);
  const out = new Uint8Array(offset + size + 22);
  let p = 0;
  for (const c of [...chunks, ...central, end]) { out.set(c, p); p += c.length; }
  return out;
}

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const colName = (i) => (i < 26 ? String.fromCharCode(65 + i) : colName(Math.floor(i / 26) - 1) + String.fromCharCode(65 + (i % 26)));
const sheetXml = (rows, widths, validations = []) => {
  const body = rows.map((row, r) =>
    `<row r="${r + 1}">${row.map((v, c) => `<c r="${colName(c)}${r + 1}" t="inlineStr"${r === 0 ? ' s="1"' : ""}><is><t xml:space="preserve">${esc(v)}</t></is></c>`).join("")}</row>`).join("");
  const dv = validations.length
    ? `<dataValidations count="${validations.length}">${validations.map((v) => `<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="${v.ref}"><formula1>"${esc(v.list.join(","))}"</formula1></dataValidation>`).join("")}</dataValidations>`
    : "";
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols><sheetData>${body}</sheetData>${dv}</worksheet>`;
};

export const TEMPLATE_HEADS = ["Area", "Cleaning Task", "Frequency", "Category", "Housekeeper"];

/** Template rows: the current list (so it can be edited and imported back), or two examples. */
export function templateRows(tasks, options) {
  const name = (id) => options.housekeepers.find((h) => h.userId === id)?.fullName ?? "";
  const label = (f) => FREQUENCIES.find((x) => x.value === f)?.label ?? f;
  const rows = tasks.length
    ? tasks.map((t) => [t.area, t.task, label(t.frequency), t.category, name(t.housekeeperId)])
    : [
        ["Reception", "Dust the front desk", "Daily", options.categories.includes("Cleaning") ? "Cleaning" : options.categories[0] ?? "", options.housekeepers[0]?.fullName ?? ""],
        ["Washrooms", "Deep clean tiles", "Weekly", options.categories.includes("Cleaning") ? "Cleaning" : options.categories[0] ?? "", options.housekeepers[0]?.fullName ?? ""]
      ];
  return [TEMPLATE_HEADS, ...rows];
}

export function templateXlsx(tasks, options) {
  const rows = templateRows(tasks, options);
  const list = (values) => values.join(",").length <= 250 && values.every((v) => !v.includes(",") && !v.includes('"'));
  const validations = [{ ref: "C2:C1000", list: FREQUENCIES.map((f) => f.label) }];
  if (options.categories.length && list(options.categories)) validations.push({ ref: "D2:D1000", list: options.categories });
  const names = options.housekeepers.map((h) => h.fullName);
  if (names.length && list(names)) validations.push({ ref: "E2:E1000", list: names });
  const help = [
    ["Column", "What to enter"],
    ["Area", `Where the task is done, e.g. Server Room (up to ${AREA_MAX} characters). Blank = the area of the row above.`],
    ["Cleaning Task", `What to do, e.g. Vacuum cleaning (up to ${TASK_MAX} characters). Rows with no task are skipped.`],
    ["Frequency", "Daily, Alternate days (odd dates), Weekly (7th, 14th, 21st, 28th) or Alternate weeks (7th and 21st)."],
    ["Category", `One of: ${options.categories.join(", ") || "(none set up)"}. Blank = the default chosen on the Import screen.`],
    ["Housekeeper", `An active housekeeper's full name: ${names.join(", ") || "(none yet)"}. Blank = the default chosen on the Import screen.`],
    ["Matching", "A row with the same Area and Cleaning Task as a task already on the sheet updates that task; its ticks stay."]
  ];
  const files = [
    { name: "[Content_Types].xml", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>' },
    { name: "_rels/.rels", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>' },
    { name: "xl/workbook.xml", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Checklist tasks" sheetId="1" r:id="rId1"/><sheet name="How to fill" sheetId="2" r:id="rId2"/></sheets></workbook>' },
    { name: "xl/_rels/workbook.xml.rels", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' },
    { name: "xl/styles.xml", text: '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' },
    { name: "xl/worksheets/sheet1.xml", text: sheetXml(rows, [22, 40, 18, 18, 26], validations) },
    { name: "xl/worksheets/sheet2.xml", text: sheetXml(help, [16, 110]) }
  ];
  return zipStore(files);
}

export function templateCsv(tasks, options) {
  const q = (v) => (/[",\r\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
  return "﻿" + templateRows(tasks, options).map((r) => r.map(q).join(",")).join("\r\n") + "\r\n";
}
