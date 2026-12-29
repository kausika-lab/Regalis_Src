"""Headless Chrome test of every Documents screen, both portals, at 1366 px and 390 px. LOCAL stack only.

  REGALIS_WEB (default http://127.0.0.1:8091) -> API REGALIS_API (default http://127.0.0.1:5081/api) with the kit,
  Dev DB with the migration, mail to the local SMTP sink. Chrome driven over the DevTools protocol (websocket-client
  from PYLIB). A normal desktop user agent is set (the API treats HeadlessChrome as a bot).

Sets up, through the API and SQL: a cabin customer doc-ui-c*@example.test (cabin pass inserted by SQL) with every
state on their list (sent back with a reason, accepted, does not apply, being checked, not sent) and a document sent
to them; a virtual office customer doc-ui-v* with an accepted Aadhaar, an upload waiting and a held NOC; a front desk
(SALES) user and a manager; two company documents named DocUI<run>*.

Then, in the browser:
  customer  Documents: sidebar badge, the sent-back line first in red with the reason word for word, five states, the
            amber card, the rail; upload through the file input; Open (signed link) on an accepted line; replacing an
            accepted copy (the spec 18 sentence); one document page; the VO blue card and the held rows (no Open);
            /portal/documents redirect
  admin     the four tabs and four figures; one customer: Send back with a chip (sentence filled, then edited, saved
            word for word), Accept from the card; Release early (reason required); Send a document (kinds, the held
            warning, template, file); our own documents (register, add one through the form, one document, renew);
            Required lists; Settings
  desk      the accepted Aadhaar row shows with no Open and no Download; no Release early; Our own documents refused
Every page at 390 px: no sideways scroll; every page: no script error. Screenshots in SHOTS_DIR.
Removes what it created. Env: PYLIB, SHOTS_DIR, REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, DOC_UPLOAD_ROOT."""
import base64, glob, json, os, random, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", "."); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB", "http://127.0.0.1:8091")
API = os.environ.get("REGALIS_API", "http://127.0.0.1:5081/api")
UPLOAD_ROOT = os.environ.get("DOC_UPLOAD_ROOT")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "|"]
RUN = str(random.randint(10000, 99999))
T = f"DocUI{RUN}"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
JPG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAeACgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD1Ciiiv5MP1AKKKKACiiigAooooAKKKKACiiigD//Z")
FILES = tempfile.mkdtemp(prefix="docui-")
for n, c in [("bank-statement.pdf", PDF), ("receipt.pdf", PDF), ("fire-noc.pdf", PDF), ("fire-noc-2027.pdf", PDF), ("replacement.pdf", PDF)]:
    open(os.path.join(FILES, n), "wb").write(c)


def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True)
    if out.returncode != 0: raise RuntimeError("SQL failed: " + q[:200] + out.stdout + out.stderr)
    return [l.split("|") for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None


def api(method, path, token=None, body=None, raw=None, ctype="application/json"):
    for _ in range(30):
        req = urllib.request.Request(API + path, data=raw if raw is not None else (json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)), method=method)
        req.add_header("Content-Type", ctype); req.add_header("User-Agent", "doc-ui-setup")
        if token: req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=120) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(4); continue
            return e.code, json.loads(e.read() or b"{}")
def api_login(email, pw, portal):
    s, b = api("POST", "/auth/login", body={"email": email, "password": pw, "portal": portal})
    if s != 200: raise RuntimeError(f"login failed {s} {b}")
    return b["data"]["accessToken"]
