/**
 * Documents (24 Dec 2026, kit deploy/documents) - customer and admin screens.
 *
 * Customer portal (signed-in customers; the API only ever returns the caller's own documents):
 *   /documents                       Screen 1/2: what we need from you, what we have sent you (virtual office: the hold)
 *   /documents/:key                  one document: its files, its state, the reason if it was sent back
 *   DocNavBadge                      the amber count beside "Documents" in the sidebar
 * Admin / staff (DOC.VIEW; actions need DOC.CHECK / DOC.SEND / DOC.RELEASE; tabs DOC.OWN / DOC.SETTINGS):
 *   /admin/documents                 Screen 3: the customer list, ordered by what needs doing
 *   /admin/documents/customer/:id    Screen 4: one customer, both directions
 *   /admin/documents/send            Screen 5: send a document (DOC.SEND)
 *   /admin/documents/own[/:id]       Screen 6: our own documents, one document (DOC.OWN)
 *   /admin/documents/lists           the required lists (DOC.SETTINGS edits)
 *   /admin/documents/settings        settings, chips, templates, categories, who sees what (DOC.SETTINGS)
 *
 * Data: /api/portal/documents/*, /api/admin/documents/*. Files open through ten-minute signed links minted per click.
 * Hand-maintained chunk: index-DI5X4c9f.js imports it by name; bump its revision in sw.js when it changes.
 * Times come from the API in UTC and are shown in IST.
 */
import {
  a as useToast,
  R as usePermission,
  r as React,
  A as ApiError,
  j as X,
  p as Button,
  I as Input,
  F as Select,
  D as unwrap,
  E as http,
  u as useNavigate,
  Y as useParams,
  G as Spinner,
  g as Link
} from "./index-DI5X4c9f.js";
import { B as Badge } from "./Badge-BU5iAxex.js";
import { M as Modal } from "./Modal-BtdVDo1B.js";
import { P as PageHeader } from "./PageHeader-Y96MMVry.js";
import { C as Checkbox } from "./Checkbox-CO1-Cn20.js";
import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";

