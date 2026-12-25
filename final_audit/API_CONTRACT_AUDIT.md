# API Contract & Evaluation Endpoint Audit

Audit date: 2026-12-24 · Baseline `498e9d7` · Read-only inspection + isolated temp-DB TestClient probes. No live network/SOAP calls.

**Verdict:** The required competition endpoint is **contract-shaped but NOT READY**. The POST/status schemas match the required wire format and were verified with TestClient, but duplicate-ID reuse, `network=false` empty-file failure, weak remote-file validation, global claim lookup/seed collisions, and an in-memory queue make hidden-claim evaluation unreliable.

---

## 1. Route inventory and auth/validation status

| Method & path | Implemented in | Auth in code | Input validation / notes | Status |
|---|---|---|---|---|
| `GET /health/live` | `api/health.py:10-12` | None (public) | Constant ok | PARTIAL — does not check DB/queue/storage |
| `GET /health/ready` | `api/health.py:15-18` | None | `SELECT 1` only | PARTIAL — no storage/queue readiness |
| `GET /api/auth/me` | `api/auth.py:24-32` | Demo header/default officer | Returns permissions from static map | PARTIAL — identity spoofable (P0-01) |
| `POST /api/claims` | `api/claims.py:67-168` | Role dependency (demo header) | Multipart policy/claim fields; extension allowlist + 20 MB; no MIME/magic | IMPLEMENTED, NOT TESTED end-to-end; security gaps |
| `GET /api/claims` | `api/claims.py:171-192` | `get_current_actor` | status/search/page/page_size bounds | PARTIAL — verified in temp DB; filter set limited |
| `GET /api/claims/{id}` | `api/claims.py:195-204` | `get_current_actor` | Tenant scoped | PARTIAL — auth spoofable |
| `GET /api/claims/{id}/documents` | `api/claims.py:207-235` | `get_current_actor` | Returns pages metadata/OCR text | PARTIAL — auth spoofable; OCR synthetic in seed |
| `GET /api/documents/{doc_id}/pages/{page}` | `api/claims.py:238-259` | `get_current_actor` | Tenant join; returns PNG | PARTIAL — UI loads unauthenticated via default actor |
| `GET /api/claims/{id}/fields` | `api/claims.py:262-284` | `get_current_actor` | Returns doc/page/bbox fields (usually null) | PARTIAL — evidence missing (P0-08) |
| `GET /api/claims/{id}/evidence/{field_id}` | Spec route | **Absent** | — | MISSING (M5.3) |
| `GET /api/claims/{id}/fraud` | `api/claims.py:287-309` | `get_current_actor` | Returns evidence_json/status/reason | PARTIAL — auth spoofable |
| `POST /api/claims/{id}/fraud/{signal_id}/review` | `api/metrics.py:86-119` | Officer/Senior (demo) | Status enum + reason length | PARTIAL — no UI; does not re-route claim |
| `GET /api/claims/{id}/adjudication` | `api/claims.py:312-360` | `get_current_actor` | Returns run + line results + reasoning JSON | PARTIAL — static versions/trace gaps |
| `POST /api/claims/{id}/decision` | `api/claims.py:363-445` | Officer/Senior (demo) | Decision enum, optional Decimal, reason 3–2000, push_to_soap | PARTIAL — officer override allowed; sync SOAP; no real auth |
| `GET /api/claims/{id}/audit` | `api/claims.py:448-471` | `get_current_actor` | Tenant scoped events | PARTIAL — auth spoofable; incomplete events |
| `POST /api/claims/{id}/process` | `api/claims.py:474-492` | Officer/Senior (demo) | Enqueues random-key job | PARTIAL — not idempotent, local queue |
| `GET /api/jobs/{job_id}` | `api/claims.py:495-507` | **None** | Returns claim_id/status/stage/error/retry_count | P0/P2 — unauthenticated error leakage |
| `GET /api/policies` | `api/policies.py:11-28` | **None** | Loads/returns all policy chunks | P2 — unauthenticated corpus |
| `GET /api/metrics/model` | `api/metrics.py:21-23` | **None** | Loads classifier status/eval | P2 — unauthenticated disclosure |
| `GET /api/metrics/operations` | `api/metrics.py:26-55` | `get_current_actor` | Counts by status/decision/fraud for tenant | PARTIAL — no latency/turnaround/workload |
| `GET /api/audit` | `api/metrics.py:58-83` | Auditor/Ops/Senior (demo) | Event type filter/limit | PARTIAL — role spoofing; incomplete payloads |
| `GET /api/integrations/soap/health` | `api/metrics.py:122-139` | **None** | Performs live `_ensure_session(force_refresh=True)`; returns endpoint/error | P2/P1 — unauth live SOAP call + info leak |
| `GET /api/integrations/soap/deliveries` | `api/metrics.py:142-169` | Integration admin/Ops/Auditor (demo) | Tenant scoped last 50 | PARTIAL — no live verification |
| `POST /api/integrations/soap/deliveries/{id}/retry` | `api/metrics.py:172-220` | Integration admin (demo) | Reuses delivery.request_id; audits retry | PARTIAL — role spoofing; sync call |
| `POST /api/eval/claims` | `api/eval.py:35-101` | None (feature flag) | Pydantic request; global claim lookup; file downloads | PARTIAL — see eval section |
| `GET /api/eval/claims/{claim_id}/status` | `api/eval.py:104-151` | None (feature flag) | Global claim lookup; latest job/run/flags | PARTIAL — see eval section |

