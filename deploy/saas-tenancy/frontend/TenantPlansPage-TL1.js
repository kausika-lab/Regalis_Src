/* saas-tenancy (30 Nov 2026): the package comparison - Gold and Premium.

   Everything on this page is data. The names, the prices, the limits and the
   feature lists all come from MST_TenantPlan, MAP_PlanFeature and MST_Feature,
   so changing a price or moving a capability between packages is a row, not a
   release. Nothing here is hard-coded except the layout.

   The same data decides what a tenant can actually reach: MAP_FeatureMenu ties
   each capability to the screens it brings, and Platform.usp_ApplyPlanToTenant
   recomputes that tenant's sidebar from it. So this page is not marketing copy
   that drifts from the product - it IS the product's own switchboard, shown to
   a reader. */
import{j as e,r,E as http,D as unwrap,A as ApiErr,p as Btn,G as Spinner,g as Link}from"./index-DI5X4c9f.js";

/* The public shell (.auth) is a centred flex container, so a plain block here
   would shrink to its own content instead of filling the width. flex:1 and a
   max width give the two cards room to sit side by side; the matching CSS
   block in index-BgQ7mK4p.css lets this one page scroll, since .auth is
   overflow:hidden for the short sign-in forms it was built for. */
const PAGE={flex:"1 1 auto",width:"100%",maxWidth:1040,margin:"0 auto",padding:"40px 20px 56px"};
const GRID={display:"grid",gap:"var(--space-5)",gridTemplateColumns:"repeat(auto-fit,minmax(320px,1fr))",alignItems:"start",marginTop:"var(--space-6)"};
const card=hi=>({padding:"26px 26px 30px",borderRadius:"var(--radius-lg)",background:"var(--surface-card)",
  border:hi?"2px solid var(--regalis-gold-dark)":"1px solid var(--border-subtle)",
  boxShadow:hi?"var(--shadow-md)":"none",position:"relative"});
const TAG={position:"absolute",top:-12,right:20,padding:"3px 12px",borderRadius:999,fontSize:"var(--font-size-xs)",
  fontWeight:700,letterSpacing:".06em",textTransform:"uppercase",background:"var(--regalis-gold-dark)",color:"#fff"};
const ROW={display:"flex",gap:10,alignItems:"flex-start",padding:"6px 0"};
const MUTED={color:"var(--text-muted)",fontSize:"var(--font-size-xs)"};

const money=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(Number(n)||0);
const limit=n=>n==null?"Unlimited":new Intl.NumberFormat("en-IN").format(n);

/* A tick for what the package includes, a dash for what it does not. The
   absent ones are listed rather than hidden: "what am I not getting" is the
   question somebody comparing two packages is actually asking. */
const Mark=({on})=>e.jsx("span",{"aria-hidden":"true",style:{flex:"none",width:18,lineHeight:"20px",textAlign:"center",
  fontWeight:700,color:on?"var(--status-good, #2E7D32)":"var(--text-muted)"},children:on?"✓":"–"});

