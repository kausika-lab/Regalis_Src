/**
 * Visitor Management (14 Dec 2026, kit deploy/visitors) - the pages a visitor opens on their own phone.
 * No sign-in, nothing kept on the phone (no localStorage, no cookies of our own).
 *
 *   /v              type the 4-digit code shown on the reception screen (door 2 fallback)
 *   /v/:token       the walk-in form, reached by scanning the reception QR (door 2)
 *   /v/pass/:token  the visitor's pass for today (dies at midnight IST)
 *   /i/:token       an invitation sent by a member (doors 3 and 4): confirm, correct or decline
 *
 * Data: /api/v/* and /api/i/* (anonymous). An expired, wrong or unknown code all answer 410 with the
 * same body, so this page picks the wording; too many wrong codes answer 429 "Please ask at the front desk."
 * Hand-maintained chunk: index-DI5X4c9f.js imports it by name; bump its revision in sw.js when it changes.
 */
import { r as React, j as X, E as http, D as unwrap, A as ApiError, Y as useParams, u as useNavigate } from "./index-DI5X4c9f.js";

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

const CSS = `
.vp{min-height:100vh;background:var(--surface-page);color:var(--text-primary);font-family:var(--font-sans);display:flex;flex-direction:column;align-items:center}
.vp__top{width:100%;max-width:520px;padding:16px 16px 4px;box-sizing:border-box}
.vp__brand{font-family:var(--font-display);font-weight:800;font-size:1.15rem;letter-spacing:.02em}
.vp__sub{color:var(--text-secondary);font-size:.85rem}
.vp__wrap{width:100%;max-width:520px;padding:8px 16px 48px;box-sizing:border-box}
.vp__card{background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:16px;padding:20px;box-shadow:var(--shadow-md);margin-top:12px}
.vp h1{font-family:var(--font-display);font-size:1.5rem;line-height:1.2;margin:4px 0 6px}
.vp p{line-height:1.5;margin:6px 0}
.vp label.f{display:flex;flex-direction:column;gap:4px;font-size:.9rem;font-weight:600;margin-top:12px}
.vp input,.vp select{font:inherit;font-size:1rem;font-weight:400;padding:12px;border:1px solid var(--border-strong);border-radius:10px;background:var(--surface-card);color:var(--text-primary);width:100%;box-sizing:border-box}
.vp .hint{font-size:.8rem;color:var(--text-muted);font-weight:400}
.vp .err{font-size:.82rem;color:var(--color-danger);font-weight:600}
.vp__btn{width:100%;margin-top:18px;padding:14px;border:0;border-radius:12px;background:var(--accent);color:var(--text-on-gold);font:700 1rem var(--font-sans);cursor:pointer}
.vp__btn[disabled]{opacity:.6;cursor:default}
.vp__btn--ghost{background:transparent;color:var(--text-primary);border:1px solid var(--border-strong)}
.vp__chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
.vp__chip{padding:10px 14px;border-radius:999px;border:1px solid var(--border-strong);background:transparent;color:var(--text-primary);font:600 .95rem var(--font-sans);cursor:pointer}
.vp__chip[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:var(--text-on-gold)}
.vp__hosts{list-style:none;margin:6px 0 0;padding:0;border:1px solid var(--border-subtle);border-radius:10px;overflow:hidden}
.vp__hosts button{all:unset;display:block;width:100%;box-sizing:border-box;padding:12px;cursor:pointer;border-bottom:1px solid var(--border-subtle)}
.vp__hosts li:last-child button{border-bottom:0}
.vp__picked{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:12px;border:1px solid var(--accent);border-radius:10px;margin-top:6px;font-weight:600}
.vp__picked button{all:unset;cursor:pointer;color:var(--text-secondary);font-size:.85rem;text-decoration:underline}
.vp__pass{text-align:center}
.vp__code{font-family:var(--font-mono,monospace);font-size:2.6rem;font-weight:800;letter-spacing:.06em;margin:8px 0}
.vp__qr{display:flex;justify-content:center;margin:10px 0}
.vp__qr svg{width:200px;height:200px;border-radius:8px}
.vp__rows{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;text-align:left;margin-top:12px;font-size:.95rem}
.vp__rows dt{color:var(--text-secondary)}
.vp__rows dd{margin:0;font-weight:600}
.vp__note{background:var(--surface-inset);border-radius:12px;padding:12px;font-size:.88rem;line-height:1.5;margin-top:14px;color:var(--text-secondary)}
.vp__ok{background:rgb(22 163 74 / 10%);border:1px solid rgb(22 163 74 / 40%);border-radius:12px;padding:14px;line-height:1.5;margin-top:12px}
.vp__digits{font-family:var(--font-mono,monospace);font-size:2rem;text-align:center;letter-spacing:.4em}
.vp__tick{display:flex;gap:10px;align-items:flex-start;font-size:.9rem;margin-top:12px;font-weight:400}
.vp__tick input{width:20px;height:20px;margin-top:1px;flex:none}
`;
function useCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-vis-public-css")) return;
    const s = document.createElement("style");
    s.id = "rg-vis-public-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

