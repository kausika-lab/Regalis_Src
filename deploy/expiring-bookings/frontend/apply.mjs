// expiring-bookings kit (1 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// String edits that must each match exactly once; an edit already present is skipped (idempotent). Anchors are
// matched with LF or CRLF line ends, whichever the chunk uses. Any anchor not found stops the script before that
// file is written.
//
//   AdminDashboardPage-DgTMoJ1J.js   Admin dashboard: the "Workspace Availability" card is replaced, in the same
//                                    place, by "Expiring Bookings" (GET /dashboard/expiring-bookings, with the
//                                    location picked in the top bar). Rows reuse Today's Bookings' markup
//                                    (.booking-row) and the app's badge classes. Today's Bookings and the stat
//                                    tiles are unchanged; Today's Bookings no longer fetches the workspaces and
//                                    types that only the availability card needed.
//                                    availability-Bq7nK2xR.js is not changed (still imported for istDate).
//   sw.js                            precache revisions for the changed chunk and index.html
import fs from "fs";
import path from "path";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const REV = "expiring-bookings-1";
const A = (f) => path.join(front, "assets", f);

function patch(file, edits) {
  const p = A(file);
  if (!fs.existsSync(p)) throw new Error(`${file} not found in ${front}/assets`);
  let t = fs.readFileSync(p, "utf8");
  const eol = (s) => (t.includes("\r\n") ? s.replace(/\r?\n/g, "\r\n") : s);
  for (const [name, rawFrom, rawTo] of edits) {
    const from = eol(rawFrom);
    const to = eol(rawTo);
    if (t.split(to).length - 1 === 1) {
      console.log(`OK  - ${file}: ${name} (already done)`);
      continue;
    }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${file}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${file}: ${name}`);
  }
  fs.writeFileSync(p, t, "utf8");
}

const EDITS = {
  "AdminDashboardPage-DgTMoJ1J.js": [
    [
      "api client import",
      `R as UP,m as UIS}from"./index-DI5X4c9f.js";`,
      `R as UP,m as UIS,D as RGun,E as RGhttp}from"./index-DI5X4c9f.js";`,
    ],
    [
      "Expiring Bookings card (replaces the Avail component)",
      `function Avail({rows:r}){
  if(r.length===0)return e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"No workspaces are set up yet."});
  return e.jsx("div",{className:"avail",children:r.map(w=>{
    /* total===null is a type with no seat cap: there is nothing to divide by,
       so it reports how many are live, keeps the name as the API spells it and
       carries no occupancy bar. */
    const uncapped=w.total===null;
    const pct=!uncapped&&w.total>0?Math.round(w.occupied/w.total*100):0;
    return e.jsxs("div",{className:"avail__row",children:[
      e.jsxs("div",{className:"avail__head",children:[
        e.jsx("span",{className:"avail__name",children:uncapped?w.name:plural(w.name)}),
        e.jsx("span",{className:"avail__count",children:uncapped?(w.booked>0?\`\${w.active} active · \${w.booked} booked today\`:\`\${w.active} active\`):\`\${w.occupied} / \${w.total} occupied today\`})
      ]}),
      uncapped?null:e.jsx("div",{className:"avail__bar",children:e.jsx("span",{className:"avail__fill",style:{width:\`\${pct}%\`}})})
    ]},w.name)
  })})
}
`,
      `/* expiring-bookings kit (1 Dec 2026): "Expiring Bookings" replaces "Workspace Availability".
   The server (GET /dashboard/expiring-bookings) picks the rows: monthly Desk / Cabin bookings and Virtual
   Office terms whose last day is today .. today + window (IST), soonest first, with days left and a level.
   Window and badge thresholds are server settings (Dashboard.ExpiringBookings*: 30, 7, 2 days);
   EXPIRING_DAYS = null keeps the server's window. EXPIRING_ROWS is how many rows the card shows. */
const EXPIRING_ROWS=6,EXPIRING_DAYS=null;
const EXPDAY=new Intl.DateTimeFormat("en-IN",{timeZone:"UTC",day:"2-digit",month:"short",year:"numeric"});
function expiryDay(d){const[y,m,x]=String(d??"").slice(0,10).split("-").map(Number);return y?EXPDAY.format(new Date(Date.UTC(y,m-1,x))):""}
function expiryBadge(daysLeft,level){
  const n=Number(daysLeft)||0;
  return{label:n<=0?"Ends today":n===1?"1 day left":\`\${n} days left\`,tone:level==="danger"?"danger":level==="warning"?"warning":"neutral"}
}
function expiryLink(r){return r.kind==="Booking"?\`/admin/bookings?booking=\${r.id}\`:"/admin/passes/monthly"}
function Expiring({data:d}){
  if(d.error)return e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Expiring bookings could not be loaded."});
  const rows=d.items??[];
  if(rows.length===0)return e.jsx(p,{title:\`No bookings expire in the next \${d.windowDays??30} days\`,description:"Monthly desk and cabin bookings and Virtual Office terms appear here as their end date nears."});
  return e.jsxs(e.Fragment,{children:[
    e.jsx("div",{className:"booking-list","data-testid":"expiring-list",children:rows.map(r=>{
      const b=expiryBadge(r.daysLeft,r.level);
      return e.jsxs(n,{to:expiryLink(r),className:"booking-row","data-testid":"expiring-row",children:[
        e.jsxs("div",{style:{minWidth:0},children:[
          e.jsx("div",{className:"booking-row__who",children:r.customerName}),
          e.jsx("div",{className:"booking-row__what",children:[r.reference,r.workspaceTypeName,r.spaceName].filter(Boolean).join(" · ")}),
          e.jsx("div",{className:"booking-row__what",children:\`Starts \${expiryDay(r.startDate)} · Expires \${expiryDay(r.expiryDate)}\`})
        ]}),
        e.jsx("span",{className:\`badge badge--\${b.tone}\`,style:{flexShrink:0,whiteSpace:"nowrap"},"data-level":r.level,children:b.label})
      ]},\`\${r.kind}-\${r.id}\`)
    })}),
    d.totalCount>rows.length&&e.jsx("p",{className:"stat-card__hint",style:{margin:"var(--space-3) 0 0"},children:\`Showing \${rows.length} of \${d.totalCount} expiring in the next \${d.windowDays} days\`})
  ]})
}
`,
    ],
    [
      "state",
      `  const[avail,setAvail]=t.useState(null);
`,
      `  const[expiring,setExpiring]=t.useState(null);
  const canSeeTerms=[UP("BOOKING.VIEW"),UP("PASS.VIEW")].some(Boolean);
`,
    ],
    [
      "today's bookings without the availability data, and the expiring fetch",
      `    Promise.all([BK.list({page:1,pageSize:200,from:y,to:k,locationId:loc??void 0}),WS.list({page:1,pageSize:200}),WT.list()]).then(([bres,wres,types])=>{
      if(dead)return;
      const bookings=bres?.items??(Array.isArray(bres)?bres:[]),
        rows=(wres?.items??(Array.isArray(wres)?wres:[])).filter(w=>loc==null||w.locationId==null||w.locationId===loc),
        tl=Array.isArray(types)?types:types?.items??[];
      setToday(bookings.filter(b=>ISTD(b.startUtc)===k).sort((a,b)=>toUtc(a.startUtc)-toUtc(b.startUtc)));
      setAvail(CALC({bookings:bookings,workspaces:rows,types:tl,today:k}))
    }).catch(()=>{if(!dead){setToday([]);setAvail([])}});
    return()=>{dead=!0}
  },[loc]);
`,
      `    /* expiring-bookings kit: the availability card is gone, so only the bookings are fetched here. */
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
`,
    ],
    [
      "card",
      `      e.jsx(o,{title:"Workspace Availability",
        children:avail===null?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Loading…"})
          :e.jsx(Avail,{rows:avail})})`,
      `      e.jsx(o,{title:"Expiring Bookings",actions:e.jsx(n,{to:"/admin/bookings",className:"dash-link",children:"View All"}),
        children:!canSeeTerms?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Your role cannot view bookings or passes."})
          :expiring===null?e.jsx("p",{className:"stat-card__hint",style:{margin:0},children:"Loading…"})
          :e.jsx(Expiring,{data:expiring})})`,
    ],
  ],
};

for (const [file, edits] of Object.entries(EDITS)) patch(file, edits);

// ---- sw.js ------------------------------------------------------------------------------------------------
const swf = path.join(front, "sw.js");
let sw = fs.readFileSync(swf, "utf8");
const before = sw;
for (const f of Object.keys(EDITS)) {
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
if (sw !== before) fs.writeFileSync(swf, sw, "utf8");
console.log(`OK  - sw.js revisions ${REV}${sw === before ? " (already done)" : ""}`);
