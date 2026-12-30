// workspace-monthly-terms kit (29 Dec 2026): the four monthly terms on the admin
// Workspaces screen (1, 3, 6 and 12 months) become separate entries, each with its own
// "On sale" tick and an "Inactive" badge when it is off, the same way Membership plans
// are switched on and off.
//   node apply.mjs <frontend dir>
//
// String edits that must each match exactly once, so this also works on a frontend
// carrying other kits' patches. Idempotent: an edit already present is skipped. CRLF
// chunks are handled. Fails loudly, and writes nothing for that file, when an anchor is
// not found exactly once.
//
// Files touched - every edit only ADDS:
//   WorkspacesPage-WC2.js   imports the settings api, loads and saves the terms, and
//                           draws a tick beside each of the four terms
//   sw.js                   revision for the changed file
//
// REQUIRES the setting row to exist first:
//   db/migrations/20261229000000_WorkspaceMonthlyTermsSetting.sql
// PUT /api/settings refuses a key that is not in MST_AppSetting, so without that row the
// screen still draws the ticks but saving fails with a toast.
//
// The API is untouched. GET/PUT /api/settings already do everything the screen needs,
// and both are Administrator-only (SETTING.VIEW / SETTING.EDIT).
//
// SCOPE: this is the admin half. Customers do not yet see the effect - the Book
// Workspace screen still offers all four terms, because customers cannot read
// /api/settings and /api/settings/public is a fixed DTO. See README.md, "What still
// needs the API".
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "workspace-terms-3";
const here = path.dirname(fileURLToPath(import.meta.url));
const A = (f) => path.join(front, "assets", f);
const changed = new Set();
const PATCHED = ["WorkspacesPage-WC2.js"];

