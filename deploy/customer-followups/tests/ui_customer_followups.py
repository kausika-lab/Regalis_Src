"""customer-followups kit (16 Dec 2026): headless Chrome checks, LOCAL stack only (1366 px and 390 px).
UI_BASE (default http://localhost:8083: a copy of frontend/ with apply.mjs run, serve_frontend.py with
API_PORT=83) -> the kit's API, Dev DB RegalisWorkSpace_Dev.

  1  Admin > Customers: each row has View, Ledger, Follow-ups in that order; Follow-ups opens
     CRM > Follow-ups with ?customer=<id>
  2  the customer is chosen: name, email, mobile, status; the lead they came from is shown as history
  3  Add follow-up from the screen: it is pending, stored for the customer, and its card is on the board
     (Next 7 days) marked as a customer
  4  Done: outcome chip + note -> it moves to Done with the outcome
  5  Back to Customers: the list comes back with the same search (kept for the tab)
  6  the profile header has Follow-ups next to Ledger, and it opens the same customer
  7  CRM > Follow-ups from the menu (no ?customer) keeps the customer chosen earlier; Clear shows the picker;
     the picker finds the customer by name and chooses them; Change customer offers the picker again
  8  a customer card on the board chooses its customer
  9  390 px: no page-wide horizontal scroll
No uncaught script errors. Everything made is removed at the end.
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD,
UI_BASE, CFU_API (default http://127.0.0.1:83/api)."""
import base64, datetime as dt, json, os, random, subprocess, sys, tempfile, time, urllib.error, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("UI_BASE", "http://localhost:8083")
API = os.environ.get("CFU_API", "http://127.0.0.1:83/api")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "\t"]
RUN = str(random.randint(10000, 99999))
TAG = "QACFUI" + RUN
NAME = f"{TAG} Arjun"
ADMIN_EMAIL, ADMIN_PW = os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD")
if not (ADMIN_EMAIL and ADMIN_PW): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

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

# A throwaway customer made from a lead, so it has lead history.
s, b = call("GET", "/crm/options"); src = {x["code"]: x["sourceId"] for x in b["data"]["sources"]}
MOB = "8" + RUN + "4321"
s, b = call("POST", "/crm/leads", {"sourceId": src["PHONE"], "name": NAME, "mobile": "+91 " + MOB, "assignTo": "me"})
if s not in (200, 201): raise SystemExit(f"lead failed {s} {b}")
LEAD = b["data"]["row"]["leadId"]; LEADNO = b["data"]["row"]["leadNumber"]
EMAIL = f"{TAG.lower()}@example.test"
s, b = call("POST", f"/crm/leads/{LEAD}/convert", {"email": EMAIL, "customerType": "company", "createCustomer": True, "carryQuotation": False})
if s != 200: raise SystemExit(f"convert failed {s} {b}")
CID = b["data"]["customerId"]

