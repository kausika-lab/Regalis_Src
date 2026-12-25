/**
 * support-qr kit (25 Dec 2026) - /help, the Support & Contact desk on its own page.
 *
 * Why a second page when the portal already has /support: this one is reached by scanning
 * the QR on My Workspace with a phone, so it must stand on its own - no sidebar, no portal
 * shell, no assumption that a session already exists. It does the same three jobs as the
 * portal screen (raise a ticket, read your tickets, reply) against the same endpoints, so a
 * ticket raised here is indistinguishable from one raised at a desk.
 *
 *   not signed in   contact details (anonymous: GET /settings/public) + a sign-in card
 *   signed in       raise a ticket, your tickets, the conversation, attachments
 *   staff account   sent to the admin portal; staff manage tickets, they do not raise them
 *
 * Sign-in is the portal's own: the same POST /auth/login with portal "customer", the same
 * session store (sessionStorage, so the tab closes and the session is gone), the same
 * unverified-email detour to /verify-otp. There is no second credential path here, and the
 * ticket is attributed from the session - never from anything the page was given in a URL.
 *
 * Hand-maintained chunk: this repo ships the built SPA, there is no build step.
 * index-DI5X4c9f.js imports it by name for the /help route; bump its revision in sw.js when
 * it changes, or IIS serves the old copy for a year.
 */
import {
  r as React,
  j as X,
  E as http,
  D as unwrap,
  A as ApiError,
  d as authApi,
  l as authStore,
  u as useNavigate,
  RGgbtn as GoogleButton,
  ad as settingsApi,
} from "./index-DI5X4c9f.js";
import { f as dateTimeIst } from "./formatters-DFe5xCRi.js";

function el(type, props, ...kids) {
  const p = props ? { ...props } : {};
  let key;
  if (p.key !== void 0) {
    key = p.key;
    delete p.key;
  }
  const flat = kids.flat(Infinity).filter((k) => k !== null && k !== void 0 && k !== false && k !== "");
  if (flat.length === 1) p.children = flat[0];
  else if (flat.length > 1) p.children = flat;
  return flat.length > 1 ? X.jsxs(type, p, key) : X.jsx(type, p, key);
}
const F = React.Fragment;

/* ---------------------------------------------------------------- the API we call */

const tickets = {
  categories: () => unwrap(http.get("/ticket-categories")),
  create: (body) => unwrap(http.post("/tickets", body)),
  my: (params) => unwrap(http.get("/tickets/my", { params })),
  get: (id) => unwrap(http.get(`/tickets/${id}`)),
  reply: (id, message) => unwrap(http.post(`/tickets/${id}/messages`, { message, isInternalNote: false })),
  attach: (id, file) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return unwrap(http.post(`/tickets/${id}/attachments`, form, { headers: { "Content-Type": "multipart/form-data" } }));
  },
};

const STATUS = { 1: "Open", 2: "Assigned", 3: "In progress", 4: "Waiting for you", 5: "Resolved", 6: "Closed", 7: "Reopened" };
const TONE = { 1: "info", 2: "info", 3: "warning", 4: "warning", 5: "success", 6: "neutral", 7: "danger" };
const PRIORITY = { 1: "Low", 2: "Medium", 3: "High", 4: "Critical" };

const say = (err, fallback) => (err instanceof ApiError && err.message ? err.message : fallback);

/* ---------------------------------------------------------------------- the look */

