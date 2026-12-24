# Product Specification — JeevanVerse: Starr Claims Copilot

**Product:** JeevanVerse  
**Deployment module:** Starr Health Claims Copilot  
**Category:** Enterprise insurance operations / Forward Deployed AI  
**Target user:** Health-insurance claims officers, senior reviewers, operations managers and integration administrators.

## 1. Executive summary

JeevanVerse is envisioned as an AI-powered insurance ecosystem connecting customers, advisors, underwriting, policy administration, servicing, claims and analytics. This challenge implementation is deliberately narrower: Starr Claims Copilot is the claims-intelligence and adjudication module that can be deployed into an insurer's existing environment without replacing its core system.

The product accepts multiple claim documents, processes them asynchronously, extracts structured evidence, applies deterministic policy rules, uses an LLM only to interpret ambiguous policy language with citations, detects fraud and quality signals, and presents a transparent decision proposal to a human claims officer. Approved decisions are transmitted to the insurer's legacy SOAP core through a resilient adapter. All actions are auditable.

## 2. Problem statement

Starr Health processes approximately 40,000 claims each month. A claim can contain 10–40 pages of hospital bills, discharge summaries, prescriptions, laboratory reports and identity documents. Claims officers manually read documents, reconcile inconsistent information, interpret policy wording, calculate deductions, detect suspicious patterns and enter decisions into a legacy SOAP system.

The current turnaround is approximately four days. This process is labour-intensive, difficult to scale, vulnerable to document errors and inconsistent interpretation, and hard to audit end-to-end. The insurer needs faster processing without losing human control, explainability, data residency or compatibility with its existing core system.

## 3. Vision

Make health-insurance claims processing faster, explainable and dependable by giving every claims officer an evidence-backed copilot while keeping the insurer's existing systems and human accountability intact.

## 4. Mission

- Reduce repetitive document-reading and data-entry work.
- Make policy application consistent and reproducible.
- Surface suspicious or inconsistent evidence early.
- Give officers a clear reason and source for every extracted field and financial adjustment.
- Integrate with legacy insurer infrastructure instead of requiring a core-system replacement.
- Keep sensitive claim data within the insurer-approved India-resident environment.

## 5. Goals and measurable outcomes

Pilot with five claims officers. Establish baseline metrics during discovery and compare them against a controlled pilot.

Suggested pilot targets (targets, not claims of achieved performance):
- Reduce median officer handling time by at least 40%.
- Reduce median end-to-end processing time by at least 30%.
- Achieve at least 95% precision on high-confidence critical-field extraction before auto-population; report recall and field-level F1 separately.
- Achieve at least 95% decision agreement on the gold set after policy/rule validation.
- Keep payable amount error within a defined tolerance, report MAE and percentage error.
- Ensure 100% of deductions have a traceable rule, policy citation or authorised human override.
- Ensure 100% of overrides include officer identity, timestamp and reason.
- Track false-positive and false-negative rates for each fraud signal.
- Measure per-claim inference cost and stage-level latency.

Do not present target metrics as measured results. Populate measured values only from reproducible evaluation runs.

## 6. Users and permissions

### Claims officer
- View assigned/unassigned claim queue.
- Inspect uploaded documents and extracted fields.
- Review evidence and policy citations.
- See proposed decision and line-level payable calculation.
- Approve, reject, query or override with a mandatory reason.
- View claim history and integration status.

### Senior reviewer
- Review escalated, low-confidence or high-risk claims.
- Approve exceptions within configured authority.
- Inspect override history and fraud evidence.

### Operations manager
- View aggregate throughput, turnaround, backlog, decision distribution and officer workload.
- Export non-sensitive operational reports.

### Integration administrator
- Configure SOAP endpoint and credentials via secrets.
- View adapter health, failed deliveries, retries and reconciliation status.
- Cannot silently alter adjudication outcomes.

### Auditor
- Read-only access to immutable event history, evidence references, rule versions and decision snapshots.

Enforce role-based access control on the backend. Hiding UI controls is not authorisation.

## 7. Scope

### Mandatory challenge scope

**M1 — Discovery, architecture and rollout**
- Discovery checklist and assumptions.
- Architecture and deployment plan.
- Five-officer pilot plan, success metrics, risks and mitigations.
- India data residency and retention approach.

**M2 — Ingestion**
- Multi-file upload and claim creation.
- Asynchronous queued processing with status/progress.
- OCR/vision extraction.
- Page classification: bill, discharge, prescription, ID, other.
- Structured extraction: patient name, age/date of birth where present, admission date, discharge date, diagnosis, bill totals and line items with amounts.
- Preserve source document/page and bounding boxes.
- Retries, idempotent job submission and failure visibility.

