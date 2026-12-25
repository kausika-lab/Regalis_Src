/* saas-tenancy (2 Dec 2026): sign a new workspace operator up.

   The one page where a tenant comes into being. Everything it collects is
   needed to provision: who they are, the address they will live at, who their
   first administrator is, which package, and - since 2 Dec - the password
   that administrator will sign in with.

   ABOUT THAT PASSWORD. This page used to collect none, on the grounds that a
   new tenant should start with an invitation rather than a credential. The
   reasoning behind that still holds, and none of it has been given up:

     nothing is invented   no default password exists anywhere in the system,
                           so there is none to leak, publish or guess
     nothing is emailed    the password is typed here by the person it belongs
                           to and never travels anywhere else
     nothing is stored     the API hashes it and discards it; provisioning
                           refuses a value that is not already a hash
     the invitation lives  an admin created FOR somebody - by platform staff,
                           or by their own admin later - still gets an
                           account with no password and a single-use
                           invitation, because nobody may choose another
                           person's password

   What changed is only who is at the keyboard. The person filling this form
   IS the first administrator, so asking them to choose their own password is
   not a default credential - it is the same act as accepting an invitation,
   one step earlier.

   The subdomain is checked as it is typed, against one name the person has
   already chosen. It answers "is acme free?" and never "what is taken?" -
   the second is a customer list. */
import{j as e,r,E as http,D as unwrap,A as ApiErr,a as useToast,p as Btn,G as Spinner,g as Link}from"./index-DI5X4c9f.js";
import{PwdField,passwordProblem}from"./TenantShared-TL1.js";

const PAGE={flex:"1 1 auto",width:"100%",maxWidth:760,margin:"0 auto",padding:"40px 20px 56px"};
const CARD={padding:"26px 28px 30px",borderRadius:"var(--radius-lg)",background:"var(--surface-card)",border:"1px solid var(--border-subtle)",marginTop:"var(--space-5)"};
const LABEL={display:"block",fontSize:"var(--font-size-sm)",fontWeight:600,marginTop:"var(--space-4)"};
const INPUT={width:"100%",marginTop:8,height:44,padding:"0 12px",borderRadius:"var(--radius-md)",border:"1px solid var(--border-subtle)",background:"var(--surface-base)",font:"inherit"};
const TWO={display:"grid",gap:"var(--space-4)",gridTemplateColumns:"repeat(auto-fit,minmax(240px,1fr))"};
const MUTED={color:"var(--text-muted)",fontSize:"var(--font-size-xs)",marginTop:4};
const pick=on=>({textAlign:"left",padding:"16px 18px",borderRadius:"var(--radius-md)",cursor:"pointer",
  background:on?"rgb(var(--accent-rgb) / 10%)":"var(--surface-base)",
  border:on?"2px solid var(--regalis-gold-dark)":"1px solid var(--border-subtle)"});

const money=n=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(Number(n)||0);
/* "Nimbus Works" -> "nimbus-works": a first suggestion, always editable. */
const slug=s=>String(s).toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"").slice(0,32);

