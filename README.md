# JeevanVerse — Starr Claims Copilot

A focused enterprise claims-automation product within the broader JeevanVerse insurance ecosystem. This project is designed for the Starr Health Claims Copilot challenge: ingest claim documents, extract evidence, apply policy rules, identify fraud/quality signals, support claims officers, and integrate with a legacy SOAP core.

## Product positioning

- **JeevanVerse** is the long-term insurance intelligence ecosystem.
- **Starr Claims Copilot** is the claims operations module being built for this deployment.
- Keep this submission focused on health claims. Do not build unrelated insurance modules before M1–M7 work.

## Documentation

- [`spec.md`](./docs/spec.md) — product vision, problem, scope, novelty, requirements and acceptance criteria.
- [`frontend.md`](./docs/frontend.md) — Next.js UI architecture and implementation.
- [`backend.md`](./docs/backend.md) — FastAPI, ML/OCR, queues, adjudication, fraud and SOAP integration.
- [`architecture.md`](./docs/architecture.md) — system architecture, data flows and trust boundaries.
- [`implementation-plan.md`](./docs/implementation-plan.md) — build sequence and definition of done.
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

See `docs/frontend.md` and `docs/backend.md` for commands and environment variables.

## Rule Versions & M7 Evaluation Summary (2026-12-25)

- **`rules-2026.1` (admissions before `2027-01-01`):** Original inpatient room-rent capping, proportionate deductions, cataract sub-limits, waiting periods, clause `5.1` non-payables, and plan/age co-pay.
- **`rules-2027.1` (admissions on or after `2027-01-01`):** Adds `daycare` claim type (exempt from room-rent capping/proportionate deductions) and `+15%` non-network hospital co-pay added to age/plan co-pay with a `30%` total cap. Unknown network status routes to `query` (`MISSING_NETWORK_STATUS`) for officer resolution.

| Scenario (M7 Regression Cases) | Rule Version | Claim Type | Network | Payable / Decision (Measured) |
|---|---|---|---|---|
| 1. Inpatient admitted `2026-12-31`, non-network, INR 20,000 | `rules-2026.1` | `inpatient` | `false` | INR 15,000.00 (`partial`, no 15% non-network co-pay) |
| 2. Day-care cataract (`2027-02-01`, same-day, Suite Room 9,000 + Surgeon 21,000) | `rules-2027.1` | `daycare` | `true` | INR 30,000.00 (`approve`, room-rent cap exempted) |
| 3. Day-care non-payables (`2027-01-20`, Admission kit 1,000 + Procedure 10,000) | `rules-2027.1` | `daycare` | `true` | INR 10,000.00 (`partial`, clause `5.1` applied) |
| 4. Senior non-network (`2027-01-10`, 20% age + 15% non-network, INR 10,000) | `rules-2027.1` | `inpatient` | `false` | INR 7,000.00 (`partial`, capped at `30%`) |
| 5. Smart 61+ non-network (`2027-01-10`, 10% age + 15% non-network, INR 10,000) | `rules-2027.1` | `inpatient` | `false` | INR 7,500.00 (`partial`, `25%` co-pay) |
| 6. Eval day-care non-network (`network=false`, Cataract 20,000) | `rules-2027.1` | `daycare` | `false` | INR 17,000.00 (`partial`, `15%` non-network co-pay) |
