"""daily-booking-report kit (17 Dec 2026): headless Chrome checks of Admin > Reports & Analysis > Daily Booking Report,
LOCAL stack only. REGALIS_WEB (default http://localhost:8080) must serve a frontend with apply.mjs run, proxying to an
API with the kit (REGALIS_API, default http://127.0.0.1:81, used for the fixtures' expected numbers).

1366 px: the menu row "Daily Booking Report" sits in the Reports & Analysis group and opens the page; the date
picker starts on today (IST); Total and the four tiles (Desk, Cabin, Meeting Room, Virtual Bookings) show exactly
what the API returns; changing the date (typed, previous / next day, Today) reloads the numbers and keeps the day in
the address (a reload shows the same day); for the fixtures' far-future day the tiles show the known counts (for the location held in the top bar, which the page sends);
"Include internal bookings" adds the internal ones; total = sum of the tiles. Dark theme: tile text contrast >= 4.5.
390 px: no page-wide horizontal scroll, every tile inside the viewport. The other Reports pages still open.
SUPPORT (REPORT.VIEW but no Reports menu) can open the page by its address; SALES gets the app's no-access screen.
No uncaught script errors. Test data: dbr_fixtures.py (inserted, deleted at the end), qa_accounts.py (soft-deleted).
Env: PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/daily-booking-report/evidence, not committed)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, api, sink_up
from dbr_fixtures import EXPECTED, EXPECTED_INTERNAL_D, EXPECTED_LOC2_D, Fixtures, target_day
from datetime import datetime, timedelta, timezone
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB", "http://localhost:8080")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
RUN = str(random.randint(1000, 9999))
FIELDS = ["total", "desk", "cabin", "meetingRoom", "virtualOffice"]
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
fx, proc, ws = None, None, None
print(f"run {RUN}  web {BASE}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    CUST_ID, _, _ = staff.make("cust", "CUSTOMER", f"QA DBR Customer {RUN}", user_type=1)
    SUPPORT_ID, SUPPORT_EMAIL, SUPPORT_PW = staff.make("support", "SUPPORT", f"QA DBR Support {RUN}")
    _, SALES_EMAIL, SALES_PW = staff.make("sales", "SALES", f"QA DBR Sales {RUN}")

    def api_counts(day, **p):
        qs = "&".join([f"date={day}"] + [f"{k}={v}" for k, v in p.items()])
        s, b = api("GET", "/reports/daily-bookings?" + qs, token=TOK)
        assert s == 200, (s, b)
        return {k: b["data"][k] for k in FIELDS}

    D = target_day(RUN).isoformat()
    # Bases for every location and for location 2 (the admin top bar may hold a location; the page sends it).
    bases = {None: (api_counts(D), api_counts(D, includeInternal="true")), 2: (api_counts(D, locationId=2), api_counts(D, locationId=2, includeInternal="true"))}
    fx = Fixtures(RUN, CUST_ID, SUPPORT_ID, ADMIN_ID).seed()
    TODAY = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-dbr-{RUN}",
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
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def signin(email, pw):
        js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login", 3)
        js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
           + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
        return wait_for("location.pathname.startsWith('/admin') && !location.pathname.includes('login')", 20)
    def shown():
        return js("(() => { const n=s=>{const e=document.querySelector(`[data-testid=${s}]`); return e?Number(e.textContent):null};"
                  " return {total:n('dbr-total'),desk:n('dbr-desk'),cabin:n('dbr-cabin'),meetingRoom:n('dbr-meetingRoom'),virtualOffice:n('dbr-virtualOffice')} })()")
    def settled(want):
        return wait_for("(() => { const n=s=>{const e=document.querySelector(`[data-testid=${s}]`); return e?Number(e.textContent):null};"
                        f" const w={json.dumps(want)}; return Object.keys(w).every(k=>n('dbr-'+k)===w[k]) && document.querySelector('.dbr-total')?.getAttribute('aria-busy')==='false' }})()", 15)
    def type_date(v):
        js("(() => { const el=document.querySelector('[data-testid=dbr-date]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el," + json.dumps(v) + ");"
           " el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); return true })()")
    def click(sel): return js(f"(() => {{ const e=document.querySelector({json.dumps(sel)}); if(!e) return false; e.click(); return true }})()")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))
    go("/admin/reports/overview", 4)
    has_link = wait_for("!!document.querySelector('a[href=\"/admin/reports/daily-bookings\"]')", 15)
    label = js("document.querySelector('a[href=\"/admin/reports/daily-bookings\"]')?.textContent.trim()")
    check("1366: the Reports & Analysis menu has 'Daily Booking Report'", has_link and label == "Daily Booking Report", label)
    order = js("(() => { const a=document.querySelector('a[href=\"/admin/reports/daily-bookings\"]'); const list=a?.parentElement?.parentElement; return list?[...list.querySelectorAll('a')].map(x=>x.textContent.trim()):[] })()")
    check("1366: it sits after Occupancy and before Customers", "Occupancy" in order and "Customers" in order and order.index("Occupancy") < order.index("Daily Booking Report") < order.index("Customers"), order)
    shot("dbr-1366-menu")
    click('a[href="/admin/reports/daily-bookings"]'); drain(2)
    check("1366: the menu row opens /admin/reports/daily-bookings", wait_for("location.pathname==='/admin/reports/daily-bookings'"), js("location.pathname"))
    check("1366: page title 'Daily Booking Report'", wait_for("document.querySelector('.dbr-title')?.textContent==='Daily Booking Report'"))
    check("1366: the date picker starts on today (IST) and the address carries it",
          wait_for(f"document.querySelector('[data-testid=dbr-date]')?.value==='{TODAY}' && location.search.includes('date={TODAY}')"), js("location.search"))
    LOC = js("(() => { try { return JSON.parse(localStorage.getItem('regalis-ui')).state.locationId ?? null } catch { return null } })()")
    print(f"top-bar location: {LOC}", flush=True)
    if LOC not in (None, 2): raise SystemExit(f"unexpected top-bar location {LOC}")
    lp = {"locationId": LOC} if LOC else {}
    add, add_int = (EXPECTED_LOC2_D, {**EXPECTED_INTERNAL_D, "desk": EXPECTED_INTERNAL_D["desk"] - 1, "deskBookings": EXPECTED_INTERNAL_D["deskBookings"] - 1, "total": EXPECTED_INTERNAL_D["total"] - 1}) if LOC == 2 else (EXPECTED[0], EXPECTED_INTERNAL_D)
    want_D = {k: bases[LOC][0][k] + add[k] for k in FIELDS}
    want_D_int = {k: bases[LOC][1][k] + add_int[k] for k in FIELDS}
    check("fixtures: the API agrees with the known counts for the page's location", api_counts(D, **lp) == want_D and api_counts(D, includeInternal="true", **lp) == want_D_int,
          (api_counts(D, **lp), want_D))
    def api_counts_here(day): return api_counts(day, **lp)
    want_today = api_counts_here(TODAY)
    check(f"1366: today's numbers equal the API {want_today}", settled(want_today), shown())
    labels = js("[...document.querySelectorAll('.dbr-tile__label')].map(e=>e.textContent.trim())")
    check("1366: tiles Desk, Cabin, Meeting Room, Virtual Bookings (no Other tile)", labels == ["Desk Bookings", "Cabin Bookings", "Meeting Room Bookings", "Virtual Bookings"], labels)
    s = shown(); check("1366: total = sum of the tiles", s["total"] == s["desk"] + s["cabin"] + s["meetingRoom"] + s["virtualOffice"], s)
    shot("dbr-1366-today")

    type_date(D)
    check(f"1366: typing {D} shows the fixtures' day {want_D}", settled(want_D), shown())
    check("1366: the address follows the date", js("location.search") == f"?date={D}", js("location.search"))
    s, b = api("GET", f"/reports/daily-bookings?date={D}" + (f"&locationId={LOC}" if LOC else ""), token=TOK); full = b["data"]
    subs = js("[...document.querySelectorAll('.dbr-tile__sub')].map(e=>e.textContent)") or []
    want_subs = [f"{full['deskBookings']} booking{'' if full['deskBookings'] == 1 else 's'} \u00b7 {full['deskPasses']} pass{'' if full['deskPasses'] == 1 else 'es'}",
                 f"{full['cabinBookings']} booking{'' if full['cabinBookings'] == 1 else 's'} \u00b7 {full['cabinPasses']} membership{'' if full['cabinPasses'] == 1 else 's'}",
                 f"{full['meetingRoom']} booking{'' if full['meetingRoom'] == 1 else 's'}",
                 f"{full['virtualOfficeBookings']} booking{'' if full['virtualOfficeBookings'] == 1 else 's'} \u00b7 {full['virtualOfficePasses']} Virtual Office term{'' if full['virtualOfficePasses'] == 1 else 's'}"]
    check("1366: each tile shows its split (bookings · passes) as the API gives it", len(subs) == 4 and all(a.startswith(w + " \u00b7 ") for a, w in zip(subs, want_subs)), (subs, want_subs))
    check("1366: the heading names the day", "2098" in (js("document.querySelector('.dbr-sub')?.textContent") or ""), js("document.querySelector('.dbr-sub')?.textContent"))
    shot("dbr-1366-fixture-day")
    click("[data-testid=dbr-internal]")
    check(f"1366: 'Include internal bookings' adds the internal ones {want_D_int}", settled(want_D_int), shown())
    click("[data-testid=dbr-internal]")
    check("1366: unticked, back to the customer bookings", settled(want_D), shown())
    prev = (target_day(RUN) - timedelta(days=1)).isoformat()
    click("[data-testid=dbr-prev]")
    want_prev = api_counts_here(prev)
    check(f"1366: previous day -> {prev} with the API's numbers", settled(want_prev) and js("document.querySelector('[data-testid=dbr-date]').value") == prev, (shown(), want_prev))
    click("[data-testid=dbr-next]"); click("[data-testid=dbr-next]")
    nxt = (target_day(RUN) + timedelta(days=1)).isoformat()
    want_next = api_counts_here(nxt)
    check(f"1366: next day twice -> {nxt} with the API's numbers", settled(want_next) and js("document.querySelector('[data-testid=dbr-date]').value") == nxt, (shown(), want_next))
    go(f"/admin/reports/daily-bookings?date={D}", 4)
    check("1366: a reload / link with ?date= shows that day", settled(want_D) and js("document.querySelector('[data-testid=dbr-date]').value") == D, shown())
    click("[data-testid=dbr-today]")
    check("1366: Today goes back to today", settled(want_today) and js("document.querySelector('[data-testid=dbr-date]').value") == TODAY, shown())

    # Dark theme: text contrast of the tiles against the card.
    js("document.documentElement.setAttribute('data-theme','dark'); true"); drain(0.5)
    contrast = js("""(() => { const rgb=s=>s.match(/[\\d.]+/g).slice(0,3).map(Number); const L=c=>{const v=c.map(x=>{x/=255;return x<=0.03928?x/12.92:Math.pow((x+0.055)/1.055,2.4)});return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2]};
      const bgOf=e=>{while(e){const b=getComputedStyle(e).backgroundColor; if(b&&!b.endsWith(', 0)')&&b!=='transparent') return b; e=e.parentElement} return 'rgb(255,255,255)'};
      return [...document.querySelectorAll('.dbr-tile__value,.dbr-tile__label,.dbr-tile__sub,.dbr-total__value,.dbr-title')].map(e=>{const a=L(rgb(getComputedStyle(e).color)),b=L(rgb(bgOf(e)));return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)}) })()""") or []
    check("dark: every tile text has contrast >= 4.5", contrast and min(contrast) >= 4.5, contrast)
    shot("dbr-1366-dark")
    js("document.documentElement.setAttribute('data-theme','light'); true"); drain(0.3)
    contrast = js("""(() => { const rgb=s=>s.match(/[\\d.]+/g).slice(0,3).map(Number); const L=c=>{const v=c.map(x=>{x/=255;return x<=0.03928?x/12.92:Math.pow((x+0.055)/1.055,2.4)});return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2]};
      const bgOf=e=>{while(e){const b=getComputedStyle(e).backgroundColor; if(b&&!b.endsWith(', 0)')&&b!=='transparent') return b; e=e.parentElement} return 'rgb(255,255,255)'};
      return [...document.querySelectorAll('.dbr-tile__value,.dbr-tile__label,.dbr-tile__sub,.dbr-total__value,.dbr-title')].map(e=>{const a=L(rgb(getComputedStyle(e).color)),b=L(rgb(bgOf(e)));return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)}) })()""") or []
    check("light: every tile text has contrast >= 4.5", contrast and min(contrast) >= 4.5, contrast)

    viewport(390); go(f"/admin/reports/daily-bookings?date={D}", 4); settled(want_D)
    check("390: no page-wide horizontal scroll", js("document.documentElement.scrollWidth <= window.innerWidth + 1"), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    check("390: every tile inside the viewport", js("[...document.querySelectorAll('.dbr-tile,.dbr-total')].every(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=window.innerWidth+1})"))
    check("390: the numbers are the same", shown() == want_D, shown())
    shot("dbr-390")
    viewport(1366)

    for p, sel in [("/admin/reports/overview", ".ra-title"), ("/admin/reports/library", ".ra"), ("/admin/reports/booking", ".ra")]:
        go(p, 4)
        check(f"other Reports page {p} still opens", wait_for(f"!!document.querySelector('{sel}') && !document.querySelector('.dbr')", 15), js("location.pathname"))

    check("SUPPORT (REPORT.VIEW) signed in", signin(SUPPORT_EMAIL, SUPPORT_PW))
    go(f"/admin/reports/daily-bookings?date={D}", 4)
    check("SUPPORT can open the page by its address and sees the numbers", settled(want_D), shown())
    check("SUPPORT has no Reports menu row (the menu is role-mapped like Reports)", not js("!!document.querySelector('a[href=\"/admin/reports/daily-bookings\"]')"))
    check("SALES signed in", signin(SALES_EMAIL, SALES_PW))
    go("/admin/reports/daily-bookings", 4); drain(1)
    check("SALES (no REPORT.VIEW) does not get the page", not js("!!document.querySelector('[data-testid=dbr-total]')"), js("document.body.innerText.slice(0,200)"))
    check("no uncaught script errors", not ERRORS, ERRORS)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    if fx: print(f"cleanup: fixture rows left {fx.remove()}")
    print(f"cleanup: {staff.remove()} temporary sign-ins soft-deleted")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
