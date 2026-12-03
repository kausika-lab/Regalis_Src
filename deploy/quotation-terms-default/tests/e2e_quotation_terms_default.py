"""End-to-end API checks for the quotation-terms-default kit (3 Dec 2026), against the LOCAL Dev stack.

  API  http://127.0.0.1:81  (D:\\Regalis\\local-dev\\api with the quotation-terms-default Infrastructure DLL)
  DB   localhost\\SQLEXPRESS2025 / RegalisWorkSpace_Dev (no migration in this kit)

Rules under test
  A  Saving a quotation (POST /api/quotations, PUT /api/quotations/{id}) with non-blank terms makes them
     the default (MST_AppSetting 'Quotation.TermsAndConditions') that form-options returns at once, for a
     user without SETTING.EDIT (Finance). Create and edit both move it.
  B  Blank / whitespace terms never clear the default; equal terms do not touch the row; a refused save
     moves nothing; Clone copies the source's terms and does not move the default (unchanged behaviour).
  C  Each quotation keeps its own terms: changing the default never rewrites a stored quotation, the
     detail API and the PDF of an older quotation show its own terms; no other quotation row changes.
  R  Billing endpoints served by classes rebuilt in the Dev compile tree still answer (Dev build check).

Creates: a temporary Finance user qtd-fin-<run>@example.test (soft-deleted at the end) and lead
quotations "QTD e2e lead <run>" (drafts, deleted through DELETE /api/quotations/{id} = soft delete; their
numbers stay used). The default is put back exactly as found (value, ModifiedDate, ModifiedBy).

Env: PDFLIB = folder holding pypdf (optional if pypdf is importable); REGALIS_ADMIN_EMAIL /
REGALIS_ADMIN_PASSWORD optional (used only to evict the settings cache on restore; without them the test
waits 61 s for the cache to expire).

usage: python -I e2e_quotation_terms_default.py
"""
import io, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # no __pycache__ next to the kit
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("PDFLIB", ""))
sys.stdout.reconfigure(encoding="utf-8")
import pypdf  # noqa: E402
from qtd_common import (KEY, RUN, call, create_finance_user, default_value, login, one, quotation_body,  # noqa: E402
                        quotation_terms, raw, remove_user, restore_default, snap, sql)

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  -- {str(detail)[:500]}" if detail and not ok else ""), flush=True)


def form_default(tok):
    s, b = call("GET", "/quotations/form-options", tok)
    return b["data"].get("defaultTermsAndConditions") if s == 200 else ("<status %s>" % s)


def pdf_text(tok, qid):
    s, b = raw("GET", f"/quotations/{qid}/pdf", tok)
    if s != 200:
        return s, ""
    text = "".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(b)).pages)
    # The PDF font sets "ti" as a ligature, which pypdf extracts as U+0000.
    return s, " ".join(text.replace("\x00", "ti").split())


def norm(t):
    return " ".join((t or "").split())


FOUND = snap()
OTHERS_SIG = lambda: one("SELECT CAST(COUNT(*) AS varchar(10)) + ':' + CAST(ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(QuotationId, TermsAndConditions, ModifiedDate)), 0) AS varchar(20))"  # noqa: E731
                         f" FROM TRN_Quotation WHERE ISNULL(CustomerName, '') NOT LIKE 'QTD %'")
SIG_BEFORE = OTHERS_SIG()
ADMIN = None
if os.environ.get("REGALIS_ADMIN_EMAIL") and os.environ.get("REGALIS_ADMIN_PASSWORD"):
    ADMIN = login(os.environ["REGALIS_ADMIN_EMAIL"], os.environ["REGALIS_ADMIN_PASSWORD"])
print(f"run {RUN}; default before: {'missing' if FOUND is None else repr(default_value()[:60])}; admin creds: {'yes' if ADMIN else 'no'}", flush=True)

