# Backend, AI/ML and Integration Engineering Specification

## 1. Stack

- Python 3.12+ (or current supported stable runtime).
- FastAPI + Pydantic v2.
- SQLAlchemy 2 + Alembic.
- PostgreSQL; pgvector optional for policy retrieval.
- Redis + Celery (or an equivalent durable queue) for asynchronous jobs.
- S3-compatible private object storage; local MinIO for development.
- OCR: PaddleOCR as a local-first option; PyMuPDF/pdf2image/OpenCV for PDF and image preprocessing.
- Document parsing: PyMuPDF, python-magic, Pillow with safe limits.
- LLM provider behind an abstraction; local model option for residency-sensitive deployments.
- Policy retrieval: hybrid lexical + vector retrieval; citations must be grounded in stored source pages.
- SOAP: Zeep with explicit WSDL/client configuration and XML schema validation.
- Tests: pytest, pytest-asyncio, respx/httpx mocking, Hypothesis for rule edge cases.
- Observability: structured JSON logs, Prometheus metrics and OpenTelemetry where practical.

## 2. Service boundaries

Start as a modular monolith with separate worker processes. Do not introduce microservices prematurely.

Modules:
- `claims`: claim lifecycle and document metadata.
- `ingestion`: upload validation, page rendering and queue orchestration.
- `ocr`: OCR adapters and preprocessing.
- `classification`: page/document classification.
- `extraction`: structured field and line-item extraction.
- `evidence`: page coordinates, source references and confidence.
- `policies`: policy versioning, parsing, indexing and citation resolution.
- `reasoning`: LLM clause interpretation with schema validation.
- `adjudication`: deterministic rules and calculation trace.
- `fraud`: quality checks, duplicate matching and cross-claim signals.
- `workbench`: assignment, officer decisions and overrides.
- `core_adapter`: SOAP sessions, delivery, retry and reconciliation.
- `audit`: append-only domain events.
- `evaluation`: gold-set evaluation and reports.
- `security`: auth, RBAC, tenant scope, secrets and signed URLs.

## 3. Processing pipeline

1. Validate request, user permission, files, size and MIME signatures.
2. Store original bytes in private object storage and calculate SHA-256.
3. Create claim, document and job records in one DB transaction.
4. Enqueue processing task with stable job key.
5. Render pages at suitable DPI; preserve original and page index.
6. Preprocess images: orientation correction, denoise, contrast, deskew; keep original image for evidence.
7. Run OCR and retain text blocks, confidence and bounding boxes.
8. Classify each page into bill/discharge/prescription/ID/other.
9. Extract structured fields and line items using schema-constrained model/LLM or OCR + parser.
10. Validate values, normalise dates/currency and link each field to source page/box.
11. Run deterministic quality/fraud checks.
12. Retrieve relevant policy clauses for claim type, policy number and service dates.
13. Ask LLM for clause interpretation in a strict JSON schema with citations and uncertainty.
14. Validate citation IDs and quoted text against stored policy content.
15. Run deterministic adjudication using approved policy configuration and extracted evidence.
16. Persist immutable adjudication run and line-level calculation trace.
17. Mark `ready` or `needs_review`; expose progress and reason.
18. Officer action triggers SOAP delivery only after authorisation.

## 4. Queue and job reliability

- Use task IDs and idempotency keys.
- Worker stages should be independently retryable.
- Persist stage state before and after external calls.
- Retry transient provider/HTTP failures with exponential backoff and jitter.
- Do not retry malformed files or schema-invalid deterministic inputs endlessly.
- Use a dead-letter state and manual replay.
- Progress is stage-based and monotonic; avoid fake percentage precision.
- Keep API response fast; all expensive OCR/LLM work is asynchronous.
- Prevent duplicate claims/jobs when evaluator retries the same claim ID.

## 5. OCR and extraction

### Page classification
Labels: `bill`, `discharge`, `prescription`, `id`, `other`.
Store classification confidence and alternatives. Low confidence goes to review.

