#!/usr/bin/env python3
"""Verify paperless-ngx tester-env readiness plus deterministic seed counts.

Checks: login page 200, /api/ reachable, token auth works.
If any seed data is present (documents or tags), asserts exact expected
counts and key names; on a fresh (unseeded) DB it passes with an UNSEEDED
note. A partial seed therefore FAILS.

Usage: python3 tester-env-verify.py [--port PORT]
Env: PAPERLESS_ADMIN_USER / PAPERLESS_ADMIN_PASSWORD
Exit 0 on success, 1 on failure.
"""
import json
import os
import sys
import urllib.request

EXPECTED = {
    "correspondents": (5, ["City Power & Light", "Northwind Telecom",
                           "Greenfield Accounting", "Harbor Lane Insurance",
                           "Bayview Office Supply"]),
    "document_types": (4, ["Invoice", "Contract", "Bank Statement", "Receipt"]),
    "tags": (5, ["invoices", "tax-2025", "utilities", "insurance", "receipts"]),
    "storage_paths": (2, ["Finance archive", "Contracts archive"]),
    "documents": (8, ["City Power bill - November 2025",
                      "Northwind Telecom invoice - December 2025",
                      "Greenfield Accounting engagement letter 2026",
                      "Harbor Lane Insurance policy renewal",
                      "Greenfield Accounting tax invoice Q4 2025",
                      "Bayview receipt - standing desk",
                      "Bayview receipt - printer paper",
                      "Northwind Telecom contract renewal 2026"]),
    "saved_views": (1, ["Invoices"]),
}


def get(base, path, token=None):
    req = urllib.request.Request(base + path)
    if token:
        req.add_header("Authorization", "Token " + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "replace")


def get_all(base, token, path):
    out, url = [], path
    while url:
        _, raw = get(base, url, token)
        page = json.loads(raw, strict=False)
        out.extend(page["results"])
        nxt = page.get("next")
        url = nxt[len(base):] if nxt and nxt.startswith(base) else nxt
    return out


def main():
    port = sys.argv[sys.argv.index("--port") + 1] if "--port" in sys.argv else "8000"
    user = os.environ.get("PAPERLESS_ADMIN_USER", "admin")
    password = os.environ.get("PAPERLESS_ADMIN_PASSWORD", "TesterEnv123!")
    base = "http://localhost:%s" % port
    failures = []

    try:
        status, body = get(base, "/")
        # Unauthenticated / returns the login page (200) or a redirect to it.
        if status not in (200, 302) or ("login" not in body.lower()
                                       and status == 200 and "paperless" not in body.lower()):
            failures.append("login page check failed (status %s)" % status)
        else:
            print("login page: OK (status %s)" % status)
    except Exception as e:
        failures.append("login page unreachable: %s" % e)

    try:
        status, _ = get(base, "/api/")
        print("/api/: OK (status %s)" % status)
    except Exception as e:
        failures.append("/api/ unreachable: %s" % e)

    try:
        req = urllib.request.Request(
            base + "/api/token/",
            data=json.dumps({"username": user, "password": password}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            token = json.loads(r.read().decode())["token"]
        print("token auth as %s: OK" % user)
    except Exception as e:
        failures.append("token auth failed: %s" % e)
        token = None

    if token:
        counts = {}
        names = {}
        for endpoint in EXPECTED:
            try:
                objs = get_all(base, token, "/api/%s/" % endpoint)
                counts[endpoint] = len(objs)
                names[endpoint] = sorted(o.get("name") or o.get("title") for o in objs)
            except Exception as e:
                failures.append("GET /api/%s/ failed: %s" % (endpoint, e))
        print("counts: %s" % json.dumps(counts, sort_keys=True))
        seeded = counts.get("documents", 0) > 0 or counts.get("tags", 0) > 0
        if not seeded and not failures:
            print("UNSEEDED: fresh DB, basic checks passed (run ./tester-env seed)")
        elif seeded:
            for endpoint, (n, want_names) in EXPECTED.items():
                if counts.get(endpoint) != n:
                    failures.append("%s: expected %d, got %s" %
                                    (endpoint, n, counts.get(endpoint)))
                elif sorted(want_names) != names.get(endpoint):
                    failures.append("%s names mismatch: %s" %
                                    (endpoint, names.get(endpoint)))
                else:
                    print("%s: OK (%d, names match)" % (endpoint, n))
            # Every seeded document must have extracted text content.
            try:
                docs = get_all(base, token, "/api/documents/")
                empty = [d["title"] for d in docs if not (d.get("content") or "").strip()]
                if empty:
                    failures.append("documents without content: %s" % empty)
                else:
                    print("documents content: OK (8/8 non-empty)")
            except Exception as e:
                failures.append("content check failed: %s" % e)

    if failures:
        print("VERIFY FAILED:")
        for f in failures:
            print("  - %s" % f)
        return 1
    print("==> Verify OK: %s" % base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
