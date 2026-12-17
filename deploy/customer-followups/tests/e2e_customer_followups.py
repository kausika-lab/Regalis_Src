"""customer-followups kit (16 Dec 2026): API + DB checks, LOCAL stack only.
CFU_API (default http://127.0.0.1:83/api) -> Dev DB RegalisWorkSpace_Dev.

Admin -> Customers -> "Follow-ups" opens CRM -> Follow-ups with the customer chosen. A customer's follow-ups are
their own list (/api/crm/customer-follow-ups, TRN_CrmCustomerFollowUp), not CRM leads.

  A  setup: a throwaway lead converted into a customer (so the customer has lead history); a Sales user
  B  the customer: details, nothing pending, the old lead shown as history (read only)
  C  add: refused in the past / with no task / over 500 characters / for a non-customer; a call is added, owner me
  D  owner: admin may give it to someone else; Sales may not; Sales may add their own
  E  board: today / next 7 days placement; Mine shows own + unassigned only; Everyone needs VIEWALL
  F  not a lead: no new TRN_CrmLead row, the customer is not in Leads search, lead board unchanged
  G  done: outcome required; done with a note moves it to Done with the outcome text; a next one is set
  H  overdue: due 2 h ago -> Overdue column, isOverdue, late minutes
  I  reminder: the owner gets one "Customer follow-up due" CRM alert (no lead link), once  [CFU_SKIP_WAIT=1 skips]
  J  search: by name, email and mobile; a 1-character search returns nothing
  K  permissions: no token 401; Sales cannot mark another person's follow-up done; unknown id 404
Everything it made is removed at the end (follow-ups and alerts hard-deleted, lead hard-deleted, users soft-deleted).
Env: REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD, CFU_API."""
import datetime as dt, json, os, random, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
sys.stdout.reconfigure(encoding="utf-8")

API = os.environ.get("CFU_API", "http://127.0.0.1:83/api")
SQL = ["sqlcmd", "-S", r"localhost\SQLEXPRESS2025", "-E", "-C", "-d", "RegalisWorkSpace_Dev", "-I", "-b", "-h", "-1", "-W", "-s", "\t"]
RUN = str(random.randint(10000, 99999))
TAG = "QACF" + RUN
ADMIN = (os.environ.get("REGALIS_ADMIN_EMAIL"), os.environ.get("REGALIS_ADMIN_PASSWORD"))
if not all(ADMIN): raise SystemExit("set REGALIS_ADMIN_EMAIL / REGALIS_ADMIN_PASSWORD")

