# Final Pre-Submission Engineering Audit — JeevanVerse / Starr Health Claims Copilot

**Audit date:** 2026-12-24  
**Baseline commit:** `498e9d7` (`chore: track SQLite database for Render deployment`)  
**Audit mode:** read-only inspection plus isolated, non-destructive tests. Application code was not modified. All test databases/storage used temporary paths outside the repository.  
**Reports created under:** `final_audit/` (new audit outputs only).

---

## 1. Readiness verdict

# NOT READY FOR SUBMISSION

The repository has a coherent FastAPI/Next.js monolith, deterministic adjudication for several rules, a working SOAP-style adapter under mocks, a contract-shaped evaluation endpoint, and a clean production frontend build. However, several mandatory and competition-critical requirements are incomplete or unsafe:

- **Authentication/RBAC/tenant isolation is a demo header mechanism**, not authentication; the login page accepts any credentials and any caller can impersonate roles/tenants or use the default officer.
- **Committed SOAP sandbox credentials and hardcoded default credentials/secret key** remain in tracked files.
- **The evaluation endpoint is not reliable for hidden claims**: duplicate `claim_id` returns stale results; `network=false` creates empty files that fail processing; download validation and queue durability are insufficient.
- **Adjudication can silently bypass waiting periods** when policy data is missing/SOAP fails, and line totals do not reconcile with final payable under rounding or sum-insured clamping.
- **Evidence traceability is missing**: pipeline-extracted fields have no document/page/bbox linkage, no evidence endpoint exists, and the workbench has no click-to-source/highlighting.
- **Deployment packaging is incomplete**: the backend image omits policy data/ML artifacts, backend dependencies omit torch/torchvision and psycopg, Render has only an API service on ephemeral SQLite/local queue, and no live deployment or SOAP sandbox verification exists.
- **M7 is BLOCKED** (official change request not present; no implementation/tests/changelog) and must not be invented.
- **Evaluation evidence is absent/unsound**: no claim-level gold evaluation; the page classifier report is validation-only (61 pages, `test_ratio=0.0`, reused for selection) and cannot support generalisation claims.

The verdict would move to "ready with documented limitations" only after the P0 items are fixed/re-verified and M7 is either officially implemented or explicitly waived by the competition rules.

---

## 2. Requirement status counts

Inventory: **85** traceability rows in `REQUIREMENTS_TRACEABILITY.md`.

| Status | Count |
|---|---:|
| VERIFIED | 10 |
| PARTIALLY VERIFIED | 44 |
| IMPLEMENTED, NOT TESTED | 5 |
| MISSING | 24 |
| BLOCKED | 2 |
| **Total** | **85** |

Mandatory M1–M7 roll-up (43 rows): VERIFIED 7, PARTIALLY VERIFIED 24, IMPLEMENTED/NOT TESTED 5, MISSING 6, BLOCKED 1. The remaining 42 rows cover G1/G2, the evaluation hook, security, deployment and QA; exact row-level counts are in `REQUIREMENTS_TRACEABILITY.md`.

| Area | Main conclusion |
|---|---|
| M1 Discovery/architecture/rollout | PARTIALLY VERIFIED — solid documents, no measured baseline/pilot evidence, residency not enforced |
| M2 Ingestion | PARTIALLY VERIFIED / NOT TESTED — routes/code exist; evidence links, retries, idempotency missing; OCR not tested |
| M3 Adjudication | PARTIALLY VERIFIED — core rules verified by tests; missing-data fallback, line reconciliation, trace/version gaps |
| M4 Fraud | PARTIALLY VERIFIED — four signal types tested in isolation; fingerprint not wired, no similarity, cross-tenant lookup |
| M5 Workbench | PARTIALLY VERIFIED — UI builds; source/bbox navigation, fraud review UI, turnaround metrics missing |
| M6 SOAP | PARTIALLY VERIFIED — mocked session/retry/idempotency tests pass; XML injection, weak response validation, no live test |
| M7 Change request | BLOCKED/MISSING — official details unavailable; placeholder override dict empty; no tests/changelog |
| G1 Evaluation | MISSING — no claim-level field/amount/decision/cost/latency evaluation |
| G2 Audit | PARTIALLY VERIFIED — events exist but are incomplete, spoofable, not append-only, lack version/evidence refs |
| Eval hook | PARTIALLY VERIFIED — shape verified; readiness failed (duplicate/stale, network=false, download/queue gaps) |
| Security/privacy | MISSING/PARTIAL — no real auth, committed credentials, path traversal, external LLM without approval |
| Deployment | MISSING/BLOCKED — packaging omissions, ephemeral infra, no live URL/verification |
| Testing/build | PARTIALLY VERIFIED — backend 14 tests pass, TS/build pass; frontend lint fails, coverage/e2e mostly missing |

---

## 3. P0 findings (release blockers)

Every finding below includes ID, severity, affected requirements, location/route/function, line range, observed behaviour, why it matters, reproduction evidence, and recommended correction.

### P0-01 — Demo header authentication, role/tenant impersonation, unauthenticated data routes
- **Severity:** P0
- **Affected requirements:** M5.1, M5.5, M5.6, G2, SEC.1–SEC.3, SPEC §6/§17/§14
- **Location:** `backend/app/core/security.py:32-65` (`get_current_actor`, `require_roles`); `backend/app/api/claims.py:171-204,363-445,495-507`; `backend/app/api/eval.py:104-152`; `backend/app/api/policies.py:11-28`; `backend/app/api/metrics.py:21-23,122-139`; `frontend/src/app/login/page.tsx:152-195`; `frontend/src/lib/auth/role-context.tsx:64-107`; `frontend/src/lib/api/client.ts:151-158`
- **Observed behaviour:** `get_current_actor` trusts `X-Demo-Role` and `X-Tenant-ID`, defaults to a demo officer when no header is sent, and lets any caller choose `senior_reviewer`/`integration_admin`/`auditor` or any tenant ID. The login form does not validate credentials; it calls `signInAs(selectedRole)` and stores the role in `sessionStorage`. The frontend sends `X-Demo-Role` on every API call. There is no token, password verification, session store, or user table.
- **Why it matters:** Any anonymous caller can read claims, see audit logs, impersonate a senior reviewer/administrator, switch tenants, override a decision, or trigger SOAP retries. UI hiding is not backend authorisation, and the acceptance criteria require backend permission checks and least privilege.
- **Reproduction evidence:** Temp-DB TestClient with no auth header: `GET /api/claims` → 200 (9 claims); `GET /api/auth/me` with `X-Demo-Role: senior_reviewer` → 200 with `claims:override`; `GET /api/claims` with `X-Tenant-ID: other-tenant` → 200 with 0 claims (tenant switch accepted); `POST /api/claims/{CLM001-id}/decision` with no header → 200 `final_decision=reject` and audit event `officer_decision_override`. `GET /api/jobs/{id}` → 200 without credentials.
- **Recommended correction:** Introduce real authentication (OIDC/SSO or signed session/JWT verification), derive actor/tenant from verified identity server-side, silently ignore/remove demo headers in non-explicit-demo builds, enforce permissions (including `claims:override`) inside route/service dependencies, require auth on jobs/metrics/policies/health-as-appropriate, and isolate the eval endpoint behind a secret/separate tenant.

