# Skill: Frontend Engineering

Read `frontend.md` and `spec.md` before implementing UI.

## Rules
- Next.js App Router + TypeScript; keep components typed and composable.
- Use backend as the source of truth. Never fake claim status or integration success.
- Use server-side pagination/filtering for claim queues.
- Poll asynchronous jobs with backoff and stop at terminal state.
- Every extracted field must navigate to its evidence page.
- Every decision action must show confirmation and require a reason for overrides.
- Use accessible semantic controls, keyboard navigation and reduced-motion support.
- Use 3D only as an optional, lazy-loaded explanatory visual; never for critical workflows.
- Never put sensitive patient data in URL parameters, browser analytics or console logs.

## Visual direction
Enterprise-grade, calm, high-trust, light-first. Strong typography, neutral surfaces, restrained accent colours, compact but readable tables. Avoid generic AI gradients, excessive glassmorphism and decorative 3D that harms usability.