const CSS = `
.sd{--sd-bg:#faf6ec;--sd-surface:#fdfbf6;--sd-border:#f1e7d5;--sd-inset:#f6efdf;--sd-input-bg:#fffdf9;--sd-input-border:#e2d5ba;--sd-placeholder:#9c8f78;--sd-heading:#33291a;--sd-text:#514639;--sd-label:#3a3126;--sd-muted:#8d7c62;--sd-link:#b68235;--sd-gold-hi:#edc36a;--sd-gold:#e0ab3f;--sd-gold-shadow:#c4922e;--sd-btn-text:#3d2c0c;--sd-danger:#c0413c;--sd-font-heading:"Inter Tight","Inter",ui-sans-serif,system-ui,sans-serif;--sd-font-body:"Inter",ui-sans-serif,system-ui,sans-serif;min-height:100vh;background:var(--sd-bg);color:var(--sd-text);font-family:var(--sd-font-body)}
.sd__wrap{max-width:560px;margin:0 auto;padding:16px 16px 56px;box-sizing:border-box}
.sd__brand{display:flex;justify-content:center;padding-top:16px}
.sd__brand img{height:76px;width:auto;object-fit:contain;mix-blend-mode:multiply}
.sd__sub{color:var(--sd-muted);font-size:.85rem;text-align:center;margin-top:6px}
.sd h1{font-family:var(--sd-font-heading);font-size:1.75rem;font-weight:600;color:var(--sd-heading);text-align:center;line-height:1.2;margin:18px 0 4px}
.sd__card{background:var(--sd-surface);border:1px solid var(--sd-border);border-radius:16px;padding:20px;box-shadow:0 2px 8px #5a42140d;margin-top:16px}
.sd__card h2{font-family:var(--sd-font-heading);font-size:1.12rem;font-weight:600;color:var(--sd-heading);margin:0 0 10px}
.sd p{line-height:1.6;margin:6px 0}
.sd label.f{display:flex;flex-direction:column;gap:6px;font-size:14.5px;font-weight:700;color:var(--sd-label);margin-top:16px}
.sd input,.sd select,.sd textarea{font:inherit;font-size:1rem;font-weight:400;padding:12px 14px;border:1px solid var(--sd-input-border);border-radius:10px;background:var(--sd-input-bg);color:var(--sd-heading);width:100%;box-sizing:border-box}
.sd input::placeholder,.sd textarea::placeholder{color:var(--sd-placeholder)}
.sd input:focus,.sd select:focus,.sd textarea:focus{outline:none;border-color:var(--sd-gold);box-shadow:0 0 0 3px #e0ab3f26}
.sd textarea{min-height:120px;resize:vertical}
.sd input:-webkit-autofill,.sd input:-webkit-autofill:hover,.sd input:-webkit-autofill:focus,.sd input:-webkit-autofill:active,.sd textarea:-webkit-autofill,.sd select:-webkit-autofill{box-shadow:inset 0 0 0 100px var(--sd-input-bg);-webkit-text-fill-color:var(--sd-heading);caret-color:var(--sd-heading)}
.sd input:-webkit-autofill:focus,.sd textarea:-webkit-autofill:focus,.sd select:-webkit-autofill:focus{box-shadow:inset 0 0 0 100px var(--sd-input-bg),0 0 0 3px #e0ab3f26}
.sd .hint{font-size:.82rem;color:var(--sd-muted);font-weight:400}
.sd .err{font-size:.85rem;color:var(--sd-danger);font-weight:600;margin-top:10px}
.sd__btn{width:100%;margin-top:20px;padding:14px;border:0;border-radius:12px;background:linear-gradient(180deg,var(--sd-gold-hi),var(--sd-gold));box-shadow:0 2px 0 var(--sd-gold-shadow);color:var(--sd-btn-text);font:700 1rem var(--sd-font-body);cursor:pointer}
.sd__btn[disabled]{opacity:.55;cursor:default;box-shadow:none}
.sd__btn--ghost{background:transparent;box-shadow:none;color:var(--sd-heading);border:1px solid var(--sd-input-border)}
.sd__row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.sd__who{display:flex;gap:10px;align-items:center;justify-content:space-between;background:var(--sd-inset);border:1px solid var(--sd-border);border-radius:12px;padding:12px 14px;margin-top:16px;font-size:.9rem;color:var(--sd-heading)}
.sd__who button{all:unset;cursor:pointer;color:var(--sd-link);font-size:.85rem;font-weight:600;text-decoration:underline;white-space:nowrap}
.sd__chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
.sd__chip{padding:11px 16px;border-radius:999px;border:1px solid var(--sd-input-border);background:var(--sd-input-bg);color:var(--sd-heading);font:600 .95rem var(--sd-font-body);cursor:pointer}
.sd__chip[aria-pressed=true]{background:linear-gradient(180deg,var(--sd-gold-hi),var(--sd-gold));border-color:var(--sd-gold-shadow);color:var(--sd-btn-text)}
.sd__list{list-style:none;margin:10px 0 0;padding:0;border:1px solid var(--sd-border);border-radius:12px;overflow:hidden;background:var(--sd-input-bg)}
.sd__list li{border-bottom:1px solid var(--sd-border)}
.sd__list li:last-child{border-bottom:0}
.sd__list button{all:unset;display:block;width:100%;box-sizing:border-box;padding:14px;cursor:pointer}
.sd__list button:hover{background:var(--sd-inset)}
.sd__tno{font-weight:700;color:var(--sd-heading)}
.sd__meta{color:var(--sd-muted);font-size:.8rem;margin-top:2px}
.sd__msg{border-radius:12px;padding:12px 14px;margin-top:10px;line-height:1.5;white-space:pre-wrap}
.sd__msg--them{background:var(--sd-inset);border:1px solid var(--sd-border)}
.sd__msg--me{background:#e0ab3f1f;border:1px solid #e0ab3f4d}
.sd__msgwho{font-size:.78rem;color:var(--sd-muted);font-weight:600;margin-bottom:4px;white-space:pre-wrap}
.sd__rows{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;margin-top:10px;font-size:.92rem}
.sd__rows dt{color:var(--sd-muted)}
.sd__rows dd{margin:0;font-weight:600;color:var(--sd-heading)}
.sd__ok{background:#2f6b3a14;border:1px solid #2f6b3a4d;color:var(--sd-heading);border-radius:12px;padding:14px;line-height:1.5;margin-top:12px}
.sd__contact{display:flex;gap:12px;align-items:center;margin-top:10px}
.sd__contact a{color:var(--sd-heading);font-weight:600;text-decoration:none}
.sd__link{color:var(--sd-link);font-size:.86rem;font-weight:600}
.sd__link a{color:var(--sd-link)}
.sd__file{font-size:.86rem;margin-top:8px}
.sd__file input{padding:8px;font-size:.86rem}
/* Badge tones carry their own tints; only the neutral one reads the themed surface, which
   would be a dark chip on this cream card. */
.sd .badge--neutral{background:var(--sd-inset);color:var(--sd-muted)}
`;

function useCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-support-desk-css")) return;
    const s = document.createElement("style");
    s.id = "rg-support-desk-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

function Shell({ children, subtitle }) {
  useCss();
  React.useEffect(() => {
    const before = document.title;
    document.title = "Support & Contact · Regalis WorkSpace";
    return () => {
      document.title = before;
    };
  }, []);
  return el(
    "div",
    { className: "sd" },
    el(
      "div",
      { className: "sd__wrap" },
      el(
        "div",
        { className: "sd__brand" },
        el("img", { src: "/brand/regalis-logo-v2.png", alt: "Regalis WorkSpace - Premium Office Solutions" })
      ),
      subtitle ? el("div", { className: "sd__sub" }, subtitle) : null,
      children
    )
  );
}

function Pill({ status }) {
  return el("span", { className: `badge badge--${TONE[status] ?? "neutral"}` }, STATUS[status] ?? "—");
}

/* ------------------------------------------------------------- contact details */

/** The same numbers the portal shows, from the anonymous settings endpoint. */
function ContactCard({ settings }) {
  if (!settings) return null;
  const rows = [
    ["Call", settings.supportContactNumber, (v) => "tel:" + String(v).replace(/[^\d+]/g, "")],
    ["Email", settings.supportEmail ?? settings.companyEmail, (v) => "mailto:" + v],
    ["Hours", settings.supportHours, null],
    ["Address", settings.companyAddress, null],
  ].filter(([, value]) => !!value);
  if (rows.length === 0) return null;
  return el(
    "div",
    { className: "sd__card", "data-rg": "sd-contact" },
    el("h2", null, settings.companyName || "Regalis WorkSpace"),
    el(
      "dl",
      { className: "sd__rows" },
      rows.map(([label, value, href]) => [
        el("dt", { key: label + "-t" }, label),
        el("dd", { key: label + "-d" }, href ? el("a", { href: href(value), style: { color: "inherit" } }, value) : value),
      ])
    )
  );
}

