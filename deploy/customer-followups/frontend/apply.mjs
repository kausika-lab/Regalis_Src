// customer-followups kit (16 Dec 2026): frontend part.
//   node apply.mjs <frontend dir>
// Idempotent; every edit must match exactly once or the file is not written. CRLF line ends are kept.
//
//   assets/CustomerFollowUps-CF1.js            new chunk (copied): the customer section of CRM -> Follow-ups, the
//                                              customer cards for the board columns and their Done dialog
//   assets/AdminCustomersPages-IA5T7i_C.js     Customers list: a "Follow-ups" button after View and Ledger on each
//                                              row; the profile header gets one next to Ledger. Both open
//                                              /admin/crm/follow-ups?customer=<id> (shown with CRM.VIEW). The list
//                                              keeps its page / search / status / sort for the browser tab
//                                              (sessionStorage), so "Back to Customers" lands where you were.
//   assets/CrmPages-CRM1.js                    Follow-ups page: the customer section above the board; customer
//                                              follow-ups join the Overdue / Today / Next 7 days columns and the
//                                              Overdue / Due today / Next 7 days numbers
//   sw.js                                      precache: CustomerFollowUps-CF1 added, the two pages' revisions bumped
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const front = process.argv[2];
if (!front) throw new Error("usage: node apply.mjs <frontend dir>");
const here = path.dirname(fileURLToPath(import.meta.url));

for (const name of ["CustomerFollowUps-CF1.js"]) {
  fs.copyFileSync(path.join(here, "assets", name), path.join(front, "assets", name));
  console.log(`OK  - assets/${name} copied`);
}

function patch(rel, edits) {
  const p = path.join(front, rel);
  if (!fs.existsSync(p)) throw new Error(`${rel} not found in ${front}`);
  const raw = fs.readFileSync(p, "utf8");
  const crlf = raw.includes("\r\n");
  let t = crlf ? raw.replace(/\r\n/g, "\n") : raw;
  for (const [name, from, to] of edits) {
    if (typeof from === "function") {
      t = from(t);
      console.log(`OK  - ${rel}: ${name}`);
      continue;
    }
    if (t.split(to).length - 1 === 1) { console.log(`OK  - ${rel}: ${name} (already done)`); continue; }
    const n = t.split(from).length - 1;
    if (n !== 1) throw new Error(`${rel}: '${name}' expected 1 match, found ${n}; nothing written for this file`);
    t = t.split(from).join(to);
    console.log(`OK  - ${rel}: ${name}`);
  }
  fs.writeFileSync(p, crlf ? t.replace(/\n/g, "\r\n") : t, "utf8");
}

const FU_BUTTON_ROW = `,
                  /* customer-followups kit: this customer's follow-ups on CRM -> Follow-ups */
                  canFollowUps &&
                    el(
                      Button,
                      {
                        size: "sm",
                        variant: "ghost",
                        onClick: (event) => {
                          event.stopPropagation();
                          navigate("/admin/crm/follow-ups?customer=" + row.userId);
                        }
                      },
                      "Follow-ups"
                    )`;

