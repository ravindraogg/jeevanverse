# Architecture — JeevanVerse: Starr Health Claims Copilot

## 1. System Diagram

```mermaid
flowchart TD
  UI[Next.js Officer Workbench] -->|Bearer / HttpOnly Cookie| API[FastAPI Backend]
  EVAL_CALLER[Competition Evaluator] -->|POST /api/eval/claims| API
  API --> DB[(PostgreSQL / SQLite)]
  API --> OBJ[(Private S3 / MinIO Storage)]
  API --> Q[Redis Broker]
  Q --> W[Celery Worker]
  W --> OCR[PDF Text / OCR & V2 Page Classifier]
  OCR --> EXT[Structured Extraction & BBox Provenance]
  EXT --> FRAUD[Tenant-Scoped Fraud & Similarity Detector]
  EXT --> RULES[Deterministic Decimal Adjudication Engine]
  FRAUD --> RULES
  RULES --> DB
  API -->|Durable Outbox| SW[SOAP Delivery Worker]
  SW -->|SOAP 1.1 + GetClaimStatus| CORE[Starr Health Core v1]
  API --> AUDIT[Hash-Chained Audit Events]
  W --> AUDIT
  SW --> AUDIT
```

---

## 2. Data Model

All tables are managed via Alembic migrations (`0001_baseline_schema` through `0003_m7_daycare_network_rules`) in `backend/alembic/versions/`:

| Table | Purpose & Key Columns |
|---|---|
| `users` | Server-side RBAC identities (`id`, `tenant_id`, `username`, PBKDF2-SHA256 `password_hash`, `role`, `active`). |
| `claims` | Core claim record (`id`, `claim_number`, `tenant_id`, `eval_claim_id`, `eval_request_hash`, `bill_fingerprint`, `policy_number`, `plan_code`, `claim_type`, `is_network_hospital`, `policy_rule_version`, `network_updated_by/at/reason`, `status`, `proposed_decision`, `final_decision`, `payable_amount`, `soap_status`, `soap_reference`). |
| `documents` & `document_pages` | Uploaded files with server-generated UUID `storage_key`, `sha256`, per-page classification, `raw_ocr_text`, and `ocr_blocks_json`. |
| `processing_jobs` | Durable job state (`idempotency_key`, `status`, `current_stage`, `retry_count`, `max_retries`, `replay_count`, `stage_timings_json`, `next_attempt_at`, `dead_lettered_at`). |
| `extracted_fields` & `line_items` | Extracted claim fields and bill line items with `document_id`, `page_number`, `bbox_json`, `ocr_block_index`, `confidence`, and `extraction_method`. |
| `fraud_signals` | Tenant-scoped duplicate/mismatch/near-duplicate review signals with preserved `status`, `review_reason`, `reviewed_by`, `reviewed_at`. |
| `policy_chunks` | Indexed policy clauses (`plan_code`, `version`, `page_number`, `clause_id`, `text`, `content_hash`). |
| `adjudication_runs` & `adjudication_line_results` | Immutable calculation snapshots (`policy_version`, `rule_version`, `decision`, `total_billed`, `eligible_amount`, `total_deductions`, `payable_amount`, `copay_breakdown_json`, per-line deductions, `reason_codes`, `rule_ids`, `calculation_trace`). |
| `officer_actions` | Officer decision/override history (`actor_id`, `actor_role`, `prior_decision`, `new_decision`, `is_override`, `reason`). |
| `soap_deliveries` | Durable SOAP outbox (`request_id` idempotency key, `decision`, `payable_amount`, `status`, `reference_number`, `attempts`, `next_retry_at`, `reconciled_at`). |
| `audit_events` | Tamper-evident hash-chained audit log (`prev_hash`, `event_hash`, `correlation_id`, `payload_json`). |

---

## 3. Key Trade-offs

| Decision | Chosen Approach | Alternative Rejected | Rationale |
|---|---|---|---|
| **Adjudication Math** | Deterministic Python `Decimal` (`ROUND_HALF_UP` paise) + `_allocate_cap` | LLM-based deduction calculation | Guarantees 100% reproducible arithmetic, exact line-item reconciliation, and zero hallucinated payouts. |
| **Date-Versioned Rules** | Explicit `M7_EFFECTIVE_DATE` (`2027-01-01`) + `Claim.policy_rule_version` pinning | Single global ruleset | Prevents silent reinterpretation of historical or already-queued claims when M7 rules ship. |
| **Unknown Network Status** | Route `is_network_hospital=None` (on `2027-01-01+`) to `query` (`MISSING_NETWORK_STATUS`) | Default to `True` (in-network) | Avoids silent under-deduction / financial leakage; requires explicit officer resolution with audit trail. |
| **Queue & SOAP Delivery** | Redis + Celery worker + `SoapDelivery` outbox with `GetClaimStatus` reconciliation | In-process `asyncio.create_task` + blocking HTTP SOAP push | Prevents job loss on restart and duplicate core submissions on uncertain SOAP timeouts; `USE_LOCAL_QUEUE=true` is restricted to local dev. |
| **OCR & Residency** | Local PDF text/block extraction (`PyMuPDF`) default; optional `gemini`/`openai`/`paddle` | Always-on external vision LLM | Keeps PHI local by default while supporting optional external OCR when approved and configured. |
| **Authentication** | Server-side PBKDF2-SHA256 + HMAC-SHA256 signed HttpOnly cookie / Bearer token | Client-supplied `X-Demo-Role` / `X-Tenant-ID` headers | Eliminates role spoofing and cross-tenant access; fail-closed when `SECRET_KEY` is missing in production. |
