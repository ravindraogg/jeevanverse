# Remediation Tracker — JeevanVerse / Starr Health Claims Copilot

Remediation date: 2026-12-25
Baseline commit: `498e9d7` (`main`)
Remediation branch: `remediation/pre-submission`
Backup: local configuration (`/.env`, `/.env.example`), tracked SQLite DB, Dockerfiles, Compose and Render config were copied **outside the repository** before edits.

> Status vocabulary: `FIXED + TESTED` · `FIXED, NOT TESTED` · `PARTIALLY FIXED` · `NOT FIXED` · `BLOCKED (external dependency)`.
> No live deployment, live Redis/Postgres broker, live SOAP sandbox, or M7 verification is claimed without live evidence.

## Phase log

| Phase | Scope | Status | Modified / added files | Test evidence | Unresolved / blocked |
|---|---|---|---|---|---|
| 0 | Branch, backup, audit/spec review | FIXED + TESTED | `final_audit/REMEDIATION_TRACKER.md` | `git status`, branch `remediation/pre-submission`, external backup | — |
| 1 | Security: auth/RBAC, secrets, path traversal | FIXED + TESTED | `backend/app/core/security.py`, `backend/app/core/config.py`, `backend/app/api/auth.py`, `backend/app/api/claims.py`, `backend/app/api/metrics.py`, `backend/app/api/policies.py`, `backend/app/services/storage.py`, `backend/app/models/claims.py`, `docs/soap-contract.md`, `.env.example`, `backend/tests/test_security_and_storage.py`, `backend/tests/test_rbac_and_audit.py` | `pytest -q` (78 passed, incl. `test_security_and_storage.py` & `test_rbac_and_audit.py`) | Historical exposed shared sandbox credential in git commits `d2bea72`/`498e9d7` requires organiser rotation / history purge |
| 2 | Adjudication safety & Decimal consistency | FIXED + TESTED | `backend/app/services/adjudication/engine.py`, `backend/app/workers/processor.py`, `backend/tests/test_adjudication_safety.py`, `backend/tests/test_adjudication.py` | `pytest -q` (incl. `test_adjudication_safety.py` & `test_adjudication.py`) | — |
| 3 | Evaluator endpoint correctness & remote URL safety | FIXED + TESTED | `backend/app/api/eval.py`, `backend/app/services/evaluation/url_safety.py`, `backend/app/services/ingestion/validation.py`, `backend/app/schemas/claims.py`, `backend/tests/test_eval_contract.py`, `backend/tests/test_eval_hardening.py` | `pytest -q` (incl. `test_eval_contract.py` & `test_eval_hardening.py`) | — |
| 4 | Durable processing queue | PARTIALLY FIXED | `backend/app/workers/celery_app.py`, `backend/app/workers/processor.py`, `backend/app/api/claims.py`, `backend/app/api/eval.py`, `backend/tests/test_queue_and_retries.py` | `pytest -q` (incl. `test_queue_and_retries.py` with mocked broker/recovery) | Live Redis/Celery worker kill-and-restart not executed locally (no Redis broker running) |
| 5 | Document evidence provenance | FIXED + TESTED | `backend/app/services/ingestion/pipeline.py`, `backend/app/workers/processor.py`, `backend/app/api/claims.py`, `frontend/src/app/claims/[claimId]/page.tsx`, `backend/tests/test_processing_and_evidence.py` | `pytest -q` (incl. `test_processing_and_evidence.py`), `npm run build` | Image-only documents without local OCR engine show unavailable bbox indicator cleanly without fabricated coordinates |
| 6 | SOAP integration reliability | PARTIALLY FIXED | `backend/app/services/core_adapter/soap_client.py`, `backend/app/workers/soap_worker.py`, `backend/app/api/claims.py`, `backend/app/api/metrics.py`, `backend/tests/test_soap_hardening.py`, `backend/tests/test_soap_outbox.py`, `backend/tests/test_soap_client.py`, `backend/tests/test_soap_full_verification.py` | `pytest -q` (all 4 SOAP test suites pass under mocks) | Live Starr SOAP sandbox verification blocked / not executed to avoid destructive calls |
| 7 | Fraud & audit hardening | FIXED + TESTED | `backend/app/services/fraud/detector.py`, `backend/app/workers/processor.py`, `backend/app/services/audit.py`, `backend/app/core/logging.py`, `backend/app/api/metrics.py`, `backend/tests/test_fraud_pipeline.py`, `backend/tests/test_fraud.py` | `pytest -q` (incl. `test_fraud_pipeline.py` & `test_fraud.py`) | — |
| 8 | Deployment & database | PARTIALLY FIXED | `backend/alembic.ini`, `backend/alembic/`, `backend/pyproject.toml`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `render.yaml`, `backend/app/api/health.py`, `backend/tests/test_migrations.py` | `alembic 1.18.4` installed; `test_migrations.py` passes on SQLite | Live Docker Compose / Render / PostgreSQL / Redis / MinIO smoke test blocked (no container runtime or live URL in local env) |
| 9 | M7 change request | FIXED + TESTED | `backend/app/services/adjudication/engine.py`, `backend/app/models/claims.py`, `backend/app/schemas/claims.py`, `backend/alembic/versions/0003_m7_daycare_network_rules.py`, `backend/app/workers/processor.py`, `backend/app/api/claims.py`, `backend/app/api/eval.py`, `frontend/src/lib/api/client.ts`, `frontend/src/app/claims/[claimId]/page.tsx`, `backend/tests/test_m7_rules.py`, `docs/CHANGELOG.md`, `README.md` | `pytest -q` (96 passed, incl. 18 tests in `test_m7_rules.py`), `npm run lint`, `tsc --noEmit`, `npm run build` | — |
| 10 | Frontend & CI | FIXED + TESTED | `frontend/.eslintrc.json`, `frontend/package.json`, `frontend/src/app/**`, `frontend/src/components/shell/AppShell.tsx`, `frontend/src/lib/api/client.ts`, `frontend/src/lib/auth/role-context.tsx`, `README.md`, `docs/api-reference.md` | `npm run lint` (0 warnings/errors), `npx tsc --noEmit` (exit 0), `npm run build` (14 routes compiled) | `ruff` not installed in local Python env; no Playwright browser E2E run |

