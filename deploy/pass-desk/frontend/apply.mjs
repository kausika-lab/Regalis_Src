/* pass-desk (17 Dec 2026) - front end.
     node apply.mjs <frontend dir>

   Changes to the Book Pass screen, all in PassesPage-CxAkHUg-.js:

   1. When the first visit date has no free desk, the pass PLAN CARDS grey out
      and refuse the click, not just the pay buttons. The date field stays live,
      so picking another date brings them back.
   2. Desk availability is read from GET /availability/day-capacity, which counts
      day passes already sold as well as bookings and blocks. An API without that
      endpoint answers 404 and the page falls back to the slot list exactly as
      before, so this chunk is safe to ship ahead of the backend.
   3. The "Join the waiting list" button is hidden when /waitlist/my answers 404,
      i.e. when the API in front of it has no waiting list. It used to show and
      then fail on click.
   4. PICK YOUR DESK. The buyer chooses the desk the pass holds, from
      GET /passes/desk-options. The desk goes out with the purchase as
      workspaceId, and the API turns it into a real booking - which is the only
      thing that makes the desk read as taken in Book Workspace.

      That endpoint is also the capability probe: an API without it answers 404,
      the picker never renders and the screen behaves exactly as it does today.
      So this chunk is safe to ship first, and does nothing until the API lands.
   5. My Passes shows the desk a pass holds, when the API reports one.

   Idempotent: re-running prints "already applied" and writes nothing. */
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "pass-desk-1";
const FILE = "PassesPage-CxAkHUg-.js";
const target = path.join(front, "assets", FILE);

const CAP_HELPER = [
  "  return { open, closed, total: dayCount };",
  "}",
  "",
  "/* pass-desk-capacity (17 Dec 2026): how many shared desks are left on one day.",
  "   The API counts bookings, blocks AND day passes already sold for the date. The",
  "   slot list cannot see the passes: buying one reserves no desk, so nothing in",
  "   TRN_Booking records it, and nine desks could be sold to fifty members.",
  "",
  "   Returns null when the API has no such endpoint, and the caller falls back to",
  "   the slot list - bookings only, the behaviour before this kit. */",
  "function RGdayCapacity(locationId, workspaceTypeId, date) {",
  '  return RGunwrap(RGhttp.get("/availability/day-capacity", { params: { locationId, workspaceTypeId, date } }))',
  '    .then(cap => (cap && typeof cap.free === "number" ? cap : null))',
  "    .catch(err => {",
  "      if (err instanceof w && (err.status === 404 || err.status === 405)) return null;",
  "      throw err;",
  "    });",
  "}",
].join("\n");

const FULL_PANEL = [
  "    const cap = state.cap;",
  "    const why = cap",
  '      ? ` All ${cap.deskCount} desks are taken: ${cap.desksBusy} booked and ${cap.passesSold} day ${cap.passesSold === 1 ? "pass" : "passes"} already sold.`',
  '      : "";',
  '    return line("var(--color-danger)",',
  '      `Every desk is taken that day.${why} Pick another date.`, "full");',
].join("\n");

/* The desk grid. Styled like the Book Workspace pick list on purpose: a taken
   desk stays on the list, greyed and unclickable, rather than disappearing, so
   the buyer can see how full the day is. */
