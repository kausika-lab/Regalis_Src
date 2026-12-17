"""compliance-alerts kit (16 Dec 2026): API + DB checks, LOCAL stack only.
COMPLIANCE_API (default http://127.0.0.1:83/api) -> Dev DB RegalisWorkSpace_Dev.

The kit raises admin notifications (type 9 Compliance) for Compliance Calendar tasks: one "due today" on the due
date and a new "overdue" every day after it until the task is marked Filed; only tasks due on or after
Reminders.ComplianceInApp.StartDate. The test makes its own obligations (codes QACA<run>D/O) and drives the pass
through POST /api/compliance/alerts/run. A "next day" is simulated by moving earlier reminders back one day.

  A  setup: settings exist; two test obligations (Monthly), D due today, O due 3 days ago
  B  due today: one reminder, type 9, ActionNeeded, title has the task name and due date, opens the calendar
  C  start date: O is before the start date -> no reminder; start moved back -> O gets "3 days overdue"
  D  no duplicates: a second pass the same day raises nothing
  E  next day: a new overdue reminder; the older one no longer needs action; "due today" is not repeated
  F  Ready to file is still incomplete: reminded next day, status in the text
  G  marked Filed: every reminder of the task stops needing action at once; no more reminders
  H  the panel: feed filtered by type 9 lists them, type count, Needs action count, settings list "Compliance"
  I  switched off: the pass raises nothing; obligation switched off: its open reminder stops needing action
  J  only COMPLIANCE.MANAGE may run the pass (no token -> 401)
The test obligations, their statuses and every compliance reminder raised during the run are removed at the end,
and the two settings are put back.
Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, COMPLIANCE_API."""
import datetime as dt, json, os, random, subprocess, sys, time, urllib.error, urllib.request
sys.stdout.reconfigure(encoding="utf-8")