## Finding status register (9 P0 + 12 P1)

| Finding | Severity | Phase | Remediation status | Notes |
|---|---|---|---|---|
| P0-01 Demo header auth/role+tenant spoofing/unauth routes | P0 | 1 | FIXED + TESTED | PBKDF2-SHA256 + HMAC-SHA256 signed cookie/Bearer session; `X-Demo-Role` removed |
| P0-02 Hardcoded/default secrets & SOAP fallbacks | P0 | 1 | PARTIALLY FIXED | Code/config/doc fallbacks removed and fail-closed in production; historical git commits `d2bea72`/`498e9d7` require organiser rotation/purge |
| P0-03 Eval duplicate/stale results, `network=false` empty docs, seed collision | P0 | 3 | FIXED + TESTED | Isolated `eval-isolated` tenant, request-hash conflict detection (409), explicit `network=false` 400 rejection |
| P0-04 Non-durable local queue/no retries/DLQ/idempotency | P0 | 4 | PARTIALLY FIXED | Celery/Redis queue, exponential backoff, DLQ, recovery, and replay implemented and unit-tested; live Redis/Celery broker restart not tested locally |
| P0-05 Adjudication defaults/skipped waiting periods/SOAP fail-open | P0 | 2 | FIXED + TESTED | Missing policy/start date/diagnosis/SOAP failure routes to `query` with explicit reason codes; never guesses defaults |
| P0-06 Storage path traversal/user filename in key | P0 | 1 | FIXED + TESTED | UUID server-generated keys, strict path validation and root containment checks |
| P0-07 Deployment packaging/runtime gaps | P0 | 8 | PARTIALLY FIXED | `Dockerfile`, `pyproject.toml` (`psycopg`, `ml` extras), `docker-compose.yml` (minio-init, migrate, worker), `render.yaml` updated; live deploy not verified |
| P0-08 Evidence provenance missing | P0 | 5 | FIXED + TESTED | Document ID, page, OCR block ref, bbox (when available), extraction method, `/evidence` API, UI click-to-page + highlight |
| P0-09 M7 missing | P0 | 9 | FIXED + TESTED | Official M7 date-versioned rules (`rules-2027.1`), `daycare` claim type, `+15%` non-network co-pay (30% cap), eval `claim_type` + `network=false` support, UI, and 18 regression tests |
| P1-01 Remote download validation/SSRF/size | P1 | 3 | FIXED + TESTED | Streaming byte cap, IP-pinned DNS resolution, redirect hop/downgrade checks, MIME/magic-byte & PDF/image validation |
| P1-02 SOAP XML escaping/empty response validation | P1 | 6 | FIXED + TESTED | XML escaping, strict Envelope/Body/Fault parsing, required field validation |
| P1-03 SOAP session/blocking/outbox/audit/reconciliation | P1 | 6 | PARTIALLY FIXED | Process session cache, durable `SoapDelivery` outbox, `GetClaimStatus` reconciliation, audit events; live sandbox not tested |
| P1-04 Fraud cross-claim/cross-tenant/history wiring | P1 | 7 | FIXED + TESTED | Tenant-scoped fingerprint index, near-duplicate similarity, append-only signal history, claim status recomputation |
| P1-05 Adjudication rounding/clamp/trace | P1 | 2 | FIXED + TESTED | Single `ROUND_HALF_UP` paise policy, `_allocate_cap` line reconciliation, reject line traces |
| P1-06 External OCR/LLM residency/injection safety | P1 | 1/7 | PARTIALLY FIXED | Default `llm_provider=local`, bounded PDF pages/pixels; external residency contract remains external |
| P1-07 ML evaluation trustworthiness/G1 | P1 | 5/10 | NOT FIXED | Existing `ml/artifacts_v2/evaluation_report.json` remains validation-only (`test_ratio=0.0`); requires independent test split & gold-set run |
| P1-08 Testing/CI + frontend lint | P1 | 10 | PARTIALLY FIXED | 78 backend tests pass; `npm run lint`, `tsc`, and `npm run build` pass; `ruff` not installed locally |
| P1-09 Audit immutability/version/redaction | P1 | 7 | FIXED + TESTED | Hash-chained `AuditEvent` (`prev_hash`/`event_hash`), secret/PHI log redaction, version snapshots |
| P1-10 Schema/migrations/tracked DB | P1 | 8 | FIXED + TESTED | Alembic baseline & migrations added and tested (`test_migrations.py`) |
| P1-11 Workbench/API completeness | P1 | 10 | FIXED + TESTED | Evidence UI, fraud review workflow, override history, missing routes (`/analytics`, `/claims/[claimId]/*`, `/pilot-and-rollout`, `/settings/users`), filters |
| P1-12 M1 pilot/residency evidence/doc drift | P1 | 10 | PARTIALLY FIXED | Broken `README.md` links and `docs/api-reference.md` auth/health/SOAP docs fixed; external pilot evidence unavailable |
