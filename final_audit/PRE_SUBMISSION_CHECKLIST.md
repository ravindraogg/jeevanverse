# Pre-Submission Checklist — JeevanVerse / Starr Health Claims Copilot

**Audit date:** 2026-12-24  
**Baseline commit:** `498e9d7`  
**Audit mode:** read-only; no application code modified; only new reports under `final_audit/` created.  
**Companion documents:** `FINAL_AUDIT_REPORT.md` (authoritative verdict and finding details), `REQUIREMENTS_TRACEABILITY.md` (85-row status matrix), `TEST_EXECUTION_RESULTS.md` (commands/evidence).

---

## 1. Current submission gate

| Gate | Status | Evidence |
|---|---|---|
| Application code builds (backend tests, frontend typecheck/build) | PASS WITH GAPS | Backend 14 tests pass in isolated temp DB/storage; `npx tsc --noEmit` exit 0; `npm run build` exit 0 |
| Frontend lint / CI green | FAIL | `npm run lint` exit 1 (no ESLint config/dependency); `.github/workflows/ci.yml` runs it |
| P0 release blockers resolved and re-verified | FAIL (9 open) | See §2 below |
| P1 high-priority findings resolved/accepted | FAIL (12 open) | See §3 below |
| Mandatory M1–M7 complete | FAIL | M7 BLOCKED/MISSING; M1–M6 partial; G1 MISSING |
| Evaluation endpoint contract shape | PASS | POST/status shape probed against temp DB |
| Evaluation endpoint operational readiness | FAIL | P0-03, P0-04, P1-01; hidden-claim scenarios unsafe |
| Security/privacy acceptance | FAIL | P0-01, P0-02, P0-06, P1-06, P1-09 |
| Production deployment verified (live URL + smoke) | BLOCKED / NOT VERIFIED | No deployed URL or live evidence in repo; P0-07/P1-10 |
| SOAP integration live-verified | UNVERIFIED | Mocked tests only (7 pass); live sandbox not called |

### Submission decision

> **DO NOT SUBMIT AS-IS.**  
> The repository is **NOT READY FOR SUBMISSION**. It may be submitted only after all P0 items are fixed and re-verified (live where indicated), M7 is implemented from official details or explicitly waived in writing by the organisers, and the P1 items are fixed or explicitly documented as accepted limitations with evidence.

Requirement roll-up: **85 rows** — VERIFIED **10**, PARTIALLY VERIFIED **44**, IMPLEMENTED/NOT TESTED **5**, MISSING **24**, BLOCKED **2**. Mandatory M1–M7 roll-up: VERIFIED 7, PARTIALLY VERIFIED 24, IMPLEMENTED/NOT TESTED 5, MISSING 6, BLOCKED 1.

---

## 2. P0 blockers — must be fixed and re-verified before submission

