# Frontend Engineering Specification

## 1. Stack

- Next.js App Router (current stable), React, TypeScript.
- Tailwind CSS and shadcn/ui for consistent primitives.
- TanStack Query for server state; React Hook Form + Zod for forms.
- TanStack Table for claim queues and line-item tables.
- Zustand only for small cross-view UI state; do not duplicate server state.
- Recharts for operational charts.
- React Three Fiber + Drei for optional, restrained 3D scenes.
- PDF.js / react-pdf for document viewing; use a safe image viewer for page images.
- Playwright for end-to-end tests; Vitest/Testing Library for component tests.

Pin compatible versions at implementation time. Avoid experimental dependencies unless necessary.

## 2. App structure

Suggested routes:
- `/login`
- `/dashboard`
- `/claims`
- `/claims/new`
- `/claims/[claimId]`
- `/claims/[claimId]/documents`
- `/claims/[claimId]/adjudication`
- `/claims/[claimId]/fraud`
- `/claims/[claimId]/audit`
- `/analytics`
- `/policies`
- `/settings/integrations`
- `/settings/users`
- `/pilot-and-rollout`

## 3. Main shell

- Persistent left navigation: Overview, Claims, Review queue, Fraud signals, Policies, Analytics, Audit, Integrations, Settings.
- Top bar: tenant/environment indicator, global search, notifications, profile/role.
- Use clear breadcrumbs and claim status chips.
- Never display a fake live integration status. Show `Connected`, `Degraded`, `Disconnected` only from backend health.

## 4. Screens and required behaviour

### Dashboard
- KPI cards: claims received, queued, processing, awaiting review, approved, partial, rejected, query.
- Charts: daily throughput, turnaround distribution, decision mix, fraud signal categories.
- Workload by officer and ageing backlog.
- Show date range and data freshness.
- Add subtle 3D claims-flow visual only if it does not slow the page or obscure KPIs.

### Claims queue
- Search by claim ID/policy number/patient name (permission-filtered).
- Filters: status, date range, assigned officer, risk level, claim type, integration status.
- Sort and paginate server-side.
- Columns: claim ID, masked patient, policy, claim type, submitted date, billed amount, proposed payable, status, risk, owner, age/SLA.
- Bulk assignment may be optional; do not bulk approve.

### New claim / upload
- Multi-file drag-and-drop.
- Display file name, type, size, upload progress and validation error.
- Allow policy number and claim type entry.
- Show processing stages: uploaded → queued → OCR → classification → extraction → checks → adjudication → review-ready.
- Do not claim completion until backend status is `ready`.
- Permit retry/re-upload for failed documents without duplicating claim records.

### Claim detail
Use a three-column desktop layout:
1. Left: document list and page thumbnails.
2. Centre: PDF/image viewer with page navigation and highlighted evidence boxes.
3. Right: extracted fields, confidence, adjudication summary and officer actions.

For each extracted field show:
- Value and confidence.
- Source file and page.
- Highlight/bounding box if available.
- Extraction method and last correction.
- Conflict indicator if documents disagree.

### Adjudication panel
- Summary: total billed, eligible amount, deductions and final payable.
- Table: line item, billed, eligible, each deduction, payable, reason.
- Expandable calculation trace.
- Policy citation card: policy name/version, page, section, exact supporting excerpt.
- Distinguish deterministic rule result from LLM-suggested interpretation.
- Show unresolved questions and assumptions.
- Approve, partial approve, reject or query actions with confirmation.
- Override requires a reason and displays the changed values and prior proposal.

### Fraud workspace
- List each signal with severity, confidence, rationale and evidence links.
- Duplicate bill view with side-by-side comparison and similarity method.
- Timeline validation and total mismatch breakdown.
- Mark as reviewed/false positive with reason; this must not erase the original signal.

### Audit
- Chronological event timeline.
- Actor, action, timestamp, source, before/after values, correlation ID.
- Filter by event type and actor.
- Export only if permission allows; redact sensitive values.

### Analytics
- Turnaround median/p90, handling time, queue ageing, officer workload.
- Decision and fraud-signal distribution.
- Extraction and adjudication evaluation metrics.
- Clearly distinguish operational metrics from offline benchmark metrics.

### Integration settings
- Show SOAP health, last success, last failure, retry queue and reconciliation backlog.
- Never expose credentials.
- Admin-only manual retry and reconciliation actions.

## 5. Visual design system

- Product identity: JeevanVerse / Starr Claims Copilot.
- High-trust enterprise aesthetic, light-first.
- Palette suggestion: deep navy for navigation, neutral canvas, restrained teal for positive, amber for review, red for critical errors. Do not rely on colour alone.
- Use 8px spacing rhythm, consistent radii, subtle borders and restrained shadows.
- Use typography with clear numeric alignment for currency.
- Dense tables should remain readable; use sticky headers and clear row hover/focus.
- Motion should be short and purposeful. Respect `prefers-reduced-motion`.
- 3D: one optional visual per dashboard at most. Never use 3D for document evidence, tables, controls or important text. Provide fallback and lazy-load.

## 6. Data and API conventions

- All API calls through a typed client module.
- Use generated/shared TypeScript types where possible; validate responses at runtime with Zod.
- Use TanStack Query for caching, invalidation and polling.
- Poll job status with backoff; stop polling at ready/failed.
- Use signed document URLs returned by backend; never construct storage URLs in the browser.
- Display UTC timestamps in user-local time with timezone label.
- Currency formatting: INR, two decimal places where needed.
- Never put sensitive patient data in URL query strings or analytics events.

## 7. Error and empty states

Every screen needs:
- Loading skeleton.
- No-data state with meaningful next action.
- Permission-denied state.
- Recoverable network error with retry.
- Backend processing failure with job ID/correlation ID.
- Stale-data indicator when relevant.

## 8. Accessibility and security

- Semantic headings, labels, keyboard-accessible controls and visible focus.
- Do not use colour as the only status indicator.
- Protect routes and actions with backend-enforced RBAC.
- Avoid storing auth tokens in localStorage. Prefer secure, HTTP-only cookies or a backend-for-frontend session.
- Sanitize displayed OCR text; do not render uploaded HTML.
- Prevent document URL leakage and revoke temporary object URLs.

## 9. Frontend folder suggestion

```text
src/
  app/
  components/
    shell/
    claims/
    documents/
    adjudication/
    fraud/
    audit/
    charts/
    ui/
  features/
    auth/
    claims/
    processing/
    policies/
    analytics/
    integrations/
  lib/
    api/
    auth/
    format/
    validation/
  hooks/
  types/
  styles/
```

## 10. Frontend acceptance checklist

- [ ] Claim can be created with multiple documents.
- [ ] Upload and processing progress reflect backend state.
- [ ] Queue filters and pagination work server-side.
- [ ] Source field click opens correct document and page.
- [ ] Evidence highlight is aligned to the page.
- [ ] Every financial line displays reason and citation/rule reference.
- [ ] Officer decision and override require correct permissions and reason.
- [ ] Audit timeline updates after actions.
- [ ] SOAP status reflects actual backend reconciliation.
- [ ] Responsive layout, keyboard navigation and reduced motion work.
- [ ] No mock data presented as live production data.
