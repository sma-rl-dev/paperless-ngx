#!/usr/bin/env python3
"""Deterministic seed for the paperless-ngx tester-env prospect.

Theme: small freelance studio office paperwork ("Harbor & Pine Studio").
Creates via the REST API (token auth), idempotent after reset:
  - 5 correspondents, 4 document types, 5 tags, 2 storage paths
  - 8 documents with generated text-layer PDFs (fixed titles/dates/content)
  - 1 saved view ("Invoices")

Documents are uploaded through /api/documents/post_document/ (async
consumption pipeline) and the script polls until all 8 are consumable with
non-empty extracted content (timeout 300s), then PATCHes metadata.

Stdlib only. Relies on PAPERLESS_OCR_MODE=skip + text-layer PDFs, so no
async OCR flakiness beyond the normal consume queue.

Usage: python3 tester-env-seed.py [--port PORT]
Env: PAPERLESS_ADMIN_USER / PAPERLESS_ADMIN_PASSWORD (default admin/TesterEnv123!)
"""
import json
import sys
import time
import urllib.parse
import urllib.request

ADMIN_USER = "admin"
ADMIN_PASSWORD = "TesterEnv123!"
TIMEOUT_S = 300
POLL_S = 5

CORRESPONDENTS = [
    "City Power & Light",
    "Northwind Telecom",
    "Greenfield Accounting",
    "Harbor Lane Insurance",
    "Bayview Office Supply",
]

DOC_TYPES = ["Invoice", "Contract", "Bank Statement", "Receipt"]

TAGS = [
    ("invoices", "#0b7285"),
    ("tax-2025", "#5f3dc4"),
    ("utilities", "#d9480f"),
    ("insurance", "#2b8a3e"),
    ("receipts", "#a61e4d"),
]

STORAGE_PATHS = [
    ("Finance archive", "finance/{created_year}/{correspondent}/"),
    ("Contracts archive", "contracts/{correspondent}/"),
]

# title, created (ISO date), correspondent, doc_type, storage_path, tags, content lines
DOCUMENTS = [
    (
        "City Power bill - November 2025", "2025-11-15",
        "City Power & Light", "Invoice", "Finance archive", ["invoices", "utilities"],
        ["CITY POWER & LIGHT", "Monthly statement, billing period Oct 12 - Nov 11 2025",
         "Usage: 412 kWh. Amount due: $86.40, due Dec 05 2025.",
         "Account 44-8190, service address 12 Harbor Lane."],
    ),
    (
        "Northwind Telecom invoice - December 2025", "2025-12-02",
        "Northwind Telecom", "Invoice", "Finance archive", ["invoices", "utilities"],
        ["NORTHWIND TELECOM", "Invoice NT-2025-12041, issued Dec 02 2025.",
         "Fiber business plan 500 Mbps: $74.99. Amount due Dec 20 2025.",
         "Questions: billing@northwind.example, account NW-33017."],
    ),
    (
        "Greenfield Accounting engagement letter 2026", "2026-01-10",
        "Greenfield Accounting", "Contract", "Contracts archive", ["tax-2025"],
        ["GREENFIELD ACCOUNTING", "Engagement letter for tax year 2025 filings.",
         "Scope: federal and state returns, quarterly estimates. Fixed fee $950.",
         "Signed Jan 10 2026, preparer Dana Whitfield."],
    ),
    (
        "Harbor Lane Insurance policy renewal", "2026-01-20",
        "Harbor Lane Insurance", "Contract", "Contracts archive", ["insurance"],
        ["HARBOR LANE INSURANCE", "Business policy renewal, term Mar 01 2026 - Feb 28 2027.",
         "Premium $1,140 per year. Includes Harbor Lane storm deductible rider.",
         "Agent: Priya Raman, policy HL-BIZ-2210."],
    ),
    (
        "Greenfield Accounting tax invoice Q4 2025", "2025-12-18",
        "Greenfield Accounting", "Invoice", "Finance archive", ["invoices", "tax-2025"],
        ["GREENFIELD ACCOUNTING", "Invoice GF-8841, Q4 2025 bookkeeping, $320.00.",
         "Due Jan 08 2026. Reference tax year 2025 working papers.",
         "Pay to Greenfield Accounting, 9 Canal Street."],
    ),
    (
        "Bayview receipt - standing desk", "2026-01-08",
        "Bayview Office Supply", "Receipt", "Finance archive", ["receipts"],
        ["BAYVIEW OFFICE SUPPLY", "Receipt BV-55120, Jan 08 2026.",
         "Adjustable standing desk, $429.00 plus $35.39 tax. Total $464.39.",
         "Paid by business card ending 4417."],
    ),
    (
        "Bayview receipt - printer paper", "2025-11-22",
        "Bayview Office Supply", "Receipt", "Finance archive", ["receipts"],
        ["BAYVIEW OFFICE SUPPLY", "Receipt BV-54902, Nov 22 2025.",
         "Recycled printer paper, 10 reams, $62.50. Total $62.50.",
         "Paid by business card ending 4417."],
    ),
    (
        "Northwind Telecom contract renewal 2026", "2026-02-01",
        "Northwind Telecom", "Contract", "Contracts archive", [],
        ["NORTHWIND TELECOM", "Service renewal for 24 months starting Mar 01 2026.",
         "Fiber business plan 500 Mbps locked at $74.99 per month.",
         "Early termination fee $150. Signed Feb 01 2026."],
    ),
]


