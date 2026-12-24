# Implementation Plan and Definition of Done

## Build order

### Stage 0 — Inspect inputs before coding
- Download and inspect the claims pack.
- Inventory 60 claims, file types, page counts and duplicate/tampered examples.
- Inspect all three policy PDFs and record policy-specific rules.
- Inspect the gold set schema and map expected outputs.
- Open the SOAP sandbox root and inspect WSDL, operations, authentication/session behaviour and response formats.
- Record findings in `docs/dataset-profile.md` and `docs/soap-contract.md`.

### Stage 1 — Runnable skeleton
- Monorepo with `frontend/` and `backend/`.
- Docker Compose for local Postgres, Redis and MinIO.
- Health endpoints, migrations, auth/RBAC skeleton.
- CI lint/test workflow and `.env.example`.

### Stage 2 — Claim intake and queue
- Multi-file upload, private storage, DB records.
- Celery pipeline and job status.
- Evaluation endpoint contract stub with real queued processing, not a fake static result.

### Stage 3 — OCR and extraction
- PDF/image preprocessing, OCR, page classification.
- Structured extraction and evidence mapping.
- Add review handling for low confidence and conflicts.

### Stage 4 — Policy and adjudication
- Parse policy documents into versioned chunks.
- Implement deterministic rules using actual policy wording.
- LLM clause interpretation with citation validation.
- Line-item payable trace and decision mapping.
- Test against gold set after every rule change.

### Stage 5 — Fraud
- Exact/near duplicate checks.
- Date and total checks.
- Name/age consistency.
- Evidence and review UI.

### Stage 6 — Officer workbench
- Queue, claim detail, page viewer, evidence highlights.
- Approve/partial/reject/query and override reason.
- Audit timeline and metrics.

### Stage 7 — SOAP adapter
- Implement exact WSDL operations.
- Sessions, retry, idempotency, reconciliation.
- Sandbox test and failure simulation.

### Stage 8 — M7 change request
- Read exact official change request.
- Add claim type and co-pay rule.
- Add migration/config and regression tests.
- Update `CHANGELOG.md`, evaluation cases and docs.

### Stage 9 — Polish and deploy
- Dashboard, grounded claim chat, optional 3D.
- Docker Compose on-prem.
- Run tests and gold-set eval.
- Deploy, test from a clean browser and verify evaluator endpoint.
- Keep deployment alive through 31 January.

## Critical path

1. Data and policy inspection.
2. Extraction quality.
3. Deterministic adjudication accuracy.
4. M7 implementation.
5. Evaluator contract.
6. Live deployment.
7. UI polish and bonus features.

## Definition of done

- [ ] Public fresh repository and meaningful commits across challenge window.
- [ ] Live URL accessible without local dependencies.
- [ ] Multi-file claim upload works.
- [ ] Async progress and retries work.
- [ ] Required extraction fields and source evidence persist.
- [ ] All required deterministic rules are covered by tests.
- [ ] Policy reasoning citations resolve to exact stored source text.
- [ ] Fraud signals identify seeded cases with documented thresholds.
- [ ] Officer actions and overrides are audited.
- [ ] SOAP session/retry/idempotency/reconciliation tested.
- [ ] M7 change request shipped and changelog/evals updated.
- [ ] Required evaluation hook works exactly.
- [ ] Gold-set evaluation report generated reproducibly.
- [ ] No credentials or sensitive claim data in Git.
- [ ] README, architecture, deployment and walkthrough notes complete.
