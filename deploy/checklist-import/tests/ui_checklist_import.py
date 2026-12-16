"""checklist-import kit (16 Dec 2026): headless Chrome checks, LOCAL stack only (1366 px and 390 px).
http://localhost:8080 (repo frontend/ with apply.mjs run) -> API :81, Dev DB RegalisWorkSpace_Dev.

Admin > Maintenance > Checklist > Monthly sheet > Import:
  1  the Import button sits beside "+ Add task"; the dialog opens with the template, file and mode steps
  2  "Excel template" downloads a real .xlsx (opens as a zip, holds the current tasks); "CSV template" too
  3  a CSV upload: preview shows New / Update / Unchanged / Duplicate / Error per row; blank Housekeeper is
     an error until a default is chosen; Import saves: existing task keeps its id, its frequency changes,
     new tasks added with the default category/housekeeper, error rows skipped; the sheet shows the new rows
  4  the paper sheet layout as .xlsx (deflate, merged Area, section rows) in Replace mode: error rows block
     Replace; a clean file replaces the list exactly
  5  .xls and non-spreadsheet files are refused with a message
  6  390 px: the dialog has no page-wide horizontal scroll
No uncaught script errors. The Maintenance.ChecklistTasks setting is saved first and put back at the end.
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import base64, glob, json, os, random, subprocess, sys, tempfile, time, urllib.request, zipfile
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-y", "0"]
RUN = str(random.randint(10000, 99999))
KEY = "Maintenance.ChecklistTasks"
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:600]), flush=True)
def sql(q):
    qf = os.path.join(tempfile.gettempdir(), f"rg-ci-{RUN}.sql")
    open(qf, "w", encoding="utf-8-sig").write("SET NOCOUNT ON;" + q)
    out = subprocess.run(SQL + ["-f", "65001", "-i", qf], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return out.stdout.strip()
def setting():
    out = sql(f"SELECT 'V:' + SettingValue FROM MST_AppSetting WHERE SettingKey='{KEY}'")
    return next((l[2:].rstrip() for l in out.splitlines() if l.startswith("V:")), None)
def tasks_now(): return json.loads(setting() or "[]")
def put_tasks(value):
    sql(f"UPDATE MST_AppSetting SET SettingValue=N'{json.dumps(value).replace(chr(39), chr(39) * 2)}' WHERE SettingKey='{KEY}'")

ORIGINAL = setting()
if not ORIGINAL: raise SystemExit("the Maintenance.ChecklistTasks row is missing")
work = tempfile.mkdtemp(prefix="rg-ci-")
downloads = os.path.join(work, "dl"); os.makedirs(downloads)

# Known start: one task the CSV will update, one it will leave alone.
START = [
    {"id": "tci1", "area": "Board Room", "task": "Vacuum", "frequency": "daily", "category": "Cleaning", "housekeeperId": 8},
    {"id": "tci2", "area": "Pantry", "task": "Wipe counters", "frequency": "daily", "category": "Cleaning", "housekeeperId": 7}
]
CSV = os.path.join(work, "checklist.csv")
open(CSV, "w", encoding="utf-8-sig", newline="").write(
    "Area,Cleaning Task,Frequency,Category,Housekeeper\r\n"
    "board room,VACUUM,Weekly,Cleaning,Dhinakaran\r\n"          # Update (frequency)
    "Pantry,Wipe counters,Daily,Cleaning,Bavanthi Ravi\r\n"     # Unchanged
    f"Lobby {RUN},Mop floor,Alternate days,,\r\n"                # New, blank category + housekeeper -> defaults
    f"Lobby {RUN},Mop floor,Daily,,\r\n"                         # Duplicate
    f"Roof {RUN},Check tank,Monthly,Plumbing,Dhinakaran\r\n"     # Error (frequency)
    f"Gym {RUN},Wipe machines,Fortnightly,Laundry,Nobody Here\r\n")  # Error (housekeeper)

def paper_xlsx(path, with_error):
    strings = ["REGALIS WORKSPACE MAINTENANCE SHEET", "S.No.", "Area", "Cleaning Task", "Frequency", "DAILY TASKS", f"Reception {RUN}",
               "Dust the front desk", "Empty bins", "WEEKLY TASKS (ONCE A WEEK)", f"Server Room {RUN}", "Vacuum &amp; dust", "Sometimes"]
    s = lambda ref, i: f'<c r="{ref}" t="s"><v>{i}</v></c>'
    rows = [f'<row r="1">{s("A1", 0)}</row>', f'<row r="3">{s("A3", 1)}{s("B3", 2)}{s("C3", 3)}{s("D3", 4)}</row>',
            f'<row r="4">{s("A4", 5)}</row>', f'<row r="5"><c r="A5"><v>1</v></c>{s("B5", 6)}{s("C5", 7)}</row>',
            f'<row r="6"><c r="A6"><v>2</v></c>{s("C6", 8)}</row>', f'<row r="7">{s("A7", 9)}</row>',
            f'<row r="8"><c r="A8"><v>3</v></c>{s("B8", 10)}{s("C8", 11)}{s("D8", 12) if with_error else ""}</row>']
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si><t>{x}</t></si>" for x in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet><sheetData>{"".join(rows)}</sheetData><mergeCells><mergeCell ref="B5:B6"/></mergeCells></worksheet>')
PAPER_BAD, PAPER_OK = os.path.join(work, "paper-bad.xlsx"), os.path.join(work, "paper.xlsx")
paper_xlsx(PAPER_BAD, True); paper_xlsx(PAPER_OK, False)
XLS = os.path.join(work, "old.xls"); open(XLS, "wb").write(b"\xd0\xcf\x11\xe0old")

put_tasks(START)
proc = ws = None
try:
    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={work}\\prof",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try: page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid, events = 0, []
    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid:
                if "error" in r: raise RuntimeError(f"{m}: {r['error']}")
                return r.get("result", {})
            events.append(r)
    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: events.append(json.loads(ws.recv()))
            except Exception: pass
        ws.settimeout(60)
    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n):
        path = os.path.abspath(os.path.join(SHOTS, n + ".png"))
        open(path, "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"])); return path
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    def button(txt, starts=False):
        cond = f"b.textContent.trim().startsWith({json.dumps(txt)})" if starts else f"b.textContent.trim()==={json.dumps(txt)}"
        return f"[...(document.querySelector('.ci-modal')||document).querySelectorAll('button')].find(b=>{cond} && b.offsetParent!==null)"
    def click(txt, starts=False): return js(f"(() => {{ const b={button(txt, starts)}; if(!b || b.disabled) return false; b.click(); return true }})()")
    def disabled(txt, starts=False): return js(f"(() => {{ const b={button(txt, starts)}; return b ? b.disabled : null }})()")
    SET = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const byLabel=(t)=>{const root=document.querySelector('.ci-modal')||document;const l=[...root.querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def upload(path):
        doc = send("DOM.getDocument", depth=-1)
        node = send("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="input[data-rg=checklist-import-file]")["nodeId"]
        send("DOM.setFileInputFiles", files=[path], nodeId=node); drain(2)
    def preview(): return js("[...document.querySelectorAll('[data-rg=checklist-import-preview] tbody tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()))") or []
    def summary(): return js("(document.querySelector('[data-rg=checklist-import-summary]')||{}).innerText||''").replace("\n", " ")
    def dialog_text(): return js("(document.querySelector('.ci-modal')||{}).innerText||''")
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]

    send("Runtime.enable"); send("Page.enable")
    send("Browser.setDownloadBehavior", behavior="allow", downloadPath=downloads)
    send("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
    go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    wait_for("!!document.querySelector('input[type=email]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    if not wait_for("!location.pathname.includes('login')", 25): raise SystemExit("admin login failed")
    js("localStorage.setItem('rg.maintenance.checklistView','sheet'); true")
    go("/admin/housekeeping", 5)
    wait_for("document.body.innerText.includes('Wipe counters')", 20)

    # 1
    order = js("[...document.querySelectorAll('.mt-ms__bar button')].map(b=>b.textContent.trim())") or []
    check("1a Import sits beside + Add task", "Import" in order and order.index("Import") + 1 == order.index("+ Add task"), order)
    click("Import"); wait_for("!!document.querySelector('.ci-modal')", 10)
    t = dialog_text()
    check("1b dialog: template, file and mode steps", all(x in t for x in ["Excel template", "CSV template", "Choose an Excel or CSV file", "Add new tasks and update matching ones", "Replace the whole list"]), t[:400])
    check("1c Import disabled before a file", disabled("Import", starts=True) is True, disabled("Import", starts=True))
    shot("1-dialog")

    # 2 templates
    click("Excel template"); click("CSV template"); drain(3)
    xl = glob.glob(os.path.join(downloads, "*.xlsx")); cs = glob.glob(os.path.join(downloads, "*.csv"))
    ok_xl, detail = False, xl
    if xl:
        with zipfile.ZipFile(xl[0]) as z:
            bad = z.testzip(); sheet = z.read("xl/worksheets/sheet1.xml").decode()
            ok_xl = bad is None and "Wipe counters" in sheet and "Bavanthi Ravi" in sheet and "dataValidation" in sheet
            detail = [bad, sheet[:300]]
    check("2a Excel template is a valid .xlsx with the current tasks", ok_xl, detail)
    check("2b CSV template holds the current tasks", bool(cs) and "Pantry,Wipe counters,Daily,Cleaning,Bavanthi Ravi" in open(cs[0], encoding="utf-8-sig").read(), cs)

    # 3 CSV
    upload(CSV)
    wait_for("document.querySelectorAll('[data-rg=checklist-import-preview] tbody tr').length > 0", 8)
    rows = preview()
    if not rows: print("   after upload: modal", js("!!document.querySelector('.ci-modal')"), "errors", exceptions()[:3], "console", [e["params"]["args"][0].get("value", "")[:300] for e in events if e.get("method") == "Runtime.consoleAPICalled"][-3:], "body", (js("document.body.innerText") or "")[-400:].replace("\n", " | "))
    got = [r[6] for r in rows]
    check("3a preview per row (no default yet: both blank-housekeeper rows are errors)", got == ["Update", "No change", "Error", "Error", "Error", "Error"], rows)
    check("3b blank housekeeper is an error until a default is chosen", "default housekeeper" in rows[2][7] if len(rows) > 2 else False, rows[2:3])
    fill("Housekeeper for blank cells", "7"); drain(0.6)
    rows = preview(); got = [r[6] for r in rows]
    check("3c with a default: New for the Lobby row, using Cleaning + Bavanthi Ravi",
          got == ["Update", "No change", "Add", "Skip", "Error", "Error"] and rows[2][4:6] == ["Cleaning", "Bavanthi Ravi"], rows)
    check("3d Update note names the change", "frequency" in rows[0][7], rows[0])
    check("3e summary chips", summary().startswith("1 new 1 update 1 unchanged 1 duplicate 2 errors"), summary())
    shot("3-csv-preview")
    click("Import 2 tasks"); drain(3)
    now = tasks_now()
    byid = {t["id"]: t for t in now}
    check("3f saved: tci1 kept its id + wording, frequency now weekly", byid.get("tci1", {}).get("frequency") == "weekly" and byid["tci1"]["task"] == "Vacuum", now)
    check("3g saved: tci2 unchanged", byid.get("tci2") == START[1], byid.get("tci2"))
    new = [t for t in now if t["id"] not in ("tci1", "tci2")]
    check("3h saved: one new task with the defaults, error rows skipped",
          len(new) == 1 and new[0]["area"] == f"Lobby {RUN}" and new[0]["frequency"] == "alternate-days" and new[0]["category"] == "Cleaning" and new[0]["housekeeperId"] == 7, now)
    check("3i dialog closed and the sheet shows the new row", wait_for("!document.querySelector('.ci-modal')", 5) and f"Lobby {RUN}" in js("document.body.innerText"), "")
    shot("3-after-import")

    # 4 paper layout, replace
    click("Import"); wait_for("!!document.querySelector('.ci-modal')", 10)
    js("(() => { const r=[...document.querySelectorAll('.ci-modal input[type=radio]')][1]; r.click(); return true })()"); drain(0.5)
    fill("Housekeeper for blank cells", "8"); drain(0.3)
    upload(PAPER_BAD)
    rows = preview()
    check("4a paper layout read: merged Area + section frequencies", [r[1:4] for r in rows] == [
        [f"Reception {RUN}", "Dust the front desk", "Daily"], [f"Reception {RUN}", "Empty bins", "Daily"], [f"Server Room {RUN}", "Vacuum & dust", "Sometimes"]], rows)
    check("4b an error row blocks Replace", disabled("Replace list", starts=True) is True and "Fix the rows with errors" in dialog_text(), [disabled("Replace list", starts=True)])
    shot("4-replace-blocked")
    upload(PAPER_OK)
    check("4c clean file: Replace enabled, 3 tasks, 3 to remove", disabled("Replace list with 3 tasks") is False and "3 to remove" in summary(), summary())
    click("Replace list with 3 tasks"); drain(3)
    now = tasks_now()
    check("4d list replaced exactly", [(t["area"], t["task"], t["frequency"], t["housekeeperId"]) for t in now] == [
        (f"Reception {RUN}", "Dust the front desk", "daily", 8), (f"Reception {RUN}", "Empty bins", "daily", 8), (f"Server Room {RUN}", "Vacuum & dust", "weekly", 8)], now)

    # 5 refused files
    click("Import"); wait_for("!!document.querySelector('.ci-modal')", 10)
    upload(XLS)
    check("5 .xls refused with Save As advice", "Save As" in dialog_text() and not preview(), dialog_text()[-300:])

    # 6 phone
    send("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True); drain(0.5)
    upload(CSV); fill("Housekeeper for blank cells", "7"); drain(0.6)
    check("6 dialog at 390 px: no page-wide horizontal scroll", js("document.documentElement.scrollWidth <= window.innerWidth + 1"), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    shot("6-dialog-390")
    ex = exceptions()
    check("no uncaught script errors", not ex, ex)
finally:
    try: sql(f"UPDATE MST_AppSetting SET SettingValue=N'{ORIGINAL.replace(chr(39), chr(39) * 2)}' WHERE SettingKey='{KEY}'")
    except SystemExit as e: print("RESTORE FAILED:", e)
    if ws: ws.close()
    if proc: proc.kill()

print(f"\n{sum(results)}/{len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
