"""booking-detail-link kit (3 Dec 2026): headless Chrome checks, LOCAL stack only.
http://localhost:8080 (the repo's frontend/) -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev.
No mail is sent: customers, bookings and notifications are inserted with SQL and the API is only read.

  A  1366 px, customer A signed in. For each fixture booking (Desk: hot desk + dedicated desk monthly; Cabin monthly;
     Meeting Room: meeting room + board room pay-later part paid; a cancelled hot desk) a "View booking" notification:
     open /notifications, click its link -> /bookings/{id} (not the 404 page), the details page shows booking ID, type,
     space (name + code), date (a from-to range when it spans days), IST time + duration, amount with PAID / TO PAY and
     the status badge, each worked out here from the database row. One link is also followed from the notification
     dialog. No uncaught script error or console error on the details pages.
  B  390 px: the details page fits (no sideways scroll, every row inside the viewport)
  C  row scoping and bad ids: A opening /bookings/{B's id}, /bookings/abc and a non-existent id shows the
     "Booking not found" card and nothing of B's booking; the back link goes to /bookings
  D  regression: /bookings list (three tabs, A's bookings, Cancel actions and their confirm dialog, dismissed);
     /notifications other links (/passes/my, /invoices, /wallet) open their pages; /nope and /bookings/1/x show the 404 page

Creates qa-bd-<run>-*@example.test customers, bookings ~10 days ahead and notifications; at the end the bookings are
cancelled + soft-deleted, notifications and customers soft-deleted. Sign-ins: qa_accounts.py.
Env: PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/booking-detail-link/evidence, not committed)."""
import base64, datetime as dt, json, os, random, re, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import one, sql
import bd_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
RUN = str(random.randint(10000, 99999))
H, D, M = dt.timedelta(hours=1), dt.timedelta(days=1), dt.timedelta(minutes=1)
STATUS = {1: "Pending payment", 2: "Confirmed", 3: "Checked in", 4: "Completed", 5: "Cancelled", 6: "Expired", 7: "No show"}
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:500]), flush=True)


# ---- expected display values, worked out here (en-IN, Asia/Kolkata) -----------------------------------------------
def d_ist(utc):
    t = utc + fx.IST
    return f"{t.day:02d} {t.strftime('%b')} {t.year}"


def t_ist(utc):
    t = utc + fx.IST
    return f"{int(t.strftime('%I')):02d}:{t.minute:02d} {t.strftime('%p').lower()}"


def inr(x):
    rupees, paise = f"{x:.2f}".split(".")
    head, tail = rupees[:-3], rupees[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:]); head = head[:-2]
    if head: groups.insert(0, head)
    return "\u20b9" + ",".join(groups + [tail]) + "." + paise if groups else "\u20b9" + tail + "." + paise


def dur(mins, months=None):
    # Same rule as the page: billing months first, then whole days for 24 h or more, else hours + minutes.
    if months: return f"{months} month{'' if months == 1 else 's'}"
    if mins >= 1440:
        d = int(mins / 1440 + 0.5)
        return f"{d} day{'' if d == 1 else 's'}"
    h, m = divmod(mins, 60)
    return " ".join(x for x in [f"{h} hour{'' if h == 1 else 's'}" if h else "", f"{m} min" if m else ""] if x)


def norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u2009", " ").replace("\u202f", " ")).strip()


def db_row(bid):
    r = sql("SELECT b.BookingNumber, t.TypeName, w.WorkspaceName, w.WorkspaceCode, CONVERT(varchar(23), b.StartUtc, 126),"
            " CONVERT(varchar(23), b.EndUtc, 126), b.DurationMinutes, CAST(b.TotalAmount AS varchar(30)), CAST(b.AmountPaid AS varchar(30)),"
            " b.Status, b.IsPayLater, ISNULL(b.BillingMonths, 0) FROM TRN_Booking b JOIN MST_Workspace w ON w.WorkspaceId=b.WorkspaceId"
            f" JOIN MST_WorkspaceType t ON t.WorkspaceTypeId=b.WorkspaceTypeId WHERE b.BookingId={bid}")[0]
    return dict(number=r[0], type=r[1], name=r[2], code=r[3], start=fx.parse(r[4]), end=fx.parse(r[5]), mins=int(r[6]),
                total=float(r[7]), paid=float(r[8]), status=int(r[9]), paylater=r[10] == "1", months=int(r[11]))