/* ---------------------------------------------------------------------------------------- */
/* helpers                                                                                    */
/* ---------------------------------------------------------------------------------------- */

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
.dc-wrap{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:var(--space-4);align-items:start}
@media (max-width:1100px){.dc-wrap{grid-template-columns:1fr}}
.dc-who{color:var(--text-secondary);margin:-4px 0 var(--space-4);font-size:var(--font-size-sm)}
.dc-card{background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:var(--radius-lg);padding:var(--space-4);box-shadow:var(--shadow-sm);margin-bottom:var(--space-4);min-width:0}
.dc-card h3{margin:0 0 6px;font-size:1.05rem;font-family:var(--font-display)}
.dc-card p{margin:0 0 6px;line-height:1.5}
.dc-card--amber{background:color-mix(in srgb,var(--color-warning) 9%,var(--surface-card));border-color:color-mix(in srgb,var(--color-warning) 40%,transparent)}
.dc-card--blue{background:color-mix(in srgb,var(--color-info,#2f6fb3) 8%,var(--surface-card));border-color:color-mix(in srgb,var(--color-info,#2f6fb3) 35%,transparent)}
.dc-card--red{background:color-mix(in srgb,var(--color-danger) 7%,var(--surface-card));border-color:color-mix(in srgb,var(--color-danger) 35%,transparent)}
.dc-card--work{border:2px solid var(--color-warning)}
.dc-progress{display:flex;gap:var(--space-4);align-items:center;flex-wrap:wrap}
.dc-progress__text{flex:1 1 320px;min-width:0}
.dc-progress__meter{flex:0 0 200px;text-align:right}
.dc-progress__num{font-family:var(--font-display);font-size:1.9rem;font-weight:700}
.dc-progress__num small{font-size:1rem;color:var(--text-secondary);font-weight:600;margin-left:4px}
.dc-bar{height:8px;border-radius:99px;background:var(--surface-inset);overflow:hidden;margin-top:4px}
.dc-bar>i{display:block;height:100%;background:var(--color-warning);border-radius:99px}
.dc-h2{font-family:var(--font-display);font-size:1.3rem;margin:var(--space-4) 0 2px}
.dc-h2sub{color:var(--text-secondary);font-size:var(--font-size-sm);margin:0 0 var(--space-3)}
.dc-line{display:flex;gap:var(--space-3);align-items:flex-start;background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:var(--space-3) var(--space-4);margin-bottom:10px;min-width:0}
.dc-line--back{border-color:color-mix(in srgb,var(--color-danger) 40%,transparent);background:color-mix(in srgb,var(--color-danger) 4%,var(--surface-card))}
.dc-line--na{border-style:dashed;background:transparent;color:var(--text-secondary)}
.dc-icon{flex:0 0 40px;height:40px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-weight:800;background:var(--surface-inset);color:var(--text-secondary)}
.dc-icon--back{background:color-mix(in srgb,var(--color-danger) 14%,transparent);color:var(--color-danger)}
.dc-icon--wait{background:color-mix(in srgb,var(--color-warning) 16%,transparent);color:var(--color-warning)}
.dc-icon--ok{background:color-mix(in srgb,var(--color-success) 16%,transparent);color:var(--color-success)}
.dc-line__main{flex:1 1 auto;min-width:0}
.dc-line__name{font-weight:700;overflow-wrap:anywhere}
.dc-line__name a{color:inherit;text-decoration:none}
.dc-line__name a:hover{text-decoration:underline}
.dc-line__sub{font-size:var(--font-size-sm);color:var(--text-secondary);margin-top:2px;line-height:1.45;overflow-wrap:anywhere}
.dc-line__sub b{color:var(--text-primary)}
.dc-red{color:var(--color-danger)}
.dc-red b{color:var(--color-danger)}
.dc-amber{color:var(--color-warning);font-weight:700}
.dc-green{color:var(--color-success);font-weight:700}
.dc-line__acts{flex:0 0 auto;display:flex;flex-direction:column;align-items:flex-end;gap:6px}
.dc-links{display:flex;gap:4px;align-items:center;font-size:var(--font-size-sm);flex-wrap:wrap;justify-content:flex-end}
.dc-link{background:none;border:0;padding:0;color:var(--text-secondary);cursor:pointer;font:inherit;text-decoration:underline;text-underline-offset:2px}
.dc-link:hover{color:var(--text-primary)}
.dc-link[disabled]{opacity:.5;cursor:default}
@media (max-width:640px){.dc-line{flex-wrap:wrap}.dc-line__acts{flex:1 1 100%;align-items:flex-start}.dc-links{justify-content:flex-start}.dc-icon{display:none}}
.dc-rail .dc-card{padding:var(--space-3) var(--space-4)}
.dc-rail h4{margin:0 0 6px;font-size:.95rem}
.dc-rail p{font-size:var(--font-size-sm);color:var(--text-secondary);margin:0 0 6px;line-height:1.5}
.dc-figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:var(--space-3);margin-bottom:var(--space-4)}
.dc-fig{background:var(--surface-card);border:1px solid var(--border-subtle);border-radius:var(--radius-md);padding:var(--space-3) var(--space-4);box-shadow:var(--shadow-sm)}
.dc-fig__label{font-size:var(--font-size-sm);color:var(--text-secondary)}
.dc-fig__value{font-size:1.8rem;font-weight:800;font-family:var(--font-display);line-height:1.2}
.dc-fig__sub{font-size:var(--font-size-xs);color:var(--text-muted)}
.dc-fig--amber .dc-fig__value{color:var(--color-warning)}
.dc-fig--green .dc-fig__value{color:var(--color-success)}
.dc-fig--red .dc-fig__value{color:var(--color-danger)}
.dc-tabs{display:flex;gap:4px;border-bottom:1px solid var(--border-subtle);margin-bottom:var(--space-4);overflow-x:auto}
.dc-tab{padding:10px 14px;border:0;background:none;cursor:pointer;font:inherit;font-weight:600;color:var(--text-secondary);border-bottom:2px solid transparent;white-space:nowrap}
.dc-tab.is-on{color:var(--text-primary);border-bottom-color:var(--color-warning)}
.dc-scroll{overflow-x:auto}
.dc-table{width:100%;border-collapse:collapse;font-size:var(--font-size-sm)}
.dc-table th{text-align:left;color:var(--text-secondary);font-weight:600;padding:8px;border-bottom:1px solid var(--border-subtle);white-space:nowrap}
.dc-table td{padding:8px;border-bottom:1px solid var(--border-subtle);vertical-align:top}
.dc-table tr[data-click]{cursor:pointer}
.dc-table tr[data-click]:hover td{background:var(--surface-inset)}
.dc-muted{color:var(--text-muted);font-size:var(--font-size-sm)}
.dc-sub{display:block;color:var(--text-secondary);font-size:var(--font-size-xs);margin-top:2px}
.dc-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.dc-chips{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.dc-chip{border:1px solid var(--border-subtle);background:var(--surface-card);border-radius:99px;padding:5px 12px;cursor:pointer;font:inherit;font-size:var(--font-size-sm)}
.dc-chip.is-on{border-color:var(--color-warning);background:color-mix(in srgb,var(--color-warning) 14%,var(--surface-card));font-weight:700}
.dc-textarea{width:100%;min-height:84px;padding:8px 10px;border:1px solid var(--border-default,var(--border-subtle));border-radius:var(--radius-sm,6px);background:var(--surface-input,var(--surface-card));color:inherit;font:inherit;resize:vertical;box-sizing:border-box}
.dc-textarea--tall{min-height:220px;font-family:var(--font-mono,monospace);font-size:.85rem}
.dc-reason{margin-top:10px;padding:10px 12px;border:1px dashed var(--border-subtle);border-radius:var(--radius-md)}
.dc-tl{list-style:none;margin:0;padding:0}
.dc-tl li{padding:8px 0;border-bottom:1px solid var(--border-subtle);font-size:var(--font-size-sm)}
.dc-tl li:last-child{border-bottom:0}
.dc-tl time{color:var(--text-muted);margin-right:8px;white-space:nowrap}
.dc-grid2{display:grid;grid-template-columns:1fr 1fr;gap:var(--space-3)}
@media (max-width:640px){.dc-grid2{grid-template-columns:1fr}}
.dc-form>*{margin-bottom:var(--space-3)}
.dc-drop{border:2px dashed var(--border-subtle);border-radius:var(--radius-md);padding:var(--space-4);text-align:center;color:var(--text-secondary)}
.dc-drop.is-over{border-color:var(--color-warning)}
.dc-foot{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:var(--space-3);margin-top:var(--space-4)}
.dc-foot p{font-size:var(--font-size-sm);color:var(--text-secondary);margin:0;line-height:1.5}
.dc-set{display:flex;justify-content:space-between;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--border-subtle);flex-wrap:wrap}
.dc-set__ctl{flex:0 0 280px;max-width:100%}
.dc-thumb{max-width:100%;max-height:360px;border-radius:var(--radius-md);border:1px solid var(--border-subtle)}
`;
function useCss() {
  React.useEffect(() => {
    if (document.getElementById("rg-documents-css")) return;
    const s = document.createElement("style");
    s.id = "rg-documents-css";
    s.textContent = CSS;
    document.head.appendChild(s);
  }, []);
}

const IST = "Asia/Kolkata";
const fmtD = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", year: "numeric" }).format(new Date(u)) : "—");
const fmtDM = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "long" }).format(new Date(u)) : "—");
const fmtDT = (u) => (u ? new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(u)) : "—");
const fmtDay = (d) => (d ? new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }).format(new Date(d + "T00:00:00Z")) : "—");
const errMsg = (e, fallback) => (e instanceof ApiError && e.message ? e.message : fallback);
const pages = (n) => (n ? ` · ${n} page${n === 1 ? "" : "s"}` : "");
const size = (b) => (b == null ? "" : b > 1048576 ? ` · ${(b / 1048576).toFixed(1)} MB` : ` · ${Math.max(1, Math.round(b / 1024))} KB`);
const since = (u) => {
  if (!u) return "";
  const d = Math.floor((Date.now() - new Date(u).getTime()) / 864e5);
  return d <= 0 ? "today" : d === 1 ? "yesterday" : `${d} days`;
};
const WORDS = ["Nothing", "One thing", "Two things", "Three things", "Four things", "Five things", "Six things", "Seven things", "Eight things", "Nine things", "Ten things"];
const words = (n) => WORDS[n] || `${n} things`;
const sentence = (names) => {
  const l = (names || []).map((n) => (/^(what|the|a|an|your)\s/i.test(n) ? "" : "your ") + (n.length > 1 && /[A-Z]/.test(n[0]) && !/[A-Z]/.test(n[1]) ? n[0].toLowerCase() + n.slice(1) : n));
  if (l.length === 0) return "";
  if (l.length === 1) return l[0].charAt(0).toUpperCase() + l[0].slice(1);
  const s = l.slice(0, -1).join(", ") + ", and " + l[l.length - 1];
  return s.charAt(0).toUpperCase() + s.slice(1);
};
const STATE_TONE = { 1: "neutral", 2: "warning", 3: "success", 4: "danger", 5: "neutral", 6: "danger", 7: "success", 8: "neutral" };
const StateBadge = ({ state, label }) => el(Badge, { tone: STATE_TONE[state] || "neutral" }, label);
const KINDS = [
  [1, "Agreement to sign"],
  [2, "No-objection certificate"],
  [3, "Rent agreement"],
  [4, "Utility bill copy"],
  [5, "Address proof letter"],
  [6, "Receipt"],
  [7, "Welcome pack"],
  [8, "Something else"]
];
const HELD_KINDS = new Set([2, 3, 4]);
const TYPES = [
  [1, "Cabin"],
  [2, "Dedicated desk"],
  [3, "Hot desk / monthly pass"],
  [4, "Virtual office"]
];
const membershipText = (ms) => (ms || []).map((m) => `${m.label} since ${fmtD(m.sinceUtc)}`).join(" · ");

function openWhatsApp(url) {
  if (!url) return;
  const w = window.open(url, "_blank", "noopener");
  if (!w) window.location.href = url;
}

/** Mint a signed link (after the server's permission check) and open or download it. */
async function openFile(path, mode, toast) {
  const w = mode === "download" ? null : window.open("about:blank", "_blank");
  try {
    const r = await unwrap(http.post(path, {}, { params: { mode } }));
    if (mode === "download") {
      const a = document.createElement("a");
      a.href = r.url;
      a.rel = "noopener";
      document.body.appendChild(a);
      a.click();
      a.remove();
    } else if (w) w.location.href = r.url;
    else window.location.href = r.url;
  } catch (e) {
    if (w) w.close();
    toast.error(errMsg(e, "That file could not be opened."));
  }
}
const portalLink = (docId, versionId) => `/portal/documents/${docId}/link` + (versionId ? `?versionId=${versionId}` : "");
const adminLink = (docId, versionId) => `/admin/documents/${docId}/link` + (versionId ? `?versionId=${versionId}` : "");

/** A browser-made JPEG preview, for HEIC files the server cannot read (15). Null when the browser cannot decode it. */
async function jpegPreview(file) {
  if (!/heic|heif/i.test(file.type || "") && !/\.(heic|heif)$/i.test(file.name || "")) return null;
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 1200 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale);
    c.height = Math.round(bmp.height * scale);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return await new Promise((res) => c.toBlob((b) => res(b), "image/jpeg", 0.85));
  } catch (e) {
    return null;
  }
}

async function postFile(path, file, fields) {
  const fd = new FormData();
  if (file) {
    fd.append("file", file, file.name);
    const prev = await jpegPreview(file);
    if (prev) fd.append("preview", prev, "preview.jpg");
  }
  Object.entries(fields || {}).forEach(([k, v]) => fd.append(k, typeof v === "string" ? v : JSON.stringify(v)));
  return unwrap(http.post(path, fd, { headers: { "Content-Type": "multipart/form-data" }, timeout: 180000 }));
}

const ACCEPT = ".pdf,.jpg,.jpeg,.png,.heic,.heif,.doc,.docx,.xls,.xlsx,application/pdf,image/*";

/** A button that opens the file chooser (on a phone: the camera or the files). */
function FileButton({ label, onFile, variant, size, busy, testId, disabled }) {
  const ref = React.useRef(null);
  return el(
    F,
    null,
    el("input", {
      ref,
      type: "file",
      accept: ACCEPT,
      style: { display: "none" },
      "data-testid": testId ? testId + "-input" : void 0,
      onChange: (e) => {
        const f = e.target.files && e.target.files[0];
        e.target.value = "";
        if (f) onFile(f);
      }
    }),
    el(Button, { variant: variant || "primary", size: size || "sm", loading: busy, disabled, onClick: () => ref.current && ref.current.click(), "data-testid": testId }, label)
  );
}

function Textarea({ label, value, onChange, maxLength, placeholder, tall, testId, hint }) {
  const id = React.useId();
  return el(
    "div",
    { className: "field" },
    label ? el("label", { className: "field__label", htmlFor: id }, label) : null,
    el("textarea", { id, className: "dc-textarea" + (tall ? " dc-textarea--tall" : ""), value: value || "", onChange, maxLength, placeholder, "data-testid": testId }),
    hint ? el("div", { className: "dc-muted", style: { marginTop: 4 } }, hint) : null
  );
}

function ReasonModal({ title, intro, label, okLabel, danger, onOk, onClose, chips, required = true }) {
  const [busy, setBusy] = React.useState(false);
  const [reason, setReason] = React.useState("");
  const [chip, setChip] = React.useState(null);
  return el(
    Modal,
    {
      open: true,
      title,
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", disabled: busy, onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: danger ? "danger" : "primary",
            loading: busy,
            disabled: required && !reason.trim(),
            "data-testid": "dc-reason-ok",
            onClick: async () => {
              setBusy(true);
              try {
                await onOk(reason.trim());
              } finally {
                setBusy(false);
              }
            }
          },
          okLabel
        )
      )
    },
    intro ? el("p", { style: { marginTop: 0 } }, intro) : null,
    chips && chips.length
      ? el(
          "div",
          { className: "dc-chips" },
          chips.map((c) =>
            el(
              "button",
              {
                key: c.label,
                type: "button",
                className: "dc-chip" + (chip === c.label ? " is-on" : ""),
                onClick: () => {
                  setChip(c.label);
                  setReason(c.sentence);
                }
              },
              c.label
            )
          )
        )
      : null,
    el(Textarea, { label: label || "Reason", value: reason, maxLength: 1000, onChange: (e) => setReason(e.target.value), testId: "dc-reason" }),
    chips ? el("p", { className: "dc-muted" }, "This sentence is shown to the customer word for word. A rejection with no explanation produces a telephone call and a second wrong upload.") : null
  );
}

function Fig({ label, value, sub, tone, testId }) {
  return el("div", { className: "dc-fig" + (tone ? " dc-fig--" + tone : ""), "data-testid": testId }, el("div", { className: "dc-fig__label" }, label), el("div", { className: "dc-fig__value" }, value), sub ? el("div", { className: "dc-fig__sub" }, sub) : null);
}

function useLoad(fn, deps) {
  const [data, setData] = React.useState(null);
  const [error, setError] = React.useState(null);
  const [loading, setLoading] = React.useState(true);
  const reload = React.useCallback(async () => {
    setLoading(true);
    try {
      setData(await fn());
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line
  }, deps);
  React.useEffect(() => {
    reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

function LoadError({ error, reload }) {
  return el(EmptyState, {
    title: error instanceof ApiError && error.status === 403 ? "You do not have access to this" : "This could not be loaded",
    description: errMsg(error, "Please try again."),
    action: reload ? el(Button, { variant: "outline", onClick: reload }, "Try again") : void 0
  });
}

/* ---------------------------------------------------------------------------------------- */
/* customer: the sidebar badge                                                                */
/* ---------------------------------------------------------------------------------------- */

export function DocNavBadge() {
  return null;
}
function DocNavBadgeOff() {
  const [n, setN] = React.useState(0);
  React.useEffect(() => {
    let live = true;
    const load = () =>
      unwrap(http.get("/portal/documents/badge"))
        .then((v) => live && setN(Number(v) || 0))
        .catch(() => {});
    load();
    const t = setInterval(load, 120000);
    const on = () => load();
    window.addEventListener("rg-documents-changed", on);
    return () => {
      live = false;
      clearInterval(t);
      window.removeEventListener("rg-documents-changed", on);
    };
  }, []);
  if (!n) return null;
  return el(
    "span",
    {
      "data-testid": "dc-nav-badge",
      "aria-label": `${n} outstanding`,
      style: { marginLeft: "auto", background: "var(--color-warning)", color: "#1b1407", borderRadius: 99, fontSize: 11, fontWeight: 800, minWidth: 18, height: 18, padding: "0 5px", display: "inline-flex", alignItems: "center", justifyContent: "center" }
    },
    String(n)
  );
}
const changed = () => window.dispatchEvent(new Event("rg-documents-changed"));

/* ---------------------------------------------------------------------------------------- */
/* customer: Screen 1 and 2                                                                   */
/* ---------------------------------------------------------------------------------------- */

function NeededLine({ line, onUpload, onDeclare, busy, toast }) {
  const s = line.state;
  const open = (mode, versionId) => openFile(portalLink(line.documentId, versionId), mode, toast);
  const fileText = line.fileName ? ` · ${line.fileName}${pages(line.pageCount)}` : "";
  let cls = "dc-line",
    icon = el("div", { className: "dc-icon" }, "↑"),
    sub,
    acts;
  const sentOne = line.sentDocumentId ? el("button", { className: "dc-link", onClick: () => openFile(portalLink(line.sentDocumentId), "view", toast) }, "Open the one we sent") : null;
  const uploadBtn = (label) =>
    line.isDeclaration
      ? el(Button, { size: "sm", variant: "primary", onClick: () => onDeclare(line), "data-testid": "dc-declare" }, label === "Upload" ? "Write it" : "Write it again")
      : el(FileButton, { label, busy: busy === line.key, onFile: (f) => onUpload(line, f), testId: "dc-upload" });
  if (s === 4) {
    cls += " dc-line--back";
    icon = el("div", { className: "dc-icon dc-icon--back" }, "!");
    sub = el("div", { className: "dc-line__sub dc-red" }, el("b", null, `Sent back on ${fmtDM(line.checkedUtc)}. `), line.rejectionReason || "");
    acts = el(F, null, uploadBtn("Upload again"), line.canOpen ? el("div", { className: "dc-links" }, el("button", { className: "dc-link", onClick: () => open("view", line.currentVersionId) }, "See what you sent")) : null);
  } else if (s === 2) {
    icon = el("div", { className: "dc-icon dc-icon--wait" }, "◷");
    sub = el(
      "div",
      { className: "dc-line__sub" },
      el("b", { className: "dc-amber" }, `With us since ${since(line.uploadedUtc)}. `),
      line.isDeclaration ? `"${line.declarationText || ""}" ` : `Uploaded ${fmtDM(line.uploadedUtc)}${fileText}. `,
      line.uploadedByStaff ? "Uploaded by Regalis on your behalf. " : "",
      "Somebody at the front desk will check it — there is nothing for you to do."
    );
    acts = el(
      F,
      null,
      el(StateBadge, { state: 2, label: "Being checked" }),
      el(
        "div",
        { className: "dc-links" },
        line.canOpen && !line.isDeclaration ? el("button", { className: "dc-link", onClick: () => open("view") }, "Open") : null,
        line.canOpen && !line.isDeclaration ? "·" : null,
        line.isDeclaration
          ? el("button", { className: "dc-link", onClick: () => onDeclare(line) }, "Change")
          : el(FileButton, { label: "Replace", variant: "ghost", busy: busy === line.key, onFile: (f) => onUpload(line, f), testId: "dc-replace" })
      )
    );
  } else if (s === 3) {
    icon = el("div", { className: "dc-icon dc-icon--ok" }, "✓");
    sub = el("div", { className: "dc-line__sub" }, `Accepted ${fmtD(line.acceptedUtc)}`, line.isDeclaration ? ` · "${line.acceptedDeclaration || line.declarationText || ""}"` : fileText, line.fileCount > 1 ? ` · ${line.fileCount} files` : "", line.uploadedByStaff ? " · uploaded by Regalis on your behalf" : "");
    acts = el(
      F,
      null,
      el(StateBadge, { state: 3, label: "Accepted" }),
      !line.isDeclaration && line.canOpen
        ? el("div", { className: "dc-links" }, el("button", { className: "dc-link", onClick: () => open("view", line.acceptedVersionId) }, "Open"), "·", el("button", { className: "dc-link", onClick: () => open("download", line.acceptedVersionId) }, "Download"))
        : null,
      !line.isDeclaration ? el("div", { className: "dc-links" }, el(FileButton, { label: "Replace", variant: "ghost", busy: busy === line.key, onFile: (f) => onUpload(line, f), testId: "dc-replace" })) : null
    );
  } else if (s === 5) {
    cls += " dc-line--na";
    icon = el("div", { className: "dc-icon" }, "—");
    sub = el("div", { className: "dc-line__sub" }, `Not needed — ${line.notApplicableReason || ""}. Shown so you can see we have not forgotten it.`);
    acts = el(StateBadge, { state: 5, label: "Does not apply" });
  } else {
    sub = el("div", { className: "dc-line__sub" }, line.sentDocumentId && line.sentUtc ? `We sent you this on ${fmtDM(line.sentUtc)}. ` : "", line.helpText || "", line.isSensitive ? " Only the staff who need to check it can open it." : "");
    acts = el(F, null, uploadBtn("Upload"), sentOne ? el("div", { className: "dc-links" }, sentOne) : null);
  }
  return el(
    "div",
    { className: cls, "data-testid": "dc-line", "data-state": s },
    icon,
    el("div", { className: "dc-line__main" }, el("div", { className: "dc-line__name" }, el(Link, { to: `/documents/${line.key}` }, line.name)), sub),
    el("div", { className: "dc-line__acts" }, acts)
  );
}

function SentLine({ d, toast, admin, actions }) {
  const link = admin ? adminLink : portalLink;
  const held = d.state === 6 || (!d.documentId && d.isHeldLine);
  return el(
    "div",
    { className: "dc-line" + (held ? " dc-line--na" : ""), "data-testid": "dc-sent", "data-state": d.state },
    el("div", { className: "dc-icon" + (held ? " dc-icon--back" : d.documentId ? " dc-icon--ok" : "") }, held ? "⏸" : "▤"),
    el(
      "div",
      { className: "dc-line__main" },
      el("div", { className: "dc-line__name" }, d.name),
      el(
        "div",
        { className: "dc-line__sub" },
        d.fileName ? `${d.fileName}${pages(d.pageCount)}` : held ? "Held back until your list is complete." : "",
        d.purposeText ? el("span", { className: "dc-sub" }, d.purposeText) : null,
        d.customerNote ? el("span", { className: "dc-sub" }, `“${d.customerNote}”`) : null,
        d.sentUtc && !held ? el("span", { className: "dc-sub" }, `Sent ${fmtD(d.sentUtc)}`, admin && d.sentByName ? ` by ${d.sentByName}` : "", admin ? (d.firstOpenedUtc ? ` · first opened ${fmtDT(d.firstOpenedUtc)}` : " · not opened yet") : "") : null,
        d.awaitingSignature ? el("span", { className: "dc-sub dc-red" }, "Waiting for it back, signed") : null,
        admin && d.releasedEarlyUtc ? el("span", { className: "dc-sub dc-red" }, `Released early ${fmtD(d.releasedEarlyUtc)} by ${d.releasedEarlyByName || "a manager"}: ${d.releasedEarlyReason || ""}`) : null
      )
    ),
    el(
      "div",
      { className: "dc-line__acts" },
      held ? el(StateBadge, { state: 6, label: "Held back" }) : admin ? el(StateBadge, { state: d.state, label: d.stateLabel }) : null,
      d.documentId && d.canOpen && !held
        ? el("div", { className: "dc-links" }, el(Button, { size: "sm", variant: "outline", onClick: () => openFile(link(d.documentId), "view", toast), "data-testid": "dc-sent-open" }, "Open"), el(Button, { size: "sm", variant: "outline", onClick: () => openFile(link(d.documentId), "download", toast) }, "Download"))
        : null,
      actions
    )
  );
}

function DeclareModal({ line, onClose, onSaved }) {
  const toast = useToast();
  const [text, setText] = React.useState(line.declarationText || "");
  const [busy, setBusy] = React.useState(false);
  return el(
    Modal,
    {
      open: true,
      title: line.name,
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: "primary",
            loading: busy,
            "data-testid": "dc-declare-save",
            onClick: async () => {
              setBusy(true);
              try {
                await unwrap(http.post(`/portal/documents/lines/${line.key}/declare`, { text }));
                toast.success("Saved. We will check it and let you know.");
                onSaved();
              } catch (e) {
                toast.error(errMsg(e, "That could not be saved."));
              } finally {
                setBusy(false);
              }
            }
          },
          "Send it to us"
        )
      )
    },
    el("p", { style: { marginTop: 0 } }, line.helpText || "Say in a line what the address will be used for."),
    el(Textarea, { label: "In your words", value: text, maxLength: 1000, onChange: (e) => setText(e.target.value), testId: "dc-declare-text" })
  );
}

export function PortalDocumentsPage() {
  return el(GoTo, { to: "/" });
}
function PortalDocumentsPageOff() {
  useCss();
  const toast = useToast();
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get("/portal/documents")), []);
  const [busy, setBusy] = React.useState(null);
  const [declare, setDeclare] = React.useState(null);
  const [zipBusy, setZipBusy] = React.useState(false);
  const [remBusy, setRemBusy] = React.useState(false);

  const upload = async (line, file) => {
    setBusy(line.key);
    try {
      await postFile(`/portal/documents/lines/${line.key}/upload`, file);
      toast.success("Uploaded. We will check it and let you know.");
      changed();
      await reload();
    } catch (e) {
      toast.error(errMsg(e, "That file could not be uploaded."));
    } finally {
      setBusy(null);
    }
  };
  const zip = async () => {
    setZipBusy(true);
    try {
      const r = await http.get("/portal/documents/zip", { responseType: "blob", timeout: 180000 });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = "Regalis documents.zip";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      toast.error("The zip could not be made. Please try again.");
    } finally {
      setZipBusy(false);
    }
  };
  const reminders = async (off) => {
    setRemBusy(true);
    try {
      await unwrap(http.put("/portal/documents/reminders", { off }));
      toast.success(off ? "Reminders are off. Your list still shows here." : "Reminders are on.");
      await reload();
    } catch (e) {
      toast.error(errMsg(e, "That could not be saved."));
    } finally {
      setRemBusy(false);
    }
  };

  if (loading && !data) return el(Spinner, { center: true });
  if (error && !data) return el(F, null, el(PageHeader, { title: "Documents" }), el(LoadError, { error, reload }));
  const d = data;
  const outstanding = d.outstandingNames || [];
  const vo = d.isVirtualOffice;
  const haveAny = d.hasList || (d.needed || []).length || (d.sent || []).length;
  return el(
    "div",
    { "data-testid": "dc-portal" },
    el(PageHeader, { title: "Documents", actions: haveAny ? el(Button, { variant: "outline", loading: zipBusy, onClick: zip, "data-testid": "dc-zip" }, "Download everything") : void 0 }),
    el("p", { className: "dc-who" }, el("b", null, d.companyName || d.customerName), d.memberships.length ? " · " + membershipText(d.memberships) : ""),
    !haveAny
      ? el(EmptyState, { title: "Nothing is needed from you", description: "When you take a cabin, a desk, a monthly pass or a virtual office, the documents we need appear here, and so does everything we send you." })
      : el(
          "div",
          { className: "dc-wrap" },
          el(
            "div",
            { style: { minWidth: 0 } },
            vo && d.holdActive
              ? el(
                  "div",
                  { className: "dc-card dc-card--blue", "data-testid": "dc-vo-card" },
                  el("h3", null, "Why a virtual office needs more paperwork"),
                  el("p", null, "This address becomes your registered place of business. The GST office can and does visit it, and your paperwork is what lets us say truthfully that you are entitled to be here."),
                  el("p", null, el("b", null, `Until all ${d.totalCount} are accepted we cannot issue the three documents you came for`), " — the no-objection certificate, the rent agreement and the electricity bill. They are released automatically, the moment the last item is accepted.")
                )
              : null,
            !d.complete && outstanding.length
              ? el(
                  "div",
                  { className: "dc-card dc-card--amber", "data-testid": "dc-progress" },
                  el(
                    "div",
                    { className: "dc-progress" },
                    el(
                      "div",
                      { className: "dc-progress__text" },
                      el("h3", null, `${words(outstanding.length)} still to send us`),
                      el("p", null, sentence(outstanding) + ". ", vo && d.holdActive ? "Nothing else is held up, and nobody will chase you more than once a week." : "Everything else is done — nothing is blocked in the meantime, and nobody will chase you more than once a week.")
                    ),
                    el("div", { className: "dc-progress__meter" }, el("div", { className: "dc-progress__num" }, d.doneCount, el("small", null, `of ${d.totalCount} done`)), el("div", { className: "dc-bar" }, el("i", { style: { width: `${d.totalCount ? Math.round((100 * d.doneCount) / d.totalCount) : 0}%` } })))
                  )
                )
              : null,
            (d.needed || []).length
              ? el(
                  F,
                  null,
                  el("h2", { className: "dc-h2" }, "What we need from you"),
                  el("p", { className: "dc-h2sub" }, `The list is set by what you have taken${d.memberships.length ? " — " + d.memberships.map((m) => m.typeLabel.toLowerCase()).join(" and ") : ""}. It does not change unless your membership does.`),
                  d.needed.map((l) => el(NeededLine, { key: l.key, line: l, busy, onUpload: upload, onDeclare: setDeclare, toast }))
                )
              : null,
            el("h2", { className: "dc-h2" }, "What we have sent you"),
            el("p", { className: "dc-h2sub" }, "Everything Regalis has issued you. Open or download any of it, any time."),
            (d.sent || []).length ? d.sent.map((s) => el(SentLine, { key: s.key, d: s, toast })) : el("p", { className: "dc-muted" }, "Nothing yet.")
          ),
          el(
            "aside",
            { className: "dc-rail" },
            el("div", { className: "dc-card" }, el("h4", null, "Uploading"), el("p", null, "PDF, Word, Excel, JPG, PNG or an iPhone photograph (HEIC), up to 25 MB. A photograph taken on a phone is perfectly acceptable."), el("p", null, "Nothing is held up while we check.")),
            el("div", { className: "dc-card" }, el("h4", null, "Who can open what you send"), el("p", null, "Only the staff who need to check it. Identity papers — Aadhaar, PAN, passports and photographs — can be opened only by a manager; the front desk sees that they were accepted but cannot open them.")),
            vo
              ? el(
                  F,
                  null,
                  el("div", { className: "dc-card" }, el("h4", null, "If a GST officer visits"), el("p", null, "Tell us before you file, so the front desk is expecting a visit. An officer is shown your agreement and the documents on this page.")),
                  el("div", { className: "dc-card" }, el("h4", null, "In eleven months"), el("p", null, "Your agreement comes up for renewal. Anything that has expired by then — an address proof, for instance — will be asked for again here."))
                )
              : null,
            el("div", { className: "dc-card" }, el("h4", null, "Reminders"), el("p", null, "One email a week, on Monday, while anything is outstanding. Never more."), el(Checkbox, { label: "Send me the weekly reminder", checked: !d.remindersOff, disabled: remBusy, onChange: (e) => reminders(!e.target.checked), "data-testid": "dc-reminders" }))
          )
        ),
    declare
      ? el(DeclareModal, {
          line: declare,
          onClose: () => setDeclare(null),
          onSaved: () => {
            setDeclare(null);
            changed();
            reload();
          }
        })
      : null
  );
}

function VersionsList({ versions, linkFor, toast, emptyText }) {
  if (!versions || !versions.length) return el("p", { className: "dc-muted" }, emptyText || "No files yet.");
  return el(
    "div",
    { className: "dc-scroll" },
    el(
      "table",
      { className: "dc-table" },
      el("thead", null, el("tr", null, el("th", null, "File"), el("th", null, "Uploaded"), el("th", null, ""), el("th", null, ""))),
      el(
        "tbody",
        null,
        versions.map((v) =>
          el(
            "tr",
            { key: v.versionId },
            el("td", null, v.fileName, el("span", { className: "dc-sub" }, `${v.contentType.split("/").pop()}${pages(v.pageCount)}${size(v.sizeBytes)}${v.scanLabel ? " · " + v.scanLabel : ""}`)),
            el("td", null, fmtDT(v.uploadedUtc), el("span", { className: "dc-sub" }, v.uploadedByStaff ? `by Regalis${v.uploadedByName ? " (" + v.uploadedByName + ")" : ""}` : v.uploadedByName || "")),
            el("td", null, v.destroyed ? el(Badge, { tone: "neutral" }, "Destroyed") : v.isAccepted ? el(Badge, { tone: "success" }, "Accepted") : v.isCurrent ? el(Badge, { tone: "warning" }, "Current") : el(Badge, { tone: "neutral" }, "Earlier")),
            el("td", null, v.destroyed || !linkFor ? null : el("div", { className: "dc-links" }, el("button", { className: "dc-link", onClick: () => openFile(linkFor(v.versionId), "view", toast) }, "Open"), "·", el("button", { className: "dc-link", onClick: () => openFile(linkFor(v.versionId), "download", toast) }, "Download")))
          )
        )
      )
    )
  );
}

export function PortalDocumentPage() {
  return el(GoTo, { to: "/" });
}
function PortalDocumentPageOff() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const { key } = useParams();
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get(`/portal/documents/lines/${encodeURIComponent(key)}`)), [key]);
  const [busy, setBusy] = React.useState(false);
  const back = el(Button, { variant: "ghost", onClick: () => navigate("/documents") }, "Back to documents");
  if (loading && !data) return el(Spinner, { center: true });
  if (error && !data) return el(F, null, el(PageHeader, { title: "Document", actions: back }), el(LoadError, { error }));
  const l = data.line;
  const s = data.sent;
  const docId = l ? l.documentId : s && s.documentId;
  const canUpload = l && l.counted && !l.isDeclaration && l.state !== 5;
  const upload = async (file) => {
    setBusy(true);
    try {
      await postFile(`/portal/documents/lines/${key}/upload`, file);
      toast.success("Uploaded. We will check it and let you know.");
      changed();
      await reload();
    } catch (e) {
      toast.error(errMsg(e, "That file could not be uploaded."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    "div",
    { "data-testid": "dc-portal-doc" },
    el("p", null, back),
    el(PageHeader, { title: l ? l.name : s ? s.name : "Document", actions: canUpload ? el(FileButton, { label: l.state === 1 ? "Upload" : "Upload a new file", busy, onFile: upload, testId: "dc-upload" }) : void 0 }),
    el(
      "div",
      { className: "dc-card" },
      el("div", { className: "dc-actions" }, l ? el(StateBadge, { state: l.state, label: l.stateLabel }) : s ? el(StateBadge, { state: s.state, label: s.stateLabel }) : null),
      l && l.helpText ? el("p", { style: { marginTop: 10 } }, l.helpText) : null,
      l && l.state === 4 ? el("p", { className: "dc-red", style: { marginTop: 10 } }, el("b", null, `Sent back on ${fmtDM(l.checkedUtc)}. `), l.rejectionReason) : null,
      l && l.state === 5 ? el("p", { style: { marginTop: 10 } }, `Not needed — ${l.notApplicableReason}.`) : null,
      l && l.state === 3 ? el("p", { className: "dc-green", style: { marginTop: 10 } }, `Accepted ${fmtD(l.acceptedUtc)}.`) : null,
      l && l.isDeclaration && l.declarationText ? el("p", { style: { marginTop: 10 } }, `“${l.declarationText}”`) : null,
      s && s.purposeText ? el("p", { style: { marginTop: 10 } }, s.purposeText) : null,
      s && s.customerNote ? el("p", null, `“${s.customerNote}”`) : null,
      s && s.state === 6 ? el("p", { style: { marginTop: 10 } }, "Held back until every item on your list is accepted, then released automatically.") : null
    ),
    el("h2", { className: "dc-h2" }, "Files"),
    el("p", { className: "dc-h2sub" }, "Every file is kept. A replaced file stays here, so you can always see what you sent."),
    el(VersionsList, { versions: data.versions, toast, linkFor: docId && (!s || s.state === 7) ? (vid) => portalLink(docId, vid) : null })
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: the tabs                                                                            */
/* ---------------------------------------------------------------------------------------- */

function DocTabs({ on }) {
  const navigate = useNavigate();
  const own = usePermission("DOC.OWN");
  const settings = usePermission("DOC.SETTINGS");
  // 25 Dec 2026: the Customer documents tab is removed (user request); Documents opens on Our own documents.
  const tabs = [];
  if (own) tabs.push(["own", "Our own documents", "/admin/documents/own"]);
  if (settings) tabs.push(["lists", "Required lists", "/admin/documents/lists"], ["settings", "Settings", "/admin/documents/settings"]);
  return el(
    "div",
    { className: "dc-tabs", role: "tablist" },
    tabs.map(([k, label, to]) => el("button", { key: k, type: "button", role: "tab", "aria-selected": on === k, className: "dc-tab" + (on === k ? " is-on" : ""), onClick: () => navigate(to), "data-testid": "dc-tab-" + k }, label))
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Screen 3, the customer list                                                         */
/* ---------------------------------------------------------------------------------------- */

/* 25 Dec 2026: Customer documents is switched off (user request). /admin/documents and the old customer
   screens go to Our own documents, or to Required lists for someone without DOC.OWN; the customer's own
   Documents pages go to their dashboard. The old screens are kept below as ...Off, unused. */
function GoTo({ to }) {
  const navigate = useNavigate();
  React.useEffect(() => navigate(to, { replace: true }), [to]);
  return null;
}
function DocHome() {
  const own = usePermission("DOC.OWN");
  return el(GoTo, { to: own ? "/admin/documents/own" : "/admin/documents/lists" });
}
export function AdminDocumentsPage() {
  return el(DocHome);
}
function AdminDocumentsPageOff() {
  useCss();
  const navigate = useNavigate();
  const canSend = usePermission("DOC.SEND");
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get("/admin/documents/customers")), []);
  const [q, setQ] = React.useState("");
  const rows = React.useMemo(() => {
    const t = q.trim().toLowerCase();
    return (data ? data.rows : []).filter((r) => !t || [r.name, r.accountHolder, r.mobile].some((x) => (x || "").toLowerCase().includes(t)));
  }, [data, q]);
  const f = data && data.figures;
  return el(
    "div",
    { "data-testid": "dc-admin" },
    el(PageHeader, { title: "Documents", actions: canSend ? el(Button, { variant: "primary", onClick: () => navigate("/admin/documents/send"), "data-testid": "dc-send-btn" }, "Send a document") : void 0 }),
    el(DocTabs, { on: "customers" }),
    loading && !data
      ? el(Spinner, { center: true })
      : error && !data
        ? el(LoadError, { error, reload })
        : el(
            F,
            null,
            el(
              "div",
              { className: "dc-figs" },
              el(Fig, { label: "Waiting on us", value: f.waitingOnUs, sub: f.waitingOnUsOld ? `${f.waitingOnUsOld} older than three days` : "uploads nobody has checked yet", tone: f.waitingOnUs ? "amber" : null, testId: "dc-fig-us" }),
              el(Fig, { label: "Waiting on the customer", value: f.waitingOnCustomer, sub: "items not yet sent; chased weekly", testId: "dc-fig-them" }),
              el(Fig, { label: "Complete", value: f.complete, sub: `of ${f.customers} customers`, tone: "green", testId: "dc-fig-complete" }),
              el(Fig, { label: "Virtual offices on hold", value: f.voOnHold, sub: "NOC not released yet", tone: f.voOnHold ? "red" : null, testId: "dc-fig-hold" })
            ),
            el("div", { style: { maxWidth: 360, marginBottom: 12 } }, el(Input, { label: "Find a customer", value: q, onChange: (e) => setQ(e.target.value), placeholder: "Name, account holder or mobile", "data-testid": "dc-search" })),
            rows.length === 0
              ? el(EmptyState, { title: "No customers here", description: q ? "Nobody matches that search." : "Customers appear here once they hold a cabin, desk, monthly pass or virtual office." })
              : el(
                  "div",
                  { className: "dc-card", style: { padding: 0 } },
                  el(
                    "div",
                    { className: "dc-scroll" },
                    el(
                      "table",
                      { className: "dc-table" },
                      el("thead", null, el("tr", null, el("th", null, "Customer"), el("th", null, "What they have"), el("th", null, "They have given us"), el("th", null, "We have given them"), el("th", null, "Last activity"), el("th", null, ""))),
                      el(
                        "tbody",
                        null,
                        rows.map((r) =>
                          el(
                            "tr",
                            { key: r.customerId, "data-click": "1", "data-testid": "dc-row", onClick: () => navigate(`/admin/documents/customer/${r.customerId}`) },
                            el("td", null, el("b", null, r.name), el("span", { className: "dc-sub" }, [r.accountHolder, r.mobile].filter(Boolean).join(" · "))),
                            el("td", null, r.memberships.length ? r.memberships.map((m, i) => el("div", { key: i }, m.label, el("span", { className: "dc-sub" }, `since ${fmtD(m.sinceUtc)}`))) : el("span", { className: "dc-muted" }, "No membership now")),
                            el(
                              "td",
                              null,
                              r.givenTotal ? `${r.givenDone} of ${r.givenTotal}` : "—",
                              el("span", { className: "dc-sub" }, [r.toCheck ? `${r.toCheck} to check` : null, r.sentBack ? `${r.sentBack} sent back` : null, r.notSent ? `${r.notSent} not sent` : null].filter(Boolean).join(" · ") || (r.givenTotal && r.givenDone === r.givenTotal ? "complete" : ""))
                            ),
                            el("td", null, r.weTotal ? `${r.weGave} of ${r.weTotal}` : "—", r.holdActive ? el("span", { className: "dc-sub dc-red" }, "NOC held back") : null),
                            el("td", null, r.lastActivityUtc ? fmtD(r.lastActivityUtc) : "—", el("span", { className: "dc-sub" }, r.lastActivityBy || "nothing yet")),
                            el("td", null, el(Button, { size: "sm", variant: r.toCheck ? "primary" : "outline", onClick: (e) => (e.stopPropagation(), navigate(`/admin/documents/customer/${r.customerId}`)) }, r.toCheck ? "Check" : "Open"))
                          )
                        )
                      )
                    )
                  )
                ),
            el(
              "div",
              { className: "dc-foot" },
              el("p", null, el("b", null, "The order. "), "Waiting on us first, then waiting on the customer, then complete — oldest activity first in each group. It is not alphabetical, so the top of the screen is always the work."),
              el("p", null, el("b", null, "Reminders. "), "Customers with anything outstanding get one email a week, on Monday, naming the items. The desk does not need to chase."),
              el("p", null, el("b", null, "Nothing is enforced. "), "A missing document blocks nothing, except a virtual office customer's no-objection certificate, rent agreement and electricity bill, which wait until their list is complete.")
            )
          )
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Screen 4, one customer                                                              */
/* ---------------------------------------------------------------------------------------- */

export function AdminDocCustomerPage() {
  return el(DocHome);
}
function AdminDocCustomerPageOff() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams();
  const canCheck = usePermission("DOC.CHECK");
  const canSend = usePermission("DOC.SEND");
  const canRelease = usePermission("DOC.RELEASE");
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get(`/admin/documents/customers/${id}`)), [id]);
  const [chips, setChips] = React.useState([]);
  const [dialog, setDialog] = React.useState(null);
  const [busy, setBusy] = React.useState(null);
  React.useEffect(() => {
    if (canCheck)
      unwrap(http.get("/admin/documents/chips"))
        .then(setChips)
        .catch(() => {});
  }, [canCheck]);

  const act = async (key, fn, fallback) => {
    setBusy(key);
    try {
      const r = await fn();
      if (r && r.message) toast.success(r.message);
      await reload();
      return r;
    } catch (e) {
      toast.error(errMsg(e, fallback || "That did not work."));
      throw e;
    } finally {
      setBusy(null);
    }
  };
  const back = el(Button, { variant: "ghost", onClick: () => navigate("/admin/documents") }, "All customers");
  if (loading && !data) return el(Spinner, { center: true });
  if (error && !data) return el(F, null, el(PageHeader, { title: "Customer documents", actions: back }), el(LoadError, { error, reload }));
  const c = data;
  const waiting = c.lines.filter((l) => l.state === 2 && l.documentId).sort((a, b) => new Date(a.uploadedUtc) - new Date(b.uploadedUtc));
  const heldCount = c.given.filter((g) => g.state === 6).length;
  const open = (docId, mode, vid) => openFile(adminLink(docId, vid), mode, toast);
  const uploadFor = (line, file) => act(line.key, () => postFile(`/admin/documents/customers/${c.customerId}/lines/${line.key}/upload`, file).then(() => ({ message: "Uploaded for the customer. It is waiting to be checked." })), "That file could not be uploaded.");

  return el(
    "div",
    { "data-testid": "dc-customer" },
    el("p", null, back),
    el(
      PageHeader,
      {
        title: c.name,
        actions: el(
          "div",
          { className: "dc-actions" },
          c.whatsAppLink ? el(Button, { variant: "outline", onClick: () => openWhatsApp(c.whatsAppLink), "data-testid": "dc-wa" }, "WhatsApp them") : null,
          canSend ? el(Button, { variant: "primary", onClick: () => navigate(`/admin/documents/send?customer=${c.customerId}`), "data-testid": "dc-send-btn" }, "Send a document") : null
        )
      }
    ),
    el("p", { className: "dc-who" }, [c.accountHolder, c.email, c.mobile].filter(Boolean).join(" · "), c.memberships.length ? el("span", { className: "dc-sub" }, membershipText(c.memberships)) : el("span", { className: "dc-sub" }, "No membership now")),
    el(
      "div",
      { className: "dc-figs" },
      el(Fig, { label: "They have given us", value: c.totalCount ? `${c.doneCount} of ${c.totalCount}` : "—", sub: c.complete ? "complete" : c.remindersOff ? "weekly reminder switched off by the customer" : "weekly reminder on", tone: c.complete ? "green" : null }),
      el(Fig, { label: "Waiting for you to check", value: waiting.length, tone: waiting.length ? "amber" : null }),
      c.isVirtualOffice
        ? el(Fig, { label: "Virtual office hold", value: c.holdActive ? `${heldCount} held` : "Released", sub: c.holdActive ? "released automatically when the list is complete" : c.holdReleasedUtc ? `${c.holdReleasedEarly ? "released early" : "released"} ${fmtD(c.holdReleasedUtc)}` : "", tone: c.holdActive ? "red" : "green", testId: "dc-hold" })
        : null
    ),
    waiting.length
      ? el(
          "div",
          { className: "dc-card dc-card--work", "data-testid": "dc-waiting" },
          el("h3", null, "Waiting for you to check"),
          waiting.map((l) =>
            el(
              "div",
              { key: l.key, className: "dc-line", style: { marginBottom: 8 }, "data-testid": "dc-check-row" },
              el(
                "div",
                { className: "dc-line__main" },
                el("div", { className: "dc-line__name" }, l.name, l.isSensitive ? el(Badge, { tone: "neutral" }, "Restricted") : null),
                el("div", { className: "dc-line__sub" }, l.isDeclaration ? `“${l.declarationText || ""}”` : `${l.fileName || ""}${pages(l.pageCount)}${size(l.sizeBytes)}`, ` · uploaded ${fmtDT(l.uploadedUtc)}`, l.uploadedByStaff ? " by Regalis" : "")
              ),
              el(
                "div",
                { className: "dc-line__acts", style: { flexDirection: "row", flexWrap: "wrap" } },
                !l.isDeclaration ? el(Button, { size: "sm", variant: "outline", disabled: !l.canOpen, onClick: () => open(l.documentId, "view", l.currentVersionId), "data-testid": "dc-check-open" }, "Open") : null,
                canCheck && (l.canOpen || l.isDeclaration) ? el(Button, { size: "sm", variant: "primary", loading: busy === "a" + l.documentId, onClick: () => act("a" + l.documentId, () => unwrap(http.post(`/admin/documents/${l.documentId}/accept`, {}))).catch(() => {}), "data-testid": "dc-accept" }, "Accept") : null,
                canCheck && (l.canOpen || l.isDeclaration) ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "reject", line: l }), "data-testid": "dc-reject" }, "Send back") : null,
                !l.canOpen && !l.isDeclaration ? el("span", { className: "dc-muted" }, "Only a manager can open and check this one.") : null
              )
            )
          )
        )
      : null,
    el(
      "div",
      { className: "dc-card" },
      el("h3", null, "Everything they have given us"),
      c.lines.length === 0
        ? el("p", { className: "dc-muted" }, "No required list: this customer holds no cabin, desk, monthly pass or virtual office now.")
        : el(
            "div",
            { className: "dc-scroll" },
            el(
              "table",
              { className: "dc-table" },
              el("thead", null, el("tr", null, el("th", null, "Required document"), el("th", null, "State"), el("th", null, "When"), el("th", null, ""))),
              el(
                "tbody",
                null,
                c.lines.map((l) =>
                  el(
                    "tr",
                    { key: l.key, "data-testid": "dc-given-row" },
                    el(
                      "td",
                      null,
                      el("b", null, l.name),
                      l.isSensitive ? el("span", { className: "dc-sub" }, "Restricted — manager and owner only") : null,
                      l.addedLater ? el("span", { className: "dc-sub dc-amber" }, "Added to the list after they joined — not asked for unless you ask") : null,
                      l.offList ? el("span", { className: "dc-sub" }, "Not on their list") : null,
                      l.state === 4 && l.rejectionReason ? el("span", { className: "dc-sub dc-red" }, l.rejectionReason) : null,
                      l.state === 5 && l.notApplicableReason ? el("span", { className: "dc-sub" }, l.notApplicableReason) : null,
                      l.isDeclaration && l.declarationText ? el("span", { className: "dc-sub" }, `“${l.declarationText}”`) : null
                    ),
                    el("td", null, el(StateBadge, { state: l.state, label: l.stateLabel })),
                    el(
                      "td",
                      null,
                      l.acceptedUtc ? fmtD(l.acceptedUtc) : l.uploadedUtc ? fmtD(l.uploadedUtc) : l.checkedUtc ? fmtD(l.checkedUtc) : "—",
                      l.acceptedByName ? el("span", { className: "dc-sub" }, `by ${l.acceptedByName}`) : l.state === 4 && l.checkedByName ? el("span", { className: "dc-sub" }, `sent back by ${l.checkedByName}`) : l.uploadedByStaff ? el("span", { className: "dc-sub" }, "uploaded by Regalis") : null
                    ),
                    el(
                      "td",
                      null,
                      el(
                        "div",
                        { className: "dc-links", style: { justifyContent: "flex-start" } },
                        l.documentId && l.canOpen && !l.isDeclaration ? el("button", { className: "dc-link", onClick: () => open(l.documentId, "view", l.state === 3 ? l.acceptedVersionId : l.currentVersionId) }, "Open") : null,
                        l.documentId && l.canOpen && !l.isDeclaration ? el("button", { className: "dc-link", onClick: () => open(l.documentId, "download", l.state === 3 ? l.acceptedVersionId : l.currentVersionId) }, "Download") : null,
                        l.documentId ? el("button", { className: "dc-link", onClick: () => setDialog({ kind: "detail", line: l }) }, "History") : null,
                        canCheck && !l.isDeclaration && (l.state === 1 || l.state === 4) && !l.addedLater ? el(FileButton, { label: "Upload for them", variant: "ghost", busy: busy === l.key, onFile: (f) => uploadFor(l, f).catch(() => {}), testId: "dc-upload-for" }) : null,
                        canCheck && l.addedLater ? el("button", { className: "dc-link", onClick: () => act("ask" + l.key, () => unwrap(http.post(`/admin/documents/customers/${c.customerId}/lines/${l.key}/ask`, {}))).catch(() => {}) }, "Ask for it") : null,
                        canCheck && (l.state === 1 || l.state === 4) && !l.addedLater ? el("button", { className: "dc-link", onClick: () => setDialog({ kind: "na", line: l }), "data-testid": "dc-na" }, "Does not apply") : null,
                        canCheck && l.state === 5 ? el("button", { className: "dc-link", onClick: () => act("ag" + l.key, () => unwrap(http.post(`/admin/documents/customers/${c.customerId}/lines/${l.key}/applies-again`, {}))).catch(() => {}) }, "Applies after all") : null
                      )
                    )
                  )
                )
              )
            )
          )
    ),
    el(
      "div",
      { className: "dc-card" },
      el("div", { className: "dc-actions", style: { justifyContent: "space-between" } }, el("h3", null, "Everything we have given them"), canRelease && c.holdActive && heldCount ? el(Button, { size: "sm", variant: "danger-outline", onClick: () => setDialog({ kind: "release" }), "data-testid": "dc-release" }, "Release early") : null),
      c.given.length === 0
        ? el("p", { className: "dc-muted" }, "Nothing sent yet.")
        : c.given.map((g) =>
            el(SentLine, {
              key: g.key,
              d: g,
              toast,
              admin: true,
              actions: canSend && g.documentId && g.state === 7 ? el("div", { className: "dc-links" }, el("button", { className: "dc-link", onClick: () => act("rs" + g.documentId, () => unwrap(http.post(`/admin/documents/${g.documentId}/resend`, {}))).then((r) => r && r.whatsAppLink && openWhatsApp(r.whatsAppLink)).catch(() => {}) }, "Send again")) : null
            })
          )
    ),
    el(
      "div",
      { className: "dc-card" },
      el("h3", null, "History"),
      c.history.length === 0 ? el("p", { className: "dc-muted" }, "Nothing yet.") : el("ul", { className: "dc-tl" }, c.history.map((h) => el("li", { key: h.eventId }, el("time", null, fmtDT(h.eventUtc)), h.text, h.by ? el("span", { className: "dc-muted" }, ` — ${h.by}`) : null)))
    ),
    dialog && dialog.kind === "reject"
      ? el(ReasonModal, {
          title: `Send back: ${dialog.line.name}`,
          label: "What to tell the customer",
          okLabel: "Send back",
          danger: true,
          chips,
          onClose: () => setDialog(null),
          onOk: async (reason) => {
            const r = await act("r", () => unwrap(http.post(`/admin/documents/${dialog.line.documentId}/reject`, { reason }))).catch(() => null);
            if (r) {
              setDialog(null);
              if (r.whatsAppLink && window.confirm("Also tell them on WhatsApp?")) openWhatsApp(r.whatsAppLink);
            }
          }
        })
      : null,
    dialog && dialog.kind === "na"
      ? el(ReasonModal, {
          title: `Does not apply: ${dialog.line.name}`,
          intro: "The line stays on their list, greyed, with this reason — so they can see it was considered rather than forgotten.",
          label: "Why it does not apply (the customer sees this)",
          okLabel: "Mark does not apply",
          onClose: () => setDialog(null),
          onOk: async (reason) => {
            const r = await act("na", () => unwrap(http.post(`/admin/documents/customers/${c.customerId}/lines/${dialog.line.key}/not-applicable`, { reason }))).catch(() => null);
            if (r) setDialog(null);
          }
        })
      : null,
    dialog && dialog.kind === "release"
      ? el(ReasonModal, {
          title: "Release the held documents early",
          intro: `This releases all ${heldCount} held document${heldCount === 1 ? "" : "s"} now, before the customer's list is complete. It is recorded against your name on this customer's history.`,
          label: "Why (required)",
          okLabel: "Release now",
          danger: true,
          onClose: () => setDialog(null),
          onOk: async (reason) => {
            const r = await act("rel", () => unwrap(http.post(`/admin/documents/customers/${c.customerId}/release`, { reason }))).catch(() => null);
            if (r) setDialog(null);
          }
        })
      : null,
    dialog && dialog.kind === "detail" ? el(LineDetailModal, { customerId: c.customerId, line: dialog.line, onClose: () => setDialog(null) }) : null
  );
}

function LineDetailModal({ customerId, line, onClose }) {
  const toast = useToast();
  const { data, error, loading } = useLoad(() => unwrap(http.get(`/admin/documents/customers/${customerId}/lines/${line.key}`)), [line.key]);
  return el(
    Modal,
    { open: true, title: line.name, onClose, footer: el(Button, { variant: "ghost", onClick: onClose }, "Close") },
    loading ? el(Spinner, { center: true }) : error ? el("p", null, errMsg(error, "Could not load.")) : el(VersionsList, { versions: data.versions, toast, linkFor: line.canOpen ? (vid) => adminLink(line.documentId, vid) : null })
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Screen 5, sending a document                                                        */
/* ---------------------------------------------------------------------------------------- */

export function AdminDocSendPage() {
  return el(DocHome);
}
function AdminDocSendPageOff() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const initial = new URLSearchParams(window.location.search).get("customer") || "";
  const [customerId, setCustomerId] = React.useState(initial);
  const [customers, setCustomers] = React.useState(null);
  const [ctx, setCtx] = React.useState(null);
  const [ctxErr, setCtxErr] = React.useState(null);
  const [f, setF] = React.useState({ kind: 0, itemId: "", title: "", note: "", expectsReturn: false, email: true, whatsapp: false, keepCopy: false, keepCat: "", releaseReason: "" });
  const [source, setSource] = React.useState("file");
  const [file, setFile] = React.useState(null);
  const [draft, setDraft] = React.useState(null);
  const [templateId, setTemplateId] = React.useState("");
  const [ownId, setOwnId] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [over, setOver] = React.useState(false);
  const fileRef = React.useRef(null);
  const set = (k) => (e) => setF({ ...f, [k]: e && e.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e });

  React.useEffect(() => {
    unwrap(http.get("/admin/documents/customers"))
      .then((d) => setCustomers(d.rows))
      .catch(() => setCustomers([]));
  }, []);
  React.useEffect(() => {
    setCtx(null);
    setCtxErr(null);
    setDraft(null);
    if (!customerId) return;
    unwrap(http.get(`/admin/documents/customers/${customerId}/send`))
      .then(setCtx)
      .catch((e) => setCtxErr(errMsg(e, "That customer could not be loaded.")));
  }, [customerId]);

  const kind = Number(f.kind) || 0;
  const lines = ctx ? ctx.issueLines.filter((l) => !kind || l.kind === kind) : [];
  const templates = ctx ? ctx.templates.filter((t) => !kind || t.kind === kind) : [];
  const heldWarning = ctx && ctx.holdActive && HELD_KINDS.has(kind);
  const pickKind = (k) => {
    const sameKindLine = ctx ? ctx.issueLines.find((l) => l.kind === k) : null;
    setF({ ...f, kind: k, itemId: sameKindLine && sameKindLine.requiredItemId ? String(sameKindLine.requiredItemId) : "", expectsReturn: k === 1, title: f.title });
    setDraft(null);
    setTemplateId("");
    setSource(k === 4 && ctx && ctx.ownDocuments.length ? "own" : "file");
  };
  const makeDraft = async () => {
    if (!templateId) return;
    setBusy(true);
    try {
      const d = await unwrap(http.post(`/admin/documents/templates/${templateId}/draft`, { customerId: Number(customerId) }));
      setDraft(d);
      const w = window.open(d.url, "_blank");
      if (!w) toast.info("The draft is ready. Press Look at the draft to open it.");
    } catch (e) {
      toast.error(errMsg(e, "The draft could not be made."));
    } finally {
      setBusy(false);
    }
  };
  const send = async () => {
    if (!kind) return toast.error("Pick what kind of document this is first.");
    if (source === "file" && !file) return toast.error("Choose the file to send.");
    if (source === "template" && !draft) return toast.error("Make the draft from the template and look at it first.");
    if (source === "own" && !ownId) return toast.error("Pick the document from our own documents.");
    setBusy(true);
    try {
      const data = {
        customerId: Number(customerId),
        kind,
        requiredItemId: f.itemId ? Number(f.itemId) : null,
        title: f.title || null,
        note: f.note || null,
        expectsReturn: !!f.expectsReturn,
        tellByEmail: !!f.email,
        tellByWhatsApp: !!f.whatsapp,
        keepCopy: !!f.keepCopy,
        keepCopyCategoryId: f.keepCat ? Number(f.keepCat) : null,
        draftToken: source === "template" && draft ? draft.draftToken : null,
        companyDocumentId: source === "own" && ownId ? Number(ownId) : null,
        releaseReason: heldWarning && f.releaseReason.trim() ? f.releaseReason.trim() : null
      };
      const r = await postFile("/admin/documents/send", source === "file" ? file : null, { data: JSON.stringify(data) });
      toast.success(r.message || "Sent.");
      if (f.whatsapp && r.whatsAppLink) openWhatsApp(r.whatsAppLink);
      navigate(`/admin/documents/customer/${customerId}`);
    } catch (e) {
      toast.error(errMsg(e, "It could not be sent."));
    } finally {
      setBusy(false);
    }
  };

  return el(
    "div",
    { "data-testid": "dc-send" },
    el("p", null, el(Button, { variant: "ghost", onClick: () => navigate(customerId ? `/admin/documents/customer/${customerId}` : "/admin/documents") }, "Back")),
    el(PageHeader, { title: "Send a document" }),
    el(
      "div",
      { className: "dc-card" },
      el("h3", null, "Who it goes to"),
      customers === null
        ? el(Spinner, null)
        : el(Select, {
            label: "Customer",
            value: customerId,
            onChange: (e) => setCustomerId(e.target.value),
            options: [{ value: "", label: "Choose a customer" }].concat(customers.map((r) => ({ value: String(r.customerId), label: `${r.name}${r.accountHolder && r.accountHolder !== r.name ? " — " + r.accountHolder : ""}` }))),
            "data-testid": "dc-send-customer"
          }),
      ctxErr ? el("p", { className: "dc-red" }, ctxErr) : null,
      ctx
        ? el(
            "div",
            { className: "dc-card dc-card--blue", style: { marginTop: 12, marginBottom: 0 } },
            el("p", null, el("b", null, ctx.name), ` · ${ctx.email || "no email address"}${ctx.mobile ? " · " + ctx.mobile : ""}`),
            el("p", null, membershipText(ctx.memberships) || "No membership now", ` · ${ctx.outstanding} item${ctx.outstanding === 1 ? "" : "s"} still to send us`),
            ctx.holdActive ? el("p", null, el("b", null, `${ctx.heldCount} document${ctx.heldCount === 1 ? "" : "s"} currently held back. `), "Sending a no-objection certificate, rent agreement or electricity bill now is an early release and needs a reason.") : null
          )
        : null
    ),
    ctx
      ? el(
          F,
          null,
          el(
            "div",
            { className: "dc-card" },
            el("h3", null, "What you are sending"),
            el(
              "div",
              { className: "dc-chips", "data-testid": "dc-kinds" },
              KINDS.map(([k, label]) => el("button", { key: k, type: "button", className: "dc-chip" + (kind === k ? " is-on" : ""), onClick: () => pickKind(k), "data-testid": "dc-kind-" + k }, label))
            ),
            kind
              ? el(
                  "div",
                  { className: "dc-form" },
                  el(
                    "div",
                    { className: "dc-grid2" },
                    el(Select, {
                      label: "Which line it answers",
                      value: f.itemId,
                      onChange: set("itemId"),
                      options: [{ value: "", label: "None — a one-off document" }].concat(lines.filter((l) => l.requiredItemId).map((l) => ({ value: String(l.requiredItemId), label: l.name + (l.documentId ? " (sent before)" : "") })))
                    }),
                    el(Input, { label: "What the customer sees it called (optional)", value: f.title, maxLength: 200, onChange: set("title"), placeholder: KINDS.find((x) => x[0] === kind)[1] })
                  ),
                  el(
                    "div",
                    { className: "dc-chips" },
                    el("button", { type: "button", className: "dc-chip" + (source === "file" ? " is-on" : ""), onClick: () => setSource("file") }, "Upload a file"),
                    templates.length ? el("button", { type: "button", className: "dc-chip" + (source === "template" ? " is-on" : ""), onClick: () => setSource("template"), "data-testid": "dc-src-template" }, "Start from a template") : null,
                    ctx.ownDocuments.length ? el("button", { type: "button", className: "dc-chip" + (source === "own" ? " is-on" : ""), onClick: () => setSource("own") }, "From our own documents") : null
                  ),
                  source === "file"
                    ? el(
                        "div",
                        {
                          className: "dc-drop" + (over ? " is-over" : ""),
                          onDragOver: (e) => (e.preventDefault(), setOver(true)),
                          onDragLeave: () => setOver(false),
                          onDrop: (e) => {
                            e.preventDefault();
                            setOver(false);
                            const x = e.dataTransfer.files && e.dataTransfer.files[0];
                            if (x) setFile(x);
                          }
                        },
                        el("input", { ref: fileRef, type: "file", accept: ACCEPT, style: { display: "none" }, "data-testid": "dc-send-file", onChange: (e) => e.target.files[0] && setFile(e.target.files[0]) }),
                        file ? el("p", null, el("b", null, file.name), size(file.size)) : el("p", null, "Drag the file here, or"),
                        el(Button, { variant: "outline", size: "sm", onClick: () => fileRef.current.click() }, file ? "Choose another" : "Choose a file"),
                        el("p", { className: "dc-muted" }, "PDF, Word, JPG, PNG, up to 25 MB.")
                      )
                    : null,
                  source === "template"
                    ? el(
                        "div",
                        null,
                        el(Select, { label: "Template", value: templateId, onChange: (e) => (setTemplateId(e.target.value), setDraft(null)), options: [{ value: "", label: "Choose a template" }].concat(templates.map((t) => ({ value: String(t.templateId), label: t.name }))), "data-testid": "dc-template" }),
                        el(
                          "div",
                          { className: "dc-actions", style: { marginTop: 8 } },
                          el(Button, { variant: "outline", size: "sm", disabled: !templateId, loading: busy && !draft, onClick: makeDraft, "data-testid": "dc-make-draft" }, draft ? "Make it again" : "Make the PDF"),
                          draft ? el(Button, { variant: "ghost", size: "sm", onClick: () => window.open(draft.url, "_blank") }, "Look at the draft") : null
                        ),
                        el("p", { className: "dc-muted" }, draft ? `Ready: ${draft.fileName}. Check it before you send — a letter with the wrong company name on it is worse than no letter.` : "The name, address and date are filled in. You look at the PDF before it goes; templates are never sent automatically.")
                      )
                    : null,
                  source === "own"
                    ? el(Select, {
                        label: "Which of our documents",
                        value: ownId,
                        onChange: (e) => setOwnId(e.target.value),
                        options: [{ value: "", label: "Choose" }].concat(ctx.ownDocuments.map((o) => ({ value: String(o.companyDocumentId), label: `${o.name}${o.expiresOn ? " (expires " + fmtDay(o.expiresOn) + ")" : ""}` }))),
                        "data-testid": "dc-own-pick"
                      })
                    : null,
                  source === "own" ? el("p", { className: "dc-muted" }, "One shared file: the customer always sees the current version, so a renewed bill reaches everybody without sending it again.") : null
                )
              : el("p", { className: "dc-muted" }, "Pick the kind first. It decides what the customer sees it called and whether anything is expected back.")
          ),
          kind
            ? el(
                "div",
                { className: "dc-card" },
                el("h3", null, "What happens after"),
                el(
                  "div",
                  { className: "dc-chips" },
                  el("button", { type: "button", className: "dc-chip" + (f.expectsReturn ? " is-on" : ""), onClick: () => setF({ ...f, expectsReturn: true }), "data-testid": "dc-expects" }, "We expect it signed and returned"),
                  el("button", { type: "button", className: "dc-chip" + (!f.expectsReturn ? " is-on" : ""), onClick: () => setF({ ...f, expectsReturn: false }) }, "Theirs to keep")
                ),
                el("p", { className: "dc-muted" }, f.expectsReturn ? "A matching line is added to what they need to give us, and the weekly reminder picks it up." : "Nothing comes back and nothing is added to their list."),
                el(Textarea, { label: "A line for the customer (optional)", value: f.note, maxLength: 500, onChange: set("note"), testId: "dc-note" }),
                el(Checkbox, { label: "Tell them by email", checked: f.email, onChange: set("email"), "data-testid": "dc-email" }),
                el(Checkbox, { label: "Tell them on WhatsApp as well (opens WhatsApp with the message)", checked: f.whatsapp, onChange: set("whatsapp") }),
                el(Checkbox, { label: "Also keep a copy in our own documents", checked: f.keepCopy, onChange: set("keepCopy") }),
                f.keepCopy
                  ? el(Select, { label: "Category", value: f.keepCat, onChange: set("keepCat"), options: [{ value: "", label: "Choose a category" }].concat(ctx.categories.map((cc) => ({ value: String(cc.categoryId), label: cc.name }))) })
                  : null,
                heldWarning
                  ? el(
                      "div",
                      { className: "dc-card dc-card--red", style: { marginTop: 12, marginBottom: 0 } },
                      el("p", null, el("b", null, "This customer's list is not complete. "), ctx.canRelease ? "Sending this now releases every held document early. Give the reason, or leave it empty to keep it held — it will go out automatically when the list is complete." : "It will be held, and goes out automatically when the list is complete. Only a manager can release it early."),
                      ctx.canRelease ? el(Input, { label: "Reason for releasing early (optional)", value: f.releaseReason, maxLength: 300, onChange: set("releaseReason"), "data-testid": "dc-release-reason" }) : null
                    )
                  : null,
                el("div", { className: "dc-actions", style: { marginTop: 12 } }, el(Button, { variant: "primary", loading: busy, onClick: send, "data-testid": "dc-send-go" }, heldWarning && !f.releaseReason.trim() ? "Save, held back" : "Send")),
                el("p", { className: "dc-muted" }, "The email carries a link into their own account, never the file. A link can be withdrawn and records when it was opened.")
              )
            : null
        )
      : null
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Screen 6, our own documents                                                         */
/* ---------------------------------------------------------------------------------------- */

const OWN_TONE = { Expired: "danger", Expiring: "warning", "In date": "success", "Never expires": "neutral", "Not held": "neutral", Archived: "neutral" };
const daysText = (r) => (r.daysLeft == null ? "" : r.daysLeft < 0 ? `expired ${-r.daysLeft} day${r.daysLeft === -1 ? "" : "s"} ago` : `${r.daysLeft} day${r.daysLeft === 1 ? "" : "s"} left`);
const VIS = [
  [1, "Managers and owner"],
  [2, "Managers, owner and accounts"],
  [3, "The owner alone"]
];

function OwnForm({ initial, categories, teams, isOwner, withFile, onClose, onSaved, title }) {
  const toast = useToast();
  const [f, setF] = React.useState(
    initial || { categoryId: categories[0] ? String(categories[0].categoryId) : "", name: "", issuer: "", responsibleTeam: "", visibility: "", reminderOffsets: "", neverExpires: "", renewalCycleMonths: "", docNumber: "", issuedOn: "", expiresOn: "", note: "" }
  );
  const [file, setFile] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const body = () => ({
    categoryId: Number(f.categoryId) || 0,
    name: f.name,
    issuer: f.issuer || null,
    responsibleTeam: f.responsibleTeam || null,
    visibility: f.visibility ? Number(f.visibility) : null,
    reminderOffsets: f.reminderOffsets || null,
    neverExpires: f.neverExpires === "" ? null : f.neverExpires === "true",
    renewalCycleMonths: f.renewalCycleMonths ? Number(f.renewalCycleMonths) : null,
    docNumber: f.docNumber || null,
    issuedOn: f.issuedOn || null,
    expiresOn: f.expiresOn || null,
    note: f.note || null
  });
  const save = async () => {
    setBusy(true);
    try {
      const r = initial && initial.id ? await unwrap(http.put(`/admin/documents/own/${initial.id}`, body())) : await postFile("/admin/documents/own", file, { data: JSON.stringify(body()) });
      toast.success("Saved.");
      onSaved(r);
    } catch (e) {
      toast.error(errMsg(e, "That could not be saved."));
    } finally {
      setBusy(false);
    }
  };
  return el(
    Modal,
    { open: true, title, onClose, footer: el(F, null, el(Button, { variant: "ghost", onClick: onClose }, "Cancel"), el(Button, { variant: "primary", loading: busy, onClick: save, "data-testid": "dc-own-save" }, "Save")) },
    el(
      "div",
      { className: "dc-form" },
      el(Select, { label: "Category", value: f.categoryId, onChange: set("categoryId"), options: categories.map((c) => ({ value: String(c.categoryId), label: c.name })) }),
      el(Input, { label: "Name", value: f.name, maxLength: 160, onChange: set("name"), placeholder: "Fire safety NOC", "data-testid": "dc-own-name" }),
      el("div", { className: "dc-grid2" }, el(Input, { label: "Issued by", value: f.issuer, maxLength: 160, onChange: set("issuer") }), el(Select, { label: "Responsible team", value: f.responsibleTeam, onChange: set("responsibleTeam"), options: [{ value: "", label: "The category's team" }].concat(teams.map((t) => ({ value: t, label: t }))) })),
      withFile || !(initial && initial.id)
        ? el(
            F,
            null,
            el("div", { className: "dc-grid2" }, el(Input, { label: "Number", value: f.docNumber, maxLength: 100, onChange: set("docNumber") }), el(Input, { label: "Issued on", type: "date", value: f.issuedOn, onChange: set("issuedOn") })),
            el("div", { className: "dc-grid2" }, el(Input, { label: "Expires on", type: "date", value: f.expiresOn, onChange: set("expiresOn"), "data-testid": "dc-own-expires" }), el("div", { className: "field" }, el("label", { className: "field__label" }, "File (optional)"), el("input", { type: "file", accept: ACCEPT, onChange: (e) => setFile(e.target.files[0] || null), "data-testid": "dc-own-file" })))
          )
        : null,
      el(
        "div",
        { className: "dc-grid2" },
        el(Select, { label: "Who can see it", value: String(f.visibility || ""), onChange: set("visibility"), options: [{ value: "", label: "As the category" }].concat(VIS.filter(([v]) => v < 3 || isOwner).map(([v, l]) => ({ value: String(v), label: l }))) }),
        el(Select, { label: "Expires?", value: String(f.neverExpires), onChange: set("neverExpires"), options: [{ value: "", label: "As the category" }, { value: "false", label: "Has an expiry date" }, { value: "true", label: "Never expires" }] })
      ),
      el("div", { className: "dc-grid2" }, el(Input, { label: "Reminder days (blank = category)", value: f.reminderOffsets || "", placeholder: "90,60,30,7", onChange: set("reminderOffsets") }), el(Input, { label: "Renewed every (months)", type: "number", value: f.renewalCycleMonths || "", onChange: set("renewalCycleMonths") })),
      !(initial && initial.id) ? el(Textarea, { label: "Note", value: f.note, maxLength: 500, onChange: set("note") }) : null
    )
  );
}

export function AdminOwnDocumentsPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const [archived, setArchived] = React.useState(false);
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get("/admin/documents/own", { params: { archived } })), [archived]);
  const [adding, setAdding] = React.useState(false);
  const [mailBusy, setMailBusy] = React.useState(false);
  const f = data && data.figures;
  const row = (r) =>
    el(
      "tr",
      { key: r.companyDocumentId, "data-click": "1", "data-testid": "dc-own-row", onClick: () => navigate(`/admin/documents/own/${r.companyDocumentId}`) },
      el("td", null, el("b", null, r.name), el("span", { className: "dc-sub" }, [r.categoryName, r.issuer].filter(Boolean).join(" · "))),
      el("td", null, r.docNumber || "—"),
      el("td", null, r.expiresOn ? fmtDay(r.expiresOn) : r.neverExpires ? "Never" : "—", el("span", { className: "dc-sub" }, daysText(r))),
      el("td", null, el(Badge, { tone: OWN_TONE[r.status] || "neutral" }, r.status)),
      el("td", null, r.responsibleTeam || "—", r.remindedCount ? el("span", { className: "dc-sub" }, `${r.remindedCount} reminder${r.remindedCount === 1 ? "" : "s"} sent`) : null)
    );
  const table = (rows) =>
    el(
      "div",
      { className: "dc-scroll" },
      el("table", { className: "dc-table" }, el("thead", null, el("tr", null, el("th", null, "Document"), el("th", null, "Number"), el("th", null, "Expires"), el("th", null, "Status"), el("th", null, "Responsible"))), el("tbody", null, rows.map(row)))
    );
  return el(
    "div",
    { "data-testid": "dc-own" },
    el(
      PageHeader,
      {
        title: "Documents",
        actions: data
          ? el(
              "div",
              { className: "dc-actions" },
              el(
                Button,
                {
                  variant: "outline",
                  loading: mailBusy,
                  onClick: async () => {
                    setMailBusy(true);
                    try {
                      const r = await unwrap(http.post("/admin/documents/own/email-list", {}));
                      toast.success(r.message || "Sent.");
                    } catch (e) {
                      toast.error(errMsg(e, "The list could not be emailed."));
                    } finally {
                      setMailBusy(false);
                    }
                  }
                },
                "Email this list"
              ),
              el(Button, { variant: "primary", onClick: () => setAdding(true), "data-testid": "dc-own-add" }, "Add a document")
            )
          : void 0
      }
    ),
    el(DocTabs, { on: "own" }),
    loading && !data
      ? el(Spinner, { center: true })
      : error && !data
        ? el(LoadError, { error, reload })
        : el(
            F,
            null,
            el(
              "div",
              { className: "dc-figs" },
              el(Fig, { label: "Held and in date", value: f.heldInDate }),
              el(Fig, { label: `Expiring in ${f.expiringDays} days`, value: f.expiring, tone: f.expiring ? "amber" : null }),
              el(Fig, { label: "Expired", value: f.expired, tone: f.expired ? "red" : null }),
              el(Fig, { label: "Never expires", value: f.neverExpires }),
              el(Fig, { label: "On the checklist, not held", value: f.notHeld })
            ),
            data.attention.length ? el("div", { className: "dc-card dc-card--work" }, el("h3", null, "Needs attention"), table(data.attention)) : null,
            el(
              "div",
              { className: "dc-card" },
              el("div", { className: "dc-actions", style: { justifyContent: "space-between" } }, el("h3", null, "The register"), el(Checkbox, { label: "Show archived", checked: archived, onChange: (e) => setArchived(e.target.checked) })),
              data.rows.length ? table(data.rows) : el("p", { className: "dc-muted" }, "Nothing in the register yet. Add the licences, the lease, the insurance and the vendor contracts.")
            ),
            el("div", { className: "dc-foot" }, el("p", null, el("b", null, "Reminders "), "go to the responsible team at 90, 60, 30 and 7 days, then every Monday once late, with the owner added at four weeks. Renewing stops them."), el("p", null, el("b", null, "A document is an obligation; "), "a file is one renewal. Renewing adds a version and keeps the old one."))
          ),
    adding && data
      ? el(OwnForm, {
          title: "Add a document",
          categories: data.categories,
          teams: data.teams,
          isOwner: data.canDelete,
          withFile: true,
          onClose: () => setAdding(false),
          onSaved: (r) => {
            setAdding(false);
            navigate(`/admin/documents/own/${r.doc.companyDocumentId}`);
          }
        })
      : null
  );
}

function RenewModal({ id, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState({ docNumber: "", issuedOn: "", expiresOn: "", note: "" });
  const [file, setFile] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return el(
    Modal,
    {
      open: true,
      title: "Renew",
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: "primary",
            loading: busy,
            disabled: !file,
            "data-testid": "dc-renew-save",
            onClick: async () => {
              setBusy(true);
              try {
                const r = await postFile(`/admin/documents/own/${id}/renew`, file, { data: JSON.stringify({ docNumber: f.docNumber || null, issuedOn: f.issuedOn || null, expiresOn: f.expiresOn || null, note: f.note || null }) });
                toast.success("Renewed. The old file is kept as superseded.");
                onSaved(r);
              } catch (e) {
                toast.error(errMsg(e, "That could not be saved."));
              } finally {
                setBusy(false);
              }
            }
          },
          "Save the new version"
        )
      )
    },
    el(
      "div",
      { className: "dc-form" },
      el("p", { style: { marginTop: 0 } }, "The current file is marked superseded and kept. The reminders follow the new expiry date."),
      el("div", { className: "field" }, el("label", { className: "field__label" }, "New file"), el("input", { type: "file", accept: ACCEPT, onChange: (e) => setFile(e.target.files[0] || null), "data-testid": "dc-renew-file" })),
      el("div", { className: "dc-grid2" }, el(Input, { label: "Number", value: f.docNumber, onChange: set("docNumber") }), el(Input, { label: "Issued on", type: "date", value: f.issuedOn, onChange: set("issuedOn") })),
      el(Input, { label: "Expires on", type: "date", value: f.expiresOn, onChange: set("expiresOn") }),
      el(Textarea, { label: "Note", value: f.note, maxLength: 500, onChange: set("note") })
    )
  );
}

export function AdminOwnDocPage() {
  useCss();
  const toast = useToast();
  const navigate = useNavigate();
  const { id } = useParams();
  const { data, error, loading, reload, setData } = useLoad(() => unwrap(http.get(`/admin/documents/own/${id}`)), [id]);
  const [reg, setReg] = React.useState(null);
  const [dialog, setDialog] = React.useState(null);
  React.useEffect(() => {
    unwrap(http.get("/admin/documents/own"))
      .then(setReg)
      .catch(() => {});
  }, []);
  const back = el(Button, { variant: "ghost", onClick: () => navigate("/admin/documents/own") }, "The register");
  if (loading && !data) return el(Spinner, { center: true });
  if (error && !data) return el(F, null, el(PageHeader, { title: "Our own document", actions: back }), el(LoadError, { error, reload }));
  const d = data.doc;
  const link = (vid) => `/admin/documents/own/${d.companyDocumentId}/link` + (vid ? `?versionId=${vid}` : "");
  const reasonAct = (path, okMsg) => async (reason) => {
    try {
      const r = await unwrap(http.post(path, { reason }));
      toast.success(okMsg);
      setDialog(null);
      if (r) setData(r);
      else navigate("/admin/documents/own");
    } catch (e) {
      toast.error(errMsg(e, "That did not work."));
    }
  };
  return el(
    "div",
    { "data-testid": "dc-own-doc" },
    el("p", null, back),
    el(
      PageHeader,
      {
        title: d.name,
        actions: el(
          "div",
          { className: "dc-actions" },
          !d.archivedUtc ? el(Button, { variant: "primary", onClick: () => setDialog("renew"), "data-testid": "dc-renew" }, "Renew") : null,
          reg ? el(Button, { variant: "outline", onClick: () => setDialog("edit") }, "Edit") : null,
          d.archivedUtc
            ? el(
                Button,
                {
                  variant: "outline",
                  onClick: async () => {
                    try {
                      setData(await unwrap(http.post(`/admin/documents/own/${d.companyDocumentId}/restore`, {})));
                      toast.success("Restored.");
                    } catch (e) {
                      toast.error(errMsg(e, "That did not work."));
                    }
                  }
                },
                "Restore"
              )
            : el(Button, { variant: "outline", onClick: () => setDialog("archive") }, "Archive"),
          data.canDelete ? el(Button, { variant: "danger-outline", onClick: () => setDialog("delete") }, "Delete permanently") : null
        )
      }
    ),
    el(
      "div",
      { className: "dc-figs" },
      el(Fig, { label: "Status", value: d.status, sub: daysText(d), tone: d.status === "Expired" ? "red" : d.status === "Expiring" ? "amber" : d.status === "In date" ? "green" : null }),
      el(Fig, { label: "Expires", value: d.expiresOn ? fmtDay(d.expiresOn) : d.neverExpires ? "Never" : "—", sub: d.docNumber ? `No. ${d.docNumber}` : "" }),
      el(Fig, { label: "Responsible", value: d.responsibleTeam || "—", sub: `reminders: ${data.reminderOffsets || "90,60,30,7"} days${data.weeklyAfter ? ", then every Monday" : ""}` })
    ),
    d.archivedUtc ? el("div", { className: "dc-card dc-card--red" }, el("p", null, `Archived ${fmtD(d.archivedUtc)}${data.archivedByName ? " by " + data.archivedByName : ""}: ${data.archiveReason || ""}`)) : null,
    data.sharedWithCustomers ? el("p", { className: "dc-muted" }, `Shared with ${data.sharedWithCustomers} customer${data.sharedWithCustomers === 1 ? "" : "s"} — they always see the current version.`) : null,
    el(
      "div",
      { className: "dc-card" },
      el("h3", null, "Versions"),
      data.versions.length === 0
        ? el("p", { className: "dc-muted" }, "No file yet. Renew to add one.")
        : el(
            "div",
            { className: "dc-scroll" },
            el(
              "table",
              { className: "dc-table" },
              el("thead", null, el("tr", null, el("th", null, "File"), el("th", null, "Number"), el("th", null, "Valid"), el("th", null, "Uploaded"), el("th", null, ""))),
              el(
                "tbody",
                null,
                data.versions.map((v) =>
                  el(
                    "tr",
                    { key: v.companyVersionId },
                    el("td", null, v.fileName, el("span", { className: "dc-sub" }, `${pages(v.pageCount).slice(3)}${size(v.sizeBytes)}`), v.isSuperseded ? el(Badge, { tone: "neutral" }, "Superseded") : el(Badge, { tone: "success" }, "Current")),
                    el("td", null, v.docNumber || "—"),
                    el("td", null, `${v.issuedOn ? fmtDay(v.issuedOn) : "—"} to ${v.expiresOn ? fmtDay(v.expiresOn) : "—"}`),
                    el("td", null, fmtD(v.uploadedUtc), el("span", { className: "dc-sub" }, v.uploadedByName || "")),
                    el("td", null, el("div", { className: "dc-links" }, el("button", { className: "dc-link", onClick: () => openFile(link(v.companyVersionId), "view", toast) }, "Open"), "·", el("button", { className: "dc-link", onClick: () => openFile(link(v.companyVersionId), "download", toast) }, "Download")))
                  )
                )
              )
            )
          )
    ),
    el(
      "div",
      { className: "dc-grid2" },
      el("div", { className: "dc-card" }, el("h3", null, "Reminders sent"), data.reminders.length ? el("ul", { className: "dc-tl" }, data.reminders.map((r, i) => el("li", { key: i }, el("time", null, fmtDT(r.sentUtc)), r.offsetDays ? `${r.offsetDays}-day reminder` : "Weekly, overdue", r.recipients ? el("span", { className: "dc-sub" }, r.recipients) : null, r.note ? el("span", { className: "dc-sub" }, r.note) : null))) : el("p", { className: "dc-muted" }, "None yet.")),
      el("div", { className: "dc-card" }, el("h3", null, "History"), data.history.length ? el("ul", { className: "dc-tl" }, data.history.map((h) => el("li", { key: h.eventId }, el("time", null, fmtDT(h.eventUtc)), h.text, h.by ? el("span", { className: "dc-muted" }, ` — ${h.by}`) : null))) : el("p", { className: "dc-muted" }, "Nothing yet."))
    ),
    dialog === "renew" ? el(RenewModal, { id: d.companyDocumentId, onClose: () => setDialog(null), onSaved: (r) => (setDialog(null), setData(r)) }) : null,
    dialog === "edit" && reg
      ? el(OwnForm, {
          title: "Edit",
          categories: reg.categories,
          teams: reg.teams,
          isOwner: reg.canDelete,
          initial: { id: d.companyDocumentId, categoryId: String(d.categoryId), name: d.name, issuer: d.issuer || "", responsibleTeam: d.responsibleTeam || "", visibility: "", reminderOffsets: "", neverExpires: "", renewalCycleMonths: "" },
          onClose: () => setDialog(null),
          onSaved: (r) => (setDialog(null), setData(r))
        })
      : null,
    dialog === "archive" ? el(ReasonModal, { title: "Archive", intro: "It leaves every count and every reminder. The files are kept.", label: "Why (required)", okLabel: "Archive", onClose: () => setDialog(null), onOk: reasonAct(`/admin/documents/own/${d.companyDocumentId}/archive`, "Archived.") }) : null,
    dialog === "delete"
      ? el(ReasonModal, {
          title: "Delete permanently",
          intro: "The document and every version are removed for good. Use Archive unless it was filed by mistake.",
          label: "Why (required)",
          okLabel: "Delete permanently",
          danger: true,
          onClose: () => setDialog(null),
          onOk: async (reason) => {
            try {
              await unwrap(http.post(`/admin/documents/own/${d.companyDocumentId}/delete`, { reason }));
              toast.success("Deleted permanently.");
              navigate("/admin/documents/own");
            } catch (e) {
              toast.error(errMsg(e, "That did not work."));
            }
          }
        })
      : null
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Required lists                                                                      */
/* ---------------------------------------------------------------------------------------- */

function ListItemModal({ item, type, side, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState(
    item
      ? { ...item, helpText: item.helpText || "", appliesWhen: item.appliesWhen || "", purposeText: item.purposeText || "", kind: item.kind ? String(item.kind) : "" }
      : { membershipType: type, side, name: "", helpText: "", appliesWhen: "", isSensitive: false, issuedByUs: false, isDeclaration: false, kind: "", purposeText: "", isHeld: false, sortOrder: 100, isActive: true }
  );
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const save = async () => {
    setBusy(true);
    const body = { ...f, kind: f.kind ? Number(f.kind) : null, sortOrder: Number(f.sortOrder) || 0, membershipType: Number(f.membershipType), side: Number(f.side) };
    try {
      const r = item ? await unwrap(http.put(`/admin/documents/lists/${item.requiredItemId}`, body)) : await unwrap(http.post("/admin/documents/lists", body));
      toast.success(item ? "Line saved." : "Line added. Customers who already joined are not asked for it unless you ask.");
      onSaved(r);
    } catch (e) {
      toast.error(errMsg(e, "That could not be saved."));
    } finally {
      setBusy(false);
    }
  };
  const giving = Number(f.side) === 2;
  return el(
    Modal,
    { open: true, title: item ? "Edit line" : "Add a line", onClose, footer: el(F, null, el(Button, { variant: "ghost", onClick: onClose }, "Cancel"), el(Button, { variant: "primary", loading: busy, onClick: save, "data-testid": "dc-list-save" }, "Save")) },
    el(
      "div",
      { className: "dc-form" },
      el(Input, { label: "Name", value: f.name, maxLength: 200, onChange: set("name"), "data-testid": "dc-list-name" }),
      el(Textarea, { label: giving ? "Note" : "What it usually looks like (shown to the customer)", value: f.helpText, maxLength: 500, onChange: set("helpText") }),
      !giving ? el(Input, { label: "Only when (optional)", value: f.appliesWhen, maxLength: 200, onChange: set("appliesWhen"), placeholder: "Partnerships only" }) : null,
      giving
        ? el(
            F,
            null,
            el(Select, { label: "Kind", value: f.kind, onChange: set("kind"), options: [{ value: "", label: "—" }].concat(KINDS.map(([k, l]) => ({ value: String(k), label: l }))) }),
            el(Input, { label: "What it is for (shown to the customer)", value: f.purposeText, maxLength: 200, onChange: set("purposeText") }),
            Number(f.membershipType) === 4 ? el(Checkbox, { label: "Held back until the list is complete (NOC, rent agreement, utility bill only)", checked: f.isHeld, onChange: set("isHeld") }) : null
          )
        : el(
            F,
            null,
            el(Checkbox, { label: "Restricted — an identity paper (manager and owner only)", checked: f.isSensitive, onChange: set("isSensitive") }),
            el(Checkbox, { label: "Something we send them to sign and return", checked: f.issuedByUs, onChange: set("issuedByUs") }),
            el(Checkbox, { label: "A written declaration, not a file", checked: f.isDeclaration, onChange: set("isDeclaration") })
          ),
      el("div", { className: "dc-grid2" }, el(Input, { label: "Order", type: "number", value: f.sortOrder, onChange: set("sortOrder") }), el(Checkbox, { label: "On the list", checked: f.isActive, onChange: set("isActive") }))
    )
  );
}

export function AdminDocListsPage() {
  useCss();
  const canEdit = usePermission("DOC.SETTINGS");
  const { data, error, loading, reload } = useLoad(() => unwrap(http.get("/admin/documents/lists")), []);
  const [type, setType] = React.useState(1);
  const [dialog, setDialog] = React.useState(null);
  const items = (data || []).filter((i) => i.membershipType === type);
  const section = (side, title, sub) => {
    const rows = items.filter((i) => i.side === side);
    return el(
      "div",
      { className: "dc-card" },
      el("div", { className: "dc-actions", style: { justifyContent: "space-between" } }, el("h3", null, title), canEdit ? el(Button, { size: "sm", variant: "outline", onClick: () => setDialog({ side }), "data-testid": "dc-list-add-" + side }, "Add a line") : null),
      el("p", { className: "dc-muted" }, sub),
      rows.length === 0
        ? el("p", { className: "dc-muted" }, "Nothing on this list.")
        : el(
            "div",
            { className: "dc-scroll" },
            el(
              "table",
              { className: "dc-table" },
              el("tbody", null,
                rows.map((i) =>
                  el(
                    "tr",
                    { key: i.requiredItemId, "data-testid": "dc-list-row", style: i.isActive ? null : { opacity: 0.55 } },
                    el("td", null, el("b", null, i.name), i.helpText ? el("span", { className: "dc-sub" }, i.helpText) : null, i.purposeText ? el("span", { className: "dc-sub" }, i.purposeText) : null),
                    el(
                      "td",
                      null,
                      el(
                        "div",
                        { className: "dc-actions" },
                        i.isSensitive ? el(Badge, { tone: "danger" }, "Restricted") : null,
                        i.issuedByUs ? el(Badge, { tone: "info" }, "We send it") : null,
                        i.isDeclaration ? el(Badge, { tone: "neutral" }, "Declaration") : null,
                        i.appliesWhen ? el(Badge, { tone: "neutral" }, i.appliesWhen) : null,
                        i.isHeld ? el(Badge, { tone: "warning" }, "Held back") : null,
                        !i.isActive ? el(Badge, { tone: "neutral" }, "Off the list") : null
                      )
                    ),
                    el("td", null, canEdit ? el("button", { className: "dc-link", onClick: () => setDialog({ item: i, side }) }, "Edit") : null)
                  )
                )
              )
            )
          )
    );
  };
  return el(
    "div",
    { "data-testid": "dc-lists" },
    el(PageHeader, { title: "Documents" }),
    el(DocTabs, { on: "lists" }),
    loading && !data
      ? el(Spinner, { center: true })
      : error && !data
        ? el(LoadError, { error, reload })
        : el(
            F,
            null,
            el("div", { className: "dc-chips" }, TYPES.map(([t, l]) => el("button", { key: t, type: "button", className: "dc-chip" + (type === t ? " is-on" : ""), onClick: () => setType(t), "data-testid": "dc-type-" + t }, `${l} (${(data || []).filter((i) => i.membershipType === t && i.side === 1 && i.isActive).length})`))),
            section(1, "What they must give us", "Chosen by membership type, never per customer. A customer holding two memberships is asked for the union, anything on both asked once. A line added here is not asked of customers who already joined."),
            section(2, "What Regalis gives them", "What the customer receives from us for this membership.")
          ),
    dialog
      ? el(ListItemModal, {
          item: dialog.item,
          type,
          side: dialog.side,
          onClose: () => setDialog(null),
          onSaved: () => {
            setDialog(null);
            reload();
          }
        })
      : null
  );
}

/* ---------------------------------------------------------------------------------------- */
/* admin: Settings                                                                            */
/* ---------------------------------------------------------------------------------------- */

const SETTING_LABELS = [
  ["retention.years", "Years a former customer's identity documents are kept", "A placeholder: settle it with your advisor."],
  ["link.minutes", "Minutes a file link lasts", ""],
  ["file.maxMb", "Largest file, in MB", ""],
  ["scan.mode", "Virus scan on upload", "auto = Windows Defender when present; off = not scanned"],
  ["remind.customer.on", "Weekly customer reminder (Monday)", ""],
  ["remind.customer.hourIst", "…from this hour (IST)", ""],
  ["msg.sent.on", "Tell the customer when we send a document", ""],
  ["msg.sentBack.on", "Tell the customer when a document is sent back", ""],
  ["msg.complete.on", "Tell the customer when their list is complete", ""],
  ["msg.released.on", "Tell the customer when the NOC is released", ""],
  ["remind.admin.on", "Daily 'uploads waiting to be checked' for the admin team", ""],
  ["remind.admin.hourIst", "…from this hour (IST)", ""],
  ["remind.admin.workingDays", "Working days", "Mon,Tue,Wed,Thu,Fri,Sat"],
  ["remind.company.on", "Our own documents: expiry reminders", ""],
  ["remind.company.hourIst", "…from this hour (IST)", ""],
  ["company.ownerAfterDays", "Add the owner once this many days overdue", ""],
  ["company.expiringDays", "'Expiring' means within this many days", ""],
  ["digest.on", "Monday digest of everything expiring", ""],
  ["owner.emails", "Owner's email address(es)", "Comma-separated. Empty = everyone with DOC.SETTINGS"],
  ["membership.cabin", "Pass plan codes that are a cabin", ""],
  ["membership.desk", "Pass plan codes that are a dedicated desk", ""],
  ["membership.pass", "Pass plan codes that are a hot desk / monthly pass", ""],
  ["membership.vo", "Pass plan codes that are a virtual office", ""]
];
const isBool = (k) => /\.on$/.test(k);

export function AdminDocSettingsPage() {
  useCss();
  const toast = useToast();
  const { data, error, loading, reload, setData } = useLoad(() => unwrap(http.get("/admin/documents/settings")), []);
  const [vals, setVals] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const [tpl, setTpl] = React.useState(null);
  const [cat, setCat] = React.useState(null);
  const [newTeam, setNewTeam] = React.useState("");
  React.useEffect(() => {
    if (data) setVals(Object.fromEntries(data.settings.map((s) => [s.key, s.value || ""])));
  }, [data]);
  const save = async (extra) => {
    setBusy(true);
    try {
      const all = { ...vals, ...(extra || {}) };
      const changedList = Object.entries(all)
        .filter(([k, v]) => !data.settings.some((s) => s.key === k && (s.value || "") === v))
        .map(([key, value]) => ({ key, value }));
      if (!changedList.length) return toast.info("Nothing changed.");
      setData(await unwrap(http.put("/admin/documents/settings", { settings: changedList })));
      toast.success("Settings saved.");
    } catch (e) {
      toast.error(errMsg(e, "Settings could not be saved."));
    } finally {
      setBusy(false);
    }
  };
  const teamKeys = Object.keys(vals).filter((k) => k.startsWith("team."));
  const chipKeys = Object.keys(vals).filter((k) => k.startsWith("chip.")).sort();
  return el(
    "div",
    { "data-testid": "dc-settings" },
    el(PageHeader, { title: "Documents", actions: data ? el(Button, { variant: "primary", loading: busy, onClick: () => save(), "data-testid": "dc-settings-save" }, "Save settings") : void 0 }),
    el(DocTabs, { on: "settings" }),
    loading && !data
      ? el(Spinner, { center: true })
      : error && !data
        ? el(LoadError, { error, reload })
        : el(
            F,
            null,
            el(
              "div",
              { className: "dc-card" },
              el("h3", null, "Reminders, files and memberships"),
              SETTING_LABELS.map(([k, label, hint]) =>
                el(
                  "div",
                  { key: k, className: "dc-set" },
                  el("div", null, el("b", null, label), hint ? el("span", { className: "dc-sub" }, hint) : null),
                  el("div", { className: "dc-set__ctl" }, isBool(k) ? el(Checkbox, { label: vals[k] === "true" ? "On" : "Off", checked: vals[k] === "true", onChange: (e) => setVals({ ...vals, [k]: e.target.checked ? "true" : "false" }) }) : el(Input, { value: vals[k] || "", onChange: (e) => setVals({ ...vals, [k]: e.target.value }), "data-testid": "dc-set-" + k }))
                )
              )
            ),
            el(
              "div",
              { className: "dc-card" },
              el("h3", null, "Teams"),
              el("p", { className: "dc-muted" }, "Reminders go to a team, never a person. Comma-separated addresses. A team with no address falls back to everyone with DOC.OWN."),
              teamKeys.map((k) => el("div", { key: k, className: "dc-set" }, el("b", null, k.slice(5)), el("div", { className: "dc-set__ctl" }, el(Input, { value: vals[k] || "", onChange: (e) => setVals({ ...vals, [k]: e.target.value }) })))),
              el("div", { className: "dc-actions", style: { marginTop: 8 } }, el(Input, { label: "New team", value: newTeam, onChange: (e) => setNewTeam(e.target.value.replace(/[^A-Za-z0-9 ]/g, "")) }), el(Button, { size: "sm", variant: "outline", disabled: !newTeam.trim(), onClick: () => (setVals({ ...vals, ["team." + newTeam.trim()]: "" }), setNewTeam("")) }, "Add"))
            ),
            el(
              "div",
              { className: "dc-card" },
              el("h3", null, "Send-back chips"),
              el("p", { className: "dc-muted" }, "Label|Sentence. The sentence fills the reason; the person checking can still edit it."),
              chipKeys.map((k) => el("div", { key: k, style: { marginBottom: 8 } }, el(Textarea, { label: k, value: vals[k] || "", maxLength: 600, onChange: (e) => setVals({ ...vals, [k]: e.target.value }) })))
            ),
            el(
              "div",
              { className: "dc-card" },
              el("div", { className: "dc-actions", style: { justifyContent: "space-between" } }, el("h3", null, "Templates"), el(Button, { size: "sm", variant: "outline", onClick: () => setTpl({ kind: 1, name: "", title: "", body: "", isActive: true }) }, "Add a template")),
              el("p", { className: "dc-muted" }, "Placeholders: {{CustomerName}} {{CompanyName}} {{CustomerAddress}} {{Membership}} {{StartDate}} {{Today}} {{CentreName}} {{CentreAddress}}. Starter wording — check it with your advisor before real use."),
              data.templates.map((t) => el("div", { key: t.templateId, className: "dc-set" }, el("div", null, el("b", null, t.name), el("span", { className: "dc-sub" }, `${(KINDS.find((x) => x[0] === t.kind) || [0, ""])[1]}${t.isActive ? "" : " · off"}`)), el("button", { className: "dc-link", onClick: () => setTpl(t) }, "Edit")))
            ),
            el(
              "div",
              { className: "dc-card" },
              el("div", { className: "dc-actions", style: { justifyContent: "space-between" } }, el("h3", null, "Categories of our own documents"), el(Button, { size: "sm", variant: "outline", onClick: () => setCat({ name: "", visibility: 1, reminderOffsets: "90,60,30,7", weeklyAfter: true, neverExpires: false, defaultTeam: "Operations", sortOrder: 100 }) }, "Add a category")),
              el(
                "div",
                { className: "dc-scroll" },
                el(
                  "table",
                  { className: "dc-table" },
                  el("thead", null, el("tr", null, el("th", null, "Category"), el("th", null, "Who sees it"), el("th", null, "Reminders"), el("th", null, "Team"), el("th", null, ""))),
                  el("tbody", null, data.categories.map((c) => el("tr", { key: c.categoryId }, el("td", null, c.name, el("span", { className: "dc-sub" }, `${c.documentCount} document${c.documentCount === 1 ? "" : "s"}`)), el("td", null, (VIS.find((v) => v[0] === c.visibility) || [0, ""])[1]), el("td", null, c.neverExpires ? "Never expires" : `${c.reminderOffsets || "—"}${c.weeklyAfter ? " + Mondays" : ""}`), el("td", null, c.defaultTeam || "—"), el("td", null, el("button", { className: "dc-link", onClick: () => setCat(c) }, "Edit")))))
                )
              )
            ),
            el(
              "div",
              { className: "dc-card" },
              el("h3", null, "Who can see what"),
              el("p", { className: "dc-muted" }, "Permissions are given to roles in Settings > Roles."),
              el("div", { className: "dc-scroll" }, el("table", { className: "dc-table" }, el("thead", null, el("tr", null, el("th", null, "Permission"), el("th", null, "Allows"), el("th", null, "Roles"))), el("tbody", null, data.permissions.map((p) => el("tr", { key: p.code }, el("td", null, el("code", null, p.code)), el("td", null, p.allows), el("td", null, p.roles.join(", ") || "—"))))))
            )
          ),
    tpl ? el(TemplateModal, { t: tpl, onClose: () => setTpl(null), onSaved: () => (setTpl(null), reload()) }) : null,
    cat ? el(CategoryModal, { c: cat, teams: teamKeys.map((k) => k.slice(5)), onClose: () => setCat(null), onSaved: () => (setCat(null), reload()) }) : null
  );
}

function TemplateModal({ t, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState({ ...t, kind: String(t.kind) });
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return el(
    Modal,
    {
      open: true,
      title: t.templateId ? "Edit template" : "Add a template",
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: "primary",
            loading: busy,
            onClick: async () => {
              setBusy(true);
              try {
                const body = { name: f.name, title: f.title, body: f.body, isActive: !!f.isActive };
                if (t.templateId) await unwrap(http.put(`/admin/documents/templates/${t.templateId}`, body, { params: { kind: f.kind } }));
                else await unwrap(http.post("/admin/documents/templates", body, { params: { kind: f.kind } }));
                toast.success("Template saved.");
                onSaved();
              } catch (e) {
                toast.error(errMsg(e, "That could not be saved."));
              } finally {
                setBusy(false);
              }
            }
          },
          "Save"
        )
      )
    },
    el(
      "div",
      { className: "dc-form" },
      el(Select, { label: "Kind", value: f.kind, onChange: set("kind"), options: KINDS.map(([k, l]) => ({ value: String(k), label: l })) }),
      el(Input, { label: "Name", value: f.name, maxLength: 120, onChange: set("name") }),
      el(Input, { label: "Title on the PDF", value: f.title, maxLength: 200, onChange: set("title") }),
      el(Textarea, { label: "Body", value: f.body, tall: true, maxLength: 20000, onChange: set("body") }),
      el(Checkbox, { label: "In use", checked: !!f.isActive, onChange: set("isActive") })
    )
  );
}

function CategoryModal({ c, teams, onClose, onSaved }) {
  const toast = useToast();
  const [f, setF] = React.useState({ ...c, visibility: String(c.visibility) });
  const [busy, setBusy] = React.useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return el(
    Modal,
    {
      open: true,
      title: c.categoryId ? "Edit category" : "Add a category",
      onClose,
      footer: el(
        F,
        null,
        el(Button, { variant: "ghost", onClick: onClose }, "Cancel"),
        el(
          Button,
          {
            variant: "primary",
            loading: busy,
            onClick: async () => {
              setBusy(true);
              try {
                const body = { name: f.name, visibility: Number(f.visibility), reminderOffsets: f.reminderOffsets || null, weeklyAfter: !!f.weeklyAfter, neverExpires: !!f.neverExpires, defaultTeam: f.defaultTeam || null, sortOrder: Number(f.sortOrder) || 0 };
                if (c.categoryId) await unwrap(http.put(`/admin/documents/categories/${c.categoryId}`, body));
                else await unwrap(http.post("/admin/documents/categories", body));
                toast.success("Category saved.");
                onSaved();
              } catch (e) {
                toast.error(errMsg(e, "That could not be saved."));
              } finally {
                setBusy(false);
              }
            }
          },
          "Save"
        )
      )
    },
    el(
      "div",
      { className: "dc-form" },
      el(Input, { label: "Name", value: f.name, maxLength: 120, onChange: set("name") }),
      el(Select, { label: "Who sees it", value: f.visibility, onChange: set("visibility"), options: VIS.map(([v, l]) => ({ value: String(v), label: l })) }),
      el(Input, { label: "Reminder days before expiry", value: f.reminderOffsets || "", placeholder: "90,60,30,7", onChange: set("reminderOffsets") }),
      el(Select, { label: "Team", value: f.defaultTeam || "", onChange: set("defaultTeam"), options: [{ value: "", label: "—" }].concat(teams.map((t) => ({ value: t, label: t }))) }),
      el(Checkbox, { label: "Every Monday once late", checked: !!f.weeklyAfter, onChange: set("weeklyAfter") }),
      el(Checkbox, { label: "Never expires", checked: !!f.neverExpires, onChange: set("neverExpires") }),
      el(Input, { label: "Order", type: "number", value: f.sortOrder, onChange: set("sortOrder") })
    )
  );
}
