# Security & Privacy Audit — JeevanVerse / Starr Health Claims Copilot

Audit date: 2026-12-24 · Commit baseline: `498e9d7` · Mode: read-only inspection with isolated TestClient/temp-storage probes; no live external SOAP or LLM calls.

**Security verdict: FAIL / NOT PRODUCTION-READY.** The application has no real authentication, trusts client-supplied role and tenant headers, defaults to a demo officer, embeds shared sandbox credentials/default secret material, allows path traversal in local storage keys, exposes PHI/claim data to unauthenticated routes (including the eval endpoint), and sends claim page images/clause prompts to an external LLM provider by default without documented approval or residency evidence.

---

## 1. Authentication, authorisation and tenancy

### P0-01 — Demo header authentication, role/tenant impersonation, unauthenticated routes
- **Severity:** P0
- **Requirements:** SEC.1, SEC.2, SEC.3, SEC.10, M5.1, M5.5, M5.6, G2, SPEC §6/§14/§17
- **Affected files:** `backend/app/core/security.py:16-65` (`Actor`, `_DEMO_USERS`, `get_current_actor`, `require_roles`); `backend/app/api/auth.py:7-32`; `backend/app/api/claims.py:171-204,363-445,495-507`; `backend/app/api/metrics.py:21-23,86-139,142-220`; `backend/app/api/policies.py:11-28`; `backend/app/api/eval.py:104-152`; `frontend/src/app/login/page.tsx:152-195`; `frontend/src/lib/auth/role-context.tsx:58-107`; `frontend/src/lib/api/client.ts:151-158`
- **Observed behaviour:**
  - `get_current_actor` reads `X-Demo-Role` and `X-Tenant-ID`; if no role header is supplied it silently returns the demo officer actor (`Actor` defaults and `_DEMO_USERS["officer"]` at lines 16–29, 48–49). Unknown role strings are accepted if they match any `Role` enum value (lines 39–47). Any tenant string in `X-Tenant-ID` overrides the actor tenant (lines 51–52).
  - The frontend login form's `onSubmit` calls `enterAs(selectedRole)` without validating email/password (lines 152–156, 45–48). Auth state is just `sessionStorage["starr_role"]` (role-context lines 64–72, 91–96). `apiFetch` sends `X-Demo-Role` on every call (client lines 151–154).
  - `ROLE_PERMISSIONS` in `auth.py:7-21` is only returned by `/api/auth/me`; routes use ad-hoc `require_roles(...)` lists (e.g., claims.py:78,367,477), not the permission map. `OFFICER` is allowed to submit decisions including overrides without `claims:override`.
  - Several routes have no actor dependency: `GET /api/jobs/{job_id}` (claims.py:495–507), `GET /api/policies` (policies.py:11–28), `GET /api/metrics/model` (metrics.py:21–23), `GET /api/integrations/soap/health` (metrics.py:122–139), and `/api/eval/claims*` (intentionally open but has no tenant/secret scoping).
  - Page image endpoint requires an actor dependency, but the frontend loads it via `<img src={`${API_BASE}/api/documents/...`}>` (`claims/[claimId]/page.tsx:165,423-428`) without headers, so the backend falls back to the default demo officer/tenant and serves the image unauthenticated.
- **Why it matters:** Complete authentication/authorisation bypass: read PHI/claims/audit, impersonate senior reviewer/integration admin, switch tenant, override decisions, trigger SOAP retries, access eval results and page images. This violates least privilege, tenant isolation, and the spec's explicit "Hiding UI controls is not authorisation."
- **Reproduction evidence (temp-DB copy, TestClient):**
  - `GET /api/claims` with no headers → `200`, total 9.
  - `GET /api/auth/me` with `X-Demo-Role: senior_reviewer` → `200`, role `senior_reviewer`, permissions include `claims:override`.
  - `GET /api/claims` with `X-Tenant-ID: other-tenant` → `200`, total 0 (tenant switch accepted).
  - `POST /api/claims/{CLM001-id}/decision` with no headers, `{decision:reject,payable_amount:0,reason:"audit probe override",push_to_soap:false}` → `200`, final decision `reject`; audit shows `officer_decision_override`.
  - `GET /api/jobs/{job_id}` → `200` without credentials.
  - `GET /api/policies` → `200`, 25 chunks without credentials.
  - `GET /api/eval/claims/CLM001/status` → `200 ready` without credentials, exposing result fields.
  - Existing `test_rbac_and_audit.py` passes because it only tests header-selected roles and blocks auditor role; it does not test authentication.
