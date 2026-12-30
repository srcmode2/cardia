# Data dictionary & state machine
Tables: patients, recordings, tasks, outcomes, outcome_history, waveforms,
idempotency, audit, schema_migrations. Tenant_id on patient/recording/task/audit.
Missing clinical values = NULL/unknown, never false/normal.
## Recording states
awaiting_rerecord -> (new recording) ; awaiting_clinician -> referral_pending
(confirmed) | closed_not_afib | awaiting_rerecord (inconclusive);
referral_pending -> in_care (referral task done); closed_routine (low, no
safety flags only). Decisions guarded by state; outcomes append-only history;
decision flip cancels downstream referral/treatment tasks.
## Task kinds
clinician_confirm, urgent_symptom_review, rerecord, repeat_recording,
referral_12lead_echo_labs, treatment_check, low_band_audit.
Sweep preserves original due; escalation tier by breach age.