export function TenantPlansPage(){
  const[plans,setPlans]=r.useState(undefined);
  const[current,setCurrent]=r.useState(null);
  const[error,setError]=r.useState(null);

  r.useEffect(()=>{let gone=!1;
    unwrap(http.get("/tenant/plans"))
      .then(x=>{gone||setPlans(x)})
      .catch(x=>{gone||setError(x instanceof ApiErr?x.message:"Could not load the packages.");gone||setPlans([])});
    /* Optional: when the page is opened at a tenant's own address, mark which
       package that tenant is on. At the apex there is no tenant and the page
       is simply the public price list. */
    unwrap(http.get("/tenant/context")).then(x=>{gone||setCurrent(x?.planCode??null)}).catch(()=>{});
    return()=>{gone=!0}},[]);

  if(plans===undefined)return e.jsx("div",{style:PAGE,children:e.jsx(Spinner,{center:!0})});

  /* Every capability any package offers, in catalogue order, so both columns
     list the same rows and the difference between them is readable down the
     page rather than by counting bullets. */
  const all=[];
  for(const p of plans)for(const f of p.features||[])if(!all.some(x=>x.code===f.code))all.push(f);

  return e.jsxs("div",{style:PAGE,"data-rg":"tenant-plans",children:[
    e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-2xl)"},children:"Choose your package"}),
    e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-2)",maxWidth:620},
      children:"Both packages run your whole workspace. Premium adds the branches, door access, stock and finance modules, and lets you put your own colours on the member portal."}),
    error?e.jsx("p",{role:"alert",style:{color:"var(--status-critical)"},children:error}):null,

    e.jsx("div",{style:GRID,children:plans.map(p=>{
      const mine=current&&current===p.planCode;
      const hi=p.planCode==="PREMIUM";
      const has=c=>(p.features||[]).some(f=>f.code===c);
      return e.jsxs("div",{style:card(hi),children:[
        hi?e.jsx("span",{style:TAG,children:"Most complete"}):null,
        e.jsx("h2",{style:{margin:0,fontSize:"var(--font-size-xl)"},children:p.planName}),
        e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:6,minHeight:40},children:p.description}),

        e.jsxs("div",{style:{marginTop:"var(--space-3)"},children:[
          e.jsx("span",{style:{fontSize:"var(--font-size-2xl)",fontWeight:800,letterSpacing:"-.02em"},children:money(p.monthlyPrice)}),
          e.jsx("span",{style:{...MUTED,marginLeft:6},children:"per month"})]}),
        p.annualPrice?e.jsx("div",{style:MUTED,children:`or ${money(p.annualPrice)} a year`}):null,
        p.trialDays?e.jsx("div",{style:{...MUTED,marginTop:4},children:`${p.trialDays}-day free trial`}):null,

        e.jsxs("dl",{style:{display:"grid",gridTemplateColumns:"1fr auto",gap:"4px 12px",
          margin:"var(--space-4) 0",padding:"var(--space-3) 0",
          borderTop:"1px solid var(--border-subtle)",borderBottom:"1px solid var(--border-subtle)",
          fontSize:"var(--font-size-sm)"},children:[
          e.jsx("dt",{children:"Branches"}),e.jsx("dd",{style:{margin:0,textAlign:"right",fontWeight:600},children:limit(p.limits?.locations)}),
          e.jsx("dt",{children:"Desks and cabins"}),e.jsx("dd",{style:{margin:0,textAlign:"right",fontWeight:600},children:limit(p.limits?.workspaces)}),
          e.jsx("dt",{children:"Staff accounts"}),e.jsx("dd",{style:{margin:0,textAlign:"right",fontWeight:600},children:limit(p.limits?.staffUsers)}),
          e.jsx("dt",{children:"Members"}),e.jsx("dd",{style:{margin:0,textAlign:"right",fontWeight:600},children:limit(p.limits?.members)})]}),

        e.jsx("div",{children:all.map(f=>e.jsxs("div",{style:ROW,children:[
          e.jsx(Mark,{on:has(f.code)}),
          e.jsxs("div",{children:[
            e.jsx("div",{style:{fontSize:"var(--font-size-sm)",fontWeight:has(f.code)?600:400,
              color:has(f.code)?"var(--text-primary)":"var(--text-muted)"},children:f.name}),
            has(f.code)&&f.description?e.jsx("div",{style:MUTED,children:f.description}):null]})]},f.code))}),

        e.jsx("div",{style:{marginTop:"var(--space-5)"},children:
          mine
            ?e.jsx(Btn,{variant:"outline",disabled:!0,style:{width:"100%"},children:"Your current package"})
            /* Carried as a query parameter so the sign-up form opens on the
               package the reader just compared, rather than making them
               choose twice. */
            :e.jsx(Link,{to:`/tenant/signup?plan=${p.planCode}`,style:{textDecoration:"none"},
               children:e.jsx(Btn,{style:{width:"100%"},children:`Choose ${p.planName}`})})})]},p.planCode);
    })}),

    e.jsx("p",{style:{...MUTED,marginTop:"var(--space-6)"},
      children:"Prices exclude GST. Every package sets its own desk, cabin and pass prices inside the workspace."}),
    e.jsx("div",{style:{marginTop:"var(--space-4)"},children:e.jsx(Link,{to:"/tenant/login",children:"Back to sign in"})})]});
}
