# SOAP Core Integration Audit — Starr Health Core v1

Audit date: 2026-12-24 · Baseline `498e9d7` · Verification level: **mocked/unit tests + code inspection only**. No live SOAP sandbox call was made; live sandbox status is **UNVERIFIED/BLOCKED** for this audit.

**Verdict:** The adapter implements the documented SOAP 1.1 operations and passes mocked tests for header/auth, session refresh, retry/reconciliation and idempotent request IDs. It is **not ready for production/live core** due to XML injection risk, weak response validation (empty/invalid responses accepted as success), missing durable/session/audit/reconciliation orchestration, and committed/default credentials.

---

## 1. Contract mapping (`docs/soap-contract.md`)

| Contract element | Adapter implementation | Verification |
|---|---|---|
| SOAP 1.1 endpoint POST, `text/xml; charset=utf-8`, `SOAPAction: "<namespace>/<op>"` | `soap_client.py:62-70,96-106` | Mocked `test_envelope_headers_and_auth` passed |
| `Login(Username, Password) -> SessionToken, ExpiresInSeconds` | `_ensure_session` lines 108–132 | Mocked pass; no live test |
| Session expiry 300 s / 25 calls refresh | lines 110–117 (`_session_expires_at` = max(30, expires-20), `_session_calls < 23`), refresh on `SESSION_EXPIRED` | Mocked `test_session_expiry_auto_renewal` passed |
| `GetPolicy` fields (Plan, MemberName, Age, Gender, DOB, SumInsured, FirstPolicyStartDate) | `get_policy` lines 151–168 | Mocked parse test passed |
| `SubmitClaimDecision(SessionToken, ClaimId, Decision, PayableAmount, Remarks, RequestId) -> ReferenceNumber, Status` | `submit_claim_decision` lines 170–205 | Mocked idempotent duplicate test passed; validation gaps below |
| `GetClaimStatus -> Status, ReferenceNumber, PayableAmount` | `get_claim_status` lines 207–220 | Mocked reconciliation test passed |
| Faults `SESSION_EXPIRED`, `SYSTEM_BUSY`, `POLICY_NOT_FOUND`, `INVALID_REQUEST` | `_parse_fault_or_root` lines 72–87 | Code inspected; only SESSION_EXPIRED exercised via mock |
| Timeout -> `GetClaimStatus` reconciliation before replay | `submit_claim_decision` lines 197–205; retry loop 134–149 | Mocked `test_timeout_retry_and_reconciliation` passed |
| Never log session tokens | `logging.py:8-13` redacts `SessionToken>` and JSON `session_token`/`password` | Code inspected; no live log test |
| Sandbox integration tests + deterministic mock for CI | `test_soap_client.py`, `test_soap_full_verification.py` use mocked httpx/AsyncMock | Mock tests pass; no sandbox/live test |

---

## 2. Tests executed (mocked only)

`python -m pytest -q -p no:cacheprovider` in `backend/` with isolated temp DB/storage: **14 passed** total, including the following SOAP tests:

| Test file / case | What it verifies | Result |
|---|---|---|
| `tests/test_soap_client.py::test_soap_session_refresh_and_get_policy` | Login, GetPolicy mocked parse, plan/member/sum insured | PASS |
| `tests/test_soap_full_verification.py::test_envelope_headers_and_auth` | Envelope, headers, SOAPAction, login then status, session token in body | PASS |
| `tests/test_soap_full_verification.py::test_session_expiry_auto_renewal` | `SESSION_EXPIRED` triggers re-login and re-call | PASS |
| `tests/test_soap_full_verification.py::test_timeout_retry_and_reconciliation` | Repeated timeouts then `GetClaimStatus` reconciliation | PASS |
| `tests/test_soap_full_verification.py::test_idempotent_duplicate_submission_same_request_id` | Same `RequestId` returns same reference (mock server logic) | PASS |