const DESK_PICKER = [
  ',PILL={position:"absolute",top:"var(--space-3)",right:"var(--space-3)"};',
  "",
  "/* pass-desk (17 Dec 2026): the desk a day pass holds.",
  "   Until now buying a pass wrote nothing against any desk - no WorkspaceId on",
  "   TRN_CustomerPass, no row in TRN_Booking - so a desk a pass holder was going",
  "   to use still read as free in Book Workspace and could be sold again. The",
  "   buyer now names the desk and the API books it for the life of the pass. */",
  "function RGDeskPicker({ desks, pick, onPick }) {",
  "  if (!Array.isArray(desks) || desks.length === 0) return null;",
  "  const free = desks.filter(dk => dk.isAvailable !== false).length;",
  '  return s.jsxs("div", { "data-rg": "pass-desk-pick", style: { marginTop: "var(--space-3)" }, children: [',
  '    s.jsx("div", { style: { fontWeight: 700, marginBottom: "var(--space-1)" }, children: "Pick your desk" }),',
  '    s.jsx("div", { style: { ...MUTED, marginBottom: "var(--space-2)" }, children: free === 0',
  '      ? "Every desk is taken for this pass. Pick another date."',
  '      : `This desk is held for you for the whole pass, so nobody else can book it. ${free} of ${desks.length} free.` }),',
  '    s.jsx("div", { className: "choice-grid", children: desks.map(dk => {',
  "      const taken = dk.isAvailable === false;",
  '      return s.jsxs("button", {',
  '        type: "button",',
  "        disabled: taken,",
  '        "aria-disabled": taken || void 0,',
  '        className: `choice-card${pick && pick.workspaceId === dk.workspaceId ? " choice-card--selected" : ""}`,',
  '        style: taken ? { filter: "grayscale(1)", background: "var(--surface-inset)", boxShadow: "none" } : void 0,',
  "        onClick: () => onPick(dk),",
  "        children: [",
  '          s.jsxs("div", { className: "choice-card__title", style: { display: "flex", justifyContent: "space-between", gap: "var(--space-2)", alignItems: "baseline" }, children: [',
  '            s.jsx("span", { children: dk.workspaceName }),',
  '            taken ? s.jsx("span", { className: "badge badge--neutral", style: { fontSize: "var(--font-size-xs)", fontWeight: 600, whiteSpace: "nowrap" }, children: dk.unavailableReason === "Blocked" ? "Unavailable" : "Booked" }) : null,',
  "          ] }),",
  '          s.jsx("div", { className: "choice-card__meta", children: dk.workspaceCode + (dk.floorNumber ? ` · Floor ${dk.floorNumber}` : "") }),',
  "        ],",
  "      }, dk.workspaceId);",
  '    }) }),',
  "  ] });",
  "}",
].join("\n");

