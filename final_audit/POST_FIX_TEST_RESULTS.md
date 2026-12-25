# Post-Fix Test Results — JeevanVerse / Starr Health Claims Copilot

**Execution date:** 2026-12-25  
**Branch:** `remediation/pre-submission`

---

## 1. Backend Unit & Integration Tests (`pytest`)

- **Command:** `cd backend; pytest -q --tb=short`
- **Result:** **78 passed in 128.79s (0:02:08)** — exit code `0`, 0 failed, 0 skipped.
- **Test files executed (16):**
  - `test_adjudication.py`
  - `test_adjudication_safety.py`
  - `test_claims_api_filters_and_jobs.py`
  - `test_eval_contract.py`
  - `test_eval_hardening.py`
  - `test_fraud.py`
  - `test_fraud_pipeline.py`
  - `test_migrations.py`
  - `test_processing_and_evidence.py`
  - `test_queue_and_retries.py`
  - `test_rbac_and_audit.py`
  - `test_security_and_storage.py`
  - `test_soap_client.py`
  - `test_soap_full_verification.py`
  - `test_soap_hardening.py`
  - `test_soap_outbox.py`

> Note: Queue, SOAP, and remote URL download tests run against isolated temporary SQLite databases/storage roots and mocked HTTP/SOAP transports (`respx` / monkeypatched async transports).

---

## 2. Backend Lint & Migration Tooling

- **Alembic check:** `python -m alembic --version` -> `alembic 1.18.4` (exit code `0`). Migration execution verified via `test_migrations.py`.
- **Ruff check:** `python -m ruff check app tests` -> **NOT RUN** (`No module named ruff` in local Python environment).

---

## 3. Frontend Lint, Typecheck & Production Build

- **ESLint:** `cd frontend; npm run lint` -> **PASSED** (`✔ No ESLint warnings or errors`, exit code `0`).
- **TypeScript:** `cd frontend; npx tsc --noEmit` -> **PASSED** (exit code `0`).
- **Production Build:** `cd frontend; npm run build` -> **PASSED** (exit code `0`, Next.js `15.5.31`, 14 routes compiled cleanly: `/`, `/_not-found`, `/analytics`, `/audit`, `/claims`, `/claims/[claimId]`, `/claims/[claimId]/adjudication`, `/claims/[claimId]/audit`, `/claims/[claimId]/documents`, `/claims/[claimId]/fraud`, `/claims/new`, `/dashboard`, `/login`, `/pilot-and-rollout`, `/policies`, `/settings/integrations`, `/settings/users`).

---

## 4. Checks Not Executed / Blocked in Local Environment

| Check | Status | Reason |
|---|---|---|
| Live Docker Compose stack (`postgres`, `redis`, `minio`, `migrate`, `backend`, `worker`, `frontend`) | NOT EXECUTED | No live container/broker/database runtime in local environment |
| Live Celery worker kill & restart recovery | NOT EXECUTED | No live Redis broker running locally (unit-tested via `test_queue_and_retries.py`) |
| Live Starr SOAP sandbox calls | NOT EXECUTED | Avoids destructive duplicate submissions; no sandbox credentials in `.env` |
| Live Render deployment smoke test | NOT EXECUTED | No deployed URL or Render credentials in local environment |
| Playwright / browser E2E suite | NOT EXECUTED | No browser E2E suite configured or run |
| Gold-set 20-claim pipeline evaluation & ML test-split retraining | NOT EXECUTED | No independent test split or live Gemini/OCR evaluation run executed |