const IST = "Asia/Kolkata";
const fmtT = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, hour: "numeric", minute: "2-digit" }).format(new Date(u)) : "");
const fmtDay = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, weekday: "long", day: "numeric", month: "long" }).format(new Date(u)) : "");
const fmtDate = (d) => (d ? new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long" }).format(new Date(d)) : "");
const status = (e) => (e instanceof ApiError ? e.status : 0);
const msg = (e, f) => (e instanceof ApiError && e.message ? e.message : f);
const ASK = "Please ask at the front desk.";

function Shell({ subtitle, children }) {
  useCss();
  React.useEffect(() => {
    const m = document.querySelector('meta[name="robots"]') || Object.assign(document.createElement("meta"), { name: "robots" });
    m.content = "noindex";
    document.head.appendChild(m);
  }, []);
  return el(
    "div",
    { className: "vp" },
    el("div", { className: "vp__top" }, el("div", { className: "vp__brand" }, "Regalis WorkSpace"), subtitle ? el("div", { className: "vp__sub" }, subtitle) : null),
    el("div", { className: "vp__wrap" }, children)
  );
}

function Notice({ title, text, children }) {
  return el("div", { className: "vp__card", "data-testid": "vp-notice" }, el("h1", null, title), el("p", null, text), children);
}

function QrSvg({ text }) {
  const [path, setPath] = React.useState(null);
  React.useEffect(() => {
    let live = true;
    if (!text) return;
    import("./AssetQr-AS1.js")
      .then((m) => live && setPath(m.qrPath(text, "M", 2)))
      .catch(() => live && setPath(null));
    return () => {
      live = false;
    };
  }, [text]);
  if (!path) return null;
  return el(
    "div",
    { className: "vp__qr" },
    el(
      "svg",
      { viewBox: `0 0 ${path.viewBox} ${path.viewBox}`, role: "img", "aria-label": "Pass QR code", shapeRendering: "crispEdges" },
      el("rect", { width: path.viewBox, height: path.viewBox, fill: "#fff" }),
      el("path", { d: path.d, fill: "#241F19" })
    )
  );
}

/* ---- /v : type the code -------------------------------------------------------------------- */

export function VisitorCodePage() {
  const navigate = useNavigate();
  const [code, setCode] = React.useState("");
  const ok = /^\d{4}$/.test(code);
  return el(
    Shell,
    null,
    el(
      "form",
      {
        className: "vp__card",
        onSubmit: (e) => {
          e.preventDefault();
          if (ok) navigate("/v/" + code);
        }
      },
      el("h1", null, "Visiting someone?"),
      el("p", null, "Type the four numbers shown on the reception screen."),
      el("input", {
        className: "vp__digits",
        inputMode: "numeric",
        autoComplete: "off",
        maxLength: 4,
        "aria-label": "Four-digit code",
        "data-testid": "vp-code",
        value: code,
        onChange: (e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))
      }),
      el("button", { className: "vp__btn", type: "submit", disabled: !ok }, "Continue")
    )
  );
}

/* ---- /v/:token : the walk-in form ----------------------------------------------------------- */

