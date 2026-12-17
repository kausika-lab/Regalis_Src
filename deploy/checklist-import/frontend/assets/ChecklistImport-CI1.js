/* Admin -> Maintenance -> Checklist -> Monthly sheet -> Import (checklist-import kit, 16 Dec 2026).

   Bulk-adds checklist tasks from an Excel (.xlsx) or CSV file. Hand-written chunk, opened from
   AdminMaintenancePage-MT5.js. The file is read in the browser (ChecklistImportCore-CI1.js),
   checked row by row, previewed, and saved through the page's own read-modify-write of the
   Maintenance.ChecklistTasks setting, the same path the "+ Add task" dialog uses.
     Add and update   a row with the same Area + Cleaning Task as a task on the sheet updates it
                      (its id stays, so ticks already made stay on the row); other rows are added
     Replace list     the sheet becomes exactly the file; any error row blocks this mode
   Rows with errors are skipped in "Add and update"; the preview says why. */
import {
  r as React,
  j as e,
  p as Button,
  a as useToast,
  F as Select,
  ab as Dom,
  ac as XIcon
} from "./index-DI5X4c9f.js";
import {
  ImportError,
  MAX_ROWS,
  FREQUENCIES,
  readFile,
  extractRows,
  checkRows,
  applyImport,
  taskKey,
  templateXlsx,
  templateCsv
} from "./ChecklistImportCore-CI1.js";

(() => {
  if (typeof document === "undefined" || document.getElementById("ci-style")) return;
  const s = document.createElement("style");
  s.id = "ci-style";
  s.textContent = `
.ci-modal{max-width:min(1040px,100%)!important;width:100%}
.ci-modal .modal__footer{flex-wrap:wrap;justify-content:flex-end;gap:var(--space-2)}
.ci-steps{display:grid;gap:var(--space-5)}
.ci-step{display:flex;gap:var(--space-3);align-items:flex-start}
.ci-step__n{flex:0 0 26px;height:26px;border-radius:50%;display:grid;place-items:center;font-weight:700;font-size:var(--font-size-xs);background:rgb(var(--accent-rgb) / 16%);color:var(--text-primary)}
.ci-step__body{flex:1;min-width:0;display:grid;gap:var(--space-2)}
.ci-step__title{font-weight:600}
.ci-muted{color:var(--text-muted);font-size:var(--font-size-xs);margin:0}
.ci-row{display:flex;gap:var(--space-2);flex-wrap:wrap;align-items:center}
.ci-drop{position:relative;display:flex;align-items:center;gap:var(--space-3);padding:var(--space-4);border:1px dashed var(--border-strong);border-radius:var(--radius-md);background:var(--surface-inset);cursor:pointer;flex-wrap:wrap}
.ci-drop:hover,.ci-drop--over{border-color:rgb(var(--accent-rgb));background:rgb(var(--accent-rgb) / 8%)}
.ci-drop:focus-within{outline:2px solid rgb(var(--accent-rgb));outline-offset:2px}
.ci-drop input{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}
.ci-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:var(--space-3)}
.ci-choice{display:flex;gap:var(--space-4);flex-wrap:wrap;font-size:var(--font-size-sm)}
.ci-choice label{display:inline-flex;align-items:center;gap:var(--space-2);cursor:pointer}
.ci-chips{display:flex;gap:var(--space-2);flex-wrap:wrap}
.ci-chip{display:inline-flex;gap:4px;align-items:center;padding:2px 10px;border-radius:999px;font-size:var(--font-size-xs);font-weight:600;border:1px solid var(--border-subtle);background:var(--surface-card)}
.ci-chip--new{border-color:var(--color-success);color:var(--color-success)}
.ci-chip--update{border-color:rgb(var(--accent-rgb));color:var(--text-primary)}
.ci-chip--error{border-color:var(--color-danger);color:var(--color-danger)}
.ci-table-wrap{max-height:min(46vh,420px);overflow:auto;border:1px solid var(--border-subtle);border-radius:var(--radius-md)}
.ci-table-wrap table{width:100%;border-collapse:collapse;font-size:var(--font-size-sm)}
.ci-table-wrap th{position:sticky;top:0;z-index:1;background:var(--surface-card);text-align:left;font-weight:600}
.ci-table-wrap td,.ci-table-wrap th{padding:var(--space-2) var(--space-3);border-bottom:1px solid var(--border-subtle);vertical-align:top}
.ci-table-wrap td{white-space:nowrap}
.ci-r--New td,.ci-r--Update td{background:color-mix(in srgb,var(--color-success) 7%,transparent)}
.ci-r--Error td{background:color-mix(in srgb,var(--color-danger) 8%,transparent)}
.ci-r--Unchanged td,.ci-r--Duplicate td{color:var(--text-muted)}
.ci-notes{white-space:normal!important;min-width:220px;max-width:380px}
.ci-notes .ci-err{color:var(--color-danger)}
.ci-warn{padding:var(--space-3);border:1px solid var(--color-danger);border-radius:var(--radius-md);background:color-mix(in srgb,var(--color-danger) 7%,transparent);font-size:var(--font-size-sm)}
`;
  document.head.appendChild(s);
})();