Additional isolated probe (no network): captured `submit_claim_decision` XML built for remarks `A & B <ok>` and attempted `ElementTree.fromstring` on the resulting envelope → **`UNESCAPED_XML True`**, `ParseError: not well-formed (invalid token): line 1, column 269`. Separately, a mocked empty `<root/>` response returned `EMPTY_RESPONSE_ACCEPTED True`, `status="SUBMITTED"`, `reference_number=""` with no error.

---

## 3. Findings

### P0-02 (SOAP scope) — Committed sandbox credentials and default credentials
- **Severity:** P0 · **Affected:** SEC.4, M6, DEP
- **Location:** `docs/soap-contract.md:12-15`; `backend/app/core/config.py:46-54`; `backend/tests/test_soap_client.py:14-18`; `backend/tests/test_soap_full_verification.py` constructors.
- **Observed:** Tracked docs include sandbox credentials; config falls back to default username/password; tests repeat credentials. Values are intentionally not printed in this report.
- **Why it matters:** Unauthorised sandbox/core access, credential reuse in production, leakage already in git history.
- **Reproduction:** Direct file read and `git ls-files`; no live call.
- **Correction:** Rotate with organiser, remove from docs/tests/history, load from secret manager/env, fail closed if missing, add secret scanning.

### P1-02 — XML injection and weak business response validation
- **Severity:** P1 · **Affected:** M6.1, M6.5, SEC.5
- **Location:** `backend/app/services/core_adapter/soap_client.py:62-70,108-128,151-168,170-205,207-220`
- **Observed behaviour:**
  - All values interpolated into XML without escaping: `username`, `password`, `policy_number`, `session_token`, `claim_id`, `decision`, `remarks`, `request_id`. Probe confirmed remarks containing `&`/`<` make malformed XML.
  - Response parsing only locates tags by local name; `submit_claim_decision` defaults missing `ReferenceNumber` to `""` and `Status` to `"SUBMITTED"`, so an empty/valid-but-unrelated HTTP 200 envelope is treated as a successful submission. `get_claim_status` defaults to `UNKNOWN`; `get_policy` defaults plan `SMART`, age `0`, `SumInsured=0`, empty start date — which the worker then feeds into adjudication defaults.
  - `_post_soap` only treats `status_code >= 500` as retryable error; other 4xx/3xx are parsed for faults/root without explicit non-2xx validation. No validation of decision/status enums, amount numeric/scale, or response root operation.
  - XML parsing uses stdlib `ElementTree` (no entity-expansion hardening if untrusted XML from core could be hostile).
- **Why it matters:** Legitimate remarks/reasons with XML special characters fail; malicious input can inject elements; malformed/empty responses falsely mark deliveries successful; default policy values silently skip coverage checks (see P0-05).
- **Reproduction evidence:** Probe outputs quoted in §2; code lines cited; all existing tests use well-formed XML with all fields.
- **Recommended correction:** Construct requests via XML library/zeep (or escape with `xml.sax.saxutils.escape` for text and reject invalid XML chars), verify response operation/required fields/status enums/numeric amounts/non-empty reference, reject empty/malformed 200, handle all non-2xx explicitly, use hardened parser, add adversarial tests.

### P1-03 — Operational gaps: session not shared, sync blocking push, no initial audit, no scheduled reconciliation
- **Severity:** P1 · **Affected:** M6.2, M6.4, M6.5, G2.3, M5.5
- **Location:** `backend/app/api/claims.py:415-445`; `backend/app/api/metrics.py:122-139,172-220`; `backend/app/workers/processor.py:126-137`; `soap_client.py:57-60,102-106,197-205`
- **Observed behaviour:**
  - `StarrSoapClient()` is created per request in `submit_officer_decision`, `retry_soap_delivery`, `soap_health`, and `process_claim_pipeline`; its token/expiry/call-count cache dies with the request, so the session is not reused across API calls and each call logs in again.
  - `await StarrSoapClient().submit_claim_decision(...)` runs inside the officer decision HTTP request; slow core blocks response (docs note 2–6 s latency).
  - `SoapDelivery` is added and committed only after the awaited call; a crash/timeout before commit loses durable pending state. `request_id` is generated fresh per officer decision (`claim_number + 8 hex`), so re-submitting a decision creates a new idempotency key instead of replaying the original, while admin retry reuses the stored key.
  - No audit event for initial submission (only retry emits `soap_delivery_retry`), no delivery attempt history, no correlation ID carried into SOAP payload/headers.
  - No scheduled status reconciliation loop; reconciliation only runs inside `submit_claim_decision` exception path; no local-vs-core mismatch flag; status is only refreshed on manual retry.
  - `/api/integrations/soap/health` is unauthenticated, performs a live `Login(force_refresh=True)`, and returns raw `str(exc)` and endpoint.
