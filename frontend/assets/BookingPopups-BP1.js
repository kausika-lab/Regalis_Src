/**
 * Customer Portal: "Your Booking Has Started!" / "Your Booking Has Ended!" pop-ups (booking-start-end-popup kit, 1 Dec 2026).
 *
 * Mounted by index-DI5X4c9f.js (RGbookingPopGate) inside the customer portal's onboarding guard, next to the welcome
 * gate, so it only renders for a signed-in customer (userType 1) whose profile is complete.
 *
 * GET  /api/customer/booking-popups       -> { items[], serverNowUtc, nextAtUtc }  the pop-ups due now (server decides)
 * POST /api/customer/booking-popups/seen  { bookingId, kind, source }               marks one as seen (once per booking)
 *
 * When it asks: once the welcome pop-up is settled (whenWelcomeDone, so the welcome pop-up always comes first), then
 * every 60 s while the page is visible, when the window gets focus or the tab becomes visible again (at most once per
 * 15 s), and exactly at nextAtUtc (the next start or end time within 24 hours), so a pop-up appears live when its time
 * is reached. Nothing is asked while the tab is hidden.
 *
 * Several due at once: shown one after another (a queue), oldest first. OK, the close button, Escape and a click
 * outside all mark the one on screen as seen and show the next. If the "seen" call fails, the pop-up still closes and
 * stays closed for this browser session (sessionStorage); the server asks again in a new session.
 *
 * Hand-maintained chunk; bump its revision in sw.js when it changes.
 */
import { r as React, j as X, E as http, D as unwrap, p as Button } from "./index-DI5X4c9f.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";
import { whenWelcomeDone } from "./WelcomePopup-WP1.js";

export const BOOKING_POPUP_TEXT = {
  started: {
    title: "Your Booking Has Started!",
    body: "Your booked workspace is now ready. Enjoy your time at Regalis Workspace!"
  },
  ended: {
    title: "Your Booking Has Ended!",
    body: "Your scheduled booking time has ended. Thank you for choosing Regalis Workspace. We hope you had a great experience!"
  }
};

export const POLL_MS = 60000; // regular check while the page is visible
export const MIN_GAP_MS = 15000; // focus / visibility checks no closer together than this

export const bookingPopupsApi = {
  due: () => unwrap(http.get("/customer/booking-popups")),
  seen: (it) => http.post("/customer/booking-popups/seen", { bookingId: it.bookingId, kind: it.kind, source: it.source })
};

export const popupKey = (it) => `${it.source}:${it.bookingId}:${it.kind}`;
const doneKey = (userId) => `regalis-booking-popups-done-${userId}`;

function doneSet(userId) {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(doneKey(userId)) || "[]"));
  } catch {
    return new Set();
  }
}

function markDone(userId, key) {
  try {
    const s = doneSet(userId);
    s.add(key);
    sessionStorage.setItem(doneKey(userId), JSON.stringify([...s].slice(-200)));
  } catch {}
}

// The API sends UTC with a Z; parse a naive value as UTC too (the app's parseUtc rule).
export function parseUtc(v) {
  if (v instanceof Date) return v;
  const s = String(v || "");
  return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(s) ? s : `${s}Z`);
}

const fmt = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: true
});

export function subtitleOf(it) {
  const when = it.atUtc ? fmt.format(parseUtc(it.atUtc)) : "";
  return [it.workspaceName, when].filter(Boolean).join(" · ");
}

const CSS = `
.booking-pop{text-align:center;padding:var(--space-2) 0}
.booking-pop__crown{display:block;width:70px;height:56px;object-fit:contain;margin:0 auto var(--space-3)}
.booking-pop__meta{margin:0 0 var(--space-4);color:var(--text-muted, var(--text-secondary));font-size:var(--font-size-sm, .875rem);line-height:1.4}
.booking-pop__body{margin:0;color:var(--text-primary);line-height:1.55}
@media (max-width:560px){
  .modal:has(.booking-pop) .modal__footer .btn{width:100%;justify-content:center}
}`;