UID, CREATED = None, []
T1 = f"QTD terms one {RUN}\n1. Payment within 7 days.\n2. Prices exclude GST."
T2 = f"QTD terms two {RUN}\n1. Advance of one month.\n2. Notice period 30 days.\n3. GST extra."
T3 = f"  QTD terms three {RUN}  \n  padded  "
try:
    UID, email, pw = create_finance_user("fin")
    fin = login(email, pw)
    s, b = call("GET", "/settings", fin)
    check("A0 Finance user cannot use the Settings API (no SETTING.EDIT/VIEW)", s in (401, 403), s)
    check("A1 form-options returns the stored default", (form_default(fin) or "") == (default_value() or ""), form_default(fin))

    # ---- create with terms -> default
    s, b = call("POST", "/quotations", fin, quotation_body(T1, " one"))
    check("A2 create quotation Q1 with terms T1", s in (200, 201), (s, b))
    Q1 = b["data"]["quotationId"]; CREATED.append(Q1)
    check("A3 Q1 stores T1", quotation_terms(Q1) == T1, quotation_terms(Q1))
    check("A4 default is now T1", default_value() == T1, default_value())
    check("A5 form-options returns T1 at once (cache evicted)", form_default(fin) == T1, form_default(fin))
    row = snap()
    check("A6 ModifiedBy on the setting is the Finance user", row[3] == str(UID), row[3])
    check("A7 the save-changes interceptor wrote an AppSetting UPDATE/CREATE audit row",
          one(f"SELECT COUNT(*) FROM TRN_AuditLog WHERE EntityName = 'AppSetting' AND EntityId = '{row[0]}' AND UserId = {UID}") not in (None, "0"))

    # ---- create with blank terms -> quotation gets the default (existing behaviour), default untouched
    before = snap()
    s, b = call("POST", "/quotations", fin, quotation_body(None, " two"))
    check("B1 create quotation Q2 with no terms", s in (200, 201), (s, b))
    Q2 = b["data"]["quotationId"]; CREATED.append(Q2)
    check("B2 Q2 gets the default T1 (existing server fill-in)", quotation_terms(Q2) == T1, quotation_terms(Q2))
    check("B3 default row untouched (value, ModifiedDate, ModifiedBy)", snap() == before, (snap(), before))

    # ---- edit with new terms -> default; older quotation keeps its own
    s, b = call("PUT", f"/quotations/{Q2}", fin, quotation_body(T2, " two"))
    check("A8 edit Q2 with terms T2", s == 200, (s, b))
    check("A9 Q2 stores T2", quotation_terms(Q2) == T2, quotation_terms(Q2))
    check("A10 default is now T2", default_value() == T2, default_value())
    check("A11 next new quotation is pre-filled with T2 (form-options)", form_default(fin) == T2, form_default(fin))
    check("C1 Q1 still stores T1 in the database", quotation_terms(Q1) == T1, quotation_terms(Q1))
    s, b = call("GET", f"/quotations/{Q1}", fin)
    check("C2 Q1 detail API shows T1", s == 200 and b["data"]["termsAndConditions"] == T1, (s, b.get("data", {}).get("termsAndConditions")))
    s, t = pdf_text(fin, Q1)
    check("C3 Q1 PDF prints its own terms T1", s == 200 and norm(f"QTD terms one {RUN}") in t and "Payment within 7 days." in t, (s, t[-400:]))
    check("C4 Q1 PDF does not print the new default T2", f"QTD terms two {RUN}" not in t)
    s, t = pdf_text(fin, Q2)
    check("C5 Q2 PDF prints T2", s == 200 and f"QTD terms two {RUN}" in t and "Notice period 30 days." in t, (s, t[-400:]))

    # ---- blank / whitespace / equal / refused
    before = snap()
    s, b = call("PUT", f"/quotations/{Q2}", fin, quotation_body("", " two"))
    check("B4 edit Q2 with empty terms is accepted", s == 200, (s, b))
    check("B5 empty terms do not clear the default", snap() == before and form_default(fin) == T2, (snap(), before))
    s, b = call("PUT", f"/quotations/{Q2}", fin, quotation_body("   \n  ", " two"))
    check("B6 whitespace-only terms do not clear the default", s == 200 and snap() == before, (s, snap()))
    s, b = call("PUT", f"/quotations/{Q2}", fin, quotation_body(T2, " two"))
    check("B7 saving terms equal to the default leaves the row untouched (ModifiedDate stays)", s == 200 and snap() == before, (s, snap(), before))
    s, b = call("POST", "/quotations", fin, quotation_body(f"QTD refused {RUN}", " refused", lines=False))
    if s in (200, 201):
        CREATED.append(b["data"]["quotationId"])
    check("B8 a refused create (no lines) does not move the default",
          s >= 400 and default_value() == T2, (s, default_value()[:60] if default_value() else None))
    s, b = call("PUT", "/quotations/999999999", fin, quotation_body(f"QTD missing {RUN}", " missing"))
    check("B9 editing a missing quotation (404) does not move the default", s == 404 and default_value() == T2, (s, default_value()))

    # ---- trimming and a long value
    s, b = call("POST", "/quotations", fin, quotation_body(T3, " three"))
    check("A12 create Q3 with padded terms", s in (200, 201), (s, b))
    Q3 = b["data"]["quotationId"]; CREATED.append(Q3)
    check("A13 default = Q3's trimmed terms, exactly as Q3 stored them", default_value() == T3.strip() == quotation_terms(Q3), (default_value(), quotation_terms(Q3)))
    long_terms = (f"QTD long {RUN} " + "Clause text with GST and INR wording. " * 60)[:2000].strip()
    s, b = call("PUT", f"/quotations/{Q3}", fin, quotation_body(long_terms, " three"))
    check("A14 a 2000-character terms text (the form's limit) becomes the default whole", s == 200 and default_value() == long_terms and form_default(fin) == long_terms,
          (s, len(default_value() or "")))

    # ---- clone does not move the default (unchanged behaviour)
    before = snap()
    s, b = call("POST", f"/quotations/{Q1}/clone", fin)
    if s in (200, 201):
        CREATED.append(b["data"]["quotationId"])
    check("B10 Clone of Q1 copies Q1's terms T1", s in (200, 201) and quotation_terms(b["data"]["quotationId"]) == T1, (s, b))
    check("B11 Clone does not move the default", snap() == before, (snap(), before))

    # ---- no other quotation row was rewritten
    check("C6 no quotation other than the test's own changed (count + checksum of terms/ModifiedDate)", OTHERS_SIG() == SIG_BEFORE, (OTHERS_SIG(), SIG_BEFORE))
    check("C7 Q1 still T1 after every later default change", quotation_terms(Q1) == T1)

    # ---- Dev build check: billing endpoints whose classes were rebuilt in the compile tree
    inv = one("SELECT TOP 1 InvoiceId FROM TRN_InvoicePayment WHERE IsDeleted = 0 ORDER BY InvoiceId DESC") if one(
        "SELECT CASE WHEN OBJECT_ID('TRN_InvoicePayment') IS NULL THEN 0 ELSE 1 END") == "1" else None
    probes = ["/payments/register?page=1&pageSize=5", "/vendor-payments?page=1&pageSize=5", "/bank-lines?page=1&pageSize=5",
              "/parties/customer/ageing", "/parties/supplier/ageing", "/expense-controls/queue?queue=reimbursement&page=1&pageSize=5",
              "/expense-controls/queue?queue=drafts&page=1&pageSize=5", "/expense-controls/queue?page=1&pageSize=5"]
    if inv:
        probes.append(f"/invoices/{inv}/payments")
    for p in probes:
        s, b = raw("GET", p, ADMIN or fin)
        check(f"R  GET {p} answers (200, or 403 when the role lacks the permission)", s in (200, 403) if not ADMIN else s == 200, (s, b[:200]))
