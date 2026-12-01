"""invoice-pdf-layout kit: API checks of the tax invoice PDF on the local Dev stack.

Downloads GET /api/invoices/{id}/pdf for the given invoices and reads the PDF text (PyMuPDF):
  - 401 without a token, 404 for an unknown invoice
  - header: company name, address, "GSTIN ...", "phone  |  email  |  website" (settings values)
  - "Bill To" then "Ship To" (centre name, "For: ..."), booking -> "Space:" + "Booked:", pass -> "Plan:" + "Valid:"
  - the signature row comes after "Terms & Conditions" when the invoice prints terms
  - with BEFORE_DIR: every amount / percentage / "Rupees ..." on the PDF equals the copy made before the kit

Reads only; creates no data and sends no mail.

env: REGALIS_ADMIN_EMAIL, REGALIS_ADMIN_PASSWORD (never written to a file), PDFLIB (folder holding pymupdf),
     optional BEFORE_DIR (folder with <id>-before.txt from the old build), INVOICE_IDS (comma list),
     API (default http://127.0.0.1:81/api)
usage: python -I deploy/invoice-pdf-layout/tests/e2e_invoice_pdf_layout.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter

sys.path.insert(0, os.environ["PDFLIB"])
import pymupdf  # noqa: E402

API = os.environ.get("API", "http://127.0.0.1:81/api")
# Dev samples (1 Dec 2026): booking paid, monthly booking due, pass 00036 cancelled, pass paid,
# quotation paid (snapshot address), quotation cancelled (3 lines, terms), no link, pass due.
IDS = [int(x) for x in os.environ.get("INVOICE_IDS", "30415,30338,20030,30389,30416,30370,30407,30339").split(",")]
# Confirmed by the user on 1 Dec 2026 (deploy/invoice-pdf-layout/db/company-details.sql).
EXPECT = ["Regalis WorkSpace", "GSTIN 29ABOFR7707E1ZR",
          "+91 74833 37555  |  accounts@regalis.co.in  |  regalis.co.in"]
# "Rupees <Capital>..." is the amount in words. (invoice-pdf-gst-details: the invoice terms line
# "All prices are in Indian Rupees (INR)." is not an amount, so "Rupees (" is not matched.)
AMOUNT = re.compile(r"\(-\) [\d,]+\.\d\d|₹[\d,]+\.\d\d|[\d,]+\.\d\d|\d+(?:\.\d+)?%|Rupees [A-Z][^\n]+")

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name, detail)


def call(path, token=None, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None,
                                 method="POST" if body else "GET")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def norm(text):
    return re.sub(r"\s+", " ", text)


def main():
    status, raw = call("/auth/login", body={"email": os.environ["REGALIS_ADMIN_EMAIL"],
                                            "password": os.environ["REGALIS_ADMIN_PASSWORD"], "portal": "admin"})
    token = json.loads(raw)["data"]["accessToken"]
    check("no token -> 401", call(f"/invoices/{IDS[0]}/pdf")[0] == 401)
    check("unknown invoice -> 404", call("/invoices/999999999/pdf", token)[0] == 404)

    for i in IDS:
        status, pdf = call(f"/invoices/{i}/pdf", token)
        check(f"{i}: 200 application/pdf", status == 200 and pdf[:4] == b"%PDF", status)
        doc = pymupdf.open(stream=pdf, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        flat = norm(text)
        for e in EXPECT:
            check(f"{i}: header has {e!r}", norm(e) in flat)
        check(f"{i}: Bill To before Ship To", 0 <= flat.find("Bill To") < flat.find("Ship To"))
        check(f"{i}: Ship To names the centre and the customer", "Regalis WorkSpace" in flat[flat.find("Ship To"):] and "For: " in flat)
        if "Workspace booking" in flat or "workspace booking" in flat:
            check(f"{i}: booking -> Space and Booked lines", "Space: " in flat and "Booked: " in flat)
        if "MEM-" in flat:
            check(f"{i}: pass -> Plan and Valid lines", "Plan: " in flat and "Valid: " in flat)
        if "Terms & Conditions" in flat:
            check(f"{i}: signatures after the terms", flat.find("Terms & Conditions") < flat.find("Authorized Signature"))
        check(f"{i}: both signature labels", "Authorized Signature" in flat and "Receiver Signature" in flat)
        before_dir = os.environ.get("BEFORE_DIR")
        before = os.path.join(before_dir, f"{i}-before.txt") if before_dir else None
        if before and os.path.exists(before):
            old = open(before, encoding="utf-8").read()
            check(f"{i}: amounts, GST and totals identical to before",
                  Counter(AMOUNT.findall(old)) == Counter(AMOUNT.findall(text)))

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


main()