const edits = [
  {
    what: "waiting list hidden when the API has none",
    from: ".catch(()=>{dead||setMine([])})",
    to: ".catch(ERR=>{dead||setMine(ERR instanceof w&&ERR.status===404?null:[])})",
    done: "ERR instanceof w&&ERR.status===404?null:[]",
  },
  {
    what: "RGdayCapacity helper",
    from: "  return { open, closed, total: dayCount };\n}",
    to: CAP_HELPER,
    done: "function RGdayCapacity(",
  },
  {
    what: "availability reads day-capacity first",
    from:
      "RGavail.slots(u.locationId,RGdesk,K).then(M=>{if(dead)return;const Q=Array.isArray(M)?M:[];" +
      'if(Q.length===0){RGsetAv({status:"closed"});return}RGsetAv(Q.some(J=>J.isAvailable)?{status:"ok"}:{status:"full"})})' +
      '.catch(()=>{if(!dead)RGsetAv({status:"error"})})',
    to:
      "RGdayCapacity(u.locationId,RGdesk,K).then(CAP=>{if(dead)return;if(CAP){" +
      'if(CAP.isClosed){RGsetAv({status:"closed"});return}RGsetAv({status:CAP.free>0?"ok":"full",cap:CAP});return}' +
      "return RGavail.slots(u.locationId,RGdesk,K).then(M=>{if(dead)return;const Q=Array.isArray(M)?M:[];" +
      'if(Q.length===0){RGsetAv({status:"closed"});return}RGsetAv(Q.some(J=>J.isAvailable)?{status:"ok"}:{status:"full"})})})' +
      '.catch(()=>{if(!dead)RGsetAv({status:"error"})})',
    done: "RGdayCapacity(u.locationId,RGdesk,K)",
  },
  {
    what: "RGfull flag",
    from: 'const RGpast=K!==""&&K<RGtodayIst(),',
    to: 'const RGfull=d===1&&K!==""&&RGav.status==="full",RGpast=K!==""&&K<RGtodayIst(),',
    done: 'const RGfull=d===1&&K!==""',
  },
  {
    what: "plan cards grey out on a full date",
    from:
      'BLK=!!(OPT&&!OPT.allowed);return s.jsxs("button",{type:"button",disabled:BLK,title:BLK?OPT.reason:void 0,' +
      'className:`choice-card${J?" choice-card--selected":""}`,style:{position:"relative"},onClick:()=>c(X),children:[',
    to:
      'OWN=!!(OPT&&!OPT.allowed),BLK=OWN||RGfull;return s.jsxs("button",{type:"button",disabled:BLK,' +
      'title:OWN?OPT.reason:RGfull?"Every desk is taken on "+f(K):void 0,' +
      'className:`choice-card${J?" choice-card--selected":""}`,' +
      'style:RGfull&&!OWN?{position:"relative",filter:"grayscale(1)",background:"var(--surface-inset)",boxShadow:"none"}:{position:"relative"},' +
      "onClick:()=>c(X),children:[",
    done: "OWN=!!(OPT&&!OPT.allowed),BLK=OWN||RGfull",
  },
  {
    what: "reason under a greyed card",
    from: 'children:"Not available while your current pass runs"',
    to: 'children:OWN?"Not available while your current pass runs":"No desk free on "+f(K)',
    done: 'children:OWN?"Not available while your current pass runs"',
  },
  {
    what: "full-day message names the numbers",
    from:
      '    return line("var(--color-danger)",\n' +
      '      "Every desk is taken that day. Join the waiting list below, or pick another date.", "full");',
    to: FULL_PANEL,
    done: "const why = cap",
  },
  {
    what: "free-day message names the numbers",
    from: '      `Desks are available on ${RGfmtDay(RGparseDay(date))}.${closedNote}`, "ok");',
    to:
      "      `Desks are available on ${RGfmtDay(RGparseDay(date))}." +
      '${state.cap ? ` ${state.cap.free} of ${state.cap.deskCount} desks still free.` : ""}${closedNote}`, "ok");',
    done: "${state.cap ? ` ${state.cap.free} of ${state.cap.deskCount}",
  },

  /* ---- 4. pick your desk ------------------------------------------------ */
  {
    what: "RGDeskPicker component",
    from: ',PILL={position:"absolute",top:"var(--space-3)",right:"var(--space-3)"};',
    to: DESK_PICKER,
    done: "function RGDeskPicker(",
  },
  {
    what: "desk state",
    from: '[RGav,RGsetAv]=r.useState({status:"idle"})',
    to: '[RGav,RGsetAv]=r.useState({status:"idle"}),[RGdesks,RGsetDesks]=r.useState(null),[RGpick,RGsetPick]=r.useState(null)',
    done: "[RGdesks,RGsetDesks]=r.useState(null)",
  },
  {
    /* Any failure - 404 on an API without the endpoint, or a lookup that breaks -
       leaves RGdesks null, which hides the picker and leaves the old flow intact. */
    what: "desk options lookup",
    from: "const[RGopts,RGsetOpts]=r.useState(null)",
    to:
      "r.useEffect(()=>{if(d!==1||!o||!K||!u){RGsetDesks(null);RGsetPick(null);return}" +
      "let dead=!1;RGsetPick(null);" +
      'RGunwrap(RGhttp.get("/passes/desk-options",{params:{locationId:u.locationId,passPlanId:o.passPlanId,date:K}}))' +
      ".then(L=>{if(!dead)RGsetDesks(Array.isArray(L)&&L.length?L:null)})" +
      ".catch(()=>{if(!dead)RGsetDesks(null)});return()=>{dead=!0}},[d,o,K,u]);" +
      "const[RGopts,RGsetOpts]=r.useState(null)",
    done: '"/passes/desk-options"',
  },
  {
    what: "payment waits for a desk",
    from: "&&!(RGopt&&!RGopt.allowed);",
    to: "&&!(RGopt&&!RGopt.allowed)&&(!RGdesks||!!RGpick);",
    done: "&&(!RGdesks||!!RGpick);",
  },
  {
    what: "desk grid under the date",
    from: 'ee?s.jsx("div",{style:MUTED,children:Number(o.validityDays)>1?',
    to:
      "ee&&RGdesks?s.jsx(RGDeskPicker,{desks:RGdesks,pick:RGpick,onPick:RGsetPick}):null," +
      'ee?s.jsx("div",{style:MUTED,children:Number(o.validityDays)>1?',
    done: "s.jsx(RGDeskPicker,{desks:RGdesks",
  },
  {
    what: "refuse to pay without a desk",
    from: 'if(ee&&RGav.status!=="ok"){a.error("We need a free desk on your first visit date before you can pay.");return}',
    to:
      'if(ee&&RGav.status!=="ok"){a.error("We need a free desk on your first visit date before you can pay.");return}' +
      'if(ee&&RGdesks&&!RGpick){a.error("Pick the desk your pass should hold before you pay.");return}',
    done: 'a.error("Pick the desk your pass should hold before you pay.")',
  },
  {
    what: "desk goes out with a pay-later purchase",
    from: '{passPlanId:o.passPlanId,validFrom:M,paymentMethod:"paylater",',
    to: '{passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"paylater",',
    done: 'workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"paylater"',
  },
  {
    what: "desk goes out with a wallet purchase",
    from: '{passPlanId:o.passPlanId,validFrom:M,paymentMethod:"wallet",',
    to: '{passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"wallet",',
    done: 'workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"wallet"',
  },
  {
    what: "desk goes out with a gateway purchase",
    from: '{passPlanId:o.passPlanId,validFrom:M,paymentMethod:"gateway",',
    to: '{passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"gateway",',
    done: 'workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"gateway"',
  },
  /* ---- 6. hot desks cannot be held ------------------------------------- *
   * A hot desk has no monthly price because it is not anybody's desk: it is
   * first-come seating. Book Workspace already greys the five of them out on a
   * monthly term, and the pass picker now matches, so one screen cannot promise
   * a seat the other says is unassignable. They stay on the list, greyed, with
   * an honest badge - not the "Booked" the monthly API mislabels them with. */
  {
    what: "walk-in desks counted apart",
    from: "  const free = desks.filter(dk => dk.isAvailable !== false).length;",
    to:
      "  const free = desks.filter(dk => dk.isAvailable !== false).length;\n" +
      '  const walkIn = desks.filter(dk => dk.unavailableReason === "WalkIn").length;\n' +
      "  const holdable = desks.length - walkIn;",
    done: 'dk.unavailableReason === "WalkIn").length',
  },
  {
    what: "the line explains walk-in desks",
    from:
      '    s.jsx("div", { style: { ...MUTED, marginBottom: "var(--space-2)" }, children: free === 0\n' +
      '      ? "Every desk is taken for this pass. Pick another date."\n' +
      "      : `This desk is held for you for the whole pass, so nobody else can book it. ${free} of ${desks.length} free.` }),",
    to:
      '    s.jsx("div", { style: { ...MUTED, marginBottom: "var(--space-2)" }, children: (free === 0\n' +
      '      ? "Every desk you can hold is taken that day. Pick another date."\n' +
      "      : `This desk is held for you for the whole pass, so nobody else can book it. ${free} of ${holdable} free.`)\n" +
      '      + (walkIn > 0 ? ` ${walkIn} hot desk${walkIn === 1 ? " is" : "s are"} walk-in seating and cannot be held.` : "") }),',
    done: "walk-in seating and cannot be held.",
  },
  {
    what: "badge says why a desk cannot be held",
    from: 'children: dk.unavailableReason === "Blocked" ? "Unavailable" : "Booked" })',
    to: 'children: ({ Blocked: "Unavailable", WalkIn: "Walk-in only" })[dk.unavailableReason] ?? "Booked" })',
    done: 'WalkIn: "Walk-in only"',
  },
  {
    what: "My Passes shows the desk",
    from: 's.jsx("span",{children:"Due date"}),s.jsx("strong",{children:f(t.validTo)})]})',
    to:
      's.jsx("span",{children:"Due date"}),s.jsx("strong",{children:f(t.validTo)})]}),' +
      't.workspaceName?s.jsxs("div",{children:[s.jsx("span",{children:"Desk"}),' +
      's.jsx("strong",{children:t.workspaceCode?`${t.workspaceName} (${t.workspaceCode})`:t.workspaceName})]}):null',
    done: 's.jsx("span",{children:"Desk"})',
  },
];

let text = fs.readFileSync(target, "utf8");
/* The shipped chunks are CRLF. Anchors are written here with plain newlines, so
   both sides of every multi-line edit take the file's own ending. */
const NL = text.includes("\r\n") ? "\r\n" : "\n";
const nl = (s) => s.split("\n").join(NL);

let changed = 0;
for (const e of edits) {
  if (text.includes(nl(e.done))) {
    console.log(`--  ${FILE}: ${e.what} - already applied`);
    continue;
  }
  const from = nl(e.from);
  const hits = text.split(from).length - 1;
  if (hits !== 1) throw new Error(`${FILE}: anchor for "${e.what}" found ${hits} times, expected 1`);
  text = text.replace(from, nl(e.to));
  changed++;
  console.log(`OK  - ${FILE}: ${e.what}`);
}
if (changed) fs.writeFileSync(target, text, "utf8");

const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
const swRe = new RegExp('\\{url:"assets/' + FILE.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + '",revision:(null|"[^"]*")\\}');
if (!swRe.test(sw)) throw new Error("sw.js: no entry for " + FILE);
sw = sw.replace(swRe, `{url:"assets/${FILE}",revision:"${REV}"}`);
fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revision ${REV}`);