/* --------------------------------------------------------------------- sign in */

/**
 * The portal's sign-in, in a card. Same endpoint, same session store, same detour when the
 * email was never verified - a second login path is a second place for the rules to drift.
 */
function SignIn() {
  const navigate = useNavigate();
  const setSession = authStore((s) => s.setSession);
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);

  const submit = async (e) => {
    e?.preventDefault?.();
    if (!email.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      setSession(await authApi.login({ email: email.trim(), password, portal: "customer" }));
    } catch (err) {
      /* Same as the portal: an unverified address gets a fresh code and the OTP screen. */
      const unverified = err instanceof ApiError && (err.hasCode?.("EMAIL_NOT_VERIFIED") || /not verified/i.test(err.message ?? ""));
      if (unverified) {
        const destination = email.trim();
        authApi.resendOtp(destination, "registration").catch(() => {});
        navigate("/verify-otp", { state: { destination, purpose: "registration" } });
        return;
      }
      setError(say(err, "Sign in failed. Please try again."));
    } finally {
      setBusy(false);
    }
  };

  return el(
    "form",
    { className: "sd__card", onSubmit: submit, noValidate: true, "data-rg": "sd-signin" },
    el("h2", null, "Sign in to raise a ticket"),
    el("p", { className: "hint" }, "So we know who to call back, and can see your bookings beside your question."),
    el(
      "label",
      { className: "f" },
      "Email address",
      el("input", {
        type: "email",
        inputMode: "email",
        autoComplete: "email",
        autoCapitalize: "none",
        placeholder: "name@company.com",
        value: email,
        "data-testid": "sd-email",
        onChange: (e) => setEmail(e.target.value),
      })
    ),
    el(
      "label",
      { className: "f" },
      "Password",
      el("input", {
        type: "password",
        autoComplete: "current-password",
        placeholder: "Your password",
        value: password,
        "data-testid": "sd-password",
        onChange: (e) => setPassword(e.target.value),
      })
    ),
    error ? el("div", { className: "err", role: "alert", "data-testid": "sd-signin-error" }, error) : null,
    el("button", { type: "submit", className: "sd__btn", disabled: busy || !email.trim() || !password, "data-testid": "sd-signin-go" }, busy ? "Signing in…" : "Sign in"),
    el(GoogleButton, {
      onSession: (session) => setSession(session),
      onError: (message) => setError(message),
    }),
    el(
      "p",
      { className: "sd__link", style: { marginTop: "14px" } },
      el("a", { href: "/forgot-password" }, "Forgot password?"),
      " · ",
      el("a", { href: "/register" }, "Create an account"),
      " · ",
      el("a", { href: "/admin/login" }, "Staff sign-in")
    )
  );
}

/* ---------------------------------------------------------------- raise a ticket */

/**
 * Two steps, because a phone screen is small: what it is about, then the detail. The issue
 * type is picked the way the portal picks it - the category's "other/general" type, else its
 * first - so the two screens produce the same row.
 */
