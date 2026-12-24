# JeevanVerse — Starr Claims Copilot

A focused enterprise claims-automation product within the broader JeevanVerse insurance ecosystem. This project is designed for the Starr Health Claims Copilot challenge: ingest claim documents, extract evidence, apply policy rules, identify fraud/quality signals, support claims officers, and integrate with a legacy SOAP core.

## Product positioning

- **JeevanVerse** is the long-term insurance intelligence ecosystem.
- **Starr Claims Copilot** is the claims operations module being built for this deployment.
- Keep this submission focused on health claims. Do not build unrelated insurance modules before M1–M7 work.

## Documentation

- [`spec.md`](./spec.md) — product vision, problem, scope, novelty, requirements and acceptance criteria.
- [`frontend.md`](./frontend.md) — Next.js UI architecture and implementation.
- [`backend.md`](./backend.md) — FastAPI, ML/OCR, queues, adjudication, fraud and SOAP integration.
- [`architecture.md`](./architecture.md) — system architecture, data flows and trust boundaries.
- [`implementation-plan.md`](./implementation-plan.md) — build sequence and definition of done.
- [`.agent/skills/`](./.agent/skills/) — agent operating instructions by domain.

## Recommended stack

Next.js + TypeScript + Tailwind + shadcn/ui + React Three Fiber for selective 3D visualisation; FastAPI + Python for API, OCR/ML and rules; PostgreSQL + pgvector; Redis + Celery; S3-compatible object storage; Zeep for SOAP.

## Non-negotiable engineering principles

1. The LLM must never independently calculate or decide the final payable amount.
2. Every financial adjustment must be reproducible and attributable to a rule or approved human action.
3. Every extracted field must retain source document, page number, bounding box (when available), confidence and extraction method.
4. Never fabricate policy citations. A citation must resolve to the stored policy version and page/section/text span.
5. Low-confidence or conflicting evidence must be routed to human review.
6. Protect sensitive claim data. Use synthetic data for development and never expose real health data in logs or public demos.
7. The evaluation endpoint must be implemented exactly as specified in the challenge brief.

## Quick start (target)

See `frontend.md` and `backend.md` for commands and environment variables. The implementation agent should create the application code, tests, migrations, Docker Compose and deployment configuration from these specifications.
