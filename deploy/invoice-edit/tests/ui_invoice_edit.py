"""invoice-edit kit (16 Dec 2026): headless Chrome checks, LOCAL stack only (1366 px and 390 px).
UI_BASE (default http://localhost:8083: a copy of frontend/ with apply.mjs run, serve_frontend.py with
API_PORT=83) -> the kit's API, Dev DB RegalisWorkSpace_Dev.

Admin > Billing & Finance > Invoices:
  1  list: "+ New invoice" button; the description no longer says "never an edit"; ?new=1 opens the editor
  2  new invoice, existing customer: search + pick fills the Bill To; live totals (CGST+SGST) match;
     place of supply Maharashtra switches to IGST; empty description is refused in the screen;
     Create saves (DB: total, place of supply 27, the in-app notice) and opens the detail page
  3  detail page "Edit": the form reads back; a new rate changes the total and shows "Was"; Save changes
     writes the new total and lines; no extra notice
  4  new person: the account is created with the typed email; invoice billed to it
  5  locked: after a payment the row has no Edit and ?edit=1 shows the reason with no Save button
  6  390 px: the editor has no page-wide horizontal scroll
No uncaught script errors. Test invoices are cancelled at the end (payment reversed first).
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD,
UI_BASE, INVOICE_API (default http://127.0.0.1:83/api)."""
import base64, json, os, random, subprocess, sys, tempfile, time, urllib.error, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("UI_BASE", "http://localhost:8083")
API = os.environ.get("INVOICE_API", "http://127.0.0.1:83/api")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "\t"]
RUN = str(random.randint(10000, 99999))
TAG = f"QA-IEUI {RUN}"
import datetime as dt
TODAY = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)).date().isoformat()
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

# An existing customer to pick: a fresh one made through the kit's own create path (new person).
CUST_EMAIL = f"qa-ieui-{RUN}@example.test"
s, b = call("POST", "/invoices/manual", {"customerName": f"QA IEUI {RUN}", "customerEmail": CUST_EMAIL, "customerMobile": f"+9190{RUN}111",
                                          "customerCompanyName": f"IEUI Co {RUN}", "lines": [{"description": f"{TAG} seed", "quantity": 1, "unitPrice": 100, "taxPercent": 18}]})