def expected(bid):
    b = db_row(bid)
    same = d_ist(b["start"]) == d_ist(b["end"])
    due = max(0.0, b["total"] - b["paid"])
    if b["status"] in (5, 6): tag = ""
    elif b["paylater"]: tag = "TO PAY" if due > 0 else "PAID"
    else: tag = "TO PAY" if b["status"] == 1 else "PAID"
    amount = inr(b["total"]) + (" " + tag if tag else "") + (f" {inr(due)} due at the front desk" if tag == "TO PAY" and b["paylater"] else "")
    return b, {
        "bd-number": b["number"],
        "bd-type": b["type"],
        "bd-space": f"{b['name']} ({b['code']})",
        "bd-date": d_ist(b["start"]) if same else f"{d_ist(b['start'])} \u2013 {d_ist(b['end'])}",
        "bd-time": f"{t_ist(b['start'])} \u2013 {t_ist(b['end'])} IST" + (" " + dur(b["mins"], b["months"]) if b["mins"] > 0 or b["months"] else ""),
        "bd-amount": amount,
        "bd-status": STATUS[b["status"]],
    }


proc, ws = None, None
print(f"run {RUN}", flush=True)
try:
    a_id, a_em, a_pw = fx.customer(RUN, "ui-a")
    b_id, b_em, b_pw = fx.customer(RUN, "ui-b")
    day0 = dt.datetime.combine(fx.today_ist() + 10 * D, dt.time(10, 0)) - fx.IST   # 10 days ahead, 10:00 IST
    A = {
        "desk-hot": fx.booking(RUN, a_id, "DEK-D-05", day0, day0 + 3 * H, base=300, tax=54),
        "desk-dedicated-month": fx.booking(RUN, a_id, "DDK-D-12", day0 - 2 * H, day0 - 2 * H + 30 * D + 13 * H, base=2000, tax=360),
        "cabin-month": fx.booking(RUN, a_id, "CAB-C-02", day0 + D - 2 * H, day0 + 31 * D + 11 * H, base=100000, tax=18000),
        "meeting-room": fx.booking(RUN, a_id, "MER-M-01", day0 + 2 * D, day0 + 2 * D + 2 * H + 30 * M, base=1234.56, tax=222.22),
        "board-room-paylater": fx.booking(RUN, a_id, "BDR-M-03", day0 + 3 * D, day0 + 3 * D + H, base=1000, tax=180, pay=1, paylater=1, paid=500),
        "desk-cancelled": fx.booking(RUN, a_id, "DEK-D-04", day0 + 5 * D, day0 + 5 * D + 2 * H, base=200, tax=36, status=5, pay=4, paid=0),
    }
    Bb = fx.booking(RUN, b_id, "DEK-D-03", day0 + 4 * D, day0 + 4 * D + 2 * H, base=500, tax=90)
    for k, (bid, num, _, _) in A.items():
        fx.booking_note(a_id, bid, num)
    fx.booking_note(b_id, Bb[0], Bb[1])
    fx.notification(a_id, "Pass activated", f"QA BD {RUN}: pass fixture.", "View passes", "/passes/my")
    fx.notification(a_id, "Invoice ready", f"QA BD {RUN}: invoice fixture.", "View invoice", "/invoices")
    fx.notification(a_id, "Wallet topped up", f"QA BD {RUN}: wallet fixture.", "Open wallet", "/wallet")

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-bd-{RUN}",
                             "--no-first-run", "--disable-gpu", f"--user-agent={UA}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    ERRORS, CONSOLE, APIFAIL = [], [], []

    def note(m):
        meth = m.get("method")
        if meth == "Runtime.exceptionThrown":
            ERRORS.append(m["params"]["exceptionDetails"].get("exception", {}).get("description") or m["params"]["exceptionDetails"].get("text"))
        elif meth == "Runtime.consoleAPICalled" and m["params"]["type"] in ("error", "assert"):
            CONSOLE.append(" ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"]))
        elif meth == "Network.responseReceived" and "/api/" in m["params"]["response"]["url"] and m["params"]["response"]["status"] >= 400:
            APIFAIL.append((time.strftime("%H:%M:%S"), m["params"]["response"]["status"], m["params"]["response"]["url"].replace(BASE, "")))
        elif meth == "Log.entryAdded" and m["params"]["entry"]["level"] == "error":
            CONSOLE.append(m["params"]["entry"].get("text", "") + " " + m["params"]["entry"].get("url", ""))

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
    def go(p, w=3): send("Page.navigate", url=BASE + p); drain(w)
    def shot(n):
        p = os.path.join(SHOTS, n + ".png")
        open(p, "wb").write(base64.b64decode(send("Page.captureScreenshot", format="png", captureBeyondViewport=False)["data"]))
        return p
    def wait_for(cond, s=15):
        end = time.time() + s
        while time.time() < end:
            if js(cond): return True
            drain(0.3)
        return bool(js(cond))
    def viewport(w): send("Emulation.setDeviceMetricsOverride", width=w, height=900 if w > 500 else 844, deviceScaleFactor=1, mobile=w < 500)
    def path(): return js("location.pathname")
    def is404(): return bool(js("!!document.querySelector('.error-page') && document.body.innerText.includes('Page not found')"))
    def text(tid): return norm(js(f"document.querySelector('[data-testid={tid}]')?.innerText"))
    def spa(p):  # client-side navigation, like a link click
        js(f"history.pushState(null,'',{json.dumps(p)}); dispatchEvent(new PopStateEvent('popstate')); true"); drain(0.5)

    def signin(email, pw):
        done = "!['/login','/verify-otp','/onboarding'].includes(location.pathname) && !!document.querySelector('.sidebar, nav, main')"
        for attempt in range(5):
            js("localStorage.clear(); sessionStorage.clear(); true"); go("/login", 3)
            js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
               + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
            if wait_for(done, 15): return True
            print(f"  (sign-in refused, attempt {attempt + 1}; waiting for the rate-limit window)", flush=True)
            drain(20)
        return False

    def hit429(mark): return any(x[1] == 429 for x in APIFAIL[mark:])

    def load(url, cond, s=15):
        """Navigate and wait for cond. The API's per-IP rate limit (429) can refuse a page's calls when the scripts run
        back to back; that is the environment, not the page, so wait for the window and load again (max 4 times)."""
        for _ in range(4):
            mark = len(APIFAIL); go(url, 1)
            ok = wait_for(cond, s)
            if not hit429(mark): return ok
            print(f"  (429 from the API rate limit on {url}; waiting 25 s and loading again)", flush=True); drain(25)
        return False

    DETAIL_OR_MISSING = "!!document.querySelector('[data-testid=booking-detail]') || !!document.querySelector('[data-testid=booking-detail-missing]')"

    def open_notifications():
        return load("/notifications", "!!document.querySelector('a[href^=\"/bookings/\"]')")

    def click_link(href, inside="document"):
        return js(f"(() => {{ const a=[...{inside}.querySelectorAll('a')].find(x => x.getAttribute('href')==={json.dumps(href)}); if (!a) return false; a.click(); return true }})()")

    def detail_values():
        return {t: text(t) for t in ["bd-number", "bd-type", "bd-space", "bd-date", "bd-time", "bd-amount", "bd-status"]}

    send("Page.enable"); send("Runtime.enable"); send("Log.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)
    send("Network.setUserAgentOverride", userAgent=UA)

    # ---- A 1366 -------------------------------------------------------------------------------------------------
    viewport(1366)
    check("A.0 customer A signs in", signin(a_em, a_pw), path())
    n = 0
    for k, (bid, num, _, _) in A.items():
        n += 1
        ok_list = open_notifications()
        href = f"/bookings/{bid}"
        has = bool(js(f"[...document.querySelectorAll('a')].some(a => a.getAttribute('href')==={json.dumps(href)} && a.textContent.trim()==='View booking')"))
        check(f"A.{k}.1 /notifications lists a 'View booking' link to {href}", ok_list and has)
        ERRORS.clear(); CONSOLE.clear()
        mark = len(APIFAIL)
        clicked = click_link(href)
        landed = wait_for(f"location.pathname==={json.dumps(href)} && (!!document.querySelector('[data-testid=booking-detail]') || !!document.querySelector('.error-page') || !!document.querySelector('[data-testid=booking-detail-missing]'))", 15)
        if hit429(mark):
            print(f"  (429 from the API rate limit on {href}; loading it again)", flush=True); drain(25)
            ERRORS.clear(); CONSOLE.clear(); landed = load(href, DETAIL_OR_MISSING)
        drain(0.8)
        p = shot(f"bd-{n:02d}-{k}-1366")
        check(f"A.{k}.2 clicking it lands on {href}, not the 404 page", clicked and landed and path() == href and not is404()
              and bool(js("!!document.querySelector('[data-testid=booking-detail]')")), (path(), is404(), p))
        check(f"A.{k}.3 data-booking-id = {bid}", js("document.querySelector('[data-testid=booking-detail]')?.dataset.bookingId") == str(bid))
        b, want = expected(bid)
        got = detail_values()
        diff = {t: (got.get(t), want[t]) for t in want if got.get(t) != norm(want[t])}
        check(f"A.{k}.4 every row equals the database ({b['type']}, {b['name']})", not diff, (diff, p))
        check(f"A.{k}.5 page title 'Booking {num}', page shell visible (sidebar / header)",
              norm(js("document.querySelector('.page-header__title')?.innerText")) == f"Booking {num}" and bool(js("!!document.querySelector('.sidebar, aside')")),
              js("document.querySelector('.page-header__title')?.innerText"))
        # /api/profile/photo answers 404 for every customer without a photo (the header avatar, polled; not this kit)
        cons = [c for c in CONSOLE if "/api/profile/photo" not in c]
        check(f"A.{k}.6 no uncaught script or console error on the details page", not ERRORS and not cons, (ERRORS, cons))

    cab = A["cabin-month"]
    load(f"/bookings/{cab[0]}", "!!document.querySelector('[data-testid=booking-detail]')")
    check("A.7 the monthly cabin shows a from-to date range",
          text("bd-date") == f"{d_ist(cab[2])} \u2013 {d_ist(cab[3])}" and d_ist(cab[2]) != d_ist(cab[3]), text("bd-date"))
    mr = A["meeting-room"]
    load(f"/bookings/{mr[0]}", "!!document.querySelector('[data-testid=booking-detail]')")
    check("A.8 the same-day meeting room shows one date, '2 hours 30 min'", text("bd-date") == d_ist(mr[2]) and text("bd-time").endswith("2 hours 30 min"),
          (text("bd-date"), text("bd-time")))

    # follow one link from the notification dialog (row click opens it)
    hb = A["desk-hot"]
    open_notifications()
    js(f"(() => {{ const a=[...document.querySelectorAll('a')].find(x => x.getAttribute('href')==='/bookings/{hb[0]}'); const row=a.closest('tr'); row.querySelector('td div div').click(); return true }})()")
    dlg = wait_for("!!document.querySelector('[data-rg=notification-detail]')", 10)
    shot("bd-07-notification-dialog-1366")
    clicked = click_link(f"/bookings/{hb[0]}", "document.querySelector('[data-rg=notification-detail]')")
    check("A.9 the notification dialog's 'View booking' link also opens the details page",
          dlg and clicked and wait_for(f"location.pathname==='/bookings/{hb[0]}' && !!document.querySelector('[data-testid=booking-detail]')", 15)
          and not js("!!document.querySelector('[data-rg=notification-detail]')"), (dlg, clicked, path()))

    # direct load (full page load of the deep link, as from an e-mail or a bookmark)
    check("A.10 a full page load of /bookings/{id} works too", load(f"/bookings/{cab[0]}", "!!document.querySelector('[data-testid=booking-detail]')") and not is404())
    js("document.querySelector('[data-testid=booking-detail-back]').click(); true")
    check("A.11 the back link goes to /bookings", wait_for("location.pathname==='/bookings'", 10), path())

    # ---- B 390 --------------------------------------------------------------------------------------------------
    viewport(390)
    load(f"/bookings/{A['board-room-paylater'][0]}", "!!document.querySelector('[data-testid=booking-detail]')"); drain(0.8)
    p = shot("bd-08-board-room-paylater-390")
    check("B.1 390 px: no sideways scroll", js("document.documentElement.scrollWidth <= innerWidth + 1") is True,
          js("[document.documentElement.scrollWidth, innerWidth]"))
    r = js("[...document.querySelectorAll('[data-testid^=bd-]')].map(e => { const r=e.getBoundingClientRect(); return [e.dataset.testid, r.left, r.right] })")
    check("B.2 390 px: every detail value inside the viewport", r and all(x[1] >= 0 and x[2] <= 391 for x in r), (r, p))
    viewport(1366)

    # ---- C scoping and bad ids ----------------------------------------------------------------------------------
    for tag, url in [("other-customer", f"/bookings/{Bb[0]}"), ("abc", "/bookings/abc"), ("missing-id", "/bookings/987654321"), ("zero", "/bookings/0")]:
        shown = load(url, DETAIL_OR_MISSING)
        drain(0.5)
        p = shot(f"bd-09-missing-{tag}-1366")
        body = js("document.body.innerText") or ""
        check(f"C.{tag}.1 {url}: 'Booking not found' card, no details, not the 404 page",
              shown and js("!!document.querySelector('[data-testid=booking-detail-missing]')") and "Booking not found" in body
              and not js("!!document.querySelector('[data-testid=booking-detail]')") and not is404(), (path(), body[:300], p))
        if tag == "other-customer":
            check("C.other-customer.2 nothing of B's booking on the page", Bb[1] not in body and "Hot Desk 03" not in body
                  and "DEK-D-03" not in body and f"QA BD {RUN} ui-b" not in body, body[:400])
    js("document.querySelector('[data-testid=booking-detail-back]').click(); true")
    check("C.back the back link from the not-found card goes to /bookings", wait_for("location.pathname==='/bookings'", 10), path())

    # ---- D regression -------------------------------------------------------------------------------------------
    listed = load("/bookings", f"document.body.innerText.includes({json.dumps(A['desk-hot'][1])})")
    drain(0.5)
    shot("bd-10-my-bookings-1366")
    tabs = js("[...document.querySelectorAll('.wizard-steps .wizard-step')].map(b => b.textContent.trim().toLowerCase())")
    check("D.1 /bookings loads with its three tabs", listed and tabs and len(tabs) == 3 and "cancelled" in tabs[2], tabs)
    up = [A[k][1] for k in ("desk-hot", "desk-dedicated-month", "cabin-month", "meeting-room", "board-room-paylater")]
    body = js("document.body.innerText")
    check("D.2 Upcoming lists A's five confirmed bookings and not B's", all(x in body for x in up) and Bb[1] not in body, [x for x in up if x not in body])
    cancels = js("[...document.querySelectorAll('.row-actions button')].filter(b => b.textContent.trim()==='Cancel').length")
    check("D.3 each upcoming booking has its Cancel action", (cancels or 0) >= 5, cancels)
    js(f"(() => {{ const row=[...document.querySelectorAll('tr')].find(r => r.innerText.includes({json.dumps(A['desk-hot'][1])})); row.querySelector('.row-actions button').click(); return true }})()")
    dlg = wait_for(f"[...document.querySelectorAll('.modal')].some(m => m.innerText.includes('Cancel {A['desk-hot'][1]}?'))", 10)
    shot("bd-11-cancel-dialog-1366")
    js("(() => { const b=[...document.querySelectorAll('.modal button')].find(x => /^(keep|close|no|back)/i.test(x.textContent.trim()) || x.getAttribute('aria-label')==='Close'); b && b.click(); return !!b })()")
    drain(1)
    st = one(f"SELECT Status FROM TRN_Booking WHERE BookingId={A['desk-hot'][0]}")
    check("D.4 Cancel opens its confirm dialog; dismissing it leaves the booking Confirmed", dlg and st == "2"
          and not js("!!document.querySelector('.modal')"), (dlg, st))
    js("[...document.querySelectorAll('.wizard-steps .wizard-step')][2].click(); true")
    ok = wait_for(f"document.body.innerText.includes({json.dumps(A['desk-cancelled'][1])})", 15)
    p = shot("bd-11b-cancelled-tab-1366")
    check("D.5 the Cancelled tab lists the cancelled booking", ok, (p, APIFAIL[-3:]))

    for href, label in [("/passes/my", "View passes"), ("/invoices", "View invoice"), ("/wallet", "Open wallet")]:
        open_notifications()
        clicked = click_link(href)
        ok = clicked and wait_for(f"location.pathname==={json.dumps(href)}", 10)
        drain(1.5)
        p = shot(f"bd-12-link{href.replace('/', '-')}-1366")
        check(f"D.6 notification link '{label}' -> {href} opens its page (not 404, not forbidden)", ok and not is404()
              and path() == href and "/forbidden" not in path(), (path(), p))

    for url in ["/nope", "/bookings/1/x"]:
        go(url, 1)
        ok = wait_for("!!document.querySelector('.error-page')", 10)
        p = shot(f"bd-13-404{url.replace('/', '-')}-1366")
        check(f"D.7 {url} still shows the 404 page", ok and is404(), (path(), p))

    print("  API calls answered >= 400 during the run:", sorted({(st, u) for _, st, u in APIFAIL}), flush=True)
    print("  console errors since the last details page:", CONSOLE[:8], flush=True)
    check("E.1 no uncaught script errors after the details pages (bad ids, list, other links, 404)", not ERRORS, ERRORS)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    nb, nn, nc = fx.cleanup()
    print(f"cleanup: {nb} test bookings cancelled + soft-deleted, {nn} notifications and {nc} test customers soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
