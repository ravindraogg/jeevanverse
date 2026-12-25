# Deployment Readiness Audit

Audit date: 2026-12-24 · Baseline `498e9d7` · No deployment was created, modified, or contacted. No deployed URL or live environment is documented in the repository.

**Verdict:** **NOT READY FOR PRODUCTION / LIVE VERIFICATION BLOCKED.** The repository contains Dockerfiles, a Compose stack, and a Render blueprint, but the deployable backend image is missing required runtime assets/dependencies, the Render setup is API-only with ephemeral SQLite/local queue, the Compose Postgres path is missing the `psycopg` driver, migrations are absent, and there is no live URL/health/e2e evidence. The spec defines a feature complete only when it works on the deployed application (SPEC §17).

---

## 1. Deployment assets reviewed

| Asset | File | Summary |
|---|---|---|
| Backend image | `backend/Dockerfile:1-12` | `python:3.12-slim`; copies `pyproject.toml`, runs `pip install .`, copies `app` and `scripts`; uvicorn CMD |
| Backend dependencies | `backend/pyproject.toml:6-22` | FastAPI, uvicorn, pydantic, pydantic-settings, SQLAlchemy, alembic, httpx, PyMuPDF, Pillow, python-multipart, openai, celery, redis, boto3, prometheus-client |
| Frontend image | `frontend/Dockerfile:1-10` | `node:22-alpine`; `npm install`; `npm run build`; `npm start` |
| Compose | `docker-compose.yml:1-87` | postgres (pgvector/pg16), redis, minio, backend, worker, frontend; volumes pgdata/miniodata |
| Render | `render.yaml:1-33` | Single API web service, Docker, rootDir backend, free plan, `/health/live`, env vars (APP_ENV production, SQLite URL, local queue true, eval true, Gemini provider, SOAP endpoint/namespace/credentials) |
| CI | `.github/workflows/ci.yml:1-35` | Backend: pip install dev, `ruff check app tests`, `pytest -q`. Frontend: `npm ci`, `npm run lint`, `npm run build` |
| Env template | `.env.example`; `backend/app/core/config.py` | Settings/env names inspected; no secret values reproduced |

---

## 2. Findings

### P0-07 — Runtime packaging omissions and ephemeral infrastructure
- **Severity:** P0
- **Affected requirements:** DEP.1, DEP.3–DEP.6, M2.4, M3.3, EVAL.4, SPEC §17
- **Location:** `backend/Dockerfile:5-9`; `backend/pyproject.toml:6-22`; `backend/app/services/policies/loader.py:19-24,43-50`; `backend/app/services/classification/v2_classifier.py:18-23,53-57`; `render.yaml:1-33`; `docker-compose.yml:28-87`; `.gitignore:21`
- **Observed behaviour:**
  1. **Policies missing:** `backend/Dockerfile` copies only `app` and `scripts`; `ensure_policies_loaded` searches parent directories for `dataset/policies` and returns 0 if absent. In the built image no dataset exists, so `/api/policies` and `PolicyChunk` citation/reasoning tables stay empty; adjudication still calculates rules from hardcoded configs, but policy citation verification has no chunks.
  2. **ML assets/deps missing:** `ml/artifacts_v2` is not copied and `*.pt` is ignored by git; `visual_efficientnet_b0_best.pt` is untracked locally. Backend dependencies omit `torch`, `torchvision`, `joblib`, `scikit-learn`, `numpy`, `paddleocr`; therefore V2 inference cannot load and worker falls back to OCR keyword classification. OCR itself defaults to external Gemini/OpenAI or empty text (Paddle only if explicitly requested).
  3. **Tracked SQLite not in image:** `backend/starr_claims.db` is tracked (commit `498e9d7`) but not copied by Dockerfile; `Base.metadata.create_all` creates an empty DB in container. The tracked DB's gold-seeded claims/audit are local artifacts, not a deployable seed (and should not be shipped as real decisions anyway).
  4. **Render only API:** `render.yaml` defines one `jeevanverse-starr-api` service; no frontend service, no `NEXT_PUBLIC_API_BASE_URL`/CORS production origin, no worker, no managed DB/Redis/object store, no disks. Free plan + SQLite on ephemeral disk + `USE_LOCAL_QUEUE=true` means data/jobs vanish on restart/redeploy and in-process tasks are lost.
  5. **Compose Postgres driver missing:** Compose sets `DATABASE_URL=postgresql+psycopg://...` for backend/worker, but `psycopg` (or `psycopg2-binary`) is not declared in `pyproject.toml`; `pip install .` will not install it, so the Postgres connection fails.
  6. **MinIO/S3 issues:** Compose defines MinIO but creates no bucket and backend/worker don't depend on MinIO health; `StorageService` silently catches S3 errors and falls back to local disk, while backend and worker containers have separate ephemeral filesystems, so backend-written objects may not be visible to worker (or vice versa). S3 access key/secret/bucket not wired in Compose env beyond endpoint; `.env.example` credentials may differ.
  7. **Compose env/migrations:** `env_file: .env.example` for containers (development defaults); no startup migration step; no healthchecks for backend/worker/frontend/minio; no restart policies.
