# API Reference — JeevanVerse: Starr Claims Copilot

Base URL (local): `http://localhost:8000`  
All endpoints return JSON unless noted otherwise and include `X-Correlation-ID` in response headers.

## Authentication & RBAC
All protected endpoints require a signed session token issued by `POST /api/auth/login` (delivered via `Authorization: Bearer <token>` or the `jv_session` HttpOnly cookie). Actor identity, role (`officer`, `senior_reviewer`, `ops_manager`, `integration_admin`, `auditor`), and `tenant_id` are derived exclusively from the verified server-side session; client-supplied role or tenant headers are not accepted.

---

## 1. Health

### `GET /health/live`
Liveness probe.
- **Auth:** None
- **Response (`200`):** `{"status": "ok"}`

### `GET /health/ready`
Readiness probe; verifies database connectivity, private storage read/write, and queue/Redis reachability.
- **Auth:** None
- **Response (`200` / `503`):** `{"status": "ready|not_ready", "dependencies": {"database": ..., "storage": ..., "queue": ...}}`

---

## 2. Auth & Permissions

### `POST /api/auth/login`
Authenticates a user against PBKDF2-SHA256 password hashes, sets the `jv_session` HttpOnly cookie, and returns a signed Bearer token.
- **Body:** `{"username": "...", "password": "..."}`
- **Response (`200`):** `{"access_token", "token_type", "expires_in", "user_id", "username", "role", "tenant_id", "permissions"}`

### `POST /api/auth/logout`
Clears the `jv_session` cookie.

### `GET /api/auth/me`
Returns the current authenticated actor, role, tenant, and granted permission strings.
- **Roles:** Any valid role
- **Response (`200`):**
  ```json
  {
    "user_id": "usr-officer-1",
    "username": "claims.officer",
    "role": "officer",
    "tenant_id": "starr-default",
    "permissions": ["claims:read", "claims:create", "claims:decide", "fraud:review", "policies:read"]
  }
  ```

---

## 3. Claims & Documents

### `POST /api/claims`
Creates a claim, stores uploaded files in private object storage, and queues asynchronous processing.
- **Roles:** `officer`, `senior_reviewer`, `ops_manager`
- **Content-Type:** `multipart/form-data`
- **Form fields:**
  - `policy_number` (string, required)
  - `claim_type` (string, default `"inpatient"`)
  - `claim_number` (string, optional — auto-generated if omitted)
  - `files` (one or more `.pdf`, `.jpg`, `.jpeg`, `.png` files, max 20 MB each)
- **Response (`201`):** `ClaimSummary` object.

### `GET /api/claims`
Paginated, filterable claim queue scoped to the actor's tenant.
- **Roles:** Any valid role
- **Query params:** `status` (optional), `search` (optional — matches claim number, policy number, or patient name), `page` (int >= 1, default `1`), `page_size` (1..100, default `20`).
- **Response (`200`):** `{"items": [ClaimSummary], "total": int, "page": int, "page_size": int}`

### `GET /api/claims/{claim_id}`
Returns summary metadata for a single claim.
- **Roles:** Any valid role
- **Response (`200`):** `ClaimSummary` (`404` if not found).

### `GET /api/claims/{claim_id}/documents`
Lists uploaded documents and rendered/classified pages with raw OCR text.
- **Roles:** Any valid role
- **Response (`200`):** `[{"id", "filename", "content_type", "size_bytes", "sha256", "pages": [{"id", "page_number", "classification", "classification_confidence", "raw_ocr_text"}]}]`

### `GET /api/documents/{document_id}/pages/{page_number}`
Streams the rendered PNG image of a specific document page (tenant-scoped).
- **Roles:** Any valid role
- **Response (`200`):** Binary `image/png` (`404` if not found).

### `GET /api/claims/{claim_id}/fields`
Lists extracted structured fields (`patient_name`, `admission_date`, `discharge_date`, `diagnosis`, `total_billed`) with confidence and evidence pointers.
- **Roles:** Any valid role
- **Response (`200`):** `[ExtractedFieldOut]`

### `POST /api/claims/{claim_id}/process`
Enqueues a new processing job for an existing claim.
- **Roles:** `officer`, `senior_reviewer`
- **Response (`200`):** `{"job_id": "...", "status": "queued"}`

### `GET /api/jobs/{job_id}`
Returns asynchronous processing job status and current stage.
- **Roles:** Any valid role
- **Response (`200`):** `{"id", "claim_id", "status", "current_stage", "error_message", "retry_count"}`

---

## 4. Adjudication, Decisions & Fraud

### `GET /api/claims/{claim_id}/adjudication`
Returns the latest deterministic adjudication run, policy clauses, LLM reasoning output, and line-item calculation traces.
- **Roles:** Any valid role
- **Response (`200`):** `AdjudicationOut` or `null` if not yet adjudicated.