**M3 — Adjudication**
- Deterministic calculation for room-rent capping and proportional deductions, co-pay, sub-limits, waiting periods and non-payable items.
- LLM-assisted interpretation of policy clauses, with exact policy citations.
- A payable amount and explanation for every line item.
- Calculation trace with inputs, rule IDs, policy version and intermediate values.
- Human review for ambiguity or missing information.

**M4 — Fraud and quality signals**
- Duplicate bills across claims (hash and similarity).
- Impossible admission/discharge dates.
- Bill total mismatch against line items.
- Name/age mismatches across documents.
- Explain each flag and show evidence. Flags are risk signals, not automatic proof of fraud.

**M5 — Officer workbench**
- Claim queue and filters.
- Claim detail with document viewer.
- Extracted fields link to source page and, where possible, highlighted bounding box.
- Decision proposal, line-item calculation and policy citations.
- Approve/override/query/reject with reason.
- Override audit events.
- Turnaround and queue metrics.

**M6 — SOAP core adapter**
- SOAP/XML request and response handling.
- Session creation, expiry detection and refresh.
- Retry transient failures with exponential backoff and jitter.
- Idempotency key and durable delivery record.
- Decision push and status reconciliation.
- Never retry non-idempotent actions blindly. Check core status or use a stable transaction reference before replay.

**M7 — Change request**
- Add the newly announced claim type and co-pay rule from the competition portal.
- Implement as configuration/rule modules, not scattered conditionals.
- Add tests and update gold-set/evaluation coverage.
- Record a dated changelog with the rule's effective scope and migration/config impact.
- Do not invent the change request details before they are available; use a clearly marked placeholder until the official update is read.

### Good-to-have
- Reproducible evaluation: field-level F1, payable amount error, decision accuracy, cost per claim and latency per stage.
- Audit trail for every automated and human decision.

### Bonus
- Handwritten Hindi document support, with confidence thresholds and human fallback.
- Claim-grounded officer chat, retrieving only the current claim's documents and policy evidence.
- Docker Compose on-prem installation.

## 8. Product capabilities that may be added after mandatory scope

These are optional JeevanVerse product differentiators and must not delay M1–M7:
- Operations intelligence dashboard.
- Claim-specific grounded assistant.
- Fraud investigation graph linking repeated entities/documents across claims.
- Human review routing based on confidence, financial exposure and fraud severity.
- Configurable policy/rule version management.
- SLA alerts and workload assignment.
- Multi-insurer tenancy only if tenant isolation is implemented and tested.
- Customer-facing claim status portal only after officer workflow is stable.

## 9. Novelty and differentiation

The novelty is not simply using an LLM to read a claim. It is the combination of:
1. **Evidence-linked extraction:** every important field points back to the document and page from which it was extracted.
2. **Hybrid adjudication:** deterministic arithmetic for financial outcomes plus citation-grounded LLM reasoning for policy language that requires interpretation.
3. **Line-level explainability:** every billed item has a payable amount, deduction, reason, rule/policy reference and calculation trace.
4. **Cross-claim fraud signals:** duplicate and near-duplicate evidence can be identified across claims, not only within one upload.
5. **Legacy-first deployment:** a resilient SOAP adapter enables adoption without replacing the insurer's core.
6. **Human accountability:** uncertainty and overrides are explicit, recorded and reviewable.
7. **Configurable change handling:** new claim types and co-pay rules can be introduced through versioned rule configuration and tests.

Avoid claiming that these are globally novel inventions. Position them as product-level differentiation and an integrated deployment approach.

## 10. System workflow

1. Officer or integration creates a claim and uploads multiple files.
2. API validates type/size, stores files in private object storage and creates document records.
3. Queue worker creates page images, runs OCR and classifies pages.
4. Extraction worker generates structured fields, line items, confidence and evidence coordinates.
5. Quality checks validate dates, totals, identity consistency and duplicate signals.
6. Policy retrieval finds relevant clauses from the selected policy version.
7. LLM returns structured clause interpretation with citations and uncertainty; it cannot set payable arithmetic.
8. Deterministic rules engine calculates each line item and aggregate payable amount.
9. Risk/uncertainty policy determines whether the claim can be proposed for routine review or must be escalated.
10. Officer reviews evidence, adjusts/overrides with reason, and approves/query/rejects.
11. SOAP adapter transmits the authorised decision, reconciles core status and records all events.
12. Evaluation pipeline compares supported outputs with the gold set.