Spec API routes missing or renamed: `GET /api/claims/{claim_id}/evidence/{field_id}` is absent; `/api/evaluations/run` (mentioned in `docs/backend.md:213`) is absent; standard error envelope with code/correlation ID not implemented (FastAPI default `{"detail": ...}`); no versioned `/api/v1`.

---

## 2. Required competition evaluation hook

### 2.1 Required contract (SPEC §13, `docs/backend.md:185-198`)

- `POST /api/eval/claims` body: `{"claim_id": "...", "policy_number": "...", "files": ["<url>", ...], "network": true}`
- Response: `{"status_url": "..."}`
- Status URL: `{"status":"queued|processing|ready|failed","result":{"decision":"approve|partial|reject|query","payable_amount":<numeric>,"fields":{"patient_name":...,"admission_date":...,"discharge_date":...,"diagnosis":...,"total_billed":...},"fraud_flags":["duplicate_bill|impossible_dates|total_mismatch|name_age_mismatch"]}}`
- Secure remote download only when `network=true`; feature flag; no stack traces; independent reliable hidden claims.

### 2.2 Implemented schema and observed contract evidence

`EvalClaimRequest` (`backend/app/schemas/claims.py:117-121`): `claim_id: str`, `policy_number: str`, `files: list[str]` (`min_length=1`), `network: bool = True`. No length/pattern/URL format constraints on `claim_id`, `policy_number`, or individual file entries; no max file count.

`EvalClaimResponse`: `status_url: str`. `EvalStatusResponse`: `status` literal four values, `result: EvalResultPayload | None`. `EvalResultPayload`: `decision` literal four values, `payable_amount: float`, `fields` five optional fields, `fraud_flags: list[str]`.

Temp-DB TestClient observations:
- `POST /api/eval/claims` with `claim_id=AUDIT-EVAL-NONET`, `network=false` → `200 {"status_url": "http://testserver/api/eval/claims/AUDIT-EVAL-NONET/status"}`.
- Polling status → terminal `{"status":"failed","result":null}` (first poll; worker logged `EmptyFileError`).
- `GET /api/eval/claims/CLM001/status` on temp copy of tracked DB → `200 ready`; result keys `['decision','fields','fraud_flags','payable_amount']`; field keys `['admission_date','diagnosis','discharge_date','patient_name','total_billed']`; `payable_amount` JSON number (float); `fraud_flags` list. (Values not reproduced.)
- Existing `test_eval_endpoint_contract_no_network` passes: it asserts POST 200 + `status_url` and status in `("queued","processing","ready","failed")`; it does **not** require a decision/result.
- SSRF test `test_ssrf_blocks_loopback_and_metadata` passes for loopback, link-local metadata, and file scheme.

### 2.3 Evaluation findings

#### P0-03 — Stale duplicate reuse and broken `network=false`
- **Severity:** P0 · **Affected:** EVAL.1–EVAL.2, EVAL.4–EVAL.6
- **Files/routes:** `backend/app/api/eval.py:45-48` (`existing = db.query(Claim).filter(Claim.claim_number == body.claim_id).first()`), `58-99`; `backend/tests/test_eval_contract.py:20-38`
- **Observed:** Existing claim returns same `status_url` without checking policy/files/job; second request for `CLM001` with a different policy returned old ready status. `network=false` writes `b""` with `application/octet-stream`; worker fails on empty file. Global lookup also allows eval status to read non-eval/seeded claims (including by unauth caller).
- **Why it matters:** Evaluator may submit hidden claims with IDs that collide with seeded claims or retry after timeout; stale/wrong answers and failed runs directly reduce score. Seeded claims make evaluator output non-independent.
- **Reproduction:** Temp TestClient probes above; existing contract test passes despite failed processing.
- **Correction:** Separate eval tenant namespace/key derivation; reject duplicate claim IDs or support verified idempotency with reprocessing of failed jobs; validate file payloads before enqueue; define/test `network=false` fixture semantics; prevent eval API from exposing non-eval/seeded claims; add tests asserting terminal ready result shape and error paths.

#### P0-04 — Queue reliability
- **Severity:** P0 · **Affected:** EVAL.4, M2.2, M2.7
- **Files:** `backend/app/workers/celery_app.py:11-30`; `backend/app/api/eval.py:90-101`
- **Observed:** Default `USE_LOCAL_QUEUE=true`; Render uses true; `loop.create_task` in API process; no retry/DLQ/requeue; job idempotency key `eval:{claim_id}` is unique in DB so reusing a failed claim cannot create another job cleanly. Processing failures mark job failed; no automatic recovery.
- **Why it matters:** Hidden claims can be lost on restart/redeploy or left failed; evaluation SLA unreliable.
- **Correction:** Durable Celery/Redis worker, retries/backoff/DLQ, startup recovery, idempotency handling tied to explicit attempt/version, observability of queue depth.

