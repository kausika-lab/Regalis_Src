"""Headless Chrome smoke checks for the Documents kit, desktop (1366 px) and phone (390 px). LOCAL stack only.

  REGALIS_WEB (default http://localhost:8080) -> API REGALIS_API (default http://127.0.0.1:81/api) with the kit,
  Dev DB with the migration, mail to a local SMTP sink.
Sets up a virtual office customer doc-ui-*@example.test (VO pass inserted by SQL) with one upload waiting, then:
  admin    the four tabs, one customer (accept from the "Waiting for you to check" card), Send a document, Own documents
  customer Documents (amber card, blue VO card, the lists, the sidebar badge), one document
Checks each page renders without a script error and without sideways scrolling. Removes what it created.
Env: PYLIB (websocket-client), SHOTS_DIR, REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD."""
import base64, json, os, random, subprocess, sys, time, urllib.request, urllib.error, uuid
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", "."); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB", "http://localhost:8080")
API = os.environ.get("REGALIS_API", "http://127.0.0.1:81/api")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:200] + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
def api(method, path, token=None, body=None, raw=None, ctype="application/json"):
    req = urllib.request.Request(API + path, data=raw if raw is not None else (json.dumps(body).encode() if body is not None else None), method=method)
    req.add_header("Content-Type", ctype)
    if token: req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
def api_login(email, pw, portal):
    s, b = api("POST", "/auth/login", body={"email": email, "password": pw, "portal": portal})
    if s != 200: raise SystemExit(f"login failed {s} {b}")
    return b["data"]["accessToken"]
def upload(path, token, name, content):
    bnd = uuid.uuid4().hex
    data = f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: application/pdf\r\n\r\n".encode() + content + f"\r\n--{bnd}--\r\n".encode()
    return api("POST", path, token, raw=data, ctype=f"multipart/form-data; boundary={bnd}")