const FREQ_LABEL = Object.fromEntries(FREQUENCIES.map((f) => [f.value, f.label]));
const RESULT = { New: "Add", Update: "Update", Unchanged: "No change", Duplicate: "Skip", Error: "Error" };
const FIELD = { frequency: "frequency", category: "category", housekeeperId: "housekeeper" };

function download(bytes, name, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ChecklistImportDialog({ tasks, options, onClose, onImport }) {
  const toast = useToast();
  const inputId = React.useId();
  const [file, setFile] = React.useState(null); // { name, sheet, headerLine, rows }
  const [reading, setReading] = React.useState(false);
  const [readError, setReadError] = React.useState("");
  const [over, setOver] = React.useState(false);
  const [mode, setMode] = React.useState("merge");
  const [category, setCategory] = React.useState(() => (options.categories.includes("Cleaning") ? "Cleaning" : ""));
  const [housekeeperId, setHousekeeperId] = React.useState("");
  const [saving, setSaving] = React.useState(false);

  const checked = React.useMemo(
    () => (file ? checkRows(file.rows, { options, defaults: { category, housekeeperId }, existing: tasks }) : []),
    [file, options, category, housekeeperId, tasks]
  );
  const count = (s) => checked.filter((r) => r.status === s).length;
  const n = { New: count("New"), Update: count("Update"), Unchanged: count("Unchanged"), Duplicate: count("Duplicate"), Error: count("Error") };
  const keys = new Set(checked.filter((r) => r.status !== "Error" && r.status !== "Duplicate").map((r) => r.key));
  const removed = mode === "replace" && file ? tasks.filter((t) => !keys.has(taskKey(t.area, t.task))).length : 0;
  const changes = n.New + n.Update;
  const canImport = file && !saving && (mode === "replace" ? n.Error === 0 && keys.size > 0 : changes > 0);
  const nameOf = (id) => options.housekeepers.find((h) => h.userId === id)?.fullName ?? "";

  const pick = async (f) => {
    if (!f) return;
    setReading(true);
    setReadError("");
    setFile(null);
    try {
      const sheets = await readFile(f.name, new Uint8Array(await f.arrayBuffer()));
      const found = extractRows(sheets);
      if (!found.rows.length) throw new ImportError("The file has a header row but no task rows under it.");
      if (found.rows.length > MAX_ROWS) throw new ImportError(`The file has ${found.rows.length} task rows; import at most ${MAX_ROWS} at a time.`);
      setFile({ name: f.name, ...found });
    } catch (error) {
      setReadError(error instanceof ImportError ? error.message : "The file could not be read. Save it again from Excel as .xlsx or .csv and retry.");
    } finally {
      setReading(false);
    }
  };

  const save = async () => {
    setSaving(true);
    try {
      await onImport((fresh) => applyImport(fresh, checked, mode));
      const parts = [n.New && `${n.New} added`, n.Update && `${n.Update} updated`, removed && `${removed} removed`].filter(Boolean);
      toast.success(`Checklist imported: ${parts.join(", ") || "no changes"}.`);
      onClose();
    } catch (error) {
      toast.error(error?.message || "Could not save the imported tasks.");
    } finally {
      setSaving(false);
    }
  };

  const close = () => { if (!saving) onClose(); };
  React.useEffect(() => {
    const key = (ev) => { if (ev.key === "Escape") close(); };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  });

  const step = (number, title, ...body) =>
    e.jsxs("div", { className: "ci-step", children: [
      e.jsx("span", { className: "ci-step__n", "aria-hidden": "true", children: number }),
      e.jsxs("div", { className: "ci-step__body", children: [e.jsx("div", { className: "ci-step__title", children: title }), ...body] })
    ] });

  const templateStep = step(1, "Get the template (optional)",
    e.jsx("p", { className: "ci-muted", children: tasks.length
      ? `The template holds the ${tasks.length} task${tasks.length === 1 ? "" : "s"} already on the sheet, so you can edit them and add rows. Columns: Area, Cleaning Task, Frequency, Category, Housekeeper.`
      : "Columns: Area, Cleaning Task, Frequency, Category, Housekeeper. The paper maintenance sheet layout (S.No., Area, Cleaning Task, Frequency, days) can also be uploaded as it is." }),
    e.jsxs("div", { className: "ci-row", children: [
      e.jsx(Button, { variant: "outline", size: "sm", onClick: () => download(templateXlsx(tasks, options), "Checklist tasks template.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), children: "Excel template" }),
      e.jsx(Button, { variant: "outline", size: "sm", onClick: () => download(templateCsv(tasks, options), "Checklist tasks template.csv", "text/csv;charset=utf-8"), children: "CSV template" })
    ] }));

  const fileStep = step(2, "Choose the file",
    e.jsxs("label", {
      className: `ci-drop${over ? " ci-drop--over" : ""}`,
      htmlFor: inputId,
      onDragOver: (ev) => { ev.preventDefault(); setOver(true); },
      onDragLeave: () => setOver(false),
      onDrop: (ev) => { ev.preventDefault(); setOver(false); pick(ev.dataTransfer.files?.[0]); },
      children: [
        e.jsx("input", { id: inputId, type: "file", accept: ".xlsx,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv", "data-rg": "checklist-import-file", onChange: (ev) => { pick(ev.target.files?.[0]); ev.target.value = ""; } }),
        e.jsx("strong", { children: reading ? "Reading…" : file ? file.name : "Choose an Excel or CSV file" }),
        e.jsx("span", { className: "ci-muted", children: file ? `${file.sheet !== file.name ? `Sheet "${file.sheet}", h` : "H"}eader on row ${file.headerLine}, ${file.rows.length} task row${file.rows.length === 1 ? "" : "s"}. Click to choose another file.` : ".xlsx or .csv, up to 5 MB and 500 rows. Drop it here or click." })
      ]
    }),
    readError && e.jsx("p", { role: "alert", className: "ci-muted", style: { color: "var(--color-danger)" }, children: readError }));

  const optionsStep = step(3, "How to import",
    e.jsxs("div", { className: "ci-choice", role: "radiogroup", "aria-label": "Import mode", children: [
      e.jsxs("label", { children: [e.jsx("input", { type: "radio", name: "ci-mode", checked: mode === "merge", onChange: () => setMode("merge") }), "Add new tasks and update matching ones"] }),
      e.jsxs("label", { children: [e.jsx("input", { type: "radio", name: "ci-mode", checked: mode === "replace", onChange: () => setMode("replace") }), "Replace the whole list"] })
    ] }),
    e.jsx("p", { className: "ci-muted", children: mode === "merge"
      ? "A row with the same Area and Cleaning Task as a task on the sheet updates that task; its ticks stay. No task is removed."
      : "The sheet will hold exactly the tasks in the file. Tasks not in the file leave the sheet (their ticks stay under All work)." }),
    e.jsxs("div", { className: "ci-grid", children: [
      e.jsx(Select, { label: "Category for blank cells", value: category, placeholder: "Select category", options: options.categories.map((c) => ({ value: c, label: c })), onChange: (ev) => setCategory(ev.target.value) }),
      e.jsx(Select, { label: "Housekeeper for blank cells", value: housekeeperId, placeholder: options.housekeepers.length ? "Select housekeeper" : "No active housekeeper yet", options: options.housekeepers.map((h) => ({ value: String(h.userId), label: h.fullName })), onChange: (ev) => setHousekeeperId(ev.target.value) })
    ] }));

  const chip = (cls, text) => e.jsx("span", { className: `ci-chip ci-chip--${cls}`, children: text });
  const previewStep = file && step(4, "Check and import",
    e.jsxs("div", { className: "ci-chips", "data-rg": "checklist-import-summary", children: [
      chip("new", `${n.New} new`),
      chip("update", `${n.Update} update${n.Update === 1 ? "" : "s"}`),
      n.Unchanged > 0 && chip("same", `${n.Unchanged} unchanged`),
      n.Duplicate > 0 && chip("same", `${n.Duplicate} duplicate${n.Duplicate === 1 ? "" : "s"}`),
      chip("error", `${n.Error} error${n.Error === 1 ? "" : "s"}`),
      mode === "replace" && chip("error", `${removed} to remove`)
    ] }),
    mode === "replace" && n.Error > 0 && e.jsx("div", { className: "ci-warn", role: "alert", children: "Fix the rows with errors before replacing the whole list, or switch to Add and update to import the valid rows only." }),
    mode === "merge" && n.Error > 0 && e.jsx("p", { className: "ci-muted", children: "Rows with errors are skipped. Fix them in the file and import it again to add them." }),
    e.jsx("div", { className: "ci-table-wrap", children: e.jsxs("table", { "data-rg": "checklist-import-preview", children: [
      e.jsx("thead", { children: e.jsxs("tr", { children: ["Row", "Area", "Cleaning Task", "Frequency", "Category", "Housekeeper", "Result", "Notes"].map((h) => e.jsx("th", { scope: "col", children: h }, h)) }) }),
      e.jsx("tbody", { children: checked.map((r) => e.jsxs("tr", { className: `ci-r--${r.status}`, children: [
        e.jsx("td", { children: r.line }),
        e.jsx("td", { children: r.area }),
        e.jsx("td", { children: r.task }),
        e.jsx("td", { children: r.item.frequency ? FREQ_LABEL[r.item.frequency] : r.frequency }),
        e.jsx("td", { children: r.item.category ?? r.category }),
        e.jsx("td", { children: r.item.housekeeperId ? nameOf(r.item.housekeeperId) : r.housekeeper }),
        e.jsx("td", { children: e.jsx("strong", { children: RESULT[r.status] }) }),
        e.jsx("td", { className: "ci-notes", children: r.issues.length
          ? e.jsx("ul", { style: { margin: 0, paddingLeft: "1.1em" }, children: r.issues.map((i) => e.jsx("li", { className: r.status === "Error" ? "ci-err" : undefined, children: i }, i)) })
          : r.status === "Update" ? `Changes ${r.changed.map((f) => FIELD[f]).join(", ")}` : "" })
      ] }, r.line)) })
    ] }) }));

  const footer = e.jsxs("footer", { className: "modal__footer", children: [
    e.jsx(Button, { variant: "ghost", onClick: close, disabled: saving, children: "Cancel" }),
    e.jsx(Button, {
      onClick: save,
      loading: saving,
      disabled: !canImport,
      children: mode === "replace"
        ? (file ? `Replace list with ${keys.size} task${keys.size === 1 ? "" : "s"}` : "Replace list")
        : changes > 0 ? `Import ${changes} task${changes === 1 ? "" : "s"}` : "Import"
    })
  ] });

  return Dom.createPortal(
    e.jsx("div", {
      className: "modal-overlay",
      onClick: (ev) => { if (ev.target === ev.currentTarget) close(); },
      children: e.jsxs("div", { className: "modal ci-modal", role: "dialog", "aria-modal": "true", "aria-label": "Import checklist tasks", children: [
        e.jsxs("header", { className: "modal__header", children: [
          e.jsx("h2", { className: "modal__title", children: "Import checklist tasks" }),
          e.jsx("button", { type: "button", className: "btn btn--ghost btn--sm", onClick: close, disabled: saving, "aria-label": "Close", children: e.jsx(XIcon, { size: 18 }) })
        ] }),
        e.jsx("div", { className: "modal__body", children: e.jsxs("div", { className: "ci-steps", children: [templateStep, fileStep, optionsStep, previewStep] }) }),
        footer
      ] })
    }),
    document.body
  );
}

export { ChecklistImportDialog };