### P0-02 — Committed SOAP sandbox credentials and default secrets
- **Severity:** P0
- **Affected requirements:** SEC.4, M6, SPEC §14, DEP secrets
- **Location:** `docs/soap-contract.md:12-15`; `backend/app/core/config.py:46-54`; `backend/tests/test_soap_client.py:14-18`; `backend/tests/test_soap_full_verification.py` (multiple constructors)
- **Observed behaviour:** Tracked documentation includes SOAP sandbox credentials (values intentionally not reproduced here). `config.py` hardcodes fallback SOAP username/password and a development `secret_key` default. Unit tests hardcode sandbox-style credentials. `.env` exists only locally (untracked), but the shared sandbox credential is already in git history.
- **Why it matters:** Exposed shared sandbox credentials permit unauthorised SOAP calls; default secret material can leak into production if env vars are missing. The acceptance criteria require secrets management and no real credentials in the repository.
- **Reproduction evidence:** Read-only inspection of tracked files (`git ls-files` confirms `docs/soap-contract.md` tracked); config defaults visible at lines 49–50 and 54. No live SOAP call was made.
- **Recommended correction:** Rotate sandbox credentials with the organiser, remove credentials from docs/tests/defaults, load all secrets from env/secret manager and fail closed when absent, purge history if credentials are real/shared beyond the sandbox, and add secret scanning CI.

### P0-03 — Evaluation endpoint reuses stale duplicate claims and `network=false` never reaches a result
- **Severity:** P0
- **Affected requirements:** EVAL.1–EVAL.2, EVAL.4–EVAL.6, M2.2, SPEC §13
- **Location:** `backend/app/api/eval.py:45-101` (`eval_submit_claim`), `backend/app/api/eval.py:120-151` (`eval_claim_status`); `backend/tests/test_eval_contract.py:20-38`
- **Observed behaviour:** If a `Claim` with the same `claim_number` already exists, `POST /api/eval/claims` returns that claim's `status_url` immediately without checking `policy_number`, files, tenant, or job state. A second submission for `CLM001` with a different policy returned the pre-existing seeded `CLM001` status (`ready`) and its old result. When `network=false`, zero-byte files are stored as `application/octet-stream`; processing consistently fails with `EmptyFileError` and status `failed` with `result: null`. The existing contract test only asserts status is one of the four enum values, so it passes even when processing failed.
- **Why it matters:** The competition evaluator may reuse claim IDs across submissions or re-submit on timeouts; stale results or collisions with seeded claims silently return wrong answers. A smoke test using `network=false` cannot produce a decision, and the contract test masks failure.
- **Reproduction evidence:** Temp DB copy via TestClient:
  - `POST /api/eval/claims` with `claim_id=CLM001`, `policy_number=DIFFERENT-POLICY`, `network=false` → 200 `status_url`; subsequent status → `ready` with the old claim result.
  - Fresh temp DB, `POST` `AUDIT-EVAL-NONET`, `files=["https://example.com/bill.pdf"]`, `network=false` → status on first poll `failed, result=null`; worker log shows `pymupdf.EmptyFileError: Cannot open empty stream.`
  - `pytest -q` still reports `test_eval_endpoint_contract_no_network` passing.
- **Recommended correction:** Scope eval claims to an isolated eval tenant/key or reject duplicate IDs with clear conflict semantics; if idempotent re-submission is required, verify policy/file identity and reset/reprocess failed jobs. Validate files before queuing. Define explicit `network=false` semantics (reject unsupported? accept metadata? fixture-mode only?) and make tests assert terminal state and exact result fields. Prevent evaluator IDs from colliding with seeded claims.

### P0-04 — Non-durable local queue, no retries/DLQ, no stable job idempotency
- **Severity:** P0
- **Affected requirements:** M2.2, M2.7, EVAL.4, DEP.3, DEP.6, SPEC §15
- **Location:** `backend/app/workers/celery_app.py:11-30`; `backend/app/workers/processor.py:43-323`; `backend/app/api/claims.py:148-153,474-492`; `backend/app/api/eval.py:90-101`; `render.yaml:12-15`
- **Observed behaviour:** `USE_LOCAL_QUEUE` defaults to `true`, and Render sets it `true`. `enqueue_claim_processing` uses `loop.create_task` inside the API process. Jobs are lost on restart/redeploy, have no retry counter increment or retry policy, no dead-letter queue, and no startup requeue. Reprocess and upload use random idempotency keys; a processing exception marks the job and claim `failed` with no automatic recovery. `retry_count` exists but is never used. API ingestion/processing is not crash-safe.
- **Why it matters:** Hidden evaluation claims and real uploads can disappear on any restart or worker failure; there is no operational recovery or idempotency, violating reliability/at-least-once requirements and making evaluation results non-deterministic.
- **Reproduction evidence:** Code inspection of `celery_app.py:21-30`, `processor.py:311-321`, `claims.py:150,485`; observed Render config `USE_LOCAL_QUEUE: "true"` and SQLite ephemeral disk. TestClient processing failure left `ProcessingJob.status=failed`, error stored, no retry.
- **Recommended correction:** Use durable Celery/Redis (or managed queue) with a separate worker service in all deployed environments; deterministic idempotency keys per claim/attempt; retry transient failures with capped backoff; DLQ + manual replay endpoint with audit; startup recovery for queued/processing jobs; fail closed if queue unavailable; integration test across process restart.