patch("assets/AdminCustomersPages-IA5T7i_C.js", [
  [
    "list: CRM permission",
    `function AdminCustomersPage() {
  const toast = useToast();
  const navigate = useNavigate();
`,
    `function AdminCustomersPage() {
  const toast = useToast();
  const navigate = useNavigate();
  // customer-followups kit: "Follow-ups" opens CRM -> Follow-ups with the customer chosen.
  const canFollowUps = usePermission("CRM.VIEW");
`,
  ],
  [
    "list: keep filters for the tab",
    `  const [page, setPage] = React.useState(1);
  const [search, setSearch] = React.useState("");
  const [status, setStatus] = React.useState("");
  const [sort, setSort] = React.useState("");
  const debouncedSearch = useDebounce(search, 350);
`,
    `  // customer-followups kit: page / search / status / sort are kept for this browser tab, so coming back from a
  // customer, their ledger or their CRM follow-ups lands on the same list.
  const saved = React.useMemo(() => {
    try {
      return JSON.parse(sessionStorage.getItem("rg.admin.customers.list") || "{}") || {};
    } catch {
      return {};
    }
  }, []);
  const [page, setPage] = React.useState(Number(saved.page) > 0 ? Number(saved.page) : 1);
  const [search, setSearch] = React.useState(typeof saved.search === "string" ? saved.search : "");
  const [status, setStatus] = React.useState(typeof saved.status === "string" ? saved.status : "");
  const [sort, setSort] = React.useState(typeof saved.sort === "string" ? saved.sort : "");
  const debouncedSearch = useDebounce(search, 350);
  React.useEffect(() => {
    sessionStorage.setItem("rg.admin.customers.list", JSON.stringify({ page, search, status, sort }));
  }, [page, search, status, sort]);
`,
  ],
  [
    "list: Follow-ups button",
    `                        navigate("/admin/billing/ledger/customer/" + row.userId);
                      }
                    },
                    "Ledger"
                  )`,
    `                        navigate("/admin/billing/ledger/customer/" + row.userId);
                      }
                    },
                    "Ledger"
                  )${FU_BUTTON_ROW}`,
  ],
  [
    "profile: CRM permission",
    `  const canViewTickets = usePermission("TICKET.VIEW");
`,
    `  const canViewTickets = usePermission("TICKET.VIEW");
  const canFollowUps = usePermission("CRM.VIEW"); // customer-followups kit
`,
  ],
  [
    "profile: Follow-ups button",
    `        el(Button, { variant: "outline", onClick: () => navigate("/admin/billing/ledger/customer/" + customerId) }, "Ledger"),
`,
    `        el(Button, { variant: "outline", onClick: () => navigate("/admin/billing/ledger/customer/" + customerId) }, "Ledger"),
        canFollowUps && el(Button, { variant: "outline", onClick: () => navigate("/admin/crm/follow-ups?customer=" + customerId) }, "Follow-ups"), // customer-followups kit
`,
  ],
]);