function Raise({ onRaised }) {
  const [categories, setCategories] = React.useState(null);
  const [categoryId, setCategoryId] = React.useState(null);
  const [subject, setSubject] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [priority, setPriority] = React.useState("2");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);

  React.useEffect(() => {
    let live = true;
    tickets
      .categories()
      .then((c) => live && setCategories(c))
      .catch((err) => live && setError(say(err, "Could not load the categories.")));
    return () => {
      live = false;
    };
  }, []);

  const category = (categories ?? []).find((c) => c.ticketCategoryId === categoryId) ?? null;
  const issueType = category ? category.issueTypes.find((t) => /\b(other|general|misc)/i.test(t.issueTypeName ?? "")) ?? category.issueTypes[0] ?? null : null;

  const submit = async (e) => {
    e?.preventDefault?.();
    if (!category || !subject.trim() || !description.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const made = await tickets.create({
        ticketCategoryId: category.ticketCategoryId,
        ticketIssueTypeId: issueType?.ticketIssueTypeId ?? 0,
        subject: subject.trim(),
        description: description.trim(),
        priority: Number(priority),
      });
      onRaised(made);
    } catch (err) {
      setError(say(err, "Could not raise the ticket."));
    } finally {
      setBusy(false);
    }
  };

  if (!categories && !error) return el("div", { className: "sd__card" }, el("p", { className: "hint" }, "Loading…"));

  return el(
    "div",
    { className: "sd__card", "data-rg": "sd-raise" },
    el("h2", null, "Raise a ticket"),
    el("p", { className: "hint" }, "What is it about?"),
    el(
      "div",
      { className: "sd__chips" },
      (categories ?? []).map((c) =>
        el(
          "button",
          {
            key: c.ticketCategoryId,
            type: "button",
            className: "sd__chip",
            "aria-pressed": c.ticketCategoryId === categoryId,
            "data-testid": "sd-cat-" + c.ticketCategoryId,
            onClick: () => setCategoryId(c.ticketCategoryId === categoryId ? null : c.ticketCategoryId),
          },
          c.categoryName
        )
      )
    ),
    category
      ? el(
          "form",
          { onSubmit: submit, noValidate: true },
          el(
            "label",
            { className: "f" },
            "Subject",
            el("input", { type: "text", maxLength: 200, placeholder: "Briefly, what is this about?", value: subject, "data-testid": "sd-subject", onChange: (e) => setSubject(e.target.value) })
          ),
          el(
            "label",
            { className: "f" },
            "Describe the issue",
            el("textarea", { placeholder: "What happened, when, and what you expected", value: description, "data-testid": "sd-description", onChange: (e) => setDescription(e.target.value) }),
            el("span", { className: "hint" }, "You can add a photo once the ticket is open.")
          ),
          el(
            "label",
            { className: "f" },
            "Priority",
            el(
              "select",
              { value: priority, "data-testid": "sd-priority", onChange: (e) => setPriority(e.target.value) },
              Object.entries(PRIORITY).map(([value, label]) => el("option", { key: value, value }, label))
            )
          ),
          error ? el("div", { className: "err", role: "alert" }, error) : null,
          el("button", { type: "submit", className: "sd__btn", disabled: busy || !subject.trim() || !description.trim(), "data-testid": "sd-raise-go" }, busy ? "Sending…" : "Raise ticket")
        )
      : error
        ? el("div", { className: "err", role: "alert" }, error)
        : null
  );
}

/* ------------------------------------------------------------------- your tickets */

function TicketList({ onOpen, reloadKey }) {
  const [page, setPage] = React.useState(null);
  const [error, setError] = React.useState(null);

  React.useEffect(() => {
    let live = true;
    tickets
      .my({ page: 1, pageSize: 10 })
      .then((p) => live && setPage(p))
      .catch((err) => live && setError(say(err, "Could not load your tickets.")));
    return () => {
      live = false;
    };
  }, [reloadKey]);

  if (error) return el("div", { className: "sd__card" }, el("div", { className: "err" }, error));
  if (!page) return el("div", { className: "sd__card" }, el("p", { className: "hint" }, "Loading your tickets…"));
  if (page.items.length === 0)
    return el("div", { className: "sd__card", "data-rg": "sd-tickets-empty" }, el("h2", null, "Your tickets"), el("p", { className: "hint" }, "Nothing open. Anything raised here or at a desk shows up in this list."));

  return el(
    "div",
    { className: "sd__card", "data-rg": "sd-tickets" },
    el("h2", null, "Your tickets"),
    el(
      "ul",
      { className: "sd__list" },
      page.items.map((t) =>
        el(
          "li",
          { key: t.ticketId },
          el(
            "button",
            { type: "button", "data-testid": "sd-ticket-" + t.ticketId, onClick: () => onOpen(t.ticketId) },
            el("div", { className: "sd__row", style: { justifyContent: "space-between" } }, el("span", { className: "sd__tno" }, t.ticketNumber), el(Pill, { status: t.status })),
            el("div", { style: { marginTop: "4px" } }, t.subject),
            el("div", { className: "sd__meta" }, `${t.categoryName} · raised ${dateTimeIst(t.createdDate)} IST`)
          )
        )
      )
    ),
    page.totalCount > page.items.length ? el("p", { className: "hint", style: { marginTop: "10px" } }, `Showing the latest ${page.items.length} of ${page.totalCount}. The rest are in the portal.`) : null
  );
}