### P0-05 — Adjudication silently skips waiting periods/policy evidence on missing data or SOAP failure
- **Severity:** P0
- **Affected requirements:** M3.4, M3.7–M3.9, SPEC §11 ("Missing policy evidence must result in review/query, not a guessed deduction")
- **Location:** `backend/app/services/adjudication/engine.py:192-221,224-229,347-367`; `backend/app/workers/processor.py:126-137,221-242`
- **Observed behaviour:** Waiting-period checks run only if both `first_policy_start_date` and `admission_date` are present. If SOAP `GetPolicy` fails or returns no start date, the pipeline logs a warning, proceeds with `policy_info=None`, defaults plan to `SMART`, sum insured to `500000`, and `first_start=None`; waiting periods and specific-diagnosis checks are skipped. A probe with cataract and `first_policy_start_date=None` returned `approve`, payable 8000, no clauses. Unknown plan returns `query`, but missing dates/diagnosis/line items are not consistently routed to query; there is no explicit missing-information path.
- **Why it matters:** A transient SOAP outage can convert a non-covered early claim into an approval. Guessed policy/coverage defaults are financially and legally unsafe and directly contradict the spec's missing-evidence rule.
- **Reproduction evidence:** Adjudication probe: `first_policy_start_date=None`, diagnosis `Cataract`, admission 2026-11-10 → `MISSING_START decision approve payable 8000 clauses []`. Code path `processor.py:126-137` catches all SOAP exceptions and continues; `221-225` substitutes defaults.
- **Recommended correction:** Require policy evidence (plan, sum insured, first start date) before adjudication; if SOAP unavailable or fields absent, return `query`/`needs_review` with explicit missing-evidence reasons. Never default plan/sum insured silently. Add explicit missing/contradictory-field checks (admission/discharge/diagnosis/bill/age) and tests for SOAP failure/missing policy fields.

### P0-06 — Path traversal in local storage keys allows writes outside storage root
- **Severity:** P0
- **Affected requirements:** SEC.5, M2.1, M2.2
- **Location:** `backend/app/services/storage.py:28-44` (`put_bytes`), `46-57` (`get_bytes`); `backend/app/api/claims.py:125-146`; `backend/app/api/eval.py:75-78`
- **Observed behaviour:** Upload keys are built as `claims/{claim.id}/raw/{uuid}_{original_filename}`; eval keys similarly include the URL-derived filename. Only a leading `/` is stripped. A filename beginning with `/` and containing enough `../` segments escapes `local_storage_dir` when the local fallback is used. A probe wrote a file outside the configured temp storage root (`escaped_file_exists True`, `inside_root_exists False`).
- **Why it matters:** Arbitrary file write under the API process account can overwrite application/config files or create files elsewhere, and with demo auth any caller can reach upload. S3 fallback makes this path active in many deployments.
- **Reproduction evidence:** Isolated temp storage probe: key `claims/c1/raw/abc_/../../../../../escaped_probe.txt` created `temp/escaped_probe.txt` outside `temp/storage`. Probe file removed; repository untouched.
- **Recommended correction:** Never embed untrusted filenames in storage paths; use server-generated UUID keys and store original filename only as metadata. Normalize/resolve paths and assert containment within root (`Path.resolve().is_relative_to(root.resolve())`), reject path separators/control chars, and add traversal tests.

### P0-07 — Deployment packaging omits policies, ML artifacts/dependencies, seeded DB; ephemeral infrastructure and missing frontend deploy
- **Severity:** P0
- **Affected requirements:** DEP.1, DEP.3–DEP.6, M2.4, M3.3, EVAL.4, SPEC §17 ("works on the deployed application")
- **Location:** `backend/Dockerfile:1-12`; `backend/pyproject.toml:6-22`; `backend/app/services/policies/loader.py:19-24,43-50`; `backend/app/services/classification/v2_classifier.py:18-23`; `render.yaml:1-33`; `docker-compose.yml:28-87`; `.gitignore:21`
- **Observed behaviour:** Backend image copies only `app` and `scripts`; `dataset/policies` is absent so `ensure_policies_loaded` finds no PDFs and policy chunks are 0; `ml/artifacts_v2` and `*.pt` are absent/ignored, and backend dependencies omit `torch`/`torchvision`, so V2 cannot load and falls back to keyword classification; tracked `starr_claims.db` is not copied. Render defines only the API service with SQLite on free ephemeral disk and local queue; frontend service/deploy is absent. Compose uses `postgresql+psycopg://` but `psycopg` is not declared in `pyproject.toml`; MinIO bucket is never created and backend/worker do not depend on MinIO; no migrations step.
- **Why it matters:** The deployed app cannot load policy rules/citations or the ML classifier, loses data on restart, has no frontend route/URL in the deployment blueprint, and the PostgreSQL path will fail at import/connect time. Acceptance requires working deployed application, not local-only code.
- **Reproduction evidence:** Dockerfile/package inspection; `pytest` in local repo passes only because local `dataset/` and local untracked checkpoint exist. `render.yaml` has one `web` service. No deployed URL exists in repo.
- **Recommended correction:** Include policy PDFs (or load from object store/DB) and ship/load model artifacts with required inference dependencies; add PostgreSQL driver and Alembic migration; provision managed PostgreSQL/Redis/S3 (with bucket init), durable worker, persisted storage, frontend service + API URL/CORS; remove tracked demo DB from image unless intentional seed; add Docker Compose/CI smoke tests and a real deployed URL check.