#### P1-01 — Remote download validation
- **Severity:** P1 · **Affected:** EVAL.3, SEC.5/6
- **Files:** `url_safety.py:12-54`; `eval.py:58-88`
- **Observed:** `resp.content` full read before size check; content-type not allowlisted; extension not validated; one redirect only; DNS precheck not pinned (rebinding); no archive/PDF page limits; synchronous download in request. Basic SSRF test passes.
- **Correction:** Streaming cap, MIME/magic/extension allowlist, bounded redirect revalidation/pinned IP/egress proxy, archive/PDF limits, async download, comprehensive SSRF/respx tests.

#### EVAL.5 — Feature flag/access
- **Severity:** P1 · **Affected:** EVAL.5, SEC.1
- **Files:** `backend/app/core/config.py:41-44`; `eval.py:30-32`; `render.yaml:16-17`
- **Observed:** Flag exists but defaults `true` and Render sets `true`; no evaluator credential/secret required; status can read any global claim number; unhandled exceptions could surface as 500 (worker traceback logged, not returned to client).
- **Correction:** Default false; enable only in eval deployment with isolated database/tenant and optional bearer token; never share seeded/real claims with eval namespace; consistent error envelope without internals.

---

## 3. API design / backend contract gaps

### P1-10 — Database/schema coupling to API contract
- **Files:** `backend/app/models/claims.py`, `backend/app/db/session.py`, `backend/app/main.py:18-26`
- **Observed:** Global unique `Claim.claim_number` underpins eval collision; no tenants/users tables or FK enforcement; dates are strings; no migrations; default `claim_type="inpatient"` etc.; numeric columns use `Numeric(12,2)` (good).
- **Impact:** API IDs/tenancy not robust; schema changes unmanaged.
- **Correction:** Migration-managed schema, tenant-aware unique constraints (e.g., `(tenant_id, claim_number)`), date types, FKs/constraints, remove tracked demo DB.

### P2-01 — API hardening/error contract
- **Files:** `backend/app/main.py:22-57`; `api/*`
- **Observed:** No rate limiting; CORS `allow_credentials=True` with `allow_methods=["*"], allow_headers=["*"]`; no standard error envelope/code/correlation ID body; `/api/jobs/{id}`, `/api/policies`, `/api/metrics/model`, `/api/integrations/soap/health` unauthenticated; SOAP health returns raw exception string/endpoint; upload/eval persist storage objects before DB commit (orphans possible); S3 errors swallowed with local fallback.
- **Correction:** Auth on diagnostics, rate limits, narrow CORS, standard error schema with correlation ID, fail-closed storage, atomic compensation.

### P1-11 — Workbench API/UI contract gaps
- **Observed:** No `/evidence/{field_id}` route; adjudication API returns citation summaries/rule IDs/trace but UI omits them; fraud review API exists but no UI; list filters limited; metrics provide counts only; API returns fields without real provenance. See `FINAL_AUDIT_REPORT.md` P1-11 and `frontend/src/app/claims/[claimId]/page.tsx:595-740`.
- **Correction:** Implement evidence endpoint + UI highlighting, full trace/citation display, fraud review UI, complete filters/metrics, role-gated actions, authenticated image access.

---

## 4. Contract verification checklist (what passes vs fails)

| Check | Result | Evidence |
|---|---|---|
| POST body accepts exact required fields | PASS | `EvalClaimRequest`; TestClient probe |
| POST response has `status_url` | PASS | TestClient probe |
| Status values restricted to four enum strings | PASS | `EvalStatusResponse`; TestClient |
| Ready result has exact keys and numeric amount | PASS | Temp DB ready probe from seeded claim |
| Status result absent/null until ready | PASS (consistent) | `eval.py:120-124`; docs |
| `network=false` produces a successful smoke result | FAIL | Empty files → terminal failed |
| Duplicate claim ID idempotent/reject-safe | FAIL | Stale `ready` returned for different policy |
| Hidden claim isolated from seeded claims | FAIL | Global lookup returns seeded `CLM001` result |
| Remote download SSRF/size/MIME/archive safety | PARTIAL/FAIL | Basic blocks pass; stream/content/redirect/DNS gaps |
| Evaluation independent of durable queue | FAIL | In-process queue default/Render |
| No stack trace/internal error in evaluator response | PASS (observed) | failed result null; FastAPI default 500 not tested |
| Feature flag off by default | FAIL | Default `true`, Render `true` |
| Auth/protected evaluator endpoint | FAIL | No auth/secret scoping |

**Conclusion:** Wire compatibility is present, but the evaluator should not be relied upon for hidden-claim scoring until P0-03/P0-04/P1-01 and seeded-claim isolation are fixed and tested with live URL smoke tests.