Each item requires a code change (outside this audit's read-only scope), a regression test, and captured re-verification evidence.

- [ ] **P0-01 — Replace demo header auth/RBAC/tenant with real authentication.**  
  Remove/disable trust in `X-Demo-Role`/`X-Tenant-ID`/default officer in non-explicit-demo builds; derive actor and tenant from verified identity; enforce `claims:override` and tenant isolation server-side; require auth on claims, documents, decisions, overrides, jobs, metrics, policies, eval.  
  *Re-verify:* anonymous requests to each route return 401/403; role/tenant spoof headers are ignored; login validates real credentials; audit actor cannot be forged.

- [ ] **P0-02 — Remove and rotate committed secrets/credentials.**  
  Purge SOAP sandbox credentials from `docs/soap-contract.md`, defaults in `backend/app/core/config.py`, and tests; require env vars and fail closed when absent; rotate shared sandbox credentials with organiser; add secret scanning CI.  
  *Re-verify:* `git grep`/scanner finds no credentials/secrets; app fails startup/health clearly when required secrets are missing; no credential values printed in logs/reports.

- [ ] **P0-03 — Fix evaluation endpoint duplicate/stale results and `network=false` semantics.**  
  Isolate evaluator claims from seeded claims (separate tenant/key/namespace) or reject/scope duplicates with explicit conflict handling; validate files before queueing; define and implement `network=false` (e.g., reject unsupported URLs with clear error or fixture-based metadata path) so it never silently produces empty files/failed jobs. Strengthen contract tests to assert terminal `ready` and exact result fields.  
  *Re-verify:* submit `CLM001` with a different policy returns conflict/reprocessed isolated result, not seeded stale result; fresh hidden-style claim with each supported mode reaches deterministic ready result or explicit documented 4xx; contract test fails on `failed` state.

- [ ] **P0-04 — Durable queue, retries, idempotency, recovery.**  
  Replace in-process `loop.create_task`/local queue in deployed environments with durable worker/queue; deterministic idempotency keys; retry with capped backoff; DLQ/replay API + audit; startup requeue of queued/processing jobs; fail closed if queue unavailable.  
  *Re-verify:* restart API/worker mid-processing and observe job recovery; transient failure retries then succeeds; permanent failure lands in DLQ with replay; duplicate submissions do not duplicate processing; Render/Compose include worker service.

- [ ] **P0-05 — Never skip waiting periods or guess policy data on missing evidence/SOAP failure.**  
  Treat missing plan/sum-insured/first-start/dates/diagnosis/bill items as `query`/needs-review with explicit reasons; do not default to SMART/₹500k; do not proceed when SOAP `GetPolicy` fails without explicit query/retry state.  
  *Re-verify:* tests for SOAP timeout/500/empty policy, missing first start date, missing dates/diagnosis/line items all route to query/review with reason codes and no approval/guessed payable; cataract early-claim probe no longer approved when start date absent.

- [ ] **P0-06 — Fix path traversal in storage.**  
  Use server-generated UUID keys; store original filenames as metadata only; resolve/normalize and assert containment within storage root; reject separators/control characters; add traversal tests for upload, reprocess, eval.  
  *Re-verify:* adversarial filenames (`../../`, absolute paths, URL-encoded) write only inside root or return 400; unit tests cover local and S3 key generation.

- [ ] **P0-07 — Complete deployment packaging and verify live deployment.**  
  Include policy dataset (or load from persisted store) and ML artifacts + required inference dependencies (`torch`/`torchvision` as needed) in backend image; add `psycopg` and Alembic migrations; provision managed PostgreSQL/Redis/S3 + bucket init; durable worker; persistent storage; deploy frontend with API base URL/CORS; remove or explicitly seed demo DB; add deployed smoke check.  
  *Re-verify:* build and run images locally/CI; deployed URL loads frontend, backend `/health`, policy loader finds policies, classifier loads or documented fallback is explicit; submit smoke claim end-to-end on deployed URL; DB/storage survive restart/redeploy.

- [ ] **P0-08 — Evidence traceability end-to-end.**  
  Persist OCR blocks/coordinates; link every extracted field and line item to document/page/bbox; expose `GET /api/claims/{claim_id}/evidence/{field_id}` (or documented equivalent) with provenance; implement click-to-source + page jump + bbox highlight in viewer; remove synthetic seeded OCR/evidence or clearly label as seeds.  
  *Re-verify:* upload synthetic multi-page PDF through pipeline and confirm non-null doc/page/bbox for fields; evidence endpoint returns coordinates; UI click navigates to correct page/highlight; tests cover missing bbox handling.

- [ ] **P0-09 — Resolve M7 officially (implement or obtain written waiver).**  
  Obtain official change-request text from competition portal/organisers; do not invent details. If provided, implement versioned rule/config with precedence, tests, gold/eval updates, and dated changelog entry. If unavailable by deadline, record explicit BLOCKED/waiver note in submission README/changelog and disclose scope gap.  
  *Re-verify:* official source link/copy in repo; rule behaviour tests; gold set/changelog updated; or written waiver attached and submission notes state M7 unimplemented.

---

## 3. P1 findings — fix or explicitly accept with documented rationale

- [ ] **P1-01 — Eval remote download hardening:** streamed byte cap, allowed MIME/magic/extension checks, redirects revalidated/hop-limited with pinned IP/egress proxy, archive rejection, PDF page/pixel caps, async download with timeout. Tests with `respx`.
- [ ] **P1-02 — SOAP XML safety/response validation:** escape/build XML safely; validate required elements, enums, numeric amounts, non-empty reference; reject empty/malformed 200; handle all non-2xx; adversarial tests (`&`, `<`, empty root).
- [ ] **P1-03 — SOAP operational maturity:** shared session cache with expiry/call count; durable outbox before send; async push (do not block officer request); audit every attempt/result with correlation ID; scheduled reconciliation + mismatch flag; authenticated/limited health endpoint.
- [ ] **P1-04 — Fraud pipeline completeness:** wire fingerprint index in processor; tenant-scoped privacy-preserving lookup; add near-duplicate/similarity detection; preserve fraud signal history on reprocess; review updates claim routing/risk; pipeline + cross-tenant tests.
- [ ] **P1-05 — Adjudication reconciliation/trace:** single rounding policy; allocate clamp/deductions so sum(line payable) == payable; line results with reasons on rejects/waiting period; full calculation trace and effective dates; versioned config-driven rules; property tests for money invariants.
- [ ] **P1-06 — PHI residency and ingestion safety:** default to local/approved OCR/LLM or document approval/region/contract; avoid API keys in query strings; bound PDF pages/pixels; malware/archive checks; treat OCR/diagnosis as delimited untrusted input; route OCR failures to review; remove unverified "India region" UI claim until evidenced.
- [ ] **P1-07 — Evaluation trustworthiness and G1:** independent claim-grouped test split untouched by training/early stopping/calibration/selection; report test metrics with support/CIs/calibration; audit label provenance; reconcile model card with report; add claim-level pipeline evaluation on `gold_set_20.json` (field F1, payable MAE/%, decision accuracy, cost/claim, stage latency, model/policy versions).
- [ ] **P1-08 — Testing/CI:** add ESLint config/dependency and noninteractive lint; run ruff locally; fix CI; remove hardcoded credentials from tests; add tmp-DB integration tests (upload→process→decision), eval success/failure tests, SOAP adversarial tests, adjudication property tests, frontend component/e2e/a11y tests, coverage gate.
- [ ] **P1-09 — Audit/append-only/logging:** enforce immutable/append-only audit storage; snapshot policy/rule/model/provider versions and evidence hashes/refs; audit initial SOAP submission and every attempt; structured PII/secret redaction in logs; retention policy.
- [ ] **P1-10 — Schema/migrations/tracked DB:** add Alembic baseline/migrations; PostgreSQL + `psycopg`; tenant/user/FK/type/check-constraint design; remove tracked demo DB and gold-seeding from production path; transactional storage/DB cleanup; migration tests.
- [ ] **P1-11 — Workbench/API completeness:** evidence jump/highlight, full citation/excerpt and calculation trace, prior proposal/override history, fraud review UI, role-separated override UX, turnaround/SLA/queue age/stage latency metrics, complete filters, authenticated image fetch/signed URLs, align advertised routes with implementation or retract them.
- [ ] **P1-12 — M1 evidence/docs:** discovery checklist and measured baseline; pilot instrumentation and exit report; retention/backup/incident runbook; verified region/provider evidence; fix broken README links and overclaimed UI/docs.

P2/P3 summary items (P2-01–P2-05, P3-01) are listed in `FINAL_AUDIT_REPORT.md` §5 and should be triaged before submission where low-cost or explicitly deferred.

---

## 4. Mandatory live/external verification evidence still required

These could not be performed during the read-only audit and are marked UNVERIFIED/BLOCKED. Collect and attach evidence before claiming them complete.

| Verification | Current state | Required evidence to capture |
|---|---|---|
| Live SOAP sandbox round-trip (login, get policy, submit decision, status, session expiry/fault) | UNVERIFIED (mocked only) | Redacted trace/log with request IDs, response statuses/references, timestamps; no credentials or PHI in screenshots/logs; run after credential rotation; document rate/call-limit behavior. |
| Deployed application URL + e2e smoke | BLOCKED (no URL) | Public/staging URL, `/health` and frontend load screenshots, upload→process→review→decision scenario, eval endpoint submission on deployed instance, DB/queue/object-store durability check across restart. |
| Hidden-style eval endpoint dry run | NOT RUN | Fresh/duplicate claim IDs, `network=true` valid file download, malformed/huge/redirect URL rejection, concurrent submissions, status polling to terminal `ready` with exact result fields. |
| OCR/LLM path on representative synthetic multi-page PDFs | NOT RUN | Output fields with doc/page/bbox, stage latency, failure routing, provider/region settings, no external call if local-only claim is made. |
| ML evaluation on independent test split + G1 claim evaluation | NOT RUN / G1 MISSING | New grouped test metrics from frozen split + `gold_set_20.json` claim evaluation report with reproducibility commands/seeds/versions; refreshed model card. |
| Frontend browser interaction / e2e / accessibility | NOT RUN | Playwright or manual scripted evidence for queue, review, override permission, evidence highlight, fraud review; keyboard/a11y check; lint/CI green run. |
| M7 official change request | BLOCKED | Official notice/portal text or written waiver; implemented rule config/tests/changelog, or explicit blocked disclosure in submission notes. |

---

## 5. M7 handling note (do not fabricate)

- Official M7 details are **not present** in the repository or audit environment. No new claim type, rate, rule, test, gold sample, or changelog implementation was created or inferred.
- Repository status: placeholder `claim_type_copay_overrides` is empty; changelog says pending; no M7 tests/gold.
- Required before submission: obtain official text and implement/verify, **or** attach organiser waiver/acknowledgement and state M7 as BLOCKED/unimplemented in submission notes. Any invented M7 rule would be fabrication and must not be submitted.

---

## 6. Top five actions (in order)

1. **Auth + secrets (P0-01, P0-02):** real authentication/RBAC/tenant derivation, remove/rotate committed SOAP credentials and default secret, add secret scan.
2. **Eval endpoint reliability (P0-03, P0-04, P1-01):** isolated/reject duplicate IDs, fix `network=false`, harden remote downloads, durable queue with retries/DLQ/recovery, strong contract tests.
3. **Adjudication safety and reconciliation (P0-05, P1-05):** missing policy/SOAP evidence must query/review (never skip waiting periods or guess defaults); line sums reconcile to payable; complete decision trace and reject line results.
4. **Evidence traceability + deployment (P0-06, P0-08, P0-07):** path-safe storage; doc/page/bbox persistence and evidence API/UI highlighting; ship policy/ML assets/deps, `psycopg`, migrations, durable infra, frontend deploy, and verify a live URL with e2e smoke.
5. **M7 + evaluation evidence + CI (P0-09, P1-07, P1-08):** obtain/implement M7 or record waiver; independent claim-level gold evaluation with honest metrics; fix frontend lint/CI and add pipeline/e2e tests.

---

## 7. Submission-day final checks (after fixes)

- [ ] All nine reports re-reviewed; P0 count = 0 open; P1 items fixed or accepted with owner/rationale.
- [ ] `git grep`/secret scan clean; rotating credentials confirmed; no `.env`, local DB with patient data, or probe artifacts staged.
- [ ] Backend test suite, lint (`ruff`), frontend lint/typecheck/build, and CI all green from a clean checkout.
- [ ] Live deployment URL smoke test passed and recorded (policy loader, classifier path, DB/storage durability, eval endpoint, SOAP config present without leaking secrets).
- [ ] SOAP live sandbox evidence captured after credential rotation; no secrets/PHI in attached screenshots/logs.
- [ ] ML report reflects independent test split and claim-level G1 metrics; model card matches.
- [ ] M7 either implemented with official source + tests/changelog, or BLOCKED disclosed with organiser waiver.
- [ ] Known limitations / blocked items are stated honestly in submission README/notes; do not claim unverified capabilities.

---

## 8. Report references

- `final_audit/FINAL_AUDIT_REPORT.md` — verdict, counts, full P0/P1 register, P2/P3, assessments, top actions.
- `final_audit/REQUIREMENTS_TRACEABILITY.md` — 85-row requirement matrix.
- `final_audit/SECURITY_AUDIT.md` — auth/tenant/secrets/storage/PHI findings and probes.
- `final_audit/API_CONTRACT_AUDIT.md` — route inventory and eval contract results.
- `final_audit/SOAP_INTEGRATION_AUDIT.md` — mocked SOAP verification and live gaps.
- `final_audit/ML_EVALUATION_AUDIT.md` — dataset/classifier/eval trust assessment.
- `final_audit/DEPLOYMENT_READINESS.md` — packaging/Render/Compose/CI readiness.
- `final_audit/TEST_EXECUTION_RESULTS.md` — commands, outputs, probes, unexecuted scope.
- `final_audit/PRE_SUBMISSION_CHECKLIST.md` — this checklist.
