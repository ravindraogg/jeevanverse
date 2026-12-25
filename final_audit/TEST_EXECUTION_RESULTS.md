# Test Execution Results — Read-Only / Isolated Verification

Audit date: 2026-12-24 · Baseline `498e9d7` · Windows PowerShell, working dir `D:\Hackethon\indiaOpenai`.

Safety: Application code and tracked DB were not modified. Backend tests used a temp database (`C:/Users/ravi2/AppData/Local/Temp/opencode/audit_test.db`) and temp storage (`.../audit_storage`) with `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, and external LLM keys blanked (`LLM_PROVIDER`, `GEMINI_API_KEY`, `LLM_API_KEY` set to empty). API probes used a temporary copy of `starr_claims.db` outside the repo. No live SOAP/LLM/Render/deployed calls were made. Temp probe files were removed. `ml/artifacts_v2/dataset_manifest.json` was rewritten by `validate_dataset.py` and restored with `git checkout --`; `frontend/tsconfig.tsbuildinfo` touched by `tsc` was restored; `git status` was clean before creating `final_audit/`.

---

## 1. Commands and outcomes

| # | Command (working dir) | Environment / notes | Exit | Result summary |
|---|---|---|---|---|
| 1 | `python -m pytest -q -p no:cacheprovider` (`backend`) | temp SQLite + temp local storage via env; keys blank; no cache | 0 | **14 passed in 52.12s** |
| 2 | `python -m ruff check app tests` (`backend`) | local environment | 1 | `No module named ruff` — backend lint NOT VERIFIED locally (CI installs `.[dev]`) |
| 3 | AST parse of 34 backend `.py` files | inline Python, no pyc written | 0 | `python_files_parsed 34 syntax_errors 0 []` |
| 4 | `npm run lint` (`frontend`) | local Node environment | 1 | `next lint` deprecated; interactive prompt "How would you like to configure ESLint?" → `LINT_EXIT=1`; no ESLint config/dependency |
| 5 | `npx tsc --noEmit` (`frontend`) | local | 0 | `TSC_EXIT=0` |
| 6 | `npm run build` (`frontend`) | local, writes `.next`/tsbuildinfo (restored/ignored) | 0 | `BUILD_EXIT=0`; Next.js 15.5.31 compiled successfully; 11 routes generated; type/lint-validity step passed |
| 7 | `python ml/validate_dataset.py --dataset-dir ./dataset --labels-csv ./dataset/labels.csv` (repo root) | reads dataset; writes manifest (restored) | 0 | 286 pages / 60 claims; class/source distributions; 0 missing/unlabeled/duplicate hashes; `issues: []` |
| 8 | Read-only SQLite queries on `backend/starr_claims.db` | `sqlite3` read-only SELECTs | 0 | Tables/counts and seeded gold comparison (see §4; no PII reproduced) |
| 9 | Isolated adjudication edge probes | inline Python import `adjudicate_claim` | 0 | rounding/clamp/waiting/missing-data defects reproduced (see §3) |
| 10 | Isolated `StorageService` path traversal probe | temp root outside repo | 0 | file written outside storage root (see §3); probe removed |
| 11 | Isolated SOAP XML/response probe | mocked `_call_with_retry`, no network | 0 | unescaped XML ParseError; empty response accepted as `SUBMITTED` |
| 12 | Temp-DB TestClient API/auth/eval probes | temp DB copy + temp storage; keys blank | 0 | unauth claims/jobs/policies/eval access, role/tenant impersonation, officer override, duplicate stale eval result |
| 13 | Temp-DB eval `network=false` probe | fresh temp DB/storage; keys blank | 0 | POST 200, then terminal `failed, result=null`; worker logged `EmptyFileError` |

Notes: `ml_init`/`pytest` earlier test output was 14 passed; no failures. The local `.env` was present but Settings env overrides were supplied for tests; no `.env` values were printed.

---

## 2. Backend test suite coverage (14 passed)

| Test file | Tests | What is covered | Not covered |
|---|---:|---|---|
| `tests/test_adjudication.py` | 4 | CLM001 SMART approve with non-payables; SENIOR cataract sub-limit + co-pay; FAMILY room-rent cap/proportional deduction; 30-day waiting rejection | Sum-insured clamp, rounding reconciliation, missing policy/date fallback, 24-month waiting, M7, property invariants |
| `tests/test_eval_contract.py` | 2 | SSRF blocks loopback/metadata/file; eval POST returns `status_url`; GET status is in allowed enum | Terminal `ready`, result exactness, duplicate IDs, network=false semantics, size/MIME/rounding |
| `tests/test_fraud.py` | 2 | All four fraud signal types; OCR lookalike name false-positive control | Pipeline wiring (`existing_fingerprints`), near-duplicate similarity, cross-tenant, reprocess lifecycle |
| `tests/test_rbac_and_audit.py` | 1 | Header role selection; auditor can read global audit; officer blocked; auditor blocked from deciding; admin lists deliveries | Real authentication, unauthenticated routes, tenant isolation, permission map, officer override restriction |
| `tests/test_soap_client.py` | 1 | Mocked login + GetPolicy parse | Escaping, empty response, 4xx, live sandbox |
| `tests/test_soap_full_verification.py` | 4 | Mocked headers/auth; session expiry refresh; timeout retry + reconciliation; duplicate RequestId | Cross-request session reuse, blocking/outbox/audit, live sandbox, malformed/empty response |

Total: 14 tests, all mocked/unit-level except TestClient contract/RBAC; no frontend tests, no e2e upload→decision, no OCR/ML tests, no M7 tests.

---

## 3. Isolated probe outputs (reproduced evidence)

### 3.1 Adjudication edge probes

```
ROUNDING payable 161 line_sum 160.80 lines ['80.40', '80.40']
CLAMP payable 1500 line_sum 2500.00 line_payable ['1000.00', '1500.00'] deductions 1000.00
MISSING_START decision approve payable 8000 clauses []
UNKNOWN_PLAN decision query reason Unknown policy plan 'UNKNOWNPLAN'
WAITING_REJECT line_results 0 payable 0.00
```

Interpretation:
- Final payable rounds to whole rupee while line payables keep paise → line sum ≠ aggregate.
- Sum-insured clamp reduces aggregate only; line payables still sum to 2500 while payable is 1500.
- Missing `first_policy_start_date` skips waiting-period check; cataract probe returned `approve` with no clauses.
- Waiting-period rejection returns no line-level results/trace.

### 3.2 Storage path traversal probe

Input key: `claims/c1/raw/abc_/../../../../../escaped_probe.txt` against temp root `.../audit_traversal/storage`.

```
storage_root C:\Users\ravi2\AppData\Local\Temp\opencode\audit_traversal\storage
escaped_file_exists True escaped_path C:\Users\ravi2\AppData\Local\Temp\opencode\audit_traversal\escaped_probe.txt
inside_root_exists False
```

Probe file removed. Demonstrates `StorageService.put_bytes` allows escaping local storage root through untrusted filename components.

### 3.3 SOAP XML/response probe (mocked, no network)

```
UNESCAPED_XML True parse_error not well-formed (invalid token): line 1, column 269
EMPTY_RESPONSE_ACCEPTED True status SUBMITTED reference ''
```

`submit_claim_decision` with remarks containing `&`/`<` produced malformed XML; an empty `<root/>` response was accepted as successful submission with empty reference.

### 3.4 Temp-DB API/auth/eval probes

```
EVAL_SEEDED_STATUS 200 ready
EVAL_SEEDED_RESULT_KEYS ['decision', 'fields', 'fraud_flags', 'payable_amount']
EVAL_SEEDED_FIELDS ['admission_date', 'diagnosis', 'discharge_date', 'patient_name', 'total_billed']  fraud_flags []  payable_type float
EVAL_DUPLICATE 200 {'status_url': 'http://testserver/api/eval/claims/CLM001/status'}
EVAL_DUPLICATE_STATUS 200 ready
UNAUTH_JOB 200 ['claim_id', 'current_stage', 'error_message', 'id', 'retry_count', 'status']
UNAUTH_POLICIES 200 25
NOAUTH_CLAIMS 200 9
TENANT_HEADER_SWITCH 200 0
ROLE_HEADER_IMPERSONATION 200 senior_reviewer ['claims:read', 'claims:create', 'claims:decide', 'claims:override', 'fraud:review', 'audit:read', 'policies:read']
BOGUS_ROLE 401
OFFICER_OVERRIDE_NO_AUTH 200 reject
OVERRIDE_AUDIT_EVENTS ['claim_ingested', 'adjudication_completed', 'officer_decision_override']
```

Values/patient details intentionally omitted.

### 3.5 Eval `network=false` probe (fresh temp DB)

```
POST 200 {'status_url': 'http://testserver/api/eval/claims/AUDIT-EVAL-NONET/status'}
TERMINAL after polls 1 {'status': 'failed', 'result': None}
```

Worker stdout traceback showed `pymupdf.EmptyFileError: Cannot open empty stream.` The existing contract test only checks `status` is one of `queued|processing|ready|failed`, so it passes despite failed evaluation.

### 3.6 Dataset validation output (executed)

```
total_pages 286
total_claims 60
label_mode verified_csv
class_distribution {bill:72, discharge:60, prescription:60, id:60, other:34}
source_distribution {pdf:144, jpg:142}
missing_classes []
unlabeled_page_count 0
missing_files []
duplicate_hashes_across_claims {}
issues []
is_valid_for_production true
```

`is_valid_for_production` is the script's structural check only, not model/generalisation validation.

---

## 4. Read-only tracked DB inspection (no PII reproduced)

Database: `backend/starr_claims.db` (tracked in git; not modified).

Tables: `adjudication_line_results`, `adjudication_runs`, `audit_events`, `claims`, `document_pages`, `documents`, `extracted_fields`, `fraud_signals`, `line_items`, `officer_actions`, `policy_chunks`, `processing_jobs`, `soap_deliveries`.

Row counts observed:
`claims 9`, `documents 37`, `extracted_fields 45`, `line_items 8`, `fraud_signals 3`, `adjudication_runs 8`, `audit_events 17`, `officer_actions 1`, `soap_deliveries 1`.

Findings from read-only queries:
- Five claims (`CLM001`, `CLM003`, `CLM008`, `CLM009`, `CLM012`) have proposed decisions and payable amounts exactly equal to `dataset/gold_set_20.json` (copied by seed script), with seeded audit/line-item/page/fraud records.
- `EVAL-TEST-001` exists with status `failed` / `processing_jobs` error `Cannot open empty stream.` from prior local test execution.
- `processing_jobs` idempotency keys include `ingest:...` and random UUID/hex values; no retry evidence.
- `policy_chunks`: FAMILY 9, SENIOR 8, SMART 8 (25) in tracked DB; this data is absent from Docker image.
- Audit events include seeded/ingestion (`claim_ingested`, `adjudication_completed`) plus `claim_created`, `claim_processed`, `officer_decision_override`; no initial SOAP submit audit event.
- Extracted fields in DB have `document_id`/`page_number` for some seeded claims but no `bbox`; some fields have null document/page (pipeline-created); seeded OCR text is generated from gold values.

Frontend build output (executed):
- Next.js 15.5.31 compiled successfully; 11 pages: static `/`, `/audit`, `/claims`, `/claims/new`, `/dashboard`, `/login`, `/policies`, `/settings/integrations`; dynamic `/claims/[claimId]`; not-found; ~103 kB shared JS.
- No frontend test runner exists (`package.json` only dev/build/start/lint).

---

## 5. Not executed / blocked (explicit)

| Item | Reason | Status |
|---|---|---|
| Live SOAP sandbox Login/GetPolicy/Submit/GetClaimStatus | Read-only audit rule; avoid external side effects and credential exposure | BLOCKED / UNVERIFIED |
| Live Gemini/OpenAI OCR or clause LLM calls | Avoid sending PHI/external calls; cost/side effects | NOT EXECUTED |
| Real evaluation endpoint `network=true` remote downloads | External network/side effects avoided | NOT EXECUTED |
| Deployed Render/live health/e2e | No deployed URL/evidence in repo | BLOCKED |
| Browser UI interaction / accessibility / e2e | No Playwright/browser run performed; no frontend tests exist | NOT EXECUTED |
| Docker build / `docker compose up` | Not run; static inspection found missing psycopg/policy/ML assets | NOT EXECUTED (fail by inspection) |
| ML training/inference | Heavy deps; checkpoint untracked; no tests; not needed for destructive verification | NOT EXECUTED |
| M7 tests/implementation | Official change request absent | BLOCKED / MISSING |
| `ruff check app tests` | Module not installed locally | NOT VERIFIED locally (CI config exists) |

---

## 6. Workspace cleanliness

- Before writing `final_audit/`: `git status --short` returned empty (clean at `498e9d7`).
- Temporary repo modifications caused by tooling during audit were immediately restored: `ml/artifacts_v2/dataset_manifest.json` (validate_dataset) and `frontend/tsconfig.tsbuildinfo` (tsc).
- All temp DBs/storage/probe files were created under `C:/Users/ravi2/AppData/Local/Temp/opencode/`; only the traversal probe file was explicitly deleted after verification. No application code was edited.