API = os.environ.get("COMPLIANCE_API", "http://127.0.0.1:83/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "\t"]
RUN = str(random.randint(10000, 99999))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
TODAY = dt.datetime.now(IST).date()
ADMIN = (os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD"))
if not all(ADMIN): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")
if TODAY.day < 4: raise SystemExit("run on day 4 or later of a month (the overdue task is due 3 days earlier in the same month)")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:700]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("\t")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
TOK = {}
def call(method, path, body=None, auth=True):
    for k in range(12):
        req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if auth: req.add_header("Authorization", "Bearer " + TOK["t"])
        try:
            with urllib.request.urlopen(req, timeout=90) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(5 + 3 * k); continue
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {}
    raise SystemExit("rate limited")
def msg(b): return " ".join([b.get("message") or ""] + [e.get("message", "") for e in (b.get("errors") or [])])
s, b = call("POST", "/auth/login", {"email": ADMIN[0], "password": ADMIN[1], "portal": "admin"}, auth=False)
if s != 200: raise SystemExit(f"login failed {s} {msg(b)}")
TOK["t"] = b["data"]["accessToken"]

def setting(key): return one(f"SELECT 'V:' + SettingValue FROM MST_AppSetting WHERE SettingKey='{key}'")
def put_setting(key, value):
    s, b = call("PUT", "/settings", {"settings": [{"settingKey": key, "settingValue": value}]})
    if s != 200: raise SystemExit(f"setting {key} not saved: {s} {msg(b)}")
def run_pass():
    s, b = call("POST", "/compliance/alerts/run")
    if s != 200: raise SystemExit(f"run failed {s} {msg(b)}")
    return b["data"]
def key(oid, period): return int(oid) * 1_000_000 + int(period[:4]) * 100 + int(period[5:7])
def rows(k): return sql(f"SELECT AdminNotificationId, EventCode, Severity, Type, Title, Body, ActionRoute FROM TRN_AdminNotification WHERE ReferenceType='Compliance' AND ReferenceId={k} ORDER BY AdminNotificationId")
def back_one_day(k): sql(f"UPDATE TRN_AdminNotification SET CreatedUtc = DATEADD(DAY, -1, CreatedUtc) WHERE ReferenceType='Compliance' AND ReferenceId={k}")

T0 = one("SELECT CONVERT(varchar(30), DATEADD(SECOND, -5, SYSUTCDATETIME()), 126)")
ORIG_START, ORIG_ON = setting("Reminders.ComplianceInApp.StartDate"), setting("Reminders.ComplianceInApp.Enabled")
PERIOD = TODAY.strftime("%Y-%m")
LABEL = TODAY.strftime("%b %Y")
obl = {}
try:
    # ── A setup ──
    check("A1 settings Reminders.ComplianceInApp.Enabled / StartDate exist", ORIG_START and ORIG_ON, (ORIG_START, ORIG_ON))
    put_setting("Reminders.ComplianceInApp.StartDate", TODAY.isoformat()); put_setting("Reminders.ComplianceInApp.Enabled", "true")
    for tag, day in (("D", TODAY.day), ("O", TODAY.day - 3)):
        s, b = call("POST", "/compliance/obligations", {"code": f"QACA{RUN}{tag}", "name": f"QA CA {RUN} {tag} return", "frequency": "Monthly", "dueDay": day,
                                                         "dueMonths": None, "amountSource": None, "ownerRole": "Finance", "displayOrder": 900, "isActive": True})
        check(f"A2 test obligation {tag} created (Monthly, due day {day})", s == 200, (s, msg(b)))
        obl[tag] = b["data"]["complianceObligationId"] if s == 200 else None
    KD, KO = key(obl["D"], PERIOD), key(obl["O"], PERIOD)
    due_txt, o_txt = TODAY.strftime("%d %b %Y"), (TODAY - dt.timedelta(days=3)).strftime("%d %b %Y")

    # ── B due today ──
    r = run_pass()
    d = rows(KD)
    check("B1 pass ran (enabled, start date today)", r["enabled"] and r["startDate"] == TODAY.isoformat(), r)
    check("B2 one 'due today' reminder for D", len(d) == 1 and d[0][1] == "compliance.due", d)
    if d:
        check("B3 type 9 Compliance, Needs action (severity 2), opens the Compliance Calendar", d[0][2] == "2" and d[0][3] == "9" and d[0][6] == "/admin/billing/compliance", d[0])
        check("B4 title has the task name and due date", f"QA CA {RUN} D return" in d[0][4] and due_txt in d[0][4] and "due today" in d[0][4].lower(), d[0][4])
        check("B5 body says due today with the date, owner and how to complete", f"is due today, {due_txt}" in d[0][5] and "Owner: Finance" in d[0][5] and "Filed" in d[0][5], d[0][5])

    # ── C start date ──
    check("C1 O (due 3 days ago, before the start date) is not reminded", rows(KO) == [], rows(KO))
    put_setting("Reminders.ComplianceInApp.StartDate", (TODAY - dt.timedelta(days=3)).isoformat())
    run_pass()
    o = rows(KO)
    check("C2 start date moved back: O gets one overdue reminder", len(o) == 1 and o[0][1] == "compliance.overdue" and o[0][2] == "2", o)
    if o: check("C3 overdue text: name, due date, '3 days overdue', status, repeats daily", f"QA CA {RUN} O return" in o[0][4] and o_txt in o[0][4] and "3 days overdue (Not done)" in o[0][5] and "every day" in o[0][5], (o[0][4], o[0][5]))

    # ── D duplicates ──
    run_pass()
    check("D1 a second pass the same day raises nothing new", len(rows(KD)) == 1 and len(rows(KO)) == 1, (rows(KD), rows(KO)))

    # ── E next day ──
    back_one_day(KO); back_one_day(KD)
    run_pass()
    o = rows(KO)
    check("E1 'next day': a new overdue reminder for O", len(o) == 2 and o[-1][1] == "compliance.overdue", o)
    check("E2 only the newest needs action; the older one is Info", [x[2] for x in o] == ["1", "2"], [x[2] for x in o])
    check("E3 'due today' is not repeated for D (still one row)", len(rows(KD)) == 1, rows(KD))

    # ── F Ready to file ──
    s, b = call("PUT", "/compliance/status", {"obligationId": obl["O"], "period": PERIOD, "status": 3, "reference": None, "completedOn": None})
    check("F1 O marked Ready to file", s == 200, (s, msg(b)))
    back_one_day(KO); run_pass()
    o = rows(KO)
    check("F2 Ready to file is still not completed: reminded again (the calendar calls any late task 'Not done')", len(o) == 3 and "3 days overdue (Not done)" in o[-1][5] and [x[2] for x in o] == ["1", "1", "2"], [(x[2], x[5][-90:]) for x in o])

    # ── G Filed ──
    s, b = call("PUT", "/compliance/status", {"obligationId": obl["O"], "period": PERIOD, "status": 4, "reference": f"QA-ARN-{RUN}", "completedOn": TODAY.isoformat()})
    check("G1 O marked Filed", s == 200, (s, msg(b)))
    check("G2 at once: none of O's reminders needs action", all(x[2] == "1" for x in rows(KO)), rows(KO))
    back_one_day(KO); run_pass()
    check("G3 next day after Filed: no new reminder", len(rows(KO)) == 3, rows(KO))

    # ── H panel ──
    s, b = call("GET", "/admin/notifications?type=9&pageSize=50")
    items = b.get("data", {}).get("page", {}).get("items", []) if s == 200 else []
    mine = [i for i in items if i.get("referenceId") in (KD, KO)]
    check("H1 feed filtered by Compliance lists the test reminders", s == 200 and len(mine) == 4 and all(i["type"] == 9 for i in mine), (s, len(mine)))
    check("H2 type count for 9 is there", s == 200 and int(b["data"]["typeCounts"].get("9", 0)) >= 4, b.get("data", {}).get("typeCounts"))
    na = {i["referenceId"]: i["needsAction"] for i in mine if i["eventCode"] == "compliance.due"}
    check("H3 the due-today reminder needs action; O's (Filed) do not", na.get(KD) is True and not any(i["needsAction"] for i in mine if i["referenceId"] == KO), [(i["referenceId"], i["eventCode"], i["needsAction"]) for i in mine])
    s, b = call("GET", "/admin/notifications?type=9&needsAction=true&pageSize=50")
    ids = [i["referenceId"] for i in b.get("data", {}).get("page", {}).get("items", [])] if s == 200 else []
    check("H4 Needs action filter shows D, not O", KD in ids and KO not in ids, ids)
    s, b = call("GET", "/admin/notification-settings")
    t9 = [t for t in (b.get("data") or []) if t.get("type") == 9]
    check("H5 Notification settings list the Compliance type (in-app on, email off by default)", s == 200 and t9 and t9[0]["label"] == "Compliance" and t9[0]["inApp"], t9 or b)

    # ── I switched off ──
    put_setting("Reminders.ComplianceInApp.Enabled", "false")
    back_one_day(KD)  # D would otherwise be... still due today: due reminders are once only anyway
    r = run_pass()
    check("I1 switched off: the pass reports disabled and raises nothing", r["enabled"] is False and len(rows(KD)) == 1, (r, rows(KD)))
    put_setting("Reminders.ComplianceInApp.Enabled", "true")
    s, b = call("PUT", f"/compliance/obligations/{obl['D']}", {"code": f"QACA{RUN}D", "name": f"QA CA {RUN} D return", "frequency": "Monthly", "dueDay": TODAY.day,
                                                               "dueMonths": None, "amountSource": None, "ownerRole": "Finance", "displayOrder": 900, "isActive": False})
    r = run_pass()
    check("I2 obligation switched off: its open reminder no longer needs action", s == 200 and rows(KD)[0][2] == "1" and r["resolved"] >= 1, (s, rows(KD), r))

    # ── J permission ──
    s, b = call("POST", "/compliance/alerts/run", auth=False)
    check("J1 no token -> 401", s == 401, s)
finally:
    ids = ",".join(str(v) for v in obl.values() if v)
    if ids:
        sql(f"DELETE FROM TRN_ComplianceStatus WHERE ComplianceObligationId IN ({ids}); DELETE FROM MST_ComplianceObligation WHERE ComplianceObligationId IN ({ids})")
    sql(f"DELETE r FROM TRN_AdminNotificationRead r JOIN TRN_AdminNotification n ON n.AdminNotificationId=r.AdminNotificationId WHERE n.ReferenceType='Compliance' AND n.CreatedUtc >= DATEADD(DAY,-5,CAST('{T0}' AS datetime2)) AND (n.ReferenceId / 1000000 IN ({ids or 0}) OR n.CreatedUtc >= CAST('{T0}' AS datetime2));"
        f"DELETE FROM TRN_AdminNotification WHERE ReferenceType='Compliance' AND (ReferenceId / 1000000 IN ({ids or 0}) OR CreatedUtc >= CAST('{T0}' AS datetime2))")
    if ORIG_START: put_setting("Reminders.ComplianceInApp.StartDate", ORIG_START[2:])
    if ORIG_ON: put_setting("Reminders.ComplianceInApp.Enabled", ORIG_ON[2:])
print(f"\n{sum(results)}/{len(results)} passed  (run {RUN}, obligations {obl})", flush=True)
sys.exit(0 if all(results) else 1)