export function TenantSignupPage(){
  const toast=useToast();
  const[plans,setPlans]=r.useState(undefined);
  const[form,setForm]=r.useState({companyName:"",legalName:"",subdomain:"",adminName:"",
    adminEmail:"",adminMobile:"",locationName:"",planCode:"",password:"",confirmPassword:""});
  const[touchedSub,setTouchedSub]=r.useState(!1);
  const[check,setCheck]=r.useState(null);
  const[busy,setBusy]=r.useState(!1);
  const[done,setDone]=r.useState(null);

  r.useEffect(()=>{let gone=!1;
    /* ?plan=PREMIUM, when they came from the comparison. Validated against
       what the server actually offers rather than trusted - it arrives in a
       URL anyone can edit. */
    let wanted=null;
    try{wanted=new URLSearchParams(window.location.search).get("plan")}catch{}
    unwrap(http.get("/tenant/plans"))
      .then(x=>{
        if(gone)return;
        setPlans(x);
        const valid=(x||[]).some(p=>p.planCode===wanted)?wanted:(x?.[0]?.planCode??"");
        setForm(f=>f.planCode?f:{...f,planCode:valid});
      })
      .catch(()=>{gone||setPlans([])});
    return()=>{gone=!0}},[]);

  const set=(k,v)=>setForm(f=>({...f,[k]:v}));
  const onCompany=v=>{set("companyName",v);if(!touchedSub)set("subdomain",slug(v))};

  /* Debounced, so typing a name does not fire a request per keystroke. */
  r.useEffect(()=>{
    const s=form.subdomain;
    if(!s){setCheck(null);return}
    setCheck({state:"checking"});
    const id=setTimeout(()=>{
      unwrap(http.get("/tenant/subdomain",{params:{name:s}}))
        .then(x=>setCheck({state:x.available?"free":"taken",reason:x.reason}))
        .catch(()=>setCheck(null));
    },400);
    return()=>clearTimeout(id);
  },[form.subdomain]);

  /* Said before the button is pressed, so nobody fills in nine fields and
     then learns their password is short. The server checks it again. */
  const weak=form.password?passwordProblem(form.password):null;
  const mismatch=form.confirmPassword&&form.password!==form.confirmPassword;

  const submit=async ev=>{
    ev.preventDefault();
    if(busy||check?.state!=="free")return;
    if(weak){toast.error(weak);return}
    if(form.password!==form.confirmPassword){toast.error("Those two passwords do not match.");return}
    setBusy(!0);
    try{
      const res=await unwrap(http.post("/tenant/signup",form));
      /* The password is dropped from state the moment it is no longer
         needed, so a success page cannot be made to render it and a React
         devtools session cannot read it off this component. */
      setForm(f=>({...f,password:"",confirmPassword:""}));
      setDone(res);
    }catch(x){
      toast.error(x instanceof ApiErr?x.message:"Could not create the workspace.");
    }finally{setBusy(!1)}
  };

  if(plans===undefined)return e.jsx("div",{style:PAGE,children:e.jsx(Spinner,{center:!0})});

  if(done)return e.jsx("div",{style:PAGE,"data-rg":"tenant-signup",children:e.jsxs("div",{style:CARD,children:[
    e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-xl)"},children:`${form.companyName} is ready`}),
    e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-3)"},
      children:"The workspace has its own roles, settings, numbering and first branch. Its address is:"}),
    e.jsx("p",{style:{marginTop:"var(--space-2)",fontWeight:700,fontSize:"var(--font-size-lg)"},
      children:e.jsx("a",{href:done.signInUrl,children:done.signInUrl})}),
    e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-4)"},children:done.next}),
    e.jsx("p",{style:MUTED,children:`First administrator: ${done.adminEmail}`})]})});

  const okToSend=form.companyName&&form.adminName&&form.adminEmail&&form.adminMobile&&form.planCode
    &&form.password&&!weak&&form.password===form.confirmPassword&&check?.state==="free";

  return e.jsxs("div",{style:PAGE,"data-rg":"tenant-signup",children:[
    e.jsx("h1",{style:{margin:0,fontSize:"var(--font-size-2xl)"},children:"Start your workspace"}),
    e.jsx("p",{style:{color:"var(--text-secondary)",marginTop:"var(--space-2)",maxWidth:600},
      children:"Your own address, your own members, your own prices. Nobody else on the platform can see any of it."}),

    e.jsxs("form",{onSubmit:submit,children:[
      e.jsxs("div",{style:CARD,children:[
        e.jsx("h2",{style:{margin:0,fontSize:"var(--font-size-lg)"},children:"1 · Your package"}),
        e.jsx("div",{style:{...TWO,marginTop:"var(--space-4)"},children:plans.map(p=>
          e.jsxs("button",{type:"button",style:pick(form.planCode===p.planCode),
            "aria-pressed":form.planCode===p.planCode,onClick:()=>set("planCode",p.planCode),children:[
            e.jsx("div",{style:{fontWeight:700,fontSize:"var(--font-size-md)"},children:p.planName}),
            e.jsxs("div",{style:{marginTop:4},children:[
              e.jsx("span",{style:{fontWeight:800},children:money(p.monthlyPrice)}),
              e.jsx("span",{style:{color:"var(--text-muted)",fontSize:"var(--font-size-xs)"},children:" per month"})]}),
            e.jsx("div",{style:MUTED,children:`${p.features.length} features · ${p.trialDays}-day free trial`})]},p.planCode))}),
        e.jsx("div",{style:{marginTop:"var(--space-3)"},children:e.jsx(Link,{to:"/tenant/plans",children:"Compare the packages"})})]}),

      e.jsxs("div",{style:CARD,children:[
        e.jsx("h2",{style:{margin:0,fontSize:"var(--font-size-lg)"},children:"2 · Your workspace"}),
        e.jsxs("label",{style:LABEL,children:["Company name *",
          e.jsx("input",{style:INPUT,required:!0,value:form.companyName,onChange:ev=>onCompany(ev.target.value),
            placeholder:"Nimbus Works"})]}),
        e.jsxs("label",{style:LABEL,children:["Registered legal name",
          e.jsx("input",{style:INPUT,value:form.legalName,onChange:ev=>set("legalName",ev.target.value),
            placeholder:"Nimbus Works Private Limited"})]}),
        e.jsx("div",{style:MUTED,children:"Used on GST invoices. Leave it blank to use the company name."}),

        e.jsxs("label",{style:LABEL,children:["Web address *",
          e.jsxs("span",{style:{display:"flex",alignItems:"center",gap:6,marginTop:8},children:[
            e.jsx("input",{style:{...INPUT,marginTop:0},required:!0,value:form.subdomain,
              onChange:ev=>{setTouchedSub(!0);set("subdomain",slug(ev.target.value))},placeholder:"nimbus"}),
            e.jsx("span",{style:{color:"var(--text-muted)",whiteSpace:"nowrap"},children:".regalis.app"})]})]}),
        check?.state==="checking"?e.jsx("div",{style:MUTED,children:"Checking..."}):null,
        check?.state==="free"?e.jsx("div",{style:{...MUTED,color:"var(--status-good, #2E7D32)"},children:"Available"}):null,
        check?.state==="taken"?e.jsx("div",{style:{...MUTED,color:"var(--status-critical)"},children:check.reason}):null,

        e.jsxs("label",{style:LABEL,children:["First branch name",
          e.jsx("input",{style:INPUT,value:form.locationName,onChange:ev=>set("locationName",ev.target.value),
            placeholder:"Main Branch"})]})]}),

      e.jsxs("div",{style:CARD,children:[
        e.jsx("h2",{style:{margin:0,fontSize:"var(--font-size-lg)"},children:"3 · Your administrator"}),
        e.jsxs("div",{style:TWO,children:[
          e.jsxs("label",{style:LABEL,children:["Full name *",
            e.jsx("input",{style:INPUT,required:!0,value:form.adminName,onChange:ev=>set("adminName",ev.target.value)})]}),
          e.jsxs("label",{style:LABEL,children:["Mobile number *",
            e.jsx("input",{style:INPUT,required:!0,inputMode:"tel",value:form.adminMobile,
              onChange:ev=>set("adminMobile",ev.target.value)})]})]}),
        e.jsxs("label",{style:LABEL,children:["Email address *",
          e.jsx("input",{style:INPUT,required:!0,type:"email",autoComplete:"username",value:form.adminEmail,
            onChange:ev=>set("adminEmail",ev.target.value)})]}),
        e.jsx("div",{style:MUTED,children:"This is the address you will sign in with."}),

        e.jsx(PwdField,{label:"Password *",value:form.password,onChange:v=>set("password",v),
          autoComplete:"new-password",labelStyle:LABEL,inputStyle:INPUT,hintStyle:MUTED,
          hint:form.password?(weak??"Strong enough."):"At least 8 characters, with a capital, a lower-case letter, a digit and a symbol.",
          hintTone:form.password?(weak?"bad":"good"):null}),
        e.jsx(PwdField,{label:"Confirm password *",value:form.confirmPassword,
          onChange:v=>set("confirmPassword",v),
          autoComplete:"new-password",labelStyle:LABEL,inputStyle:INPUT,hintStyle:MUTED,
          hint:mismatch?"Those two do not match yet.":null,hintTone:"bad"}),
        e.jsx("div",{style:{...MUTED,marginTop:"var(--space-3)"},
          children:"Only you ever see this password. It is hashed the moment it reaches the server, it is never emailed, and no default password exists for a new workspace."})]}),

      e.jsx("div",{style:{marginTop:"var(--space-5)"},children:
        e.jsx(Btn,{type:"submit",disabled:busy||!okToSend,style:{width:"100%",height:50},
          children:busy?"Creating the workspace...":"Create workspace"})}),
      e.jsx("div",{style:{marginTop:"var(--space-4)",textAlign:"center"},
        children:e.jsx(Link,{to:"/tenant/login",children:"Already have a workspace? Sign in"})})]})]});
}
