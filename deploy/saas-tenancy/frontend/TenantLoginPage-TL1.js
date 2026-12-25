/* saas-tenancy (2 Dec 2026): the tenant sign-in page, branded per tenant.

   The workspace is decided by the address, not by the form. There is no
   "choose your company" dropdown and no tenant field in the request: acme
   .regalis.app knows it is Acme before anybody types, and a dropdown listing
   every operator would hand each of them their competitors' names.

   BRANDING is a package feature. Every tenant gets its own name and logo
   (BRANDING.LOGO, in both packages); the colour scheme comes from
   BRANDING.THEME, which only Premium includes - so a Gold tenant's colours
   arrive null and the page falls back to the house palette.

   FOUR STATES, and each says exactly as much as it should:

     unknown workspace    the same message as a suspended one. The difference
                          between "no such tenant" and "that tenant stopped
                          paying" is a customer list.
     suspended workspace  its own members see a billing message, not a dead
                          page, so they chase their own admin.
     no password yet      an admin created FOR somebody - by platform staff,
                          or by their own admin later - has no password until
                          the invitation is accepted. This is that step, not
                          an error. Self-service sign-up chooses a password on
                          the form, so a workspace somebody opened for
                          themselves never lands here.
     wrong credentials    one message for "no such email here" and "wrong
                          password" alike.

   On success this navigates to /tenant/dashboard. */
import{j as e,r,E as http,D as unwrap,A as ApiErr,a as useToast,p as Btn,G as Spinner,g as Link,u as useNavigate,N as Navigate}from"./index-DI5X4c9f.js";
import{codeOf,PwdField,saveTenantSession,loadTenantSession}from"./TenantShared-TL1.js";

const WRAP={minHeight:"100dvh",display:"grid",placeItems:"center",padding:"16px 20px"};
const CARD={width:"min(430px,100%)",padding:"26px 40px 30px",borderRadius:"var(--radius-lg)",background:"var(--surface-card)",border:"1px solid var(--border-subtle)",boxShadow:"var(--shadow-md)"};
const LABEL={display:"block",fontSize:"var(--font-size-sm)",fontWeight:600,marginTop:"var(--space-4)"};
const INPUT={width:"100%",marginTop:8,height:46,padding:"0 12px",borderRadius:"var(--radius-md)",border:"1px solid var(--border-subtle)",background:"var(--surface-base)",font:"inherit"};
const MUTED={color:"var(--text-muted)",fontSize:"var(--font-size-xs)",marginTop:6};
const BADGE=on=>({display:"inline-block",marginTop:"var(--space-2)",padding:"3px 10px",borderRadius:999,fontSize:"var(--font-size-xs)",fontWeight:700,letterSpacing:".06em",textTransform:"uppercase",background:on?"rgb(var(--accent-rgb) / 14%)":"var(--surface-hover)",color:"var(--text-secondary)"});

/* "#2563EB" -> [37,99,235], so a tenant colour can feed the same custom
   properties the rest of the app already uses. */
function parseHex(hex){
  if(typeof hex!=="string")return null;
  const m=/^#([0-9a-f]{6})$/i.exec(hex.trim());
  if(!m)return null;
  const n=parseInt(m[1],16);
  return [n>>16&255,n>>8&255,n&255];
}
const rgbStr=c=>c?`${c[0]} ${c[1]} ${c[2]}`:null;
const mix=(c,t,k)=>c.map((v,i)=>Math.round(v+(t[i]-v)*k));
/* Perceived brightness, so the button label stays readable whatever colour a
   tenant picks - a pale brand needs dark text, a deep one needs white. */
const isLight=c=>(c[0]*299+c[1]*587+c[2]*114)/1000>150;