### P0-08 — Extracted-field evidence traceability and source highlighting are missing
- **Severity:** P0
- **Affected requirements:** M2.6, M5.3, M5.4, M3.8, README non-negotiable #3, SPEC §9/§10/§13
- **Location:** `backend/app/workers/processor.py:109-119,164-179`; `backend/app/models/claims.py:106-137`; `backend/app/api/claims.py:262-284`; `frontend/src/app/claims/[claimId]/page.tsx:364-470,595-624`; required route `GET /api/claims/{claim_id}/evidence/{field_id}` absent
- **Observed behaviour:** Processor-created `ExtractedField` rows have only claim, name, value, confidence, method; `document_id`, `page_number`, `bbox_json` remain null. Gemini/OpenAI OCR returns `blocks=[]`, and no bbox extraction exists. Seeded DB fields have document/page for some claims but no bbox and synthetic OCR text. The workbench renders field cards with no click-to-source, page jump, or bbox overlay. API `ExtractedFieldOut` exposes bbox but always null.
- **Why it matters:** Evidence-linked extraction is the core product claim; officers cannot verify critical fields against the source, and audited decisions cannot be traced to document location. This fails mandatory M2/M5 and the project's own non-negotiable principle.
- **Reproduction evidence:** Code inspection and tracked DB query: pipeline creates fields at lines 171–179 without doc/page/bbox; OCR returns `[], method` at pipeline.py:83,108. Frontend field cards at page.tsx:600–623 render only label/value/confidence. No evidence route exists in `claims.py`.
- **Recommended correction:** Store OCR blocks/word coordinates per page; map extracted fields and line items to source document/page/bbox (with coordinate normalization); expose evidence endpoint; implement click-to-page + highlight overlay in UI; remove synthetic seeded OCR/evidence; add extraction provenance tests.

### P0-09 — M7 change request is unimplemented and blocked (no official details, tests, or changelog)
- **Severity:** P0 (mandatory scope gap; explicitly BLOCKED pending official notice)
- **Affected requirements:** M7.1–M7.4, M3.10, SPEC §7/§21
- **Location:** `docs/CHANGELOG.md:1-6`; `backend/app/services/adjudication/engine.py:55-56,325-331`; `docs/spec.md:129-134`
- **Observed behaviour:** No official M7 change-request document exists in the repo. `PolicyRuleConfig` contains an empty `claim_type_copay_overrides` placeholder; all plan configs leave it empty; no new claim type rule, no tests, no gold updates, and changelog says "Pending". `docs/spec.md` also says to use a clearly marked placeholder rather than invent details.
- **Why it matters:** M7 is mandatory; submission without it loses scope, while guessing details would be fabrication. The current placeholder is not even a documented blocked/waiver state in the product.
- **Reproduction evidence:** `grep`/`read` of changelog and engine; no M7 test files; DB/gold set contains no new claim type. Official portal unavailable.
- **Recommended correction:** Obtain the official change request, implement a versioned rule/config module with effective scope and precedence, add unit/regression tests and updated gold/eval coverage, and write a dated changelog entry with migration/config impact. Until then, record M7 as BLOCKED in submission notes (do not fabricate).

---

## 4. P1 findings (high priority)

### P1-01 — Evaluation remote download validation gaps (size, MIME, redirects, DNS rebinding, archives)
- **Severity:** P1 · **Affected:** EVAL.3, SEC.5, SEC.6
- **Location:** `backend/app/services/evaluation/url_safety.py:25-54`; `backend/app/api/eval.py:58-88`; `backend/app/schemas/claims.py:117-121`
- **Observed:** `resp.content` reads the entire body before checking `max_bytes`; `content-type` is recorded but never validated; URL extension is not validated or used; `follow_redirects=False` with only one manual redirect; DNS is resolved before the request without pinning IP, leaving TOCTOU/rebinding risk; no archive/zip-bomb or PDF page limits; network fetch is synchronous inside POST.
- **Why it matters:** Malicious/huge URLs can exhaust memory, feed malformed files into fitz/Pillow, or bypass SSRF protections; evaluator POST can hang on slow downloads.
- **Reproduction:** `url_safety.py:41-54`; contract test only exercises loopback/metadata/file blocking (`test_eval_contract.py:7-17`).
- **Fix:** Stream response with incremental byte cap, validate allowed MIME/magic/extension, bound redirects and revalidate each hop with pinned resolved IP/egress proxy, reject archives and cap PDF pages/pixels, move download to worker with timeout/job cancellation, add respx tests.

### P1-02 — SOAP XML injection and weak response validation
- **Severity:** P1 · **Affected:** M6.1, M6.5, SEC.5
- **Location:** `backend/app/services/core_adapter/soap_client.py:62-87,108-128,151-168,170-205,207-220`
- **Observed:** Login/policy/decision/status values interpolated directly into XML without escaping. Probe with remarks `A & B <ok>` produced invalid XML (`ParseError: not well-formed`). An empty SOAP `<root/>` response was accepted as `SubmitClaimDecision` success with `status="SUBMITTED"`, `reference_number=""`. `get_policy` defaults missing fields to `SMART`, `0`, `""`; non-2xx other than >=500 is parsed as if valid; status/decision enums and amounts are not validated.
- **Why it matters:** Legitimate remarks containing `&`/`<` fail; attackers can inject XML elements; malformed/empty core responses look like successful submissions, causing false "sent" states.
- **Reproduction:** Mocked `_call_with_retry` capture probe: `UNESCAPED_XML True`, `parse_error ... line 1, column 269`; empty Response object returned `status SUBMITTED reference ''`. Existing mocked tests pass valid XML only.
- **Fix:** Build XML via ElementTree/zeep (or escape all text), validate required response elements/enums/numeric amounts/non-empty references, reject malformed/empty 200, handle all non-2xx explicitly, add adversarial tests.

### P1-03 — SOAP operational/audit gaps: per-request sessions, blocking push, no initial audit/reconciliation job
- **Severity:** P1 · **Affected:** M6.2, M6.4, M6.5, G2.3, M5.5
- **Location:** `backend/app/api/claims.py:415-445`; `backend/app/api/metrics.py:122-139,172-220`; `soap_client.py:57-60,102-106,197-205`; `backend/app/workers/processor.py:126-137`
- **Observed:** Each decision/retry constructs `StarrSoapClient()`, losing cached session token; session expiry/call limit cache exists only within one instance. `submit_claim_decision` is awaited inside the officer HTTP request. Delivery row is committed only after the call returns, so a crash during call loses durable pending state. No audit event is emitted for initial decision delivery (only admin retry). No background status reconciliation loop or local-vs-core mismatch flag. Health endpoint performs live Login unauthenticated and returns raw error string/endpoint.
- **Why it matters:** SOAP sessions are not actually reused across requests; slow core blocks officer UX; crash/timeouts can lose delivery state; auditors cannot see initial push; reconciliation is manual/error-path only.
- **Reproduction:** Code inspection; temp-DB probe audit events after decision without push; DB inspection shows one delivery row and only later events, no initial submit audit. No live SOAP calls made.
- **Fix:** Shared cache (or adapter service) with token encryption/expiry/call counting; durable outbox row created before async send; audit every attempt/result with correlation ID; scheduled status reconciliation + mismatch flag; authenticate/limit health endpoint and avoid leaking internals.

