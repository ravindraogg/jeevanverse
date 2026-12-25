# Post-Fix Audit Report — JeevanVerse / Starr Health Claims Copilot

**Report date:** 2026-12-25  
**Branch:** `remediation/pre-submission` (based on `498e9d7`)  
**Verification basis:** Direct code inspection of all modified modules, 78 backend `pytest` tests, `npm run lint`, `npx tsc --noEmit`, and `npm run build`.

---

## Executive Summary

The codebase has undergone substantial remediation across security, adjudication safety, evaluation contract correctness, durable queue architecture, evidence provenance, SOAP reliability, fraud/audit hardening, database migrations, and frontend completeness.

However, per strict truthfulness requirements, the submission is **NOT YET FULLY VERIFIED FOR PRODUCTION** due to external dependencies and unexecuted live checks:
- **M7 Change Request (`P0-09`)** remains **BLOCKED (external dependency)** because no official M7 specification was present in the repository or accessible competition portal.
- **Live Infrastructure (`P0-07`, `P0-04`, `P1-03`)** — Docker Compose, PostgreSQL, Redis/Celery worker, MinIO, Render deployment, and the live Starr SOAP sandbox were not executed in this local environment.
- **ML Evaluation (`P1-07`)** — `ml/artifacts_v2/evaluation_report.json` still reflects a validation-only split (`test_ratio: 0.0`) and no automated claim-level gold-set evaluation runner was executed.

---

## Detailed Status by Finding

### Fixed and Tested (`FIXED + TESTED`)
- **P0-01 (Auth, RBAC, Tenant Isolation):** Replaced `X-Demo-Role` / `X-Tenant-ID` header trust with PBKDF2-SHA256 password hashing and HMAC-SHA256 signed session tokens (`jv_session` HttpOnly cookie + Bearer token) in `backend/app/core/security.py` and `backend/app/api/auth.py`. Permissions and `tenant_id` are derived strictly server-side. Verified by `test_rbac_and_audit.py` and `test_security_and_storage.py`.
- **P0-03 (Evaluator Contract Correctness):** Isolated evaluator claims in `EVAL_TENANT_ID = "eval-isolated"`, added canonical `eval_request_hash` conflict detection (`409 Conflict` on mismatched payload, idempotent `status_url` on identical payload), and explicitly rejected `network=false` with `400 Bad Request` (`backend/app/api/eval.py`). Verified by `test_eval_contract.py` and `test_eval_hardening.py`.
- **P0-05 (Adjudication Safety):** Removed silent `SMART`/`500000` fallbacks and skipped waiting-period checks. Missing policy plan, sum insured, policy start date, admission/discharge date, diagnosis, age, claim type, line items, or `policy_lookup_error` now route deterministically to `query` with explicit reason codes (`backend/app/services/adjudication/engine.py`). Verified by `test_adjudication_safety.py`.
- **P0-06 (Path Traversal):** Replaced user-supplied filenames in storage keys with UUID-based server keys (`build_storage_key`) and enforced strict path validation and `is_relative_to` root containment in `backend/app/services/storage.py`. Verified by `test_security_and_storage.py`.
- **P0-08 (Document Evidence Provenance):** Added document ID, page number, OCR block reference, bounding box (when available without fabrication), and extraction method persistence, exposed via `GET /api/claims/{claim_id}/evidence` and `/{field_id}` (`backend/app/api/claims.py`), and wired click-to-page/highlight in `frontend/src/app/claims/[claimId]/page.tsx`. Verified by `test_processing_and_evidence.py` and `npm run build`.
- **P1-01 (Remote Download Security):** Implemented IP-pinned DNS resolution (preventing DNS rebinding), private/loopback/link-local/CGNAT/metadata IP blocking, HTTPS downgrade blocking, bounded redirects, streaming byte caps, and magic-byte/MIME/PDF validation (`backend/app/services/evaluation/url_safety.py`, `backend/app/services/ingestion/validation.py`). Verified by `test_eval_hardening.py`.
- **P1-04 (Fraud Pipeline & History):** Wired tenant-scoped fingerprint indexing, near-duplicate similarity (`find_near_duplicates`), non-destructive signal history on reprocess, and claim status/risk recomputation on review (`backend/app/services/fraud/detector.py`, `backend/app/api/metrics.py`). Verified by `test_fraud_pipeline.py` and `test_fraud.py`.
- **P1-05 (Adjudication Rounding & Reconciliation):** Unified monetary arithmetic on `Decimal` with `ROUND_HALF_UP` paise precision, implemented `_allocate_cap` for cataract sub-limits and sum-insured clamping so `sum(line.payable_amount) == payable_amount`, and emitted line-level results on waiting-period rejections. Verified by `test_adjudication_safety.py`.
- **P1-09 (Audit Immutability & Redaction):** Implemented hash-chained `AuditEvent` (`prev_hash`, `event_hash`, `verify_audit_chain`) in `backend/app/services/audit.py` and structured secret/PHI redaction in `backend/app/core/logging.py`.
- **P1-10 (Database Migrations):** Added `backend/alembic.ini` and `backend/alembic/` migrations, verified by `test_migrations.py`.
- **P1-11 (Workbench & API Completeness):** Added ESLint config (`frontend/.eslintrc.json`), missing routes (`/analytics`, `/claims/[claimId]/adjudication`, `/audit`, `/documents`, `/fraud`, `/pilot-and-rollout`, `/settings/users`), fraud review UI, override history, and evidence highlighting. Verified by `npm run lint`, `tsc --noEmit`, and `npm run build`.