export function VisitorFormPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const typed = /^\d{4}$/.test(token || "");
  const [form, setForm] = React.useState(null);
  const [gone, setGone] = React.useState(null);
  const [f, setF] = React.useState({ name: "", mobile: "", company: "", email: "", purpose: 0 });
  const [noHost, setNoHost] = React.useState(false);
  const [host, setHost] = React.useState(null);
  const [q, setQ] = React.useState("");
  const [hits, setHits] = React.useState([]);
  const [errs, setErrs] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const [fail, setFail] = React.useState("");

  const goneFrom = (e) => {
    const s = status(e);
    if (s === 429) return { title: "Please ask at the front desk", text: ASK };
    if (s === 410)
      return typed
        ? { title: "That code is not right", text: "That code is not right. Please check the four numbers on the reception screen and try again.", retry: true }
        : { title: "This code has expired", text: msg(e, "This code has expired. Please scan the one on the reception screen again.") };
    return null;
  };

  React.useEffect(() => {
    let live = true;
    unwrap(http.get(`/v/${encodeURIComponent(token)}`))
      .then((d) => live && setForm(d))
      .catch((e) => live && setGone(goneFrom(e) || { title: "Something went wrong", text: ASK }));
    return () => {
      live = false;
    };
  }, [token]);

  React.useEffect(() => {
    if (noHost || host || q.trim().length < 3) {
      setHits([]);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      unwrap(http.get("/v/hosts", { params: { token, q: q.trim() } }))
        .then((d) => live && setHits(d || []))
        .catch((e) => {
          if (!live) return;
          const g = goneFrom(e);
          if (g) setGone(g);
        });
    }, 350);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q, noHost, host, token]);

  if (gone)
    return el(
      Shell,
      null,
      el(Notice, { title: gone.title, text: gone.text }, gone.retry ? el("button", { className: "vp__btn vp__btn--ghost", onClick: () => navigate("/v") }, "Type the code again") : null)
    );
  if (!form) return el(Shell, null, el("div", { className: "vp__card" }, "Loading…"));

  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    const er = {};
    if (!f.name.trim()) er.name = "Please give your name.";
    const digits = f.mobile.replace(/\D/g, "").replace(/^(91|0)(?=\d{10}$)/, "");
    if (!/^[6-9]\d{9}$/.test(digits)) er.mobile = "That does not look like a mobile number.";
    if (!f.purpose) er.purpose = "Please tap one of the five.";
    if (!noHost && !host) er.host = "Pick the person you are visiting, or tick the box below.";
    setErrs(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    setFail("");
    try {
      const r = await unwrap(
        http.post(`/v/${encodeURIComponent(token)}/register`, {
          name: f.name.trim(),
          mobile: digits,
          company: f.company.trim() || null,
          email: f.email.trim() || null,
          hostMemberId: noHost ? null : host.id,
          purpose: Number(f.purpose)
        })
      );
      navigate(`/v/pass/${r.passToken}`, { replace: true });
    } catch (e2) {
      const g = goneFrom(e2);
      if (g) setGone(g);
      else if (e2 instanceof ApiError && e2.response && Array.isArray(e2.response.errors) && e2.response.errors.length) {
        const m = {};
        e2.response.errors.forEach((x) => x && x.field && (m[x.field.toLowerCase()] = x.message));
        setErrs(m);
        setFail(Object.keys(m).length ? "" : msg(e2, ASK));
      } else setFail(msg(e2, ASK));
    } finally {
      setBusy(false);
    }
  };

  return el(
    Shell,
    { subtitle: form.subtitle },
    el(
      "form",
      { className: "vp__card", onSubmit: submit, noValidate: true, "data-testid": "vp-form" },
      el("h1", null, "Welcome. Who are you visiting?"),
      el("p", { className: "hint" }, "Fill this in and show the pass to the front desk. You are inside only once the desk has checked you in."),
      el(
        "label",
        { className: "f" },
        "Your name",
        el("input", { value: f.name, onChange: set("name"), autoComplete: "name", maxLength: 120, "data-testid": "vp-name" }),
        errs.name ? el("span", { className: "err" }, errs.name) : null
      ),
      el(
        "label",
        { className: "f" },
        "Mobile number",
        el("input", { value: f.mobile, onChange: set("mobile"), inputMode: "tel", autoComplete: "tel", maxLength: 16, "data-testid": "vp-mobile" }),
        errs.mobile ? el("span", { className: "err" }, errs.mobile) : null
      ),
      form.askCompany
        ? el("label", { className: "f" }, "Company ", el("span", { className: "hint" }, "(optional)"), el("input", { value: f.company, onChange: set("company"), autoComplete: "organization", maxLength: 120 }))
        : null,
      form.askEmail
        ? el("label", { className: "f" }, "Email ", el("span", { className: "hint" }, "(optional)"), el("input", { value: f.email, onChange: set("email"), inputMode: "email", autoComplete: "email", maxLength: 200 }))
        : null,
      el(
        "div",
        { className: "f", style: { marginTop: 12, fontWeight: 600, fontSize: ".9rem" } },
        "Who are you here to see?",
        host
          ? el("div", { className: "vp__picked", "data-testid": "vp-host-picked" }, host.name, el("button", { type: "button", onClick: () => (setHost(null), setQ("")) }, "Change"))
          : noHost
            ? null
            : el(
                F,
                null,
                el("input", {
                  value: q,
                  onChange: (e) => setQ(e.target.value),
                  placeholder: "Type at least three letters of their name",
                  autoComplete: "off",
                  "data-testid": "vp-host",
                  style: { marginTop: 4 }
                }),
                hits.length
                  ? el(
                      "ul",
                      { className: "vp__hosts" },
                      hits.map((h) => el("li", { key: h.id }, el("button", { type: "button", onClick: () => setHost(h), "data-testid": "vp-host-hit" }, h.name)))
                    )
                  : q.trim().length >= 3
                    ? el("div", { className: "hint", style: { marginTop: 6 } }, "No match yet. Check the spelling, or tick the box below and the desk will help.")
                    : null
              ),
        errs.host ? el("span", { className: "err" }, errs.host) : null,
        el(
          "label",
          { className: "vp__tick" },
          el("input", { type: "checkbox", checked: noHost, onChange: (e) => (setNoHost(e.target.checked), setHost(null)), "data-testid": "vp-nohost" }),
          el("span", null, "I am not visiting a member (delivery, maintenance, or I am not sure)")
        )
      ),
      el(
        "div",
        { style: { marginTop: 12, fontWeight: 600, fontSize: ".9rem" } },
        "Why are you here?",
        el(
          "div",
          { className: "vp__chips", role: "group" },
          form.purposes.map((p) =>
            el(
              "button",
              { key: p.id, type: "button", className: "vp__chip", "aria-pressed": String(Number(f.purpose) === p.id), onClick: () => setF({ ...f, purpose: p.id }) },
              p.label
            )
          )
        ),
        errs.purpose ? el("span", { className: "err" }, errs.purpose) : null
      ),
      fail ? el("p", { className: "err", style: { marginTop: 12 } }, fail) : null,
      el("button", { className: "vp__btn", type: "submit", disabled: busy, "data-testid": "vp-submit" }, busy ? "Sending…" : "Get my pass"),
      el("p", { className: "hint", style: { marginTop: 12 } }, `Your details are kept for ${form.retentionMonths} months for building security, then removed.`)
    )
  );
}