### P1-04 — Fraud detection gaps: fingerprint not wired, no similarity, cross-tenant hash leakage, reprocess destroys history
- **Severity:** P1 · **Affected:** M4.1, M4.5, SEC.3, G2
- **Location:** `backend/app/workers/processor.py:66-70,184-216`; `backend/app/services/fraud/detector.py:54-173`; `backend/app/api/claims.py:474-492`; `backend/app/api/metrics.py:86-119`
- **Observed:** Processor always passes `existing_fingerprints={}`, so `bill_fingerprint` duplicate matching never fires in the real pipeline. Only exact document SHA-256 and four simple checks exist; no near-duplicate/similarity detection (image pHash, text similarity, fuzzy bill identity) despite "hash and similarity". `existing_hashes` query filters only `Document.claim_id != claim.id`, with no tenant filter and returns `matching_claim_id` in evidence. Reprocess deletes existing `FraudSignal` rows (including reviewer status/reason) and extracted/line items. Fraud signal review updates only the signal, not claim status/risk or adjudication routing.
- **Why it matters:** Duplicate bills with altered bytes/bill numbers go undetected; cross-tenant hash matches can leak claim IDs; reupload erases audit-relevant fraud review history; reviewing a flag does not update workbench routing.
- **Reproduction:** `processor.py:201` `existing_fingerprints={}`; `strip` query lines 184–187; `detector.py` has only exact hash/fingerprint; reprocess deletion lines 67–69. Test suite only unit-tests detector with hand-supplied fingerprints.
- **Fix:** Maintain tenant-scoped (and/or privacy-preserving shared) fingerprint index; wire it in processor; add near-duplicate similarity with thresholds and tests; preserve append-only signal revisions on reprocess; recompute/route claim when signals are reviewed; add pipeline and cross-tenant tests.

### P1-05 — Adjudication line/payable reconciliation and trace defects
- **Severity:** P1 · **Affected:** M3.7, M3.8, M3.9
- **Location:** `backend/app/services/adjudication/engine.py:242-296,301-357`; `backend/app/models/claims.py:174-214`; `backend/app/workers/processor.py:251-283`
- **Observed:** Final payable is rounded to whole rupees while line payables are rounded to paise; probe gave payable `161` vs line sum `160.80`. Sum-insured clamp reduces only aggregate `raw_payable` and never allocates the cut to lines; probe gave payable `1500` vs line sum `2500`, `total_deductions=1000`. Waiting-period reject returns `line_results=[]` with no per-line trace. `calculation_trace` only has `billed`, `prop_ratio`, `after_room`; missing inputs/intermediates/effective dates; `AdjudicationRun.policy_version/rule_version` are static defaults (`v1`, `rules-2026.1`). Non-payable keywords and waiting diagnosis list are hardcoded, not policy-config/version driven.
- **Why it matters:** Line-level math cannot be reconciled to payable; clamp produces inconsistent totals; reject decisions lack explainable line calculations; immutable version snapshots claimed by spec are absent.
- **Reproduction:** Edge probes printed `ROUNDING payable 161 line_sum 160.80`; `CLAMP payable 1500 line_sum 2500.00`; `WAITING_REJECT line_results 0`. `test_adjudication.py` passes only on cases where rounding/clamp do not diverge.
- **Fix:** Central rounding policy and allocate clamp/deductions across lines so `sum(line payable) == payable`; emit line results for reject paths with reason/trace; store full inputs/intermediate values/effective rule/policy versions; make policy rules config/version-driven; add property tests for non-negative, bounded, and reconciliation invariants.

### P1-06 — External LLM/OCR residency, prompt injection and ingestion safety
- **Severity:** P1 · **Affected:** M1.4, M2.3, M3.6, SEC.7, SEC.8, DEP.2
- **Location:** `backend/app/services/ingestion/pipeline.py:44-132`; `backend/app/services/reasoning/clause_interpreter.py:45-152`; `frontend/src/app/login/page.tsx:120-123`; `docs/architecture.md:51-53`; `backend/app/core/config.py:33-44`
- **Observed:** Default `LLM_PROVIDER=gemini` plus a local Gemini key sends full page PNGs to Google's generative endpoint (synchronous 45 s/page, API key in query string), and clause interpretation sends diagnosis + policy text externally (30 s). No approval/contract/region evidence or redaction; PaddleOCR is optional and not default. UI asserts "India region (ap-south-1)" without deployment proof. OCR content and diagnosis are interpolated into prompts without strict delimiters; only JSON/schema/citation checks guard outputs. No malware scanning; PDF rendering loops all pages without page-count/size cap; `resp.raise_for_status()` failures silently fall through to empty OCR.
- **Why it matters:** PHI may leave the approved environment; residency claims are unsubstantiated; malicious documents can attempt prompt injection or resource exhaustion; external outages silently degrade extraction without explicit review routing.
- **Reproduction:** Code paths constants; env key-name check confirms Gemini config locally (values not printed). No external API calls made during audit.
- **Fix:** Default to local/approved OCR/LLM; if external provider approved, document region/contract/retention and redact/minimise; avoid keys in query strings; bound pages/pixels and scan files; treat OCR/diagnosis as delimited untrusted data with output validation; mark OCR failure as review-required; remove unverified UI residency claim until verified.