## 11. Adjudication design

### Separation of responsibilities
- OCR/ML: identify text, document type and candidate fields.
- LLM: interpret policy clauses and produce structured explanation with exact citations.
- Rules engine: calculate financial values deterministically.
- Officer: resolve uncertainty, authorise exceptions and own final decision.
- SOAP adapter: transmit authorised decision; it does not make policy decisions.

### Calculation model
For each line item, preserve:
- `billed_amount`
- `eligible_amount_before_limits`
- `non_payable_amount`
- `sub_limit_deduction`
- `room_rent_proportional_deduction`
- `copay_amount`
- `payable_amount`
- `reason_codes`
- `rule_ids`
- `policy_citations`
- `calculation_trace`

Use Decimal for all currency calculations. Define rounding policy centrally. Never use binary floating-point for money.

### Room-rent proportional deduction
Implement only when the applicable policy wording and room eligibility establish a proportional deduction. Derive the ratio from the policy-defined eligible room rent and actual room rent, then apply it only to the eligible categories specified by the policy. Do not assume all policies apply the same categories or formula. Store the formula and policy citation.

### Co-pay, sub-limits, waiting periods and non-payables
Represent each as versioned, testable rules with effective dates and precedence. Missing policy evidence must result in review/query, not a guessed deduction.

### Decision mapping
- `approve`: full billed amount is payable under configured policy rules.
- `partial`: some amount is payable, but less than total billed.
- `reject`: no amount is payable, with explicit reason.
- `query`: insufficient/conflicting evidence or officer action required.

Decision mapping must be consistent with challenge API semantics.

## 12. Data model (minimum)

- `tenants`
- `users`, `roles`, `user_roles`
- `policies`, `policy_versions`, `policy_chunks`, `policy_citations`
- `claims`
- `documents`, `document_pages`
- `extraction_runs`, `extracted_fields`, `line_items`
- `processing_jobs`
- `fraud_signals`
- `adjudication_runs`, `adjudication_line_results`, `adjudication_citations`
- `officer_actions`, `overrides`
- `soap_deliveries`, `soap_sessions` (store only protected session material)
- `audit_events`
- `evaluation_runs`, `evaluation_case_results`

Every record should include tenant scope where relevant. Store immutable snapshots of the policy/rule versions used for a decision.

## 13. API contract

### Claim and document APIs
- `POST /api/claims` — create claim and accept multi-file upload (multipart).
- `GET /api/claims` — paginated/filterable queue.
- `GET /api/claims/{claim_id}` — claim summary.
- `GET /api/claims/{claim_id}/documents` — document metadata.
- `GET /api/documents/{document_id}/pages/{page_number}` — authorised page preview.
- `GET /api/claims/{claim_id}/evidence/{field_id}` — evidence pointer/highlight metadata.
- `POST /api/claims/{claim_id}/process` — enqueue or reprocess.
- `GET /api/jobs/{job_id}` — status and progress.
- `GET /api/claims/{claim_id}/adjudication` — calculation and citations.
- `POST /api/claims/{claim_id}/decision` — officer decision/override with reason.
- `GET /api/claims/{claim_id}/audit` — authorised audit history.
- `GET /api/metrics/operations` — operational metrics.

### Required competition evaluation hook
Feature-flag the endpoint for the evaluator. Preserve the exact contract:
- `POST /api/eval/claims`
- JSON body: `{"claim_id":"...","policy_number":"...","files":["<url>",...],"network":true}`
- Response: `{"status_url":"..."}`
- `GET` status URL returns:
  `{"status":"queued|processing|ready|failed","result":{"decision":"approve|partial|reject|query","payable_amount":0,"fields":{"patient_name":"...","admission_date":"...","discharge_date":"...","diagnosis":"...","total_billed":0},"fraud_flags":["duplicate_bill|impossible_dates|total_mismatch|name_age_mismatch"]}}`
- Use a stable status URL and return the exact required status values.
- Download remote files only when `network=true`, with SSRF protection, host/IP validation, size limits and timeouts.
- Do not expose internal stack traces in evaluator responses.
- Ensure hidden claims are processed independently and reliably.

## 14. Security, privacy and India data residency