TEST_USERS = "Email LIKE 'doc-ui-%@example.test'"
def purge():
    sql(f"""DECLARE @u TABLE (id bigint); INSERT INTO @u SELECT UserId FROM MST_User WHERE {TEST_USERS};
        DECLARE @d TABLE (id bigint); INSERT INTO @d SELECT CustomerDocumentId FROM TRN_CustomerDocument WHERE CustomerId IN (SELECT id FROM @u);
        DELETE FROM TRN_DocumentAccessLog WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_DocumentEvent WHERE CustomerId IN (SELECT id FROM @u);
        DELETE FROM TRN_DocumentReminder WHERE CustomerId IN (SELECT id FROM @u);
        UPDATE TRN_CustomerDocument SET CurrentVersionId = NULL, AcceptedVersionId = NULL, ReturnForDocumentId = NULL WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_DocumentVersion WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_CustomerDocument WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM MST_DocCustomerPref WHERE CustomerId IN (SELECT id FROM @u);
        DELETE FROM TRN_Notification WHERE UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_CustomerPass WHERE CustomerId IN (SELECT id FROM @u) AND PassNumber LIKE 'DOCUI-%';
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")
    root = os.environ.get("DOC_UPLOAD_ROOT")
    if root:
        import shutil
        for (uid,) in sql(f"SELECT UserId FROM MST_User WHERE {TEST_USERS}"):
            shutil.rmtree(os.path.join(root, "documents", "customers", uid), ignore_errors=True)

purge()
admin_t = api_login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"], "admin")
cust_email, cust_pw = f"doc-ui-c{RUN}@example.test", "DocUi#" + RUN + "x"
s, b = api("POST", "/users", admin_t, {"fullName": "DocUI Asha Founder", "email": cust_email, "mobileNumber": f"+9176{RUN}123", "password": cust_pw, "userType": 1,
                                       "roleIds": [int(one("SELECT RoleId FROM MST_Role WHERE RoleCode='CUSTOMER'"))], "companyName": "DocUI Ventures LLP", "defaultLocationId": 2})
cust_id = b["data"]["userId"]
sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', City='Bengaluru', State='Karnataka', Country='India', PostalCode='560098', AddressLine2='Block A', Gender=2 WHERE UserId={cust_id}")
if one("SELECT COUNT(*) FROM sys.columns WHERE object_id = OBJECT_ID('MST_User') AND name = 'WelcomeShown'") == "1":
    sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId={cust_id}")
plan = one("SELECT TOP 1 PassPlanId FROM MST_PassPlan WHERE PlanCode LIKE 'MEM-VIRTUAL%' ORDER BY PassPlanId")
sql(f"""INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount, Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)
    VALUES ('DOCUI-{RUN}', {cust_id}, {plan}, 2, 2, SYSUTCDATETIME(), DATEADD(day,-3,CAST(SYSUTCDATETIME() AS date)), DATEADD(month,1,CAST(SYSUTCDATETIME() AS date)), 0, 0, 0, 0, 1, SYSUTCDATETIME(), 1, 0, 0, 0)""")
cust_t = api_login(cust_email, cust_pw, "customer")
needed = api("GET", "/portal/documents", cust_t)[1]["data"]["needed"]
first = next(l for l in needed if not l["isSensitive"] and not l["isDeclaration"])
upload(f"/portal/documents/lines/{first['key']}/upload", cust_t, "incorporation.pdf", PDF)

proc = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=9377", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-doc-prof",
                         "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
results = []
try:
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen("http://127.0.0.1:9377/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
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
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
    def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)
    def click_tid(tid): return js(f"(() => {{ const el=document.querySelector('[data-testid=\"{tid}\"]'); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true }})()")
    def text(): return js("document.body.innerText") or ""
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def exceptions(n): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events[n:] if e.get("method") == "Runtime.exceptionThrown"]
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def login(path, email, pw):
        go(path, 3); js("localStorage.clear(); sessionStorage.clear(); true"); go(path, 3)
        js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        drain(6)

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)
    viewport(1366)

    # ---- admin --------------------------------------------------------------------------------------
    login("/admin/login", os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])
    n0 = len(events)
    go("/admin/documents", 5)
    t = text()
    check("admin sidebar has Documents", js("!!document.querySelector('a[href=\"/admin/documents\"]')"), t[:200])
    check("customer list: four tabs and four figures", all(x in t for x in ["Customer documents", "Our own documents", "Required lists", "Settings", "Waiting on us", "Waiting on the customer", "Complete", "Virtual offices on hold"]), t[:600])
    check("the test customer is listed with Check", "DocUI Ventures LLP" in t and js("[...document.querySelectorAll('[data-testid=dc-row]')].some(r=>r.textContent.includes('DocUI Ventures') && r.textContent.includes('Check'))"), t[:800])
    shot("admin_list_desktop")
    go(f"/admin/documents/customer/{cust_id}", 5)
    t = text()
    check("one customer: waiting card, both directions, history", all(x in t for x in ["Waiting for you to check", "Everything they have given us", "Everything we have given them", "History"]), t[:600])
    shot("admin_customer_desktop")
    click_tid("dc-accept"); drain(5)
    shot("admin_after_accept")
    check("accept from the card: the card goes", js("!!document.querySelector('[data-testid=dc-customer]') && !document.querySelector('[data-testid=dc-waiting]')") and one(f"SELECT COUNT(*) FROM TRN_CustomerDocument WHERE CustomerId={cust_id} AND State=3") == "1", text()[:400])
    go(f"/admin/documents/send?customer={cust_id}", 5)
    t = text()
    check("send: customer card says what is held back", "currently held back" in t and "Who it goes to" in t, t[:600])
    click_tid("dc-kind-2"); drain(1)
    check("send: picking the NOC warns about the hold", "not complete" in text(), text()[:600])
    shot("admin_send_desktop")
    for p, must in [("/admin/documents/own", "The register"), ("/admin/documents/lists", "What they must give us"), ("/admin/documents/settings", "Who can see what")]:
        go(p, 4)
        check(f"{p} renders", must in text(), text()[:300])
    shot("admin_settings_desktop")
    check("admin pages: no script errors", not exceptions(n0), exceptions(n0))
    viewport(390)
    for p in ["/admin/documents", f"/admin/documents/customer/{cust_id}", f"/admin/documents/send?customer={cust_id}", "/admin/documents/own", "/admin/documents/lists", "/admin/documents/settings"]:
        go(p, 4)
        check(f"phone: {p} fits (no sideways scroll)", no_hscroll())
    shot("admin_customer_phone")
    viewport(1366)

    # ---- customer -----------------------------------------------------------------------------------
    login("/login", cust_email, cust_pw)
    # the existing "Your booking has started" pop-up (booking-start-end-popup kit) shows once for the new pass
    dismiss = lambda: (js("(() => { const b=[...document.querySelectorAll('.modal button')].find(x=>x.textContent.trim()==='OK'); if(b){b.click();return true} return false })()"), drain(1.5))
    dismiss()
    n1 = len(events)
    go("/documents", 5); dismiss()
    t = text()
    check("customer sidebar: Documents with the amber count", js("!!document.querySelector('a[href=\"/documents\"]')") and js("!!document.querySelector('[data-testid=dc-nav-badge]')"), t[:300])
    check("customer page: amber card, blue VO card, both lists", all(x in t for x in ["still to send us", "chase you more than once a week", "Why a virtual office needs more paperwork", "What we need from you", "What we have sent you", "Held back"]), t[:900])
    check("accepted line shows Accepted with Open and Download", js("[...document.querySelectorAll('[data-testid=dc-line][data-state=\"3\"]')].some(l=>l.textContent.includes('Open') && l.textContent.includes('Download'))"), "")
    shot("customer_documents_desktop")
    js("document.querySelector('[data-testid=dc-line] a').click()"); drain(3)
    check("one document page opens", "Files" in text() and js("location.pathname").startswith("/documents/"), text()[:300])
    go("/portal/documents", 4)
    check("/portal/documents redirects to /documents", js("location.pathname") == "/documents")
    check("customer pages: no script errors", not exceptions(n1), exceptions(n1))
    viewport(390)
    go("/documents", 5); dismiss()
    check("phone: /documents fits (no sideways scroll)", no_hscroll())
    shot("customer_documents_phone")
finally:
    try: proc.kill()
    except Exception: pass
    purge()
print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
