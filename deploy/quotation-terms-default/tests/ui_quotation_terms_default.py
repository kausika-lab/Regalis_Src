"""quotation-terms-default kit (3 Dec 2026): headless Chrome checks, LOCAL stack only.
http://localhost:8080 (repo frontend\\, apply.mjs applied) -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev.

Signs in to the admin portal as a temporary Finance user (no SETTING.EDIT; see qtd_common.py).
  New       the "Terms & conditions" box of a new quotation is pre-filled with the default (the terms of
            the last saved quotation), is editable, and shows the new hint.
  Edit      editing a draft's terms in the form and pressing "Save as draft" stores them on that quotation
            and makes them the default; the next new quotation is pre-filled with them.
  Old       the detail page of a quotation saved earlier still shows its own terms, not the new default.
  Layout    1366 px and 390 px: no page-wide horizontal scroll on the new-quotation page.

Two draft lead quotations are created through the API (the form's own endpoint) and deleted at the end
(soft delete); the default is put back exactly as found; the temporary user is soft-deleted.
Env: PYLIB (websocket-client), SHOTS_DIR (optional), REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD (optional,
only to evict the settings cache on restore)."""
import base64, json, os, random, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # no __pycache__ next to the kit
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("PYLIB", ""))
import websocket  # noqa: E402
from qtd_common import (RUN, call, create_finance_user, default_value, login, one, quotation_body,  # noqa: E402
                        quotation_terms, remove_user, restore_default, snap)
sys.stdout.reconfigure(encoding="utf-8")

SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
ROUTE = "/admin/billing/quotations"
HINT = "Pre-filled with the terms saved on the last quotation. Edit them for this quotation; the terms you save become the default for the next new quotation."
TA = f"QTD UI terms A {RUN}\n1. Payment within 7 days."
TB = f"QTD UI terms B {RUN}\n1. Advance of one month.\n2. GST extra."

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


FOUND = snap()
ADMIN = None
if os.environ.get("REGALIS_ADMIN_EMAIL") and os.environ.get("REGALIS_ADMIN_PASSWORD"):
    ADMIN = login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])
