/* saas-tenancy (1 Dec 2026): the tenant's own dashboard, /tenant/dashboard.

   Where a tenant admin lands after signing in. It answers the questions an
   operator asks first - how many members, how much of the space is in use,
   how much money came in, what is still owed - and nothing else: this is a
   reading page, not a console. Every operational screen (bookings, members,
   invoices) lives in the workspace portal.

   WHAT IT IS NOT ALLOWED TO DO is ask about a tenant. There is no tenant id
   in the request and no way to put one there. /api/tenant/dashboard takes the
   session for "who", the host name for "which workspace", and the database
   answers with the rows row-level security lets that tenant see;
   dbo.usp_TenantDashboard contains no WHERE TenantId at all. A session issued
   at one workspace and presented at another is answered "workspace not
   found", exactly like an address with nothing behind it.

   The session helpers come from TenantShared-TL1.js, so the storage key has
   one definition rather than one per page.

   ON THE NUMBERS. "Occupied" is a question about right now, answered from
   live bookings rather than MST_Workspace.Status, which is a maintenance flag
   nothing updates when a booking starts. "Revenue" is money actually taken -
   successful payments less refunds - and what was invoiced but not yet paid
   is reported beside it as outstanding rather than folded in, because an
   operator who confuses those two is the operator who runs out of cash. */
import{j as e,r,E as http,D as unwrap,A as ApiErr,a as useToast,p as Btn,G as Spinner,g as Link,u as useNavigate,N as Navigate}from"./index-DI5X4c9f.js";
import{codeOf,loadTenantSession,clearTenantSession}from"./TenantShared-TL1.js";

const PAGE={flex:"1 1 auto",width:"100%",maxWidth:1120,margin:"0 auto",padding:"28px 20px 56px"};
const BAR={display:"flex",flexWrap:"wrap",gap:"var(--space-4)",alignItems:"center",justifyContent:"space-between"};
const CARD={padding:"20px 22px 22px",borderRadius:"var(--radius-lg)",background:"var(--surface-card)",border:"1px solid var(--border-subtle)"};
const GRID=min=>({display:"grid",gap:"var(--space-4)",gridTemplateColumns:`repeat(auto-fit,minmax(${min}px,1fr))`,marginTop:"var(--space-5)"});
const MUTED={color:"var(--text-muted)",fontSize:"var(--font-size-xs)"};
const SECTION={margin:"0 0 var(--space-4)",fontSize:"var(--font-size-lg)"};
const BADGE=on=>({display:"inline-block",padding:"3px 10px",borderRadius:999,fontSize:"var(--font-size-xs)",fontWeight:700,letterSpacing:".06em",textTransform:"uppercase",background:on?"rgb(var(--accent-rgb) / 14%)":"var(--surface-hover)",color:"var(--text-secondary)"});

const money=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(Number(n)||0);
const num=n=>new Intl.NumberFormat("en-IN").format(Number(n)||0);
/* A null limit is unlimited and must stay distinguishable from zero: on a
   Premium tenant "0 allowed" would be the exact opposite of the truth. */
const cap=n=>n==null?"Unlimited":num(n);
const monthName=s=>{const d=new Date(`${s}-01T00:00:00Z`);
  return isNaN(d)?s:d.toLocaleString("en-IN",{month:"short",timeZone:"UTC"})};
/* "1 branch", "3 branches": a label reading "branch(es)" is a sign nobody
   looked at the page with one of them. */
