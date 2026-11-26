# Paperless-ngx tester environment

Baseline: `v3.5.1` — `35b0439195bbdb87a6d519152e6782abe0720c3b` (latest stable
GitHub Release, published 2026-11-18; `v3.5.0` was published the day before).

Fork: <https://github.com/sma-rl-dev/paperless-ngx>, branch
`tester-env-baseline` = upstream v3.5.1 plus one tooling-only commit (the
files listed under "Tooling files" below; no upstream file modified). In the
corpus this fork is the submodule at `apps/paperless-ngx`, and `app_cli` is
submodule-relative (`tester-env`, never `deployment/...` or `apps/...`).

## Quick Start

```bash
./tester-env deploy    # Build editable-source image, start broker+db+webserver
./tester-env seed      # Create the deterministic Harbor & Pine office data
./tester-env verify    # Assert login page, API and every seeded record
./tester-env reset     # Clean slate (compose down -v; image kept)
./tester-env stop      # Stop containers, keep data
./tester-env logs      # Tail service logs
./tester-env status    # Service state + URL
```

`./tester-env --help` lists options (`--port`, `--run-id`) and commands.

## Stack

- Three Compose services, host port `8000` → webserver container port 8000.
- `webserver`: built from the editable checkout root `Dockerfile`
  (Node 24 frontend compile + `uv pip install` backend + `collectstatic`).
  No prebuilt image is used; upstream compose files reference prebuilt
  `ghcr.io` images, so `docker-compose.tester-env.yml` is a build override.
- `broker`: `valkey:9-alpine` (`PAPERLESS_REDIS=redis://broker:6379`).
- `db`: `postgres:18` (`PAPERLESS_DBENGINE=postgresql`).
- State is in named volumes `paperless-ngx-data/media/redis/pgdata` suffixed
  by `RUN_ID`, so parallel runs do not collide and no bind mount dirties the
  checkout. `reset` (`compose down -v`) removes containers + volumes but never
  the image; the image tag comes from `IMAGE_TAG` (content-addressed by
  `scripts/rl-env`, default `tester-env-paperless-ngx:dev`) and `RUN_ID` only
  scopes the compose project, containers and volumes — never the image name.

## Credentials and first run

- `admin` / `TesterEnv123!` (override with `PAPERLESS_ADMIN_USER` /
  `PAPERLESS_ADMIN_PASSWORD`). The `init-superuser` s6 service auto-creates
  the superuser deterministically on first boot (confirmed in webserver logs).
- Required env (defaults in the compose overlay, overridable):
  `PAPERLESS_SECRET_KEY`, `PAPERLESS_ADMIN_MAIL`.
- `PAPERLESS_OCR_MODE=skip` in the tester-env overlay: seed PDFs carry a text
  layer, so consumption needs no OCR and stays deterministic.
- First boot takes minutes (migrations + superuser + frontend); `deploy`
  polls `GET /` until the login page answers.

## Reset

`./tester-env reset` = `docker compose down -v` (containers + 4 named volumes
removed, image kept). `./tester-env deploy` afterwards returns to Ready with
a fresh DB. Leftover smoke-test tags or probe docs are wiped by reset; there
is no random data and no external service.

## Build cost

- Measured 2026-11-26: cold editable-source build is multi-minute (Node 24
  frontend compile + full Python/`uv` install incl. torch CPU index + system
  packages); fully-cached rebuild reuses all layers (instant). Upstream's
  Dockerfile has no BuildKit cache mounts, so source mutations rebuild the
  `uv`/pip layer: expect slow incremental rebuilds.
- Image: `tester-env-paperless-ngx:dev`. OCR consumer pipeline is async
  (Celery/valkey); seed oracles prefer text PDFs and allow for consumer
  latency (~20-30 s per seed cycle).

## Seed data

`./tester-env seed` runs `tester-env-seed.py` (host `python3`, stdlib only)
against the running app: token-auth REST get-or-create of master data, then
multipart upload of 8 generated text-layer PDFs via
`/api/documents/post_document/`, polling consumption to 8/8 with non-empty
content, then metadata PATCH and the `Invoices` saved view. Idempotent:
reruns skip existing titles with identical counts. `./tester-env verify`
re-checks login page + `/api/` + token auth and asserts exact counts/names;
on a fresh DB it passes UNSEEDED, on a partial seed it fails. Static
requirement manifest: `tester-env-seed.json`.

Theme: Harbor & Pine Studio office paperwork (fixed titles/dates Nov 2025 –
Feb 2026).

| Entity | Values |
|---|---|
| Correspondents (5) | City Power & Light, Northwind Telecom, Greenfield Accounting, Harbor Lane Insurance, Bayview Office Supply |
| Document types (4) | Invoice, Contract, Bank Statement, Receipt |
| Tags (5) | invoices, tax-2025, utilities, insurance, receipts |
| Storage paths (2) | Finance archive, Contracts archive |
| Documents (8) | City Power bill Nov 2025 (Invoice), Northwind invoice Dec 2025 (Invoice), Greenfield engagement letter 2026 (Contract), Harbor Lane Insurance policy renewal (Contract, search phrase `Harbor Lane storm deductible rider`), Greenfield tax invoice Q4 2025 (Invoice), Bayview receipt standing desk (Receipt), Bayview receipt printer paper (Receipt), Northwind contract renewal 2026 (Contract, untagged edge case) |
| Saved views (1) | `Invoices` (document type is Invoice, newest first) |

## Browser-verified oracles

Browser-checker 2026-11-26 at `http://host.docker.internal:8000/` as
admin: documents table shows the 8 seeded titles; tag filter `receipts`
shows 2 docs; saved view `Invoices` shows 3 invoices; search for
`Harbor Lane storm deductible rider` hits the insurance renewal; one detail
shows correspondent/type/tags/content. Reset via compose down -v verified.

## Tooling files

- `tester-env` (executable CLI)
- `docker-compose.tester-env.yml` (build override + broker + db)
- `tester-env-seed.py` (deterministic REST seed)
- `tester-env-verify.py` (readiness + exact seed assertions)
- `tester-env-seed.json` (static seed manifest)
- `DEPLOY-SMA.md` (this file)
