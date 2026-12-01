import{l as h,r as t,j as e,g as n,a3 as u,a8 as WS,y as WT,a9 as PAY,R as UP,m as UIS,D as RGun,E as RGhttp}from"./index-DI5X4c9f.js";
import{b as BK}from"./bookings-DrKATIWm.js";
import{d as x}from"./reports-CNtuzowc.js";
import{C as o}from"./Card-CNXipofE.js";
import{E as p}from"./EmptyState-B4UbbVj4.js";
import{g as j}from"./greeting-JECElu04.js";
import{a as HM}from"./formatters-DFe5xCRi.js";
import{computeAvailability as CALC,istDate as ISTD}from"./availability-Bq7nK2xR.js";

/* Card presentation is derived from the server's own label, so a card the API
   adds later still lands with a sensible icon and period chip instead of
   needing a contract change (DashboardCard is "generic on purpose"). */
const ICONS=[[/booking/i,"CalendarDays"],[/occupanc/i,"LayoutGrid"],[/check/i,"ShieldCheck"],
  [/revenue.*month/i,"BarChart3"],[/revenue/i,"IndianRupee"],[/member/i,"CalendarRange"],
  [/pass/i,"Ticket"],[/ticket/i,"LifeBuoy"],[/customer/i,"UsersRound"],
  [/housekeep|maintenance/i,"Sparkles"]];
const MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function iconFor(l){for(const[re,nm]of ICONS)if(re.test(l))return nm;return"LayoutGrid"}
function badgeFor(l){
  if(/this month/i.test(l))return MON[new Date().getMonth()];
  if(/\bnow\b/i.test(l))return"Now";
  if(/today/i.test(l))return"Today";
  if(/^\s*active/i.test(l))return"Active";
  if(/^\s*open/i.test(l))return"Open";
  if(/^\s*total revenue/i.test(l))return"All time";
  if(/customer/i.test(l))return"Total";
  return null
}
/* The period already sits in the chip, so it is not repeated in the label
   ("Bookings Today" with a Today chip reads as "Bookings"). */
function shortLabel(l){return l.replace(/\s*\btoday\b/i,"").trim()||l}
/* Card labels are built server-side in the reports payload, so the renames the
   admin portal wants are applied on the way out. */
function labelFor(l){return String(l??"")
  .replace(/housekeeping/ig,"Maintenance")
  .replace(/checked\s+in\s+now/ig,"Check in today")
  .replace(/\b[a-z]/g,c=>c.toUpperCase())}

const IST="Asia/Kolkata";
const ISTDAY=new Intl.DateTimeFormat("en-CA",{timeZone:IST,year:"numeric",month:"2-digit",day:"2-digit"});
function toUtc(v){return v instanceof Date?v:new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(v)?v:`${v}Z`)}
function istDate(v){return ISTDAY.format(toUtc(v))}
function plural(s){const v=String(s??"").trim();return!v||/s$/i.test(v)?v:`${v}s`}

/* Total revenue uses the same rule as the server's "Revenue today" and "Revenue
   this month" cards (DashboardService: every Success payment) with no date bound,
   so it can never read below them. The dashboard payload has no all-time figure,
   so it is summed off /payments?status=Success, which pages at 100. */
const PAYMENT_SUCCESS=2,MAX_PAYMENT_PAGES=100;
async function totalRevenue(){
  let page=1,sum=0,capped=!1;
  for(;;){
    const r=await PAY.list({status:PAYMENT_SUCCESS,page,pageSize:100});
    for(const p of r?.items??[])sum+=Number(p.amount)||0;
    if(!r?.hasNext)break;
    if(page>=MAX_PAYMENT_PAGES){capped=!0;break}
    page+=1
  }
  return{sum,capped}
}
const INR=new Intl.NumberFormat("en-IN",{maximumFractionDigits:0});

function Stat({card:c}){
  const L=labelFor(c.label),I=u(iconFor(L)),b=badgeFor(L);
  const body=e.jsxs(e.Fragment,{children:[
    e.jsxs("div",{className:"stat-card__top",children:[
      e.jsx("span",{className:"stat-card__icon",children:e.jsx(I,{size:17})}),
      b&&e.jsx("span",{className:"stat-card__badge",children:b})
    ]}),
    e.jsx("div",{className:"stat-card__value",children:c.value}),
    e.jsx("div",{className:"stat-card__label",children:shortLabel(L)}),
    c.hint&&e.jsx("div",{className:"stat-card__hint",children:c.hint})
  ]});
  return c.route
    ?e.jsx(n,{to:c.route,className:"stat-card",children:body})
    :e.jsx("div",{className:"stat-card stat-card--flat",children:body})
}