### P1-07 — Evaluation evidence absent/not trustworthy; ML metrics unsound for generalisation
- **Severity:** P1 · **Affected:** G1.1–G1.5, M2.4, SPEC §5/§17, MODEL_CARD
- **Location:** `ml/config.yaml:19-20`; `ml/train_cloud.py:99-100,122-170,252-273`; `ml/evaluate.py:41-106`; `ml/artifacts_v2/evaluation_report.json:25-127`; `ml/MODEL_CARD.md:21-23`; no claim evaluation runner
- **Observed:** `test_ratio: 0.0`; only 286 pages / 60 claims dataset, split ~225 train / 61 val (group split), and the same validation set is used for early stopping, calibration temperatures, model/fusion selection, and final reported metrics. Report shows 100% accuracy/macro-F1/ROC-AUC on 61 val pages with zero off-diagonal confusion and ECE 0.129; no independent test split or confidence intervals. `MODEL_CARD.md` says measured metrics are "Not yet populated", contradicting the committed report. Dataset validation (`validate_dataset.py`) ran successfully (286 pages, 60 claims, class counts bill 72/discharge 60/prescription 60/id 60/other 34, 0 duplicate hashes, no missing files), but `labels.csv` provenance ("verified_csv") is not independently auditable. No gold-set claim evaluation for field precision/recall/F1, payable MAE/% error, decision accuracy, cost/claim, or stage latency. V2 checkpoint is untracked/not in Docker.
- **Why it matters:** 100% validation accuracy is not credible evidence of generalisation; the product's measurable outcomes and G1 are unevaluated, and production falls back to keyword classification.
- **Reproduction:** `python ml/validate_dataset.py --dataset-dir ./dataset --labels-csv ./dataset/labels.csv` output captured in `TEST_EXECUTION_RESULTS.md`; report/config/code read; no model training/inference run (heavy deps/artifacts untracked).
- **Fix:** Carve claim-grouped independent test split untouched by training/early stopping/calibration/selection; report test metrics, per-class support, calibration/CIs, and label provenance audit; add a claim pipeline evaluator against `gold_set_20.json` measuring field F1, payable MAE/%, decision accuracy, cost and stage latency, storing model/policy versions; align model card/report; ship artifacts reproducibly.

### P1-08 — Testing/CI gaps; frontend lint job fails
- **Severity:** P1 · **Affected:** QA.1–QA.10, DEP.8, SEC.4
- **Location:** `.github/workflows/ci.yml:19-35`; `frontend/package.json:5-24`; `backend/pyproject.toml:24-31`; `backend/tests/*.py`
- **Observed:** Backend suite: 14 tests passed in isolated temp DB/storage. Tests are unit/mocked only; no pipeline/OCR/e2e/property/M7/frontend tests; tests hardcode SOAP credentials; eval contract test is weak; default tests write to tracked DB if `DATABASE_URL` not overridden. `npm run lint` exits 1 with an interactive "configure ESLint" prompt because no ESLint config/dependency exists; CI runs `npm run lint`, so frontend CI job will fail. `npx tsc --noEmit` passes; `npm run build` passes (11 pages, static/dynamic as expected). `ruff` is not installed in the local environment (`No module named ruff`), so backend lint could not be verified locally; CI installs dev extras and runs it. No coverage gate.
- **Why it matters:** CI is red on frontend, critical flows are untested, and regressions in evidence/adjudication/SOAP/eval could ship undetected.
- **Reproduction:** Commands/results in `TEST_EXECUTION_RESULTS.md`; `npm run lint` exit 1; `npx tsc --noEmit` exit 0; `npm run build` exit 0; pytest 14 passed.
- **Fix:** Add `eslint` + config and noninteractive lint script, fix CI, run ruff locally/CI; add tmp-DB integration tests for upload→process→decision, upload/eval validation, property tests for money invariants, SOAP adversarial tests, frontend component/e2e and accessibility checks; remove hardcoded credentials.

### P1-09 — Audit trail incomplete; append-only and version/evidence snapshots not enforced
- **Severity:** P1 · **Affected:** G2.1–G2.3, SEC.9, M3.8
- **Location:** `backend/app/services/audit.py:7-28`; `backend/app/models/claims.py:174-189,252-270`; `backend/app/workers/processor.py:297-309`; `backend/app/api/claims.py:399-413`; `backend/app/api/metrics.py:210-218`; `backend/app/core/logging.py:8-33`
- **Observed:** `AuditEvent` records actor/timestamp/event type/correlation ID/payload; events exist for claim creation/processing/decision/override/fraud review/SOAP retry. However, initial SOAP submission produces no dedicated audit event; seeded events bypass normal flows; payloads lack model/provider/policy/rule version and evidence references; `AdjudicationRun` versions are static defaults; audit table is ordinary mutable/deletable DB rows (no append-only trigger/constraint); logs redact only password/session-token patterns, not patient PII/medical data; worker logs full exception traces.
- **Why it matters:** Compliance/auditor requirement is only partial; decisions cannot be reconstructed to exact rule/model/evidence versions; DB-level tampering/deletion is possible; logs may retain PHI.
- **Reproduction:** Code/DB inspection; temp-DB audit probe showed only three event types and spoofable actor; DB query shows seeded events with generic `system` actor/correlation IDs.
- **Fix:** Enforce append-only audit storage (DB rules/triggers/WORM, no delete), snapshot policy/rule/model/provider versions and evidence refs/hashes/correlation IDs, audit every SOAP attempt/result and override, structured PII/secret redaction in logs, define retention.

### P1-10 — Database schema/migration gaps and tracked demo DB
- **Severity:** P1 · **Affected:** DEP.5, SEC.3, EVAL.1, M6.4, SPEC §12
- **Location:** `backend/app/db/session.py:1-20`; `backend/app/main.py:18-26`; `backend/app/models/claims.py:29-60,106-137,159-270`; no `backend/alembic.ini` or migrations directory; tracked `backend/starr_claims.db`; `backend/scripts/seed_claims.py`
- **Observed:** Tables are auto-created via `Base.metadata.create_all` in FastAPI lifespan; Alembic is a dependency but no migrations exist. Default/tracked SQLite DB includes gold-set claims with hand-authored decisions/amounts/audit events; seed script inserts gold labels directly (including fields and synthetic OCR). No tenants/users/roles tables; `Claim.claim_number` globally unique (collides with eval); dates stored as strings; `ExtractedField`/`LineItem` document references are plain strings without FKs; upload/eval writes files before DB commit, so errors leave orphan storage objects; no check constraints for amounts/statuses.
- **Why it matters:** Schema evolution/deployment is unsafe; demo gold data can be mistaken for pipeline output (and may not deploy in container); tenant model is incomplete; storage/DB can drift.
- **Reproduction:** Directory check `alembic.ini`/`alembic` false; DB query confirmed 9 claims including gold IDs matching gold decisions/payables exactly; tests rely on tracked DB unless overridden.
- **Fix:** Add Alembic baseline/migrations, move to PostgreSQL (add psycopg), proper tenant/user/FK/type/constraint design, remove tracked DB/seed from production, make storage cleanup transactional/compensating, add migrations tests.