### Partially Fixed (`PARTIALLY FIXED`)
- **P0-02 (Secrets):** All hardcoded SOAP credentials and `secret_key` fallbacks were removed from `config.py`, `docs/soap-contract.md`, and tests, with fail-closed production validators. *Remaining:* Baseline git commits `d2bea72` and `498e9d7` still contain historical credential material requiring organiser rotation/history purge.
- **P0-04 (Durable Queue):** Celery/Redis queue, exponential backoff retries, dead-letter state, startup recovery, and manual replay are implemented and unit-tested (`test_queue_and_retries.py`). *Remaining:* No live Redis/Celery worker kill-and-restart test was run locally.
- **P0-07 (Deployment Packaging):** `backend/Dockerfile`, `pyproject.toml` (`psycopg[binary]`, `ml` extras), `docker-compose.yml` (`minio-init`, `migrate`, `worker`), `render.yaml` (API + worker + web), and `health/ready` dependency checks are updated. *Remaining:* No live Docker/Render/PostgreSQL/Redis/MinIO smoke test executed.
- **P1-03 (SOAP Reliability):** Process-wide session cache, `SoapDelivery` outbox, `GetClaimStatus` reconciliation, and audit events are implemented and unit-tested (`test_soap_outbox.py`, `test_soap_hardening.py`). *Remaining:* Live Starr SOAP sandbox not called.
- **P1-06 (External OCR/LLM Safety):** Default `llm_provider` changed to `local`, PDF page/pixel limits added. *Remaining:* External provider data-residency contract is outside repository scope.
- **P1-08 (Testing & CI):** 78 backend tests and frontend lint/typecheck/build pass. *Remaining:* `ruff` is not installed in the local Python environment, and no Playwright E2E suite was run.
- **P1-12 (Docs & M1 Evidence):** Fixed broken `README.md` links and `docs/api-reference.md` auth/health/SOAP documentation drift. *Remaining:* Measured M1 pilot baseline evidence is external.

### Not Fixed (`NOT FIXED`)
- **P1-07 (ML Evaluation Trustworthiness):** `ml/artifacts_v2/evaluation_report.json` still reports validation-only metrics (`test_ratio: 0.0`) and no automated claim-level gold-set evaluation run was performed.

### Blocked by External Dependency (`BLOCKED (external dependency)`)
- **P0-09 (M7 Change Request):** Official M7 claim type and co-pay specification is unavailable in the repository and competition portal; intentionally not guessed.