/* ---- /v/pass/:token ---------------------------------------------------------------------------- */

const PASS_STATE = { 1: "Expected", 2: "Waiting at reception", 3: "Checked in", 4: "Left the building", 5: "Visit closed", 6: "Visit closed", 7: "Cancelled", 8: "Not admitted" };

export function VisitorPassPage() {
  const { token } = useParams();
  const [pass, setPass] = React.useState(null);
  const [gone, setGone] = React.useState(null);
  const load = React.useCallback(() => {
    unwrap(http.get(`/v/pass/${encodeURIComponent(token)}`))
      .then(setPass)
      .catch((e) =>
        setGone(status(e) === 429 ? { title: "Please ask at the front desk", text: ASK } : { title: "This pass has expired", text: "This link has expired, please ask at the front desk." })
      );
  }, [token]);
  React.useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);
  if (gone) return el(Shell, null, el(Notice, gone));
  if (!pass) return el(Shell, null, el("div", { className: "vp__card" }, "Loading…"));
  const waiting = pass.state === 2 || pass.state === 1;
  return el(
    Shell,
    null,
    el(
      "div",
      { className: "vp__card vp__pass", "data-testid": "vp-pass" },
      el("div", { className: "vp__sub" }, "Visitor pass"),
      el("div", { className: "vp__code", "data-testid": "vp-pass-code" }, pass.code),
      el("h1", null, pass.name),
      el(QrSvg, { text: pass.code }),
      el(
        "dl",
        { className: "vp__rows" },
        el("dt", null, "Visiting"),
        el("dd", null, pass.hostLabel),
        el("dt", null, "Reason"),
        el("dd", null, pass.purpose),
        el("dt", null, "Status"),
        el("dd", { "data-testid": "vp-pass-state" }, PASS_STATE[pass.state] || ""),
        el("dt", null, "Wi-Fi"),
        el("dd", null, pass.wifiLine),
        el("dt", null, "Valid until"),
        el("dd", null, "Tonight, " + fmtT(pass.validUntilUtc))
      ),
      el(
        "div",
        { className: "vp__note" },
        waiting
          ? "Please show this pass to the front desk. You are inside the building only once someone at the desk has checked you in."
          : "Keep this page open until you leave. It stops working at midnight."
      )
    )
  );
}

/* ---- /i/:token : invitation ------------------------------------------------------------------- */