- Deploy application, database, queue, object storage, backups and logs in an India region approved by the insurer.
- Do not send claim documents or personally identifiable health data to an LLM endpoint unless the provider, contract, region, retention and training terms are approved.
- Prefer insurer-hosted or India-region inference. If unavailable, use redacted/minimised data or local models and document limitations.
- Encrypt data in transit and at rest; use TLS and managed encryption keys.
- Use private object buckets and short-lived signed URLs.
- RBAC, tenant isolation, least privilege and secure secrets management.
- Redact patient names, IDs, phone numbers and medical details from logs.
- Define retention, deletion, backup and incident-response policies with the insurer.
- Maintain access logs and immutable audit records.
- Treat all uploaded documents and OCR text as untrusted input. Defend against prompt injection embedded in documents. Retrieved policy text is evidence, never executable instructions.
- Apply file type validation, malware scanning where available, PDF/image limits and safe image decoding.
- Protect evaluation endpoint against SSRF, zip bombs and oversized remote files.

## 15. Reliability and observability

- Queue-backed asynchronous processing; API requests must not wait for OCR/LLM completion.
- At-least-once job delivery with idempotent task handlers.
- Retry transient network/provider errors; do not retry deterministic validation failures indefinitely.
- Dead-letter queue and manual replay for failed jobs.
- Correlation ID across API, workers, audit and SOAP calls.
- Structured logs, metrics and health endpoints.
- Track per-stage latency, retry count, queue depth, token usage and cost.
- Graceful degradation: if LLM unavailable, continue deterministic checks and route ambiguous policy interpretation to review.
- Never turn a processing error into an approve/reject decision.

## 16. UI/UX direction

Create a modern, high-trust enterprise product, not a flashy consumer landing page.
- Light-first neutral theme with deep navy/ink typography and restrained teal/blue accents.
- Clear hierarchy, dense but readable tables, excellent empty/loading/error states.
- 3D visual elements should be subtle and purposeful: a small claims-flow visualisation, fraud relationship graph or dashboard hero visual. Use React Three Fiber only where it improves understanding; provide a static fallback and respect reduced-motion.
- Avoid putting critical claim data inside 3D scenes.
- Desktop-first officer workbench, responsive tablet support.
- Accessible keyboard navigation, focus states, contrast and semantic labels.

## 17. Acceptance criteria

A feature is complete only when:
- It works on the deployed application, not only locally.
- It has backend validation and permission checks.
- It has loading, empty, failure and retry states.
- It has tests for important business logic.
- It emits appropriate audit events.
- It is documented in README and architecture docs.
- It does not fabricate data, citations or successful integration states.

## 18. Out of scope for the challenge

- Replacing the insurer's core system.
- Fully autonomous claim settlement without officer oversight.
- Legal/medical diagnosis.
- Claim fraud declarations based solely on model scores.
- Building the entire JeevanVerse ecosystem (sales, policy purchase, agent CRM, underwriting and customer marketplace) before the claims workflow works.
- Claiming regulatory certification or production readiness without validation.

## 19. Risks and mitigations

| Risk | Mitigation |
|---|---|
| OCR errors on scans/photos | Confidence, image preprocessing, page-level review and human correction |
| Hallucinated policy interpretation | Retrieval with exact citations; validate citation spans; review uncertainty |
| Incorrect financial calculations | Decimal arithmetic, deterministic rules, unit tests and gold-set regression |
| False fraud flags | Explainable signals, calibrated thresholds, human review |
| SOAP downtime/session expiry | Session refresh, bounded retries, idempotency and reconciliation |
| Data residency breach | India-region deployment, approved providers, redaction and vendor review |
| Prompt injection in documents | Treat OCR as untrusted data; isolate system instructions; structured output validation |
| Mid-week scope change | Versioned rule registry, feature flags, regression tests and changelog |

## 20. Five-officer pilot plan

**Preparation:** map current workflow, policy versions, core SOAP operations, baseline time and error rates; confirm data classification and residency.

**Pilot cohort:** five officers, one operations lead and one integration administrator. Begin with shadow mode: system proposes decisions but does not push them to core.

**Controlled use:** officers review every recommendation; capture corrections, time saved, false flags and missing evidence.

**Exit criteria:** agreed extraction/decision accuracy, no unresolved critical security issue, traceability on all deductions, successful SOAP reconciliation, officer acceptance and rollback tested.

**Rollout:** expand in stages by claim type and complexity. Keep manual fallback and feature flags.

## 21. Changelog

- `0.1.0` — Initial challenge specification and JeevanVerse claims-module positioning.
- `0.2.0` — Add official M7 claim type and co-pay details after the portal unlocks; document exact effective rule and updated evals here.
