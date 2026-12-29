"""crm-visitor-email kit: API checks, LOCAL Dev only (RegalisWorkSpace_Dev).

API = REGALIS_API_BASE (default http://127.0.0.1:81). Sign-ins: qa_accounts.py (temporary ADMIN and two
temporary CUSTOMER accounts, soft-deleted at the end). Test visitors and the test lead are deleted at the end.

  1 identify        no token 401; customer token links the visitor (UserId, IdentifiedUtc); same call again is a no-op;
                    staff token -> identified, stored (22 Dec rule); unknown key, blank key -> identified false
  2 list / detail   admin sees the customer's email ("Signed in") on the row and in the pop-up; anonymous rows have none
  3 enquiry         a visitor who sends the enquiry form with an email shows that email ("Enquiry")
  4 latest wins     a second customer signing in on the same browser replaces the first
  5 unchanged       page views still recorded; the old row fields are all still there
"""
import os, random, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, make_customer, one, q, sql
import qa_accounts, urllib.request, json

RUN = str(random.randint(10000, 99999))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"
results = []
KEYS = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {d}"), flush=True)


def visit(key=None, path="/login", new=True):
    req = urllib.request.Request(qa_accounts.API + "/public/visits", method="POST",
                                 data=json.dumps({"visitorKey": key, "path": path, "newVisit": new}).encode())
    req.add_header("Content-Type", "application/json"); req.add_header("User-Agent", UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())["data"]
    if d["visitorKey"] not in KEYS: KEYS.append(d["visitorKey"])
    return d["visitorKey"]


def vid(key): return one(f"SELECT VisitorId FROM TRN_CrmVisitor WHERE VisitorKey={q(key)}")
def stored(key): return sql(f"SELECT ISNULL(CONVERT(varchar(20),UserId),'~'), CASE WHEN IdentifiedUtc IS NULL THEN '~' ELSE 'set' END FROM TRN_CrmVisitor WHERE VisitorKey={q(key)}")[0]
def login(email, pw, portal):
    s, b = api("POST", "/auth/login", {"email": email, "password": pw, "portal": portal})
    return b["data"]["accessToken"] if s == 200 else None


def row_for(token, visitor_id):
    for page in range(1, 6):
        s, b = api("GET", f"/crm/visitors?days=7&page={page}&pageSize=200", token=token)
        if s != 200: return None
        for r in b["data"]["page"]["items"]:
            if r["visitorId"] == visitor_id: return r
        if not b["data"]["page"]["hasNext"]: break
    return None