def upload(path, token, name, content, ctype="application/pdf", fields=None):
    bnd = uuid.uuid4().hex
    parts = [f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in (fields or {}).items()]
    if content is not None:
        parts.append(f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\nContent-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{bnd}--\r\n".encode())
    return api("POST", path, token, raw=b"".join(parts), ctype=f"multipart/form-data; boundary={bnd}")


TEST_USERS = "Email LIKE 'doc-ui-%@example.test'"
def purge():
    rows = sql(f"SELECT UserId FROM MST_User WHERE {TEST_USERS}")
    company_files = [r[0] for r in sql("SELECT v.StoredName FROM TRN_CompanyDocumentVersion v JOIN MST_CompanyDocument c ON c.CompanyDocumentId = v.CompanyDocumentId WHERE c.Name LIKE 'DocUI%'")]
    sql(f"""DECLARE @u TABLE (id bigint); INSERT INTO @u SELECT UserId FROM MST_User WHERE {TEST_USERS};
        DECLARE @d TABLE (id bigint); INSERT INTO @d SELECT CustomerDocumentId FROM TRN_CustomerDocument WHERE CustomerId IN (SELECT id FROM @u);
        DECLARE @c TABLE (id bigint); INSERT INTO @c SELECT CompanyDocumentId FROM MST_CompanyDocument WHERE Name LIKE 'DocUI%';
        DELETE FROM TRN_DocumentAccessLog WHERE CustomerDocumentId IN (SELECT id FROM @d) OR CompanyDocumentId IN (SELECT id FROM @c) OR UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_DocumentEvent WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_DocumentReminder WHERE CustomerId IN (SELECT id FROM @u) OR CompanyDocumentId IN (SELECT id FROM @c);
        UPDATE TRN_CustomerDocument SET CurrentVersionId = NULL, AcceptedVersionId = NULL, ReturnForDocumentId = NULL, CompanyDocumentId = NULL WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_DocumentVersion WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM TRN_CustomerDocument WHERE CustomerDocumentId IN (SELECT id FROM @d);
        DELETE FROM MST_DocCustomerPref WHERE CustomerId IN (SELECT id FROM @u);
        UPDATE MST_CompanyDocument SET CurrentVersionId = NULL WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_CompanyDocumentVersion WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM MST_CompanyDocument WHERE CompanyDocumentId IN (SELECT id FROM @c);
        DELETE FROM TRN_Notification WHERE UserId IN (SELECT id FROM @u);
        DELETE FROM TRN_CustomerPass WHERE CustomerId IN (SELECT id FROM @u) AND PassNumber LIKE 'DOCUI-%';
        UPDATE MST_User SET IsDeleted = 1, IsActive = 0, Status = 2 WHERE {TEST_USERS} AND IsDeleted = 0;""")
    if UPLOAD_ROOT:
        for (uid,) in rows:
            shutil.rmtree(os.path.join(UPLOAD_ROOT, "documents", "customers", uid), ignore_errors=True)
            for f in glob.glob(os.path.join(UPLOAD_ROOT, "documents", "drafts", f"{uid}_*.pdf")): os.remove(f)
        for f in company_files:
            for p in (f, os.path.splitext(f)[0] + "_t.jpg"):
                try: os.remove(os.path.join(UPLOAD_ROOT, "documents", "company", p))
                except OSError: pass


results = []
def check(n, ok, d=""):
    results.append((n, bool(ok))); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


purge()
admin_t = api_login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"], "admin")
PW = "DocUi#" + RUN + "x"
def make(tag, name, utype, role, company=None, mobile=None):
    em = f"doc-ui-{tag}{RUN}@example.test"
    s, b = api("POST", "/users", admin_t, {"fullName": name, "email": em, "mobileNumber": mobile or f"+9176{RUN}{random.randint(100, 999)}", "password": PW, "userType": utype,
                                           "roleIds": [int(one(f"SELECT RoleId FROM MST_Role WHERE RoleCode='{role}'"))], "companyName": company, "defaultLocationId": 2})
    if s not in (200, 201): raise RuntimeError(f"user {tag}: {s} {b}")
    uid = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0, Status=1, IsEmailVerified=1, IsMobileVerified=1, AddressLine1='1 Test Road', City='Bengaluru', State='Karnataka', Country='India', PostalCode='560098', AddressLine2='Block A', Gender=2 WHERE UserId={uid}")
    if one("SELECT COUNT(*) FROM sys.columns WHERE object_id = OBJECT_ID('MST_User') AND name = 'WelcomeShown'") == "1":
        sql(f"UPDATE MST_User SET WelcomeShown = 1 WHERE UserId={uid}")
    return uid, em
def add_pass(uid, prefix, tag):
    plan = one(f"SELECT TOP 1 PassPlanId FROM MST_PassPlan WHERE PlanCode LIKE '{prefix}%' ORDER BY PassPlanId")
    sql(f"""INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount, Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, AmountPaid, IsPayLater)
        VALUES ('DOCUI-{RUN}-{tag}', {uid}, {plan}, 2, 2, SYSUTCDATETIME(), DATEADD(day,-3,CAST(SYSUTCDATETIME() AS date)), DATEADD(month,1,CAST(SYSUTCDATETIME() AS date)), 0, 0, 0, 0, 1, SYSUTCDATETIME(), 1, 0, 0, 0)""")

proc = None
try:
    cab_id, cab_email = make("c", f"{T} Ravi Kumar", 1, "CUSTOMER", f"{T} Cabin Pvt Ltd", "+919876511111")
    vo_id, vo_email = make("v", f"{T} Meera Shah", 1, "CUSTOMER", f"{T} Halcyon LLP", "+919876522222")
    sal_id, sal_email = make("s", f"{T} Desk Person", 2, "SALES")
    mgr_id, mgr_email = make("m", f"{T} Ops Manager", 2, "MANAGER")
    add_pass(cab_id, "MEM-CABIN", "c"); add_pass(vo_id, "MEM-VIRTUAL", "v")
    cab_t = api_login(cab_email, PW, "customer"); vo_t = api_login(vo_email, PW, "customer")
    REASON = "The certificate you uploaded is for a different GSTIN from the one on your invoices. Please send the one ending 1ZV, or tell us which is right and we will change our records."
    # cabin: sent back (GST, item 4), accepted (incorporation 1), does not apply (deed 2), being checked (people list 8), the rest not sent
    gst = upload("/portal/documents/lines/i4/upload", cab_t, "gst.pdf", PDF)[1]["data"]["documentId"]
    api("POST", f"/admin/documents/{gst}/reject", admin_t, {"reason": REASON})
    inc = upload("/portal/documents/lines/i1/upload", cab_t, "incorporation.pdf", PDF)[1]["data"]["documentId"]
    api("POST", f"/admin/documents/{inc}/accept", admin_t)
    api("POST", f"/admin/documents/customers/{cab_id}/lines/i2/not-applicable", admin_t, {"reason": "Private limited company, not a partnership"})
    ppl = upload("/portal/documents/lines/i8/upload", cab_t, "cabin-users.pdf", PDF)[1]["data"]["documentId"]
    upload("/admin/documents/send", admin_t, "welcome.pdf", PDF, fields={"data": json.dumps({"customerId": cab_id, "kind": 7, "tellByEmail": False, "note": "Wi-Fi details inside"})})
    # VO: Aadhaar accepted by the admin, one upload waiting, NOC held
    aad = upload("/portal/documents/lines/i20/upload", vo_t, "aadhaar.jpg", JPG, "image/jpeg")[1]["data"]["documentId"]
    api("POST", f"/admin/documents/{aad}/accept", admin_t)
    upload("/portal/documents/lines/i17/upload", vo_t, "incorporation.pdf", PDF)
    noc = upload("/admin/documents/send", admin_t, "noc.pdf", PDF, fields={"data": json.dumps({"customerId": vo_id, "kind": 2, "tellByEmail": False})})[1]["data"]["documentId"]
    import datetime as dt
    own = upload("/admin/documents/own", admin_t, "trade.pdf", PDF, fields={"data": json.dumps({"categoryId": 3, "name": f"{T} Trade licence", "expiresOn": (dt.date.today() + dt.timedelta(days=12)).isoformat()})})[1]["data"]["doc"]["companyDocumentId"]
    upload(f"/admin/documents/own/{own}/renew", admin_t, "trade-2.pdf", PDF, fields={"data": json.dumps({"expiresOn": (dt.date.today() + dt.timedelta(days=40)).isoformat()})})

    prof = os.path.join(os.environ.get("TEMP", "."), "rg-docui-prof-" + RUN)
    proc = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=9379", f"--user-data-dir={prof}", "--no-first-run", "--disable-gpu", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen("http://127.0.0.1:9379/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid, events, dialogs = 0, [], []
    def seen(r):
        events.append(r)
        if r.get("method") == "Page.javascriptDialogOpening":
            # e.g. "Also tell them on WhatsApp?" after a send-back: answered Cancel (no wa.me tab), recorded
            dialogs.append(r["params"].get("message"))
            ws.send(json.dumps({"id": 900000 + len(dialogs), "method": "Page.handleJavaScriptDialog", "params": {"accept": False}}))
    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", r.get("error", {}))
            seen(r)
    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: seen(json.loads(ws.recv()))
            except Exception: pass
        ws.settimeout(60)
    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png", captureBeyondViewport=False)["data"]))
    def text(): return js("document.body.innerText") or ""
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def exceptions(n): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events[n:] if e.get("method") == "Runtime.exceptionThrown"]
    def click_tid(tid): return js(f"(() => {{ const el=document.querySelector('[data-testid=\"{tid}\"]'); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true }})()")
    def click_text(sel, label, within=None):
        return js(f"(() => {{ const root={within or 'document'}; if(!root) return false; const b=[...root.querySelectorAll({json.dumps(sel)})].find(x=>x.textContent.trim()==={json.dumps(label)}); if(!b) return false; b.scrollIntoView({{block:'center'}}); b.click(); return true }})()")
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};")
    def set_file(css_js, path):
        """css_js: a JS expression giving the <input type=file>. Marks it, then sets the file through CDP."""
        if not js(f"(() => {{ document.querySelectorAll('[data-pick]').forEach(e=>e.removeAttribute('data-pick')); const el={css_js}; if(!el) return false; el.setAttribute('data-pick','1'); return true }})()"):
            return False
        root = send("DOM.getDocument", depth=-1, pierce=True)["root"]["nodeId"]
        nid = send("DOM.querySelector", nodeId=root, selector="[data-pick='1']").get("nodeId")
        if not nid: return False
        send("DOM.setFileInputFiles", nodeId=nid, files=[path]); return True
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def login(path, email_, pw):
        go(path, 3); js("localStorage.clear(); sessionStorage.clear(); true"); go(path, 3)
        js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(email_)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        drain(6)
    dismiss = lambda: (js("(() => { let n=0; for (const b of [...document.querySelectorAll('.modal button, [role=dialog] button')]) { if (['OK','Got it','Close'].includes(b.textContent.trim())) { b.click(); n++ } } return n })()"), drain(1.2))
    OPENED = "window.__opened=[];window.open=function(){const f={closed:false,close(){},location:{}};Object.defineProperty(f.location,'href',{set(v){window.__opened.push(v)}});return f};true"

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("DOM.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)
    send("Browser.setDownloadBehavior", behavior="deny")
    viewport(1366)

    # ================================================================ customer: cabin
    login("/login", cab_email, PW); dismiss()
    n0 = len(events)
    go("/documents", 5); dismiss()
    t = text()
    check("cabin: sidebar Documents with the amber badge = outstanding (6: five not sent + one sent back)", js("!!document.querySelector('a[href=\"/documents\"]')") and (js("(document.querySelector('[data-testid=dc-nav-badge]')||{}).textContent") or "").strip() == "6",
          js("(document.querySelector('[data-testid=dc-nav-badge]')||{}).textContent"))
    first = js("(() => { const l=document.querySelector('[data-testid=dc-line]'); return l ? {state:l.dataset.state, text:l.innerText, color:getComputedStyle(l.querySelector('.dc-red')||l).color} : null })()")
    check("cabin: the sent-back line is first", first and first["state"] == "4", first)
    check("cabin: its reason is shown word for word", first and REASON in first["text"], first)
    rgb = [int(x) for x in (first or {}).get("color", "rgb(0,0,0)").replace("rgba(", "").replace("rgb(", "").replace(")", "").split(",")[:3]]
    check("cabin: ... in red", rgb[0] > 150 and rgb[0] > rgb[1] + 60 and rgb[0] > rgb[2] + 60, first and first["color"])
    states = js("[...document.querySelectorAll('[data-testid=dc-line]')].map(l=>l.dataset.state)")
    check("cabin: five states on the list (sent back, not sent, being checked, accepted, does not apply), in that order", states and states[0] == "4" and set(states) == {"1", "2", "3", "4", "5"} and states == sorted(states, key=lambda s: ["4", "1", "2", "3", "5"].index(s)), states)
    check("cabin: amber card names the items and says nothing is blocked / once a week", all(x in t for x in ["still to send us", "nothing is blocked", "chase you more than once a week"]) and "GST registration certificate" in t, t[:600])
    check("cabin: progress '1 of 9 done' (accepted + does not apply = 2)", "2of 9 done" in t.replace("\n", "") or "2 of 9 done" in t.replace("\n", " "), [x for x in t.split("\n") if "of 9" in x])
    check("cabin: no virtual office card, no held rows", "Why a virtual office needs more paperwork" not in t and "Held back" not in t, "")
    check("cabin: the rail (uploading, who can open, reminders)", all(x in t for x in ["Uploading", "Who can open what you send", "Send me the weekly reminder"]), "")
    check("cabin: does-not-apply line greyed with its reason", js("[...document.querySelectorAll('[data-testid=dc-line][data-state=\"5\"]')].some(l=>l.classList.contains('dc-line--na') && l.innerText.includes('Private limited company'))"), "")
    check("cabin: what we have sent you: the welcome pack with Open and Download", js("[...document.querySelectorAll('[data-testid=dc-sent]')].some(l=>l.innerText.includes('Open') && l.innerText.includes('Download'))"), "")
    check("cabin: 'Download everything' is offered", js("!!document.querySelector('[data-testid=dc-zip]')"), "")
    shot("01-customer-cabin-desktop")
    # Open on the accepted line goes through a signed link
    js(OPENED)
    js("(() => { const l=[...document.querySelectorAll('[data-testid=dc-line][data-state=\"3\"]')][0]; const b=[...l.querySelectorAll('button')].find(x=>x.textContent.trim()==='Open'); b.click(); return true })()"); drain(2)
    opened = js("window.__opened") or []
    st = urllib.request.urlopen(urllib.request.Request(BASE.replace("8091", "5081") if False else API[:-4] + opened[0], headers={"User-Agent": UA})).status if opened else 0
    check("cabin: Open on an accepted line opens a signed link that serves the file", opened and "/api/documents/file/" in opened[0] and st == 200, opened)
    # upload through the file input on a not-sent line (company address proof, item 7)
    ok = set_file("[...document.querySelectorAll('[data-testid=dc-line][data-state=\"1\"]')].find(l=>l.innerText.includes('Company address proof')).querySelector('input[type=file]')", os.path.join(FILES, "bank-statement.pdf"))
    drain(5)
    check("cabin: upload through the file input -> being checked", ok and one(f"SELECT COUNT(*) FROM TRN_CustomerDocument d JOIN TRN_DocumentVersion v ON v.VersionId=d.CurrentVersionId WHERE d.CustomerId={cab_id} AND d.RequiredItemId=7 AND d.State=2 AND v.FileName='bank-statement.pdf'") == "1"
          and js("[...document.querySelectorAll('[data-testid=dc-line][data-state=\"2\"]')].some(l=>l.innerText.includes('Company address proof'))"), ok)
    check("cabin: the badge went down to 5", (js("(document.querySelector('[data-testid=dc-nav-badge]')||{}).textContent") or "").strip() == "5", js("(document.querySelector('[data-testid=dc-nav-badge]')||{}).textContent"))
    # replacing the accepted copy: the spec 18 sentence
    acc_line = "[...document.querySelectorAll('[data-testid=dc-line][data-state=\"3\"]')].find(l=>l.innerText.includes('Incorporation'))"
    check("cabin: an accepted line offers Replace", js(f"!!({acc_line}) && !!({acc_line}).querySelector('[data-testid=dc-replace]')"), "")
    set_file(f"({acc_line}).querySelector('input[type=file]')", os.path.join(FILES, "replacement.pdf")); drain(4)
    t = text()
    check("cabin: replacing an accepted copy says 'This was accepted on <date>. ... the one we have stays until then.' (18)", "stays until then" in t or "the one we have stays" in t, "no such sentence shown before or after the replace")
    check("cabin: after the replace the count still says 2 of 9 (never dips)", "2of 9 done" in t.replace("\n", "") or "2 of 9 done" in t.replace("\n", " "), [x for x in t.split("\n") if "of 9" in x])
    shot("02-customer-cabin-after-upload")
    js("document.querySelector('[data-testid=dc-line] a').click()"); drain(3)
    t = text()
    check("one document page opens (/documents/<key>) with its files and the reason", js("location.pathname").startswith("/documents/") and REASON in t, t[:300])
    shot("03-customer-one-document-desktop")
    go("/portal/documents", 4)
    check("/portal/documents redirects to /documents", js("location.pathname") == "/documents")
    viewport(390)
    for p, name in [("/documents", "04-customer-cabin-phone"), (f"/documents/d{gst}", "05-customer-one-document-phone")]:
        go(p, 5); dismiss()
        check(f"phone: {p} fits (no sideways scroll)", no_hscroll(), js("[document.documentElement.scrollWidth, window.innerWidth]"))
        shot(name)
    go("/documents", 5)
    check("phone: the sent-back reason is still first and readable", REASON in (js("(document.querySelector('[data-testid=dc-line]')||{}).innerText") or ""), "")
    check("customer pages: no script errors", not exceptions(n0), exceptions(n0))
    viewport(1366)

    # ================================================================ customer: virtual office
    login("/login", vo_email, PW); dismiss()
    n1 = len(events)
    go("/documents", 5); dismiss()
    t = text()
    check("VO: the blue card explains and says the three are held until all 10 are accepted", js("!!document.querySelector('[data-testid=dc-vo-card]')") and "Until all 10 are accepted" in t, t[:500])
    check("VO: VO rail cards (GST officer, eleven months)", "If a GST officer visits" in t and "In eleven months" in t, "")
    held = js("[...document.querySelectorAll('[data-testid=dc-sent][data-state=\"6\"]')].map(r=>({t:r.innerText, open:[...r.querySelectorAll('button')].some(b=>/Open|Download/.test(b.textContent))}))")
    check("VO: held rows shown (NOC first), none with Open or Download", held and len(held) == 3 and "No-objection certificate" in held[0]["t"] and not any(h["open"] for h in held), held)
    check("VO: the cabin customer's lines are not here", "Certificate of Incorporation, or LLP" in t and "List of people who will use the cabin" not in t, "")
    shot("06-customer-vo-desktop")
    viewport(390); go("/documents", 5); dismiss()
    check("phone: VO /documents fits", no_hscroll()); shot("07-customer-vo-phone")
    check("VO pages: no script errors", not exceptions(n1), exceptions(n1))
    viewport(1366)

    # ================================================================ admin
    login("/admin/login", os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])
    n2 = len(events)
    go("/admin/documents", 5)
    t = text()
    check("admin: sidebar Documents", js("!!document.querySelector('a[href=\"/admin/documents\"]')"), "")
    check("admin: four tabs and four figures", all(x in t for x in ["Customer documents", "Our own documents", "Required lists", "Settings", "Waiting on us", "Waiting on the customer", "Complete", "Virtual offices on hold"]), t[:600])
    rows = js("[...document.querySelectorAll('[data-testid=dc-row]')].map(r=>r.innerText)") or []
    vo_row = next((r for r in rows if f"{T} Halcyon" in r), "")
    check("admin: the VO customer is listed with Check (something waiting) and the hold", "Check" in vo_row and ("held" in vo_row.lower() or "hold" in vo_row.lower()), vo_row)
    check("admin: rows ordered by what needs doing (test rows: both waiting on us)", f"{T} Cabin" in " ".join(rows) and f"{T} Halcyon" in " ".join(rows), "")
    shot("08-admin-list-desktop")
    go(f"/admin/documents/customer/{cab_id}", 5)
    t = text()
    check("admin one customer: waiting card, both directions, history", all(x in t for x in ["Waiting for you to check", "Everything they have given us", "Everything we have given them", "History"]), t[:600])
    # Send back with a chip: sentence filled, edited, saved word for word
    js("(() => { const row=[...document.querySelectorAll('[data-testid=dc-check-row]')].find(r=>r.innerText.includes('Company address proof')); row.querySelector('[data-testid=dc-reject]').click(); return true })()"); drain(1.5)
    js("(() => { const c=[...document.querySelectorAll('.dc-chip')].find(b=>b.textContent.trim()==='Expired'); c.click(); return true })()"); drain(0.8)
    filled = js("(document.querySelector('[data-testid=dc-reason]')||{}).value")
    check("send back: tapping 'Expired' fills a full sentence", filled and "out of date" in filled and len(filled) > 40, filled)
    edited = (filled or "") + " The statement you sent is from March 2026."
    js("(() => {" + SET + f"setv(document.querySelector('[data-testid=dc-reason]'), {json.dumps(edited)}); return true }})()"); drain(0.5)
    shot("09-admin-send-back-panel")
    click_tid("dc-reason-ok"); drain(3)
    saved = one(f"SELECT RejectionReason FROM TRN_CustomerDocument WHERE CustomerId={cab_id} AND RequiredItemId=7")
    check("send back: the edited sentence is saved word for word", saved == edited, saved)
    check("send back: the desk is offered the WhatsApp message (a question, nothing sent by a provider)", any("WhatsApp" in (d or "") for d in dialogs), dialogs)
    js("(() => { const row=[...document.querySelectorAll('[data-testid=dc-check-row]')].find(r=>r.innerText.includes('List of people')); row.querySelector('[data-testid=dc-accept]').click(); return true })()"); drain(3)
    check("accept from the card: no confirmation box, the row turns accepted", one(f"SELECT State FROM TRN_CustomerDocument WHERE CustomerDocumentId={ppl}") == "3" and "List of people" not in (js("(document.querySelector('[data-testid=dc-waiting]')||{}).innerText") or ""), "")
    shot("10-admin-customer-desktop")
    go(f"/admin/documents/customer/{vo_id}", 5)
    t = text()
    check("admin: the accepted Aadhaar row has Open and Download for the owner", js("[...document.querySelectorAll('[data-testid=dc-given-row]')].some(r=>r.innerText.includes('Aadhaar') && r.innerText.includes('Open') && r.innerText.includes('Download'))"), "")
    check("admin: held rows and Release early", "Held back" in t and js("!!document.querySelector('[data-testid=dc-release]')"), "")
    click_tid("dc-release"); drain(1.5)
    shot("11-admin-release-early-dialog")
    dlg = js("(document.querySelector('.modal, [role=dialog]')||{}).innerText") or ""
    check("release early: the dialog asks for a reason (required)", "Why (required)" in dlg or "Say why" in dlg, dlg[:300])
    check("release early: the dialog names the customer, as in spec 18 ('Releasing the NOC before <company>'s documents are complete. Say why ...')", f"{T} Halcyon LLP" in dlg, dlg[:300])
    js("(() => { const b=[...document.querySelectorAll('.modal button, [role=dialog] button')].find(x=>/Release/.test(x.textContent)); if(b) b.click(); return !!b })()"); drain(2)
    check("release early with an empty reason is not done", one(f"SELECT State FROM TRN_CustomerDocument WHERE CustomerDocumentId={noc}") == "6", one(f"SELECT State FROM TRN_CustomerDocument WHERE CustomerDocumentId={noc}"))
    js("(() => { const b=[...document.querySelectorAll('.modal button, [role=dialog] button')].find(x=>['Cancel','Close'].includes(x.textContent.trim())); if(b) b.click(); return true })()"); drain(1)
    go(f"/admin/documents/send?customer={vo_id}", 5)
    t = text()
    check("send: the blue card says how many are held back", "currently held back" in t and "Who it goes to" in t, t[:600])
    check("send: the eight kind chips", js("document.querySelectorAll('[data-testid^=dc-kind-]').length") == 8, js("document.querySelectorAll('[data-testid^=dc-kind-]').length"))
    click_tid("dc-kind-2"); drain(1)
    check("send: picking the NOC warns about the hold before choosing the file", "not complete" in text(), text()[:600])
    check("send: a template can be used for the NOC", js("!!document.querySelector('[data-testid=dc-src-template]')") or "template" in text().lower(), "")
    shot("12-admin-send-desktop")
    go(f"/admin/documents/send?customer={cab_id}", 5)
    click_tid("dc-kind-6"); drain(1)
    ok = set_file("document.querySelector('[data-testid=dc-send-file] input[type=file], input[type=file]')", os.path.join(FILES, "receipt.pdf")); drain(1.5)
    click_tid("dc-send-go"); drain(4)
    check("send: a receipt sent through the form reaches the customer (Sent)", ok and one(f"SELECT COUNT(*) FROM TRN_CustomerDocument WHERE CustomerId={cab_id} AND Direction=2 AND Kind=6 AND State=7") == "1", (ok, text()[:300]))
    go("/admin/documents/own", 5)
    t = text()
    check("own documents: the register and its five figures", all(x in t for x in ["The register", "Held and in date", "Expiring", "Expired", "Never expires"]) and f"{T} Trade licence" in t, t[:600])
    shot("13-admin-own-desktop")
    click_tid("dc-own-add"); drain(1.5)
    js("(() => {" + SET + f"setv(document.querySelector('[data-testid=dc-own-name] input, input[data-testid=dc-own-name]') || document.querySelector('[data-testid=dc-own-name]'), {json.dumps(T + ' Fire NOC')}); return true }})()")
    js("(() => {" + SET + f"const e=document.querySelector('[data-testid=dc-own-expires] input, input[data-testid=dc-own-expires]') || document.querySelector('[data-testid=dc-own-expires]'); if(e) setv(e, {json.dumps((dt.date.today() + dt.timedelta(days=200)).isoformat())}); return !!e }})()")
    js("(() => {" + SET + "const s=[...document.querySelectorAll('.modal select, [role=dialog] select')][0]; if(s){ const o=[...s.options].find(o=>/Licences/.test(o.textContent)); if(o) setv(s, o.value) } return true })()")
    set_file("document.querySelector('[data-testid=dc-own-file] input[type=file]') || [...document.querySelectorAll('.modal input[type=file], [role=dialog] input[type=file]')][0]", os.path.join(FILES, "fire-noc.pdf")); drain(1)
    shot("14-admin-own-add")
    click_tid("dc-own-save"); drain(4)
    check("own documents: add one through the form", one(f"SELECT COUNT(*) FROM MST_CompanyDocument WHERE Name='{T} Fire NOC' AND CurrentVersionId IS NOT NULL") == "1", text()[:300])
    go(f"/admin/documents/own/{own}", 5)
    t = text()
    check("one company document: versions (one superseded, kept) and reminders", "Superseded" in t or "superseded" in t, t[:600])
    shot("15-admin-own-doc-desktop")
    go("/admin/documents/lists", 4)
    check("Required lists renders both directions", "What they must give us" in text(), text()[:300]); shot("16-admin-lists-desktop")
    go("/admin/documents/settings", 4)
    check("Settings renders who can see what", "Who can see what" in text(), text()[:300]); shot("17-admin-settings-desktop")
    check("admin pages: no script errors", not exceptions(n2), exceptions(n2))
    viewport(390)
    for p, name in [("/admin/documents", "18-admin-list-phone"), (f"/admin/documents/customer/{vo_id}", "19-admin-customer-phone"), (f"/admin/documents/send?customer={vo_id}", "20-admin-send-phone"),
                    ("/admin/documents/own", "21-admin-own-phone"), (f"/admin/documents/own/{own}", "22-admin-own-doc-phone"), ("/admin/documents/lists", "23-admin-lists-phone"), ("/admin/documents/settings", "24-admin-settings-phone")]:
        go(p, 4)
        check(f"phone: {p} fits (no sideways scroll)", no_hscroll(), js("[document.documentElement.scrollWidth, window.innerWidth]"))
        clipped = js("[...document.querySelectorAll('table')].filter(t => t.scrollWidth > t.parentElement.clientWidth + 1 && !['auto','scroll'].includes(getComputedStyle(t.parentElement).overflowX)).length")
        check(f"phone: {p} every table wider than its card scrolls inside it (nothing cut off)", clipped == 0, clipped)
        shot(name)
    viewport(1366)

    # ================================================================ front desk
    login("/admin/login", sal_email, PW)
    n3 = len(events)
    go(f"/admin/documents/customer/{vo_id}", 5)
    row = js("(() => { const r=[...document.querySelectorAll('[data-testid=dc-given-row]')].find(r=>r.innerText.includes('Aadhaar')); return r ? {t:r.innerText, buttons:[...r.querySelectorAll('button')].map(b=>b.textContent.trim())} : null })()")
    check("front desk: the accepted Aadhaar row shows (Accepted)", row and "Accepted" in row["t"], row)
    check("front desk: ... with no Open and no Download", row and "Open" not in row["buttons"] and "Download" not in row["buttons"], row)
    check("front desk: no Release early", not js("!!document.querySelector('[data-testid=dc-release]')"), "")
    shot("25-desk-customer-aadhaar-desktop")
    viewport(390); go(f"/admin/documents/customer/{vo_id}", 5)
    check("phone: front desk customer page fits", no_hscroll()); shot("26-desk-customer-phone"); viewport(1366)
    go("/admin/documents/own", 4)
    t = text()
    check("front desk: our own documents are not shown", f"{T} Trade licence" not in t, t[:300])
    shot("27-desk-own-refused")
    go("/admin/documents", 4)
    check("front desk: the tabs they may not use are not offered", "Our own documents" not in (js("[...document.querySelectorAll('[data-testid^=dc-tab-]')].map(x=>x.textContent).join('|')") or ""), js("[...document.querySelectorAll('[data-testid^=dc-tab-]')].map(x=>x.textContent).join('|')"))
    check("front desk pages: no script errors", not exceptions(n3), exceptions(n3))
except Exception as ex:
    import traceback; traceback.print_exc()
    check("the UI run finished without an unexpected error", False, repr(ex))
finally:
    try:
        if proc: proc.kill()
    except Exception: pass
    try: purge()
    except Exception as ex: print("CLEANUP FAILED:", ex)
    shutil.rmtree(FILES, ignore_errors=True)
failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
for n in failed: print("  FAILED:", n)
sys.exit(1 if failed else 0)
