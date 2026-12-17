"""daily-booking-report kit, availability details (17 Dec 2026): headless Chrome checks of the clickable tiles and the
details panel on Admin > Reports & Analysis > Daily Booking Report. LOCAL stack only.
REGALIS_WEB (default http://localhost:8080) must serve a frontend with apply.mjs run, proxying to an API with the
kit (REGALIS_API, default http://127.0.0.1:81). An SMTP sink must answer on 127.0.0.1:2525.

Fixtures on a far-future open IST day A (inserted straight into RegalisWorkSpace_Dev, removed at the end):
a monthly dedicated-desk booking, a 10:00-12:00 hot-desk booking, a 13:00-15:00 calendar block, a meeting-room
booking and a Virtual Office term.

1366: the four tiles are buttons; clicking Desk opens the panel below the tiles, highlights the tile and puts
view=desk in the address; the header summary, every row's status chip (green Available / Partly available, red
Booked), free-time text, timeline (green free, red booked) and booking link agree with the API; the date can change
and the view stays (the panel reloads); a reload keeps it; From / To narrows the status and goes in the address;
"Whole day" clears it; Meeting Room shows the changeover legend; Virtual Office lists the terms with the "no fixed
slots" note; clicking the open tile closes the panel. The panel ignores the top-bar location (all active
locations). 390 px: no page-wide horizontal scroll, rows inside the viewport. Dark theme: row text contrast >= 4.5.
No uncaught script errors. Env: PYLIB (websocket-client), SHOTS_DIR (optional)."""
import base64, json, os, random, subprocess, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, api, one, q, sink_up, sql
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = os.environ.get("REGALIS_WEB", "http://localhost:8080")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
IST = timezone(timedelta(hours=5, minutes=30))
RUN = str(random.randint(1000, 9999))
LOC = 2
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


def utc(d, hhmm):
    hh, mm = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
