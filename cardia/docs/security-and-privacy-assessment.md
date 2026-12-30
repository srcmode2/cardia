# Security & privacy assessment — PARTIAL
Implemented: RBAC keys with tenant+actor, rate limit, body cap, PHI Fernet
encryption, no PHI in audit detail, waveform access logged, ONNX hash verify,
fail-closed production, scoped idempotency, append-only outcome history.
Gaps: no MFA/OIDC, no DB row-level security until Postgres, no DPIA completed,
no penetration test, secrets via env not manager, no breach runbook exercised.
Kenya: ODPC health-data guidance, DPA 2019, DHA regs 2025 — counsel required.
Data minimisation: notifications carry no diagnosis/score. Retention/deletion
policy drafted, legal-hold workflow not built.