export function VisitorInvitationPage() {
  const { token } = useParams();
  const [inv, setInv] = React.useState(null);
  const [gone, setGone] = React.useState(null);
  const [mode, setMode] = React.useState("");
  const [done, setDone] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [fix, setFix] = React.useState({ name: "", company: "", mobile: "" });
  const [fail, setFail] = React.useState("");
  const goneOf = (e) => (status(e) === 429 ? { title: "Please ask at the front desk", text: ASK } : { title: "This link has expired", text: "This link has expired, please ask at the front desk." });
  React.useEffect(() => {
    unwrap(http.get(`/i/${encodeURIComponent(token)}`))
      .then((d) => {
        setInv(d);
        setFix({ name: d.guestName || "", company: d.company || "", mobile: "" });
      })
      .catch((e) => setGone(goneOf(e)));
  }, [token]);
  if (gone) return el(Shell, null, el(Notice, gone));
  if (!inv) return el(Shell, null, el("div", { className: "vp__card" }, "Loading…"));

  const act = async (path, body) => {
    setBusy(true);
    setFail("");
    try {
      const r = await unwrap(http.post(`/i/${encodeURIComponent(token)}/${path}`, body || {}));
      if (path === "correct") {
        setInv(r);
        setDone("Thank you. Your host has been told what changed.");
      } else setDone(r);
      if (path === "confirm") setInv({ ...inv, confirmed: true });
      if (path === "decline") setInv({ ...inv, declined: true });
      setMode("");
    } catch (e) {
      if (status(e) === 410 || status(e) === 429) setGone(goneOf(e));
      else setFail(msg(e, ASK));
    } finally {
      setBusy(false);
    }
  };

  const when = inv.expectedUtc ? `${fmtDay(inv.expectedUtc)}, ${fmtT(inv.expectedUtc)}` : fmtDate(inv.visitDate);
  return el(
    Shell,
    { subtitle: inv.building },
    el(
      "div",
      { className: "vp__card", "data-testid": "vp-invite" },
      el("div", { className: "vp__sub" }, "You are invited"),
      el("h1", null, `${inv.hostFirstName} is expecting you`),
      el(
        "dl",
        { className: "vp__rows" },
        el("dt", null, "When"),
        el("dd", null, when),
        el("dt", null, "Where"),
        el("dd", null, inv.where + (inv.floor ? `, floor ${inv.floor}` : "")),
        el("dt", null, "Host"),
        el("dd", null, inv.hostName),
        el("dt", null, "Guest"),
        el("dd", { "data-testid": "vp-invite-guest" }, inv.guestName + (inv.company ? ` (${inv.company})` : "")),
        inv.mobileMasked ? el(F, null, el("dt", null, "Mobile"), el("dd", null, inv.mobileMasked)) : null,
        el("dt", null, "Pass"),
        el("dd", { "data-testid": "vp-invite-code" }, inv.code)
      ),
      inv.declined ? null : el(QrSvg, { text: inv.qrText }),
      el("div", { className: "vp__note" }, "Show this at the front desk when you arrive. This is not a key: you are inside the building only once someone at the desk has checked you in."),
      done ? el("div", { className: "vp__ok", "data-testid": "vp-invite-done" }, done) : null,
      fail ? el("p", { className: "err" }, fail) : null,
      inv.declined
        ? el("div", { className: "vp__ok" }, "You told us you cannot come. Your host knows.")
        : mode === "correct"
          ? el(
              "form",
              {
                onSubmit: (e) => {
                  e.preventDefault();
                  act("correct", { name: fix.name.trim() || null, company: fix.company.trim() || null, mobile: fix.mobile.trim() || null });
                }
              },
              el("label", { className: "f" }, "Your name", el("input", { value: fix.name, maxLength: 120, onChange: (e) => setFix({ ...fix, name: e.target.value }) })),
              el("label", { className: "f" }, "Company", el("input", { value: fix.company, maxLength: 120, onChange: (e) => setFix({ ...fix, company: e.target.value }) })),
              el(
                "label",
                { className: "f" },
                "Mobile number ",
                el("span", { className: "hint" }, "(only if it changed)"),
                el("input", { value: fix.mobile, inputMode: "tel", maxLength: 16, onChange: (e) => setFix({ ...fix, mobile: e.target.value }) })
              ),
              el("button", { className: "vp__btn", type: "submit", disabled: busy }, "Save my details"),
              el("button", { className: "vp__btn vp__btn--ghost", type: "button", onClick: () => setMode("") }, "Back")
            )
          : el(
              F,
              null,
              inv.confirmed
                ? el("div", { className: "vp__ok" }, "You said you are coming. See you then.")
                : el("button", { className: "vp__btn", disabled: busy, onClick: () => act("confirm"), "data-testid": "vp-confirm" }, "I am coming"),
              el("button", { className: "vp__btn vp__btn--ghost", disabled: busy, onClick: () => setMode("correct") }, "My details are wrong"),
              el("button", { className: "vp__btn vp__btn--ghost", disabled: busy, onClick: () => act("decline"), "data-testid": "vp-decline" }, "I cannot come")
            )
    )
  );
}
