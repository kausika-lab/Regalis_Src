/* customer-ux-1 (6 Nov 2026): pass cards show Purchase date and Due date (last valid day) only, no credit dots;
   PAID / TO PAY per pass; no "Expiring soon" on pay-later passes. Several passes can be held at once (API side). */
import{a as v,r,Z as x,E as RGhttp,D as RGunwrap,A as w,j as s,T as S,G as I,p as g,Q as T,O as _,I as D,u as U0,z as L0,y as RGwsTypes}from"./index-DI5X4c9f.js";import{p as E,a as RGavail}from"./bookings-DrKATIWm.js";import{OfferStrip as RGofferStrip,OfferPicker as RGofferPicker}from"./OffersKit-OF1.js";import{B as z}from"./Badge-BU5iAxex.js";import{C as b}from"./Card-CNXipofE.js";import{M as N}from"./Modal-BtdVDo1B.js";import{P as A}from"./PageHeader-Y96MMVry.js";import{C as CD}from"./ConfirmDialog-Ct1kLH-J.js";import{P as $,a as B,b as F}from"./finance-C0-kLKkN.js";import{b as y,c as f}from"./formatters-DFe5xCRi.js";const RGprice=v=>s.jsx("span",{className:"rg-price",children:y(v)});
/* The availability answer, shown under the date field. Deliberately plain text
   in the page's own muted style rather than a new component: the brief was to
   change the flow, not the look of the page. */
function RGavailPanel({ date, state, plan, location, days }) {
  const line = (color, text, key) => s.jsx("div", {
    style: { marginTop: "var(--space-2)", fontSize: "var(--font-size-sm)", color },
    children: text
  }, key);

  if (!date) {
    return line("var(--text-muted)", "Pick your first visit date to check desk availability.", "prompt");
  }
  if (state.status === "past") {
    return line("var(--color-danger)", "This date has passed. A pass can only start today or later. Pick today or a later date.", "past");
  }
  if (state.status === "checking") {
    return line("var(--text-muted)", "Checking desk availability…", "checking");
  }
  if (state.status === "closed") {
    const day = RGparseDay(date);
    return line("var(--color-danger)",
      `The office is closed on ${RGfmtDay(day)}. Pick another date.`, "closed");
  }
  if (state.status === "full") {
    const cap = state.cap;
    const why = cap
      ? ` All ${cap.deskCount} desks are taken: ${cap.desksBusy} booked and ${cap.passesSold} day ${cap.passesSold === 1 ? "pass" : "passes"} already sold.`
      : "";
    return line("var(--color-danger)",
      `Every desk is taken that day.${why} Pick another date.`, "full");
  }
  if (state.status === "error") {
    /* An availability lookup that fails is not a reason to refuse a sale, but the
       member should know the check did not happen. Payment stays blocked so the
       decision is theirs to retry rather than ours to guess. */
    return line("var(--color-danger)",
      "We could not check desk availability just now. Try again in a moment.", "error");
  }
  if (state.status === "ok") {
    const cover = RGcoverage(location, date, Number(days) || 1);
    const closedNote = cover && cover.closed.length > 0
      ? ` ${cover.open} of the ${cover.total} days fall on days we are open; the office is closed on ${cover.closed.map(RGfmtDay).join(", ")}.`
      : "";
    return line("var(--color-success)",
      `Desks are available on ${RGfmtDay(RGparseDay(date))}.${state.cap ? ` ${state.cap.free} of ${state.cap.deskCount} desks still free.` : ""}${closedNote}`, "ok");
  }
  return null;
}

/* ── Desk availability for a day pass ────────────────────────────────────────
   A day pass is walk-in access to shared desks. Nothing is reserved when it is
   bought — credits come off at check-in — so the office can still be full on the
   day the member turns up. This is the check that stops someone buying a pass
   for a day they cannot use.

   Only the FIRST VISIT DATE blocks the purchase. A multi-day pack runs over
   consecutive calendar days and the office is shut on Sundays, so a 20-day pack
   always spans days it is closed; blocking on those would make every pack
   unbuyable. They are reported instead, so the member sees what they are
   actually getting before they pay.

   Availability comes from the same endpoint the booking calendar uses, so a day
   with every desk booked reads as unavailable here too. It stays advisory by
   nature: nothing is held until check-in. */

const RGdayCodes = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];

/* "2026-09-25" -> local midnight. Deliberately not new Date(iso), which parses a
   bare date as UTC and lands on the previous day west of Greenwich. */