def pdf_escape(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(title, lines):
    ops = ["BT", "/F1 14 Tf", "50 750 Td", "18 TL", "(%s) Tj" % pdf_escape(title)]
    for ln in lines:
        ops.append("T*")
        ops.append("(%s) Tj" % pdf_escape(ln))
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % i).encode("latin-1") + body + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n" % (len(objs) + 1)).encode("latin-1")
    out += b"0000000000 65535 f \n"
    for o in offsets[1:]:
        out += ("%010d 00000 n \n" % o).encode("latin-1")
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, xref)).encode("latin-1")
    return bytes(out)


class Api:
    def __init__(self, base):
        self.base = base
        self.token = None

    def _req(self, method, path, data=None, headers=None, content_type=None):
        url = self.base + path
        body = None
        h = dict(headers or {})
        if data is not None and content_type != "multipart":
            if isinstance(data, (dict, list)):
                body = json.dumps(data).encode()
                h["Content-Type"] = "application/json"
            else:
                body = data
                if content_type:
                    h["Content-Type"] = content_type
        if self.token:
            h["Authorization"] = "Token " + self.token
        req = urllib.request.Request(url, data=body, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read().decode("utf-8", "replace")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise RuntimeError("%s %s -> HTTP %s: %s" % (method, path, e.code, detail))

    def get_all(self, path):
        out, url = [], path
        while url:
            if url.startswith(self.base):
                url = url[len(self.base):]
            page = self._req("GET", url)
            if isinstance(page, dict) and "results" in page:
                out.extend(page["results"])
                url = page.get("next")
            else:
                return page if isinstance(page, list) else [page]
        return out

    def get_or_create(self, path, match_key, payload):
        for obj in self.get_all(path):
            if obj.get(match_key) == payload[match_key]:
                return obj
        return self._req("POST", path, payload)

    def upload(self, filename, pdf_bytes, fields):
        boundary = "seedboundary0001"
        parts = []
        for k, v in fields.items():
            parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                          % (boundary, k, v)).encode())
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"document\"; "
                      "filename=\"%s\"\r\nContent-Type: application/pdf\r\n\r\n"
                      % (boundary, filename)).encode() + pdf_bytes + b"\r\n")
        parts.append(("--%s--\r\n" % boundary).encode())
        body = b"".join(parts)
        url = self.base + "/api/documents/post_document/"
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary,
                     "Authorization": "Token " + self.token})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            raise RuntimeError("POST post_document -> HTTP %s: %s" % (e.code, detail))