finally:
    for qid in CREATED:
        s, b = call("DELETE", f"/quotations/{qid}", fin if UID else None)
        if s not in (200, 204):
            sql(f"UPDATE TRN_Quotation SET IsDeleted = 1, IsActive = 0, DeletedDate = SYSUTCDATETIME() WHERE QuotationId = {int(qid)}")
    if CREATED:
        check("Z1 test quotations soft-deleted", one(f"SELECT COUNT(*) FROM TRN_Quotation WHERE QuotationId IN ({','.join(map(str, CREATED))}) AND IsDeleted = 0") == "0")
    restore_default(FOUND, ADMIN)
    check("Z2 default setting back exactly as found (value, ModifiedDate, ModifiedBy)", snap() == FOUND, (snap(), FOUND))
    if UID:
        fin2 = login(email, pw)
        check("Z3 form-options serves the original default again", (form_default(fin2) or "") == (bytes.fromhex(FOUND[1]).decode("utf-16-le") if FOUND else ""))
        remove_user(UID)
        check("Z4 temporary Finance user soft-deleted", one(f"SELECT IsDeleted FROM MST_User WHERE UserId = {UID}") == "1")

print(f"\n{sum(1 for _, ok in results if ok)}/{len(results)} passed")
sys.exit(0 if all(ok for _, ok in results) else 1)