/* expiring-bookings kit (1 Dec 2026): "Expiring Bookings" replaces "Workspace Availability".
   The server (GET /dashboard/expiring-bookings) picks the rows: monthly Desk / Cabin bookings and Virtual
   Office terms whose last day is today .. today + window (IST), soonest first, with days left and a level.
   Window and badge thresholds are server settings (Dashboard.ExpiringBookings*: 30, 7, 2 days);
   EXPIRING_DAYS = null keeps the server's window. EXPIRING_ROWS is how many rows the card shows. */
const EXPIRING_ROWS=6,EXPIRING_DAYS=null;
const EXPDAY=new Intl.DateTimeFormat("en-IN",{timeZone:"UTC",day:"2-digit",month:"short",year:"numeric"});
function expiryDay(d){const[y,m,x]=String(d??"").slice(0,10).split("-").map(Number);return y?EXPDAY.format(new Date(Date.UTC(y,m-1,x))):""}
function expiryBadge(daysLeft,level){
  const n=Number(daysLeft)||0;
  return{label:n<=0?"Ends today":n===1?"1 day left":`${n} days left`,tone:level==="danger"?"danger":level==="warning"?"warning":"neutral"}
}
function expiryLink(r){return r.kind==="Booking"?`/admin/bookings?booking=${r.id}`:"/admin/passes/monthly"}
function Expiring({data:d}){
  if(d.error)return e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Expiring bookings could not be loaded."});
  const rows=d.items??[];
  if(rows.length===0)return e.jsx(p,{title:`No bookings expire in the next ${d.windowDays??30} days`,description:"Monthly desk and cabin bookings and Virtual Office terms appear here as their end date nears."});
  return e.jsxs(e.Fragment,{children:[
    e.jsx("div",{className:"booking-list","data-testid":"expiring-list",children:rows.map(r=>{
      const b=expiryBadge(r.daysLeft,r.level);
      return e.jsxs(n,{to:expiryLink(r),className:"booking-row","data-testid":"expiring-row",children:[
        e.jsxs("div",{style:{minWidth:0},children:[
          e.jsx("div",{className:"booking-row__who",children:r.customerName}),
          e.jsx("div",{className:"booking-row__what",children:[r.reference,r.workspaceTypeName,r.spaceName].filter(Boolean).join(" · ")}),
          e.jsx("div",{className:"booking-row__what",children:`Starts ${expiryDay(r.startDate)} · Expires ${expiryDay(r.expiryDate)}`})
        ]}),
        e.jsx("span",{className:`badge badge--${b.tone}`,style:{flexShrink:0,whiteSpace:"nowrap"},"data-level":r.level,children:b.label})
      ]},`${r.kind}-${r.id}`)
    })}),
    d.totalCount>rows.length&&e.jsx("p",{className:"stat-card__hint",style:{margin:"var(--space-3) 0 0"},children:`Showing ${rows.length} of ${d.totalCount} expiring in the next ${d.windowDays} days`})
  ]})
}