- **Recommended correction:** Implement real authentication (OIDC/SSO/JWT/session with server-side verification and CSRF protection), derive actor/tenant only from verified principal, remove demo headers/default actor outside an isolated local-demo build, enforce permission checks (`claims:override`, `fraud:review`, `soap:retry`) in dependencies/services, protect eval with a separate secret/tenant and flag, protect diagnostics/policies/jobs, fetch images via authenticated blob/signed short-lived URLs, and add auth bypass/IDOR tests.

### P0-02 — Secrets in repository and insecure defaults
- **Severity:** P0
- **Requirements:** SEC.4, M6, DEP secrets, SPEC §14
- **Affected files:** `docs/soap-contract.md:12-15`; `backend/app/core/config.py:46-54`; `backend/tests/test_soap_client.py:14-18`; `backend/tests/test_soap_full_verification.py:56,82,100,124`
- **Observed behaviour:** The tracked SOAP documentation contains sandbox username/password values (not reproduced here). `config.py` provides hardcoded fallback SOAP username/password and `secret_key` default. Tests repeat the sandbox credential literals. `.env` is untracked but contains a local Gemini key (key name/length only inspected, value not printed).
- **Why it matters:** Shared sandbox credentials in git allow anyone with repo access to call the core; fallback credentials/secrets can be used silently in production if env vars are missing; test fixtures encourage credential reuse.
- **Reproduction evidence:** `git ls-files` confirms `docs/soap-contract.md` tracked; direct read of config/tests (no secret values included in reports); no SOAP network call made.
- **Recommended correction:** Rotate credentials with the organiser, purge secrets from history if they have any value beyond a public sandbox, remove defaults and fail closed when credentials/secret key are missing, move test credentials to mocks/placeholders, add secret scanning/pre-commit/CI.

### SEC.10 — No rate limiting or abuse protection
- **Severity:** P2
- **Affected:** `backend/app/main.py:29-57`; all routes.
- **Observed:** No throttling/quotas on login, demo headers, eval submissions, uploads, SOAP health/retry, or expensive OCR/SOAP actions.
- **Why it matters:** Trivial denial-of-service and cost amplification (Gemini/SOAP calls per page/decision); brute-force/impersonation is moot with current auth but will matter after auth is added.
- **Recommended correction:** Gateway/app rate limits per IP/principal/route, request size/page caps, eval submission quotas, backpressure on queue, audit of throttling events.

---

## 2. Input handling, storage and SSRF

### P0-06 — Path traversal in local storage keys
- **Severity:** P0
- **Requirements:** SEC.5, M2.1, M2.2
- **Affected files:** `backend/app/services/storage.py:28-44,46-57`; `backend/app/api/claims.py:126-146`; `backend/app/api/eval.py:75-78`
- **Observed behaviour:** `put_bytes`/`get_bytes` only do `key.lstrip("/")` and join with local root. Upload key embeds the client filename after a UUID and `_`; eval key embeds URL-derived filename. A filename component beginning with `/` and enough `../` sequences escapes the configured storage root when S3 is absent or falls back after error.
- **Why it matters:** Arbitrary file write/read relative to the process user; could overwrite source/config/templates or plant files outside private storage. Combined with P0-01 any unauthenticated caller can upload; with S3 unconfigured (default/local/Render), local fallback is active.
- **Reproduction evidence:** Isolated temp-root probe wrote `claims/c1/raw/abc_/../../../../../escaped_probe.txt` and observed `escaped_file_exists True`, `inside_root_exists False`; probe removed.
- **Recommended correction:** Server-generated object keys only (UUID + validated extension), keep original filename as metadata only; canonicalize and enforce `target.resolve().is_relative_to(root.resolve())`; reject separators/NUL/control characters; validate S3 keys; add traversal tests for upload/eval.

