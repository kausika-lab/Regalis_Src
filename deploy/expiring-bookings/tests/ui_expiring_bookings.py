"""expiring-bookings kit (1 Dec 2026): headless Chrome checks of the admin dashboard, LOCAL stack only.
http://localhost:8080 -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev; SMTP sink on 127.0.0.1:2525.

1366 px: "Expiring Bookings" sits where "Workspace Availability" was (second card of the row under the stat
tiles), "Workspace Availability" is gone, Today's Bookings and the stat tiles are still there; at most 6 rows,
soonest first, each with customer, reference, type, space, start and expiry dates and a badge (Ends today / N days
left, red / amber / neutral); "View All" goes to Bookings; a row opens that booking. Dark theme: the badges stay
readable (contrast >= 4.5). The card asks for the location picked in the top bar (localStorage "regalis-ui"); an empty
answer (substituted through the DevTools protocol) shows the quiet empty state. 390 px: no page-wide horizontal scroll, rows and badges
inside the card. A SALES sign-in (DASHBOARD.VIEW, no BOOKING.VIEW / PASS.VIEW) sees a short note instead of rows.
No uncaught script errors.

Test data: eb_fixtures.py (inserted, deleted at the end), qa_accounts.py (temporary sign-ins, soft-deleted).
Env: PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/expiring-bookings/evidence, not committed)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, sink_up
from eb_fixtures import Fixtures
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
RUN = str(random.randint(1000, 9999))
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
fx, proc, ws = None, None, None
print(f"run {RUN}", flush=True)
CARD = "[...document.querySelectorAll('.card')].find(c=>[...c.querySelectorAll('*')].some(x=>x.children.length===0&&x.textContent.trim()==='Expiring Bookings'))"
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    CUST_ID, _, _ = staff.make("cust", "CUSTOMER", f"QA EB Customer {RUN}", user_type=1)
    _, SALES_EMAIL, SALES_PW = staff.make("sales", "SALES", f"QA EB Sales {RUN}")
    fx = Fixtures(RUN, CUST_ID, ADMIN_ID).seed()

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-eb-{RUN}",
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
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.4)
        return bool(js(cond))
    def no_hscroll(): return js("document.documentElement.scrollWidth <= window.innerWidth + 1")
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def signin(email, pw):
        js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
        js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
           + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        return wait_for("location.pathname.startsWith('/admin') && !location.pathname.includes('login')", 20)
    def rows():
        return js(f"(() => {{ const c={CARD}; if(!c) return null; return [...c.querySelectorAll('[data-testid=expiring-row]')].map(r=>({{text:r.innerText, href:r.getAttribute('href'),"
                  " badge:r.querySelector('.badge')?.textContent, cls:r.querySelector('.badge')?.className, level:r.querySelector('.badge')?.dataset.level})) })()") or []
    def set_location(loc):
        js("(() => { const k='regalis-ui'; let v={}; try{v=JSON.parse(localStorage.getItem(k))||{}}catch{}; v.state=Object.assign({},v.state||{},{locationId:" + json.dumps(loc) + "});"
           " if(v.version===undefined) v.version=0; localStorage.setItem(k, JSON.stringify(v)); return true })()")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))
    set_location(None)
    go("/admin", 3)
    wait_for(f"(() => {{ const c={CARD}; return !!c && c.querySelectorAll('[data-testid=expiring-row]').length > 0 }})()", 20)
    drain(1.5)
    titles = js("[...document.querySelectorAll('.home__columns > .card')].map(c=>c.querySelector('h1,h2,h3,h4,.card__title')?.textContent.trim())") or []
    check("1366: the row under the tiles is Today's Bookings, then Expiring Bookings (where Availability was)", titles == ["Today's Bookings", "Expiring Bookings"], titles)
    body = js("document.body.innerText") or ""
    check("1366: 'Workspace Availability' and its occupancy lines are gone", "Workspace Availability" not in body and "occupied today" not in body)
    check("1366: stat tiles still shown", (js("document.querySelectorAll('.stat-grid .stat-card').length") or 0) >= 9)
    r = rows()
    check("1366: at most 6 rows", 0 < len(r) <= 6, len(r))
    mine = [x for x in r if f"QA EB Customer {RUN}" in x["text"]]
    d0 = next((x for x in r if fx.bookings["d0"][1] in x["text"]), None)
    check("the term ending today: customer, REG number, type, space, dates, red 'Ends today'",
          bool(d0) and f"QA EB Customer {RUN}" in d0["text"] and "Desk" in d0["text"] and fx.bookings["d0"][2]["spaceName"] in d0["text"]
          and "Starts " in d0["text"] and "Expires " in d0["text"] and d0["badge"] == "Ends today" and "badge--danger" in d0["cls"], d0)
    vo0 = next((x for x in r if fx.passes["vo0"][1] in x["text"]), None)
    check("the Virtual Office term ending today: pass number, 'Virtual Office', plan name, opens Memberships",
          bool(vo0) and "Virtual Office" in vo0["text"] and vo0["href"] == "/admin/passes/monthly" and vo0["badge"] == "Ends today", vo0)
    d2 = next((x for x in r if fx.bookings["d2_cabin"][1] in x["text"]), None)
    check("2 days left: red '2 days left', Cabin", bool(d2) and d2["badge"] == "2 days left" and "badge--danger" in d2["cls"] and "Cabin" in d2["text"], d2)
    d3 = next((x for x in r if fx.bookings["d3"][1] in x["text"]), None)
    check("3 days left: amber '3 days left'", bool(d3) and d3["badge"] == "3 days left" and "badge--warning" in d3["cls"], d3)
    lefts = [0 if x["badge"] == "Ends today" else int(x["badge"].split()[0]) for x in r]
    check("soonest first", lefts == sorted(lefts), lefts)
    check("'View All' goes to Bookings, styled like Today's Bookings' link",
          js(f"(() => {{ const a={CARD}.querySelector('a.dash-link'); return !!a && a.textContent.trim()==='View All' && a.getAttribute('href')==='/admin/bookings' }})()"))
    check("more terms than rows: 'Showing 6 of N' line", "Showing 6 of " in (js(f"{CARD}.innerText") or ""), js(f"{CARD}.innerText"))
    shot("eb-01-dashboard-1366")

    # ---- dark theme ---------------------------------------------------------------------------------------
    CONTRAST = ("(() => { const lum=c=>{const m=c.match(/[\\d.]+/g).map(Number);const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};"
                "return 0.2126*f(m[0])+0.7152*f(m[1])+0.0722*f(m[2])};"
                "const bgOf=el=>{for(let e=el;e;e=e.parentElement){const b=getComputedStyle(e).backgroundColor;const m=b.match(/[\\d.]+/g);if(m&&(m.length<4||Number(m[3])>0.5))return b}return 'rgb(255,255,255)'};"
                f"return [...{CARD}.querySelectorAll('[data-testid=expiring-row] .badge')].map(b=>{{const a=lum(getComputedStyle(b).color),c=lum(bgOf(b.parentElement));"
                "return Math.round(((Math.max(a,c)+0.05)/(Math.min(a,c)+0.05))*10)/10})})()")
    light = js(CONTRAST) or []
    check("light theme: badge text contrast >= 4.5 on the card", light and min(light) >= 4.5, light)
    js("document.documentElement.setAttribute('data-theme','dark'); true"); drain(0.8)
    dark = js(CONTRAST) or []
    check("dark theme: badge text contrast >= 4.5 on the card", dark and min(dark) >= 4.5, dark)
    shot("eb-02-dashboard-1366-dark")
    js("document.documentElement.setAttribute('data-theme','light'); true")

    # ---- 390 px -------------------------------------------------------------------------------------------
    viewport(390); drain(1.5)
    check("390: no page-wide horizontal scroll", no_hscroll())
    check("390: every row and badge inside the card",
          js(f"(() => {{ const c={CARD}.getBoundingClientRect(); return [...{CARD}.querySelectorAll('[data-testid=expiring-row], [data-testid=expiring-row] .badge')].every(e=>{{const r=e.getBoundingClientRect();return r.left>=c.left-1&&r.right<=c.right+1&&r.right<=391}}) }})()"))
    js(f"{CARD}.scrollIntoView({{block:'start'}}); true"); drain(0.5)
    shot("eb-03-dashboard-390")
    viewport(1366); drain(0.8)

    # ---- a row opens the booking -----------------------------------------------------------------------------
    bid, ref, _ = fx.bookings["d0"]
    js(f"(() => {{ const r=[...{CARD}.querySelectorAll('[data-testid=expiring-row]')].find(x=>x.innerText.includes({json.dumps(ref)})); r.click(); return true }})()")
    wait_for("location.pathname==='/admin/bookings'", 10)
    ok = wait_for(f"document.body.innerText.includes({json.dumps(ref)}) && !!document.querySelector('.modal, [role=dialog], .drawer')", 15)
    check("row click: Bookings opens with that booking's detail", js("location.pathname + location.search") == f"/admin/bookings?booking={bid}" and ok,
          js("location.pathname + location.search"))
    shot("eb-04-row-opens-booking")

    # ---- location picker ----------------------------------------------------------------------------------
    # Dev has one active location (RR Nagar, 2); the picker falls back to it for an inactive one, so the
    # check is that the card asks for the picked location.
    set_location(2)
    go("/admin", 3)
    wait_for(f"(() => {{ const c={CARD}; return !!c && c.querySelectorAll('[data-testid=expiring-row]').length > 0 }})()", 15)
    asked = js("performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.includes('/api/dashboard/expiring-bookings'))") or []
    check("the card asks for the location picked in the top bar (locationId=2) and shows its rows",
          any("locationId=2" in a for a in asked) and any(fx.bookings["d0"][1] in x["text"] for x in rows()), asked)
    set_location(None)

    # ---- empty state (the API answer replaced with an empty list through the DevTools protocol) -------------
    send("Fetch.enable", patterns=[{"urlPattern": "*api/dashboard/expiring-bookings*", "requestStage": "Request"}])
    EMPTY = base64.b64encode(json.dumps({"success": True, "message": None, "errors": [], "data": {"todayIst": "2026-12-01", "windowDays": 30,
                                         "warnDays": 7, "urgentDays": 2, "totalCount": 0, "items": []}}).encode()).decode()
    send("Page.navigate", url=BASE + "/admin")
    end = time.time() + 10; ws.settimeout(0.5); fulfilled = 0
    while time.time() < end:  # every request the page makes (it asks again when the picker settles)
        try: m = json.loads(ws.recv())
        except Exception: continue
        if m.get("method") == "Fetch.requestPaused":
            mid += 1; ws.send(json.dumps({"id": mid, "method": "Fetch.fulfillRequest", "params": {"requestId": m["params"]["requestId"], "responseCode": 200,
                     "responseHeaders": [{"name": "Content-Type", "value": "application/json"}], "body": EMPTY}})); fulfilled += 1
        else: note(m)
    ws.settimeout(60); drain(2)
    send("Fetch.disable")
    txt = js(f"{CARD}.innerText") or ""
    check("no terms: quiet empty state 'No bookings expire in the next 30 days'", fulfilled >= 1 and "No bookings expire in the next 30 days" in txt and not rows(), (fulfilled, txt))
    shot("eb-05-empty-state")

    # ---- a role without BOOKING.VIEW / PASS.VIEW ----------------------------------------------------------
    check("SALES signed in", signin(SALES_EMAIL, SALES_PW), js("location.pathname"))
    go("/admin", 4)
    wait_for(f"!!{CARD}", 15)
    txt = js(f"{CARD}.innerText") or ""
    check("SALES: the card says the role cannot view bookings, no rows", "cannot view bookings" in txt and not rows(), txt)
    check("no uncaught script errors", not ERRORS, ERRORS[:3])
finally:
    left = fx.remove() if fx else 0
    n = staff.remove()
    try:
        if ws: ws.close()
    finally:
        if proc: proc.kill()
    print(f"\ncleanup: fixture rows left {left}; {n} temporary sign-ins soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if results and all(results) else 1)
