// checklist-import kit (16 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Copies the two new chunks and patches the Maintenance page. Idempotent; every edit must
// match exactly once or the file is not written. CRLF line ends are kept.
//
//   assets/ChecklistImportCore-CI1.js   NEW  reads .xlsx/.csv in the browser, checks rows, builds the templates
//   assets/ChecklistImport-CI1.js       NEW  the Import dialog
//   assets/AdminMaintenancePage-MT5.js  Checklist > Monthly sheet: "Import" button beside "+ Add task"
//                                       (admins only, like + Add task); the dialog saves through the
//                                       sheet's own changeTasks (fresh read-modify-write of the setting)
// No sw.js change: the Maintenance chunks are not in the precache list (they load on demand).
// No backend change: the task list is the Maintenance.ChecklistTasks setting, saved with PUT /api/settings.
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const here = path.dirname(fileURLToPath(import.meta.url));

for (const name of ["ChecklistImportCore-CI1.js", "ChecklistImport-CI1.js"]) {
  fs.copyFileSync(path.join(here, "assets", name), path.join(front, "assets", name));
  console.log(`OK  - assets/${name} copied`);
}

function patch(rel, edits) {
  const p = path.join(front, rel);
  if (!fs.existsSync(p)) throw new Error(`${rel} not found in ${front}`);
  const raw = fs.readFileSync(p, "utf8");
  const crlf = raw.includes("\r\n");
  let t = crlf ? raw.replace(/\r\n/g, "\n") : raw;
  for (const [name, from, to] of edits) {
    if (t.split(to).length - 1 === 1) { console.log(`OK  - ${rel}: ${name} (already done)`); continue; }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${rel}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${rel}: ${name}`);
  }
  fs.writeFileSync(p, crlf ? t.replace(/\n/g, "\r\n") : t, "utf8");
}

patch("assets/AdminMaintenancePage-MT5.js", [
  [
    "import the dialog",
    `import { ScheduleFormModal, ScheduleCompleteModal, RgDate, toIstInput, fromIstInput } from "./AdminHousekeepingPage-BVEQUG24.js";`,
    `import { ScheduleFormModal, ScheduleCompleteModal, RgDate, toIstInput, fromIstInput } from "./AdminHousekeepingPage-BVEQUG24.js";
import { ChecklistImportDialog } from "./ChecklistImport-CI1.js"; /* checklist-import kit */`,
  ],
  [
    "dialog state",
    `  const [editing, setEditing] = React.useState(null); // {} for a new task, or the task`,
    `  const [editing, setEditing] = React.useState(null); // {} for a new task, or the task
  const [importing, setImporting] = React.useState(false); // checklist-import kit`,
  ],
  [
    "Import button",
    `        !denied && tasks !== null && e.jsx(Button, { onClick: () => setEditing({}), children: "+ Add task" })`,
    `        !denied && tasks !== null && e.jsx(Button, { variant: "outline", disabled: tasks === undefined, onClick: () => setImporting(true), children: "Import" }),
        !denied && tasks !== null && e.jsx(Button, { onClick: () => setEditing({}), children: "+ Add task" })`,
  ],
  [
    "dialog",
    `      editing && e.jsx(ChecklistTaskModal, {`,
    `      importing && Array.isArray(tasks) && e.jsx(ChecklistImportDialog, {
        tasks,
        options,
        onClose: () => setImporting(false),
        onImport: (change) => changeTasks(change)
      }),
      editing && e.jsx(ChecklistTaskModal, {`,
  ],
]);