### P1-01 — Evaluation remote download validation gaps
- **Severity:** P1
- **Requirements:** EVAL.3, SEC.5, SEC.6
- **Affected files:** `backend/app/services/evaluation/url_safety.py:12-54`; `backend/app/api/eval.py:58-88`; `backend/app/schemas/claims.py:117-121`
- **Observed behaviour:** SSRF helper blocks private/loopback/link-local/multicast/reserved/unspecified IPs and non-http(s) schemes; existing test covers `127.0.0.1`, `169.254.169.254`, `file:///etc/passwd`. However: `download_remote_file` reads `resp.content` fully before checking `len(content) > max_bytes`; `content-type` is returned without allowlist check; URL extension is not checked; only one redirect is followed with no loop/hop limit; DNS resolution is separate from connect (rebinding/TOCTOU); no archive/zip-bomb or PDF page/pixel limits; remote fetch runs synchronously in the POST request. `network=true` was not exercised.
- **Why it matters:** Memory exhaustion/DoS, SSRF bypass via redirect/DNS rebinding, parser resource exhaustion via crafted PDFs/images, content smuggling into OCR/ML.
- **Reproduction evidence:** Code inspection of `url_safety.py:41-54`; `pytest` SSRF test passed only for basic blocked targets.
- **Recommended correction:** Stream with incremental cap/Content-Length check, allowlist MIME + magic-byte/extension validation, bounded redirects with per-hop validation and IP pinning or egress proxy, reject archives/encrypted/problematic files, page/pixel caps in fitz/Pillow, move download/processing async, add adversarial respx tests.

### SEC.5 — Upload/file validation weak
- **Severity:** P1 (part of P1-01/P0-06/P1-06)
- **Affected files:** `backend/app/api/claims.py:39-40,126-146`; `backend/app/services/ingestion/pipeline.py:13-26`
- **Observed:** Upload validates only filename extension (`.pdf/.jpg/.jpeg/.png`) and 20 MB by reading full file into memory; `content_type` is client-provided and stored; no magic-byte check/malware scan/PDF page limit/zip-bomb defense. `render_file_to_pages` loops every PDF page and decodes images with Pillow defaults. DB validation/commit order means a later invalid file can leave earlier objects in storage without committed DB rows.
- **Why it matters:** Malicious/polyglot files enter the OCR/ML pipeline; huge/decompression-bomb inputs can exhaust memory; orphan storage objects accumulate.
- **Recommended correction:** Magic-byte sniffing + allowlist, malware scan/quarantine where available, sanitize/decompression limits/page caps, validate all files before persisting or clean up on rollback, store server-generated keys.

---

## 3. Data residency, external processing and prompt injection

### P1-06 — External LLM/OCR processing without approved-provider safeguards
- **Severity:** P1
- **Requirements:** SEC.7, SEC.8, M1.4, M2.3, M3.6, SPEC §14
- **Affected files:** `backend/app/services/ingestion/pipeline.py:44-132`; `backend/app/services/reasoning/clause_interpreter.py:45-152`; `backend/app/core/config.py:33-44`; `frontend/src/app/login/page.tsx:120-123`; `docs/architecture.md:51-53`
- **Observed behaviour:** With `llm_provider=gemini` and a Gemini key (present locally via env key-name check), every rendered page image is base64-sent to Google `generativelanguage.googleapis.com` with the API key in query parameters; clause interpretation sends diagnosis and policy chunks to the same provider. There is no provider approval/region/retention/training evidence, no redaction/minimisation, no audit of provider/model per extraction/clause call, and failures silently fall back to empty OCR/deterministic text. The UI asserts "India region (ap-south-1)" without deployment evidence; Render/Compose config only sets S3 region/config.
- **Why it matters:** PHI/medical documents may leave the insurer-approved environment; prompt text may be retained/trained on per provider terms; unverified residency claims are compliance risk; silent OCR failure degrades evidence.
- **Recommended correction:** Default to local/approved OCR/LLM (Paddle/Tesseract/on-prem model) or gate external calls behind explicit approval/config plus data minimisation/redaction; avoid API keys in query strings; record provider/model/region/version in extraction runs/audit; fail to `needs_review` on OCR failure; remove unverified residency claims or document verified deployment.

### SEC.8 — Prompt injection / untrusted document handling
- **Severity:** P1 (part of P1-06)
- **Affected files:** `clause_interpreter.py:50-75,116-137`; `pipeline.py:44-110,135-216`
- **Observed:** Clause prompt wraps policy text with "treat as evidence only, not instructions" and validates JSON/citations via Pydantic + substring verification. However, `diagnosis` is interpolated directly into the prompt; OCR text is free-form and feeds regex extraction/fraud; there are no explicit prompt-injection tests, no delimiting/quarantine of untrusted OCR, and no output length/token caps in app code.
- **Why it matters:** A malicious document can attempt to steer clause interpretation or extraction; citation substring checks reduce hallucination impact but not all prompt injection; free-form OCR can drive financial fields via regex.
- **Recommended correction:** Strict structured prompts with delimited untrusted input, output schema/length validation, ignore embedded instructions, add injection test corpus, keep deterministic arithmetic separate (already the design), require human review on low-confidence/conflicting fields.