/* ------------------------------------------------------------------ one ticket */

function Thread({ ticketId, onBack }) {
  const [ticket, setTicket] = React.useState(null);
  const [reply, setReply] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState(null);
  const fileRef = React.useRef(null);

  const load = React.useCallback(async () => {
    try {
      setTicket(await tickets.get(ticketId));
    } catch (err) {
      setError(say(err, "Could not load the ticket."));
    }
  }, [ticketId]);

  React.useEffect(() => {
    load();
  }, [load]);

  const send = async () => {
    if (!reply.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setTicket(await tickets.reply(ticketId, reply.trim()));
      setReply("");
    } catch (err) {
      setError(say(err, "Could not send your reply."));
    } finally {
      setBusy(false);
    }
  };

  const attach = async (file) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      setTicket(await tickets.attach(ticketId, file));
    } catch (err) {
      setError(say(err, "Could not attach that file."));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  if (error && !ticket) return el("div", { className: "sd__card" }, el("div", { className: "err" }, error), el("button", { type: "button", className: "sd__btn sd__btn--ghost", onClick: onBack }, "Back"));
  if (!ticket) return el("div", { className: "sd__card" }, el("p", { className: "hint" }, "Loading…"));

  const closed = ticket.status === 6;
  const shown = (ticket.messages ?? []).filter((m) => !m.isInternalNote);

  return el(
    "div",
    { className: "sd__card", "data-rg": "sd-thread" },
    el("div", { className: "sd__row", style: { justifyContent: "space-between" } }, el("h2", { style: { margin: 0 } }, ticket.ticketNumber), el(Pill, { status: ticket.status })),
    el("p", { style: { fontWeight: 600, marginTop: "8px" } }, ticket.subject),
    el("div", { className: "sd__meta" }, `${ticket.categoryName} · ${PRIORITY[ticket.priority] ?? ""} · raised ${dateTimeIst(ticket.createdDate)} IST`),
    el("div", { className: "sd__msg sd__msg--me" }, el("div", { className: "sd__msgwho" }, "You"), ticket.description),
    shown.map((m) =>
      el(
        "div",
        { key: m.ticketMessageId, className: `sd__msg sd__msg--${m.senderType === 1 ? "me" : "them"}` },
        el("div", { className: "sd__msgwho" }, `${m.senderType === 1 ? "You" : m.senderName || "Regalis"} · ${dateTimeIst(m.sentUtc)} IST`),
        m.message
      )
    ),
    (ticket.attachments ?? []).length > 0
      ? el(
          "p",
          { className: "sd__meta", style: { marginTop: "10px" } },
          "Attached: " + ticket.attachments.map((a) => a.fileName).join(", ")
        )
      : null,
    closed
      ? el("p", { className: "hint", style: { marginTop: "12px" } }, "This ticket is closed. Raise a new one and we will pick it up from there.")
      : el(
          F,
          null,
          el(
            "label",
            { className: "f" },
            "Add to the conversation",
            el("textarea", { value: reply, placeholder: "Anything else we should know?", "data-testid": "sd-reply", onChange: (e) => setReply(e.target.value) })
          ),
          el(
            "div",
            { className: "sd__file" },
            el("span", { className: "hint" }, "Photo or PDF (optional)"),
            el("input", { type: "file", ref: fileRef, accept: "image/*,application/pdf", disabled: busy, "data-testid": "sd-attach", onChange: (e) => attach(e.target.files?.[0]) })
          ),
          error ? el("div", { className: "err", role: "alert" }, error) : null,
          el("button", { type: "button", className: "sd__btn", disabled: busy || !reply.trim(), "data-testid": "sd-reply-go", onClick: send }, busy ? "Sending…" : "Send")
        ),
    el("button", { type: "button", className: "sd__btn sd__btn--ghost", onClick: onBack, "data-testid": "sd-thread-back" }, "Back")
  );
}

/* ----------------------------------------------------------------- the page */

