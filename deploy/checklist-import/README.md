# checklist-import kit (16 Dec 2026)

Admin → Maintenance → Checklist → Monthly sheet gets an **Import** button next to **+ Add task**. Admins can use it to add housekeeping checklist tasks in bulk from an Excel (.xlsx) or CSV file.

## What the admin sees

1. **Get the template (optional).** **Excel template** and **CSV template** download a file with the columns Area, Cleaning Task, Frequency, Category and Housekeeper. The template is prefilled with the tasks already on the sheet, so the admin can edit those tasks and add more rows. The Excel template also has:
   - drop-down lists for Frequency, Category and Housekeeper
   - a frozen header row
   - a "How to fill" sheet
2. **Choose the file.** The admin can click or drag a .xlsx or .csv file into the dialog. The limits are 5 MB and 500 rows. The header row can be anywhere in the first 30 rows, so the paper "Maintenance Sheet" layout (S.No., Area, Cleaning Task, Frequency, 1..31) also works as it is:
   - A section row such as "WEEKLY TASKS (ONCE A WEEK)" gives its frequency to the rows under it.
   - A blank or merged Area repeats the area from the row above.
3. **How to import.**
   - **Add new tasks and update matching ones** (default): a row with the same Area and Cleaning Task as a task already on the sheet updates that task's frequency, category and housekeeper. Matching ignores capitals and extra spaces. The task keeps its id and wording, so its ticks stay. Other rows are added, and no task is removed.
   - **Replace the whole list**: the sheet will hold exactly the tasks in the file. Any error row blocks this mode.
   - **Category / Housekeeper for blank cells**: defaults used where a row leaves the cell empty.
4. **Check and import.** Every row is listed as Add, Update, No change, Skip (duplicate in the file) or Error, with the reason. Rows with errors are skipped. The button shows how many tasks will be saved.

Values accepted:
- **Frequency:** Daily, Alternate days, Weekly, Alternate weeks. Common wordings also work, such as "Once a week", "Every other day", "Fortnightly" and "Bi-weekly".
- **Category:** one of the maintenance categories. Capitals don't matter.
- **Housekeeper:** an active housekeeper's full name. If two active housekeepers have the same name, the row is an error.

Old .xls files are refused, with advice to save the file as .xlsx or .csv.

## How it works

The task list is the `Maintenance.ChecklistTasks` setting, a JSON array that the page writes with `PUT /api/settings`. The file is therefore read in the browser, and the import saves through the sheet's own read-modify-write (`changeTasks`), the same path **+ Add task** uses. The change is applied again to a fresh copy at save time, so a task another admin adds in the meantime is kept. **There is no backend change and no migration.**

An .xlsx file is a zip. It is read with the browser's `DecompressionStream("deflate-raw")`, and its XML with regular expressions, so no library is added.

| File | Change |
|---|---|
| `frontend/assets/ChecklistImportCore-CI1.js` | **new**: file reading, row checks, merge/replace, template builder (imports nothing, so the Node tests can load it) |
| `frontend/assets/ChecklistImport-CI1.js` | **new**: the Import dialog |
| `frontend/assets/AdminMaintenancePage-MT5.js` | Import button and dialog on the monthly sheet (admins only, like + Add task) |

`sw.js` is not changed, because the Maintenance chunks are not in the precache list.

## Apply

```
node deploy/checklist-import/frontend/apply.mjs <frontend dir>
```

The script copies the two new files and patches the page. It is idempotent and keeps CRLF line endings.

## Tests (16 Dec 2026, local Dev)

- `node --test deploy/checklist-import/tests/`: **8/8**. Covers frequency wording, CSV parsing, the xlsx template round trip, a deflate xlsx in the paper layout (shared strings, `x:` prefix, merged Area, section rows), merge and replace, and refused files. The existing `frontend/tests` still pass (24/24).
- `tests/ui_checklist_import.py`: headless Chrome at 1366 and 390 px, **21/21**, with screenshots in `evidence/`. It saves the checklist setting first and puts it back at the end.
