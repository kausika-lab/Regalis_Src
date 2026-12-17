"""block-date-range kit (16 Dec 2026): headless Chrome checks, LOCAL stack only (1366 px and 390 px).
http://localhost:8080 (repo frontend/ with apply.mjs run) -> API :81, Dev DB RegalisWorkSpace_Dev.

Admin > Calendar > + Block Workspace:
  1  the dialog shows From Date, From (IST), To Date, To (IST); both dates start as the calendar's date
  2  To before From: the error line shows and Block is disabled
  3  a 3-day block (D 09:00 -> D+2 12:00 IST) on a desk with no bookings: ONE TRN_WorkspaceBlock row with
     StartUtc D 03:30 and EndUtc D+2 06:30 (UTC)
  4  timeline: day D starts at 09:00 (left 13.33 %), day D+1 is full (left 0, width 100 %), day D+2 is
     07:00-12:00 (left 0, width 33.33 %)
  5  a same-day block (From Date = To Date) still works: one row D+5 09:00-12:00 IST
  6  the dialog at 390 px: no page-wide horizontal scroll
No uncaught script errors. Removes the blocks it made (ReasonNotes 'bdr-test-<run>').
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import base64, datetime as dt, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))
NOTE = f"bdr-test-{RUN}"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("|")] for l in out.stdout.strip().splitlines() if l.strip()]

CODE = "DEK-D-01"
WS, LOC = map(int, sql(f"SELECT WorkspaceId, LocationId FROM MST_Workspace WHERE WorkspaceCode='{CODE}' AND IsDeleted=0")[0])
D = dt.datetime.now(IST).date() + dt.timedelta(days=40)
D1, D2, D5 = (D + dt.timedelta(days=k) for k in (1, 2, 5))
busy = sql(f"SELECT COUNT(*) FROM TRN_Booking WHERE WorkspaceId={WS} AND StartUtc < '{D5 + dt.timedelta(days=1)}' AND EndUtc > '{D - dt.timedelta(days=1)}'")[0][0]
if busy != "0": raise SystemExit(f"{CODE} has bookings around {D}; pick another desk")
print(f"run {RUN}: {CODE} = ws {WS}, location {LOC}, D = {D}", flush=True)

proc = ws = None
try:
    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-bdr-prof-{RUN}",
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
            if r.get("id") == mid: return r.get("result", {})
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
    def click(txt):
        return js(f"(() => {{ const el=[...document.querySelectorAll('button')].find(e=>e.textContent.trim()==={json.dumps(txt)} && !e.disabled && e.offsetParent!==null); if(!el) return false; el.click(); return true }})()")
    SET = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const dlg=()=>document.querySelector('[role=dialog]')||document;"
           "const byLabel=(t)=>{const l=[...dlg().querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t && l.offsetParent!==null);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def val(label): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); return el ? el.value : null }})()")
    def block_disabled(): return js("(() => { const b=[...document.querySelectorAll('button')].find(e=>e.textContent.trim()==='Block'); return b ? b.disabled : null })()")
    def set_day(day):
        js(f"(() => {{{SET} setv(document.querySelector('input[aria-label=\"Calendar date\"]'), '{day}'); return true }})()"); drain(2.5)
    def block_style():
        return js(f"""(() => {{ const r=[...document.querySelectorAll('.cal__row')].find(r=>r.textContent.includes('{CODE}')); if(!r) return null;
            const i=[...r.querySelectorAll('.cal__item--block')].find(i=>(i.title||'').includes('{NOTE}')); return i ? [i.style.left, i.style.width] : 'none' }})()""")
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]
    def blocks(): return sql(f"SELECT CONVERT(varchar(16), StartUtc, 120), CONVERT(varchar(16), EndUtc, 120), WorkspaceId, IsActive FROM TRN_WorkspaceBlock WHERE ReasonNotes='{NOTE}' ORDER BY WorkspaceBlockId")

    send("Runtime.enable"); send("Page.enable")
    send("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
    go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    wait_for("!!document.querySelector('input[type=email]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    if not wait_for("!location.pathname.includes('login')", 25): raise SystemExit("admin login failed")
    js(f"(() => {{ const k='regalis-ui'; const s=JSON.parse(localStorage.getItem(k)||'{{\"state\":{{}},\"version\":0}}'); s.state.locationId={LOC}; localStorage.setItem(k, JSON.stringify(s)); return true }})()")
    go("/admin/calendar", 5)
    wait_for(f"document.body.innerText.includes('{CODE}')", 20)
    set_day(D.isoformat())

    # 1 fields
    click("+ Block Workspace"); wait_for("!!document.querySelector('[role=dialog]') || document.body.innerText.includes('To Date')", 10)
    got = {l: val(l) for l in ("From Date", "From (IST)", "To Date", "To (IST)")}
    check("1 dialog has From Date / From / To Date / To, dates = calendar date",
          got == {"From Date": D.isoformat(), "From (IST)": "09:00", "To Date": D.isoformat(), "To (IST)": "12:00"}, got)
    fill("Workspace", str(WS)); fill("Notes", NOTE); drain(0.5)
    shot("1-dialog-1366")

    # 2 bad range
    fill("To Date", (D - dt.timedelta(days=1)).isoformat()); drain(0.5)
    t = js("document.body.innerText")
    check("2 To before From: error shown, Block disabled", "must be after From" in t and block_disabled() is True, [block_disabled(), t[-300:]])
    shot("2-bad-range")
    fill("To Date", D2.isoformat()); drain(0.5)
    check("2b From Date later than To Date pulls To Date along", (fill("From Date", (D2 + dt.timedelta(days=1)).isoformat()), drain(0.4), val("To Date"))[2] == (D2 + dt.timedelta(days=1)).isoformat(), val("To Date"))
    fill("From Date", D.isoformat()); fill("To Date", D2.isoformat()); drain(0.5)
    check("2c valid range: Block enabled, title shows the range", block_disabled() is False and f"{D} to {D2}" in js("document.body.innerText"), block_disabled())

    # 3 save the 3-day block
    shot("3-range-ready"); click("Block"); drain(3)
    rows = blocks()
    exp_start = f"{D} 03:30"; exp_end = f"{D2} 06:30"
    check("3 one continuous block row D 09:00 -> D+2 12:00 IST", rows == [[exp_start, exp_end, str(WS), "1"]], rows)

    # 4 timeline per day
    set_day(D.isoformat()); s0 = block_style(); shot("4a-day-D")
    set_day(D1.isoformat()); s1 = block_style(); shot("4b-day-D+1")
    set_day(D2.isoformat()); s2 = block_style(); shot("4c-day-D+2")
    pct = lambda s: [round(float(x.rstrip('%')), 2) for x in s] if isinstance(s, list) else s
    check("4a day D: from 09:00 to the end of the day", pct(s0) == [13.33, 86.67], s0)
    check("4b day D+1: whole day", pct(s1) == [0.0, 100.0], s1)
    check("4c day D+2: 07:00-12:00", pct(s2) == [0.0, 33.33], s2)

    # 5 same-day block still works
    set_day(D5.isoformat())
    click("+ Block Workspace"); drain(1.5)
    check("5a dates default to the new calendar date", val("From Date") == D5.isoformat() and val("To Date") == D5.isoformat(), [val("From Date"), val("To Date")])
    fill("Workspace", str(WS)); fill("Notes", NOTE); drain(0.4); click("Block"); drain(3)
    rows = blocks()
    check("5 same-day block D+5 09:00-12:00 IST", len(rows) == 2 and rows[1] == [f"{D5} 03:30", f"{D5} 06:30", str(WS), "1"], rows)

    # 6 phone width
    send("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True); drain(1)
    click("+ Block Workspace"); drain(1.5)
    check("6 dialog at 390 px: To Date visible, no horizontal scroll",
          val("To Date") is not None and js("document.documentElement.scrollWidth <= window.innerWidth + 1"), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    shot("6-dialog-390")
    ex = exceptions()
    check("no uncaught script errors", not ex, ex)
finally:
    try: sql(f"DELETE FROM TRN_WorkspaceBlock WHERE ReasonNotes='{NOTE}'")
    except SystemExit as e: print("cleanup failed:", e)
    if ws: ws.close()
    if proc: proc.kill()

print(f"\n{sum(results)}/{len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
