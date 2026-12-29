"""crm-visitor-email kit: headless Chrome check, LOCAL Dev only.

Site = REGALIS_WEB_BASE (default http://localhost:8080; its API = REGALIS_API_BASE, default :81).
A temporary customer opens the sign-in page in a fresh browser (the tracker counts it as an anonymous visitor),
signs in, and the tracker links the visitor to the account. A temporary admin then signs in on the same browser
on a fresh browser profile (new visitor cookie; staff are recorded too since 22 Dec) and opens CRM > Website Visitors: the row shows the customer's email, the pop-up too.
Temporary accounts are soft-deleted and the test visitor rows deleted at the end. Screenshots: SHOTS_DIR.
The API ignores "HeadlessChrome" as a bot, so the user agent is overridden.
"""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("PYLIB"): sys.path.insert(0, os.environ["PYLIB"])
import websocket
from qa_accounts import TempStaff, admin_signin, api, make_customer, one, q, sql
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB_BASE", "http://localhost:8080")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
RUN = str(random.randint(10000, 99999))
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


staff = TempStaff(RUN)
proc, ws, KEYS = None, None, []
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    CID, C_EMAIL, C_PW = make_customer(staff, "ui1", f"QA CVE UI Customer {RUN}")
    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-cve-{RUN}",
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

    def set_inputs(email, pw):
        return js("(() => {const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
                  f"const e=document.querySelector('input[type=email]')||document.querySelector('input[name=email]');const p=document.querySelector('input[type=password]');if(!e||!p) return 'no fields';"
                  f"setv(e,{json.dumps(email)});setv(p,{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
    def cookie_key(): return js("(document.cookie.match(/(?:^|; )rg_vid=([^;]+)/)||[])[1]||null")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)
    viewport(1366)

    # ---- the customer: anonymous visit, then sign in ------------------------------------------------
    go("/login", 4)
    key = cookie_key()
    if key: KEYS.append(key)
    check("anonymous visit on /login: the tracker set its visitor cookie and the row exists", bool(key) and one(f"SELECT COUNT(*) FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}") == "1", key)
    check("before sign-in: no account on the visitor", one(f"SELECT ISNULL(CONVERT(varchar(20),UserId),'~') FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}") == "~")
    r = set_inputs(C_EMAIL, C_PW)
    ok = wait_for("!location.pathname.startsWith('/login')", 20)
    shot("cve-01-customer-signed-in")
    check("customer signs in on the sign-in page", r is True and ok, (r, js("location.pathname"), (js("document.body.innerText") or "")[:300]))
    linked = False
    for _ in range(20):
        if one(f"SELECT ISNULL(CONVERT(varchar(20),UserId),'~') FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}") == str(CID): linked = True; break
        drain(0.5)
    check("after sign-in the tracker linked the visitor to the customer (UserId)", linked)
    pages = one(f"SELECT PageViewCount FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}")
    go("/", 3)
    check("signed-in pages are still not tracked (page count unchanged)", one(f"SELECT PageViewCount FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}") == pages)

    # ---- the admin, same browser after clearing the visitor cookie (a different visitor) --------------
    js("document.cookie='rg_vid=; Max-Age=0; path=/'; true")
    js("localStorage.clear(); sessionStorage.clear(); true"); go("/login", 4)  # a new anonymous visitor
    check("admin signed in (visitor cookie cleared)", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))
    drain(2)
    akey = cookie_key()
    if akey: KEYS.append(akey)
    check("the customer's visitor row still has the customer", one(f"SELECT ISNULL(CONVERT(varchar(20),UserId),'~') FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}") == str(CID))
    alinked = False
    for _ in range(20):
        if akey and one(f"SELECT ISNULL(CONVERT(varchar(20),UserId),'~') FROM TRN_CrmVisitor WHERE VisitorKey={q(akey)}") == str(ADMIN_ID): alinked = True; break
        drain(0.5)
    check("staff sign-in is recorded: the admin's visitor row has the admin account (22 Dec rule)", alinked, akey)
    vid = one(f"SELECT VisitorId FROM TRN_CrmVisitor WHERE VisitorKey={q(key or '')}")
    go("/admin/crm/visitors", 5)
    wait_for("document.querySelectorAll('table.crm-table tbody tr').length > 0", 15)
    heads = js("[...document.querySelectorAll('table.crm-table thead th')].map(t=>t.textContent.trim())") or []
    i = heads.index("Visitor") if "Visitor" in heads else -1  # the sources table comes first on the page
    check("Website Visitors: 'Email' column after 'Visitor'", i >= 0 and heads[i:i + 3] == ["Visitor", "Email", "First seen"], heads)
    cells = js(f"(() => {{const r=[...document.querySelectorAll('table.crm-table tbody tr')].find(r=>r.cells[0].textContent.trim()==='V-{vid}');return r?[...r.cells].map(c=>c.innerText.trim()):null}})()")
    shot("cve-02-visitors-email")
    check("the customer's row shows the email and 'signed in'", cells and C_EMAIL in cells[1] and "signed in" in cells[1], cells)
    check("its enquiry column reads 'Not yet' (known, has not enquired)", cells and cells[-1] in ("Not yet",) or (cells and cells[-1].startswith("Not yet")), cells)
    anon = js("(() => {const r=[...document.querySelectorAll('table.crm-table tbody tr')].find(r=>r.cells[1].innerText.trim()==='—');return r?[...r.cells].map(c=>c.innerText.trim()):null})()")
    check("an anonymous row shows '—' and 'Anonymous'", anon is None or (anon[1] == "—" and anon[-1] in ("Anonymous",) or (anon and anon[-1].startswith("Not yet — visit"))), anon)
    js(f"(() => {{const r=[...document.querySelectorAll('table.crm-table tbody tr')].find(r=>r.cells[0].textContent.trim()==='V-{vid}');r.cells[0].click();return true}})()")
    wait_for("!!document.querySelector('.modal')", 10); drain(1)
    modal = js("document.querySelector('.modal')?.innerText || ''") or ""
    shot("cve-03-visitor-popup")
    check("visitor pop-up shows Email with 'signed in'", "Email" in modal and C_EMAIL in modal and "(signed in)" in modal, modal[:400])
    js("document.querySelector('.modal button[aria-label]')?.click(); true"); drain(0.6)
    viewport(390); drain(1.2)
    check("390 px: no page-wide horizontal scroll (the table scrolls inside its box)", no_hscroll())
    shot("cve-04-visitors-390")
    viewport(1366)
    check("no uncaught script errors", not ERRORS, ERRORS[:3])
finally:
    try:
        keys = ",".join(q(k) for k in KEYS) or "N''"
        sql(f"DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitorId FROM TRN_CrmVisitor WHERE VisitorKey IN ({keys});"
            "DELETE FROM TRN_CrmPageView WHERE VisitorId IN (SELECT id FROM @v); DELETE FROM TRN_CrmWhatsAppRef WHERE VisitorId IN (SELECT id FROM @v);"
            "DELETE FROM TRN_CrmVisitor WHERE VisitorId IN (SELECT id FROM @v);")
    except BaseException as e:
        print("cleanup stopped:", e)
    n = staff.remove()
    try:
        if ws: ws.close()
    finally:
        if proc: proc.kill()
    print(f"\ncleanup: {len(KEYS)} test visitor rows deleted; {n} temporary sign-ins soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