if s not in (200, 201): raise SystemExit(f"seed invoice failed {s} {b}")
created = [b["data"]["invoiceId"]]
CID = one(f"SELECT UserId FROM MST_User WHERE Email='{CUST_EMAIL}'")
work = tempfile.mkdtemp(prefix="rg-ieui-")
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
    def button(txt):
        return f"[...document.querySelectorAll('button')].find(b=>b.textContent.trim()==={json.dumps(txt)} && b.offsetParent!==null)"
    def click(txt): return js(f"(() => {{ const b={button(txt)}; if(!b || b.disabled) return false; b.click(); return true }})()")
    def has_button(txt): return bool(js(f"!!{button(txt)}"))
    SET = ("const setv=(el,v)=>{const P=el.tagName==='SELECT'?HTMLSelectElement.prototype:el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))};"
           "const byLabel=(t)=>{const l=[...document.querySelectorAll('label')].find(l=>l.textContent.trim().replace(/\\s*\\*$/,'')===t);if(!l)return null;return l.htmlFor?document.getElementById(l.htmlFor):l.parentElement.querySelector('input,select,textarea')};")
    def fill(label, value): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def cell(i, field, value): return js(f"(() => {{{SET} const el=document.querySelector('[data-testid=ie-line-{i}-{field}]'); if(!el) return false; setv(el,{json.dumps(value)}); return true }})()")
    def value(label): return js(f"(() => {{{SET} const el=byLabel({json.dumps(label)}); return el ? el.value : null }})()")
    def totals(): return (js("(document.querySelector('[data-testid=ie-totals]')||{}).innerText||''") or "").replace("\n", " ")
    def text(): return (js("document.body.innerText") or "").replace("\n", " ")
    def exceptions(): return [e["params"]["exceptionDetails"].get("exception", {}).get("description", "")[:200] for e in events if e.get("method") == "Runtime.exceptionThrown"]
    def settle(expect, s=12): return wait_for(f"((document.querySelector('[data-testid=ie-totals]')||{{}}).innerText||'').replace(/\\s+/g,' ').includes({json.dumps(expect)}) && !document.body.innerText.includes('Updating…')", s)

    send("Runtime.enable"); send("Page.enable")
    send("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
    go("/admin/login", 3); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    wait_for("!!document.querySelector('input[type=email]')", 20)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(ADMIN_EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(ADMIN_PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    if not wait_for("!location.pathname.includes('login')", 25): raise SystemExit("admin login failed")

    # 1 list
    go("/admin/billing/invoices", 4); wait_for("document.body.innerText.includes('Outstanding & ageing')", 20)
    t = text()
    check("1a '+ New invoice' button on the Invoices list", has_button("+ New invoice"))
    check("1b description says invoices can be edited until a payment, not 'never an edit'", "never an edit" not in t and "can be edited until a payment is recorded" in t, t[:300])
    shot("ui-01-invoice-list")
    click("+ New invoice")
    check("1c '+ New invoice' opens the editor at ?new=1", wait_for("!!document.querySelector('[data-testid=invoice-editor]') && location.search.includes('new=1')", 15), js("location.href"))

    # 2 new invoice, existing customer
    js(f"(() => {{{SET} setv(document.querySelector('[data-testid=ie-customer-search]')||byLabel('Find the customer'), {json.dumps(CUST_EMAIL)}); return true }})()")
    found = wait_for(f"!!document.querySelector('[data-testid=ie-customer-results]') && document.querySelector('[data-testid=ie-customer-results]').innerText.includes({json.dumps(CUST_EMAIL)})", 15)
    check("2a customer search lists the customer", found, js("(document.querySelector('[data-testid=ie-customer-results]')||{}).innerText"))
    js("document.querySelector('[data-testid=ie-customer-results] button').click(); true")
    wait_for("!!document.querySelector('[data-testid=ie-picked]')", 10); drain(1)
    check("2b picking fills the Bill To (name, email, company)", value("Name on invoice") == f"QA IEUI {RUN}" and value("Email") == CUST_EMAIL and value("Company") == f"IEUI Co {RUN}",
          (value("Name on invoice"), value("Email"), value("Company")))
    check("2c defaults: one line with SAC and 18% GST, due date after invoice date", js("document.querySelector('[data-testid=ie-line-0-taxPercent]').value") == "18"
          and (value("Due date") or "") > (value("Invoice date") or "z"), (value("Invoice date"), value("Due date")))
    click("Create invoice"); drain(1)
    check("2d empty description refused in the screen (nothing saved)", "Every line needs a description." in text() and "invoice-editor" in (js("document.querySelector('[data-testid=invoice-editor]')?.dataset.testid") or ""), text()[-300:])
    cell(0, "description", f"{TAG} hot desk December"); cell(0, "quantity", "2"); cell(0, "unitPrice", "1500")
    ok = settle("Invoice total ₹3,540")
    check("2e live totals: 2 x 1500 + CGST 9% + SGST 9% = 3,540", ok and "CGST 9%" in totals() and "SGST 9%" in totals(), totals())
    check("2e2 the line error goes away once the description is typed", "Every line needs a description." not in text(), text()[-300:])
    check("2e3 1366 px: rate and GST boxes show their whole value", js("(() => { const r=document.querySelector('[data-testid=ie-line-0-unitPrice]'), g=document.querySelector('[data-testid=ie-line-0-taxPercent]'); return r.scrollWidth<=r.clientWidth && g.scrollWidth<=g.clientWidth })()"))
    js(f"(() => {{{SET} setv(byLabel('Place of supply'), '27'); return true }})()")
    ok = settle("IGST 18%")
    check("2f place of supply Maharashtra switches to IGST 18%", ok and "CGST" not in totals() and "3,540" in totals(), totals())
    js("document.querySelector('[data-testid=ie-add-line]').click(); true"); drain(0.5)
    cell(1, "description", f"{TAG} printing"); cell(1, "quantity", "10"); cell(1, "unitPrice", "5"); cell(1, "taxPercent", "18")
    ok = settle("Invoice total ₹3,599")
    check("2g second line: 3,000 + 50 + IGST 549 = 3,599", ok, totals())
    shot("ui-02-new-invoice")
    click("Create invoice")
    ok = wait_for("/\\/admin\\/billing\\/invoices\\/\\d+$/.test(location.pathname) && !document.querySelector('[data-testid=invoice-editor]')", 20)
    new_id = js("Number(location.pathname.split('/').pop())") if ok else None
    if new_id: created.append(new_id)
    row = sql(f"SELECT TotalAmount, PlaceOfSupplyStateCode, CustomerId, QuotationId, (SELECT COUNT(*) FROM TRN_InvoiceLine l WHERE l.InvoiceId=i.InvoiceId) FROM TRN_Invoice i WHERE InvoiceId={new_id or 0}")
    check("2h Create saves: total 3599.00, place of supply 27, the picked customer, no quotation, 2 lines, detail page opens",
          ok and row and row[0][0] == "3599.00" and row[0][1] == "27" and row[0][2] == CID and row[0][3] == "NULL" and row[0][4] == "2", (ok, row))
    check("2i the customer gets the in-app 'Your invoice is ready' notice", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID} AND ReferenceType='Invoice' AND ReferenceId={new_id or 0} AND Title='Your invoice is ready'") == "1")
    wait_for("document.body.innerText.includes('Customer ledger')", 15)
    shot("ui-03-detail-after-create")

    # 3 edit
    check("3a detail page has 'Edit'", has_button("Edit"))
    notices = one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID}")
    click("Edit")
    ok = wait_for("!!document.querySelector('[data-testid=ie-line-1-description]') && location.search.includes('edit=1')", 15)
    check("3b the editor reads the invoice back (2 lines, place of supply 27, rate 1500)", ok and value("Place of supply") == "27"
          and js("document.querySelector('[data-testid=ie-line-0-unitPrice]').value") == "1500" and js("document.querySelector('[data-testid=ie-line-0-quantity]').value") == "2",
          (value("Place of supply"), js("document.querySelector('[data-testid=ie-line-0-unitPrice]')?.value")))
    check("3c header says Manual, the button says Save changes", "Manual" in text() and has_button("Save changes"))
    cell(0, "unitPrice", "2000"); fill("Discount on the total (₹)", "50")
    ok = settle("Invoice total ₹4,720")
    check("3d new rate 2000 and 50 off: 4,050 - 50 = 4,000 + IGST 720 = 4,720, 'Was ₹3,599' shown", ok and "Was ₹3,599" in text(), (totals(), text()[-200:]))
    shot("ui-04-edit")
    click("Save changes")
    ok = wait_for("!document.querySelector('[data-testid=invoice-editor]') && !location.search.includes('edit')", 20)
    row = sql(f"SELECT TotalAmount, DiscountAmount, (SELECT TOP 1 UnitPrice FROM TRN_InvoiceLine l WHERE l.InvoiceId=i.InvoiceId ORDER BY LineNumber) FROM TRN_Invoice i WHERE InvoiceId={new_id or 0}")
    check("3e Save changes: DB total 4720.00, discount 50.00, rate 2000.00; back on the detail page", ok and row and row[0] == ["4720.00", "50.00", "2000.00"], (ok, row))
    wait_for("document.body.innerText.includes('Invoice total')", 10)
    check("3f detail page shows the new total", "4,720" in text(), text()[:400])
    check("3g no notice on edit", one(f"SELECT COUNT(*) FROM TRN_Notification WHERE UserId={CID}") == notices)

    # 4 new person
    go("/admin/billing/invoices?new=1", 4); wait_for("!!document.querySelector('[data-testid=ie-mode-new]')", 15)
    js("document.querySelector('[data-testid=ie-mode-new]').click(); true"); drain(0.5)
    p_email = f"qa-ieui-new-{RUN}@example.test"
    fill("Name on invoice", f"QA IEUI New {RUN}"); fill("Email", p_email); fill("Mobile", f"+9191{RUN}222")
    cell(0, "description", f"{TAG} day pass"); cell(0, "unitPrice", "500")
    settle("Invoice total ₹590")
    click("Create invoice")
    ok = wait_for("/\\/admin\\/billing\\/invoices\\/\\d+$/.test(location.pathname)", 20)
    pid = js("Number(location.pathname.split('/').pop())") if ok else None
    if pid: created.append(pid)
    row = sql(f"SELECT u.UserType, i.TotalAmount FROM TRN_Invoice i JOIN MST_User u ON u.UserId=i.CustomerId WHERE i.InvoiceId={pid or 0} AND u.Email='{p_email}'")
    check("4a new person: customer account created with the typed email, invoice 590.00 billed to it", ok and row and row[0] == ["1", "590.00"], (ok, row, text()[-200:]))

    # 5 locked after a payment
    s, b = call("POST", f"/invoices/{new_id}/payments", {"amount": 100, "paidOn": TODAY, "mode": 1, "reference": TAG, "note": TAG})
    check("5a part payment recorded (setup)", s in (200, 201), (s, b))
    go(f"/admin/billing/invoices/{new_id}", 4); wait_for("document.body.innerText.includes('Customer ledger')", 15)
    check("5b detail page has no 'Edit' once paid", not has_button("Edit"))
    go("/admin/billing/invoices", 4); wait_for("document.body.innerText.includes('Outstanding & ageing')", 15)
    js(f"(() => {{{SET} const i=document.querySelector('.bf-search input')||document.querySelector('input[type=search]')||document.querySelector('input'); setv(i, {json.dumps(TAG.split()[0])}); return true }})()"); drain(2)
    num = one(f"SELECT InvoiceNumber FROM TRN_Invoice WHERE InvoiceId={new_id}")
    row_edit = js(f"(() => {{ const r=[...document.querySelectorAll('tr')].find(r=>r.innerText.includes({json.dumps(num)})); return r ? [...r.querySelectorAll('button')].map(b=>b.textContent.trim()) : null }})()")
    check("5c list row of the paid invoice has no 'Edit'", row_edit is None or "Edit" not in row_edit, row_edit)
    go(f"/admin/billing/invoices/{new_id}?edit=1", 4)
    ok = wait_for("!!document.querySelector('[data-testid=ie-locked]')", 15)
    check("5d ?edit=1 on a paid invoice: the reason is shown, no Save button", ok and "payment" in (js("document.querySelector('[data-testid=ie-locked]').innerText") or "").lower() and not has_button("Save changes"),
          js("(document.querySelector('[data-testid=ie-locked]')||{}).innerText"))
    shot("ui-05-locked")

    # 6 phone width
    send("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=2, mobile=True)
    go("/admin/billing/invoices?new=1", 5); wait_for("!!document.querySelector('[data-testid=invoice-editor]')", 15); drain(1)
    over = js("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("6a 390 px: the editor has no page-wide horizontal scroll", over is not None and over <= 1, over)
    shot("ui-06-phone")
    check("7 no uncaught script errors", not exceptions(), exceptions()[:3])
finally:
    try:
        pidrow = one(f"SELECT TOP 1 PaymentId FROM TRN_InvoicePayment WHERE InvoiceId={created[1] if len(created) > 1 else 0} AND PaymentId IS NOT NULL ORDER BY InvoicePaymentId DESC")
        if pidrow: call("POST", f"/payments/{pidrow}/reverse", {"reason": f"{TAG} tidy-up"})
        for i in created:
            if one(f"SELECT CASE WHEN Status IN (1,6) THEN 1 ELSE 0 END FROM TRN_Invoice WHERE InvoiceId={i}") == "1":
                call("POST", f"/invoices/{i}/cancel", {"reason": f"{TAG} test tidy-up"})
    except Exception as x: print("tidy-up:", x)
    if ws: ws.close()
    if proc: proc.kill()
print(f"\n{sum(results)}/{len(results)} passed  (run {RUN}, invoices {created})", flush=True)
sys.exit(0 if all(results) else 1)