prefix, note = f"QA-DBU-{RUN}-", f"QA daily-booking-availability-ui {RUN}"
blocks, proc, ws = [], None, None
print(f"run {RUN}  web {BASE}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    CUST_ID, _, _ = staff.make("ucust", "CUSTOMER", f"QA DBU Customer {RUN}", user_type=1)

    A = date(2096, 1, 1) + timedelta(days=int(RUN) % 300)
    while A.weekday() in (5, 6): A += timedelta(days=1)       # A and A+1 open (MON-SAT)
    A1 = A + timedelta(days=1)
    wid = {r[1]: int(r[0]) for r in sql("SELECT WorkspaceId, WorkspaceName FROM MST_Workspace WHERE LocationId=2 AND IsActive=1 AND IsDeleted=0")}
    types = {int(r[0]): int(r[1]) for r in sql("SELECT WorkspaceId, WorkspaceTypeId FROM MST_Workspace")}
    HD1, HD2 = wid["Hot Desk 01"], wid["Hot Desk 02"]
    DD = sorted(v for k, v in wid.items() if k.startswith("Dedicated Desk"))[0]
    MR = sorted(v for v in wid.values() if types[v] == 3)[0]
    seq = [0]

    def booking(w, start, end):
        seq[0] += 1
        s_utc, e_utc = utc(*start), utc(*end)
        return int(one("INSERT INTO TRN_Booking (BookingNumber, CustomerId, LocationId, WorkspaceId, WorkspaceTypeId, BookingDate, StartUtc, EndUtc,"
                       " DurationMinutes, BaseAmount, DiscountAmount, TaxAmount, TotalAmount, Status, PaymentStatus, BookingSource, CreatedByUserId,"
                       " Notes, CreatedDate, IsActive, IsDeleted, BillingMonths, AmountPaid, IsPayLater)"
                       f" OUTPUT inserted.BookingId VALUES ({q(prefix + str(seq[0]))}, {CUST_ID}, {LOC}, {w}, {types[w]}, '{start[0].isoformat()}', '{s_utc}', '{e_utc}',"
                       f" DATEDIFF(MINUTE, '{s_utc}', '{e_utc}'), 1000, 0, 180, 1180, 2, 2, 2, {ADMIN_ID}, {q(note)}, SYSUTCDATETIME(), 1, 0, NULL, 1180, 0)"))

    B_month = booking(DD, (A - timedelta(days=5), "08:00"), (A + timedelta(days=25), "21:00"))
    B_hd1 = booking(HD1, (A, "10:00"), (A, "12:00"))
    B_mr = booking(MR, (A, "10:00"), (A, "11:00"))
    blocks.append(int(one("INSERT INTO TRN_WorkspaceBlock (WorkspaceId, LocationId, StartUtc, EndUtc, BlockReason, ReasonNotes, BlockedByUserId, CreatedBy, CreatedDate, IsActive, IsDeleted)"
                          f" OUTPUT inserted.WorkspaceBlockId VALUES ({HD2}, {LOC}, '{utc(A, '13:00')}', '{utc(A, '15:00')}', 1, {q('QA DBU block ' + RUN)}, {ADMIN_ID}, {ADMIN_ID}, SYSUTCDATETIME(), 1, 0)")))
    seq[0] += 1
    VO = int(one("INSERT INTO TRN_CustomerPass (PassNumber, CustomerId, PassPlanId, LocationId, PassType, PurchaseUtc, ValidFrom, ValidTo, GuestCount,"
                 " Price, TaxAmount, TotalAmount, Status, CreatedDate, IsActive, IsDeleted, IsPayLater, AmountPaid)"
                 f" OUTPUT inserted.CustomerPassId SELECT {q(prefix + 'P' + str(seq[0]))}, {CUST_ID}, PassPlanId, {LOC}, 2, SYSUTCDATETIME(), '{(A - timedelta(days=2)).isoformat()}',"
                 f" '{(A + timedelta(days=28)).isoformat()}', 0, 1000, 180, 1180, 1, SYSUTCDATETIME(), 1, 0, 0, 1180 FROM MST_PassPlan WHERE PlanCode='MEM-VIRTUAL-1M'"))
    print(f"day A {A}", flush=True)

    def av(day, cat, **p):
        qs = "&".join([f"date={day}", f"category={cat}"] + [f"{k}={v}" for k, v in p.items()])
        s, b = api("GET", "/reports/daily-bookings/availability?" + qs, token=TOK)
        assert s == 200, (s, b)
        return b["data"]

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-dbu-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    ERRORS = []

    def note_msg(m):
        if m.get("method") == "Runtime.exceptionThrown":
            ERRORS.append(m["params"]["exceptionDetails"].get("exception", {}).get("description") or m["params"]["exceptionDetails"].get("text"))

    def send(m, **p):
        global mid; mid += 1; ws.send(json.dumps({"id": mid, "method": m, "params": p}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == mid: return r.get("result", {})
            note_msg(r)

    def drain(s):
        end = time.time() + s; ws.settimeout(0.3)
        while time.time() < end:
            try: note_msg(json.loads(ws.recv()))
            except Exception: pass
        ws.settimeout(60)

    def js(x): return send("Runtime.evaluate", expression=x, awaitPromise=True, returnByValue=True).get("result", {}).get("value")
    def go(p, w=4): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n): open(os.path.join(SHOTS, n + ".png"), "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"]))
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
    def click(sel): return js(f"(() => {{ const e=document.querySelector({json.dumps(sel)}); if(!e) return false; e.click(); return true }})()")
    def setv(sel, v):
        return js("(() => { const el=document.querySelector(" + json.dumps(sel) + "); if(!el) return false; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el," + json.dumps(v) + ");"
                  " el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); return true })()")
    def rows():
        return js("[...document.querySelectorAll('[data-testid=dbr-res]')].map(r=>({code:r.dataset.code,status:r.dataset.status,chip:r.querySelector('[data-testid=dbr-chip]')?.textContent,"
                  "chipColour:getComputedStyle(r.querySelector('[data-testid=dbr-chip]')).color,free:r.querySelector('[data-testid=dbr-free]')?.textContent,"
                  "f:[...r.querySelectorAll('.dbr-tl .f')].map(s=>parseFloat(s.style.width)),b:r.querySelectorAll('.dbr-tl .b').length,"
                  "links:[...r.querySelectorAll('[data-testid=dbr-busy-link]')].map(a=>a.getAttribute('href'))}))") or []
    def summary(): return js("document.querySelector('[data-testid=dbr-panel-summary]')?.textContent")
    def panel_ready(day, cat):
        return wait_for(f"(() => {{ const p=document.querySelector('[data-testid=dbr-panel]'); return p && p.dataset.view==='{cat}' && p.getAttribute('aria-busy')==='false' && (p.querySelector('h2')?.textContent||'').includes('{datetime.strptime(str(day), '%Y-%m-%d').strftime('%d %b %Y')}') && !(p.querySelector('[data-testid=dbr-panel-summary]')?.textContent||'').startsWith('Loading') }})()", 20)
    def sum_text(cat, s):
        noun = {"desk": ("desk", "desks"), "cabin": ("cabin", "cabins"), "meetingRoom": ("meeting room", "meeting rooms")}[cat]
        t = f"{s['total']} {noun[0] if s['total'] == 1 else noun[1]}: {s['available']} available, {s['partly']} partly, {s['booked']} booked"
        if s["notAvailable"]: t += f", {s['notAvailable']} not available"
        if s["closed"]: t += f", {s['closed']} closed"
        return t
    def colour_of(var): return js(f"(() => {{ const e=document.createElement('span'); e.style.color='var({var})'; document.body.appendChild(e); const c=getComputedStyle(e).color; e.remove(); return c }})()")

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    viewport(1366)
    check("admin signed in", signin(ADMIN_EMAIL, ADMIN_PW), js("location.pathname"))
    go(f"/admin/reports/daily-bookings?date={A}", 5)
    check("1366: page open on day A", wait_for("!!document.querySelector('[data-testid=dbr-total]')"), js("location.href"))
    tags = js("['desk','cabin','meetingRoom','virtualOffice'].map(k=>{const e=document.querySelector(`[data-testid=dbr-tile-${k}]`);return e&&e.tagName+'|'+e.getAttribute('aria-pressed')})")
    check("1366: the four tiles are buttons, none pressed", tags == ["BUTTON|false"] * 4, tags)
    check("1366: no panel until a tile is clicked", not js("!!document.querySelector('[data-testid=dbr-panel]')"))

    d = av(A, "desk")
    click("[data-testid=dbr-tile-desk]")
    check("1366: clicking Desk opens the panel for day A", panel_ready(A, "desk"), js("document.querySelector('[data-testid=dbr-panel]')?.outerHTML.slice(0,200)"))
    check("1366: the Desk tile is highlighted and pressed", js("(() => { const e=document.querySelector('[data-testid=dbr-tile-desk]'); return e.classList.contains('dbr-tile--on') && e.getAttribute('aria-pressed')==='true' })()"))
    check("1366: the address carries view=desk", "view=desk" in js("location.search") and f"date={A}" in js("location.search"), js("location.search"))
    check("1366: the panel sits below the tiles", js("document.querySelector('[data-testid=dbr-panel]').getBoundingClientRect().top > document.querySelector('[data-testid=dbr-tile-desk]').getBoundingClientRect().bottom"))
    check(f"1366: header summary '{sum_text('desk', d['summary'])}'", summary() == sum_text("desk", d["summary"]), summary())
    R = {r["code"]: r for r in rows()}
    check("1366: one row per desk, same status as the API", sorted(R) == sorted(x["code"] for x in d["resources"]) and all(R[x["code"]]["status"] == x["status"] for x in d["resources"]),
          ([(k, v["status"]) for k, v in R.items()], [(x["code"], x["status"]) for x in d["resources"]]))
    # The app's badge--success / badge--danger (light theme uses darker shades of the same green and red for contrast).
    def hue(c):
        r_, g_, b_ = [int(x) for x in c[c.index("(") + 1:c.index(")")].split(",")[:3]]
        return "green" if g_ > r_ and g_ > b_ else ("red" if r_ > g_ and r_ > b_ else "other")
    chips_ok = all((r["chip"] in ("Available", "Partly available") and hue(r["chipColour"]) == "green") or (r["chip"] == "Booked" and hue(r["chipColour"]) == "red") for r in R.values())
    check("1366: chips green for Available / Partly available, red for Booked", chips_ok, [(r["code"], r["chip"], r["chipColour"]) for r in R.values()])
    api_by = {x["code"]: x for x in d["resources"]}
    code_hd1 = next(x["code"] for x in d["resources"] if x["workspaceId"] == HD1)
    code_hd2 = next(x["code"] for x in d["resources"] if x["workspaceId"] == HD2)
    code_dd = next(x["code"] for x in d["resources"] if x["workspaceId"] == DD)
    check("1366: hot desk 1 partly, 'Free 08:00-10:00, 12:00-21:00', timeline green + red", R[code_hd1]["chip"] == "Partly available" and R[code_hd1]["free"] == "Free 08:00-10:00, 12:00-21:00"
          and len(R[code_hd1]["f"]) == 2 and R[code_hd1]["b"] == 1, R[code_hd1])
    check("1366: the booked part links to the booking", R[code_hd1]["links"] == [f"/admin/bookings?booking={B_hd1}"], R[code_hd1]["links"])
    check("1366: blocked hot desk 2 shows 'Blocked' and no booking link", "Blocked" in js(f"document.querySelector('[data-code=\"{code_hd2}\"]').textContent") and not R[code_hd2]["links"], R[code_hd2])
    check("1366: the monthly dedicated desk is Booked, red only, its term shown", R[code_dd]["chip"] == "Booked" and not R[code_dd]["f"] and R[code_dd]["b"] == 1
          and "All day" in js(f"document.querySelector('[data-code=\"{code_dd}\"]').textContent") and str(A.year) in js(f"document.querySelector('[data-code=\"{code_dd}\"]').textContent"), R[code_dd])
    free_all = [r for r in R.values() if r["status"] == "available"]
    check("1366: available desks: 'Free all day', one green bar over the whole timeline", free_all and all(r["free"] == "Free all day" and r["f"] == [100] and r["b"] == 0 for r in free_all), free_all[:2])
    check("1366: the hot-desk monthly-picker note is shown once under the list, not on each row",
          "monthly picker" in (js("document.querySelector('[data-testid=dbr-shared-note]')?.textContent") or "") and "monthly picker" not in js(f"document.querySelector('[data-code=\"{code_hd1}\"]').textContent"))
    diff_api = d["passesWithoutResource"]
    check("1366: passes without a desk are mentioned when there are any", (diff_api == 0) == (not js("!!document.querySelector('[data-testid=dbr-passes-note]')")), diff_api)
    shot("dbr-av-1366-desk")

    # From / To
    setv("[data-testid=dbr-from]", "12:00"); setv("[data-testid=dbr-to]", "14:00"); click("[data-testid=dbr-apply]")
    ok = wait_for(f"(() => {{ const r=document.querySelector('[data-code=\"{code_hd1}\"]'); return location.search.includes('from=12%3A00') && location.search.includes('to=14%3A00') && r && r.dataset.status==='available' }})()", 15)
    check("1366: From 12:00 To 14:00 -> address has from/to, hot desk 1 now Available, free 12:00-14:00",
          ok and js(f"document.querySelector('[data-code=\"{code_hd1}\"] [data-testid=dbr-free]').textContent") == "Free 12:00-14:00", (js("location.search"), rows()[:3]))
    check("1366: hot desk 2 (blocked 13-15) is Partly available in that window", js(f"document.querySelector('[data-code=\"{code_hd2}\"]').dataset.status") == "partly")
    check("1366: the hours outside the window are shaded", js(f"document.querySelectorAll('[data-code=\"{code_hd1}\"] .dbr-tl .o').length") == 2)
    setv("[data-testid=dbr-from]", "15:00"); setv("[data-testid=dbr-to]", "11:00")
    check("1366: From after To -> message and Apply disabled", js("document.querySelector('[data-testid=dbr-apply]').disabled") and "From must be before To" in js("document.querySelector('[data-testid=dbr-panel]').textContent"))
    click("[data-testid=dbr-whole-day]")
    check("1366: 'Whole day' clears from/to", wait_for(f"!location.search.includes('from=') && document.querySelector('[data-code=\"{code_hd1}\"]')?.dataset.status==='partly'", 15), js("location.search"))

    # date change keeps the view; reload keeps it
    d1 = av(A1, "desk")
    click("[data-testid=dbr-next]")
    check(f"1366: next day -> the panel stays on Desk and reloads for {A1}", panel_ready(A1, "desk") and "view=desk" in js("location.search") and summary() == sum_text("desk", d1["summary"]), (summary(), js("location.search")))
    go(f"/admin/reports/daily-bookings?date={A}&view=desk", 5)
    check("1366: a reload with &view=desk opens the panel", panel_ready(A, "desk") and summary() == sum_text("desk", d["summary"]), summary())

    # top-bar location does not narrow the panel (all active locations)
    check("1366: the panel shows real occupancy at every active location (no locationId sent)", len(rows()) == len(av(A, "desk")["resources"]))

    # meeting room
    m = av(A, "meetingRoom")
    click("[data-testid=dbr-tile-meetingRoom]")
    check("1366: Meeting Room tile switches the panel (view=meetingRoom)", panel_ready(A, "meetingRoom") and "view=meetingRoom" in js("location.search") and summary() == sum_text("meetingRoom", m["summary"]), summary())
    check("1366: only one tile highlighted", js("document.querySelectorAll('.dbr-tile--on').length") == 1)
    gap = m["meetingRoomGapMinutes"]
    check(f"1366: the {gap}-min changeover is in the legend", f"{gap}-min changeover" in js("document.querySelector('.dbr-legend').textContent"), js("document.querySelector('.dbr-legend')?.textContent"))
    code_mr = next(x["code"] for x in m["resources"] if x["workspaceId"] == MR)
    want_free = "Free " + ", ".join(f"{x['from']}-{x['to']}" for x in next(x for x in m["resources"] if x["workspaceId"] == MR)["freeRanges"])
    check(f"1366: the meeting room booked 10:00-11:00 shows '{want_free}'", js(f"document.querySelector('[data-code=\"{code_mr}\"] [data-testid=dbr-free]').textContent") == want_free)
    shot("dbr-av-1366-meeting-room")

    # cabin
    c = av(A, "cabin")
    click("[data-testid=dbr-tile-cabin]")
    check("1366: Cabin panel agrees with the API", panel_ready(A, "cabin") and summary() == sum_text("cabin", c["summary"])
          and sorted((r["code"], r["status"]) for r in rows()) == sorted((x["code"], x["status"]) for x in c["resources"]), (summary(), rows()))

    # virtual office
    v = av(A, "virtualOffice")
    click("[data-testid=dbr-tile-virtualOffice]")
    check("1366: Virtual Office panel opens (view=virtualOffice)", panel_ready(A, "virtualOffice") and "view=virtualOffice" in js("location.search"))
    n_terms = js("document.querySelectorAll('[data-testid=dbr-term]').length")
    check(f"1366: one row per Virtual Office term ({len(v['terms'])}), this run's term among them", n_terms == len(v["terms"]) and f"QA DBU Customer {RUN}" in js("document.querySelector('[data-testid=dbr-terms]').textContent"), n_terms)
    if not v["resources"]:
        check("1366: no Virtual Office workspaces -> the 'no fixed number of slots' note", "no fixed number of slots" in (js("document.querySelector('[data-testid=dbr-vo-note]')?.textContent") or ""))
    check("1366: the panel header counts the terms", summary().startswith(f"{len(v['terms'])} Virtual Office term"), summary())
    shot("dbr-av-1366-virtual-office")
    click("[data-testid=dbr-tile-virtualOffice]")
    check("1366: clicking the open tile closes the panel and drops view from the address",
          wait_for("!document.querySelector('[data-testid=dbr-panel]') && !location.search.includes('view=')", 10), js("location.search"))

    # keyboard
    js("document.querySelector('[data-testid=dbr-tile-desk]').focus(); true")
    send("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
    send("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
    check("1366: Enter on a focused tile opens its panel", panel_ready(A, "desk"))

    # dark theme
    js("document.documentElement.setAttribute('data-theme','dark'); true"); drain(0.5)
    contrast = js("""(() => { const rgb=s=>s.match(/[\\d.]+/g).slice(0,3).map(Number); const L=c=>{const v=c.map(x=>{x/=255;return x<=0.03928?x/12.92:Math.pow((x+0.055)/1.055,2.4)});return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2]};
      const bgOf=e=>{while(e){const b=getComputedStyle(e).backgroundColor; if(b&&!b.endsWith(', 0)')&&b!=='transparent') return b; e=e.parentElement} return 'rgb(255,255,255)'};
      return [...document.querySelectorAll('.dbr-row__name,.dbr-av__title,.dbr-av__sum,.dbr-free,.dbr-busy span:not(.dbr-muted)')].map(e=>{const a=L(rgb(getComputedStyle(e).color)),b=L(rgb(bgOf(e)));return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)}) })()""") or []
    check("dark: panel text contrast >= 4.5", contrast and min(contrast) >= 4.5, contrast)
    shot("dbr-av-1366-dark")
    js("document.documentElement.setAttribute('data-theme','light'); true"); drain(0.3)

    # 390 px
    viewport(390); go(f"/admin/reports/daily-bookings?date={A}&view=desk", 5)
    check("390: the panel opens from the address", panel_ready(A, "desk"))
    check("390: no page-wide horizontal scroll", js("document.documentElement.scrollWidth <= window.innerWidth + 1"), js("[document.documentElement.scrollWidth, window.innerWidth]"))
    check("390: every row and timeline inside the viewport", js("[...document.querySelectorAll('[data-testid=dbr-res],.dbr-tl')].every(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=window.innerWidth+1})"))
    shot("dbr-av-390-desk")
    click("[data-testid=dbr-tile-virtualOffice]"); panel_ready(A, "virtualOffice")
    check("390: Virtual Office terms fit the viewport", js("document.documentElement.scrollWidth <= window.innerWidth + 1"))
    shot("dbr-av-390-virtual-office")
    viewport(1366)
    check("no uncaught script errors", not ERRORS, ERRORS)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    like = q(prefix + "%")
    sql(f"DELETE FROM TRN_Booking WHERE Notes={q(note)} AND BookingNumber LIKE {like}; DELETE FROM TRN_CustomerPass WHERE PassNumber LIKE {like}")
    for k in blocks: sql(f"DELETE FROM TRN_WorkspaceBlock WHERE WorkspaceBlockId={k}")
    left = int(one(f"SELECT COUNT(*) FROM TRN_Booking WHERE BookingNumber LIKE {like}") or 0) + int(one(f"SELECT COUNT(*) FROM TRN_CustomerPass WHERE PassNumber LIKE {like}") or 0)
    print(f"cleanup: fixtures left {left}; {staff.remove()} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
