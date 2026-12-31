-- Cardia Postgres schema + row-level security (hard gate, Glen 2026-12-31).
-- Executed and attack-tested against embedded Postgres (pgserver) by
-- validation/postgres_gate.py: direct-SQL cross-tenant SELECT/UPDATE/
-- DELETE/INSERT on every table, backup/restore + deletion replay.
-- App contract: connect as cardia_app (NOT superuser/owner: superusers
-- bypass RLS), and per transaction: SET LOCAL app.tenant_id = '<tenant>';
-- No tenant set = no rows visible, no writes accepted (fail closed).
-- Timestamps are timestamptz here; SQLite core uses epoch REAL. Porting
-- the app layer to Postgres is separate work, not claimed done.
BEGIN;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cardia_app') THEN
    CREATE ROLE cardia_app LOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
ALTER ROLE cardia_app NOSUPERUSER NOBYPASSRLS;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version INT PRIMARY KEY, applied TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS patients (
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
  name TEXT, age INT CHECK (age BETWEEN 0 AND 130), sex TEXT,
  phone TEXT, phone_hash TEXT, risk JSONB NOT NULL DEFAULT '{}',
  consent_status TEXT NOT NULL DEFAULT 'unknown'
    CHECK (consent_status IN ('granted','declined','withdrawn','unknown')),
  consent_version TEXT, known_afib BOOLEAN, pacemaker BOOLEAN,
  created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS recordings (
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
  patient_id TEXT NOT NULL REFERENCES patients(id),
  source TEXT, fs INT CHECK (fs BETWEEN 50 AND 2000), n_samples INT,
  quality_score DOUBLE PRECISION, afib_score DOUBLE PRECISION,
  band TEXT CHECK (band IN ('low','borderline','high','unreadable','held')),
  hr DOUBLE PRECISION, state TEXT NOT NULL,
  detail JSONB, symptoms JSONB, device TEXT, site TEXT, worker TEXT,
  environment TEXT NOT NULL DEFAULT 'clinical'
    CHECK (environment IN ('clinical','research','development')),
  model_version TEXT, protocol_version TEXT, lead_config TEXT,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
  recording_id TEXT REFERENCES recordings(id),
  patient_id TEXT REFERENCES patients(id),
  kind TEXT NOT NULL, priority DOUBLE PRECISION NOT NULL,
  due TIMESTAMPTZ NOT NULL,
  state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','done','cancelled')),
  detail TEXT, escalated_tier INT NOT NULL DEFAULT 0,
  acknowledged_by TEXT, acknowledged_at TIMESTAMPTZ,
  assigned_clinician_id TEXT, assigned_name TEXT,
  ack_deadline TIMESTAMPTZ, ack_escalation_level INT NOT NULL DEFAULT 0,
  created TIMESTAMPTZ NOT NULL DEFAULT now(), done TIMESTAMPTZ);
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

CREATE TABLE IF NOT EXISTS inference_provenance (
  recording_id TEXT PRIMARY KEY REFERENCES recordings(id),
  model_version TEXT, quality_model_sha256 TEXT, afib_model_sha256 TEXT,
  quality_threshold DOUBLE PRECISION, borderline_threshold DOUBLE PRECISION,
  high_threshold DOUBLE PRECISION, input_sha256 TEXT, waveform_sha256 TEXT,
  fs INT, n_samples INT, band TEXT, lead_config TEXT,
  quality_score DOUBLE PRECISION, afib_score DOUBLE PRECISION,
  created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS referrals (
  id TEXT PRIMARY KEY,
  recording_id TEXT REFERENCES recordings(id),
  patient_id TEXT REFERENCES patients(id),
  tenant_id TEXT NOT NULL, destination TEXT, state TEXT NOT NULL,
  due TIMESTAMPTZ, history JSONB,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS referrals_one_active_v2
  ON referrals(recording_id) WHERE state IN
  ('pending','sent','acknowledged','appointment_booked','missed',
   'failed','unreachable','attended');

CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY, patient_id TEXT REFERENCES patients(id),
  tenant_id TEXT NOT NULL, channel TEXT, template TEXT, body TEXT,
  state TEXT NOT NULL CHECK (state IN ('queued_no_provider','sending',
    'sent','delivered','delivery_failed','failed_retry_pending',
    'failed_escalated','cancelled_consent')),
  attempts INT NOT NULL DEFAULT 0,
  provider_message_id TEXT, last_error TEXT,
  task_id TEXT, recipient_clinician_id TEXT, recipient_name TEXT,
  dispatched_at TIMESTAMPTZ, receipt_id TEXT, receipt_at TIMESTAMPTZ,
  -- delivered is a receipt claim: no receipt evidence, no delivered
  CHECK (state NOT IN ('delivered','delivery_failed')
         OR (receipt_id IS NOT NULL AND receipt_at IS NOT NULL)),
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated TIMESTAMPTZ NOT NULL DEFAULT now());

-- Named clinician roster: escalation order for the human-response
-- acceptance sequence. An alert to nobody is a broken sequence.
CREATE TABLE IF NOT EXISTS clinician_roster (
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL,
  role TEXT, channel TEXT CHECK (channel IN ('sms','whatsapp')),
  phone TEXT, escalation_order INT NOT NULL DEFAULT 1,
  active INT NOT NULL DEFAULT 1, created_by TEXT,
  created TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, kind TEXT, payload TEXT, state TEXT NOT NULL,
  attempts INT NOT NULL DEFAULT 0, max_attempts INT NOT NULL DEFAULT 3,
  last_error TEXT, result TEXT, tenant_id TEXT NOT NULL DEFAULT 'default',
  idempotency_key TEXT, payload_hash TEXT,
  created TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS audit (
  id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL DEFAULT 'default',
  ts TIMESTAMPTZ NOT NULL DEFAULT now(), actor TEXT, action TEXT,
  entity TEXT, detail TEXT, prev_hash TEXT, entry_hash TEXT);

-- Erasure ledger: replayed after any restore so a backup taken before
-- a deletion cannot resurrect the deleted patient.
CREATE TABLE IF NOT EXISTS deletion_log (
  patient_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
  actor TEXT, deleted_at TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE INDEX IF NOT EXISTS idx_tasks_open ON tasks(tenant_id, state, priority DESC, due);
CREATE INDEX IF NOT EXISTS idx_rec_patient ON recordings(patient_id);
CREATE INDEX IF NOT EXISTS idx_rec_tenant_band ON recordings(tenant_id, band);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit(entity);
CREATE INDEX IF NOT EXISTS idx_audit_tenant_ts ON audit(tenant_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_tenant_key ON jobs(tenant_id, idempotency_key);
CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state, created);

-- RLS: direct-tenant tables
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['patients','recordings','tasks','audit',
                           'referrals','notifications','jobs','deletion_log',
                           'clinician_roster']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I '
      'USING (tenant_id = current_setting(''app.tenant_id'', true)) '
      'WITH CHECK (tenant_id = current_setting(''app.tenant_id'', true))', t);
  END LOOP;
END $$;

-- RLS: child tables inherit tenant via parent recording/patient.
-- USING and WITH CHECK both: read and write are tenant-bound.
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['outcomes','outcome_history','waveforms',
                           'inference_provenance']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I '
      'USING (EXISTS (SELECT 1 FROM recordings r '
      '  WHERE r.id = %I.recording_id '
      '  AND r.tenant_id = current_setting(''app.tenant_id'', true))) '
      'WITH CHECK (EXISTS (SELECT 1 FROM recordings r '
      '  WHERE r.id = %I.recording_id '
      '  AND r.tenant_id = current_setting(''app.tenant_id'', true)))', t, t, t);
  END LOOP;
END $$;
ALTER TABLE idempotency ENABLE ROW LEVEL SECURITY;
ALTER TABLE idempotency FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON idempotency;
CREATE POLICY tenant_isolation ON idempotency
  USING (EXISTS (SELECT 1 FROM patients p WHERE p.id = idempotency.patient_id
    AND p.tenant_id = current_setting('app.tenant_id', true)))
  WITH CHECK (EXISTS (SELECT 1 FROM patients p
    WHERE p.id = idempotency.patient_id
    AND p.tenant_id = current_setting('app.tenant_id', true)));

-- Grants: app role gets DML, audit/outcome_history/deletion_log append-only.
GRANT SELECT, INSERT, UPDATE, DELETE ON patients, recordings, tasks,
  outcomes, waveforms, idempotency, inference_provenance, referrals,
  notifications, jobs, clinician_roster TO cardia_app;
GRANT SELECT, INSERT ON audit, outcome_history, deletion_log TO cardia_app;
REVOKE UPDATE, DELETE ON audit, outcome_history, deletion_log FROM cardia_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cardia_app;
GRANT SELECT ON schema_migrations TO cardia_app;

-- Erasure vs append-only: app role cannot delete outcome_history, so
-- erasure runs through this definer-rights function, which refuses
-- unless the patient belongs to the caller's tenant setting.
CREATE OR REPLACE FUNCTION erase_patient(p_patient_id TEXT, p_actor TEXT)
RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE v_tenant TEXT;
BEGIN
  SELECT tenant_id INTO v_tenant FROM patients WHERE id = p_patient_id;
  IF v_tenant IS NULL THEN RAISE EXCEPTION 'unknown patient'; END IF;
  IF v_tenant <> current_setting('app.tenant_id', true) THEN
    RAISE EXCEPTION 'cross-tenant erasure denied';
  END IF;
  DELETE FROM outcomes WHERE recording_id IN
    (SELECT id FROM recordings WHERE patient_id = p_patient_id);
  DELETE FROM outcome_history WHERE recording_id IN
    (SELECT id FROM recordings WHERE patient_id = p_patient_id);
  DELETE FROM waveforms WHERE recording_id IN
    (SELECT id FROM recordings WHERE patient_id = p_patient_id);
  DELETE FROM inference_provenance WHERE recording_id IN
    (SELECT id FROM recordings WHERE patient_id = p_patient_id);
  DELETE FROM idempotency WHERE patient_id = p_patient_id;
  DELETE FROM referrals WHERE patient_id = p_patient_id;
  DELETE FROM notifications WHERE patient_id = p_patient_id;
  DELETE FROM tasks WHERE patient_id = p_patient_id;
  DELETE FROM recordings WHERE patient_id = p_patient_id;
  UPDATE patients SET name='[deleted]', phone=NULL, phone_hash=NULL,
    age=NULL, sex=NULL, risk='{}', known_afib=NULL, pacemaker=NULL,
    consent_status='withdrawn', consent_version=NULL
    WHERE id = p_patient_id;
  INSERT INTO deletion_log(patient_id, tenant_id, actor)
    VALUES (p_patient_id, v_tenant, p_actor)
    ON CONFLICT (patient_id) DO NOTHING;
END $$;
REVOKE ALL ON FUNCTION erase_patient(TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION erase_patient(TEXT, TEXT) TO cardia_app;

INSERT INTO schema_migrations(version) VALUES (4) ON CONFLICT DO NOTHING;
COMMIT;