### P1-11 — Workbench/API completeness gaps (evidence UI, citations/trace, fraud review UI, metrics)
- **Severity:** P1 · **Affected:** M5.1–M5.7, FE.2–FE.6, G1
- **Location:** `frontend/src/app/claims/[claimId]/page.tsx:364-470,595-810`; `frontend/src/app/dashboard/page.tsx:63-66,188-230`; `frontend/src/app/claims/page.tsx`; `frontend/src/app/settings/integrations/page.tsx`; `backend/app/api/metrics.py:26-55`; `backend/app/api/claims.py:312-360`
- **Observed:** Queue/search/status pagination UI exists; detail page shows document list, image pages, zoom, OCR text, fields, fraud cards, line summary, decision form. Missing: source-page jump/bbox highlight, full policy citation text/excerpts, rule IDs and intermediate calculation trace, prior proposal/override history display, fraud signal review controls (backend API exists), role-separated override UX, turnaround/SLA/backlog age/officer workload/stage latency metrics. Filters omit date range/risk/claim type/owner/SOAP status. Docs list routes (`/claims/[claimId]/documents`, `/fraud`, `/audit`, `/analytics`, `/settings/users`, `/pilot-and-rollout`) that do not exist. Page image uses `<img src>` without role header and relies on default officer auth. No browser e2e/accessibility test run.
- **Why it matters:** Officer cannot efficiently verify evidence/citations or review fraud; operations lacks promised SLA metrics; UI overstates capabilities and depends on insecure fallback.
- **Reproduction:** Frontend build/typecheck pass; no e2e run; code inspection lines cited; backend list claims probe returned data.
- **Fix:** Implement evidence linking/highlighting, citation/excerpt and calculation-trace panels, fraud review workflow, full filters/metrics, authenticated image fetching/signed URLs, align routes/docs, add Playwright/component/accessibility tests.

### P1-12 — M1 pilot/residency evidence incomplete and documentation drift
- **Severity:** P1 · **Affected:** M1.1–M1.4, SEC.7, DEP.2
- **Location:** `docs/spec.md:33-48,83-88,270-283,340-350`; `docs/architecture.md:29-61`; `README.md:11-18`; `docs/frontend.md:19-33`
- **Observed:** Documents provide a pilot plan, targets, risks, and residency approach, but no completed discovery checklist, measured baseline, pilot instrumentation/exit evidence, retention/backup/deletion runbook, or deployed residency proof. README links `./spec.md`, `./frontend.md`, etc. while files are under `docs/` (broken links). Frontend docs list routes not implemented. UI asserts India region without evidence.
- **Why it matters:** M1 is a plan, not evidenced rollout; requirement review may penalise missing measured baseline/pilot plan artefacts and unverifiable residency claims.
- **Reproduction:** Read/grep of docs; directory listing of `frontend/src/app` vs docs; login page region label.
- **Fix:** Produce discovery checklist and baseline measurement plan/results, pilot instrumentation and exit report, retention/backup/incident runbook, verified region/provider evidence, fix doc links/routes or label them aspirational.

---

## 5. P2/P3 findings (summary)

| ID | Severity | Finding | Evidence | Recommended correction |
|---|---|---|---|---|
| P2-01 | P2 | API/observability hardening gaps: no rate limiting; unauthenticated `/api/jobs/{id}`, `/api/policies`, `/api/metrics/model`, `/api/integrations/soap/health`; health leaks endpoint/raw error; eval flag defaults true; CORS credentials with wildcard methods/headers; no standard error envelope; no Prometheus endpoint despite dependency; no queue depth/stage latency/token/cost metrics; upload writes storage before DB commit and S3 errors silently fall back to local disk. | `main.py:22-37`, `metrics.py:21-23,122-139`, `policies.py:11-28`, `claims.py:126-146`, `storage.py:28-44`, `config.py:41-44` | Authenticate/authorise or explicitly restrict diagnostics, add rate limiting/quotas, standard error envelope with correlation ID, narrow CORS, expose metrics/queue/latency, make storage/DB atomic and fail closed. |
| P2-02 | P2 | Fraud review/reprocess lifecycle: review does not re-route claim/re-adjudicate; reprocess deletes prior derived artifacts/review history; seeded synthetic signals bypass pipeline; no retention of job/storage artifacts; orphan objects on rollback. | `metrics.py:86-119`, `processor.py:66-70`, `seed_claims.py:209-240`, `claims.py:126-165` | Version/append derived runs, preserve review history, update claim routing on review, cleanup orphan storage, remove seeded synthetic signals. |
| P2-03 | P2 | Frontend quality/accessibility not verified; no automated tests; direct page image URL relies on default-tenant actor; docs list nonexistent routes; no loading/retry/reupload for failed docs; no audit snapshot/version UI. | `frontend/src/app/claims/[claimId]/page.tsx:165,407-428`, `frontend/package.json`, `docs/frontend.md:19-33` | Signed/auth image fetch, implement/retract documented routes, add e2e/a11y tests, retry/reupload UX, display versions/Evidence. |
| P2-04 | P2 | ML reproducibility/dependency drift: backend lacks torch/torchvision/joblib/paddle deps despite classifier OCR branches; `dataset_manifest.json` regenerated with ordering churn; checkpoint untracked; model card/report inconsistent; labels provenance needs audit. | `backend/pyproject.toml:6-22`, `v2_classifier.py:54-57`, `ml/MODEL_CARD.md:21-23`, `ml/requirements.txt`, `ml/artifacts_v2/evaluation_report.json` | Pin/install inference deps in runtime image or host model service, version artifacts via checksums/object store, stabilise manifest output, reconcile docs. |
| P2-05 | P2 | Documentation accuracy/privacy: README relative links broken; API reference examples include dataset-derived patient values (not reproduced here); UI labels/claims (immutable audit, India region) exceed implementation; no explicit BLOCKED M7 note in UI/submission docs. | `README.md:11-18`, `docs/api-reference.md:195-213`, `frontend/src/app/login/page.tsx:76-123` | Fix links, use synthetic placeholders, qualify claims, document known limitations/blocked M7. |
| P3-01 | P3 | Minor: unused dependencies/config (e.g., prometheus-client unused, `.env.example` used as Compose env file), no `npm ci` in frontend Dockerfile, `next lint` deprecation warning, `storage`/results untracked artifacts present locally. | `backend/pyproject.toml:21`, `docker-compose.yml:43-44`, `frontend/Dockerfile:5`, `frontend/package.json:9` | Clean dependencies/config, deterministic installs, remove local artifacts from submission. |

