// crm-lead-source-edit kit (21 Dec 2026): Admin -> CRM -> one lead -> "Where this lead came from" card gets
// an "Edit" button (card header, top right) and shows the lead's current source; the new "Change lead source" dialog calls
// PUT /api/crm/leads/{id}/source.
//
//   node deploy/crm-lead-source-edit/frontend/apply.mjs <site frontend folder>
//
// In place, idempotent, LF or CRLF; stops on a missing anchor:
//   assets/CrmPages-CRM1.js   SourceDialog, the card's button + source line, the dialog on the lead page
//   sw.js                     revision of assets/CrmPages-CRM1.js
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";

const ROOT = resolve(process.argv[2] ?? "frontend");
const REV = "crm-lead-source-edit-1";

function load(rel) {
  const p = join(ROOT, rel);
  if (!existsSync(p)) throw new Error(`missing ${p}`);
  const raw = readFileSync(p, "utf8");
  return { p, nl: raw.includes("\r\n") ? "\r\n" : "\n", text: raw.replace(/\r\n/g, "\n") };
}
function save(f, text) {
  writeFileSync(f.p, f.nl === "\r\n" ? text.replace(/\n/g, "\r\n") : text, "utf8");
}
function patch(rel, edits) {
  const f = load(rel);
  let t = f.text;
  let changed = 0;
  for (const [a, b, marker] of edits) {
    if (t.includes(marker)) continue;
    const n = t.split(a).length - 1;
    if (n !== 1) throw new Error(`${rel}: anchor found ${n} times: ${a.slice(0, 100)}`);
    t = t.replace(a, () => b);
    changed++;
  }
  if (changed) save(f, t);
  console.log(`OK  - ${rel}${changed ? ` (${changed} edits)` : " (already done)"}`);
}

// ---- 1. the dialog ---------------------------------------------------------------------------------------
const DIALOG_ANCHOR = `function ConvertDialog({ lead, onClose, onDone }) {`;
const DIALOG = `// crm-lead-source-edit kit (21 Dec 2026): change the lead's source, also on closed / converted leads.
function SourceDialog({ lead, opt, onClose, onDone }) {
  const r = lead.row;
  const options = (opt?.sources || [])
    .filter((s) => s.isActive || s.sourceId === r.sourceId)
    .map((s) => ({ value: String(s.sourceId), label: s.isActive ? s.name : s.name + " (switched off)" }));
  const [sourceId, setSourceId] = React.useState(String(r.sourceId));
  const [detail, setDetail] = React.useState(lead.sourceDetail || "");
  const [busy, run] = useAction(onDone);
  const same = sourceId === String(r.sourceId) && detail.trim() === (lead.sourceDetail || "");
  return el(
    Dialog,
    {
      title: "Change lead source",
      onClose,
      busy,
      okLabel: "Save",
      okDisabled: !sourceId || same,
      onOk: () => run(() => unwrap(http.put(\`/crm/leads/\${r.leadId}/source\`, { sourceId: Number(sourceId), sourceDetail: detail.trim() || null })), "Source changed.")
    },
    el(Select, { label: "Where did this lead come from?", required: true, placeholder: "Choose a source", value: sourceId, options, onChange: (e) => setSourceId(e.target.value) }),
    el(Input, { label: "Details (optional)", value: detail, maxLength: 300, placeholder: "e.g. saw the board outside, Google ad", onChange: (e) => setDetail(e.target.value) }),
    el("p", { className: "crm-note" }, "The change is written to the activity log. The reports by source count this lead under the new source. The website history below is not changed.")
  );
}

`;

// ---- 2. the card: button + current source -----------------------------------------------------------------
const CARD_OLD = `    { title: "Where this lead came from" },
    lead.journey
      ? el(`;
const CARD_NEW = `    { title: "Where this lead came from", actions: me.canEdit ? el(Button, { size: "sm", variant: "ghost", onClick: () => setDlg({ k: "source" }) }, "Edit") : null },
    el(
      "dl",
      { className: "crm-dl", style: { marginBottom: 8 } },
      el("dt", null, "Lead source"),
      el("dd", { "data-crm": "lead-source" }, r.source, lead.sourceDetail ? el("div", { style: MUTED }, lead.sourceDetail) : null)
    ),
    lead.journey
      ? el(`;

// ---- 3. the dialog on the lead page -----------------------------------------------------------------------
const DLG_OLD = `    dlg?.k === "edit" && el(EditDialog, { lead, opt, onClose: () => setDlg(null), onDone: done }),`;
const DLG_NEW = `${DLG_OLD}
    dlg?.k === "source" && el(SourceDialog, { lead, opt, onClose: () => setDlg(null), onDone: done }),`;

patch("assets/CrmPages-CRM1.js", [
  [DIALOG_ANCHOR, DIALOG + DIALOG_ANCHOR, "function SourceDialog("],
  [CARD_OLD, CARD_NEW, `setDlg({ k: "source" })`],
  [DLG_OLD, DLG_NEW, `dlg?.k === "source" && el(SourceDialog`]
]);

// ---- 4. sw.js revision ------------------------------------------------------------------------------------
{
  const f = load("sw.js");
  const re = /\{url:"assets\/CrmPages-CRM1\.js",revision:"[^"]*"\}/g;
  const n = (f.text.match(re) || []).length;
  if (n !== 1) throw new Error(`sw.js: CrmPages-CRM1.js entry found ${n} times`);
  const t = f.text.replace(re, `{url:"assets/CrmPages-CRM1.js",revision:"${REV}"}`);
  if (t !== f.text) save(f, t);
  console.log(`OK  - sw.js (CrmPages-CRM1.js revision ${REV}${t !== f.text ? "" : ", already set"})`);
}
