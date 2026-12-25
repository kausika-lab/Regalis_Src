/* saas-tenancy (2 Dec 2026): the pieces the three tenant pages share.

   Sign-in, sign-up and the dashboard all need a password field that can be
   unmasked and a way to carry a session between the first two and the third.
   Three copies of either would be three things to get wrong, so they live
   here and nowhere else. */
import{j as e,r,A as ApiErr}from"./index-DI5X4c9f.js";

/* ApiErr exposes errors[] and hasCode(), NOT a .code property. Reading
   x.code gives undefined, which is how a 409 "this account has no password
   yet" ends up looking like an ordinary failure. */
export const codeOf=x=>x instanceof ApiErr?(x.errors?.[0]?.code??null):null;

/* ---- the session the sign-in page hands to the dashboard ---------------
   sessionStorage, and that is the whole point of the choice: it is
   per-origin, so acme.regalis.app cannot read a session issued at
   nimbus.regalis.app, and per-tab, so closing the tab ends it.

   What is kept is the opaque id the API issued plus the name to greet the
   person with. No tenant id and no role are trusted from here - the server
   reads those from the session it issued, because anything kept in a browser
   is something the person holding that browser can edit. */
const SKEY="rg.tenant.session";

export function saveTenantSession(s){try{sessionStorage.setItem(SKEY,JSON.stringify(s))}catch{}}

export function loadTenantSession(){
  try{
    const v=JSON.parse(sessionStorage.getItem(SKEY)||"null");
    if(!v?.token)return null;
    /* The expiry here is a courtesy that saves a pointless round trip for an
       obviously dead session. The server decides for real. */
    return v.expiresAt&&v.expiresAt<=Date.now()?null:v;
  }catch{return null}
}

export function clearTenantSession(){try{sessionStorage.removeItem(SKEY)}catch{}}

/* ---- the password field, with an eye -----------------------------------
   Typing a password you cannot see is how people end up locked out of an
   account they created a minute ago, so the field can be unmasked. Three
   details matter more than the icon:

     it starts masked      someone reading over your shoulder is the threat
                           the mask is there for
     type="button"         a bare <button> inside a form submits it
     nothing is recorded   no event, no copy of the value, no state that
                           outlives the component

   The icon is inline SVG rather than the app's icon set: these pages load
   before sign-in and should not pull in a second module to draw an eye. */
const EYE={position:"absolute",right:6,top:"50%",transform:"translateY(-50%)",width:34,height:34,
  display:"grid",placeItems:"center",background:"none",border:0,borderRadius:"var(--radius-sm)",
  color:"var(--text-muted)",cursor:"pointer",padding:0};

const EyeIcon=({off})=>e.jsx("svg",{width:18,height:18,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor",
  strokeWidth:1.8,strokeLinecap:"round",strokeLinejoin:"round","aria-hidden":"true",
  children:off
    ?e.jsxs("g",{children:[
       e.jsx("path",{d:"M2 2l20 20"}),
       e.jsx("path",{d:"M6.7 6.8C4.1 8.5 2 12 2 12s3.6 7 10 7c2 0 3.8-.7 5.2-1.6"}),
       e.jsx("path",{d:"M12 5c6.4 0 10 7 10 7s-1 1.9-2.8 3.7"}),
       e.jsx("path",{d:"M9.9 9.9a3 3 0 104.2 4.2"})]})
    :e.jsxs("g",{children:[
       e.jsx("path",{d:"M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z"}),
       e.jsx("circle",{cx:12,cy:12,r:3})]})});

/* The caller passes its own styles, so the field matches whichever page it
   is on rather than importing a second idea of what an input looks like. */
export function PwdField({label,value,onChange,autoComplete,hint,hintTone,
                          labelStyle,inputStyle,hintStyle,required=!0}){
  const[show,setShow]=r.useState(!1);
  return e.jsxs("div",{children:[
    e.jsxs("label",{style:labelStyle,children:[label,
      e.jsxs("span",{style:{position:"relative",display:"block"},children:[
        e.jsx("input",{style:{...inputStyle,paddingRight:46},type:show?"text":"password",required:required,
          value:value,autoComplete:autoComplete,onChange:ev=>onChange(ev.target.value)}),
        e.jsx("button",{type:"button",style:EYE,onClick:()=>setShow(v=>!v),"aria-pressed":show,
          "aria-label":show?"Hide password":"Show password",title:show?"Hide password":"Show password",
          children:e.jsx(EyeIcon,{off:show})})]})]}),
    hint?e.jsx("div",{style:{...hintStyle,
      ...(hintTone==="bad"?{color:"var(--status-critical)"}:null),
      ...(hintTone==="good"?{color:"var(--status-good, #2E7D32)"}:null)},children:hint}):null]});
}

/* The app's own rule, checked here so the form can say what is missing
   before anybody waits for a round trip. The server checks it again - this
   one runs in a browser, where it can be skipped. */
export function passwordProblem(p){
  if(typeof p!=="string"||p.length<8)return "Use at least 8 characters.";
  if(!/[a-z]/.test(p))return "Include a lower-case letter.";
  if(!/[A-Z]/.test(p))return "Include a capital letter.";
  if(!/[0-9]/.test(p))return "Include a digit.";
  if(!/[^A-Za-z0-9]/.test(p))return "Include a symbol.";
  return null;
}