---

## 6. Cross-cutting readiness assessments

### 6.1 Evaluation endpoint readiness
- **Contract shape:** VERIFIED — POST accepts the required JSON and returns `{"status_url": ...}`; status returns the four status strings and, when ready, exact result keys with numeric `payable_amount` and five field keys plus `fraud_flags` list.
- **Operational readiness:** **NOT READY** — P0-03 (stale duplicate IDs, `network=false` empty-file failure), P0-04 (non-durable queue), P1-01 (remote download validation), EVAL.4/5 (seeded claim collision/global lookup, default-on flag), plus auth/data leakage.
- Hidden claims with `network=true`, repeated IDs, malformed/oversized files, restarts, and concurrent submissions were not tested and are unsafe by inspection.

### 6.2 SOAP verification status
- **Verification level:** mocked/unit-level only; **no live sandbox call was made** (read-only audit rule and credential handling).
- **Passed:** 7 mocked SOAP tests across `test_soap_client.py` and `test_soap_full_verification.py` (headers/auth, session refresh on `SESSION_EXPIRED`, timeout retry + reconciliation, idempotent duplicate submission same request ID, policy parse).
- **Gaps/risks:** P1-02 XML escaping/response validation, P1-03 session reuse/blocking/outbox/audit/reconciliation, P0-02 committed credentials. Live integration, 4xx fault behavior, session expiry timing, and real reconciliation are **UNVERIFIED**.

### 6.3 ML evaluation trustworthiness
- **Verdict:** **NOT TRUSTWORTHY for generalisation claims; G1 evaluation is MISSING.**
- Dataset validation passed for structure (286 pages/60 claims, all 5 classes, 0 duplicate exact hashes, no missing files).
- Page-classifier metrics (100% on 61 val pages) reuse the validation split for early stopping/calibration/model selection with `test_ratio: 0.0`; no independent test set; model card contradicts report; no claim-level extraction/amount/decision/cost/latency evaluation. The V2 checkpoint is not tracked and not loadable in the backend container (missing deps/assets).

### 6.4 Production deployment verification
- **Verdict:** **NOT VERIFIED / BLOCKED.** No deployed URL or health/e2e evidence exists in the repository. Static deployment review found P0-07/P1-10 blockers: Docker image lacks policy dataset, ML artifacts/deps, and tracked DB; Render config is API-only with ephemeral SQLite/local queue; Compose Postgres URL lacks psycopg dependency and MinIO bucket init; no Alembic migrations. Cannot call the application "deployed" without a live URL and smoke tests.

---

## 7. Top five pre-submission actions

1. **Replace demo auth/RBAC/tenant and remove secrets (P0-01, P0-02):** real authentication, server-derived actor/tenant, enforce override permission, strip credentials from git/docs/tests and rotate them. This gates every other security fix.
2. **Fix evaluation endpoint correctness/reliability (P0-03, P0-04, P1-01):** isolated eval tenant/reject duplicates or correct idempotency, file/MIME/size validation, streamed download with redirect/DNS protections, durable Celery/Redis queue + retries/DLQ/recovery, and contract tests that assert terminal `ready` + exact result.
3. **Fix adjudication safety and reconciliation (P0-05, P1-05):** missing policy/SOAP data must route to `query`/review (no SMART/₹500k defaults), waiting periods must not silently skip, line sums must reconcile to payable under rounding/clamp, and reject paths must include line traces.
4. **Fix evidence traceability and deployment packaging (P0-06, P0-08, P0-07):** path-safe storage keys; persist doc/page/bbox for every extracted field/line item; evidence API + click-to-highlight UI; ship policy/ML assets and deps, add psycopg, migrations, durable infra, frontend deploy, and verify a live URL.
5. **Address mandatory M7 and evaluation evidence (P0-09, P1-07, P1-08):** obtain official M7 details and implement versioned config/tests/changelog (or declared waiver); add independent claim-level gold evaluation (decision accuracy, field F1, payable MAE/%, cost, latency) with honest reporting; fix frontend lint/CI and add e2e/pipeline tests.

---

## 8. Audit limitations and non-destructive evidence

- No application code, tracked database, or deployment infrastructure was modified. Read-only DB queries and temp-DB copies were used; temp storage was used for traversal/probe tests; temp probe files removed.
- Live SOAP sandbox, live Gemini/OpenAI calls, deployed Render app, browser UI interaction, and M7 official notice were not available/safe to exercise. Corresponding rows are marked BLOCKED/UNVERIFIED rather than passed.
- `validate_dataset.py` was run and rewrote `ml/artifacts_v2/dataset_manifest.json`; the original tracked file was restored with `git checkout` immediately after capturing output. `tsconfig.tsbuildinfo` touched by `tsc` was likewise restored. Working tree was clean before creating `final_audit/`.
- Exact commands and outputs are in `TEST_EXECUTION_RESULTS.md`.

## 9. Report index

| File | Purpose |
|---|---|
| `final_audit/FINAL_AUDIT_REPORT.md` | Executive verdict, counts, full P0/P1 register, top actions |
| `final_audit/REQUIREMENTS_TRACEABILITY.md` | 85-row requirement matrix with statuses/counts |
| `final_audit/SECURITY_AUDIT.md` | Security/privacy/residency findings and probes |
| `final_audit/API_CONTRACT_AUDIT.md` | Route/eval contract audit and API evidence |
| `final_audit/SOAP_INTEGRATION_AUDIT.md` | SOAP adapter mock verification and gaps |
| `final_audit/ML_EVALUATION_AUDIT.md` | Dataset/classifier/evaluation trust assessment |
| `final_audit/DEPLOYMENT_READINESS.md` | Docker/Render/Compose/CI deployment readiness |
| `final_audit/TEST_EXECUTION_RESULTS.md` | Executed commands, outputs, unexecuted scope |
| `final_audit/PRE_SUBMISSION_CHECKLIST.md` | Action checklist and submission gate |
