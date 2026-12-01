"""booking-start-end-popup kit (1 Dec 2026): headless Chrome checks, LOCAL stack only.
http://localhost:8080 -> API :81 (D:\\Regalis\\local-dev\\api), Dev DB RegalisWorkSpace_Dev; mail to the SMTP sink on
127.0.0.1:2525 (stops first if nothing answers there; the test customers register through the real flow).

  A  1366 px. A customer with a missed start (desk, still running), a missed end (meeting room, 2 h ago), an old end
     (cabin, 8 days ago), a cancelled running booking, and a booking that starts ~2 minutes after sign-in:
     the two due pop-ups show one after another (oldest first), exact titles and text, the workspace name and IST
     time as a subtitle, crown, OK in the footer, the app's modal; OK marks each seen; the old and cancelled ones
     never show; with the portal open, the upcoming booking's "Started" pop-up appears live when its time is reached;
     reload and a new sign-in: nothing again (once per booking)
  B  390 px. A missed start: the pop-up fits the screen, no sideways scroll, OK is full width; the close button also
     marks it seen
  C  Welcome first: a newly registered customer (welcome not yet seen) with a due booking pop-up: the welcome pop-up
     shows alone (the booking pop-ups are not even asked for), and after Get Started the booking pop-up follows
  D  admin portal: no pop-up and no call to /api/customer/booking-popups
  E  no uncaught script errors

Creates qa-bp-<run>-*@example.test customers with bookings; at the end the bookings are cancelled and soft-deleted,
their pop-up rows deleted and the customers soft-deleted. Sign-ins: qa_accounts.py.
Env: SINK_MAIL_DIR, PYLIB (websocket-client), SHOTS_DIR (optional; default deploy/booking-start-end-popup/evidence,
not committed)."""
import base64, datetime as dt, json, os, random, subprocess, sys, time, urllib.request
sys.path.insert(0, os.environ.get("PYLIB", ""))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import websocket
from qa_accounts import TempStaff, admin_signin, sink_up
import bp_fixtures as fx
sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(HERE, "..", "evidence")); os.makedirs(SHOTS, exist_ok=True)
BASE = "http://localhost:8080"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
RUN = str(random.randint(10000, 99999))
STARTED = ("Your Booking Has Started!", "Your booked workspace is now ready. Enjoy your time at Regalis Workspace!")
ENDED = ("Your Booking Has Ended!", "Your scheduled booking time has ended. Thank you for choosing Regalis Workspace. We hope you had a great experience!")
H, D, M = dt.timedelta(hours=1), dt.timedelta(days=1), dt.timedelta(minutes=1)
results = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:400]), flush=True)


def ist_label(utc):
    """The subtitle's time, as the pop-up formats it (en-IN, Asia/Kolkata), built here independently."""
    t = utc + fx.IST
    return f"{t.day:02d} {t.strftime('%b')} {t.year}, {int(t.strftime('%I')):02d}:{t.minute:02d} {t.strftime('%p').lower()}"