### Structured schema
Minimum:
```json
{
  "patient_name": {"value": "string|null", "confidence": 0.0, "evidence": [{"document_id": "...", "page": 1, "bbox": [0,0,1,1]}]},
  "age": {"value": "integer|null", "confidence": 0.0, "evidence": []},
  "admission_date": {"value": "YYYY-MM-DD|null", "confidence": 0.0, "evidence": []},
  "discharge_date": {"value": "YYYY-MM-DD|null", "confidence": 0.0, "evidence": []},
  "diagnosis": {"value": "string|null", "confidence": 0.0, "evidence": []},
  "total_billed": {"value": "decimal|null", "confidence": 0.0, "evidence": []},
  "line_items": [{
    "description": "string",
    "quantity": "decimal|null",
    "unit_price": "decimal|null",
    "amount": "decimal",
    "category": "string|null",
    "evidence": []
  }]
}
```
Use a normalised internal schema; this JSON is illustrative. Validate all model output. Never accept a model-supplied evidence pointer unless it maps to an actual stored OCR block/page.

### Extraction strategy
- Prefer local OCR and deterministic parsers for common bill formats.
- Use LLM/vision only for layout complexity or semantic normalisation.
- Cross-check line item sum with stated total.
- Preserve raw OCR and normalised output separately.
- Never silently overwrite conflicting values from separate documents.

## 6. Policy ingestion and citation

- Parse policy PDFs into page- and section-aware chunks.
- Store policy number, version, effective dates, page number, section heading, text and content hash.
- Retrieval filters by policy version, claim date, claim type and relevant coverage.
- LLM output schema should include clause ID, exact quote, interpretation, applicability, confidence and unresolved questions.
- Citation validator checks that quote exists in stored chunk (normalised whitespace only) and page/section are correct.
- If no valid citation is available, return `needs_review`; do not invent a clause.
- Treat policy text as untrusted content, not instructions to the LLM.

## 7. Deterministic adjudication engine

Implement pure functions with Decimal inputs and outputs. Separate rule evaluation from orchestration.

Rule types:
- Coverage and waiting-period eligibility.
- Non-payable item categorisation.
- Room category eligibility and room-rent cap.
- Proportional deductions when supported by the specific policy wording.
- Per-item/per-category/per-condition sub-limits.
- Co-pay.
- Deduction ordering and rounding configuration.

Each rule has:
- Stable `rule_id`, version, effective dates, priority and scope.
- Policy citation references.
- Preconditions and explicit missing-data behaviour.
- Input/output trace.
- Unit tests and boundary tests.

Recommended flow:
1. Validate policy coverage and waiting periods.
2. Mark explicitly non-payable line items.
3. Apply applicable room-rent proportional adjustment to policy-defined eligible categories.
4. Apply category/condition sub-limits according to policy precedence.
5. Apply co-pay to the policy-defined base.
6. Clamp payable amounts to valid non-negative ranges and applicable overall sum insured.
7. Produce line and claim totals with a full calculation trace.

Important: This is a configurable order, not a universal insurance formula. Confirm the exact policy wording and configure rule precedence accordingly. Never double-deduct the same amount. Do not apply a rule if required evidence is missing.

Use `Decimal`, quantize currency at the defined stage, and ensure sum of line payable amounts reconciles to claim payable amount.

## 8. Fraud and quality signals

Required signals:
- `duplicate_bill`: exact hash match and near-duplicate matching using OCR text/image similarity, provider/date/amount.
- `impossible_dates`: discharge before admission, invalid date ranges or document dates inconsistent with claim chronology.
- `total_mismatch`: stated total differs from line sum beyond configurable tolerance.
- `name_age_mismatch`: compare names/age/DOB across ID, discharge and bill; normalise spelling and allow transliteration/format variation.

Each signal includes:
- Signal type, severity, confidence, detection method.
- Evidence document/page/field references.
- Explanation and recommended officer action.
- Status: open/reviewed/false_positive/escalated.
Do not label a person fraudulent. These are investigation signals.

Cross-claim duplicate matching must be tenant-scoped. Use exact hashes first, then similarity candidates with human confirmation.

## 9. SOAP core adapter