work = tempfile.mkdtemp(prefix="rg-cfui-")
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
        open(path, "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"])); return path
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    def button(txt, scope="document"):
        return f"[...{scope}.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(txt)} && b.offsetParent!==null)"
    def click(txt, scope="document"): return js(f"(() => {{ const b={button(txt, scope)}; if(!b || b.disabled) return false; b.click(); return true }})()")
    def has_button(txt): return bool(js(f"!!{button(txt)}"))
    SET = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const byLabel=(t)=>{const l=[...document.querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t && l.offsetParent!==null);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def text(): return (js("document.body.innerText") or "").replace("\n", " ")
    def section(): return (js("(document.querySelector('[data-testid=cfu-section]')||{}).innerText||''") or "").replace("\n", " ")
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]
    def path(): return js("location.pathname + location.search")

    send("Runtime.enable"); send("Page.enable")
    send("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
    go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    wait_for("!!document.querySelector('input[type=email]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    if not wait_for("!location.pathname.includes('login')", 25): raise SystemExit("admin login failed")

    # 1 Customers list
    go("/admin/customers", 4)
    wait_for("!!document.querySelector('input[aria-label=\"Search customers\"]')", 20)
    js(f"(() => {{{SET} setv(document.querySelector('input[aria-label=\"Search customers\"]'), {json.dumps(TAG)}); return true }})()")
    ok = wait_for(f"[...document.querySelectorAll('tbody tr')].some(r=>r.innerText.includes({json.dumps(NAME)}))", 15)
    row = "[...document.querySelectorAll('tbody tr')].find(r=>r.innerText.includes(" + json.dumps(NAME) + "))"
    labels = js(f"(() => {{ const r={row}; return r ? [...r.querySelectorAll('td.custl-actions-col button')].map(b=>b.textContent.trim()) : null }})()")
    check("1a the row has View, Ledger, Follow-ups in that order", ok and labels == ["View", "Ledger", "Follow-ups"], labels)
    shot("ui-01-customers-row-buttons")
    js(f"(() => {{ const b=[...{row}.querySelectorAll('button')].find(b=>b.textContent.trim()==='Follow-ups'); b.click(); return true }})()")
    ok = wait_for(f"location.pathname==='/admin/crm/follow-ups' && location.search==='?customer={CID}'", 15)
    check("1b Follow-ups opens CRM > Follow-ups with ?customer=<id>", ok, path())

    # 2 the customer is chosen
    ok = wait_for(f"(document.querySelector('[data-testid=cfu-name]')||{{}}).innerText==={json.dumps(NAME)}", 20)
    t = section()
    check("2a the customer is chosen: name, email, mobile, Active", ok and EMAIL in t and MOB[-6:] in t.replace(" ", "") and "Active" in t, t[:400])
    check("2b their old lead shows as history", LEADNO in t and "Before they were a customer" in t, t[-400:])
    check("2c Back to customer / Back to Customers / Change / Clear offered", all(has_button(x) for x in ["Back to customer", "Back to Customers", "Change customer", "Clear"]))
    check("2d the board is still there below it", "Overdue (" in text() and "Next 7 days (" in text())

    # 3 add a follow-up from the screen (default: tomorrow 10:00)
    enabled = f"(() => {{ const b={button('Add follow-up')}; return !!b && !b.disabled }})()"
    for _ in range(3):  # the form may re-render while the page is still settling: type again until Add is enabled
        fill("What to do", f"{TAG} call about renewing")
        if wait_for(enabled, 4): break
    click("Add follow-up")
    ok = wait_for(f"[...document.querySelectorAll('[data-testid=cfu-pending]')].some(e=>e.innerText.includes({json.dumps(TAG + ' call about renewing')}))", 15)
    check("3a it shows as pending", ok, section()[:500])
    check("3b stored for the customer, owner me", one(f"SELECT COUNT(*) FROM TRN_CrmCustomerFollowUp f JOIN MST_User u ON u.UserId=f.OwnerUserId WHERE f.CustomerId={CID} AND u.Email='{ADMIN_EMAIL}' AND f.WhatToDo='{TAG} call about renewing'") == "1")
    ok = wait_for(f"[...document.querySelectorAll('[data-testid=cfu-card]')].some(e=>e.innerText.includes({json.dumps(NAME)}) && e.innerText.includes('Customer'))", 15)
    check("3c its card is on the board, marked Customer", ok)
    check("3d the card sits in Next 7 days", js(f"(() => {{ const c=[...document.querySelectorAll('[data-testid=cfu-card]')].find(e=>e.innerText.includes({json.dumps(NAME)})); const card=c && c.closest('.crm-fu > *'); return card ? card.innerText.split('\\n')[0] : '' }})()").startswith("Next 7 days"))
    shot("ui-02-customer-followups")

    # 4 done
    js("(() => { const li=document.querySelector('[data-testid=cfu-pending]'); [...li.querySelectorAll('button')].find(b=>b.textContent.trim()==='Done').click(); return true })()")
    wait_for("!!document.querySelector('[role=dialog]') || document.body.innerText.includes('What happened?')", 10)
    click("Spoke to them"); fill("Note (optional)", "two more seats")
    shot("ui-03-done-dialog")
    click("Mark as done")
    ok = wait_for("[...document.querySelectorAll('[data-testid=cfu-done]')].some(e=>e.innerText.includes('Spoke to them: two more seats'))", 15)
    check("4a Done: it moves to Done with the outcome", ok, section()[-400:])
    check("4b nothing pending now, the card left the board", wait_for(f"!document.querySelector('[data-testid=cfu-pending]') && ![...document.querySelectorAll('[data-testid=cfu-card]')].some(e=>e.innerText.includes({json.dumps(NAME)}))", 10))

    # 5 back to Customers keeps the search
    click("Back to Customers")
    ok = wait_for("location.pathname==='/admin/customers' && !!document.querySelector('input[aria-label=\"Search customers\"]')", 15)
    check("5a Back to Customers keeps the search", ok and js("document.querySelector('input[aria-label=\"Search customers\"]').value") == TAG, js("document.querySelector('input[aria-label=\"Search customers\"]')?.value"))
    check("5b the list shows the customer again", wait_for(f"[...document.querySelectorAll('tbody tr')].some(r=>r.innerText.includes({json.dumps(NAME)}))", 15))

    # 6 profile header
    go(f"/admin/customers/{CID}", 4)
    wait_for("document.body.innerText.includes('Customer Profile')", 20)
    heads = js("[...document.querySelectorAll('button')].filter(b=>b.offsetParent!==null).map(b=>b.textContent.trim())") or []
    check("6a the profile header has Follow-ups next to Ledger", "Ledger" in heads and "Follow-ups" in heads and heads.index("Follow-ups") == heads.index("Ledger") + 1, heads[:8])
    click("Follow-ups")
    check("6b it opens the same customer", wait_for(f"location.search==='?customer={CID}' && (document.querySelector('[data-testid=cfu-name]')||{{}}).innerText==={json.dumps(NAME)}", 15), path())
    click("Back to customer")
    check("6c Back to customer returns to the profile", wait_for(f"location.pathname==='/admin/customers/{CID}'", 10), path())

    # 7 menu entry keeps the customer; Clear; picker; Change
    go("/admin/crm/follow-ups", 4)
    check("7a from the menu the customer chosen earlier is kept", wait_for(f"location.search==='?customer={CID}' && (document.querySelector('[data-testid=cfu-name]')||{{}}).innerText==={json.dumps(NAME)}", 15), path())
    click("Clear")
    check("7b Clear shows the picker and drops ?customer", wait_for("location.search==='' && !!document.querySelector('.cfu-pick')", 10), path())
    fill("Customer", f"{TAG} Arj")
    ok = wait_for(f"[...document.querySelectorAll('.cfu-pickbtn')].some(b=>b.innerText.includes({json.dumps(NAME)}))", 15)
    check("7c the picker finds the customer by name", ok)
    shot("ui-04-picker")
    js(f"[...document.querySelectorAll('.cfu-pickbtn')].find(b=>b.innerText.includes({json.dumps(NAME)})).click(); true")
    check("7d picking chooses them", wait_for(f"location.search==='?customer={CID}' && (document.querySelector('[data-testid=cfu-name]')||{{}}).innerText==={json.dumps(NAME)}", 15), path())
    click("Change customer")
    check("7e Change customer offers the picker, Cancel goes back", wait_for("!!document.querySelector('.cfu-pick')", 5) and click("Cancel") and wait_for("!!document.querySelector('[data-testid=cfu-name]')", 5))

    # 8 a card chooses its customer
    s, b = call("POST", f"/crm/customer-follow-ups/customers/{CID}", {"dueUtc": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"), "whatToDo": f"{TAG} card test", "kind": "email"})
    click("Clear"); wait_for("!!document.querySelector('.cfu-pick')", 10)
    go("/admin/crm/follow-ups", 4)
    ok = wait_for(f"[...document.querySelectorAll('[data-testid=cfu-card]')].some(e=>e.innerText.includes({json.dumps(TAG + ' card test')}))", 15)
    js(f"(() => {{ const c=[...document.querySelectorAll('[data-testid=cfu-card]')].find(e=>e.innerText.includes({json.dumps(TAG + ' card test')})); c.querySelector('a').click(); return true }})()") if ok else None
    check("8a a customer card on the board chooses its customer", ok and wait_for(f"location.search==='?customer={CID}' && (document.querySelector('[data-testid=cfu-name]')||{{}}).innerText==={json.dumps(NAME)}", 15), path())
    shot("ui-05-board-with-customer")

    # 9 390 px
    send("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True); drain(2)
    wait_for("!!document.querySelector('[data-testid=cfu-name]')", 10)
    check("9a 390 px: no page-wide horizontal scroll", js("document.documentElement.scrollWidth <= window.innerWidth + 1"), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    shot("ui-06-mobile")
    check("10 no uncaught script errors", not exceptions(), exceptions())
finally:
    try:
        sql(f"DELETE FROM TRN_CrmCustomerFollowUp WHERE CustomerId={CID}; DELETE FROM TRN_CrmNotification WHERE Kind='customer.followup.due' AND Body LIKE '{TAG}%';"
            f"DELETE FROM TRN_CrmLeadActivity WHERE LeadId={LEAD}; DELETE FROM TRN_CrmFollowUp WHERE LeadId={LEAD}; DELETE FROM TRN_CrmLeadConsent WHERE LeadId={LEAD};"
            f"DELETE FROM TRN_CrmNotification WHERE LeadId={LEAD}; DELETE FROM TRN_CrmLead WHERE LeadId={LEAD};")
        call("DELETE", f"/users/{CID}")
    except Exception as x: print("tidy-up:", x)
    if ws: ws.close()
    if proc: proc.kill()
print(f"\n{sum(results)}/{len(results)} passed  (run {RUN}, customer {CID})", flush=True)
sys.exit(0 if all(results) else 1)