patch("assets/CrmPages-CRM1.js", [
  [
    "import the customer chunk",
    `import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";
`,
    `import { E as EmptyState } from "./EmptyState-B4UbbVj4.js";
import { useCustomerFollowUps, customerBoardStats, CustomerFollowUpsSection, CustomerFuCard, CustomerDoneDialog } from "./CustomerFollowUps-CF1.js";
`,
  ],
  [
    "follow-ups: customer state",
    `  const [scope, setScope] = React.useState("mine");
  const [data, setData] = React.useState(null);
  const [dlg, setDlg] = React.useState(null);
`,
    `  const [scope, setScope] = React.useState("mine");
  const [data, setData] = React.useState(null);
  const [dlg, setDlg] = React.useState(null);
  // customer-followups kit: the customer chosen (?customer=) and customer follow-ups for the columns.
  const cfu = useCustomerFollowUps(scope);
  const [cdlg, setCdlg] = React.useState(null);
`,
  ],
  [
    "follow-ups: columns take customer cards",
    `  const col = (title, list, empty) => el(Card, { title: \`\${title} (\${list.length})\` }, list.length ? list.map(card) : el("p", { style: MUTED }, empty));
`,
    `  // customer-followups kit: customer follow-ups join the columns in due order (never-contacted leads first).
  const col = (title, list, empty, extra) => {
    const items = [
      ...list.map((f) => ({ at: f.neverContacted || !f.dueUtc ? -Infinity : new Date(f.dueUtc).getTime(), node: card(f) })),
      ...(extra || []).map((f) => ({ at: new Date(f.dueUtc).getTime(), node: el(CustomerFuCard, { key: "c" + f.customerFollowUpId, f, me, onOpen: cfu.select, onDone: setCdlg }) }))
    ].sort((a, b) => a.at - b.at);
    return el(Card, { title: \`\${title} (\${items.length})\` }, items.length ? items.map((i) => i.node) : el("p", { style: MUTED }, empty));
  };
  const cb = cfu.board || { overdue: [], today: [], week: [] };
  const cs = customerBoardStats(cfu.board);
`,
  ],
  [
    "follow-ups: customer section",
    `          el(
            "div",
            { className: "crm-cards" },
            el(Stat, { label: "Overdue", value: data.overdueCount, red: data.overdueCount > 0, sub: data.oldestOverdueMinutes != null ? \`oldest \${mins(data.oldestOverdueMinutes)} late\` : "nothing late" }),
            el(Stat, { label: "Due today", value: data.dueToday, sub: \`\${data.dueTodayCalls} calls · \${data.dueTodayEmails} emails\` }),
            el(Stat, { label: "Next 7 days", value: data.next7, sub: \`across \${data.next7Owners} owner\${data.next7Owners === 1 ? "" : "s"}\` }),`,
    `          el(CustomerFollowUpsSection, { cfu, opt }),
          el("div", { style: { height: 12 } }),
          el(
            "div",
            { className: "crm-cards" },
            el(Stat, { label: "Overdue", value: data.overdueCount + cs.overdue, red: data.overdueCount + cs.overdue > 0, sub: data.oldestOverdueMinutes != null || cs.oldestLate ? \`oldest \${mins(Math.max(data.oldestOverdueMinutes || 0, cs.oldestLate || 0))} late\` : "nothing late" }),
            el(Stat, { label: "Due today", value: data.dueToday + cs.dueToday, sub: \`\${data.dueTodayCalls + cs.calls} calls · \${data.dueTodayEmails + cs.emails} emails\` }),
            el(Stat, { label: "Next 7 days", value: data.next7 + cs.next7, sub: \`across \${data.next7Owners} owner\${data.next7Owners === 1 ? "" : "s"}\${cs.next7 ? \` · \${cs.next7} for customers\` : ""}\` }),`,
  ],
  [
    "follow-ups: columns",
    `col("Overdue", data.overdue, "Nothing overdue."), col("Today", data.today, "Nothing else due today."), col("Next 7 days", data.week, "Nothing planned this week.")`,
    `col("Overdue", data.overdue, "Nothing overdue.", cb.overdue), col("Today", data.today, "Nothing else due today.", cb.today), col("Next 7 days", data.week, "Nothing planned this week.", cb.week)`,
  ],
  [
    "follow-ups: customer Done dialog",
    `    dlg && el(DoneDialog, { followUp: dlg, opt, onClose: () => setDlg(null), onDone: () => { setDlg(null); load(); } })
  );`,
    `    dlg && el(DoneDialog, { followUp: dlg, opt, onClose: () => setDlg(null), onDone: () => { setDlg(null); load(); } }),
    cdlg && el(CustomerDoneDialog, { followUp: cdlg, onClose: () => setCdlg(null), onDone: () => { setCdlg(null); cfu.reload(); } })
  );`,
  ],
]);

// sw.js: the two pages' revisions are set whatever they were (other kits bump them too), and the chunk is added once.
const rev = (t, url, r) => {
  const re = new RegExp(`\\{url:"${url.replace(/[.]/g, "\\.")}",revision:"[^"]*"\\}`);
  if (!re.test(t)) throw new Error(`sw.js: no precache entry for ${url}`);
  return t.replace(re, `{url:"${url}",revision:"${r}"}`);
};
patch("sw.js", [
  [
    "precache revisions",
    (t) => {
      t = rev(t, "assets/AdminCustomersPages-IA5T7i_C.js", "customer-followups-1");
      t = rev(t, "assets/CrmPages-CRM1.js", "customer-followups-1");
      if (!t.includes(`{url:"assets/CustomerFollowUps-CF1.js"`))
        t = t.replace(`{url:"assets/CrmPages-CRM1.js",revision:"customer-followups-1"}`, `{url:"assets/CrmPages-CRM1.js",revision:"customer-followups-1"},{url:"assets/CustomerFollowUps-CF1.js",revision:"customer-followups-1"}`);
      return t;
    },
  ],
]);