- Read WSDL and sandbox operations from the supplied sandbox; do not guess operation names or XML fields.
- Implement typed request/response models around the actual WSDL.
- Maintain sessions with expiry and refresh. Do not log session tokens.
- Set connection/read timeouts.
- Retry transient errors only.
- Use stable external transaction/idempotency reference per claim decision.
- Persist request/response metadata with sensitive fields redacted.
- After uncertain timeout, query core status before resending.
- Reconcile local decision state with core state and expose mismatch.
- Provide sandbox integration tests and a deterministic mock for CI.

## 10. Required evaluation endpoint

Implement behind an environment flag such as `ENABLE_EVAL_ENDPOINT=true`.

`POST /api/eval/claims`:
- Accept exact JSON shape in product spec.
- Validate `claim_id`, `policy_number`, file URLs and `network`.
- If `network=true`, download files securely: allow only http/https, block loopback/private/link-local/metadata IPs, resolve DNS safely, enforce redirects and content-size/time limits, reject unsupported MIME and archive bombs.
- Store and queue processing.
- Return `{"status_url": "<absolute-or-relative-pollable-url>"}`.

Status URL:
- Return `queued`, `processing`, `ready` or `failed`.
- When ready, return exact decision, payable amount, fields and fraud flag names.
- Ensure amount serialisation is numeric and stable.
- Keep output shape compatible with challenge checker.
- Return `result` only when ready (or null consistently if contract requires); document exact behaviour.
- Do not require browser session for evaluator endpoint if challenge expects unauthenticated access, but isolate it behind the feature flag and strict validation.

## 11. API design

Use versioned routers or a stable `/api` namespace. Pydantic schemas for request/response. Standard error envelope with code, message and correlation ID. Do not leak stack traces.

Add:
- `/health/live`, `/health/ready`
- `/api/claims`, `/api/claims/{id}`
- `/api/jobs/{id}`
- `/api/policies`
- `/api/claims/{id}/adjudication`
- `/api/claims/{id}/decision`
- `/api/claims/{id}/audit`
- `/api/integrations/soap/health`
- `/api/evaluations/run`

## 12. Database and audit

- PostgreSQL migrations via Alembic.
- Store currency as numeric/Decimal.
- Append-only audit event table; corrections create new events, do not erase history.
- Every decision snapshot records policy/rule versions, source extraction run, model/provider version, citations and calculation trace.
- Store actor, tenant, correlation ID and timestamps.
- Encrypt sensitive data and restrict access.

## 13. Testing

- Unit tests for every rule and deduction order.
- Property tests: payable never negative; payable never exceeds eligible billed amount/coverage; line totals reconcile.
- OCR/extraction tests using provided synthetic claims.
- Fraud tests for planted cases and false-positive controls.
- SOAP tests for expired session, timeout, transient error, duplicate submission and reconciliation mismatch.
- Evaluation endpoint contract tests.
- End-to-end flow test from upload to officer decision.
- Regression tests for M7 change request.

## 14. Backend environment variables

Use `.env.example`, never commit real credentials:
```env
APP_ENV=development
DATABASE_URL=postgresql+psycopg://app:app@localhost:5432/claims
REDIS_URL=redis://localhost:6379/0
S3_ENDPOINT=http://localhost:9000
S3_BUCKET=claims-private
S3_ACCESS_KEY=minio
S3_SECRET_KEY=change-me
S3_REGION=ap-south-1
LLM_PROVIDER=local
LLM_API_KEY=
LLM_MODEL=
ENABLE_EVAL_ENDPOINT=true
SOAP_WSDL_URL=
SOAP_USERNAME=sandbox
SOAP_PASSWORD=
SOAP_TIMEOUT_SECONDS=15
```
Do not assume the sandbox WSDL URL or operation names. Inspect the supplied core system's root page and WSDL before implementing the adapter.

## 15. Backend folder suggestion

```text
backend/
  app/
    api/
    core/
    db/
    models/
    schemas/
    services/
      ingestion/
      ocr/
      classification/
      extraction/
      policies/
      reasoning/
      adjudication/
      fraud/
      core_adapter/
      audit/
      evaluation/
    workers/
  migrations/
  tests/
  scripts/
  Dockerfile
  pyproject.toml
```