staff = TempStaff(RUN)
lead_ids = []
try:
    print("run", RUN, "api", qa_accounts.API, flush=True)
    TOK, ADMIN_EMAIL, _, ADMIN_ID = admin_signin(staff)
    c1, c1_email, c1_pw = make_customer(staff, "cust1", f"QA CVE Customer {RUN} one")
    c2, c2_email, c2_pw = make_customer(staff, "cust2", f"QA CVE Customer {RUN} two")
    C1 = login(c1_email, c1_pw, "customer"); C2 = login(c2_email, c2_pw, "customer")
    check("0 two temporary customers sign in", bool(C1 and C2))

    # 1 identify
    k1 = visit(); visit(k1, "/register", False)
    s, _ = api("POST", "/public/visits/identify", {"visitorKey": k1})
    check("1a no token -> 401", s == 401, s)
    check("1b nothing stored without a token", stored(k1) == ["~", "~"], stored(k1))
    s, b = api("POST", "/public/visits/identify", {"visitorKey": k1}, token=C1)
    check("1c customer token -> 200 identified", s == 200 and b["data"]["identified"] is True, (s, b))
    check("1d DB: UserId = the customer, IdentifiedUtc set", stored(k1) == [str(c1), "set"], stored(k1))
    s, b = api("POST", "/public/visits/identify", {"visitorKey": k1}, token=C1)
    check("1e same call again -> still identified", s == 200 and b["data"]["identified"] is True, (s, b))
    k_staff = visit()
    s, b = api("POST", "/public/visits/identify", {"visitorKey": k_staff}, token=TOK)
    check("1f staff (admin) token -> identified, admin stored on the visitor", s == 200 and b["data"]["identified"] is True and stored(k_staff) == [str(ADMIN_ID), "set"], (s, b, stored(k_staff)))
    k_anon = visit()
    s, b = api("POST", "/public/visits/identify", {"visitorKey": "no-such-key-" + RUN}, token=C1)
    check("1g unknown key -> identified false", s == 200 and b["data"]["identified"] is False, (s, b))
    s, b = api("POST", "/public/visits/identify", {"visitorKey": ""}, token=C1)
    check("1h blank key -> identified false", s == 200 and b["data"]["identified"] is False, (s, b))

    # 2 list / detail
    r = row_for(TOK, int(vid(k1)))
    check("2a list row has the customer's email, source 'Signed in'", r and r.get("email") == c1_email and r.get("emailSource") == "Signed in", r)
    check("2b row still has every earlier field", r and all(k in r for k in ("visitorCode", "firstSeenUtc", "cameFrom", "landingPage", "pages", "city", "device", "visits", "leadId", "leadName", "highlight")), r)
    r3 = row_for(TOK, int(vid(k_staff)))
    check("2c2 staff row has the admin's email, source 'Signed in'", r3 and r3.get("email") == ADMIN_EMAIL and r3.get("emailSource") == "Signed in", r3)
    r2 = row_for(TOK, int(vid(k_anon)))
    check("2c anonymous row: no email", r2 is not None and r2.get("email") is None and r2.get("emailSource") is None, r2)
    s, b = api("GET", f"/crm/visitors/{vid(k1)}", token=TOK)
    check("2d visitor pop-up (detail) has the email", s == 200 and b["data"]["row"]["email"] == c1_email, (s, b))
    s, b = api("GET", "/crm/visitors?days=7&enquired=no&page=1&pageSize=5", token=TOK)
    check("2e filters unchanged (Did they enquire = Not yet -> 200)", s == 200, s)

    # 3 enquiry with an email
    s, b = api("GET", "/crm/options", token=TOK)
    looking = (b.get("data") or {}).get("lookingFor") or []
    k3 = visit(None, "/enquire")
    wemail = f"qa-cve-enq-{RUN}@example.test"
    enq = {"kind": "form", "name": f"QA CVE Enquiry {RUN}", "mobile": "+91" + "9" + RUN + "1234", "email": wemail,
           "lookingForId": looking[0]["lookingForId"] if looking else None, "contactConsent": True, "visitorKey": k3,
           "pagePath": "/enquire", "elapsedMs": 9000, "message": "QA visitor email check"}
    req = urllib.request.Request(qa_accounts.API + "/public/enquiries", method="POST", data=json.dumps(enq).encode())
    req.add_header("Content-Type", "application/json"); req.add_header("User-Agent", UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp: s = resp.status
    except urllib.error.HTTPError as e: s = e.code
    lid = one(f"SELECT LeadId FROM TRN_CrmLead WHERE Name={q(enq['name'])}")
    if lid: lead_ids.append(int(lid))
    r3 = row_for(TOK, int(vid(k3)))
    check("3a enquiry sent, lead created and linked", s in (200, 201) and bool(lid) and r3 and r3.get("leadId") == int(lid), (s, lid, r3))
    check("3b row shows the enquiry email, source 'Enquiry'", r3 and r3.get("email") == wemail and r3.get("emailSource") == "Enquiry", r3)

    # 4 latest sign-in wins
    s, b = api("POST", "/public/visits/identify", {"visitorKey": k1}, token=C2)
    r = row_for(TOK, int(vid(k1)))
    check("4 a second customer on the same browser replaces the first", s == 200 and stored(k1)[0] == str(c2) and r and r["email"] == c2_email, (stored(k1), r))

    # 5 unchanged
    check("5 page views still recorded (2 for the first browser)", one(f"SELECT COUNT(*) FROM TRN_CrmPageView WHERE VisitorId={vid(k1)}") == "2")
finally:
    try:
        ids = ",".join(str(x) for x in lead_ids) or "0"
        keys = ",".join(q(k) for k in KEYS) or "N''"
        sql(f"""DECLARE @v TABLE (id bigint); INSERT INTO @v SELECT VisitorId FROM TRN_CrmVisitor WHERE VisitorKey IN ({keys});
DELETE FROM TRN_CrmLeadActivity WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmFollowUp WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLeadConsent WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmNotification WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmWhatsAppRef WHERE VisitorId IN (SELECT id FROM @v); DELETE FROM TRN_CrmPageView WHERE VisitorId IN (SELECT id FROM @v);
UPDATE TRN_CrmLead SET VisitorId=NULL WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmVisitor WHERE VisitorId IN (SELECT id FROM @v);
DELETE FROM TRN_CrmLead WHERE LeadId IN ({ids});""")
        left = one(f"SELECT COUNT(*) FROM TRN_CrmVisitor WHERE VisitorKey IN ({keys})")
    except BaseException as e:
        left = f"cleanup stopped: {e}"
    n = staff.remove()
    print(f"cleanup: {len(KEYS)} test visitors and {len(lead_ids)} test lead deleted ({left} visitors left); {n} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
