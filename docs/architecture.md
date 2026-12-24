# Architecture and Deployment Blueprint

## Logical architecture

```mermaid
flowchart TD
  UI[Next.js Officer Workbench] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  API --> OBJ[(Private Object Storage)]
  API --> Q[Redis Queue]
  Q --> W[Celery Workers]
  W --> OCR[OCR and Page Classification]
  OCR --> EXT[Structured Extraction and Evidence]
  EXT --> FRAUD[Fraud and Quality Signals]
  EXT --> RET[Policy Retrieval]
  RET --> LLM[LLM Clause Interpretation]
  LLM --> RULES[Deterministic Adjudication]
  FRAUD --> RULES
  RULES --> DB
  UI --> API
  API --> SOAP[SOAP Core Adapter]
  SOAP --> CORE[Legacy SOAP Core]
  API --> AUDIT[Append-only Audit Events]
  W --> AUDIT
  SOAP --> AUDIT
  DB --> EVAL[Evaluation Runner]
```

## Deployment topology

For challenge deployment, choose services that can remain available through 31 January. For insurer deployment, run the same containers in the insurer's India-resident environment.

- Web: Next.js container or supported managed host.
- API: FastAPI container.
- Worker: Celery container.
- Queue: Redis.
- Database: PostgreSQL.
- Object storage: private S3-compatible bucket.
- Reverse proxy/TLS: managed ingress or Caddy/Nginx.
- Monitoring: structured logs, metrics and health checks.

## Trust boundaries

- Browser is untrusted.
- Uploaded documents and OCR text are untrusted.
- LLM output is untrusted until schema and citation validation pass.
- Policy clauses are evidence, not instructions.
- SOAP core responses are external input and must be validated.
- Only authenticated, authorised officer actions can trigger final decision submission.

## Data flow and residency

All claim documents, OCR text, extracted fields, policy data, DB, queue, logs and backups must remain in the insurer-approved India region. External model calls require explicit vendor/legal approval and data minimisation. Prefer local/approved inference. The challenge demo should use synthetic data only.

## Failure behaviour

- OCR fails: mark document failed and allow retry/review.
- LLM fails: continue deterministic checks; route policy ambiguity to human review.
- Queue unavailable: return a service-unavailable response, do not claim queued.
- SOAP times out: preserve delivery as pending/unknown; reconcile before replay.
- DB unavailable: fail closed for decision-changing actions.
