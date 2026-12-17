"""compliance-alerts kit (16 Dec 2026): headless Chrome checks, LOCAL stack only (1366 px and 390 px).
UI_BASE (default http://localhost:8083: a copy of frontend/ with apply.mjs run, serve_frontend.py with API_PORT=83)
-> COMPLIANCE_API (default http://127.0.0.1:83/api), Dev DB RegalisWorkSpace_Dev.

Admin > Engagement > Notifications (the admin notification panel):
  1  a "Compliance" type chip with its count; clicking it lists only compliance reminders
  2  the due-today reminder shows the task name and due date, "Needs action", and "Open compliance calendar",
     which opens Billing & Finance > Compliance Calendar
  3  the overdue reminder shows "3 days overdue"
  4  after the task is marked Filed (on the Compliance Calendar, via the API) the reminder no longer shows "Needs action"
  5  Notification settings list the Compliance type
  6  390 px: no page-wide horizontal scroll with the chip row
No uncaught script errors. Test obligations and their reminders are removed at the end; settings put back.
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import base64, datetime as dt, json, os, random, subprocess, sys, tempfile, time, urllib.error, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("UI_BASE", "http://localhost:8083")
API = os.environ.get("COMPLIANCE_API", "http://127.0.0.1:83/api")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "\t"]
RUN = str(random.randint(10000, 99999))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.datetime.now(IST).date()
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")
if TODAY.day < 4: raise SystemExit("run on day 4 or later of a month")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:600]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("\t")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
TOK = {}
def call(method, path, body=None):
    for k in range(12):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if "t" in TOK: req.add_header("Authorization", "Bearer " + TOK["t"])
        try:
            with urllib.request.urlopen(req, timeout=90) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(5 + 3 * k); continue
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {}
    raise SystemExit("rate limited")
s, b = call("POST", "/auth/login", {"email": ADMIN_EMAIL, "password": ADMIN_PW, "portal": "admin"})
if s != 200: raise SystemExit(f"API login failed {s}")
TOK["t"] = b["data"]["accessToken"]
def put_setting(key, value): call("PUT", "/settings", {"settings": [{"settingKey": key, "settingValue": value}]})

T0 = one("SELECT CONVERT(varchar(30), DATEADD(SECOND, -5, SYSUTCDATETIME()), 126)")
ORIG_START = (one("SELECT 'V:' + SettingValue FROM MST_AppSetting WHERE SettingKey='Reminders.ComplianceInApp.StartDate'") or "V:")[2:]
PERIOD = TODAY.strftime("%Y-%m")
obl = {}
work = tempfile.mkdtemp(prefix="rg-caui-")
proc = ws = None
try:
    put_setting("Reminders.ComplianceInApp.StartDate", (TODAY - dt.timedelta(days=3)).isoformat())
    for tag, day in (("D", TODAY.day), ("O", TODAY.day - 3)):
        s, b = call("POST", "/compliance/obligations", {"code": f"QACU{RUN}{tag}", "name": f"QA CU {RUN} {tag} filing", "frequency": "Monthly", "dueDay": day,
                                                         "dueMonths": None, "amountSource": None, "ownerRole": "Finance", "displayOrder": 900, "isActive": True})
        if s != 200: raise SystemExit(f"obligation not created {s} {b}")
        obl[tag] = b["data"]["complianceObligationId"]
    s, b = call("POST", "/compliance/alerts/run")
    if s != 200: raise SystemExit(f"run failed {s} {b}")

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
    SET = ("const setv=(el,v)=>{const P=HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};")
    def chip(): return js("(() => { const c=[...document.querySelectorAll('.nc-chip')].find(b=>b.textContent.trim().startsWith('Compliance')); return c ? c.textContent.trim() : null })()")
    def item(name): return js(f"(() => {{ const i=[...document.querySelectorAll('.nc-item')].find(x=>x.innerText.includes({json.dumps(name)})); return i ? i.innerText : null }})()")
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]

    send("Runtime.enable"); send("Page.enable")
    send("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
    go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    wait_for("!!document.querySelector('input[type=email]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    if not wait_for("!location.pathname.includes('login')", 25): raise SystemExit("admin login failed")

    # 1 chip
    go("/admin/notifications", 5); wait_for("document.querySelectorAll('.nc-chip').length > 5", 20)
    c = chip()
    check("1a 'Compliance' type chip with a count of at least 2", c is not None and c.replace("Compliance", "").strip().isdigit() and int(c.replace("Compliance", "").strip()) >= 2, c)
    js("[...document.querySelectorAll('.nc-chip')].find(b=>b.textContent.trim().startsWith('Compliance')).click(); true"); drain(3)
    wait_for(f"document.body.innerText.includes('QA CU {RUN} D filing')", 15)
    titles = js("[...document.querySelectorAll('.nc-item__title')].map(t=>t.innerText)") or []
    check("1b the chip lists only compliance reminders (both test tasks there)", titles and all("Compliance" in t for t in titles) and any(f"QA CU {RUN} D" in t for t in titles) and any(f"QA CU {RUN} O" in t for t in titles), titles[:6])

    # 2 due today
    d = item(f"QA CU {RUN} D filing") or ""
    due_txt = TODAY.strftime("%d %b %Y")
    check("2a due-today reminder: task name, due date, 'Needs action', 'Open compliance calendar'",
          "Compliance due today" in d and due_txt in d and "needs action" in d.lower() and "Open compliance calendar" in d, d)
    shot("ui-01-compliance-chip")
    js(f"[...document.querySelectorAll('.nc-item')].find(x=>x.innerText.includes('QA CU {RUN} D filing')).querySelector('.nc-item__actions button').click(); true")
    check("2b 'Open compliance calendar' opens Billing & Finance > Compliance Calendar", wait_for("location.pathname === '/admin/billing/compliance'", 15), js("location.pathname"))

    # 3 overdue
    go("/admin/notifications", 5); wait_for("document.querySelectorAll('.nc-chip').length > 5", 20)
    js("[...document.querySelectorAll('.nc-chip')].find(b=>b.textContent.trim().startsWith('Compliance')).click(); true"); drain(3)
    o = item(f"QA CU {RUN} O filing") or ""
    check("3 overdue reminder: 'Compliance overdue', due date, '3 days overdue', Needs action",
          "Compliance overdue" in o and (TODAY - dt.timedelta(days=3)).strftime("%d %b %Y") in o and "3 days overdue" in o and "needs action" in o.lower(), o)

    # 4 filed
    s, b = call("PUT", "/compliance/status", {"obligationId": obl["O"], "period": PERIOD, "status": 4, "reference": f"QA-ARN-{RUN}", "completedOn": TODAY.isoformat()})
    go("/admin/notifications", 5); wait_for("document.querySelectorAll('.nc-chip').length > 5", 20)
    js("[...document.querySelectorAll('.nc-chip')].find(b=>b.textContent.trim().startsWith('Compliance')).click(); true"); drain(3)
    o = item(f"QA CU {RUN} O filing") or ""
    check("4 after Filed the overdue reminder stays listed but no longer shows 'Needs action'", s == 200 and o and "needs action" not in o.lower(), (s, o))
    shot("ui-02-after-filed")

    # 5 settings
    js("[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='Notification settings').click(); true"); drain(2)
    check("5 Notification settings list 'Compliance'", wait_for("!!document.querySelector('.modal') && document.querySelector('.modal').innerText.includes('Compliance')", 10),
          (js("(document.querySelector('.modal')||{}).innerText") or "")[:300])
    shot("ui-03-settings")

    # 6 phone
    send("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    go("/admin/notifications", 5); wait_for("document.querySelectorAll('.nc-chip').length > 5", 20); drain(1)
    over = js("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("6 390 px: no page-wide horizontal scroll", over is not None and over <= 1, over)
    shot("ui-04-phone")
    check("7 no uncaught script errors", not exceptions(), exceptions()[:3])
finally:
    if ws: ws.close()
    if proc: proc.kill()
    ids = ",".join(str(v) for v in obl.values()) or "0"
    sql(f"DELETE FROM TRN_ComplianceStatus WHERE ComplianceObligationId IN ({ids}); DELETE FROM MST_ComplianceObligation WHERE ComplianceObligationId IN ({ids});"
        f"DELETE r FROM TRN_AdminNotificationRead r JOIN TRN_AdminNotification n ON n.AdminNotificationId=r.AdminNotificationId WHERE n.ReferenceType='Compliance' AND (n.ReferenceId / 1000000 IN ({ids}) OR n.CreatedUtc >= CAST('{T0}' AS datetime2));"
        f"DELETE FROM TRN_AdminNotification WHERE ReferenceType='Compliance' AND (ReferenceId / 1000000 IN ({ids}) OR CreatedUtc >= CAST('{T0}' AS datetime2))")
    if ORIG_START: put_setting("Reminders.ComplianceInApp.StartDate", ORIG_START)
print(f"\n{sum(results)}/{len(results)} passed  (run {RUN}, obligations {obl})", flush=True)
sys.exit(0 if all(results) else 1)