def main():
    import os
    port = sys.argv[sys.argv.index("--port") + 1] if "--port" in sys.argv else "8000"
    user = os.environ.get("PAPERLESS_ADMIN_USER", ADMIN_USER)
    password = os.environ.get("PAPERLESS_ADMIN_PASSWORD", ADMIN_PASSWORD)
    base = "http://localhost:%s" % port
    api = Api(base)
    tok = api._req("POST", "/api/token/",
                   {"username": user, "password": password})
    api.token = tok["token"]
    print("==> Authenticated as %s" % user, flush=True)

    corr = {c["name"]: c["id"] for c in
            [api.get_or_create("/api/correspondents/", "name", {"name": n})
             for n in CORRESPONDENTS]}
    dtyp = {d["name"]: d["id"] for d in
            [api.get_or_create("/api/document_types/", "name", {"name": n})
             for n in DOC_TYPES]}
    tags = {t["name"]: t["id"] for t in
            [api.get_or_create("/api/tags/", "name",
                               {"name": n, "color": c}) for n, c in TAGS]}
    spaths = {s["name"]: s["id"] for s in
              [api.get_or_create("/api/storage_paths/", "name",
                                 {"name": n, "path": p})
               for n, p in STORAGE_PATHS]}
    print("==> Base objects: %d correspondents, %d types, %d tags, %d storage paths"
          % (len(corr), len(dtyp), len(tags), len(spaths)), flush=True)

    existing = {d["title"]: d for d in api.get_all("/api/documents/")}
    for title, created, cn, dt, sp, tnames, lines in DOCUMENTS:
        if title in existing:
            print("    exists: %s" % title, flush=True)
            continue
        pdf = make_pdf(title, lines)
        api.upload(title.lower().replace(" ", "_")[:40] + ".pdf", pdf,
                   {"title": title, "created": created + "T00:00:00Z"})
        print("    uploaded: %s" % title, flush=True)

    # Poll consumption: all 8 titles present with non-empty content.
    deadline = time.time() + TIMEOUT_S
    docs = {}
    while time.time() < deadline:
        docs = {d["title"]: d for d in api.get_all("/api/documents/")}
        missing = [t for t, _, _, _, _, _, _ in DOCUMENTS if t not in docs]
        empty = [t for t in docs if t in [x[0] for x in DOCUMENTS]
                 and not (docs[t].get("content") or "").strip()]
        if not missing and not empty:
            break
        print("    waiting: missing=%d empty-content=%d" % (len(missing), len(empty)),
              flush=True)
        time.sleep(POLL_S)
    else:
        raise RuntimeError("Timeout waiting for consumption: %s" %
                           json.dumps({"have": sorted(docs)}))
    print("==> Consumed 8/8 documents with extracted text", flush=True)

    # PATCH metadata (convergent: safe to re-run).
    for title, _, cn, dt, sp, tnames, _ in DOCUMENTS:
        d = docs[title]
        want = {"correspondent": corr[cn], "document_type": dtyp[dt],
                "storage_path": spaths[sp], "tags": [tags[t] for t in tnames]}
        cur = {k: d.get(k) for k in want}
        if cur != want:
            api._req("PATCH", "/api/documents/%d/" % d["id"], want)
            print("    tagged: %s" % title, flush=True)
    # Saved view "Invoices" (document type is Invoice, newest first).
    views = {v["name"]: v for v in api.get_all("/api/saved_views/")}
    if "Invoices" not in views:
        api._req("POST", "/api/saved_views/",
                 {"name": "Invoices", "sort_field": "created", "sort_reverse": True,
                  "show_on_dashboard": True, "show_in_sidebar": True,
                  "filter_rules": [{"rule_type": 4, "value": str(dtyp["Invoice"])}]})
        print("    saved view: Invoices", flush=True)
    else:
        print("    exists: saved view Invoices", flush=True)
    print("==> Seed complete: 5 correspondents, 4 types, 5 tags, "
          "2 storage paths, 8 documents, 1 saved view", flush=True)


if __name__ == "__main__":
    main()
