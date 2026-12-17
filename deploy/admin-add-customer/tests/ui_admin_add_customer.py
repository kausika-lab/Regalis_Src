"""admin-add-customer kit (30 Nov 2026): headless Chrome checks, LOCAL stack only.
http://localhost:8080 -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev; mail to the SMTP sink on
127.0.0.1:2525 (stops first if nothing answers there).

Admin -> Customers (1366 px): the "Add New Customer" button is in the page header; the dialog opens; an empty submit
shows an inline message under every required field and sends nothing; an email that already belongs to a customer
shows the server's duplicate message under Email; corrected, the customer is created: success toast, the new
customer's page opens with the entered details, the list finds it. 390 px: the dialog fits (no page-wide horizontal
scroll), the button is reachable. A MANAGER (CUSTOMER.VIEW, no CUSTOMER.CREATE) sees the list without the button.
No uncaught script errors.

Creates customers qa-aac-ui-<run>-*@example.test; removes them at the end (DELETE /users/{id}, soft delete).
Sign-ins: see qa_accounts.py (REGALIS_ADMIN_* or temporary staff accounts, soft-deleted at the end).
Env: PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/admin-add-customer/evidence, not committed)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB_BASE", "http://localhost:8080")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
RUN = str(random.randint(10000, 99999))
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


def mobile_digits(): return "9" + str(random.randint(100000000, 999999999))


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
CREATED, TOK, proc, ws = [], None, None, None
NEW_EMAIL = f"qa-aac-ui-{RUN}-new@example.test"
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, _ = admin_signin(staff)
    _, MGR_EMAIL, MGR_PW = staff.make("mgr", "MANAGER", f"QA AAC Manager {RUN}")
    # An existing customer whose email the form will try first (duplicate).
    s, b = api("POST", "/customers", {"fullName": f"QA AAC UI {RUN} existing", "email": f"qa-aac-ui-{RUN}-old@example.test",
                                      "mobileNumber": "+91" + mobile_digits(), "companyName": None, "addressLine1": "1 Old Street", "addressLine2": "Old Area",
                                      "city": "Bengaluru", "state": "Karnataka", "country": "India", "postalCode": "560002",
                                      "dateOfBirth": "1985-01-01", "gender": 1}, token=TOK)
    if s != 201: raise SystemExit(f"setup customer: {s} {b}")
    OLD = b["data"]; CREATED.append(OLD["userId"])

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-aac-{RUN}",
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

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))

    # ---- button and dialog --------------------------------------------------------------------------------
    go("/admin/customers", 4)
    wait_for("!!document.querySelector('.page-header__actions [data-testid=add-customer]')", 15)
    check("1366: 'Add New Customer' button in the page header",
          js("document.querySelector('.page-header__actions [data-testid=add-customer]')?.textContent.trim()") == "Add New Customer")
    check("1366: the list still shows customers", (js("document.querySelectorAll('table tbody tr').length") or 0) > 0)
    shot("aac-01-list-1366")
    click("button", "Add New Customer")
    check("dialog opens, titled 'Add New Customer'", wait_for("document.querySelector('.modal .modal__title')?.textContent==='Add New Customer'", 10))
    labels = js("[...document.querySelectorAll('[data-testid=add-customer-form] .field__label')].map(l=>l.textContent.trim())") or []
    # 16 Dec 2026: only name, email and mobile are required.
    want = ["Full name *", "Email *", "Mobile *", "Company (optional)", "Date of birth (optional)", "Gender (optional)", "Address line 1 (optional)",
            "Address line 2 (optional)", "Postal code (optional)", "City (optional)", "State (optional)", "Country (optional)",
            "GST number (optional)", "Home location (optional)"]
    check("dialog: the registration fields, only name / email / mobile starred", [l.replace("\u00a0", " ") for l in labels] == want, labels)
    check("dialog: says no email is sent and how the customer signs in", "No email is sent" in (js("document.querySelector('.modal').innerText") or "") and "Forgot password" in (js("document.querySelector('.modal').innerText") or ""))
    locs = js("[...document.querySelector('[data-testid=add-customer-form] [name=defaultLocationId]').options].length") or 0
    check("dialog: home locations listed", locs > 1, locs)

    n_before = one("SELECT COUNT(*) FROM MST_User")
    click(".modal button", "Add customer"); drain(1.2)
    errs = js("[...document.querySelectorAll('[data-testid=add-customer-form] .field__error')].map(e=>e.textContent)") or []
    shot("aac-02-empty-submit")
    check("empty submit: inline messages under name, email and mobile only", len(errs) == 3 and "Name is required." in errs, errs)
    check("empty submit: nothing sent / created", one("SELECT COUNT(*) FROM MST_User") == n_before)

    # ---- duplicate email from the server -----------------------------------------------------------------
    vals = {"fullName": f"QA AAC UI {RUN} new", "email": OLD["email"], "companyName": f"QA AAC UI Co {RUN}", "dateOfBirth": "1992-03-04", "gender": "1",
            "addressLine1": "22 New Street", "addressLine2": "New Layout", "postalCode": "560003", "city": "Bengaluru", "state": "Karnataka",
            "country": "India", "gstin": "29abcde1234f1z5"}
    phone = mobile_digits()
    check("form filled", fill(vals, phone) is True)
    drain(0.5)
    check("typing clears the messages", (js("document.querySelectorAll('[data-testid=add-customer-form] .field__error').length") or 0) == 0,
          js("[...document.querySelectorAll('[data-testid=add-customer-form] .field__error')].map(e=>e.textContent)"))
    click(".modal button", "Add customer")
    wait_for("!!document.querySelector('[data-testid=add-customer-form] [name=email]')?.getAttribute('aria-invalid')?.includes('true')", 15)
    em = js("document.querySelector('[data-testid=add-customer-form] [name=email]').closest('.field').querySelector('.field__error')?.textContent || ''") or ""
    shot("aac-03-duplicate-email")
    check("existing customer's email: the server's message shows under Email", "already belongs to customer" in em and f"#{OLD['userId']}" in em, em)
    check("existing email: dialog stays open, nothing created", bool(js("!!document.querySelector('[data-testid=add-customer-form]')")) and one("SELECT COUNT(*) FROM MST_User") == n_before)

    # ---- 390 px ------------------------------------------------------------------------------------------
    viewport(390); drain(1.2)
    shot("aac-04-dialog-390")
    check("390: dialog fits, no page-wide horizontal scroll", no_hscroll())
    check("390: dialog within the screen width", (js("document.querySelector('.modal').getBoundingClientRect().right") or 999) <= 391)
    viewport(1366); drain(0.8)

    # ---- create -------------------------------------------------------------------------------------------
    js("(() => {" + SET + f"setv(by('email'),{json.dumps(NEW_EMAIL)});return true}})()")
    drain(0.4)
    click(".modal button", "Add customer")
    wait_for("location.pathname.match(/^\\/admin\\/customers\\/\\d+$/) !== null", 20)
    drain(2.5)
    path = js("location.pathname") or ""
    new_id = one(f"SELECT UserId FROM MST_User WHERE Email={q(NEW_EMAIL)} AND IsDeleted=0")
    if new_id: CREATED.append(int(new_id))
    t = toasts()
    shot("aac-05-created-detail")
    check("created: success toast says no email was sent", "toast--success" in t and "No email was sent" in t, t)
    check("created: the new customer's page opens", bool(new_id) and path == f"/admin/customers/{new_id}", (path, new_id))
    body = text()
    check("created: page shows the details entered", f"QA AAC UI {RUN} new" in body and NEW_EMAIL in body and "29ABCDE1234F1Z5" in body and "22 New Street" in body, body[:600])
    row = sql(f"SELECT UserType, MobileNumber, Gender, Gstin FROM MST_User WHERE UserId={new_id or 0}")
    check("DB: a customer with +91 mobile, gender, GSTIN", bool(row) and row[0] == ["1", "+91" + phone, "1", "29ABCDE1234F1Z5"], row)
    go("/admin/customers", 3)
    js("(() => {const i=document.querySelector('input[type=search]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(i," + json.dumps(NEW_EMAIL) + ");i.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
    drain(2.5)
    rows = js("[...document.querySelectorAll('table tbody tr')].map(r=>r.innerText)") or []
    check("list: search finds the new customer", len(rows) == 1 and NEW_EMAIL in rows[0], rows)
    viewport(390); drain(1.2)
    check("390: list page, no page-wide horizontal scroll; button visible",
          no_hscroll() and bool(js("(()=>{const b=document.querySelector('[data-testid=add-customer]');if(!b)return false;const r=b.getBoundingClientRect();return r.width>0&&r.right<=391})()")))
    shot("aac-06-list-390")
    viewport(1366)

    # ---- only name, email and mobile (16 Dec 2026) --------------------------------------------------------
    BARE_EMAIL = f"qa-aac-ui-{RUN}-bare@example.test"
    go("/admin/customers", 3)
    click("button", "Add New Customer")
    wait_for("!!document.querySelector('[data-testid=add-customer-form]')", 10)
    bare_phone = mobile_digits()
    check("bare: name, email and mobile filled", fill({"fullName": f"QA AAC UI {RUN} bare", "email": BARE_EMAIL}, bare_phone) is True)
    drain(0.4)
    click(".modal button", "Add customer")
    wait_for("location.pathname.match(/^\\/admin\\/customers\\/\\d+$/) !== null", 20)
    drain(2.0)
    bare_id = one(f"SELECT UserId FROM MST_User WHERE Email={q(BARE_EMAIL)} AND IsDeleted=0")
    if bare_id: CREATED.append(int(bare_id))
    shot("aac-06b-bare-created")
    check("bare: created and its page opens", bool(bare_id) and js("location.pathname") == f"/admin/customers/{bare_id}", (js("location.pathname"), bare_id, toasts()))
    row = sql(f"SELECT ISNULL(CONVERT(varchar(10),DateOfBirth),'~'), ISNULL(CONVERT(varchar(3),Gender),'~'), ISNULL(AddressLine1,'~'), ISNULL(PostalCode,'~'),"
              f" ISNULL(City,'~'), ISNULL(State,'~'), ISNULL(Country,'~') FROM MST_User WHERE UserId={bare_id or 0}")
    check("bare: DB has no date of birth, gender, address, PIN, city, state, country", bool(row) and row[0] == ["~"] * 7, row)

    # ---- without CUSTOMER.CREATE ---------------------------------------------------------------------------
    check("manager signed in", signin(MGR_EMAIL, MGR_PW), js("location.pathname"))
    go("/admin/customers", 4)
    wait_for("document.querySelectorAll('table tbody tr').length > 0", 15)
    check("manager: list shows, no 'Add New Customer' button",
          (js("document.querySelectorAll('table tbody tr').length") or 0) > 0 and not js("!!document.querySelector('[data-testid=add-customer]')") and "Add New Customer" not in text())
    shot("aac-07-manager-no-button")
    check("no uncaught script errors", not ERRORS, ERRORS[:3])
finally:
    left = []
    for cid in CREATED:
        s, _ = api("DELETE", f"/users/{cid}", token=TOK)
        if not (200 <= s < 300): left.append(f"customer {cid} not deleted ({s})")
    try:
        for r in sql(f"SELECT UserId, Email FROM MST_User WHERE Email LIKE {q(f'qa-aac-ui-{RUN}-%')} AND IsDeleted=0"):
            left.append(f"customer {r[0]} {r[1]}")
    except BaseException as e:
        left.append(f"check stopped: {e}")
    n = staff.remove()
    try:
        if ws: ws.close()
    finally:
        if proc: proc.kill()
    print(f"\ncleanup: {len(CREATED)} test customers deleted (soft); {n} temporary staff sign-ins soft-deleted")
    print("Test data left active in Dev (run " + RUN + "): " + (", ".join(left) if left else "none"))

print(f"\n{sum(results)}/{len(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if results and all(results) else 1)