- **Why it matters:** The deployed application cannot satisfy policy citation, ML classification, data durability, or hidden-claim reliability; Docker Compose Postgres mode fails at runtime; acceptance requires deployed functionality.
- **Reproduction evidence:** Dockerfile, pyproject, render.yaml, compose, loader/classifier/storage code inspection. `pytest` passes locally only because `dataset/`, untracked checkpoint, local storage, and SQLite DB exist in the working tree. `render.yaml` contains one service; no live URL in repo.
- **Recommended correction:** Multi-stage backend image including policy dataset (or DB/object-store loading) and approved model artifacts/runtime deps; add `psycopg[binary]`; add Alembic migrations at deploy/init; provision managed PostgreSQL/Redis/S3 or equivalent with durable worker, persistent storage, bucket creation, and secrets; deploy frontend with production API/CORS; remove tracked demo DB/seed from production; add Compose healthchecks/restart/dependencies; run CI Docker build + health/eval smoke.

### P1-10 — No database migrations/schema lifecycle; tracked demo DB
- **Severity:** P1 · **Affected:** DEP.5, SEC.3, EVAL.1
- **Location:** `backend/app/main.py:18-26`; `backend/app/db/session.py`; `backend/app/models/claims.py`; absence of `backend/alembic.ini` and migrations directory; tracked `backend/starr_claims.db`
- **Observed:** Alembic is listed in dependencies but no migrations/config exist; tables are auto-created in app lifespan (`Base.metadata.create_all`). Tracked SQLite DB holds seeded claims (5 gold claims with exact gold decisions/payables), synthetic OCR text, audit/fraud/soap rows. Default DB URL `sqlite:///./starr_claims.db`; tests connect to default DB if env is not overridden and test eval creates `EVAL-TEST-001` in it.
- **Why it matters:** Production schema evolution/rollback impossible; SQLite limitations/concurrency; demo data leakage/incorrect analytics; tests mutate tracked data.
- **Reproduction:** Directory check (`alembic.ini` false, `alembic/` false); DB query in `TEST_EXECUTION_RESULTS.md`; git tracking check.
- **Correction:** Initial Alembic migration + upgrade checks in CI/deploy; PostgreSQL production; tenant-aware constraints/FKs/types; remove tracked DB and ensure tests always use temp DB fixtures.

### P1-08 (CI/deploy scope) — CI pipeline hygiene and frontend lint failure
- **Severity:** P1 · **Affected:** DEP.8, QA.9
- **Location:** `.github/workflows/ci.yml:19-35`; `frontend/package.json:5-10`
- **Observed:** Frontend job runs `npm run lint` (`next lint`), which exits 1 locally because no ESLint config/dependency exists and `next lint` prompts interactively. `npx tsc --noEmit` and `npm run build` pass locally. Backend job runs `ruff check app tests` (ruff not installed locally; not verified) and `pytest -q` (14 passed locally with isolated env). No Docker build, Compose up, migration check, deployed smoke, frontend e2e, or security scan in CI.
- **Why it matters:** CI frontend job is expected red, blocking merges/releases; packaging/deploy regressions are not caught.
- **Correction:** Add ESLint config/devDependencies and deterministic `eslint` script, run ruff/test/build/Docker build/migrations in CI, add secret scanning and smoke tests.