export function TenantLoginPage(){
  const toast=useToast();
  const nav=useNavigate();
  const[ws,setWs]=r.useState(undefined);      /* undefined = loading, null = unknown */
  const[email,setEmail]=r.useState("");
  const[password,setPassword]=r.useState("");
  const[confirm,setConfirm]=r.useState("");
  const[mode,setMode]=r.useState("signin");   /* signin | setup */
  const[busy,setBusy]=r.useState(!1);
  const[blocked,setBlocked]=r.useState(null);
  /* Read once, before the first paint: somebody already signed in should not
     watch the form flash past on the way to their dashboard. */
  const[resume]=r.useState(()=>loadTenantSession());

  r.useEffect(()=>{let gone=!1;
    unwrap(http.get("/tenant/context"))
      .then(x=>{gone||setWs(x)})
      .catch(x=>{
        if(codeOf(x)==="SUBSCRIPTION_INACTIVE"){gone||setBlocked(x.message)}
        gone||setWs(null)});
    return()=>{gone=!0}},[]);

  const signIn=async()=>{
    const res=await unwrap(http.post("/tenant/auth/login",{email,password,portal:"customer"}));
    saveTenantSession({
      token:res.token,
      name:res.fullName,
      email:res.email,
      role:res.roleName,
      expiresAt:res.expiresInSeconds?Date.now()+res.expiresInSeconds*1000:null,
    });
    /* replace, so Back does not return to a form that has already been
       satisfied. */
    nav(res.dashboardUrl||"/tenant/dashboard",{replace:!0});
  };

  const setup=async()=>{
    if(password!==confirm){toast.error("Those two passwords do not match.");return}
    await unwrap(http.post("/tenant/auth/set-password",{email,password}));
    setMode("signin");setConfirm("");
    toast.success("Password set. Signing you in...");
    await signIn();
  };

  const submit=async ev=>{
    ev.preventDefault();
    if(busy)return;
    setBusy(!0);
    try{
      if(mode==="setup")await setup();
      else await signIn();
    }catch(x){
      const code=codeOf(x);
      if(code==="SUBSCRIPTION_INACTIVE"){setBlocked(x.message)}
      /* Not an error: an admin created for somebody else has no password
         until they accept their invitation. Offer that step instead of
         refusing them. */
      else if(code==="PASSWORD_NOT_SET"){setMode("setup");setPassword("");setConfirm("");
        toast.info?.("Set a password to finish setting up this account.")}
      else toast.error(x instanceof ApiErr?x.message:"Could not sign in. Please try again.");
    }finally{setBusy(!1)}
  };

  if(resume)return e.jsx(Navigate,{to:"/tenant/dashboard",replace:!0});

  if(ws===undefined)return e.jsx("div",{style:WRAP,children:e.jsx(Spinner,{center:!0})});

  if(ws===null)return e.jsx("div",{style:WRAP,children:e.jsxs("div",{style:CARD,"data-rg":"tenant-unknown",children:[
    e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-xl)"},children:blocked?"Workspace unavailable":"Workspace not found"}),
    e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-3)"},
      children:blocked??"Check the web address for your workspace, or ask your workspace administrator for the link."})]})});

  /* Premium tenants repaint the page; Gold tenants inherit the house palette.
     .btn--primary is a gradient from --accent-bright down to --accent, so
     missing the first one leaves a gold top on a tenant-coloured button. */
  const pc=parseHex(ws.brand?.primary),ac=parseHex(ws.brand?.accent);
  const themed=pc?{...WRAP,
    "--accent-rgb":rgbStr(pc),
    "--accent":`rgb(${rgbStr(pc)})`,
    "--accent-bright":`rgb(${rgbStr(mix(pc,[255,255,255],.22))})`,
    "--text-on-gold":isLight(pc)?"#1b1b1b":"#ffffff",
    "--accent-strong":`rgb(${rgbStr(ac??pc)})`,
    "--auth-gold-hi":`rgb(${rgbStr(mix(pc,[255,255,255],.22))})`,
    "--auth-gold":`rgb(${rgbStr(pc)})`,
    "--auth-gold-shadow":`rgb(${rgbStr(ac??mix(pc,[0,0,0],.25))})`,
    "--auth-btn-text":isLight(pc)?"#1b1b1b":"#ffffff",
    "--auth-link":`rgb(${rgbStr(ac??pc)})`,
    "--auth-link-hover":`rgb(${rgbStr(mix(ac??pc,[0,0,0],.2))})`}:WRAP;

  const head=e.jsxs("div",{style:{textAlign:"center"},children:[
    ws.logoPath?e.jsx("img",{src:ws.logoPath,alt:ws.displayName,style:{height:72,objectFit:"contain"}}):null,
    e.jsx("h1",{style:{margin:"var(--space-3) 0 0",fontSize:"var(--font-size-xl)",
      color:pc?`rgb(${rgbStr(pc)})`:"var(--text-primary)"},children:ws.displayName}),
    ws.tagLine?e.jsx("p",{style:{margin:"4px 0 0",color:"var(--text-secondary)",fontSize:"var(--font-size-sm)"},children:ws.tagLine}):null,
    ws.planCode?e.jsx("span",{style:BADGE(ws.planCode==="PREMIUM"),children:ws.planCode}):null]});

  const setting=mode==="setup";

  return e.jsx("div",{style:themed,children:e.jsxs("div",{style:CARD,"data-rg":"tenant-login",children:[
    head,
    blocked?e.jsx("p",{role:"alert",style:{marginTop:"var(--space-4)",color:"var(--status-critical)"},children:blocked}):null,
    setting?e.jsxs("div",{style:{marginTop:"var(--space-4)"},children:[
      e.jsx("p",{style:{fontWeight:700},children:"Finish setting up your account"}),
      e.jsx("p",{style:MUTED,children:"This account has no password yet. Choose one now."})]}):null,
    e.jsxs("form",{onSubmit:submit,children:[
      e.jsxs("label",{style:LABEL,children:["Email address",
        e.jsx("input",{style:INPUT,type:"email",autoComplete:"username",required:!0,value:email,
          onChange:ev=>setEmail(ev.target.value)})]}),
      e.jsx(PwdField,{label:setting?"Choose a password":"Password",value:password,onChange:setPassword,
        autoComplete:setting?"new-password":"current-password",
        labelStyle:LABEL,inputStyle:INPUT,hintStyle:MUTED,
        hint:setting?"At least 8 characters, with a capital, a lower-case letter, a digit and a symbol.":null}),
      setting?e.jsx(PwdField,{label:"Confirm password",value:confirm,onChange:setConfirm,
        autoComplete:"new-password",labelStyle:LABEL,inputStyle:INPUT,hintStyle:MUTED,
        hint:confirm&&confirm!==password?"Those two do not match yet.":null,
        hintTone:"bad"}):null,
      e.jsx("div",{style:{marginTop:"var(--space-5)"},children:
        e.jsx(Btn,{type:"submit",disabled:busy,style:{width:"100%",height:48},
          children:busy?(setting?"Saving...":"Signing in..."):(setting?"Set password and sign in":"Sign In")})})]}),
    setting?e.jsx("div",{style:{marginTop:"var(--space-3)",textAlign:"center",fontSize:"var(--font-size-sm)"},
      children:e.jsx("button",{type:"button",onClick:()=>{setMode("signin");setConfirm("")},
        style:{background:"none",border:0,font:"inherit",color:"var(--auth-link, var(--accent))",cursor:"pointer"},
        children:"Back to sign in"})}):null,
    e.jsxs("div",{style:{marginTop:"var(--space-4)",textAlign:"center",fontSize:"var(--font-size-sm)"},children:[
      e.jsx(Link,{to:"/tenant/plans",children:"Compare packages"}),
      e.jsx("span",{style:{color:"var(--text-muted)",margin:"0 8px"},children:"·"}),
      e.jsx(Link,{to:"/tenant/signup",children:"Start a workspace"})]})]})});
}