function RGparseDay(iso) {
  const parts = String(iso).split("-").map(Number);
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

function RGisOpen(location, date) {
  const days = String(location?.workingDays ?? "")
    .split(",").map(d => d.trim().toUpperCase());
  return days.includes(RGdayCodes[date.getDay()]);
}

function RGfmtDay(date) {
  return date.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" });
}

/* How a run of consecutive days falls across the location's working week. */
function RGcoverage(location, startIso, dayCount) {
  if (!startIso || !location || !(dayCount > 0)) return null;
  const start = RGparseDay(startIso);
  const closed = [];
  let open = 0;
  for (let i = 0; i < dayCount; i++) {
    const day = new Date(start);
    day.setDate(start.getDate() + i);
    if (RGisOpen(location, day)) open++; else closed.push(day);
  }
  return { open, closed, total: dayCount };
}

/* pass-desk-capacity (17 Dec 2026): how many shared desks are left on one day.
   The API counts bookings, blocks AND day passes already sold for the date. The
   slot list cannot see the passes: buying one reserves no desk, so nothing in
   TRN_Booking records it, and nine desks could be sold to fifty members.

   Returns null when the API has no such endpoint, and the caller falls back to
   the slot list - bookings only, the behaviour before this kit. */
function RGdayCapacity(locationId, workspaceTypeId, date) {
  return RGunwrap(RGhttp.get("/availability/day-capacity", { params: { locationId, workspaceTypeId, date } }))
    .then(cap => (cap && typeof cap.free === "number" ? cap : null))
    .catch(err => {
      if (err instanceof w && (err.status === 404 || err.status === 405)) return null;
      throw err;
    });
}

const POP=10,SOON=7,HERO={borderRadius:"var(--radius-lg)",background:"radial-gradient(700px 300px at 85% -20%,rgb(var(--accent-rgb) / 30%),transparent),linear-gradient(120deg,var(--regalis-black),#1d1d24)",color:"var(--regalis-white)",boxShadow:"var(--shadow-md)",padding:"var(--space-5) var(--space-6)",display:"flex",alignItems:"center",justifyContent:"space-between",gap:"var(--space-4)",flexWrap:"wrap",marginBottom:"var(--space-4)"},MUTED={color:"var(--text-muted)",fontSize:"var(--font-size-xs)"},PILL={position:"absolute",top:"var(--space-3)",right:"var(--space-3)"};

/* pass-desk (17 Dec 2026): the desk a day pass holds.
   Until now buying a pass wrote nothing against any desk - no WorkspaceId on
   TRN_CustomerPass, no row in TRN_Booking - so a desk a pass holder was going
   to use still read as free in Book Workspace and could be sold again. The
   buyer now names the desk and the API books it for the life of the pass. */
function RGDeskPicker({ desks, pick, onPick }) {
  if (!Array.isArray(desks) || desks.length === 0) return null;
  const free = desks.filter(dk => dk.isAvailable !== false).length;
  const walkIn = desks.filter(dk => dk.unavailableReason === "WalkIn").length;
  const holdable = desks.length - walkIn;
  return s.jsxs("div", { "data-rg": "pass-desk-pick", style: { marginTop: "var(--space-3)" }, children: [
    s.jsx("div", { style: { fontWeight: 700, marginBottom: "var(--space-1)" }, children: "Pick your desk" }),
    s.jsx("div", { style: { ...MUTED, marginBottom: "var(--space-2)" }, children: (free === 0
      ? "Every desk you can hold is taken that day. Pick another date."
      : `This desk is held for you for the whole pass, so nobody else can book it. ${free} of ${holdable} free.`)
      + (walkIn > 0 ? ` ${walkIn} hot desk${walkIn === 1 ? " is" : "s are"} walk-in seating and cannot be held.` : "") }),
    s.jsx("div", { className: "choice-grid", children: desks.map(dk => {
      const taken = dk.isAvailable === false;
      return s.jsxs("button", {
        type: "button",
        disabled: taken,
        "aria-disabled": taken || void 0,
        className: `choice-card${pick && pick.workspaceId === dk.workspaceId ? " choice-card--selected" : ""}`,
        style: taken ? { filter: "grayscale(1)", background: "var(--surface-inset)", boxShadow: "none" } : void 0,
        onClick: () => onPick(dk),
        children: [
          s.jsxs("div", { className: "choice-card__title", style: { display: "flex", justifyContent: "space-between", gap: "var(--space-2)", alignItems: "baseline" }, children: [
            s.jsx("span", { children: dk.workspaceName }),
            taken ? s.jsx("span", { className: "badge badge--neutral", style: { fontSize: "var(--font-size-xs)", fontWeight: 600, whiteSpace: "nowrap" }, children: ({ Blocked: "Unavailable", WalkIn: "Walk-in only" })[dk.unavailableReason] ?? "Booked" }) : null,
          ] }),
          s.jsx("div", { className: "choice-card__meta", children: dk.workspaceCode + (dk.floorNumber ? ` · Floor ${dk.floorNumber}` : "") }),
        ],
      }, dk.workspaceId);
    }) }),
  ] });
}
function CR(t){const a=`${t?.planCode??""} ${t?.planName??""}`;if(/single/i.test(a))return 1;const l=a.match(/(\d+)\s*-?\s*day/i);return l?Math.max(1,parseInt(l[1],10)):1}
function DL(t){return Math.ceil((new Date(t).getTime()-Date.now())/864e5)}
function HM(t){return String(t??"").slice(0,5)}
function WD(t){return String(t??"").split(",").map(a=>a.trim()).filter(Boolean).map(a=>a.charAt(0).toUpperCase()+a.slice(1).toLowerCase()).join(", ")}
function PS(t){if(t.status===5)return{label:"Awaiting payment",tone:"warning",live:!0};if(t.status===1){const a=DL(t.validTo);if(a<0)return{label:F[3]??"Expired",tone:"neutral",live:!1};return a<=SOON&&!t.isPayLater?{label:"Expiring soon",tone:"warning",live:!0}:{label:"Active",tone:"success",live:!0}}return{label:F[t.status]??"—",tone:t.status===4?"danger":t.status===2?"info":"neutral",live:!1}}
function UD(t,a){return t.status===2?a:0} function RGdesc(t){return String(t??"").replace(/\s*[-\u2013\u2014]\s*the best per-day rate/i,"").replace(/\bconsecutive\s+/gi,"").replace(/\s+at\s+\d+(?:\.\d+)?%\s*off/gi,"")}
function RGtodayIst(){return new Date(Date.now()+198e5).toISOString().slice(0,10)} function TODAY(){const t=new Date();return`${t.getFullYear()}-${String(t.getMonth()+1).padStart(2,"0")}-${String(t.getDate()).padStart(2,"0")}`}
function RF(t){return String(t?.validFrom??"").slice(0,10)>TODAY()}
function CXMSG(t){if(!t)return"";const n=`${t.planName} (${t.passNumber})`;return RF(t)?`${n} starts on ${f(t.validFrom)}. Cancelling now refunds ${y(t.totalAmount)} to your wallet. This cannot be undone.`:`${n} has already started, so cancelling refunds nothing. This cannot be undone.`}
function Office({office:t}){if(!t)return null;const a=[t.addressLine1,t.addressLine2,t.city,t.state,t.postalCode].map(d=>(d||"").trim()).filter(Boolean).join(", "),l=t.workingHoursStart&&t.workingHoursEnd?`${HM(t.workingHoursStart)} – ${HM(t.workingHoursEnd)}`:null;return s.jsx(b,{children:s.jsxs("div",{style:{display:"flex",alignItems:"center",gap:"var(--space-3)",flexWrap:"wrap"},children:[s.jsx(S,{size:20,color:"var(--regalis-gold-dark)","aria-hidden":!0}),s.jsxs("div",{style:{minWidth:0},children:[s.jsx("div",{style:{fontWeight:700},children:t.locationName}),s.jsxs("div",{style:MUTED,children:[a||"Address on request",l?` · ${l}`:"",t.workingDays?` · ${WD(t.workingDays)}`:""]})]})]})})}
function PassCard({pass:t,onUse:a,onReceipt:l,onCancel:cc}){const d=PS(t),n=CR(t),h=UD(t,n),i=t.passType===1,o=i?n-h:0;return s.jsxs("div",{className:"choice-card",style:{cursor:"default",opacity:d.live?1:.62},children:[s.jsxs("div",{style:{display:"flex",alignItems:"flex-start",justifyContent:"space-between",gap:"var(--space-2)"},children:[s.jsx("div",{className:"choice-card__title",children:t.planName}),s.jsx("div",{style:{flex:"none"},children:s.jsx(z,{tone:d.tone,children:d.label})})]}),s.jsx("div",{className:"choice-card__meta",children:t.passNumber}),s.jsxs("div",{className:"summary-rows",style:{marginTop:"var(--space-3)"},children:[s.jsxs("div",{children:[s.jsx("span",{children:"Purchase date"}),s.jsx("strong",{children:f(t.purchaseUtc)})]}),s.jsxs("div",{children:[s.jsx("span",{children:"Due date"}),s.jsx("strong",{children:f(t.validTo)})]}),t.workspaceName?s.jsxs("div",{children:[s.jsx("span",{children:"Desk"}),s.jsx("strong",{children:t.workspaceCode?`${t.workspaceName} (${t.workspaceCode})`:t.workspaceName})]}):null]}),t.status!==4?(!t.isPayLater||(t.amountPaid??0)>=t.totalAmount?s.jsx("div",{style:{marginTop:"var(--space-2)"},children:s.jsx("span",{className:"pay-tag pay-tag--paid",children:"PAID"})}):s.jsxs("div",{style:{marginTop:"var(--space-2)"},children:[s.jsx("span",{className:"pay-tag pay-tag--due",children:"TO PAY"}),d.live?s.jsx("div",{style:{marginTop:2,fontSize:"var(--font-size-xs)",fontWeight:600,color:"var(--color-warning)"},children:`${y(t.totalAmount-(t.amountPaid??0))} due at the front desk — the pass becomes active once it is paid`}):null]})):null,s.jsxs("div",{style:{marginTop:"var(--space-3)",display:"flex",gap:"var(--space-2)",flexWrap:"wrap"},children:[s.jsx(g,{size:"sm",variant:"outline",onClick:()=>l(t),children:"View receipt"}),d.live&&cc?s.jsx(g,{size:"sm",variant:"ghost",onClick:()=>cc(t),children:"Cancel"}):null,d.live&&!RF(t)?s.jsx("span",{style:{...MUTED,alignSelf:"center"},children:"Started — cancelling now refunds nothing."}):null,!d.live&&t.status===3&&i?s.jsx("span",{style:{...MUTED,alignSelf:"center"},children:"Unused credits forfeited at expiry"}):null]})]})}
function PassGroup({title:t,passes:a,note:l,empty:o,onUse:d,onReceipt:n,onCancel:cg}){return s.jsxs("div",{children:[s.jsxs("div",{style:{display:"flex",alignItems:"center",gap:"var(--space-2)",marginBottom:"var(--space-2)"},children:[s.jsx("h3",{style:{fontFamily:"var(--font-display)",fontSize:"var(--font-size-md)",fontWeight:700,margin:0},children:t}),s.jsx(z,{tone:"neutral",children:a.length})]}),a.length&&l?s.jsx("div",{style:{...MUTED,marginBottom:"var(--space-3)"},children:l}):null,a.length?s.jsx("div",{className:"choice-grid",children:a.map(h=>s.jsx(PassCard,{pass:h,onUse:d,onReceipt:n,onCancel:cg},h.customerPassId))}):s.jsx("div",{style:MUTED,children:o})]})}
function k({reloadKey:t=0,onBuyMore:a,onChanged:oc}={}){const l=v(),d=U0(),[i,o]=r.useState(null),[c,e]=r.useState(!0),[j,p]=r.useState(null),[CXL,setCXL]=r.useState(null),m=r.useCallback(async()=>{e(!0);try{o(await x.my({page:1,pageSize:100}))}catch(u){l.error(u instanceof w?u.message:"Failed to load passes.")}finally{e(!1)}},[t]);r.useEffect(()=>{m()},[m]);const doCancel=async()=>{if(!CXL)return;try{const rf=RF(CXL);await x.cancel(CXL.customerPassId);l.success(rf?`${CXL.passNumber} cancelled — ${y(CXL.totalAmount)} refunded to your wallet.`:`${CXL.passNumber} cancelled.`);await m();oc?.()}catch(u){l.error(u instanceof w&&u.status===403?"Your account cannot cancel passes yet. Please ask the front desk to cancel this one.":u instanceof w?u.message:"Could not cancel this pass.")}};const C=i?.items??[],BY=(u,P)=>new Date(u.validTo)-new Date(P.validTo),CUR=C.filter(u=>PS(u).live).sort(BY),CAN=C.filter(u=>!PS(u).live&&u.status===4).sort((u,P)=>BY(P,u)),FIN=C.filter(u=>!PS(u).live&&u.status!==4).sort((u,P)=>BY(P,u)),O=C.filter(u=>u.passType===1&&PS(u).live&&u.status!==5),R=O.reduce((u,P)=>u+(CR(P)-UD(P,CR(P))),0),V=O.length?O.slice().sort((u,P)=>new Date(u.validTo)-new Date(P.validTo))[0]:null;return s.jsxs(s.Fragment,{children:[c&&!i?s.jsx(I,{center:!0}):C.length===0?s.jsx(b,{children:s.jsxs("div",{children:[s.jsx("p",{style:{color:"var(--text-secondary)"},children:"You have not bought a pass yet. A day pass runs from the start date you pick."}),a?s.jsx("div",{style:{marginTop:"var(--space-3)"},children:s.jsx(g,{size:"sm",onClick:a,children:"Buy a day pass"})}):null]})}):s.jsxs(s.Fragment,{children:[s.jsxs("div",{style:{display:"flex",flexDirection:"column",gap:"var(--space-5)"},children:[s.jsx(PassGroup,{title:"Current",passes:CUR,empty:"Nothing active right now.",onUse:p,onReceipt:()=>d("/invoices"),onCancel:setCXL}),s.jsx(PassGroup,{title:"Cancelled",passes:CAN,empty:"No cancelled passes.",onUse:p,onReceipt:()=>d("/invoices")}),s.jsx(PassGroup,{title:"Completed",passes:FIN,note:"Used up, or past their validity date.",empty:"Nothing here yet — a pass moves down once its credits run out or its validity date passes.",onUse:p,onReceipt:()=>d("/invoices")})]}),(i?.totalCount??0)>C.length?s.jsxs("div",{style:{...MUTED,marginTop:"var(--space-3)",textAlign:"right"},children:["Showing your ",C.length," most recent passes of ",i.totalCount,"."]}):null]}),s.jsx(CD,{open:CXL!==null,title:"Cancel this pass?",danger:!0,confirmLabel:"Cancel pass",message:CXMSG(CXL),onConfirm:doCancel,onClose:()=>setCXL(null)}),s.jsx(N,{open:j!==null,title:j?.passType===1?"Use a day credit":`Access — ${j?.passNumber??""}`,onClose:()=>p(null),children:s.jsxs("div",{style:{textAlign:"center",padding:"var(--space-4) 0"},children:[s.jsx(S,{size:44,color:"var(--regalis-gold-dark)"}),s.jsxs("p",{style:{marginTop:"var(--space-3)",color:"var(--text-secondary)"},children:["Show ",s.jsx("strong",{children:j?.passNumber})," at the desk to check in for today. One credit is deducted on check-in, not now."]}),s.jsxs("p",{style:{marginTop:"var(--space-2)",...MUTED},children:["Your QR access pass lives under ",s.jsx("strong",{children:"My QR / Access"}),", which opens with the access-control module."]})]})})]})}
/* ── Seat waiting list (13 Nov 2026, kit deploy/admin-customer) ───────────────
   When the first visit date has no free desk, the member can join the waiting list
   for that date. The API checks the date every minute and tells everyone waiting
   (notification + email) when a desk frees up; nothing is held, the first to buy
   gets it. "My waiting list" above the tabs lists open entries with Remove. */
function RGwlRefresh(){window.dispatchEvent(new Event("regalis:waitlist"))}
function RGwlUse(){const[mine,setMine]=r.useState(null);r.useEffect(()=>{let dead=!1;const load=()=>RGunwrap(RGhttp.get("/waitlist/my")).then(x=>{dead||setMine(Array.isArray(x)?x:[])}).catch(ERR=>{dead||setMine(ERR instanceof w&&ERR.status===404?null:[])});load();window.addEventListener("regalis:waitlist",load);return()=>{dead=!0,window.removeEventListener("regalis:waitlist",load)}},[]);return mine}
function RGWaitJoin({date:dt,location:lc,plan:pl}){const toast=v(),mine=RGwlUse(),[busy,setBusy]=r.useState(!1);if(mine===null)return null;const entry=mine.find(e=>String(e.waitDate).slice(0,10)===dt&&(!lc||e.locationId===lc.locationId));if(entry)return s.jsx("div",{style:{marginTop:"var(--space-2)",fontSize:"var(--font-size-sm)",color:"var(--regalis-gold-dark)",fontWeight:600},children:`You are on the waiting list for this date (#${entry.position} in line). We will tell you by notification and email if a desk frees up.`});const join=async()=>{setBusy(!0);try{const e=await RGunwrap(RGhttp.post("/waitlist",{waitDate:dt,locationId:lc?.locationId,passPlanId:pl?.passPlanId}));toast.success(`You are on the waiting list for ${f(e.waitDate)} (#${e.position} in line).`);RGwlRefresh()}catch(e){toast.error(e instanceof w?e.message:"Could not join the waiting list.");RGwlRefresh()}finally{setBusy(!1)}};return s.jsxs("div",{className:"rg-wl-join",style:{marginTop:"var(--space-2)",display:"flex",alignItems:"center",gap:"var(--space-3)",flexWrap:"wrap"},children:[s.jsx(g,{size:"sm",variant:"outline",loading:busy,onClick:join,children:"Join the waiting list"}),s.jsx("span",{style:{...MUTED,flex:"1 1 220px"},children:"We will tell you by notification and email if a desk frees up. No desk is held — the first member to buy gets it."})]})}
function RGMyWaitlist(){const toast=v(),mine=RGwlUse(),[rm,setRm]=r.useState(null);if(!mine||mine.length===0)return null;const doRemove=async()=>{const e=rm;setRm(null);try{await RGunwrap(RGhttp.post(`/waitlist/my/${e.seatWaitlistId}/remove`));toast.success(`Removed from the waiting list for ${f(e.waitDate)}.`)}catch(x){toast.error(x instanceof w?x.message:"Could not remove the entry.")}finally{RGwlRefresh()}};return s.jsxs("div",{style:{marginBottom:"var(--space-4)"},children:[s.jsx(b,{title:"My waiting list",children:s.jsxs("div",{className:"form-stack",children:[s.jsx("p",{style:{...MUTED,margin:0},children:"Dates with no free desk that you are waiting for. We tell you by notification and email when a desk frees up; entries close by themselves when you buy a pass for the date or the date passes."}),s.jsx("div",{className:"rg-wl-list",style:{display:"grid",gap:"var(--space-2)"},children:mine.map(e=>s.jsxs("div",{style:{display:"flex",alignItems:"center",justifyContent:"space-between",gap:"var(--space-3)",flexWrap:"wrap",padding:"var(--space-2) var(--space-3)",border:"1px solid var(--border-subtle)",borderRadius:"var(--radius-md)"},children:[s.jsxs("div",{children:[s.jsx("div",{style:{fontWeight:700},children:f(e.waitDate)}),s.jsx("div",{style:MUTED,children:[e.locationName,e.position?`#${e.position} in line`:null,e.isSeatFree?"A desk is free now — buy your pass":null].filter(Boolean).join(" · ")})]}),s.jsxs("div",{style:{display:"flex",gap:"var(--space-2)",alignItems:"center"},children:[e.isSeatFree?s.jsx(z,{tone:"success",children:"Desk free"}):s.jsx(z,{tone:"warning",children:"Waiting"}),s.jsx(g,{size:"sm",variant:"ghost",onClick:()=>setRm(e),children:"Remove"})]})]},e.seatWaitlistId))})]})}),s.jsx(CD,{open:rm!==null,title:"Leave the waiting list?",danger:!0,confirmLabel:"Remove",message:rm?`You will no longer be told when a desk frees up on ${f(rm.waitDate)}.`:"",onConfirm:doRemove,onClose:()=>setRm(null)})]})}
function Z({passType:t=1}){const a=v(),l=U0(),[d,n]=r.useState(t),[RGpl,RGsetPl]=r.useState(null),[h,i]=r.useState(null),[o,c]=r.useState(null),[e,j]=r.useState(!1),[p,m]=r.useState(0),[C,O]=r.useState(0),[R,V]=r.useState(null),[u,P]=r.useState(null),[K,Y]=r.useState(()=>{try{const q=new URLSearchParams(window.location.search).get("date");return q&&/^\d{4}-\d{2}-\d{2}$/.test(q)?q:""}catch{return""}}),[G,q]=r.useState(null),[RGdesk,RGsetDesk]=r.useState(null),[RGav,RGsetAv]=r.useState({status:"idle"}),[RGdesks,RGsetDesks]=r.useState(null),[RGpick,RGsetPick]=r.useState(null),H=r.useRef(null);r.useEffect(()=>{n(t)},[t]),r.useEffect(()=>{let X=!1;return i(null),c(null),j(!1),x.activePlans(d).then(M=>{X||i(M)}).catch(()=>{X||(j(!0),a.error("Failed to load plans."))}),()=>{X=!0}},[d,p]),r.useEffect(()=>{RGwsTypes.list().then(M=>{const Q=Array.isArray(M)?M:M?.items??[];const J=Q.find(oe=>String(oe.typeCode).toUpperCase()==="DESK");RGsetDesk(J?J.workspaceTypeId:null)}).catch(()=>{}),_.me().then(V).catch(()=>{}),L0.list({}).then(M=>{const Q=Array.isArray(M)?M:M?.items??[];P(Q.find(J=>J.isDefault&&J.isActive)??Q.find(J=>J.isActive)??Q[0]??null)}).catch(()=>{})},[]);r.useEffect(()=>{if(d!==1||!o||!K||!u||!RGdesk){RGsetAv({status:"idle"});return}if(K<RGtodayIst()){RGsetAv({status:"past"});return}let dead=!1;RGsetAv({status:"checking"});RGdayCapacity(u.locationId,RGdesk,K).then(CAP=>{if(dead)return;if(CAP){if(CAP.isClosed){RGsetAv({status:"closed"});return}RGsetAv({status:CAP.free>0?"ok":"full",cap:CAP});return}return RGavail.slots(u.locationId,RGdesk,K).then(M=>{if(dead)return;const Q=Array.isArray(M)?M:[];if(Q.length===0){RGsetAv({status:"closed"});return}RGsetAv(Q.some(J=>J.isAvailable)?{status:"ok"}:{status:"full"})})}).catch(()=>{if(!dead)RGsetAv({status:"error"})});return()=>{dead=!0}},[d,o,K,u,RGdesk]);r.useEffect(()=>{if(d!==1||!o||!K||!u){RGsetDesks(null);RGsetPick(null);return}let dead=!1;RGsetPick(null);RGunwrap(RGhttp.get("/passes/desk-options",{params:{locationId:u.locationId,passPlanId:o.passPlanId,date:K}})).then(L=>{if(!dead)RGsetDesks(Array.isArray(L)&&L.length?L:null)}).catch(()=>{if(!dead)RGsetDesks(null)});return()=>{dead=!0}},[d,o,K,u]);const[RGopts,RGsetOpts]=r.useState(null),[RGoffer,RGsetOffer]=r.useState(null);r.useEffect(()=>{if(d!==1){RGsetOpts(null);return}let dead=!1;RGunwrap(RGhttp.get("/passes/purchase-options",{params:{type:1}})).then(M=>{dead||RGsetOpts(M??null)}).catch(()=>{dead||RGsetOpts(null)});return()=>{dead=!0}},[d,p,C]);r.useEffect(()=>{if(d!==1){RGsetPl(null);return}let dead=!1;RGunwrap(RGhttp.get("/passes/pay-later")).then(M=>{dead||RGsetPl(M??null)}).catch(()=>{dead||RGsetPl(null)});return()=>{dead=!0}},[d,C]);const RGcur=RGopts?.current??null,RGopt=o&&RGopts?RGopts.plans?.find(M=>M.passPlanId===o.passPlanId)??null:null,RGtotal=RGoffer?RGoffer.total:RGopt?RGopt.totalAmount:o?.totalAmount;r.useEffect(()=>{RGopt?.isUpgrade&&RGopt.startsOn&&Y(String(RGopt.startsOn).slice(0,10))},[RGopt?.passPlanId,RGopt?.isUpgrade,RGopt?.startsOn]);const RGfull=d===1&&K!==""&&RGav.status==="full",RGpast=K!==""&&K<RGtodayIst(),RGready=!RGpast&&(!(d===1)||(K!==""&&RGav.status==="ok"))&&!(RGopt&&!RGopt.allowed)&&(!RGdesks||!!RGpick);const W=B[d]??"Passes",ee=d===1,te=o?CR(o):0,ae=o?(o.price??0)/Math.max(1,te):0,se=R!==null&&o!==null&&R.balance>=(RGtotal??o.totalAmount),ne=()=>H.current?.scrollIntoView({behavior:"smooth",block:"start"}),re=async X=>{if(!o)return;if(RGpast){a.error("That date has passed. Pick today or a later date.");return}if(ee&&!K){a.error("Pick your first visit date before paying.");return}if(ee&&RGav.status!=="ok"){a.error("We need a free desk on your first visit date before you can pay.");return}if(ee&&RGdesks&&!RGpick){a.error("Pick the desk your pass should hold before you pay.");return}q(X);const M=K||new Date().toISOString().slice(0,10);try{if(X==="paylater"){const Q=await x.purchase({passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"paylater",offerIds:RGoffer?RGoffer.offerIds:null,couponCode:RGoffer?RGoffer.couponCode:null});a.success(`Pass ${Q.pass.passNumber} reserved — it becomes active once you pay ${y(Q.pass.totalAmount)} at the front desk.`)}else if(X==="wallet"){const Q=await x.purchase({passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"wallet",offerIds:RGoffer?RGoffer.offerIds:null,couponCode:RGoffer?RGoffer.couponCode:null});a.success(`Pass ${Q.pass.passNumber} activated.`)}else{const Q=await RGunwrap(RGhttp.post("/passes/order",{passPlanId:o.passPlanId,offerIds:RGoffer?RGoffer.offerIds:null,couponCode:RGoffer?RGoffer.couponCode:null})),J=await E.sandboxComplete(Q.gatewayOrderId),oe=await x.purchase({passPlanId:o.passPlanId,validFrom:M,workspaceId:RGpick?RGpick.workspaceId:null,paymentMethod:"gateway",gatewayOrderId:Q.gatewayOrderId,gatewayPaymentId:J.gatewayPaymentId,gatewaySignature:J.gatewaySignature});a.success(`Pass ${oe.pass.passNumber} activated.`)}c(null),Y(""),O(Q=>Q+1),_.me().then(V).catch(()=>{}),l("/passes/my")}catch(Q){a.error(Q instanceof w?Q.message:"Purchase failed.")}finally{q(null)}};return s.jsxs(s.Fragment,{children:[s.jsx(A,{title:"Book Pass"}),s.jsx(RGofferStrip,{module:d===1?"pass":"membership",heading:"Pass offers"}),d===1?s.jsx(RGMyWaitlist,{}):null,s.jsx("div",{className:"passtabs",role:"tablist","aria-label":"Pass type",children:$.filter(X=>X.value===1).map(X=>{const MB=X.value===2;return s.jsxs("button",{type:"button",role:"tab","aria-selected":!MB&&d===X.value,className:`passtabs__tab${!MB&&d===X.value?" passtabs__tab--active":""}`,onClick:()=>MB?l("/membership"):n(X.value),children:[s.jsx(S,{size:15,"aria-hidden":!0})," ",MB?"Membership":X.label]},X.value)})}),s.jsxs("div",{ref:H,style:{marginTop:"var(--space-5)"},children:[s.jsx("h2",{style:{fontFamily:"var(--font-display)",fontSize:"var(--font-size-lg)",fontWeight:700,marginBottom:"var(--space-3)"},children:ee?"Buy day credits":`Buy a ${W.toLowerCase().replace(/es$/,"")}`}),ee&&RGcur?s.jsx("div",{style:{marginBottom:"var(--space-3)"},children:s.jsx(b,{children:s.jsxs("div",{style:{display:"flex",gap:"var(--space-3)",alignItems:"flex-start",flexWrap:"wrap"},children:[s.jsx("span",{style:{display:"inline-flex",alignItems:"center",justifyContent:"center",width:40,height:40,flex:"none",borderRadius:"var(--radius-full)",background:"rgb(var(--accent-rgb) / 14%)",color:"var(--accent-strong)"},children:s.jsx(S,{size:20})}),s.jsxs("div",{style:{flex:1,minWidth:220},children:[s.jsxs("div",{style:{fontWeight:700},children:["You're on ",RGcur.planName," (",RGcur.passNumber,") · ",RGcur.remainingDays," of ",RGcur.totalDays," day",RGcur.totalDays===1?"":"s"," left · valid until ",f(RGcur.validTo)]}),s.jsxs("div",{style:{...MUTED,marginTop:"var(--space-1)"},children:["One pass at a time: while it runs you can only upgrade to a bigger pack, and the unused ",RGprice(RGcur.unusedCredit)," comes off the price. The other packs open up when it ends."]})]})]})})}):null,s.jsxs("div",{children:[s.jsxs("div",{children:[h?h.length===0?s.jsx(b,{children:s.jsxs("p",{style:{color:"var(--text-secondary)"},children:["No ",W.toLowerCase()," plans are on sale right now. Please check back soon."]})}):s.jsx("div",{className:"choice-grid",children:h.map(X=>{const M=CR(X),Q=(X.price??0)/Math.max(1,M),J=o?.passPlanId===X.passPlanId,OPT=RGopts?.plans?.find(z2=>z2.passPlanId===X.passPlanId)??null,OWN=!!(OPT&&!OPT.allowed),BLK=OWN||RGfull;return s.jsxs("button",{type:"button",disabled:BLK,title:OWN?OPT.reason:RGfull?"Every desk is taken on "+f(K):void 0,className:`choice-card${J?" choice-card--selected":""}`,style:RGfull&&!OWN?{position:"relative",filter:"grayscale(1)",background:"var(--surface-inset)",boxShadow:"none"}:{position:"relative"},onClick:()=>c(X),children:[ee&&M===POP?s.jsx("div",{style:PILL,children:s.jsx(z,{tone:"gold",children:"Most Popular"})}):null,s.jsx("div",{className:"choice-card__title",children:X.planName}),ee?null:s.jsxs("div",{className:"choice-card__meta",children:[X.validityDays," day",X.validityDays>1?"s":""," validity"]}),X.description?s.jsx("div",{className:"choice-card__meta",children:RGdesc(X.description)}):null,s.jsx("div",{className:"choice-card__price",children:RGprice(X.price)}),OPT?.isUpgrade?s.jsxs("div",{style:{marginTop:"var(--space-2)",fontSize:"var(--font-size-xs)",fontWeight:700,color:"var(--regalis-gold-dark)"},children:["Upgrade · ",RGprice(OPT.taxableAmount)," after ",RGprice(OPT.credit)," credit"]}):BLK?s.jsx("div",{style:{marginTop:"var(--space-2)",fontSize:"var(--font-size-xs)",color:"var(--text-muted)"},children:OWN?"Not available while your current pass runs":"No desk free on "+f(K)}):null]},X.passPlanId)})}):e?s.jsx(b,{children:s.jsxs("div",{children:[s.jsx("p",{style:{color:"var(--text-secondary)"},children:"We could not load the plans just now."}),s.jsx("div",{style:{marginTop:"var(--space-3)"},children:s.jsx(g,{size:"sm",variant:"outline",onClick:()=>m(X=>X+1),children:"Try again"})})]})}):s.jsx(I,{center:!0}),o?s.jsx("div",{style:{marginTop:"var(--space-4)"},children:s.jsx(b,{title:ee?"First visit date":"Starts on",children:s.jsxs("div",{className:"form-stack",children:[s.jsx(D,{label:ee?"First visit date":"Starts on",type:"date",disabled:!!RGopt?.isUpgrade,required:ee,value:K,hint:RGpast?(ee?void 0:"This date has passed. A pass can only start today or later."):ee?(Number(o.validityDays)===1?"Pick the day you will come in. We check a desk is free before you pay.":`The pass runs for ${o.validityDays} days from this date. We check a desk is free on day one before you pay.`):void 0,onChange:X=>Y(X.target.value)}),ee?RGavailPanel({date:K,state:RGav,plan:o,location:u,days:te}):null,ee&&K&&RGav.status==="full"?s.jsx(RGWaitJoin,{date:K,location:u,plan:o}):null,ee&&RGdesks?s.jsx(RGDeskPicker,{desks:RGdesks,pick:RGpick,onPick:RGsetPick}):null,ee?s.jsx("div",{style:MUTED,children:Number(o.validityDays)>1?`Covers ${o.validityDays} days from your start date.`:"Covers the single day you pick."}):null,s.jsxs("div",{className:"summary-rows",style:{marginTop:"var(--space-2)"},children:[RGopt?.isUpgrade?s.jsx("div",{style:{...MUTED,marginBottom:"var(--space-1)"},children:`Starts ${f(RGopt.startsOn)} and replaces ${RGcur?.passNumber??"your current pass"}; its ${RGcur?.remainingDays??0} unused day${(RGcur?.remainingDays??0)===1?"":"s"} are credited below.`}):null,s.jsxs("div",{children:[s.jsx("span",{children:"Price"}),s.jsx("span",{children:RGprice(RGopt?RGopt.price:o.price)})]}),RGopt?.isUpgrade?s.jsxs("div",{children:[s.jsx("span",{children:`Less unused days of ${RGcur?.passNumber??"current pass"}`}),s.jsxs("span",{children:["− ",RGprice(RGopt.credit)]})]}):null,RGopt?.isUpgrade?s.jsxs("div",{children:[s.jsx("span",{children:"Taxable amount"}),s.jsx("span",{children:RGprice(RGopt.taxableAmount)})]}):null,RGoffer?s.jsxs("div",{"data-rg":"pass-discount-row",children:[s.jsx("span",{children:(RGoffer.couponCode?"Coupon":"Offer")+" discount (before GST)"}),s.jsxs("span",{style:{color:"var(--color-success)"},children:["− ",RGprice(RGoffer.discount)]})]}):null,s.jsxs("div",{children:[s.jsx("span",{children:"CGST + SGST"}),s.jsx("span",{children:RGprice(RGoffer?Math.round((RGoffer.total-((RGopt?RGopt.taxableAmount:o.price)-RGoffer.discount))*100)/100:RGopt?RGopt.cgstAmount+RGopt.sgstAmount:(o.totalAmount??o.price)-o.price)})]}),s.jsxs("div",{className:"summary-total",children:[s.jsx("span",{children:"Total"}),s.jsx("span",{children:RGoffer?s.jsxs("span",{children:[s.jsx("span",{className:"of-strike",children:RGprice(RGopt?RGopt.totalAmount:o.totalAmount??o.price)}),RGprice(RGoffer.total)]}):RGprice(RGopt?RGopt.totalAmount:o.totalAmount??o.price)})]})]})]})})}):null]}),o?s.jsxs("div",{style:{marginTop:"var(--space-4)"},children:[s.jsx(RGofferPicker,{module:d===1?"pass":"membership",passPlanId:o.passPlanId,disabled:G!==null,onChange:RGsetOffer}),s.jsxs("div",{className:"pay-options",children:[s.jsxs(g,{variant:se?"primary":"outline",disabled:!se||G!==null||!RGready,loading:G==="wallet",onClick:()=>re("wallet"),children:["Wallet ",R&&`(${y(R.balance)})`]}),(window.__REGALIS_ONLINE_PAY__!==false)&&s.jsxs(g,{disabled:G!==null||!RGready,loading:G==="gateway",onClick:()=>re("gateway"),children:["Pay online ",y(RGtotal??o.totalAmount)]}),RGpl?.available&&(RGpl.allowedKinds||[]).includes("DayPass")&&s.jsx(g,{disabled:G!==null||!RGready,loading:G==="paylater",onClick:()=>re("paylater"),children:"Pay later at the front desk"})]}),RGpl?.available&&(RGpl.allowedKinds||[]).includes("DayPass")?s.jsx("div",{style:MUTED,children:"Pay later reserves it now. Pay at the front desk in cash, UPI or card — the pass becomes active once it is paid. Unpaid by the end of the first day, it is released."}):null,!(window.__REGALIS_ONLINE_PAY__!==false)&&R&&!se?s.jsx("div",{style:MUTED,children:"Your wallet doesn't cover this pass — add money at the front desk (cash, UPI or card), then pay from your wallet."}):null,ee?s.jsx("div",{style:MUTED,children:"Credits are deducted when you check in at the office, not when you buy."}):null]}):null]})]}),s.jsx("div",{style:{marginTop:"var(--space-4)"},children:s.jsx(b,{children:s.jsxs("div",{style:{display:"flex",alignItems:"center",justifyContent:"space-between",gap:"var(--space-3)",flexWrap:"wrap"},children:[s.jsx("span",{style:{color:"var(--text-secondary)",fontSize:"var(--font-size-sm)"},children:"Passes you have bought are listed under My Passes."}),s.jsx(g,{size:"sm",variant:"outline",onClick:()=>l("/passes/my"),children:"Open My Passes"})]})})})]})}
function J(){const nav=U0();return s.jsxs(s.Fragment,{children:[s.jsx(A,{title:"My Passes",description:"Day and monthly passes you have purchased.",actions:s.jsx(g,{size:"sm",onClick:()=>nav("/passes"),children:"Buy a pass"})}),s.jsx(k,{onBuyMore:()=>nav("/passes")})]})}
export{k as MyPassesCard,J as MyPassesPage,Z as PassPlansPage};
