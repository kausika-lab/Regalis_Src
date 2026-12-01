/**
 * Customer Portal: one-time "Welcome to Regalis Workspace!" pop-up (welcome-popup kit, 1 Dec 2026).
 *
 * Mounted by index-DI5X4c9f.js (RGwelcomeGate) inside the customer portal's onboarding guard, so it only
 * renders for a signed-in customer (userType 1) whose profile is complete: after Register -> verify code ->
 * sign in, and after a first Google sign-in once onboarding is finished.
 *
 * GET  /api/customer/welcome       -> { show }   true only for a self-registered customer not yet welcomed
 * POST /api/customer/welcome-seen  -> sets MST_User.WelcomeShown = 1
 *
 * "Get Started" marks it seen, closes it and opens the customer home ("/"). The close button, Escape and a
 * click outside also mark it seen and close it, without moving. If the "seen" call fails the pop-up still
 * closes and stays closed for this browser session (sessionStorage); the next sign-in asks the server again.
 *
 * Hand-maintained chunk; bump its revision in sw.js when it changes.
 */
import { r as React, j as X, E as http, D as unwrap, p as Button } from "./index-DI5X4c9f.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";

export const WELCOME_TITLE = "Welcome to Regalis Workspace!";
export const WELCOME_LINES = [
  "Thank you for registering with Regalis Workspace. We're delighted to have you with us!",
  "Explore our workspace solutions and enjoy a seamless booking experience."
];

export const welcomeApi = {
  status: () => unwrap(http.get("/customer/welcome")),
  seen: () => http.post("/customer/welcome-seen")
};

const doneKey = (userId) => `regalis-welcome-done-${userId}`;
const asked = new Set(); // user ids already asked in this page load

// booking-start-end-popup kit (1 Dec 2026): the booking pop-ups wait for this, so the welcome pop-up always comes first.
// Settled when the welcome pop-up is not needed (show false, already done this session, or the check failed) or closed.
const welcomeSettled = new Set();
const welcomeWaiters = new Map();
function settleWelcome(userId) {
  welcomeSettled.add(userId);
  (welcomeWaiters.get(userId) || []).forEach((f) => f());
  welcomeWaiters.delete(userId);
}
export function whenWelcomeDone(userId) {
  if (welcomeSettled.has(userId)) return Promise.resolve();
  return new Promise((resolve) => welcomeWaiters.set(userId, [...(welcomeWaiters.get(userId) || []), resolve]));
}

const CSS = `
.welcome-pop{text-align:center;padding:var(--space-2) 0}
.welcome-pop__crown{display:block;width:70px;height:56px;object-fit:contain;margin:0 auto var(--space-4)}
.welcome-pop p{margin:0 0 var(--space-3);color:var(--text-secondary);line-height:1.55}
.welcome-pop p:first-of-type{color:var(--text-primary);font-weight:500}
.welcome-pop p:last-child{margin-bottom:0}
@media (max-width:560px){
  .modal:has(.welcome-pop) .modal__footer .btn{width:100%;justify-content:center}
}`;

function el(type, props, ...kids) {
  const p = props ? { ...props } : {};
  if (kids.length === 1) p.children = kids[0];
  else if (kids.length > 1) p.children = kids;
  return kids.length > 1 ? X.jsxs(type, p) : X.jsx(type, p);
}

export function WelcomePopup({ userId, onGetStarted }) {
  const [open, setOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (!userId || asked.has(userId)) return;
    try {
      if (sessionStorage.getItem(doneKey(userId))) return settleWelcome(userId);
    } catch {}
    asked.add(userId);
    welcomeApi
      .status()
      .then((d) => {
        if (d && d.show === true) setOpen(true);
        else settleWelcome(userId);
      })
      .catch(() => settleWelcome(userId));
  }, [userId]);

  const finish = React.useCallback(
    async (goHome) => {
      if (busy) return;
      setBusy(true);
      try {
        sessionStorage.setItem(doneKey(userId), "1");
      } catch {}
      try {
        await welcomeApi.seen();
      } catch {
        // Still close: the brief says a failed call must not keep the customer in the pop-up.
      }
      setOpen(false);
      setBusy(false);
      settleWelcome(userId);
      if (goHome && onGetStarted) onGetStarted();
    },
    [busy, userId, onGetStarted]
  );

  if (!open) return null;
  return el(
    Modal,
    {
      open: true,
      title: WELCOME_TITLE,
      onClose: () => finish(false),
      footer: el(
        Button,
        { onClick: () => finish(true), loading: busy, "data-testid": "welcome-get-started", autoFocus: true },
        "Get Started"
      )
    },
    el(
      "div",
      { className: "welcome-pop", "data-testid": "welcome-popup" },
      el("style", null, CSS),
      el("img", { className: "welcome-pop__crown", src: "/brand/regalis-crown-v2.png", alt: "" }),
      el("p", null, WELCOME_LINES[0]),
      el("p", null, WELCOME_LINES[1])
    )
  );
}