function _(){
  const{user:l,roles:c}=h();
  const[r,m]=t.useState(null);
  const[today,setToday]=t.useState(null);
  const[expiring,setExpiring]=t.useState(null);
  const canSeeTerms=[UP("BOOKING.VIEW"),UP("PASS.VIEW")].some(Boolean);
  const[total,setTotal]=t.useState(null);
  const canSeePayments=UP("PAYMENT.VIEW");

  /* The location picked in the admin top bar (13 Nov 2026): the server narrows the
     location-bound cards; today's list and the availability card are narrowed here. */
  const loc=UIS(s=>s.locationId);
  t.useEffect(()=>{x.admin(loc!=null?{locationId:loc}:void 0).then(m).catch(()=>{})},[loc]);
  t.useEffect(()=>{
    if(!canSeePayments)return;
    let dead=!1;
    totalRevenue().then(v=>{dead||setTotal(v)}).catch(()=>{});
    return()=>{dead=!0}
  },[canSeePayments]);

  /* The total sits right after "Revenue this month"; until it loads, or for a
     role without PAYMENT.VIEW, the grid is exactly what the server sent. */
  const cards=r?(()=>{
    if(!total)return r.cards;
    const card={key:"revenue-total",label:"Total revenue",value:`₹ ${INR.format(total.sum)}`,
      hint:total.capped?`First ${MAX_PAYMENT_PAGES*100} payments`:"All successful payments",route:"/admin/payments"};
    const at=r.cards.findIndex(s=>s.key==="revenue-month");
    return at<0?[...r.cards,card]:[...r.cards.slice(0,at+1),card,...r.cards.slice(at+1)]
  })():null;

  /* Today's bookings: the list endpoint takes no date filter, so a page is
     pulled and narrowed on the IST calendar day the front desk works to. */
  t.useEffect(()=>{
    let dead=!1;
    /* Bookings, workspaces and types are fetched together because the
       availability card needs all three: a workspace row carries
       workspaceTypeId but no typeName (the label lives on /workspace-types,
       which is how WorkspacesPage resolves it too), and "occupied" is read off
       the bookings, not off the workspace's own status flag - that flag is a
       staff marker and never moves when a customer books. */
    /* Today's bookings come filtered by the server (From/To), not by pulling a
       page and narrowing it here -- page 1 of 100 could miss today's rows once
       the table grows. Yesterday is included so a booking that runs through
       midnight still counts for today. */
    const k=ISTD(new Date()),
      y=ISTD(new Date(Date.now()-864e5));
    /* expiring-bookings kit: the availability card is gone, so only the bookings are fetched here. */
    BK.list({page:1,pageSize:200,from:y,to:k,locationId:loc??void 0}).then(bres=>{
      if(dead)return;
      const bookings=bres?.items??(Array.isArray(bres)?bres:[]);
      setToday(bookings.filter(b=>ISTD(b.startUtc)===k).sort((a,b)=>toUtc(a.startUtc)-toUtc(b.startUtc)))
    }).catch(()=>{if(!dead)setToday([])});
    return()=>{dead=!0}
  },[loc]);

  /* expiring-bookings kit: the Expiring Bookings card, for the location picked in the top bar. */
  t.useEffect(()=>{
    let dead=!1;
    setExpiring(null);
    RGun(RGhttp.get("/dashboard/expiring-bookings",{params:{locationId:loc??void 0,take:EXPIRING_ROWS,days:EXPIRING_DAYS??void 0}}))
      .then(v=>{dead||setExpiring(v??{items:[],totalCount:0})})
      .catch(()=>{dead||setExpiring({error:!0})});
    return()=>{dead=!0}
  },[loc]);

  return e.jsxs(e.Fragment,{children:[
    e.jsxs(o,{className:"dash-hello",children:[
      e.jsxs("h2",{style:{fontSize:"var(--font-size-xl)",fontWeight:800},children:[labelFor(j()),", ",l?.fullName??"Administrator"," ",e.jsx("span",{"aria-hidden":!0,children:"👋"})]}),
      e.jsxs("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-2)"},children:["Here's what's happening at Regalis WorkSpace today. Signed in as ",c.join(", ")||"no role assigned","."]}),UP("CRM.LEAD.CREATE")&&e.jsx(RGAddLead,{})
    ]}),

    cards&&e.jsx("div",{className:"stat-grid",children:cards.map(s=>e.jsx(Stat,{card:s},s.key))}),

    e.jsxs("div",{className:"home__columns",style:{marginTop:"var(--space-4)"},children:[
      e.jsx(o,{title:"Today's Bookings",actions:e.jsx(n,{to:"/admin/bookings",className:"dash-link",children:"View All"}),
        children:today===null?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Loading…"})
          :today.length===0?e.jsx(p,{title:"No bookings yet today",description:"New bookings appear here as they are made."})
          :e.jsx("div",{className:"booking-list",children:today.slice(0,6).map(b=>e.jsxs(n,{to:"/admin/bookings",className:"booking-row",children:[
            e.jsxs("div",{children:[
              e.jsx("div",{className:"booking-row__who",children:b.customerName}),
              e.jsxs("div",{className:"booking-row__what",children:[b.bookingNumber," · ",b.workspaceName]})
            ]}),
            e.jsxs("div",{className:"booking-row__when",children:[HM(b.startUtc)," – ",HM(b.endUtc)]})
          ]},b.bookingId))})}),
      e.jsx(o,{title:"Expiring Bookings",actions:e.jsx(n,{to:"/admin/bookings",className:"dash-link",children:"View All"}),
        children:!canSeeTerms?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Your role cannot view bookings or passes."})
          :expiring===null?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Loading…"})
          :e.jsx(Expiring,{data:expiring})})
    ]})
  ]})
}

/* crm kit: the front desk adds a lead from here without navigating two levels (CRM.LEAD.CREATE). */
function RGAddLead(){const[D,setD]=t.useState(null);return e.jsxs("div",{style:{marginTop:"var(--space-3)"},children:[e.jsx("button",{type:"button",className:"btn btn--primary btn--sm",onClick:()=>import("./CrmPages-CRM1.js").then(m=>setD(()=>m.AddLeadDialog)),children:"+ Add lead"}),D&&e.jsx(D,{onClose:()=>setD(null)})]})}
export{_ as AdminDashboardPage};
