# Postgres migration (task 12) — PARTIAL
DDL: `agent/postgres_schema.sql` (mirrors SQLite, FKs, checks, tenant RLS,
singleton-task unique index, append-only audit grants). Not yet executed:
no Postgres server in this environment. Do not claim migrated.
## Pooling
psycopg pool min 2 max 10 per API instance; statement_timeout 5s;
idle_in_transaction_session_timeout 10s; SET LOCAL app.tenant_id per txn.
## Steps
1. Provision Postgres 16, roles cardia_app (no DDL), cardia_migrate (DDL).
2. Apply schema as migrate role. 3. Dual-write window or maintenance cutover:
export SQLite tables in FK order (patients, recordings, waveforms, tasks,
outcomes, outcome_history, idempotency, audit), convert epoch->timestamptz,
JSON text->jsonb, blob->bytea. 4. Verify row counts + waveform sha256 sample.
5. Point CARDIA_DATABASE_URL, run full test suite + cross-tenant RLS tests
(clinic A key must see zero clinic B rows even with raw SQL as app role).
6. Keep SQLite read-only 7 days.
## Rollback
Flip env back to SQLite (writes during Postgres window replayed from audit);
schema changes additive-only per release; forward-fix preferred.
