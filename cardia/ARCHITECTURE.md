# Cardia — architecture & model card

Live product: autonomous cardiac screening program agent.
Autonomy in operations; humans own diagnosis. Screening, never diagnosis.

## System
```
device / CHP app / clinic upload
        |  POST /recordings (samples, fs, idempotency_key)
        v
[validate] fs 50-2000, 5s-60min, finite, non-flat, known patient
        v
[quality gate] SQI gradient boosting -> unreadable => rerecord task, NO score
        v
[triage] AFib gradient boosting -> band low/borderline/high
        priority = band weight x stroke-risk weight; danger-ordered queue
        v
[clinician decision] afib_confirmed / not_afib / inconclusive (human only)
        v
[agent pathway] referral task (7d) + treatment check (30d);
        sweep() escalates overdue; audit trail on every transition;
        stats() = trust ledger incl. live high-band PPV from outcomes
```
State: SQLite (patients, recordings, tasks, outcomes, audit).
API: FastAPI, optional X-API-Key (CARDIA_API_KEY), 401/404/422 semantics.
Tests: agent/test_agent.py — 15 tests, real records + adversarial inputs.

## Models (v2, data/model_v2.pkl + model_v2_meta.json)
Features are measured signal properties, no black-box embedding:
- Quality: clipping/flatline fraction, baseline-wander/QRS-band/muscle/line
  spectral ratios, kurtosis, beat-template correlation, amplitude CV.
- Rhythm: RR CV/RMSSD/entropy/turning-point, ectopy short-long fraction,
  RR deviation fraction, lag-1 autocorrelation, Poincare SD1/SD2,
  QRS width, RR min/max ratios, heart rate.
Training: PhysioNet CinC 2017, all 8,528 records, labels N/A/O/noisy.
Validation: stratified 5-fold CV + external MIT-BIH AFDB (never trained on).

| Metric | v1 | v2 |
|---|---|---|
| AFib vs Normal+Other AUC (CV) | 0.935 | 0.964 |
| Quality gate AUC (CV) | — | 0.954 |
| Noisy traces issued AFib score | 66% high | gated: 81% rejected |
| Other-rhythm false-high | 28% | ~12% |
| AFDB external Normal false-high | 14.7% | 6.6% |
| AFDB external AFib missed-low | — | 0.7% |

Operating points: quality reject p>=0.05; borderline p>=0.05; high p>=0.15
(sensitivity 0.859, specificity 0.937 CV). PPV 0.42 @5% prevalence,
0.60 @10% — target high-risk populations; human-confirm every positive.

## Known failure modes (measured, not hypothetical)
- Noise mimics AFib in RR features -> quality gate is load-bearing.
- Other rhythms (ectopy/flutter) remain main false-positive source.
- Some patients' normal rhythm is irregular (AFDB 08219) -> personal
  baseline + clinician confirmation mitigate.
- Paroxysmal AFib hides in single 30s snapshots -> repeat-recording protocol.
- Field traces (CHW-recorded, tremor/dry skin) unvalidated -> pilot must measure.

## Deployment notes
- uvicorn agent.api:app; set CARDIA_API_KEY and CARDIA_DB in production.
- Run sweep() on cron (hourly) for escalation.
- Regulatory: AFib-from-signal is a medical device claim (FDA 510(k) /
  EU MDR IIa / Kenya PPB). Pilot as clinician-supervised decision support;
  no diagnostic claims before clearance. See REPORT-2026-12-30.md.
- Model files are pickle: load only from trusted local path; pin
  requirements.txt; retrain via train_v2.py (deterministic seed).

## Evaluator fixes applied 2026-12-30 (hostile architecture + clinical reviews)
Implemented: waveform persistence (compressed, hashed, trace endpoint) for
clinician visual confirmation; model SHA-256 verified at startup, model
version stamped per recording; scoped idempotency (patient+key+payload hash,
409-style error on payload mismatch); guarded state transitions; append-only
outcome history; low-band safety gate (HR outside 50-110, wide QRS, fs
outside validated 200-500 Hz => clinician task, never auto-close); repeated
unreadable (>=2) => clinician review + alternative ECG route; sweep preserves
original due date, escalates by breach tier; risk factors boolean-validated;
CHA2DS2-VA (ESC 2024) provisional pre-confirmation, missing sex named;
differential labelled unvalidated heuristic with dangerous alternatives listed;
fail-closed auth in production; WAL + busy timeout.
Roadmap (not implemented): RBAC/tenant isolation, ONNX signed model,
Postgres, encryption/PHI compliance program, calibration + subgroup +
prospective field validation, device integrations (DICOM/HL7/cuff/watch),
voice/SMS reminders, personal baseline. No claim above this line is roadmap.

## Production hardening batch 2026-12-30 (step by step)
- RBAC API keys (ingest/clinician/readonly/admin) with named actor in audit;
  rate limit 240/min/key; 20MB body cap; 10-min recording cap; queue pagination.
- Model runtime: ONNX only (pickle removed), hash-verified, parity diff <3e-7.
- Calibration measured: bins track observed rate closely (Brier 0.036);
  AUC 0.964, bootstrap 95% CI 0.958-0.970; class rates in validation_v2.json.
- PHI field encryption at rest (Fernet, CARDIA_PHI_KEY) for name/phone;
  no PHI in audit details. Stats: outcomes by band with Wilson 95% CIs.
Remaining: tenant isolation, Postgres, async ingest jobs, prospective field
validation, device integrations, compliance program (consent/retention/DPO).