results = []
def check(n, ok, d=""): results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  -> " + str(d)[:700]), flush=True)
def sql(q):
    out = subprocess.run(SQL + ["-Q", "SET NOCOUNT ON;" + q], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0: raise SystemExit("SQL failed: " + q[:150] + " :: " + out.stdout + out.stderr)
    return [[c.strip() for c in l.split("\t")] for l in out.stdout.strip().splitlines() if l.strip()]
def one(q):
    r = sql(q); return r[0][0] if r else None
def call(method, path, token=None, body=None, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for k in range(10):
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if token: req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=90) as r: return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(10 + 5 * k); continue
            try: return e.code, json.loads(e.read() or b"{}")
            except Exception: return e.code, {}
    raise SystemExit("rate limited")
def msg(b): return " ".join([b.get("message") or ""] + [e.get("message", "") for e in (b.get("errors") or [])])
def login(email, pw):
    s, b = call("POST", "/auth/login", body={"email": email, "password": pw, "portal": "admin"})
    if s != 200: raise SystemExit(f"login {email} failed {s} {msg(b)}")
    return b["data"]["accessToken"]
def iso(d): return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
NOW = dt.datetime.now(dt.timezone.utc)
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

admin = login(*ADMIN)
ADMIN_ID = int(one(f"SELECT UserId FROM MST_User WHERE Email='{ADMIN[0]}'"))
T0 = one("SELECT CONVERT(varchar(30), DATEADD(SECOND, -5, SYSUTCDATETIME()), 126)")
cust_id = sales_id = lead_id = None
try:
    # ── A setup ──
    s, b = call("GET", "/crm/options", admin)
    opt = b["data"]; src = {x["code"]: x["sourceId"] for x in opt["sources"]}
    mob = "9" + RUN + "1234"
    s, b = call("POST", "/crm/leads", admin, {"sourceId": src["PHONE"], "name": f"{TAG} Meera", "mobile": "+91 " + mob, "assignTo": "me"})
    check("A1 throwaway lead made", s in (200, 201), (s, msg(b)))
    lead_id = b["data"]["row"]["leadId"]
    cust_email = f"{TAG.lower()}@example.test"
    s, b = call("POST", f"/crm/leads/{lead_id}/convert", admin, {"email": cust_email, "customerType": "company", "createCustomer": True, "carryQuotation": False})
    check("A2 converted into a customer", s == 200 and b["data"]["customerId"] > 0, (s, msg(b)))
    cust_id = b["data"]["customerId"]
    sales_role = one("SELECT RoleId FROM MST_Role WHERE RoleCode='SALES'")
    pw = "Cfu#E2e" + RUN + "x"
    s, b = call("POST", "/users", admin, {"fullName": f"{TAG} Sales", "email": f"{TAG.lower()}-sales@example.test", "mobileNumber": f"+9190002{RUN}",
                                         "password": pw, "userType": 3, "roleIds": [int(sales_role)], "companyName": None, "defaultLocationId": None})
    check("A3 Sales user made", s in (200, 201), (s, msg(b)))
    sales_id = b["data"]["userId"]
    sql(f"UPDATE MST_User SET MustChangePassword=0 WHERE UserId={sales_id}")
    sales = login(f"{TAG.lower()}-sales@example.test", pw)
    leads_before = int(one("SELECT COUNT(*) FROM TRN_CrmLead"))

    # ── B the customer ──
    s, b = call("GET", f"/crm/customer-follow-ups/customers/{cust_id}", admin)
    d = b.get("data") or {}
    c = d.get("customer") or {}
    check("B1 opens for the customer", s == 200 and c.get("customerId") == cust_id, (s, msg(b)))
    check("B2 their details: name, email, mobile", c.get("fullName") == f"{TAG} Meera" and c.get("email") == cust_email and mob in (c.get("mobile") or "").replace(" ", ""), c)
    check("B3 nothing pending or done yet", d.get("pending") == [] and d.get("done") == [], d)
    check("B4 the lead they came from is shown as history", any(l["leadId"] == lead_id and l["isClosed"] for l in d.get("leads", [])), d.get("leads"))

    # ── C add ──
    def add(token, body, cid=None):
        return call("POST", f"/crm/customer-follow-ups/customers/{cid or cust_id}", token, body)
    s, b = add(admin, {"dueUtc": iso(NOW - dt.timedelta(hours=2)), "whatToDo": f"{TAG} past", "kind": "call"})
    check("C1 a time in the past is refused", s == 422, (s, msg(b)))
    s, b = add(admin, {"dueUtc": iso(NOW + dt.timedelta(hours=2)), "whatToDo": "  ", "kind": "call"})
    check("C2 no task is refused", s == 422, (s, msg(b)))
    s, b = add(admin, {"dueUtc": iso(NOW + dt.timedelta(hours=2)), "whatToDo": TAG + "x" * 500, "kind": "call"})
    check("C3 over 500 characters is refused", s == 422, (s, msg(b)))
    s, b = add(admin, {"dueUtc": iso(NOW + dt.timedelta(hours=2)), "whatToDo": f"{TAG} staff", "kind": "call"}, cid=sales_id)
    check("C4 a staff user is not a customer (404)", s == 404, (s, msg(b)))
    # Today, unless it is late evening in IST: then it goes in Next 7 days. Either way it must be on the board.
    due1 = NOW + dt.timedelta(minutes=30)
    s, b = add(admin, {"dueUtc": iso(due1), "whatToDo": f"{TAG} renew the cabin", "kind": "call"})
    p = (b.get("data") or {}).get("pending") or []
    f1 = next((x for x in p if x["whatToDo"] == f"{TAG} renew the cabin"), None)
    check("C5 a call is added and pending", s == 200 and f1 and f1["kind"] == "call", (s, msg(b)))
    check("C6 owner is me, set by me", f1 and f1["ownerUserId"] == ADMIN_ID and f1["createdByName"], f1)
    check("C7 stored with the customer", one(f"SELECT COUNT(*) FROM TRN_CrmCustomerFollowUp WHERE CustomerId={cust_id} AND WhatToDo LIKE '{TAG}%'") == "1")

    # ── D owner ──
    due2 = NOW + dt.timedelta(days=3)
    s, b = add(admin, {"dueUtc": iso(due2), "whatToDo": f"{TAG} email the invoice", "kind": "email", "ownerUserId": sales_id})
    f2 = next((x for x in (b.get("data") or {}).get("pending", []) if x["whatToDo"] == f"{TAG} email the invoice"), None)
    check("D1 admin gives one to the Sales user (email)", s == 200 and f2 and f2["ownerUserId"] == sales_id and f2["kind"] == "email", (s, msg(b)))
    s, b = add(sales, {"dueUtc": iso(due2), "whatToDo": f"{TAG} sales to admin", "kind": "call", "ownerUserId": ADMIN_ID})
    check("D2 Sales may not give one to someone else (403)", s == 403, (s, msg(b)))
    s, b = add(sales, {"dueUtc": iso(NOW + dt.timedelta(days=2)), "whatToDo": f"{TAG} sales own", "kind": "call"})
    f3 = next((x for x in (b.get("data") or {}).get("pending", []) if x["whatToDo"] == f"{TAG} sales own"), None)
    check("D3 Sales adds their own", s == 200 and f3 and f3["ownerUserId"] == sales_id, (s, msg(b)))
    s, b = call("GET", f"/crm/customer-follow-ups/customers/{cust_id}", admin)
    check("D4 pending is in due order", [x["dueUtc"] for x in b["data"]["pending"]] == sorted(x["dueUtc"] for x in b["data"]["pending"]))

    # ── E board ──
    def board(token, scope):
        s, b = call("GET", "/crm/customer-follow-ups/board", token, params={"scope": scope})
        return s, (b.get("data") or {})
    def where(bd, fid):
        for k in ("overdue", "today", "week"):
            if any(x["customerFollowUpId"] == fid for x in bd.get(k, [])): return k
        return None
    s, bd = board(admin, "all")
    late_ist = (NOW + dt.timedelta(minutes=30)).astimezone(IST).date() != NOW.astimezone(IST).date()
    check("E1 everyone: the call is in Today (or Next 7 days late at night)", s == 200 and where(bd, f1["customerFollowUpId"]) == ("week" if late_ist else "today"), bd)
    check("E2 everyone: the email in 3 days is in Next 7 days", where(bd, f2["customerFollowUpId"]) == "week")
    card = next(x for k in ("today", "week") for x in bd[k] if x["customerFollowUpId"] == f1["customerFollowUpId"])
    check("E3 a card carries the customer's name and id", card["customerName"] == f"{TAG} Meera" and card["customerId"] == cust_id, card)
    s, bd = board(admin, "mine")
    check("E4 mine (admin): own one shown, Sales' ones not", where(bd, f1["customerFollowUpId"]) and not where(bd, f2["customerFollowUpId"]) and not where(bd, f3["customerFollowUpId"]))
    s, bd = board(sales, "all")
    check("E5 Sales asking for everyone gets only their own", s == 200 and where(bd, f2["customerFollowUpId"]) and where(bd, f3["customerFollowUpId"]) and not where(bd, f1["customerFollowUpId"]), bd)
    s, bd = board(admin, "all")
    check("E6 nothing after 8 days is on the board", all(dt.datetime.fromisoformat(x["dueUtc"].replace("Z", "+00:00")) < NOW + dt.timedelta(days=9) for x in bd["week"]))

    # ── F not a lead ──
    check("F1 no new CRM lead was made", int(one("SELECT COUNT(*) FROM TRN_CrmLead")) == leads_before)
    s, b = call("GET", "/crm/follow-ups", admin, params={"scope": "all"})
    flat = json.dumps(b.get("data") or {})
    check("F2 the lead board does not show the customer follow-ups", s == 200 and TAG + " renew" not in flat and TAG + " email" not in flat)
    s, b = call("GET", "/crm/leads", admin, params={"search": TAG})
    rows = (b.get("data") or {}).get("items") or (b.get("data") or {}).get("rows") or []
    check("F3 Leads search shows only the old (won) lead, nothing new", s == 200 and all(r.get("leadId") == lead_id for r in rows), rows)

    # ── G done ──
    s, b = call("POST", f"/crm/customer-follow-ups/{f1['customerFollowUpId']}/done", admin, {"outcome": "", "note": None, "next": None})
    check("G1 done without an outcome is refused", s == 422, (s, msg(b)))
    s, b = call("POST", f"/crm/customer-follow-ups/{f1['customerFollowUpId']}/done", admin,
                {"outcome": "spoke", "note": "wants 2 seats", "next": {"dueUtc": iso(NOW + dt.timedelta(days=5)), "whatToDo": f"{TAG} send the renewal quote", "kind": "email"}})
    d = b.get("data") or {}
    done = next((x for x in d.get("done", []) if x["customerFollowUpId"] == f1["customerFollowUpId"]), None)
    check("G2 marked done: in Done with the outcome and note", s == 200 and done and done["isDone"] and done["outcome"] == "Spoke to them: wants 2 seats" and done["doneByName"], (s, msg(b), done))
    nxt = next((x for x in d.get("pending", []) if x["whatToDo"] == f"{TAG} send the renewal quote"), None)
    check("G3 the next one is set, same owner, email", nxt and nxt["ownerUserId"] == ADMIN_ID and nxt["kind"] == "email", d.get("pending"))
    s, b = call("POST", f"/crm/customer-follow-ups/{f1['customerFollowUpId']}/done", admin, {"outcome": "spoke"})
    check("G4 done twice is refused", s == 422, (s, msg(b)))
    s, b = call("POST", f"/crm/customer-follow-ups/{f3['customerFollowUpId']}/done", admin, {"outcome": "no-answer"})
    check("G5 a manager may mark Sales' one done, no next needed", s == 200 and any(x["customerFollowUpId"] == f3["customerFollowUpId"] and x["outcome"] == "No answer" for x in b["data"]["done"]), (s, msg(b)))
    s, bd = board(admin, "all")
    check("G6 done ones leave the board", not where(bd, f1["customerFollowUpId"]) and not where(bd, f3["customerFollowUpId"]))

    # ── H overdue ──
    sql(f"UPDATE TRN_CrmCustomerFollowUp SET DueUtc = DATEADD(HOUR, -2, SYSUTCDATETIME()) WHERE CustomerFollowUpId={nxt['customerFollowUpId']}")
    s, bd = board(admin, "all")
    o = next((x for x in bd.get("overdue", []) if x["customerFollowUpId"] == nxt["customerFollowUpId"]), None)
    check("H1 due 2 h ago -> Overdue column", o is not None, bd.get("overdue"))
    check("H2 isOverdue and about 120 minutes late", o and o["isOverdue"] and 110 <= o["lateMinutes"] <= 135, o)
    s, b = call("GET", f"/crm/customer-follow-ups/customers/{cust_id}", admin)
    check("H3 the customer's list marks it overdue", any(x["customerFollowUpId"] == nxt["customerFollowUpId"] and x["isOverdue"] for x in b["data"]["pending"]))

    # ── I reminder ──
    if os.environ.get("CFU_SKIP_WAIT") == "1":
        print("SKIP I reminder wait (CFU_SKIP_WAIT=1)")
    else:
        q = f"SELECT COUNT(*) FROM TRN_CrmNotification WHERE Kind='customer.followup.due' AND RecipientUserId={ADMIN_ID} AND Body='{TAG} send the renewal quote'"
        t = time.time()
        while time.time() - t < 330 and one(q) == "0": time.sleep(10)
        check("I1 the owner gets one CRM alert within 5 minutes", one(q) == "1", f"waited {int(time.time() - t)} s")
        row = sql(f"SELECT ISNULL(CONVERT(varchar(20), LeadId), 'null'), Title FROM TRN_CrmNotification WHERE Kind='customer.followup.due' AND Body='{TAG} send the renewal quote'")
        check("I2 alert has no lead and names the customer", row and row[0][0] == "null" and row[0][1] == f"Customer follow-up due: {TAG} Meera", row)
        check("I3 the follow-up is marked reminded", one(f"SELECT COUNT(*) FROM TRN_CrmCustomerFollowUp WHERE CustomerFollowUpId={nxt['customerFollowUpId']} AND RemindedUtc IS NOT NULL") == "1")
        s, b = call("GET", "/crm/follow-ups", admin, params={"scope": "mine"})
        check("I4 it is in Your CRM alerts on the Follow-ups page", any(a["title"] == f"Customer follow-up due: {TAG} Meera" and a.get("leadId") is None for a in b["data"]["alerts"]), b["data"].get("alerts", [])[:3])

    # ── J search ──
    def search(t):
        s, b = call("GET", "/crm/customer-follow-ups/customers", admin, params={"search": t})
        return s, [x["customerId"] for x in (b.get("data") or [])]
    s, ids = search(f"{TAG} Mee"); check("J1 by name", s == 200 and cust_id in ids, ids)
    s, ids = search(cust_email.upper()); check("J2 by email (any case)", cust_id in ids, ids)
    s, ids = search(mob[-6:]); check("J3 by mobile digits", cust_id in ids, ids)
    s, ids = search(f"{TAG} Sales"); check("J4 staff are not offered", sales_id not in ids, ids)
    s, ids = search("Q"); check("J5 one character returns nothing", s == 200 and ids == [], ids)

    # ── K permissions ──
    s, _ = call("GET", f"/crm/customer-follow-ups/customers/{cust_id}")
    check("K1 no token -> 401", s == 401, s)
    s, b = call("POST", f"/crm/customer-follow-ups/{nxt['customerFollowUpId']}/done", sales, {"outcome": "spoke"})
    check("K2 Sales cannot mark the admin's one done (403)", s == 403, (s, msg(b)))
    s, b = call("POST", f"/crm/customer-follow-ups/{f2['customerFollowUpId']}/done", sales, {"outcome": "sent-email"})
    check("K3 Sales marks their own done", s == 200, (s, msg(b)))
    s, _ = call("GET", "/crm/customer-follow-ups/customers/999999999", admin)
    check("K4 unknown customer -> 404", s == 404, s)
    s, _ = call("POST", "/crm/customer-follow-ups/999999999/done", admin, {"outcome": "spoke"})
    check("K5 unknown follow-up -> 404", s == 404, s)
finally:
    if cust_id:
        sql(f"DELETE FROM TRN_CrmCustomerFollowUp WHERE CustomerId={cust_id}")
    sql(f"DELETE FROM TRN_CrmNotification WHERE Kind='customer.followup.due' AND Body LIKE '{TAG}%'")
    if lead_id:
        sql(f"DELETE FROM TRN_CrmLeadActivity WHERE LeadId={lead_id}; DELETE FROM TRN_CrmFollowUp WHERE LeadId={lead_id};"
            f"DELETE FROM TRN_CrmLeadConsent WHERE LeadId={lead_id}; DELETE FROM TRN_CrmNotification WHERE LeadId={lead_id}; DELETE FROM TRN_CrmLead WHERE LeadId={lead_id};")
    for uid in [cust_id, sales_id]:
        if uid: call("DELETE", f"/users/{uid}", admin)
    left = one(f"SELECT COUNT(*) FROM TRN_CrmCustomerFollowUp WHERE WhatToDo LIKE '{TAG}%'")
    print(f"cleanup: test follow-ups left = {left}")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