if not sink_up(): raise SystemExit("No SMTP sink answering on 127.0.0.1:2525.")
staff = TempStaff(RUN)
proc, ws = None, None
print(f"run {RUN}", flush=True)
try:
    TOK, ADMIN_EMAIL, ADMIN_PW, ADMIN_ID = admin_signin(staff)
    a_id, a_em, a_pw = fx.signup(RUN, "ui-a"); fx.welcome(a_id, 1)
    b_id, b_em, b_pw = fx.signup(RUN, "ui-b"); fx.welcome(b_id, 1)
    c_id, c_em, c_pw = fx.signup(RUN, "ui-c")  # welcome not yet seen: a newly registered customer
    now = fx.now_utc()
    a_ended = fx.booking(RUN, a_id, "MER-M-01", now - 4 * H, now - 2 * H)
    a_started = fx.booking(RUN, a_id, "DEK-D-01", now - 1 * H, now + 3 * H)
    a_old = fx.booking(RUN, a_id, "CAB-C-01", now - 8 * D - 9 * H, now - 8 * D)
    a_cancel = fx.booking(RUN, a_id, "DEK-D-02", now - 30 * M, now + 2 * H, status=5)
    b_started = fx.booking(RUN, b_id, "CAB-C-02", now - 2 * H, now + 5 * H)
    c_ended = fx.booking(RUN, c_id, "BDR-M-03", now - 3 * H, now - 1 * H)

    port = 9300 + random.randint(0, 80)
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={os.environ.get('TEMP', '.')}\\rg-qa-bp-{RUN}",
                             "--no-first-run", "--disable-gpu", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(60):
        try:
            page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page"); break
        except Exception: time.sleep(0.3)
    if not page: raise SystemExit("Chrome debugging port did not answer")
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60); mid = 0
    ERRORS, REQS = [], []

    def note(m):
        meth = m.get("method")
        if meth == "Runtime.exceptionThrown":
            ERRORS.append(m["params"]["exceptionDetails"].get("exception", {}).get("description") or m["params"]["exceptionDetails"].get("text"))
        elif meth == "Network.requestWillBeSent":
            REQS.append((time.time(), m["params"]["request"]["method"] + " " + m["params"]["request"]["url"]))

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
    POP = "document.querySelector('[data-testid=booking-popup]')"
    WPOP = "document.querySelector('[data-testid=welcome-popup]')"
    def popup(): return bool(js(f"!!{POP}"))
    def shown():
        return js(f"(() => {{ const p={POP}; if (!p) return null; return {{ id: +p.dataset.bookingId, kind: p.dataset.kind, source: p.dataset.source,"
                  " title: document.querySelector('.modal .modal__title')?.textContent, body: p.querySelector('.booking-pop__body')?.textContent,"
                  " meta: p.querySelector('[data-testid=booking-popup-meta]')?.textContent, n: document.querySelectorAll('.modal').length } })()")
    def ok(): js("document.querySelector('[data-testid=booking-popup-ok]').click(); true")

    def signin(email, pw, portal="customer"):
        # The API allows 5 sign-ins a minute per IP ("auth" rate limit); on a refusal wait and try again.
        done = ("location.pathname.startsWith('/admin') && !location.pathname.includes('login')" if portal == "admin" else
                "!['/login','/verify-otp','/onboarding'].includes(location.pathname) && !!document.querySelector('.sidebar, nav, main')")
        for attempt in range(5):
            js("localStorage.clear(); sessionStorage.clear(); true"); go("/admin/login" if portal == "admin" else "/login", 3)
            js("(() => {" + "const setv=(el,v)=>{Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new Event('input',{bubbles:true}))};"
               + f"setv(document.querySelector('input[type=email]'),{json.dumps(email)});setv(document.querySelector('input[type=password]'),{json.dumps(pw)});document.querySelector('form button[type=submit]').click();return true}})()")
            if wait_for(done, 15):
                return True
            print(f"  (sign-in refused, attempt {attempt + 1}; waiting for the rate-limit window)", flush=True)
            drain(20)
        return False

    send("Page.enable"); send("Runtime.enable"); send("Network.enable"); send("Network.setBypassServiceWorker", bypass=True)

    # ---- A 1366 -------------------------------------------------------------------------------------------
    viewport(1366)
    live = fx.booking(RUN, a_id, "DDK-D-09", fx.now_utc() + 150 * dt.timedelta(seconds=1), fx.now_utc() + 2 * H)  # starts with the portal open
    check("A.1 customer signs in", signin(a_em, a_pw), js("location.pathname"))
    check("A.2 a booking pop-up appears", wait_for(f"!!{POP}", 15))
    drain(0.8)
    s1 = shown() or {}
    shot("bp-01-ended-1366")
    check("A.3 first the oldest: the meeting room that ended 2 h ago", s1.get("id") == a_ended[0] and s1.get("kind") == "ended", s1)
    check("A.4 exact title and text 'Your Booking Has Ended!'", (s1.get("title"), s1.get("body")) == ENDED, s1)
    check("A.5 subtitle: workspace name and the end time in IST", s1.get("meta") == f"Meeting Room 01 \u00b7 {ist_label(a_ended[2])}", (s1.get("meta"), ist_label(a_ended[2])))
    check("A.6 only one pop-up on screen (a queue, not stacked)", s1.get("n") == 1, s1)
    check("A.7 crown shown, OK in the footer, the app's modal (overlay, aria-modal)",
          js(f"(() => {{ const i={POP}.querySelector('img'); return !!i && i.complete && i.naturalWidth > 0 }})()") is True
          and js("document.querySelector('.modal .modal__footer [data-testid=booking-popup-ok]')?.textContent.trim()") == "OK"
          and js("!!document.querySelector('.modal-overlay .modal[role=dialog][aria-modal=true]')") is True)
    check("A.8 no warning or alert styling (no alert role, no danger / warning classes)",
          js("!document.querySelector('.modal [role=alert], .modal .alert, .modal [class*=danger], .modal [class*=warning]')") is True)
    check("A.9 desktop: OK not stretched", (js("document.querySelector('[data-testid=booking-popup-ok]').getBoundingClientRect().width") or 999) < 300)
    ok()
    check("A.10 OK: the next one follows", wait_for(f"{POP} && +{POP}.dataset.bookingId === {a_started[0]}", 10), shown())
    drain(0.5)
    s2 = shown() or {}
    shot("bp-02-started-1366")
    check("A.11 exact title and text 'Your Booking Has Started!'", (s2.get("title"), s2.get("body")) == STARTED, s2)
    check("A.12 subtitle: 'Hot Desk 01' and the start time in IST", s2.get("meta") == f"Hot Desk 01 \u00b7 {ist_label(a_started[1])}", (s2.get("meta"), ist_label(a_started[1])))
    ok()
    check("A.13 OK: the queue is empty", wait_for(f"!{POP}", 10))
    drain(4)
    check("A.14 the cancelled and the 8-days-old bookings never show", not popup())
    check("A.15 both marked seen on the server (Origin 1)",
          fx.popup_rows("booking", a_ended[0]) == [(2, 1)] and fx.popup_rows("booking", a_started[0]) == [(1, 1)],
          (fx.popup_rows("booking", a_ended[0]), fx.popup_rows("booking", a_started[0])))
    check("A.16 nothing written for the cancelled / old ones", not fx.popup_rows("booking", a_cancel[0]) and not fx.popup_rows("booking", a_old[0]))
    left = (live[1] - fx.now_utc()).total_seconds()
    check("A.17 the live booking has not started yet, no pop-up for it", left > 5 and not popup(), left)
    print(f"  (portal open; the live booking starts in {left:.0f} s)", flush=True)
    appeared = wait_for(f"{POP} && +{POP}.dataset.bookingId === {live[0]}", left + 75)
    lag = (fx.now_utc() - live[1]).total_seconds()
    s3 = shown() or {}
    shot("bp-03-live-started-1366")
    check(f"A.18 live: 'Started' appears with the portal open once the time is reached ({lag:.0f} s after the start)",
          appeared and s3.get("kind") == "started" and lag >= 0 and lag <= 65, (s3, lag))
    check("A.19 ... never before the start time", lag >= 0, lag)
    ok()
    check("A.20 OK closes it", wait_for(f"!{POP}", 10))
    go("/", 5)
    check("A.21 reload: nothing again", not wait_for(f"!!{POP}", 5))
    check("A.22 a new sign-in: nothing again (once per booking)", signin(a_em, a_pw) and not wait_for(f"!!{POP}", 6))

    # ---- B 390 --------------------------------------------------------------------------------------------
    viewport(390)
    check("B.1 customer signs in at 390 px", signin(b_em, b_pw), js("location.pathname"))
    b_open = wait_for(f"!!{POP}", 15)
    check("B.2 'Started' pop-up appears", b_open and (shown() or {}).get("id") == b_started[0], shown())
    drain(0.8)
    shot("bp-04-started-390")
    r = js("(() => { const m=document.querySelector('.modal').getBoundingClientRect(); return [m.left, m.right, m.top, m.bottom, innerWidth, innerHeight] })()")
    check("B.3 the pop-up is inside the 390 px viewport", r and r[0] >= 0 and r[1] <= r[4] and r[2] >= 0 and r[3] <= r[5], r)
    check("B.4 no sideways scroll", js("document.documentElement.scrollWidth <= innerWidth + 1") is True)
    bw = js("(() => { const b=document.querySelector('[data-testid=booking-popup-ok]').getBoundingClientRect(); const f=document.querySelector('.modal__footer'); const cs=getComputedStyle(f); return [b.width, f.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)] })()")
    check("B.5 OK is full width on mobile", bw and abs(bw[0] - bw[1]) < 2, bw)
    js("document.querySelector('.modal__header button[aria-label=Close]').click(); true")
    check("B.6 the close button closes it", b_open and wait_for(f"!{POP}", 10))
    drain(1)
    check("B.7 ... and marks it seen", fx.popup_rows("booking", b_started[0]) == [(1, 1)], fx.popup_rows("booking", b_started[0]))

    # ---- C welcome first ----------------------------------------------------------------------------------
    viewport(1366)
    REQS.clear()
    check("C.1 newly registered customer signs in", signin(c_em, c_pw), js("location.pathname"))
    check("C.2 the welcome pop-up shows", wait_for(f"!!{WPOP}", 15))
    drain(5)
    shot("bp-05-welcome-first")
    check("C.3 ... alone: no booking pop-up while it is open", not popup() and js("document.querySelectorAll('.modal').length") == 1)
    check("C.4 ... and the booking pop-ups are not even asked for yet", not any("/customer/booking-popups" in u for _, u in REQS), [u for _, u in REQS if "popup" in u])
    js("document.querySelector('[data-testid=welcome-get-started]').click(); true")
    check("C.5 Get Started closes the welcome pop-up", wait_for(f"!{WPOP}", 10))
    check("C.6 then the booking pop-up follows", wait_for(f"!!{POP}", 15) and (shown() or {}).get("id") == c_ended[0], shown())
    drain(0.5)
    shot("bp-06-after-welcome")
    check("C.7 ... 'Your Booking Has Ended!' for the board room", (shown() or {}).get("title") == ENDED[0] and "Board Room" in ((shown() or {}).get("meta") or ""), shown())
    ok()
    check("C.8 OK closes it", wait_for(f"!{POP}", 10))

    # ---- D admin ------------------------------------------------------------------------------------------
    REQS.clear()
    check("D.1 admin signs in to the admin portal", signin(ADMIN_EMAIL, ADMIN_PW, "admin"), js("location.pathname"))
    drain(4)
    check("D.2 no pop-up in the admin portal", not popup())
    check("D.3 no call to /api/customer/booking-popups", not any("/customer/booking-popups" in u for _, u in REQS), [u for _, u in REQS if "popup" in u])

    # ---- E ------------------------------------------------------------------------------------------------
    check("E.1 no uncaught script errors", not ERRORS, ERRORS)
finally:
    try:
        if ws: ws.close()
    except Exception: pass
    if proc: proc.kill()
    nb, np_, nc = fx.cleanup(); m = staff.remove()
    print(f"cleanup: {nb} test bookings cancelled + soft-deleted (pop-up rows deleted), {nc} test customers and {m} temporary staff accounts soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
