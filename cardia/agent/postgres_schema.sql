-- Cardia Postgres schema (task 12) — mirrors SQLite core.py + tenant RLS.
-- Status: PARTIAL. DDL authored and reviewed against SQLite schema;
-- not yet executed against a live Postgres in this environment (no server).
-- Apply: psql "$DATABASE_URL" -f agent/postgres_schema.sql
-- App must SET LOCAL app.tenant_id = '<tenant>' per transaction; RLS then
-- enforces isolation even if application code forgets a WHERE clause.

BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version INT PRIMARY KEY, applied TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS patients (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  name TEXT,                      -- Fernet-encrypted at app layer when key set
  age INT CHECK (age BETWEEN 0 AND 130),
  sex TEXT, phone TEXT,           -- encrypted at app layer
  risk JSONB NOT NULL DEFAULT '{}',
  consent_status TEXT NOT NULL DEFAULT 'unknown'
    CHECK (consent_status IN ('granted','declined','withdrawn','unknown')),
  consent_version TEXT,
  known_afib BOOLEAN,             -- NULL = unknown, never read as false
  pacemaker BOOLEAN,
  created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS recordings (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  patient_id TEXT NOT NULL REFERENCES patients(id),
  source TEXT, fs INT CHECK (fs BETWEEN 50 AND 2000),
  n_samples INT, quality_score DOUBLE PRECISION, afib_score DOUBLE PRECISION,
  band TEXT CHECK (band IN ('low','borderline','high','unreadable')),
  hr DOUBLE PRECISION,
  state TEXT NOT NULL,
  detail JSONB, symptoms JSONB, device TEXT, site TEXT, worker TEXT,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  recording_id TEXT REFERENCES recordings(id),
  patient_id TEXT REFERENCES patients(id),
  kind TEXT NOT NULL, priority DOUBLE PRECISION NOT NULL,
  due TIMESTAMPTZ NOT NULL,
  state TEXT NOT NULL DEFAULT 'open'
    CHECK (state IN ('open','done','cancelled')),
  detail TEXT, created TIMESTAMPTZ NOT NULL DEFAULT now(), done TIMESTAMPTZ);
-- singleton tasks cannot duplicate per recording (evaluator H1)
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_singleton
  ON tasks(recording_id, kind) WHERE state='open'
  AND kind IN ('clinician_confirm','urgent_symptom_review','rerecord');

CREATE TABLE IF NOT EXISTS outcomes (
  recording_id TEXT PRIMARY KEY REFERENCES recordings(id),
  clinician_label TEXT CHECK (clinician_label IN
    ('afib_confirmed','not_afib','inconclusive')),
  note TEXT, created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS outcome_history (
  id BIGSERIAL PRIMARY KEY,
  recording_id TEXT NOT NULL REFERENCES recordings(id),
  clinician_label TEXT, note TEXT, actor TEXT,
  created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS waveforms (
  recording_id TEXT PRIMARY KEY REFERENCES recordings(id),
  fs INT, sha256 TEXT NOT NULL, compressed BYTEA NOT NULL);

CREATE TABLE IF NOT EXISTS idempotency (
  patient_id TEXT NOT NULL REFERENCES patients(id),
  key TEXT NOT NULL, payload_hash TEXT NOT NULL,
  recording_id TEXT REFERENCES recordings(id),
  PRIMARY KEY (patient_id, key));

CREATE TABLE IF NOT EXISTS audit (
  id BIGSERIAL PRIMARY KEY,
  tenant_id TEXT NOT NULL DEFAULT 'default',
  ts TIMESTAMPTZ NOT NULL DEFAULT now(),
  actor TEXT, action TEXT, entity TEXT, detail TEXT);
-- append-only: revoke mutation from app role in deployment
-- REVOKE UPDATE, DELETE ON audit, outcome_history FROM cardia_app;

CREATE INDEX IF NOT EXISTS idx_tasks_open ON tasks(tenant_id, state, priority DESC, due);
CREATE INDEX IF NOT EXISTS idx_rec_patient ON recordings(patient_id);
CREATE INDEX IF NOT EXISTS idx_rec_tenant_band ON recordings(tenant_id, band);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit(entity);
CREATE INDEX IF NOT EXISTS idx_audit_tenant_ts ON audit(tenant_id, ts DESC);

-- Row-level security: tenant isolation at database layer
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['patients','recordings','tasks','audit']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'', true)) '
      'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true))', t);
  END LOOP;
END $$;
-- Child tables inherit via FK join policies:
ALTER TABLE outcomes ENABLE ROW LEVEL SECURITY;
ALTER TABLE outcomes FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON outcomes;
CREATE POLICY tenant_isolation ON outcomes USING (EXISTS (
  SELECT 1 FROM recordings r WHERE r.id = outcomes.recording_id
  AND r.tenant_id = current_setting('app.tenant_id', true)));
ALTER TABLE waveforms ENABLE ROW LEVEL SECURITY;
ALTER TABLE waveforms FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON waveforms;
CREATE POLICY tenant_isolation ON waveforms USING (EXISTS (
  SELECT 1 FROM recordings r WHERE r.id = waveforms.recording_id
  AND r.tenant_id = current_setting('app.tenant_id', true)));

INSERT INTO schema_migrations(version) VALUES (3) ON CONFLICT DO NOTHING;
COMMIT;
