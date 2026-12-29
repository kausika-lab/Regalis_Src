"""crm-lead-source-edit kit: headless Chrome check of CRM > one lead > "Where this lead came from" > Edit, LOCAL Dev only.

Site = REGALIS_WEB_BASE (default http://localhost:8080; its API = REGALIS_API_BASE, default :81). A temporary ADMIN
(or REGALIS_ADMIN_*) creates two test leads "QA CLS UI ... <run>"; one is closed as lost for the closed-lead checks.
Screenshots: SHOTS_DIR. Leads and sign-ins are removed at the end.
"""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("PYLIB"): sys.path.insert(0, os.environ["PYLIB"])
import websocket
from qa_accounts import TempStaff, admin_signin, api, one, q, sql, sink_up
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB_BASE", "http://localhost:8080")
CHROME = r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
RUN = str(random.randint(10000, 99999))
TITLE = "Where this lead came from"
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


staff = TempStaff(RUN)
proc, ws, LEADS = None, None, []
print(f"run {RUN}", flush=True)
try:
    if not sink_up():
        raise SystemExit("start the SMTP sink on 127.0.0.1:2525 first (deploy/customer-portal/tests/smtp_sink.py)")
    TOK, ADMIN_EMAIL, ADMIN_PW, OWNER = admin_signin(staff)
    opt = api("GET", "/crm/options", token=TOK)[1]["data"]
    src = {x["code"]: x["sourceId"] for x in opt["sources"]}
    name = {x["sourceId"]: x["name"] for x in opt["sources"]}
    active = sorted(x["name"] for x in opt["sources"] if x["isActive"])

    def new_lead(tag, code, i):
        s, b = api("POST", "/crm/leads", {"sourceId": src[code], "name": f"QA CLS UI {tag} {RUN}", "mobile": f"+91 8{RUN}{i}333",
                                          "assignTo": "me", "allowDuplicate": True}, token=TOK)
        d0 = b.get("data") or {}
        lid = d0.get("leadId") or (d0.get("row") or {}).get("leadId")
        if not lid: raise SystemExit(f"lead {tag}: {s} {b}")
        LEADS.append(int(lid)); return int(lid)

    L1 = new_lead("L1", "PHONE", 1)
    L2 = new_lead("L2", "EMAIL", 2)
    s, b = api("POST", f"/crm/leads/{L2}/lose", {"lostReasonId": opt["lostReasons"][0]["lostReasonId"]}, token=TOK)
    if s != 200: raise SystemExit(f"lose L2: {s} {b}")

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-cls-{RUN}",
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
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def toasts(): return js("[...document.querySelectorAll('[class*=toast]')].map(t=>t.innerText).join(' | ')") or ""
    def signin(email, pw):
        js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
        js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
           + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        return wait_for("location.pathname.startsWith('/admin') && !location.pathname.includes('login')", 20)

    CARD = ("(() => [...document.querySelectorAll('section.card')].find(s => s.querySelector('.card__title')?.textContent.trim()===" + json.dumps(TITLE) + "))()")
    def card_info():
        return js("(() => { const c=" + CARD + "; if(!c) return null; const h=c.querySelector('header.card__header'); const btns=[...h.querySelectorAll('button')];"
                  "const b=btns.find(x=>x.textContent.trim()==='Edit'); const hr=h.getBoundingClientRect(); const br=b?b.getBoundingClientRect():null; const tr=h.querySelector('.card__title').getBoundingClientRect();"
                  "return {inHeader: !!b, labels: btns.map(x=>x.textContent.trim()), ghost: b? b.className : '', right: br? Math.round(hr.right-br.right):null, topOk: br? (br.top>=hr.top-1 && br.bottom<=hr.bottom+1):false,"
                  "rightOfTitle: br? br.left>=tr.right : false, sameRow: br? Math.abs((br.top+br.bottom)/2-(tr.top+tr.bottom)/2)<12 : false,"
                  "body: c.querySelector('.card__body').innerText, firstDt: c.querySelector('.card__body dt')?.textContent, src: c.querySelector('[data-crm=lead-source]')?.innerText } })()")
    def about_edit_class():
        return js("(() => { const c=[...document.querySelectorAll('section.card')].find(s => s.querySelector('.card__title')?.textContent.trim()==='About this lead'); const b=c&&[...c.querySelectorAll('header.card__header button')].find(x=>x.textContent.trim()==='Edit'); return b? b.className : null })()")
    def open_lead(lid):
        go(f"/admin/crm/leads/{lid}", 3)
        return wait_for(CARD + " != null", 20)
    def click_edit():
        return js("(() => { const c=" + CARD + "; const b=[...c.querySelectorAll('header.card__header button')].find(x=>x.textContent.trim()==='Edit'); if(!b) return false; b.click(); return true })()")
    DLG = "document.querySelector('[role=dialog][aria-label=\"Change lead source\"]')"
    def dlg_state():
        return js("(() => { const d=" + DLG + "; if(!d) return null; const s=d.querySelector('select'); const i=d.querySelector('input'); const save=[...d.querySelectorAll('footer button')].find(x=>x.textContent.trim()==='Save');"
                  "const r=d.getBoundingClientRect(); return {value: s.value, label: s.options[s.selectedIndex]?.text, options: [...s.options].filter(o=>o.value).map(o=>o.text), detail: i.value, max: i.maxLength,"
                  "saveDisabled: save.disabled, text: d.innerText, fits: r.left>=0 && r.right<=window.innerWidth+1, box: [Math.round(r.left), Math.round(r.right), window.innerWidth]} })()")
    SETV = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
            "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))};")
    def dlg_set(source_id=None, detail=None):
        return js("(() => {" + SETV + "const d=" + DLG + ";" + (f"setv(d.querySelector('select'),{json.dumps(str(source_id))});" if source_id is not None else "")
                  + (f"setv(d.querySelector('input'),{json.dumps(detail)});" if detail is not None else "") + "return true})()")
    def dlg_click(label):
        return js("(() => { const d=" + DLG + "; const b=[...d.querySelectorAll('footer button')].find(x=>x.textContent.trim()===" + json.dumps(label) + "); if(!b||b.disabled) return false; b.click(); return true })()")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))

    # 1 open lead, 1366 px
    check("1a lead page shows the 'Where this lead came from' card", open_lead(L1))
    ci = card_info()
    check("1b 'Edit' button sits in that card's header (Card actions slot)", ci and ci["inHeader"] and ci["labels"] == ["Edit"], ci)
    check("1c ... top right: right edge of the header, same row as the title, right of it", ci and ci["right"] is not None and ci["right"] <= 24 and ci["topOk"] and ci["sameRow"] and ci["rightOfTitle"], ci)
    check("1d ... same style as 'About this lead' > Edit (ghost, small)", ci and about_edit_class() and ci["ghost"] == about_edit_class(), (ci and ci["ghost"], about_edit_class()))
    check("1e card shows 'Lead source: Phone call' as its first line", ci and ci["firstDt"] == "Lead source" and ci["src"] == name[src["PHONE"]], ci)
    check("1f hand-entered lead still says 'No website history'", ci and "No website history" in ci["body"], ci and ci["body"])
    check("1g 'Delete this lead on request' stays removed", "Delete this lead on request" not in text())
    shot("cls-1-card-1366")

    # 2 dialog
    click_edit(); wait_for(DLG + " != null", 5)
    st = dlg_state()
    check("2a 'Change lead source' dialog opens with the current source picked", st and st["value"] == str(src["PHONE"]) and st["label"] == name[src["PHONE"]], st)
    check("2b list = every switched-on source", st and sorted(st["options"]) == active, st and st["options"])
    check("2c Save disabled while nothing changed; details max 300; activity-log note", st and st["saveDisabled"] and st["max"] == 300 and "written to the activity log" in st["text"], st)
    shot("cls-2-dialog-1366")
    dlg_click("Cancel"); drain(0.6)
    check("2d Cancel closes without saving", js(DLG + " == null") and card_info()["src"] == name[src["PHONE"]])
    click_edit(); wait_for(DLG + " != null", 5)
    dlg_set(src["WALKIN"], "saw the board outside"); drain(0.3)
    check("2e after a change Save is enabled", dlg_state()["saveDisabled"] is False)
    dlg_click("Save")
    ok = wait_for(DLG + " == null", 10); drain(0.8)
    ci = card_info()
    check("2f saved: dialog closes, toast 'Source changed.'", ok and "Source changed." in toasts(), toasts())
    check("2g card now shows Walk-in with the details", ci and ci["src"].startswith(name[src["WALKIN"]]) and "saw the board outside" in ci["src"], ci and ci["src"])
    t = text()
    check("2h 'About this lead' Source follows; activity count went up", f"Source\n{name[src['WALKIN']]}" in t.replace("\t", "\n") and "Activity (" in t, t[:400])
    check("2i DB: lead source changed, one activity written",
          one(f"SELECT SourceId FROM TRN_CrmLead WHERE LeadId={L1}") == str(src["WALKIN"])
          and one(f"SELECT COUNT(*) FROM TRN_CrmLeadActivity WHERE LeadId={L1} AND Kind=15") == "1")
    shot("cls-3-saved-1366")

    # 3 closed lead
    check("3a closed lead opens", open_lead(L2))
    ci = card_info()
    check("3b closed lead: 'Edit' in the source card is there, 'About this lead' Edit is not (unchanged)", ci and ci["inHeader"] and about_edit_class() is None, (ci, about_edit_class()))
    click_edit(); wait_for(DLG + " != null", 5)
    dlg_set(src["REFERRAL"]); dlg_click("Save"); wait_for(DLG + " == null", 10); drain(0.8)
    check("3c closed lead: source changed to Referral", card_info()["src"].startswith(name[src["REFERRAL"]]) and one(f"SELECT SourceId FROM TRN_CrmLead WHERE LeadId={L2}") == str(src["REFERRAL"]))
    check("3d lead is still closed", one(f"SELECT CASE WHEN ClosedUtc IS NULL THEN 0 ELSE 1 END FROM TRN_CrmLead WHERE LeadId={L2}") == "1")

    # 4 phone width
    viewport(390)
    open_lead(L1); drain(1)
    ci = card_info()
    check("4a 390 px: 'Edit' still in the card header, inside the screen", ci and ci["inHeader"] and ci["topOk"] and js("(() => { const c=" + CARD + "; const b=[...c.querySelectorAll('header button')].find(x=>x.textContent.trim()==='Edit'); const r=b.getBoundingClientRect(); return r.right<=window.innerWidth && r.left>=0 })()"), ci)
    # The lead page is already wider than 390 px before this kit (the page-header buttons, e.g. "Convert to customer",
    # widen it to about 520 px), so a page-wide check would say nothing; check that this card does not overflow itself.
    fit = js("(() => { const c=" + CARD + "; const h=c.querySelector('header'), b=c.querySelector('.card__body'); return [h.scrollWidth<=h.clientWidth+1, b.scrollWidth<=b.clientWidth+1, Math.round(c.getBoundingClientRect().width), Math.round([...document.querySelectorAll('section.card')].find(s => s.querySelector('.card__title')?.textContent.trim()==='About this lead').getBoundingClientRect().width)] })()")
    check("4b 390 px: nothing overflows the source card; it is as wide as 'About this lead'", fit and fit[0] and fit[1] and fit[2] == fit[3], fit)
    js("(() => { const c=" + CARD + "; c.scrollIntoView({block:'start'}); return true })()"); drain(0.4)
    shot("cls-4-card-390")
    click_edit(); wait_for(DLG + " != null", 5); drain(1.5)
    st = dlg_state()
    check("4c 390 px: dialog fits the screen, current source Walk-in, details prefilled", st and st["fits"] and st["value"] == str(src["WALKIN"]) and st["detail"] == "saw the board outside", st)
    shot("cls-5-dialog-390")
    dlg_click("Cancel"); drain(0.6)
    # the same check on the existing "Edit lead details" dialog, for comparison (Modal itself is not changed by this kit)
    js("(() => { const c=[...document.querySelectorAll('section.card')].find(s => s.querySelector('.card__title')?.textContent.trim()==='About this lead'); [...c.querySelectorAll('header button')].find(x=>x.textContent.trim()==='Edit').click(); return true })()")
    drain(1.5)
    print("info: existing 'Edit lead details' dialog at 390 px fits =", js("(() => { const d=document.querySelector('[role=dialog]'); const r=d.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), window.innerWidth] })()"), flush=True)
    shot("cls-6-existing-edit-390")
    check("5 no script errors", not ERRORS, ERRORS[:3])
finally:
    try:
        if ws: ws.close()
    finally:
        if proc: proc.kill()
    ids = f"SELECT LeadId FROM TRN_CrmLead WHERE Name LIKE {q('QA CLS UI L_ ' + RUN)} OR LeadId IN ({','.join(str(x) for x in LEADS) or '0'})"
    try:
        sql(f"""DELETE FROM TRN_CrmLeadActivity WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmFollowUp WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLeadConsent WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmNotification WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLead WHERE LeadId IN ({ids});""")
        left = one(f"SELECT COUNT(*) FROM TRN_CrmLead WHERE Name LIKE {q('QA CLS UI % ' + RUN)}")
    except BaseException as e:
        left = f"cleanup stopped: {e}"
    n = staff.remove()
    print(f"cleanup: test leads deleted ({left} left); {n} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