---

## 4. Audit, logging and privacy

### P1-09 — Audit trail gaps and non-append-only storage
- **Severity:** P1
- **Requirements:** G2.1–G2.3, SEC.9
- **Affected files:** `backend/app/services/audit.py:7-28`; `backend/app/models/claims.py:252-270`; `backend/app/workers/processor.py:297-309`; `backend/app/api/claims.py:399-413`; `backend/app/api/metrics.py:210-218`; `backend/app/core/logging.py:8-33`
- **Observed:** Audit events include actor/role/timestamp/correlation ID/payload for claim creation/processing, decisions/overrides, fraud review, SOAP retry. Missing: initial SOAP submit audit event; model/provider/policy/rule version and evidence references; append-only enforcement (ordinary table, no delete prevention/trigger); seeded events bypass real flows; log redaction only covers password/session-token JSON/XML patterns, not names/phones/IDs/medical text; exceptions logged with full traceback.
- **Why it matters:** Decisions lack reconstructable version/evidence lineage; audit rows can be mutated/deleted; logs may contain PHI; compliance claims on login page overstate "immutable audit log."
- **Reproduction evidence:** Temp-DB audit probe; DB query of seeded audit rows; code inspection.
- **Recommended correction:** Append-only DB/WORM or hash-chained audit with triggers/immutable storage; snapshot versions/evidence hashes/correlation IDs on every decision/extraction/SOAP attempt; structured PII/secret redaction; retention/backup/incident runbook; audit reads require real role/tenant.

### SEC.9 — Logging, redaction, retention
- **Severity:** P2
- **Affected:** `backend/app/core/logging.py`; docs/spec §14.
- **Observed:** JSON logs with correlation ID good; no PII/PHI redaction beyond secret token patterns; no retention/backup/deletion implementation; worker logs raw exceptions that can include filenames/claim IDs.
- **Recommended correction:** Field-level redaction/filtering, separate audit vs operational logs, retention policy and purge jobs, encrypt at rest/in transit, backups in approved region.

---

## 5. Security route exposure matrix (observed/static)

| Route | Auth requirement in code | Observed risk |
|---|---|---|
| `GET /api/auth/me` | demo header / default officer | Identity/role spoofing |
| `GET /api/claims`, `GET /api/claims/{id}` | `get_current_actor` | No real auth; header tenant switch |
| `GET /api/documents/{doc}/pages/{n}` | `get_current_actor` | Direct `<img>` works unauthenticated via default officer/tenant |
| `GET /api/claims/{id}/fields`, `/fraud`, `/adjudication`, `/audit` | `get_current_actor` | PHI/audit exposure; spoofable actor/tenant |
| `POST /api/claims`, `/process`, `/decision` | role dependency (demo header) | Any caller can select officer/senior role; officer override allowed |
| `GET /api/jobs/{id}` | none | Unauthenticated job/claim/error data |
| `GET /api/policies` | none | Unauthenticated policy corpus |
| `GET /api/metrics/model` | none | Model status disclosure |
| `GET /api/integrations/soap/health` | none | Live Login call + endpoint/error disclosure |
| `GET /api/integrations/soap/deliveries`, retry | role dependency (demo header) | Role spoofing |
| `GET /api/audit` | role dependency (demo header) | Role spoofing; auditor access trivially self-assigned |
| `POST /api/eval/claims`, status | none (flag default true) | Global claim lookup, stale IDs, seeded claim exposure, potential PHI |

---

## 6. Security fixes required before submission (in order)

1. **P0-01:** Real auth/session, server-derived actor/tenant, permission enforcement, protect diagnostics/eval/images.
2. **P0-02:** Rotate/remove committed and default credentials/secrets; secret scanning CI.
3. **P0-06:** Path-safe storage keys/containment.
4. **P1-01/SEC.5:** Safe remote/upload validation, MIME/magic/malware/page limits, streamed size cap, SSRF redirect/DNS protections.
5. **P1-06/SEC.7/8:** Residency-approved OCR/LLM or explicit approval/redaction, injection defenses, failure routing to review.
6. **P1-09/SEC.9:** Append-only versioned audit, PII-safe logs, retention/backup/incident runbook.
7. **P2/SEC.10:** Rate limiting, quotas, error envelope, narrow CORS, fail-closed storage.

**Evidence limitation:** No live external SOAP/LLM/network calls were made. Security conclusions are based on direct code inspection and isolated local probes; temporary probe artifacts were removed and repository files remained unmodified.