UID, CREATED, proc, ws = None, [], None, None
try:
    UID, EMAIL, PW = create_finance_user("ui")
    tok = login(EMAIL, PW)
    s, b = call("POST", "/quotations", tok, quotation_body(TA, " A"))
    if s not in (200, 201): raise SystemExit(f"create QA: {s} {b}")
    QA = b["data"]["quotationId"]; CREATED.append(QA)
    s, b = call("POST", "/quotations", tok, quotation_body(TA, " B"))
    if s not in (200, 201): raise SystemExit(f"create QB: {s} {b}")
    QB = b["data"]["quotationId"]; CREATED.append(QB)
    if default_value() != TA: raise SystemExit("setup: default did not become TA (is the kit's API installed?)")
    print(f"run {RUN}; QA={QA} QB={QB}", flush=True)

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qtd-prof-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", {})
    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: ws.recv()
            except Exception: pass
        ws.settimeout(60)
    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=3): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png")["data"]))
    def click(sel, txt):
        return js(f"(() => {{ const el=[...document.querySelectorAll({json.dumps(sel)})].find(e=>e.textContent.trim()==={json.dumps(txt)} && !e.disabled); if(!el) return false; el.scrollIntoView({{block:'center'}}); el.click(); return true; }})()")
    def text(): return (js("document.body.innerText") or "").replace("\u00a0", " ")
    def wait_for(cond, s=20):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    SET = ("const setv=(el,v)=>{const P=el.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
           "Object.getOwnPropertyDescriptor(P,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};")
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    TERMS = "document.querySelector('textarea.qtn-terms')"
    TERMS_VAL = f"({TERMS} ? {TERMS}.value : null)"

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    # The API turns away the HeadlessChrome user agent as a bot.
    send("Network.setUserAgentOverride", userAgent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36")
    viewport(1366)
    go("/admin/login", 2); js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
    js("(() => {" + SET + f"setv(document.querySelector('input[type=email]'),{json.dumps(EMAIL)});setv(document.querySelector('input[type=password]'),{json.dumps(PW)});document.querySelector('form button[type=submit]').click();return true}})()")
    check("U0 temporary Finance user signs in to the admin portal", wait_for("!location.pathname.startsWith('/admin/login')", 25), js("location.pathname"))

    # ---------------------------------------------- new quotation: pre-filled with the last saved terms
    go(ROUTE + "/new", 3)
    wait_for(f"{TERMS} !== null && {TERMS}.value.length > 0", 25)
    check("U1 new quotation: terms box pre-filled with the terms of the last saved quotation (A)", js(TERMS_VAL) == TA, js(TERMS_VAL))
    check("U2 new hint under the terms box", HINT in text())
    check("U3 the pre-filled text is editable", js(f"!{TERMS}.readOnly && !{TERMS}.disabled") and
          js("(() => {" + SET + f"setv({TERMS}, {TERMS}.value + ' edited'); return {TERMS}.value.endsWith(' edited') }})()"))
    check("U4 1366 px: no page-wide horizontal scroll on the new-quotation page", no_hscroll())
    shot("qtd_new_1366")
    viewport(390); drain(1)
    check("U5 390 px: no page-wide horizontal scroll on the new-quotation page", no_hscroll())
    js(f"{TERMS}.scrollIntoView({{block:'center'}}); true"); drain(0.5); shot("qtd_new_390")
    viewport(1366); drain(0.5)

    # ---------------------------------------------- edit a draft in the form and save
    go(f"{ROUTE}/{QB}/edit", 3)
    wait_for(f"{TERMS} !== null && {TERMS}.value.length > 0", 25)
    check("U6 edit form shows the draft's own terms", js(TERMS_VAL) == TA, js(TERMS_VAL))
    js("(() => {" + SET + f"setv({TERMS}, {json.dumps(TB)}); return true }})()")
    drain(0.5)
    check("U7 'Save as draft' pressed", click("button", "Save as draft"))
    check("U8 saved: the screen opens the quotation", wait_for(f"location.pathname === {json.dumps(f'{ROUTE}/{QB}')}", 25), js("location.pathname"))
    check("U9 the quotation stores the edited terms (B)", quotation_terms(QB) == TB, quotation_terms(QB))
    check("U10 the edited terms are now the default", default_value() == TB, default_value())
    wait_for(f"document.body.innerText.includes({json.dumps(f'QTD UI terms B {RUN}')})", 20)
    check("U11 detail page of the edited quotation shows terms B", f"QTD UI terms B {RUN}" in text())
    shot("qtd_detail_b")

    go(ROUTE + "/new", 3)
    wait_for(f"{TERMS} !== null && {TERMS}.value.length > 0", 25)
    check("U12 next new quotation is pre-filled with terms B", js(TERMS_VAL) == TB, js(TERMS_VAL))

    # ---------------------------------------------- an older quotation keeps its own terms
    go(f"{ROUTE}/{QA}", 3)
    wait_for(f"document.body.innerText.includes({json.dumps(f'QTD UI terms A {RUN}')})", 25)
    t = text()
    check("U13 older quotation A's detail page shows its own terms A", f"QTD UI terms A {RUN}" in t and "Payment within 7 days." in t)
    check("U14 older quotation A's detail page does not show the new default B", f"QTD UI terms B {RUN}" not in t)
    check("U15 quotation A still stores terms A", quotation_terms(QA) == TA)
    shot("qtd_detail_a")
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    for qid in CREATED:
        s, _ = call("DELETE", f"/quotations/{qid}", tok)
    if CREATED:
        check("Z1 test quotations soft-deleted", one(f"SELECT COUNT(*) FROM TRN_Quotation WHERE QuotationId IN ({','.join(map(str, CREATED))}) AND IsDeleted = 0") == "0")
    restore_default(FOUND, ADMIN)
    check("Z2 default setting back exactly as found", snap() == FOUND, (snap(), FOUND))
    if UID:
        remove_user(UID)
        check("Z3 temporary Finance user soft-deleted", one(f"SELECT IsDeleted FROM MST_User WHERE UserId = {UID}") == "1")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
