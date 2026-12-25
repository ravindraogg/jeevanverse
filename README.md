# JeevanVerse — Starr Health Claims Copilot

A focused enterprise health-claims automation product for the Starr Health Claims Copilot challenge: ingest claim documents, extract evidence with source/bounding-box provenance, apply date-versioned deterministic policy rules (`rules-2026.1` and M7 `rules-2027.1`), surface fraud/quality signals, support claims officers in a role-based workbench, and integrate with the Starr Health Core v1 SOAP service.

## Documentation

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — system diagram, relational data model, trust boundaries, and engineering trade-offs.
- [`docs/spec.md`](./docs/spec.md) — product vision, problem, scope, requirements, and acceptance criteria.
- [`docs/api-reference.md`](./docs/api-reference.md) — REST API contract, RBAC, and evaluator hook.
- [`docs/soap-contract.md`](./docs/soap-contract.md) — Starr Health Core v1 SOAP 1.1 contract.
- [`docs/frontend.md`](./docs/frontend.md) and [`docs/backend.md`](./docs/backend.md) — frontend and backend implementation guides.
- [`docs/CHANGELOG.md`](./docs/CHANGELOG.md) — dated release and M7 change-request log.

## Non-negotiable engineering principles

1. The LLM never independently calculates or decides the final payable amount.
2. Every financial adjustment is reproducible in `Decimal` (`ROUND_HALF_UP` paise) and attributable to a rule or approved human action.
3. Every extracted field retains source document, page number, bounding box (when available), confidence, and extraction method.
4. Policy citations resolve to stored policy chunks and versioned rule sets (`rules-2026.1` / `rules-2027.1`).
5. Missing policy/network evidence or low-confidence/conflicting data routes to human review (`query`), never silent approval.
6. No secrets or credentials are stored in code; PHI is redacted from operational logs.
7. The competition evaluation endpoint (`/api/eval/claims`) preserves the exact contract.

---

## Setup

### 1. Environment Configuration (`.env.example`)

Copy `.env.example` to `.env` and populate required values (never commit `.env`):

```bash
cp .env.example .env
```

Key variables in [`.env.example`](./.env.example):
- `SECRET_KEY`: High-entropy signing key (`>= 32` characters, required for session tokens).
- `BOOTSTRAP_USER_PASSWORD`: Strong password (`>= 12` chars, mixed case) used at startup to seed the 5 RBAC test accounts.
- `DATABASE_URL`: `postgresql+psycopg://...` (or `sqlite:///./starr_claims.db` for local development).
- `REDIS_URL` / `USE_LOCAL_QUEUE`: Redis URL for Celery (`USE_LOCAL_QUEUE=false` in production; `true` allowed only in `development`).
- `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`: Private S3/MinIO storage (local filesystem fallback in development).
- `SOAP_WSDL_URL`, `SOAP_NAMESPACE`, `SOAP_USERNAME`, `SOAP_PASSWORD`: Starr Health Core v1 SOAP credentials (environment/secret-manager only).
- `LLM_PROVIDER`: `local` (default), `gemini`, or `openai`.

### 2. Local Development (Backend + Frontend)