function el(type, props, ...kids) {
  const p = props ? { ...props } : {};
  if (kids.length === 1) p.children = kids[0];
  else if (kids.length > 1) p.children = kids;
  return kids.length > 1 ? X.jsxs(type, p) : X.jsx(type, p);
}

export function BookingPopups({ userId }) {
  const [queue, setQueue] = React.useState([]);
  const [busy, setBusy] = React.useState(false);
  const queueRef = React.useRef(queue);
  queueRef.current = queue;

  React.useEffect(() => {
    if (!userId) return undefined;
    let alive = true;
    let stopped = false;
    let inflight = false;
    let last = 0;
    let poll = null;
    let atTimer = null;

    const check = async (force) => {
      if (!alive || stopped || inflight) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (!force && Date.now() - last < MIN_GAP_MS) return;
      inflight = true;
      last = Date.now();
      try {
        const d = await bookingPopupsApi.due();
        if (!alive) return;
        const done = doneSet(userId);
        const have = new Set(queueRef.current.map(popupKey));
        const fresh = ((d && d.items) || []).filter((it) => !done.has(popupKey(it)) && !have.has(popupKey(it)));
        if (fresh.length) setQueue((q) => [...q, ...fresh.filter((it) => !q.some((x) => popupKey(x) === popupKey(it)))]);
        clearTimeout(atTimer);
        atTimer = null;
        if (d && d.nextAtUtc && d.serverNowUtc) {
          // Ask again just after the next start / end time, timed on the server's clock.
          const wait = parseUtc(d.nextAtUtc) - parseUtc(d.serverNowUtc) + 1500;
          if (wait > 0 && wait < POLL_MS) atTimer = setTimeout(() => check(true), wait);
        }
      } catch (e) {
        const s = e && (e.status || (e.response && e.response.status));
        if (s === 401 || s === 403) stopped = true; // signed out, or not a customer: stop asking
      } finally {
        inflight = false;
      }
    };

    const onFocus = () => check(false);
    const onVisible = () => {
      if (document.visibilityState === "visible") check(false);
    };

    whenWelcomeDone(userId).then(() => {
      if (!alive) return;
      check(true);
      poll = setInterval(() => check(true), POLL_MS);
      window.addEventListener("focus", onFocus);
      document.addEventListener("visibilitychange", onVisible);
    });

    return () => {
      alive = false;
      clearInterval(poll);
      clearTimeout(atTimer);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [userId]);

  const current = queue[0];

  const close = React.useCallback(async () => {
    if (!current || busy) return;
    setBusy(true);
    markDone(userId, popupKey(current));
    try {
      await bookingPopupsApi.seen(current);
    } catch {
      // Still close: an informational message must never trap the customer.
    }
    setQueue((q) => q.filter((x) => popupKey(x) !== popupKey(current)));
    setBusy(false);
  }, [current, busy, userId]);

  if (!current) return null;
  const text = BOOKING_POPUP_TEXT[current.kind] || BOOKING_POPUP_TEXT.started;
  return el(
    Modal,
    {
      key: popupKey(current),
      open: true,
      title: text.title,
      onClose: close,
      footer: el(Button, { onClick: close, loading: busy, "data-testid": "booking-popup-ok", autoFocus: true }, "OK")
    },
    el(
      "div",
      {
        className: "booking-pop",
        "data-testid": "booking-popup",
        "data-kind": current.kind,
        "data-source": current.source,
        "data-booking-id": String(current.bookingId)
      },
      el("style", null, CSS),
      el("img", { className: "booking-pop__crown", src: "/brand/regalis-crown-v2.png", alt: "" }),
      el("p", { className: "booking-pop__meta", "data-testid": "booking-popup-meta" }, subtitleOf(current)),
      el("p", { className: "booking-pop__body" }, text.body)
    )
  );
}