- **Why it matters:** Session expiry handling does not provide cross-request efficiency/control; API latency/availability coupled to core; crash can lose pending delivery; duplicate decisions may double-submit; auditors lack complete delivery lineage; health endpoint can leak internals and be abused to hit core.
- **Reproduction evidence:** Code inspection; no live SDK/network call. DB query shows one delivery row and audit events lack initial submit event.
- **Recommended correction:** Shared adapter service/session cache with token protection and expiry/call limits; create durable pending delivery + audit event before async worker send; stable request ID per claim decision/attempt; store attempt history; scheduled polling/reconciliation job with mismatch status; auth/limit health endpoint; carry correlation ID.

### P1-04 (SOAP-adjacent) — Policy lookup failure degrades silently
- **Severity:** P1 (combined with P0-05) · **Affected:** M3.4, M3.9, M6
- **Location:** `backend/app/workers/processor.py:126-137,221-242`
- **Observed:** Any `GetPolicy` exception is logged and swallowed; `policy_info` stays `None`; pipeline uses `SMART`/500000 defaults with `first_policy_start_date=None`, skipping waiting periods. Missing policy response fields default in adapter too.
- **Why it matters:** Core outage silently changes adjudication outcome.
- **Correction:** Fail to review/query, persist integration status/audit, retry policy lookup, require complete policy fields.

### P2 — Error/health/info exposure and observability
- **Location:** `metrics.py:122-139`; `soap_client.py:72-87`; `logging.py:8-33`
- **Observed:** Health returns raw exception text/endpoint unauthenticated; fault parsing maps unknown faults to non-retryable `SOAP_FAULT` and only checks `faultstring`/`Fault` text case-insensitively; no retry-attempt logging/metrics; no session expiry/call count metrics; request/response metadata not persisted/redacted beyond delivery fields.
- **Correction:** Structured sanitized errors, auth health, metrics for attempts/latency/faults/session renewals, redacted SOAP metadata persistence.

---

## 4. Live verification checklist (BLOCKED — must be run before claiming SOAP readiness)

Do not mark SOAP integration verified until all are executed against the approved sandbox with synthetic data and results archived (secrets omitted):

1. `Login` success/failure and session expiry/refresh after 300 s or 25 calls, using shared/cached adapter instance.
2. `GetPolicy` for each plan (`SMART`, `FAMILY`, `SENIOR`) plus `POLICY_NOT_FOUND` and malformed response handling.
3. `SubmitClaimDecision` for all decisions, including remarks with `&`, `<`, quotes, Unicode; verify escaped XML accepted and core response validated.
4. `SYSTEM_BUSY` retry/backoff/jitter and exhaustion; timeout reconciliation via `GetClaimStatus`; no blind replay with new `RequestId`.
5. Duplicate `RequestId` returns same reference; officer resubmission uses stable idempotency semantics.
6. Response mismatch/empty/HTTP 4xx/5xx handling; verify no false `SUBMITTED`/empty reference.
7. Delivery persisted pending before send; crash/restart recovery; initial and retry audit events with correlation ID.
8. Health endpoint auth and error sanitization; no credentials/tokens in logs.

**Conclusion:** Mocked adapter behavior is partly verified (session refresh/retry/idempotency/reconciliation tests pass), but SOAP integration is **NOT LIVE-VERIFIED** and blocked by P1-02/P1-03/P0-02.
