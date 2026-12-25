# Remaining Blockers — JeevanVerse / Starr Health Claims Copilot

**Date:** 2026-12-25  
**Branch:** `remediation/pre-submission`

---

## 1. Hard Submission Blockers

1. **Live Deployment & Infrastructure Verification (`P0-07`, `P0-04`, `P1-03`) — NOT VERIFIED LIVE**
   - **Gap:** `render.yaml`, `docker-compose.yml`, `backend/Dockerfile`, `alembic` migrations, Celery/Redis worker, and `health/ready` have been updated and unit-tested locally, but have not been smoke-tested against live PostgreSQL, Redis, MinIO/S3, or Render services.
   - **Action required:** Deploy to staging/Render with all required environment variables (`SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `S3_*`, `CORS_ORIGINS`, `SOAP_*`, `BOOTSTRAP_USER_PASSWORD`), run `alembic upgrade head`, verify `GET /health/ready` returns `200`, and verify a Celery worker kill-and-restart recovery test.

> Note: **M7 Change Request (`P0-09`)** has now been implemented and verified (`FIXED + TESTED`); see [M7_IMPLEMENTATION_REPORT.md](file:///d:/Hackethon/indiaOpenai/final_audit/M7_IMPLEMENTATION_REPORT.md) and [M7_TEST_RESULTS.md](file:///d:/Hackethon/indiaOpenai/final_audit/M7_TEST_RESULTS.md).

---

## 2. High-Priority Operational / Evaluation Gaps

3. **Historical Git Credentials (`P0-02`)**
   - **Gap:** Application-level fallbacks and tracked docs have been cleaned, but baseline commits `d2bea72` and `498e9d7` remain in git history.
   - **Action required:** Coordinate with the competition organiser to rotate shared sandbox credentials if needed and rewrite/squash git history prior to any public repository release.

4. **ML Evaluation & Gold-Set Pipeline Metrics (`P1-07`)**
   - **Gap:** `ml/artifacts_v2/evaluation_report.json` reflects a validation-only split (`test_ratio: 0.0`), and no automated claim-level gold-set evaluation (`gold_set_20.json`) has been run end-to-end.
   - **Action required:** Carve an untouched claim-grouped test split for the page classifier and run a repeatable claim pipeline evaluation script against `gold_set_20.json` to record field F1, payable MAE, decision accuracy, and latency.

5. **Backend Linter (`ruff`) & Browser E2E (`P1-08`)**
   - **Gap:** `ruff` is not installed in the local Python environment, and no Playwright browser E2E tests were executed.
   - **Action required:** Run `ruff check app tests` in CI or a dev environment with `.[dev]` installed, and execute browser E2E verification against the running stack.
