"""crm-lead-source-edit kit: API checks, LOCAL Dev only (RegalisWorkSpace_Dev).

API = REGALIS_API_BASE (default http://127.0.0.1:81). PUT /api/crm/leads/{id}/source.
A temporary ADMIN (or REGALIS_ADMIN_*) creates its own leads "QA CLS ... <run>"; a temporary SALES user (CRM.LEAD.EDIT,
no CRM.LEAD.VIEWALL), a SUPPORT user (no CRM rights) and a CUSTOMER check access. One switched-off source
"QA CLS OFF <run>" is inserted for the inactive-source checks. Everything is removed at the end.
Business-rule refusals answer 422 (BusinessRuleException, the API's existing convention, e.g. the closed-lead refusal of
PUT /api/crm/leads/{id}).
"""
import os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qa_accounts import TempStaff, admin_signin, api, make_customer, one, q, sql, sink_up
import qa_accounts

RUN = str(random.randint(10000, 99999))
results = []
LEADS = []
OFF_ID = None


def check(n, ok, d=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {str(d)[:500]}"), flush=True)


def signin(email, pw):
    s, b = api("POST", "/auth/login", {"email": email, "password": pw, "portal": "admin"})
    return b["data"]["accessToken"] if s == 200 else None


def new_lead(tok, tag, source_id, i):
    s, b = api("POST", "/crm/leads", {"sourceId": source_id, "name": f"QA CLS {tag} {RUN}", "mobile": f"+91 9{RUN}{i}222"[:17],
                                      "assignTo": "me", "allowDuplicate": True}, token=tok)
    d0 = b.get("data") or {}
    lid = d0.get("leadId") or (d0.get("row") or {}).get("leadId")
    if not lid:
        raise SystemExit(f"lead {tag}: {s} {b}")
    LEADS.append(int(lid))
    return int(lid)


def acts(lid):
    return sql(f"SELECT Kind, Detail FROM TRN_CrmLeadActivity WHERE LeadId={lid} ORDER BY ActivityId")


def put(lid, body, tok):
    return api("PUT", f"/crm/leads/{lid}/source", body, token=tok)


staff = TempStaff(RUN)
try:
    print("run", RUN, "api", qa_accounts.API, flush=True)
    if not sink_up():
        raise SystemExit("start the SMTP sink on 127.0.0.1:2525 first (deploy/customer-portal/tests/smtp_sink.py)")
    TOK, _, _, ADMIN_ID = admin_signin(staff)
    _, e, p = staff.make("sales", "SALES", f"QA CLS Sales {RUN}"); SALES = signin(e, p)
    _, e, p = staff.make("support", "SUPPORT", f"QA CLS Support {RUN}"); SUPPORT = signin(e, p)
    CUST_ID, e, p = make_customer(staff, "cust1", f"QA CLS Customer {RUN}")
    s, b = api("POST", "/auth/login", {"email": e, "password": p, "portal": "customer"})
    CUST = b["data"]["accessToken"] if s == 200 else None
    opt = api("GET", "/crm/options", token=TOK)[1]["data"]
    src = {x["code"]: x["sourceId"] for x in opt["sources"]}
    name = {x["sourceId"]: x["name"] for x in opt["sources"]}
    OFF_ID = int(one(f"INSERT INTO MST_CrmSource (Code, Name, IsWebsite, SortOrder, CreatedDate, IsActive, IsDeleted) OUTPUT inserted.SourceId"
                     f" VALUES ({q('QA_CLS_' + RUN)}, {q('QA CLS OFF ' + RUN)}, 0, 999, SYSUTCDATETIME(), 0, 0)"))

    L1 = new_lead(TOK, "L1", src["PHONE"], 1)
    before = api("GET", f"/crm/leads/{L1}", token=TOK)[1]["data"]
    n_acts = len(acts(L1))

    # 1 access
    s, _ = put(L1, {"sourceId": src["WALKIN"]}, None)
    check("1a no token -> 401", s == 401, s)
    s, _ = put(L1, {"sourceId": src["WALKIN"]}, SUPPORT)
    check("1b SUPPORT (no CRM.LEAD.EDIT) -> 403", s == 403, s)
    s, _ = put(L1, {"sourceId": src["WALKIN"]}, CUST)
    check("1c customer -> 403", s in (401, 403), s)
    s, _ = put(L1, {"sourceId": src["WALKIN"]}, SALES)
    check("1d SALES without VIEWALL, lead held by someone else -> 404", s == 404, s)
    s, _ = put(999999999, {"sourceId": src["WALKIN"]}, TOK)
    check("1e unknown lead -> 404", s == 404, s)
    check("1f nothing written by the refused calls",
          one(f"SELECT SourceId FROM TRN_CrmLead WHERE LeadId={L1}") == str(src["PHONE"]) and len(acts(L1)) == n_acts)

    # 2 change source + details
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "  saw the board outside  "}, TOK)
    d = b.get("data") or {}
    check("2a change Phone call -> Walk-in: 200, 'Source changed.'", s == 200 and b.get("message") == "Source changed.", (s, b.get("message")))
    check("2b reply is the lead detail with the new source and trimmed details",
          d.get("row", {}).get("sourceId") == src["WALKIN"] and d["row"]["source"] == name[src["WALKIN"]] and d.get("sourceDetail") == "saw the board outside", d.get("row"))
    a = acts(L1)
    want = f'Source changed from "{name[src["PHONE"]]}" to "{name[src["WALKIN"]]}". Source details added: "saw the board outside".'
    check("2c one 'Details edited' activity (kind 15) with from / to", len(a) == n_acts + 1 and a[-1] == ["15", want], a[-1:])
    check("2d the activity shows in the lead's activity list as 'Details edited'",
          any(x["kind"] == 15 and x["kindName"] == "Details edited" and x["detail"] == want for x in d.get("activities", [])))
    keep = ["name", "mobile", "email", "company", "ownerUserId", "statusId", "isClosed", "customerId", "dealValue", "lookingForId", "peopleCount"]
    check("2e nothing else on the row changed", all(before["row"].get(k) == d["row"].get(k) for k in keep), [(k, before["row"].get(k), d["row"].get(k)) for k in keep if before["row"].get(k) != d["row"].get(k)])
    keep2 = ["walkInUtc", "shownByUserId", "referredByCustomerId", "responseDueUtc", "firstContactUtc", "firstMessage", "locationId", "neededFrom", "budgetText"]
    check("2f walk-in time, referral, response due, first message not touched", all(before.get(k) == d.get(k) for k in keep2), [(k, before.get(k), d.get(k)) for k in keep2 if before.get(k) != d.get(k)])
    s, b = api("GET", f"/crm/leads?sourceId={src['WALKIN']}&search={RUN}", token=TOK)
    rows = ((b.get("data") or {}).get("page") or {}).get("items") or []
    s2, b2 = api("GET", f"/crm/leads?sourceId={src['PHONE']}&search={RUN}", token=TOK)
    rows2 = ((b2.get("data") or {}).get("page") or {}).get("items") or []
    check("2g lead list filter follows the new source", s == 200 and any(r["leadId"] == L1 for r in rows) and not any(r["leadId"] == L1 for r in rows2), (s, len(rows), len(rows2)))

    # 3 nothing changed / validation
    n_acts = len(acts(L1))
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "saw the board outside"}, TOK)
    check("3a same source + same details -> 422, nothing written", s == 422 and len(acts(L1)) == n_acts, (s, b.get("message")))
    s, b = put(L1, {"sourceId": None}, TOK)
    check("3b no source -> 422 'Choose how they reached us.'", s == 422 and b.get("message") == "Choose how they reached us.", (s, b.get("message")))
    s, b = put(L1, {"sourceId": 987654}, TOK)
    check("3c unknown source -> 422 'Choose how they reached us.'", s == 422 and b.get("message") == "Choose how they reached us.", (s, b.get("message")))
    s, b = put(L1, {"sourceId": OFF_ID}, TOK)
    check("3d switched-off source -> 422 'Choose how they reached us.'", s == 422 and b.get("message") == "Choose how they reached us.", (s, b.get("message")))
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "x" * 301}, TOK)
    check("3e 301 characters of details -> 422", s == 422, (s, b.get("message")))
    check("3f refused calls wrote nothing", len(acts(L1)) == n_acts and one(f"SELECT SourceId FROM TRN_CrmLead WHERE LeadId={L1}") == str(src["WALKIN"]))
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "y" * 300}, TOK)
    check("3g 300 characters -> 200", s == 200 and len(b["data"]["sourceDetail"]) == 300, s)

    # 4 details only
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "came with a friend"}, TOK)
    check("4a details only: 200, activity 'Source details changed from ... to ...' (no source sentence)",
          s == 200 and acts(L1)[-1] == ["15", f'Source details changed from "{"y" * 300}" to "came with a friend".'], acts(L1)[-1:])
    s, b = put(L1, {"sourceId": src["WALKIN"], "sourceDetail": "   "}, TOK)
    check("4b blank details clear them: 'Source details removed'",
          s == 200 and b["data"]["sourceDetail"] is None and acts(L1)[-1] == ["15", 'Source details removed (were "came with a friend").'], (s, acts(L1)[-1:]))

    # 5 closed (lost) lead: allowed here, old edit still refused
    L2 = new_lead(TOK, "L2", src["EMAIL"], 2)
    lr = opt["lostReasons"][0]["lostReasonId"]
    s, b = api("POST", f"/crm/leads/{L2}/lose", {"lostReasonId": lr}, token=TOK)
    closed_utc = one(f"SELECT CONVERT(varchar(40), ClosedUtc, 126) FROM TRN_CrmLead WHERE LeadId={L2}")
    check("5a setup: L2 closed as lost", s == 200 and closed_utc, (s, b.get("message")))
    s, b = put(L2, {"sourceId": src["REFERRAL"], "sourceDetail": None}, TOK)
    check("5b change source on a CLOSED lead -> 200", s == 200 and b["data"]["row"]["sourceId"] == src["REFERRAL"], (s, b.get("message")))
    check("5c lead stays closed, same status and closed time",
          b["data"]["row"]["isClosed"] and one(f"SELECT CONVERT(varchar(40), ClosedUtc, 126) FROM TRN_CrmLead WHERE LeadId={L2}") == closed_utc
          and one(f"SELECT LostReasonId FROM TRN_CrmLead WHERE LeadId={L2}") == str(lr))
    row = b["data"]["row"]
    s, b = api("PUT", f"/crm/leads/{L2}", {"name": row["name"], "mobile": row["mobile"]}, token=TOK)
    check("5d existing 'Edit lead details' on a closed lead is still refused (unchanged)", s == 422, (s, b.get("message")))

    # 6 converted (won) lead
    L3 = new_lead(TOK, "L3", src["PHONE"], 3)
    won = one("SELECT StatusId FROM MST_CrmStatus WHERE Code=N'WON'")
    sql(f"UPDATE TRN_CrmLead SET StatusId={won}, ClosedUtc=SYSUTCDATETIME(), ConvertedUtc=SYSUTCDATETIME(), CustomerId={CUST_ID} WHERE LeadId={L3}")
    s, b = put(L3, {"sourceId": src["WHATSAPP"], "sourceDetail": "forwarded number"}, TOK)
    check("6a change source on a CONVERTED lead -> 200", s == 200 and b["data"]["row"]["sourceId"] == src["WHATSAPP"], (s, b.get("message")))
    check("6b still won and linked to the same customer", b["data"]["row"]["isWon"] and b["data"]["row"]["customerId"] == CUST_ID, b.get("data", {}).get("row"))

    # 7 lead whose current source was switched off: details can still be corrected, the source can be left
    L4 = new_lead(TOK, "L4", src["PHONE"], 4)
    sql(f"UPDATE TRN_CrmLead SET SourceId={OFF_ID} WHERE LeadId={L4}")
    s, b = put(L4, {"sourceId": OFF_ID, "sourceDetail": "note"}, TOK)
    check("7a current source switched off: details-only change -> 200", s == 200 and b["data"]["sourceDetail"] == "note", (s, b.get("message")))
    s, b = put(L4, {"sourceId": src["EVENT"], "sourceDetail": "note"}, TOK)
    check("7b ... and moving to an active source -> 200, activity names the old source",
          s == 200 and acts(L4)[-1] == ["15", f'Source changed from "QA CLS OFF {RUN}" to "{name[src["EVENT"]]}".'], acts(L4)[-1:])

    # 8 SALES on its own lead (CRM.LEAD.EDIT, owner)
    L5 = new_lead(SALES, "L5", src["PHONE"], 5)
    s, b = put(L5, {"sourceId": src["EMAIL"]}, SALES)
    check("8 SALES changes the source of its own lead -> 200", s == 200 and b["data"]["row"]["sourceId"] == src["EMAIL"], (s, b.get("message")))

    # 9 existing edit unchanged on an open lead, and does not touch the source
    L6 = new_lead(TOK, "L6", src["OTHER"], 6)
    s, b = api("PUT", f"/crm/leads/{L6}", {"name": f"QA CLS L6 {RUN}", "mobile": f"+91 9{RUN}6222"[:17], "company": "QA Co"}, token=TOK)
    check("9 existing PUT /crm/leads/{id} still saves ('Lead saved.') and keeps the source",
          s == 200 and b.get("message") == "Lead saved." and b["data"]["row"]["sourceId"] == src["OTHER"] and b["data"]["row"]["company"] == "QA Co", (s, b.get("message")))
finally:
    ids = f"SELECT LeadId FROM TRN_CrmLead WHERE Name LIKE {q('QA CLS L_ ' + RUN)} OR LeadId IN ({','.join(str(x) for x in LEADS) or '0'})"
    try:
        sql(f"""DELETE FROM TRN_CrmLeadActivity WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmFollowUp WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLeadConsent WHERE LeadId IN ({ids}); DELETE FROM TRN_CrmNotification WHERE LeadId IN ({ids});
DELETE FROM TRN_CrmLead WHERE LeadId IN ({ids});""")
        if OFF_ID:
            sql(f"DELETE FROM MST_CrmSource WHERE SourceId={OFF_ID}")
        left = one(f"SELECT COUNT(*) FROM TRN_CrmLead WHERE Name LIKE {q('QA CLS % ' + RUN)}")
    except BaseException as e:
        left = f"cleanup stopped: {e}"
    n = staff.remove()
    print(f"cleanup: test leads deleted ({left} left), test source removed; {n} temporary sign-ins soft-deleted", flush=True)

print(f"\n{sum(results)} / {len(results)} passed", flush=True)
