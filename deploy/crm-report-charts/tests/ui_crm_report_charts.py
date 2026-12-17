"""crm-report-charts kit: headless Chrome check of CRM > CRM Reports, LOCAL Dev only.

Site = REGALIS_WEB_BASE (default http://localhost:8080; its API = REGALIS_API_BASE, default :81). A temporary ADMIN
owns five test leads with fixed November 2026 dates (same plan as the e2e); the page is filtered to that owner so the
numbers are exact. Screenshots: SHOTS_DIR. Leads and sign-ins are removed at the end.
"""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("PYLIB"): sys.path.insert(0, os.environ["PYLIB"])
import websocket
from qa_accounts import TempStaff, admin_signin, api, one, q, sql
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB_BASE", "http://localhost:8080")
CHROME = r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
RUN = str(random.randint(10000, 99999))
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


staff = TempStaff(RUN)
proc, ws, LEADS = None, None, []
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, OWNER = admin_signin(staff)
    opt = api("GET", "/crm/options", token=TOK)[1]["data"]
    src = {x["code"]: x["sourceId"] for x in opt["sources"]}
    lost_reason = opt["lostReasons"][0]["lostReasonId"]
    plan = [("L1", "PHONE", "2026-11-03 10:00", None, None), ("L2", "PHONE", "2026-11-04 10:00", "2026-11-20 10:00", None),
            ("L3", "PHONE", "2026-11-10 10:00", None, "2026-11-12 10:00"), ("L4", "PHONE", "2026-10-28 10:00", "2026-11-05 10:00", None),
            ("L5", "EMAIL", "2026-11-25 10:00", None, None)]
    for i, (tag, code, created, won, lost) in enumerate(plan):
        s, b = api("POST", "/crm/leads", {"sourceId": src[code], "name": f"QA CRC UI {tag} {RUN}", "mobile": f"+91 8{RUN}{i}222", "assignTo": "me"}, token=TOK)
        d0 = b.get("data") or {}
        lid = d0.get("leadId") or (d0.get("row") or {}).get("leadId")
        if not lid: raise SystemExit(f"lead {tag}: {s} {b}")
        LEADS.append(int(lid))
        sets = [f"CreatedDate=DATEADD(MINUTE,-330,'{created}')", f"OwnerUserId={OWNER}"]
        if won: sets.append(f"ConvertedUtc=DATEADD(MINUTE,-330,'{won}')")
        if lost: sets += [f"ClosedUtc=DATEADD(MINUTE,-330,'{lost}')", f"LostReasonId={lost_reason}"]
        sql(f"UPDATE TRN_CrmLead SET {', '.join(sets)} WHERE LeadId={lid}")

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-crc-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    ERRORS = []

    def note(m):
        if m.get("method") == "Runtime.exceptionThrown":
            ERRORS.append(m["params"]["exceptionDetails"].get("exception", {}).get("description") or m["params"]["exceptionDetails"].get("text"))

    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", {})
            note(r)

    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: note(json.loads(ws.recv()))
            except Exception: pass
        ws.settimeout(60)

    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
    def text(): return (js("document.body.innerText") or "").replace("\u00a0", " ")
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    def click(sel, txt, exact=True):
        cond = f"e.textContent.trim()==={json.dumps(txt)}" if exact else f"e.textContent.trim().includes({json.dumps(txt)})"
        return js(f"(() => {{ const el=[...document.querySelectorAll({json.dumps(sel)})].find(e=>{cond} && !e.disabled); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
    SET = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))};"
           "const F=document.querySelector('[data-testid=add-customer-form]');const by=n=>F.querySelector('[name='+n+']');")
    def fill(vals, phone):
        return js("(() => {" + SET + "const v=" + json.dumps(vals) + ";for(const k in v){const el=by(k);if(!el) return 'missing '+k;setv(el,v[k]);}"
                  "setv(F.querySelector('input[type=tel]')," + json.dumps(phone) + ");return true})()")
    def toasts(): return js("[...document.querySelectorAll('.toast-container .toast')].map(t=>t.className+' :: '+t.innerText).join(' | ')") or ""
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def signin(email, pw):
        js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
        js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
           + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        return wait_for("location.pathname.startsWith('/admin') && !location.pathname.includes('login')", 20)

    SETV = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
            "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))};"
            "const R=document.querySelector('[data-testid=crm-report-filters]');")
    def set_filter(sel, v):
        r = js("(() => {" + SETV + f"const el=R.querySelector({json.dumps(sel)});if(!el) return 'missing';setv(el,{json.dumps(v)});return true}})()")
        drain(1.5)
        return r
    def legend(): return (js("document.querySelector('[data-testid=crm-trend-legend]')?.innerText") or "").replace("\n", " ")
    def tip(): return (js("document.querySelector('[data-testid=crm-trend-tip]')?.innerText") or "").replace("\n", " ")
    def hover_point(i, n):
        r = js("(() => {const s=document.querySelector('[data-testid=crm-trend-chart]');const b=s.getBoundingClientRect();return [b.left,b.top,b.width,b.height,+s.dataset.plotLeft,+s.dataset.plotWidth]})()")
        px = r[0] + r[4] + (i * r[5] / (n - 1) if n > 1 else r[5] / 2)
        send("Input.dispatchMouseEvent", type="mouseMoved", x=px, y=r[1] + r[3] / 2)
        drain(0.5)

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))
    go("/admin/crm/reports", 5)
    wait_for("!!document.querySelector('[data-testid=crm-trend-chart]')", 20)
    labels = js("[...document.querySelectorAll('[data-testid=crm-report-filters] .field__label, [data-testid=crm-report-filters] label')].map(l=>l.textContent.trim())") or []
    check("filters: From, To, Source, Owner in one row", all(any(l.startswith(x) for l in labels) for x in ("From", "To", "Source", "Owner")), labels)
    check("'Leads over time' card with the chart, above the tables",
          bool(js("(() => {const h=[...document.querySelectorAll('.card__title')].map(t=>t.textContent);return h[0]==='Leads over time' && h.includes('Which source actually brings paying customers')})()")),
          js("[...document.querySelectorAll('.card__title')].map(t=>t.textContent)"))
    check("default 90 days: Auto picks week", "Auto (week)" in (js("document.querySelector('[aria-label=\\'Time step\\']').innerText") or ""), js("document.querySelector('[aria-label=\\'Time step\\']')?.innerText"))
    shot("crc-01-default")

    # Filter to the test owner and November
    set_filter("input[type=date]", "2026-11-01")
    js("(() => {" + SETV + "setv(R.querySelectorAll('input[type=date]')[1],'2026-11-30');return true})()"); drain(1.5)
    check("Owner filter lists the test owner", set_filter("select[name=ownerId]", str(OWNER)) is True)
    wait_for("(document.querySelector('[data-testid=crm-trend-legend]')?.innerText||'').includes('4')", 10)
    lg = legend()
    check("legend totals for November, test owner: New 4, Won 2, Lost 1", "New 4" in lg and "Won 2" in lg and "Lost 1" in lg, lg)
    check("30 days: Auto picks day", "Auto (day)" in (js("document.querySelector('[aria-label=\\'Time step\\']').innerText") or ""))
    check("three 2px lines drawn", js("[...document.querySelectorAll('[data-testid=crm-trend-chart] path[data-series]')].map(p=>p.getAttribute('stroke-width')).join()") == "2,2,2")
    check("lines are smooth curves (cubic segments)", js("[...document.querySelectorAll('[data-testid=crm-trend-chart] path[data-series]')].every(p=>p.getAttribute('d').includes('C'))") is True)
    check("a data point on every day for every line (30 x 3 dots)", js("document.querySelectorAll('[data-testid=crm-trend-chart] circle').length") == 90, js("document.querySelectorAll('[data-testid=crm-trend-chart] circle').length"))
    titles = js("[...document.querySelectorAll('[data-testid=crm-trend-chart] > text')].map(t=>t.textContent)") or []
    check("axis titles: 'Number of leads' (Y) and 'Day' (X)", "Number of leads" in titles and "Day" in titles, titles)
    lowest = js("(() => {const s=document.querySelector('[data-testid=crm-trend-chart]');const base=Math.max(...[...s.querySelectorAll('circle')].map(c=>+c.getAttribute('cy')));return [...s.querySelectorAll('path[data-series]')].every(p=>{const b=p.getBBox();return b.y+b.height<=base+0.5})})()")
    check("no curve dips below the zero line", lowest is True, lowest)
    hover_point(2, 30)
    t = tip()
    shot("crc-02-hover-3-nov")
    check("hover on 3 Nov: tooltip names the day and shows 1 New, 0 Won, 0 Lost", "Tue 3 Nov 2026" in t and "1 New" in t and "0 Won" in t and "0 Lost" in t, t)
    hover_point(19, 30)
    check("hover on 20 Nov: 1 Won", "Fri 20 Nov 2026" in tip() and "1 Won" in tip(), tip())
    send("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5); drain(0.4)
    check("tooltip goes when the pointer leaves", tip() == "", tip())
    js("document.querySelector('[data-testid=crm-trend-chart]').focus(); true"); drain(0.4)
    check("keyboard: focusing the chart reads the last day", "Mon 30 Nov 2026" in tip(), tip())
    send("Input.dispatchKeyEvent", type="keyDown", key="Home", code="Home", windowsVirtualKeyCode=36); drain(0.4)
    check("keyboard: Home -> 1 Nov", "Sun 1 Nov 2026" in tip(), tip())
    send("Input.dispatchKeyEvent", type="keyDown", key="ArrowRight", code="ArrowRight", windowsVirtualKeyCode=39); drain(0.4)
    send("Input.dispatchKeyEvent", type="keyDown", key="ArrowRight", code="ArrowRight", windowsVirtualKeyCode=39); drain(0.4)
    check("keyboard: Right x2 -> 3 Nov", "Tue 3 Nov 2026" in tip(), tip())
    js("document.activeElement.blur(); true"); drain(0.3)

    click("button", "Week"); drain(2)
    check("Week: 6 points (1 Nov and 30 Nov are partial weeks)", js("document.querySelectorAll('[data-testid=crm-trend-chart] circle').length") == 18, js("document.querySelectorAll('[data-testid=crm-trend-chart] circle').length"))
    click("button", "Show table"); drain(1)
    rows = js("[...document.querySelectorAll('[data-testid=crm-trend-table] tbody tr')].map(r=>r.innerText.replace(/\\t/g,' | '))") or []
    shot("crc-03-week-table")
    check("table view: 6 weeks, the week of 2 Nov has New 2, Won 1", len(rows) == 6 and rows[1].startswith("2 – 8 Nov 2026") and "| 2 | 1 | 0" in rows[1], rows)
    click("button", "Show chart"); drain(0.8)
    click("button", "Month"); drain(2)
    hover_point(0, 1)
    check("Month: one point, November 2026, 4 / 2 / 1", "November 2026" in tip() and "4 New" in tip() and "2 Won" in tip(), tip())
    send("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5); drain(0.3)
    click("button", "Auto (day)") or click("button", "Auto", exact=False); drain(2)

    # Source filter changes chart and tables
    set_filter("select[name=sourceId]", str(src["EMAIL"]))
    wait_for("(document.querySelector('[data-testid=crm-trend-legend]')?.innerText||'').includes('New\\n1') || (document.querySelector('[data-testid=crm-trend-legend]')?.innerText||'').includes('New 1')", 10)
    lg = legend()
    check("Source = Email: New 1, Won 0, Lost 0", "New 1" in lg and "Won 0" in lg and "Lost 0" in lg, lg)
    srcrows = js("(() => {const c=[...document.querySelectorAll('.card')].find(c=>c.querySelector('.card__title')?.textContent==='Which source actually brings paying customers');return c?[...c.querySelectorAll('tbody tr')].map(r=>r.cells[0].textContent+'|'+r.cells[1].textContent):[]})()")
    check("the Sources table follows the filters: only Email, 1 lead", srcrows == ["Email|1"], srcrows)
    owners = js("(() => {const c=[...document.querySelectorAll('.card')].find(c=>c.querySelector('.card__title')?.textContent==='Owner performance');return c?[...c.querySelectorAll('tbody tr')].map(r=>r.cells[0].textContent+'|'+r.cells[1].textContent):[]})()")
    check("the Owner table follows the filters: one row, 1 lead", owners == [f"QA CRC Admin {RUN}|1"], owners)
    check("funnel note explains the Owner filter and website visits", "Website visits belong to no owner" in text())
    shot("crc-04-source-email")
    set_filter("select[name=sourceId]", "")

    viewport(390); drain(1.5)
    check("390 px: no page-wide horizontal scroll", no_hscroll(), js("document.documentElement.scrollWidth"))
    shot("crc-05-390")
    viewport(1366); drain(1)
    js("document.documentElement.setAttribute('data-theme','dark'); true"); drain(0.8)
    hover_point(2, 30)
    shot("crc-06-dark")
    check("dark mode: lines use the dark chart tokens", js("getComputedStyle(document.querySelector('[data-testid=crm-trend-chart] path[data-series=newLeads]')).stroke") == "rgb(173, 136, 36)",
          js("getComputedStyle(document.querySelector('[data-testid=crm-trend-chart] path[data-series=newLeads]')).stroke"))
    js("document.documentElement.removeAttribute('data-theme'); true")
    set_filter("input[type=date]", "2026-12-01")
    js("(() => {" + SETV + "setv(R.querySelectorAll('input[type=date]')[1],'2026-12-10');return true})()"); drain(2)
    check("a period with none of the owner's leads: 'No leads created, won or lost in this period.'", "No leads created, won or lost in this period." in text())
    check("no uncaught script errors", not ERRORS, ERRORS[:3])
finally:
    ids = f"SELECT LeadId FROM TRN_CrmLead WHERE Name LIKE {q('QA CRC UI L_ %')} OR LeadId IN ({','.join(str(x) for x in LEADS) or '0'})"
    try:
        sql(f"""DELETE FROM TRN_CrmLeadActivity WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmFollowUp WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLeadConsent WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmNotification WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLead WHERE LeadId IN ({ids});""")
    except BaseException as e:
        print("cleanup stopped:", e)
    n = staff.remove()
    try:
        if ws: ws.close()
    finally:
        if proc: proc.kill()
    print(f"\ncleanup: test leads deleted; {n} temporary sign-ins soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