function patchFile(p, label, edits) {
  let t = fs.readFileSync(p, "utf8");
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    const n = t.split(from).length - 1;
    if (t.includes(to)) console.log(`OK  - ${label}: ${name} (already done)`);
    else if (n === 1) {
      t = t.replace(from, () => to);
      console.log(`OK  - ${label}: ${name}`);
      changed.add(label);
    } else throw new Error(`${label}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
  }
  fs.writeFileSync(p, t, "utf8");
}
const patch = (file, edits) => patchFile(A(file), file, edits);

// ---- the admin Workspaces screen --------------------------------------------------------------

// The settings api is exported from the index chunk as `ad`.
const IMPORT_FROM = `,F as w}from"./index-DI5X4c9f.js";`;
const IMPORT_TO = `,F as w,ad as RGset}from"./index-DI5X4c9f.js";`;

// Read and write one JSON object keyed by WorkspaceId. A workspace that is absent has
// every term on sale, so an empty object is exactly the old behaviour.
const HELPERS =
  `const RGTERMS_KEY="Workspace.MonthlyTerms",RGALL=[1,3,6,12];` +
  `const RGtermOn=(m,w,n)=>{const v=m&&m[String(w)];return Array.isArray(v)?v.indexOf(n)>=0:!0};` +
  `const RGtermsLoad=async()=>{let rows=[];try{rows=await RGset.list()}catch{return{}}` +
  `const row=(rows||[]).find(x=>x.settingKey===RGTERMS_KEY);if(!row)return{};` +
  `try{const p=JSON.parse(row.settingValue||"{}");return p&&typeof p==="object"&&!Array.isArray(p)?p:{}}catch{return{}}};` +
  `const RGtermsSave=m=>RGset.update([{settingKey:RGTERMS_KEY,settingValue:JSON.stringify(m)}]);`;
const VE_HEAD = `function ve({typeCode:o}){`;

// Optimistic toggle: paint the new state, save, and put the old state back if the save fails.
const STATE_FROM = `:void 0;r.useEffect(()=>{Promise.all(`;
const STATE_TO =
  `:void 0;` +
  `const[RGtm,RGsetTm]=r.useState({});` +
  `r.useEffect(()=>{let st=!1;RGtermsLoad().then(X=>{st||RGsetTm(X)});return()=>{st=!0}},[]);` +
  `const RGtoggle=r.useCallback(async(ws,mo,on)=>{` +
  `const ky=String(ws),cur=Array.isArray(RGtm[ky])?RGtm[ky]:RGALL.slice(),` +
  `next=on?RGALL.filter(X=>cur.indexOf(X)>=0||X===mo):cur.filter(X=>X!==mo);` +
  `if(next.length===0){n.error("Keep at least one monthly term on sale. To stop monthly booking altogether, clear Price / month in Edit.");return}` +
  `const prev=RGtm,merged={...RGtm,[ky]:next};RGsetTm(merged);` +
  `try{await RGtermsSave(merged);n.success((mo===1?"1 month":mo+" months")+(on?" is on sale.":" is off sale."))}` +
  `catch(er){RGsetTm(prev);n.error(er instanceof S?er.message:"Could not save the monthly terms.")}` +
  `},[RGtm,n]);` +
  `r.useEffect(()=>{Promise.all(`;

const CALL_FROM = `a.jsx(WC,{items:b?.items??[],loading:s,types:m,busy:Mm,canEdit:u,canDelete:T,onEdit:N,onDelete:z})`;
const CALL_TO = `a.jsx(WC,{items:b?.items??[],loading:s,types:m,busy:Mm,canEdit:u,canDelete:T,onEdit:N,onDelete:z,RGtm,RGonToggle:RGtoggle})`;

const SIG_FROM = `function WC({items:L,loading:Ld,types:Ty,busy:Bz,canEdit:CE,canDelete:CD,onEdit:OE,onDelete:OD}){`;
const SIG_TO = `function WC({items:L,loading:Ld,types:Ty,busy:Bz,canEdit:CE,canDelete:CD,onEdit:OE,onDelete:OD,RGtm:TM,RGonToggle:OT}){`;

// The tick only shows for an admin who may edit; everyone else still reads the prices.
const ROWS_FROM =
  `return a.jsxs("div",{style:hd2,children:[ttl,...[1,3,6,12].map(n=>a.jsxs("div",{style:rw,children:[` +
  `a.jsx("span",{style:mu,children:n===1?"1 month":n+" months"}),` +
  `a.jsx("span",{style:{fontWeight:600,color:"var(--regalis-gold-dark)"},children:se(inc(e.pricePerMonth*n))})]},n))]})}`;
const ROWS_TO =
  `return a.jsxs("div",{style:hd2,children:[ttl,...RGALL.map(n=>{` +
  `const on=RGtermOn(TM,e.workspaceId,n),lb=n===1?"1 month":n+" months";` +
  `return a.jsxs("div",{style:rw,children:[` +
  `a.jsxs("span",{style:{...mu,display:"flex",alignItems:"center",gap:"var(--space-2)"},children:[` +
  `CE?a.jsx("input",{type:"checkbox",checked:on,"aria-label":lb+" on sale",` +
  `title:on?"On sale - customers can book this term":"Off sale - hidden from customers",` +
  `onChange:ev=>OT(e.workspaceId,n,ev.target.checked),style:{cursor:"pointer",margin:0}}):null,` +
  `a.jsx("span",{children:lb}),` +
  `on?null:a.jsx(R,{tone:"neutral",children:"Inactive"})]}),` +
  `a.jsx("span",{style:{fontWeight:600,color:on?"var(--regalis-gold-dark)":"var(--text-muted)",` +
  `textDecoration:on?"none":"line-through"},children:se(inc(e.pricePerMonth*n))})]},n)})]})}`;

// Desks, cabins and hot desks all follow one rule, and it is the server's rule: a
// workspace is walk-in only while it has no monthly price. PassDeskService decides the
// same way (`PricePerMonth == null` -> "WalkIn"), so the name-based "hot desk" test this
// replaces was a second, weaker copy of it that also hid the ticks from hot desks that do
// have a price. Set a Price / month on a cabin or a hot desk and its four terms appear.
const WALKIN_FROM =
  `if(tc==="DESK"||tc==="CABIN"){` +
  `if(hot)return a.jsxs("div",{style:hd2,children:[ttl,a.jsx("div",{style:mu,children:"Hot desks are walk-in only and are not booked by the month."})]});` +
  `if(!(e.pricePerMonth>0))return a.jsxs("div",{style:hd2,children:[ttl,a.jsx("div",{style:mu,children:"No monthly price \u2014 set Price / month in Edit to offer monthly terms."})]});`;
const WALKIN_TO =
  `if(tc==="DESK"||tc==="CABIN"){` +
  `if(!(e.pricePerMonth>0))return a.jsxs("div",{style:hd2,children:[ttl,a.jsx("div",{style:mu,children:` +
  `hot?"Walk-in only while it has no monthly price. Set Price / month in Edit to offer monthly terms."` +
  `:"No monthly price \u2014 set Price / month in Edit to offer monthly terms."})]});`;

patch("WorkspacesPage-WC2.js", [
  ["settings api import", IMPORT_FROM, IMPORT_TO],
  ["terms helpers", VE_HEAD, HELPERS + VE_HEAD],
  ["terms state and toggle", STATE_FROM, STATE_TO],
  ["pass terms to the card list", CALL_FROM, CALL_TO],
  ["card list signature", SIG_FROM, SIG_TO],
  ["a tick beside each term", ROWS_FROM, ROWS_TO],
  ["one walk-in rule for desks, cabins and hot desks", WALKIN_FROM, WALKIN_TO],
]);

// ---- sw.js -------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
// The kit files always carry the kit revision, so a re-run after sw.js was restored still lists them.
for (const f of new Set([...changed, ...PATCHED])) {
  const url = `assets/${f}`;
  const re = new RegExp(`\\{url:"${url.replace(/[.\-]/g, (c) => "\\" + c)}",revision:(null|"[^"]*")\\}`);
  if (re.test(sw)) sw = sw.replace(re, `{url:"${url}",revision:"${REV}"}`);
  else {
    const anchor = '{url:"index.html"';
    if (!sw.includes(anchor)) throw new Error("sw.js: no index.html entry to insert before");
    sw = sw.replace(anchor, `{url:"${url}",revision:"${REV}"},${anchor}`);
  }
}
sw = sw.replace(/\{url:"index\.html",revision:(null|"[^"]*")\}/, `{url:"index.html",revision:"${REV}"}`);
fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV} (${changed.size} files changed)`);
