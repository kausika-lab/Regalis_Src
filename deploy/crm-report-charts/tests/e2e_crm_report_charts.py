"""crm-report-charts kit: API checks, LOCAL Dev only (RegalisWorkSpace_Dev).

API = REGALIS_API_BASE (default http://127.0.0.1:81). A temporary ADMIN creates five leads (it owns them, and no
other lead, so its Owner filter isolates them); their dates, source and outcome are then set in SQL to fixed days in
November 2026. A temporary SALES user (no CRM.REPORTS.VIEW) checks the 403. Everything is removed at the end.

  L1 Phone  created 3 Nov
  L2 Phone  created 4 Nov, won 20 Nov
  L3 Phone  created 10 Nov, lost 12 Nov
  L4 Phone  created 28 Oct (before the range), won 5 Nov
  L5 Email  created 25 Nov
"""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, one, q, sql
import qa_accounts, urllib.request

RUN = str(random.randint(10000, 99999))
results = []
LEADS = []


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {str(d)[:500]}"), flush=True)


def qs(d): return "?" + "&".join(f"{k}={v}" for k, v in d.items() if v is not None)


staff = TempStaff(RUN)
try:
    print("run", RUN, "api", qa_accounts.API, flush=True)
    TOK, _, _, OWNER = admin_signin(staff)
    _, sales_email, sales_pw = staff.make("sales", "SALES", f"QA CRC Sales {RUN}")
    s, b = api("POST", "/auth/login", {"email": sales_email, "password": sales_pw, "portal": "admin"})
    SALES = b["data"]["accessToken"] if s == 200 else None
    opt = api("GET", "/crm/options", token=TOK)[1]["data"]
    src = {x["code"]: x["sourceId"] for x in opt["sources"]}
    lost_reason = opt["lostReasons"][0]["lostReasonId"]
    plan = [("L1", "PHONE", "2026-11-03 10:00", None, None), ("L2", "PHONE", "2026-11-04 10:00", "2026-11-20 10:00", None),
            ("L3", "PHONE", "2026-11-10 10:00", None, "2026-11-12 10:00"), ("L4", "PHONE", "2026-10-28 10:00", "2026-11-05 10:00", None),
            ("L5", "EMAIL", "2026-11-25 10:00", None, None)]
    for i, (tag, code, created, won, lost) in enumerate(plan):
        s, b = api("POST", "/crm/leads", {"sourceId": src[code], "name": f"QA CRC {tag} {RUN}", "mobile": f"+91 9{RUN}{i}111"[:17], "assignTo": "me"}, token=TOK)
        d0 = b.get("data") or {}
        lid = d0.get("leadId") or (d0.get("row") or {}).get("leadId")
        if not lid: raise SystemExit(f"lead {tag}: {s} {b}")
        LEADS.append(int(lid))
        # IST 10:00 = UTC 04:30
        sets = [f"CreatedDate=DATEADD(MINUTE,-330,'{created}')", f"OwnerUserId={OWNER}"]
        if won: sets.append(f"ConvertedUtc=DATEADD(MINUTE,-330,'{won}')")
        if lost: sets += [f"ClosedUtc=DATEADD(MINUTE,-330,'{lost}')", f"LostReasonId={lost_reason}"]
        sql(f"UPDATE TRN_CrmLead SET {', '.join(sets)} WHERE LeadId={lid}")
    check("setup: 5 leads for the temporary owner", one(f"SELECT COUNT(*) FROM TRN_CrmLead WHERE OwnerUserId={OWNER}") == "5")
    NOV = {"from": "2026-11-01", "to": "2026-11-30", "ownerId": OWNER}

    # 1 access
    s, _ = api("GET", "/crm/reports/trend" + qs(NOV))
    check("1a trend without a token -> 401", s == 401, s)
    s, _ = api("GET", "/crm/reports/trend" + qs(NOV), token=SALES)
    check("1b trend as SALES (no CRM.REPORTS.VIEW) -> 403", s == 403, s)
    s, _ = api("GET", "/crm/reports/filters", token=SALES)
    check("1c filters as SALES -> 403", s == 403, s)

    # 2 trend
    s, b = api("GET", "/crm/reports/trend" + qs(NOV), token=TOK); d = b.get("data") or {}
    pts = {p["start"]: p for p in d.get("points", [])}
    check("2a auto for 30 days = day, 30 points", s == 200 and d["step"] == "day" and len(d["points"]) == 30, (s, d.get("step"), len(d.get("points", []))))
    check("2b totals: New 4 (L1 L2 L3 L5), Won 2 (L2 L4, by win date), Lost 1", d.get("totalNew") == 4 and d.get("totalWon") == 2 and d.get("totalLost") == 1, d)
    check("2c each on its day: new 3 Nov, won 5 Nov, lost 12 Nov, won 20 Nov, new 25 Nov",
          pts["2026-11-03"]["newLeads"] == 1 and pts["2026-11-05"]["won"] == 1 and pts["2026-11-12"]["lost"] == 1 and pts["2026-11-20"]["won"] == 1
          and pts["2026-11-25"]["newLeads"] == 1 and sum(p["newLeads"] + p["won"] + p["lost"] for p in d["points"]) == 7, d)
    s, b = api("GET", "/crm/reports/trend" + qs({**NOV, "step": "week"}), token=TOK); d = b.get("data") or {}
    got = [(p["start"], p["end"], p["newLeads"], p["won"], p["lost"]) for p in d.get("points", [])]
    # 2 Nov 2026 is a Monday: 1 Nov (Sun) is the clipped end of the week of 26 Oct, 30 Nov (Mon) a clipped last week.
    want = [("2026-11-01", "2026-11-01", 0, 0, 0), ("2026-11-02", "2026-11-08", 2, 1, 0), ("2026-11-09", "2026-11-15", 1, 0, 1),
            ("2026-11-16", "2026-11-22", 0, 1, 0), ("2026-11-23", "2026-11-29", 1, 0, 0), ("2026-11-30", "2026-11-30", 0, 0, 0)]
    check("2d week: Monday weeks, first and last clipped to the range, counts per week", s == 200 and d["step"] == "week" and got == want, got)
    s, b = api("GET", "/crm/reports/trend" + qs({**NOV, "step": "month"}), token=TOK); d = b.get("data") or {}
    check("2e month: one point 1-30 Nov, 4 / 2 / 1", s == 200 and [(p["start"], p["end"], p["newLeads"], p["won"], p["lost"]) for p in d["points"]] == [("2026-11-01", "2026-11-30", 4, 2, 1)], d)
    s, b = api("GET", "/crm/reports/trend" + qs({**NOV, "sourceId": src["PHONE"]}), token=TOK); d = b.get("data") or {}
    check("2f Source = Phone: New 3 (L5 is Email), Won 2, Lost 1", s == 200 and (d["totalNew"], d["totalWon"], d["totalLost"]) == (3, 2, 1), d)
    s, b = api("GET", "/crm/reports/trend" + qs({**NOV, "sourceId": src["EMAIL"]}), token=TOK); d = b.get("data") or {}
    check("2g Source = Email: New 1, Won 0, Lost 0", s == 200 and (d["totalNew"], d["totalWon"], d["totalLost"]) == (1, 0, 0), d)
    s, b = api("GET", "/crm/reports/trend" + qs({"from": "2026-11-01", "to": "2026-11-30", "ownerId": 0}), token=TOK)
    check("2h Owner = Unassigned answers (none of the test leads)", s == 200, s)
    s, b = api("GET", "/crm/reports/trend" + qs({"from": "2026-08-01", "to": "2026-11-30", "ownerId": OWNER}), token=TOK)
    check("2i auto for 122 days = week", s == 200 and b["data"]["step"] == "week", b.get("data", {}).get("step"))
    s, b = api("GET", "/crm/reports/trend" + qs({"from": "2026-01-01", "to": "2026-11-30", "ownerId": OWNER}), token=TOK)
    check("2j auto for 334 days = month, 11 points", s == 200 and b["data"]["step"] == "month" and len(b["data"]["points"]) == 11, b.get("data", {}).get("step"))
    s, b = api("GET", "/crm/reports/trend" + qs({"from": "2024-01-01", "to": "2026-11-30", "step": "day"}), token=TOK)
    check("2k by day over ~3 years -> refused, says pick Week or Month", 400 <= s < 500 and "Week or Month" in str(b), (s, b))
    s, b = api("GET", "/crm/reports/trend" + qs({**NOV, "step": "year"}), token=TOK)
    check("2l unknown step -> refused", 400 <= s < 500 and "Day, Week or Month" in str(b), (s, b))
    s, b = api("GET", "/crm/reports/trend" + qs({"from": "2026-11-30", "to": "2026-11-01"}), token=TOK)
    check("2m start after end -> refused", 400 <= s < 500, (s, b))

    # 3 the four reports follow the filters (cohort: leads CREATED in the range)
    s, b = api("GET", "/crm/reports/sources" + qs(NOV), token=TOK)
    rows = b["data"]["rows"]
    check("3a sources, Owner filter: Phone 3 leads (L1-L3; L4 created before), Email 1", s == 200 and sorted((r["source"], r["leads"]) for r in rows) == sorted([("Phone call", 3), ("Email", 1)]), rows)
    s, b = api("GET", "/crm/reports/sources" + qs({**NOV, "sourceId": src["EMAIL"]}), token=TOK)
    check("3b sources, Owner + Source = Email: just Email, 1 lead", s == 200 and [(r["source"], r["leads"]) for r in b["data"]["rows"]] == [("Email", 1)], b.get("data"))
    s, b = api("GET", "/crm/reports/owners" + qs(NOV), token=TOK)
    rows = b["data"]["rows"]
    check("3c owners, Owner filter: one row, 4 leads, 1 won, 1 lost", s == 200 and len(rows) == 1 and rows[0]["userId"] == OWNER and (rows[0]["leads"], rows[0]["won"], rows[0]["lost"]) == (4, 1, 1), rows)
    s, b = api("GET", "/crm/reports/response-times" + qs(NOV), token=TOK)
    check("3d response times, Owner filter: answers (5 bands)", s == 200 and len(b["data"]["rows"]) == 5, s)
    s, b = api("GET", "/crm/reports/funnel" + qs({**NOV, "sourceId": src["DIRECT"]}), token=TOK)
    check("3e funnel, Source = Direct: answers, 6 steps", s == 200 and len(b["data"]["rows"]) == 6, (s, b))
    s, b = api("GET", "/crm/reports/sources?from=2026-11-01&to=2026-11-30", token=TOK)
    s2, b2 = api("GET", "/crm/reports/sources" + qs(NOV), token=TOK)
    check("3f without filters the report still counts everyone (at least the test leads)", s == 200 and sum(r["leads"] for r in b["data"]["rows"]) >= sum(r["leads"] for r in b2["data"]["rows"]), (s, b))

    # 4 export follows the filters
    req = urllib.request.Request(qa_accounts.API + "/crm/reports/export" + qs({**NOV, "sourceId": src["EMAIL"]}))
    req.add_header("Authorization", "Bearer " + TOK)
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    import io, zipfile
    z = zipfile.ZipFile(io.BytesIO(data))
    sheet = next((z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith("sheet1.xml")), "")
    strings = z.read("xl/sharedStrings.xml").decode("utf-8", "ignore") if "xl/sharedStrings.xml" in z.namelist() else ""
    check("4 export with filters: an xlsx whose Sources sheet has Email and not Phone call",
          data[:2] == b"PK" and ("Email" in strings or "Email" in sheet) and "Phone call" not in (strings + sheet), (len(data), strings[:300]))

    # 5 filter lists
    s, b = api("GET", "/crm/reports/filters", token=TOK); d = b.get("data") or {}
    check("5a filters: every source", s == 200 and len(d["sources"]) == int(one("SELECT COUNT(*) FROM MST_CrmSource")), (s, d))
    check("5b filters: owners include the test owner and 'Unassigned' (id 0) last",
          any(o["id"] == OWNER for o in d["owners"]) and d["owners"][-1] == {"id": 0, "name": "Unassigned"}, d.get("owners"))
finally:
    ids = f"SELECT LeadId FROM TRN_CrmLead WHERE Name LIKE {q('QA CRC L_ %')} OR LeadId IN ({','.join(str(x) for x in LEADS) or '0'})"
    try:
        sql(f"""DELETE FROM TRN_CrmLeadActivity WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmFollowUp WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLeadConsent WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmNotification WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLead WHERE LeadId IN ({ids});""")
        left = one(f"SELECT COUNT(*) FROM TRN_CrmLead WHERE Name LIKE {q('QA CRC % ' + RUN)}")
    except BaseException as e:
        left = f"cleanup stopped: {e}"
    n = staff.remove()
    print(f"cleanup: test leads deleted ({left} left); {n} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
sys.exit(0 if all(results) else 1)