const plural=(n,one,many)=>`${num(n)} ${Number(n)===1?one:many}`;
const dateStr=s=>{if(!s)return null;const d=new Date(s);
  return isNaN(d)?null:d.toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric"})};

/* ---- the pieces ------------------------------------------------------- */

/* A stat tile is not a chart: one number, its name above it, and the context
   that stops it being misread below it. The value wears a text token, never a
   data colour - the number is the subject, not a series. */
function Tile({label,value,sub,subTone}){
  return e.jsxs("div",{style:{...CARD,padding:"16px 18px 18px"},children:[
    e.jsx("div",{style:{...MUTED,fontWeight:600,letterSpacing:".04em",textTransform:"uppercase"},children:label}),
    e.jsx("div",{style:{marginTop:6,fontSize:"var(--font-size-2xl)",fontWeight:800,letterSpacing:"-.02em",
      color:"var(--text-primary)",lineHeight:1.1},children:value}),
    sub?e.jsx("div",{style:{...MUTED,marginTop:6,
      color:subTone==="critical"?"var(--status-critical)":"var(--text-muted)"},children:sub}):null]});
}

/* A horizontal meter for "how much of what we are allowed to use". The track
   is a surface, the fill is one hue, and the numbers are printed beside it -
   so the bar is a convenience and never the only way to read the value. */
function Meter({label,used,limit}){
  const pct=limit?Math.min(100,Math.round((used/limit)*100)):null;
  const hot=pct!=null&&pct>=90;
  return e.jsxs("div",{style:{marginTop:"var(--space-4)"},children:[
    e.jsxs("div",{style:{display:"flex",justifyContent:"space-between",gap:12,fontSize:"var(--font-size-sm)"},children:[
      e.jsx("span",{children:label}),
      e.jsxs("span",{style:{fontWeight:600},children:[num(used)," / ",cap(limit)]})]}),
    e.jsx("div",{style:{marginTop:6,height:8,borderRadius:999,background:"var(--surface-hover)",overflow:"hidden"},
      children:e.jsx("div",{style:{width:`${pct??0}%`,height:"100%",borderRadius:999,
        background:hot?"var(--status-warning, #B26A00)":"rgb(var(--accent-rgb) / 85%)"}})}),
    pct!=null&&hot?e.jsxs("div",{style:{...MUTED,marginTop:4,color:"var(--status-warning, #B26A00)"},
      children:[pct,"% of your package limit - upgrading raises it."]}):null]});
}

/* Six months of money taken, one bar a month. One series, so no legend: the
   heading names it. Labels are selective - the best month and the current one
   - and every bar carries its own value in its tooltip. A zero month keeps a
   visible stub so it reads as "nothing came in" rather than "no data". */
function RevenueChart({trend}){
  const rows=(trend||[]).map(t=>({...t,amount:Number(t.amount)||0}));
  const peak=Math.max(...rows.map(t=>t.amount),0);
  const last=rows.length-1;
  if(!rows.length)return e.jsx("p",{style:MUTED,children:"No payments recorded yet."});
  return e.jsxs("div",{children:[
    e.jsx("div",{style:{display:"flex",alignItems:"flex-end",gap:10,height:148,marginTop:"var(--space-2)"},
      children:rows.map((t,i)=>{
        const h=peak>0?Math.max(3,Math.round((t.amount/peak)*126)):3;
        const show=t.amount>0&&(i===last||t.amount===peak);
        return e.jsxs("div",{style:{flex:"1 1 0",display:"flex",flexDirection:"column",
          alignItems:"center",justifyContent:"flex-end",height:"100%"},children:[
          show?e.jsx("div",{style:{...MUTED,marginBottom:4,whiteSpace:"nowrap"},children:money(t.amount)}):null,
          /* 4px rounded top, square to the baseline it is measured from. */
          e.jsx("div",{title:`${monthName(t.month)}: ${money(t.amount)}`,
            style:{width:"100%",maxWidth:38,height:h,borderRadius:"4px 4px 0 0",
              background:t.amount>0?"rgb(var(--accent-rgb) / 85%)":"var(--border-subtle)"}})]},t.month)})}),
    e.jsx("div",{style:{display:"flex",gap:10,marginTop:8,borderTop:"1px solid var(--border-subtle)",paddingTop:6},
      children:rows.map(t=>e.jsx("div",{style:{...MUTED,flex:"1 1 0",textAlign:"center"},
        children:monthName(t.month)},t.month))})]});
}

/* ---- the page --------------------------------------------------------- */
export function TenantDashboardPage(){
  const toast=useToast();
  const nav=useNavigate();
  const[session]=r.useState(()=>loadTenantSession());
  const[ws,setWs]=r.useState(null);
  const[data,setData]=r.useState(undefined);  /* undefined = loading, null = failed */
  const[busy,setBusy]=r.useState(!1);

  const token=session?.token;

  const load=r.useCallback(async()=>{
    /* X-Tenant-Session, not Authorization: the app's axios instance replaces
       Authorization from its own store on every request, so a tenant session
       sent that way would be overwritten by whatever the portal last used.
       Authorization goes along too, for the real API, which reads it. */
    const headers={"X-Tenant-Session":token,Authorization:`Bearer ${token}`};
    return unwrap(http.get("/tenant/dashboard",{headers}));
  },[token]);

  r.useEffect(()=>{
    if(!token)return;
    let gone=!1;
    unwrap(http.get("/tenant/context")).then(x=>{gone||setWs(x)}).catch(()=>{});
    load()
      .then(x=>{gone||setData(x)})
      .catch(x=>{
        if(gone)return;
        /* A session the server will not accept is a session this page should
           not keep pretending to hold. */
        if(x instanceof ApiErr&&(x.status===401||codeOf(x)==="SESSION_EXPIRED")){
          clearTenantSession();
          toast.error("Your session has ended. Please sign in again.");
          nav("/tenant/login",{replace:!0});
          return;
        }
        setData(null);
        toast.error(x instanceof ApiErr?x.message:"Could not load the dashboard.");
      });
    return()=>{gone=!0}
  },[token,load,nav,toast]);

  const refresh=async()=>{
    if(busy)return;
    setBusy(!0);
    try{setData(await load())}
    catch(x){toast.error(x instanceof ApiErr?x.message:"Could not refresh.")}
    finally{setBusy(!1)}
  };

  const signOut=async()=>{
    /* Told to the server as well, so the session ends rather than merely
       being forgotten by a browser that still holds it. */
    try{await unwrap(http.post("/tenant/auth/logout",{},{headers:{"X-Tenant-Session":token}}))}catch{}
    clearTenantSession();
    nav("/tenant/login",{replace:!0});
  };

  if(!token)return e.jsx(Navigate,{to:"/tenant/login",replace:!0});
  if(data===undefined)return e.jsx("div",{style:PAGE,children:e.jsx(Spinner,{center:!0})});

  if(data===null)return e.jsx("div",{style:PAGE,"data-rg":"tenant-dashboard",children:
    e.jsxs("div",{style:CARD,children:[
      e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-xl)"},children:"Dashboard unavailable"}),
      e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-3)"},
        children:"The figures could not be loaded. Try again in a moment."}),
      e.jsx("div",{style:{marginTop:"var(--space-4)",display:"flex",gap:"var(--space-3)"},children:[
        e.jsx(Btn,{onClick:refresh,disabled:busy,children:busy?"Trying...":"Try again"},"retry")]})]})});

  const{plan,people,space,activity,money:m}=data;
  const occPct=space.workspaces?Math.round((space.occupied/space.workspaces)*100):0;
  const premium=plan.code==="PREMIUM";
  /* 1 Trialing, 2 Active, 3 PastDue. */
  const trial=plan.subscriptionStatus===1?dateStr(plan.trialEndsUtc):null;
  const pastDue=plan.subscriptionStatus===3;

  return e.jsxs("div",{style:PAGE,"data-rg":"tenant-dashboard",children:[
    e.jsxs("div",{style:BAR,children:[
      e.jsxs("div",{children:[
        e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-2xl)",letterSpacing:"-.02em"},
          children:data.workspaceName||ws?.displayName||"Your workspace"}),
        e.jsxs("div",{style:{marginTop:6,display:"flex",gap:10,alignItems:"center",flexWrap:"wrap"},children:[
          plan.name?e.jsx("span",{style:BADGE(premium),children:plan.name}):null,
          e.jsx("span",{style:MUTED,children:`Signed in as ${data.signedInAs?.name??"-"}${data.signedInAs?.role?` (${data.signedInAs.role})`:""}`})]})]}),
      e.jsxs("div",{style:{display:"flex",gap:"var(--space-3)"},children:[
        e.jsx(Btn,{variant:"outline",onClick:refresh,disabled:busy,children:busy?"Refreshing...":"Refresh"}),
        e.jsx(Btn,{variant:"outline",onClick:signOut,children:"Sign out"})]})]}),

    pastDue?e.jsx("p",{role:"alert",style:{...CARD,marginTop:"var(--space-4)",
      borderColor:"var(--status-critical)",color:"var(--status-critical)"},
      children:"Your last subscription payment did not go through. Settle it to keep the workspace open."}):null,
    trial?e.jsxs("p",{style:{...CARD,marginTop:"var(--space-4)",color:"var(--text-secondary)"},
      children:["You are on a free trial until ",trial,"."]}):null,

    /* --- the headline figures ---------------------------------------- */
    e.jsxs("div",{style:GRID(210),children:[
      e.jsx(Tile,{label:"Members",value:num(people.members),
        sub:`${num(people.membersActive)} active · ${num(people.membersNewThisMonth)} joined this month`}),
      e.jsx(Tile,{label:"Staff accounts",value:num(people.staffUsers),
        sub:`Limit: ${cap(plan.limits.staffUsers)}`}),
      e.jsx(Tile,{label:"Desks in use now",value:`${num(space.occupied)} / ${num(space.workspaces)}`,
        sub:`${occPct}% occupied · ${num(space.bookable)} bookable`}),
      e.jsx(Tile,{label:"Total revenue",value:money(m.revenueTotal),
        sub:`${money(m.revenueThisMonth)} this month · ${money(m.revenueLast30Days)} in 30 days`}),
      e.jsx(Tile,{label:"Outstanding",value:money(m.outstanding),
        sub:m.overdueInvoices?`${num(m.outstandingInvoices)} unpaid, ${num(m.overdueInvoices)} overdue`
          :`${num(m.outstandingInvoices)} unpaid invoices`,
        subTone:m.overdueInvoices?"critical":null}),
      e.jsx(Tile,{label:"Bookings today",value:num(activity.bookingsToday),
        sub:`${num(activity.checkedInNow)} checked in now`}),
      e.jsx(Tile,{label:"Next 7 days",value:num(activity.bookingsNext7Days),sub:"Confirmed and pending bookings"}),
      e.jsx(Tile,{label:"Active passes",value:num(activity.activePasses),sub:`Across ${plural(space.locations,"branch","branches")}`})]}),

    /* --- money over time, and what the package allows ----------------- */
    e.jsxs("div",{style:{...GRID(380),alignItems:"start"},children:[
      e.jsxs("div",{style:CARD,children:[
        e.jsx("h2",{style:SECTION,children:"Revenue, last six months"}),
        e.jsx(RevenueChart,{trend:m.trend}),
        e.jsx("p",{style:{...MUTED,marginTop:"var(--space-3)"},
          children:"Successful payments less refunds. Invoiced but unpaid is shown as outstanding above."})]}),

      e.jsxs("div",{style:CARD,children:[
        e.jsx("h2",{style:SECTION,children:"Your package"}),
        e.jsxs("p",{style:{margin:0,color:"var(--text-secondary)",fontSize:"var(--font-size-sm)"},children:[
          plan.name," - ",money(plan.monthlyPrice)," a month",
          plan.periodEndsUtc?`, renews ${dateStr(plan.periodEndsUtc)}`:""]}),
        e.jsx(Meter,{label:"Members",used:people.members,limit:plan.limits.members}),
        e.jsx(Meter,{label:"Desks and cabins",used:space.workspaces,limit:plan.limits.workspaces}),
        e.jsx(Meter,{label:"Staff accounts",used:people.staffUsers,limit:plan.limits.staffUsers}),
        e.jsx(Meter,{label:"Branches",used:space.locations,limit:plan.limits.locations}),
        e.jsx("div",{style:{marginTop:"var(--space-5)"},
          children:e.jsx(Link,{to:"/tenant/plans",children:premium?"Compare packages":"See what Premium adds"})})]})]}),

    /* --- which kinds of space are busy -------------------------------- */
    (space.byType||[]).length?e.jsxs("div",{style:{...CARD,marginTop:"var(--space-5)"},children:[
      e.jsx("h2",{style:SECTION,children:"In use by type of space"}),
      e.jsx("div",{children:(space.byType||[]).map(t=>{
        const pct=t.total?Math.round((t.occupied/t.total)*100):0;
        return e.jsxs("div",{style:{marginTop:"var(--space-3)"},children:[
          e.jsxs("div",{style:{display:"flex",justifyContent:"space-between",gap:12,fontSize:"var(--font-size-sm)"},children:[
            e.jsx("span",{children:t.name}),
            e.jsxs("span",{style:{fontWeight:600},children:[num(t.occupied)," of ",num(t.total)," · ",pct,"%"]})]}),
          e.jsx("div",{style:{marginTop:6,height:8,borderRadius:999,background:"var(--surface-hover)",overflow:"hidden"},
            children:e.jsx("div",{style:{width:`${pct}%`,height:"100%",borderRadius:999,
              background:"rgb(var(--accent-rgb) / 85%)"}})})]},t.name)})})]}):null,

    e.jsxs("p",{style:{...MUTED,marginTop:"var(--space-5)"},children:[
      "Bookings, members, invoices and the rest of the workspace open in the member portal, which needs the SaaS build of the API. Figures as at ",
      new Date(data.asOfUtc).toLocaleString("en-IN")," (UTC data)."]})]});
}