### P2-01/P2-03/P2-04 — Environments, observability, frontend deploy docs
- **Severity:** P2
- **Observed:** Render expects `GEMINI_API_KEY`/`CORS_ORIGINS`/`SOAP_PASSWORD` manual sync; no production `SECRET_KEY`/SOAP creds defaults fail-open; no frontend service in `render.yaml`; frontend Dockerfile uses `npm install` (lockfile not deterministic) and default `next start`; no `.dockerignore` context optimization; no Prometheus `/metrics` endpoint despite dependency; health readiness only DB SELECT 1; no backups/retention/monitoring/alerting; UI claims India region without deployment evidence; `frontend/Dockerfile` needs `NEXT_PUBLIC_API_BASE_URL` at build time (not build arg) for proper client bundle.
- **Correction:** Add production env/secret management, deploy both services, use `npm ci`, build args for public API URL, `/metrics` and readiness for storage/queue, backups/monitoring, verified region.

---

## 3. Deployment verification status matrix

| Check | Status | Evidence |
|---|---|---|
| Backend syntax/units | VERIFIED locally | 34 Python files AST-parse clean; 14 pytest pass in temp DB/storage |
| Frontend production build | VERIFIED locally | `npm run build` exit 0; 11 routes generated |
| Frontend typecheck | VERIFIED locally | `npx tsc --noEmit` exit 0 |
| Frontend lint / CI | FAIL locally | `npm run lint` exit 1 (no ESLint config) |
| Backend lint | NOT VERIFIED locally | `python -m ruff` → no module named ruff; CI installs dev extras |
| Backend container build | NOT EXECUTED / FAIL by inspection | Missing dataset/ML assets/deps; no live build run |
| Docker Compose up | NOT EXECUTED / FAIL by inspection | psycopg missing; MinIO bucket init absent; no migrations |
| Render deployment | BLOCKED | No deployed URL; blueprint API-only/ephemeral SQLite/local queue |
| Database migrations | MISSING | No alembic.ini/migrations |
| Live health/readiness | BLOCKED | No deployed environment available |
| Live upload→decision e2e | BLOCKED | Requires deployed app + approved services; pipeline untested |
| Live SOAP sandbox | BLOCKED | Not exercised; mock tests only |
| Live eval endpoint hidden-style smoke (`network=true`) | BLOCKED/NOT EXECUTED | Avoided external fetch; contract shape tested with TestClient |

---

## 4. Minimum path to deployment readiness

1. **Fix packaging:** add `psycopg[binary]`, include policy documents in image (or load from DB/object store), package/host model artifacts with required ML deps or a model service, include migrations, remove demo DB from deploy.
2. **Provide durable infrastructure:** managed PostgreSQL + Redis/Celery worker + private S3-compatible bucket with bucket creation and encryption; persistent logs/metrics; secrets manager.
3. **Deploy both tiers:** Render/other blueprint for frontend + backend with production `NEXT_PUBLIC_API_BASE_URL`, CORS origin, TLS, health/readiness including queue/storage.
4. **Add migrations/startup checks:** Alembic upgrade on deploy, schema smoke, no `create_all` reliance in production.
5. **Verify live:** record URL and evidence for `/health/live`, `/health/ready`, login/auth flow, upload→process→decision, eval contract with real/test files, SOAP sandbox decision/reconciliation (synthetic data), and frontend pages. Store screenshots/logs without secrets.
6. **Make CI green and complete:** ESLint fix, ruff, tests, Docker build, Compose smoke, migrations check, secret scan.

**Conclusion:** Current repo is a strong local prototype but **cannot be represented as deployed or production-ready**; DEP.2 remains BLOCKED until a live environment is provided and verified.