export function SupportDeskPage() {
  const user = authStore((s) => s.user);
  const token = authStore((s) => s.accessToken);
  const clearSession = authStore((s) => s.clearSession);
  const [settings, setSettings] = React.useState(null);
  const [view, setView] = React.useState({ name: "home" });
  const [raised, setRaised] = React.useState(null);
  const [reloadKey, setReloadKey] = React.useState(0);

  React.useEffect(() => {
    let live = true;
    settingsApi
      .public()
      .then((s) => live && setSettings(s))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  /* Keep the page out of search results: it is a door for members, not a landing page. */
  React.useEffect(() => {
    const tag = document.querySelector('meta[name="robots"]') || Object.assign(document.createElement("meta"), { name: "robots" });
    tag.content = "noindex";
    document.head.appendChild(tag);
  }, []);

  const signedIn = !!token && !!user;
  const isCustomer = signedIn && user.userType === 1;

  const signOut = () => {
    const refreshToken = authStore.getState().refreshToken;
    if (refreshToken) authApi.logout(refreshToken).catch(() => {});
    clearSession();
    setView({ name: "home" });
    setRaised(null);
  };

  if (!signedIn) {
    return el(
      Shell,
      { subtitle: settings?.supportMessage ?? "We usually respond within one business day." },
      el("h1", null, "Support & Contact"),
      el("p", null, "Raise an issue and follow the conversation. Sign in first so the ticket carries your name."),
      el(SignIn),
      el(ContactCard, { settings })
    );
  }

  /* Staff manage tickets in the admin portal; they have never raised them here. */
  if (!isCustomer) {
    return el(
      Shell,
      { subtitle: "Staff account" },
      el("h1", null, "Support & Contact"),
      el(
        "div",
        { className: "sd__card", "data-rg": "sd-staff" },
        el("p", null, `Signed in as ${user.fullName || user.email}. Staff accounts work tickets in the admin portal rather than raising them here.`),
        el("p", { className: "sd__link" }, el("a", { href: "/admin/tickets" }, "Open the ticket queue")),
        el("button", { type: "button", className: "sd__btn sd__btn--ghost", onClick: signOut }, "Sign out")
      ),
      el(ContactCard, { settings })
    );
  }

  const who = el(
    "div",
    { className: "sd__who", "data-rg": "sd-who" },
    el("span", null, "Signed in as ", el("strong", null, user.fullName || user.email)),
    el("button", { type: "button", onClick: signOut, "data-testid": "sd-signout" }, "Sign out")
  );

  if (view.name === "ticket") {
    return el(Shell, { subtitle: "Support & Contact" }, who, el(Thread, { ticketId: view.id, onBack: () => setView({ name: "home" }) }));
  }

  return el(
    Shell,
    { subtitle: settings?.supportMessage ?? "We usually respond within one business day." },
    el("h1", null, "Support & Contact"),
    who,
    raised
      ? el(
          "div",
          { className: "sd__card", "data-rg": "sd-raised" },
          el("div", { className: "sd__ok" }, el("strong", null, `Ticket ${raised.ticketNumber} is with us.`), el("p", { style: { margin: "6px 0 0" } }, settings?.supportMessage ?? "We usually respond within one business day.")),
          el(
            "div",
            { className: "sd__row", style: { marginTop: "14px" } },
            el("button", { type: "button", className: "sd__btn", style: { width: "auto", flex: "1 1 160px", marginTop: 0 }, "data-testid": "sd-open-raised", onClick: () => setView({ name: "ticket", id: raised.ticketId }) }, "Open it"),
            el(
              "button",
              {
                type: "button",
                className: "sd__btn sd__btn--ghost",
                style: { width: "auto", flex: "1 1 160px", marginTop: 0 },
                onClick: () => {
                  setRaised(null);
                  setReloadKey((k) => k + 1);
                },
              },
              "Raise another"
            )
          )
        )
      : el(Raise, {
          onRaised: (made) => {
            setRaised(made);
            setReloadKey((k) => k + 1);
          },
        }),
    el(TicketList, { reloadKey, onOpen: (id) => setView({ name: "ticket", id }) }),
    el(ContactCard, { settings }),
    el("p", { className: "sd__link", style: { marginTop: "14px", textAlign: "center" } }, el("a", { href: "/support" }, "Open the full portal"))
  );
}

export default SupportDeskPage;