**Backend (FastAPI):**
```bash
cd backend
pip install -e ".[dev,ml]"
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

**Frontend (Next.js):**
```bash
cd frontend
npm ci
npm run build
npm run start -- -p 3000
```

### 3. Docker Compose (Full Stack)

```bash
docker compose up --build
```
Starts `postgres` (pgvector/pg16), `redis`, `minio` + `minio-init`, `migrate` (`alembic upgrade head`), `backend`, `worker` (Celery), and `frontend`.

---

## Test Logins

When `BOOTSTRAP_USER_PASSWORD` is configured, the backend seeds five tenant-scoped (`starr-default`) accounts using PBKDF2-SHA256 password hashes (`POST /api/auth/login`):

| Username | Role | Key Permissions |
|---|---|---|
| `claims.officer` | `officer` | `claims:read`, `claims:create`, `claims:decide`, `fraud:review`, `policies:read` |
| `senior.reviewer` | `senior_reviewer` | Officer permissions + `claims:override`, `audit:read` |
| `ops.manager` | `ops_manager` | `claims:read`, `claims:create`, `metrics:read`, `audit:read`, `policies:read`, `soap:read` |
| `integration.admin` | `integration_admin` | `soap:read`, `soap:retry`, `metrics:read` |
| `compliance.auditor` | `auditor` | `claims:read`, `audit:read`, `policies:read`, `metrics:read`, `soap:read` |

Password for all seeded test accounts: the value you set in `BOOTSTRAP_USER_PASSWORD`.

---

## Required Endpoints

- `GET /health/live` — Liveness probe.
- `GET /health/ready` — Readiness probe (database, storage, queue/Redis).
- `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` — Authenticated session management.
- `POST /api/claims`, `GET /api/claims`, `GET /api/claims/{claim_id}`, `PATCH /api/claims/{claim_id}/network`, `POST /api/claims/{claim_id}/decision` — Claims lifecycle & officer workbench.
- `GET /api/claims/{claim_id}/evidence`, `GET /api/claims/{claim_id}/evidence/{field_id}` — Evidence provenance & bounding-box coordinates.
- `POST /api/eval/claims`, `GET /api/eval/claims/{claim_id}/status` — Competition evaluator contract (`queued | processing | ready | failed`, returning `decision`, `claim_type`, `payable_amount`, `fields`, `fraud_flags`).

---

## Feature Status

| Milestone / Area | Status | Notes |
|---|---|---|
| **M1** Architecture & Rollout Docs | Partial | Architecture, API, and rollout docs complete; live pilot baseline metrics external |
| **M2** Ingestion, OCR & Evidence Provenance | Implemented & Tested | PDF/image validation, page classification, block/bbox provenance, `/evidence` API |
| **M3** Deterministic Adjudication | Implemented & Tested | `Decimal` arithmetic, line-item reconciliation, missing-evidence `query` gate |
| **M4** Fraud & Quality Signals | Implemented & Tested | Tenant-scoped fingerprint index, near-duplicate similarity, preserved review history |
| **M5** Officer Workbench (Next.js) | Implemented & Tested | Evidence viewer, co-pay breakdown, network resolution, override & fraud review UI |
| **M6** SOAP Core Integration | Implemented & Tested (Mocked) | XML escaping, strict fault/body parsing, durable `SoapDelivery` outbox, `GetClaimStatus` reconciliation; live sandbox not called |
| **M7** Date-Versioned Day-Care & Non-Network Co-Pay | Implemented & Tested | `rules-2026.1` vs `rules-2027.1` (`2027-01-01`), `daycare` room-rent exemption, `+15%` non-network co-pay (30% cap), 18 regression tests |
| **Evaluator Endpoint** (`/api/eval/claims`) | Implemented & Tested | Isolated `eval-isolated` tenant, SSRF/DNS-rebinding protection, `network=true/false` downloads, `claim_type` output |
| **Deployment & Migrations** | Implemented (Local Tested) | Alembic `0001`–`0003`, `Dockerfile`, `docker-compose.yml`, `render.yaml`; live cloud deploy not executed locally |

---

## Rule Versions & M7 Evaluation Summary (2026-12-25)

- **`rules-2026.1` (admissions before `2027-01-01`):** Original inpatient room-rent capping, proportionate deductions, cataract sub-limits, waiting periods, clause `5.1` non-payables, and plan/age co-pay.
- **`rules-2027.1` (admissions on or after `2027-01-01`):** Adds `daycare` claim type (exempt from room-rent capping/proportionate deductions) and `+15%` non-network hospital co-pay added to age/plan co-pay with a `30%` total cap. Unknown network status routes to `query` (`MISSING_NETWORK_STATUS`) for officer resolution.

| Scenario (M7 Regression Cases) | Rule Version | Claim Type | Network | Payable / Decision (Measured) |
|---|---|---|---|---|
| 1. Inpatient admitted `2026-12-31`, non-network, INR 20,000 | `rules-2026.1` | `inpatient` | `false` | INR 15,000.00 (`partial`, no 15% non-network co-pay) |
| 2. Day-care cataract (`2027-02-01`, same-day, Suite Room 9,000 + Surgeon 21,000) | `rules-2027.1` | `daycare` | `true` | INR 30,000.00 (`approve`, room-rent cap exempted) |
| 3. Day-care non-payables (`2027-01-20`, Admission kit 1,000 + Procedure 10,000) | `rules-2027.1` | `daycare` | `true` | INR 10,000.00 (`partial`, clause `5.1` applied) |
| 4. Senior non-network (`2027-01-10`, 20% age + 15% non-network, INR 10,000) | `rules-2027.1` | `inpatient` | `false` | INR 7,000.00 (`partial`, capped at `30%`) |
| 5. Smart 61+ non-network (`2027-01-10`, 10% age + 15% non-network, INR 10,000) | `rules-2027.1` | `inpatient` | `false` | INR 7,500.00 (`partial`, `25%` co-pay) |
| 6. Eval day-care non-network (`network=false`, Cataract 20,000) | `rules-2027.1` | `daycare` | `false` | INR 17,000.00 (`partial`, `15%` non-network co-pay) |

---

## AI Usage Log

| Component | Model / Method | Purpose | Guardrails |
|---|---|---|---|
| **Page Classifier (V2)** | `EfficientNet-B0` (`ml/artifacts_v2`) + keyword fallback | Classify document pages (`bill`, `discharge_summary`, `prescription`, `id`, `other`) | Deterministic keyword fallback when V2 artifact absent or confidence `< 0.70` |
| **OCR & Field Extraction** | PyMuPDF text/block extraction (`pdf_text`) + optional `gemini-2.5-flash` / `gpt-4o-mini` / `PaddleOCR` | Extract text, bounding boxes, and structured claim fields | Default `LLM_PROVIDER=local`; bounded PDF pages/pixels; untrusted-input prompt delimiters |
| **Policy Clause Interpretation** | Optional LLM (`gemini` / `openai`) or deterministic policy chunk summary | Plain-language explanation of triggered policy clauses | Pydantic schema validation + substring verification against stored `PolicyChunk` rows |
| **Adjudication & Co-Pay Math** | **100% Deterministic Python (`Decimal`)** | All deductions, sub-limits, waiting periods, M7 day-care & non-network co-pay | **No LLM involvement** in financial math or final decision eligibility |
| **Development Assistance** | AI coding assistant (Antigravity) | Pre-submission security remediation, M7 implementation, test authoring, and audit verification | All code verified by 96 backend `pytest` tests, `next lint`, `tsc --noEmit`, `next build`, and server smoke tests |
