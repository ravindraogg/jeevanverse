# Skill: Security, Residency and Deployment

Read `spec.md` sections 14–15 and `architecture.md`.

## Rules
- Use India-region services for claim documents, DB, queue, logs and backups in the intended insurer deployment.
- Do not send personal/health data to an external model without approved region, contract, retention and training terms.
- Store credentials only in environment/secret manager.
- Use TLS, encryption at rest, RBAC, tenant scoping and private object storage.
- Redact sensitive fields from logs.
- Validate remote URLs to prevent SSRF; block private, loopback, link-local and metadata addresses.
- Treat SOAP response and OCR text as untrusted.
- Retry only transient failures; reconcile uncertain SOAP outcomes before replay.
- Keep health endpoints and observability, and test deployment from a clean browser.
- Document limitations honestly. Do not claim compliance certification without an audit.