### `POST /api/claims/{claim_id}/decision`
Records an officer decision or override with a mandatory reason, emits an immutable audit event, and optionally pushes the decision to the SOAP core.
- **Roles:** `officer`, `senior_reviewer` (`403` for `auditor`, `ops_manager`, `integration_admin`)
- **Body:**
  ```json
  {
    "decision": "approve|partial|reject|query",
    "payable_amount": 51300.00,
    "reason": "Verified against discharge summary and bill",
    "push_to_soap": true
  }
  ```
- **Response (`200`):** Updated `ClaimSummary`.

### `GET /api/claims/{claim_id}/fraud`
Lists fraud and quality signals detected for the claim.
- **Roles:** Any valid role
- **Response (`200`):** `[FraudSignalOut]`

### `POST /api/claims/{claim_id}/fraud/{signal_id}/review`
Marks a fraud signal as `reviewed`, `false_positive`, or `escalated` with a mandatory reason and emits an audit event without erasing the original signal.
- **Roles:** `officer`, `senior_reviewer`
- **Body:** `{"status": "reviewed|false_positive|escalated", "reason": "..."}`
- **Response (`200`):** `{"id", "status", "review_reason"}`

---

## 5. Policies

### `GET /api/policies`
Returns all parsed, versioned policy clauses across `FAMILY`, `SENIOR`, and `SMART` plans.
- **Roles:** Any valid role
- **Response (`200`):** `[{"id", "plan_code", "policy_name", "uin", "version", "page_number", "clause_id", "section_heading", "text"}]`

---

## 6. Operations Metrics & Audit

### `GET /api/metrics/operations`
Returns tenant-scoped aggregate counts by claim status, proposed decision, and fraud signal type.
- **Roles:** Any valid role
- **Response (`200`):** `{"total_claims", "by_status": {...}, "by_decision": {...}, "by_fraud_signal": {...}}`

### `GET /api/claims/{claim_id}/audit`
Returns the chronological, append-only audit trail for a specific claim.
- **Roles:** Any valid role
- **Response (`200`):** `[{"id", "event_type", "actor_id", "actor_role", "correlation_id", "payload", "created_at"}]`

### `GET /api/audit`
Returns the global tenant-scoped immutable audit log (most recent first).
- **Roles:** `auditor`, `ops_manager`, `senior_reviewer` (`403` for `officer`, `integration_admin`)
- **Query params:** `event_type` (optional), `limit` (1..200, default `50`).
- **Response (`200`):** `[{"id", "claim_id", "event_type", "actor_id", "actor_role", "correlation_id", "payload", "created_at"}]`

---

## 7. SOAP Core Integration

### `GET /api/integrations/soap/health`
Performs a SOAP `Login` session check against the configured endpoint and reports `Connected`, `Disconnected`, or `Unconfigured`.
- **Roles:** `integration_admin`, `ops_manager`, `auditor`
- **Response (`200`):** `{"status": "Connected|Disconnected|Unconfigured", "endpoint": "...", "last_delivery_status": "..."}`

### `GET /api/integrations/soap/deliveries`
Lists recent SOAP decision delivery attempts and their reconciliation/reference status.
- **Roles:** `integration_admin`, `ops_manager`, `auditor` (`403` for `officer`, `senior_reviewer`)
- **Response (`200`):** `[{"id", "claim_id", "request_id", "decision", "payable_amount", "status", "reference_number", "attempts", "last_error", "updated_at"}]`

### `POST /api/integrations/soap/deliveries/{delivery_id}/retry`
Retries a SOAP delivery using its original idempotent `request_id` and records an audit event.
- **Roles:** `integration_admin` only
- **Response (`200`):** `{"id", "status", "reference_number"}`

---

## 8. Competition Evaluation Hook

Feature-flagged by `ENABLE_EVAL_ENDPOINT=true`.

### `POST /api/eval/claims`
Downloads remote claim files (when `network=true`, with SSRF protection) and queues the claim for processing.
- **Body:**
  ```json
  {
    "claim_id": "CLM001",
    "policy_number": "STH2400074",
    "files": ["https://example.com/scan_01.pdf"],
    "network": true
  }
  ```
- **Response (`200`):** `{"status_url": "http://.../api/eval/claims/CLM001/status"}`

### `GET /api/eval/claims/{claim_id}/status`
Returns evaluation status and normalized result when `ready`.
- **Response (`200`):**
  ```json
  {
    "status": "queued|processing|ready|failed",
    "result": {
      "decision": "approve|partial|reject|query",
      "claim_type": "inpatient|daycare",
      "payable_amount": 51300.0,
      "fields": {
        "patient_name": "Geeta Menon",
        "admission_date": "2026-11-21",
        "discharge_date": "2026-11-27",
        "diagnosis": "Dengue fever",
        "total_billed": 51950.0
      },
      "fraud_flags": []
    }
  }
  ```
