# Deployment & operations runbook — PARTIAL (Docker/CI written, not executed here)
## Run
uvicorn agent.api:app --port 8790; env: CARDIA_API_KEYS=key:role:actor:tenant,
CARDIA_ENV=production (fail-closed), CARDIA_PHI_KEY (Fernet), CARDIA_DB path.
Docker: docker compose up (api+worker+db) once Docker host available.
## Health
GET /health liveness; GET /ready DB+model; sweep via cron POST /sweep (admin).
## Incidents
Model hash mismatch = refuse start, page owner. Queue overdue tier 3 =
named clinician escalation. PHI incident: contain, preserve audit, notify per
Kenya DPA/DHA timelines with counsel. Backup: nightly, restore drill monthly
(drill passed 2026-12-30, 1 patient restored). Rollback: previous image +
additive migrations only.
