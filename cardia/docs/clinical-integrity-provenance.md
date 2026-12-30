# Clinical Integrity and Model Provenance

Status: engineering implemented, clinician-supervised only. No autonomous
diagnosis or treatment. Locked thresholds: quality 0.05, borderline 0.05,
high 0.15 — unchanged.

## What the record can prove
- Per inference: model version, quality/AFib ONNX SHA-256, thresholds,
  input SHA-256, fs, n_samples, band, scores (`inference_provenance`).
  Pre-registry recordings report no provenance; never reconstructed.
- Patient timeline types every entry `ai_screening` vs
  `clinician_decision`; AI output never overwrites clinician conclusion.
  Outcome history append-only.
- Unresolved findings view: age, overdue, open tasks — nothing ages out.
- Disagreement matrix: clinician vs AI band with denominators.
- Referral lifecycle gated on clinician-confirmed AFib, explicit
  destination, guarded transitions, full history.
- Facility metrics with denominators; offline sync states; notification
  outbox queued honestly without a provider (minimum disclosure).
- Integrity verifier (read-only): provenance coverage, waveform hash
  check, orphan tasks, unreadable-scored critical check.

## Remaining honest gaps
- Tenant isolation app-level; Postgres RLS schema written, not executed.
- Docker/CI written, not executed (no Docker binary, no GitHub push yet).
- Apple/Kardia/DICOM parsers BLOCKED on real samples.
- Prospective validation, clinical owner, PPB/DHA/DPIA approvals required
  before any facility pilot. Not clinical validation yet.

## Governing principle (2026-12-31)
Next breakthrough = consistency, traceability, operational safety.
Not additional AI features. Three layers: intelligence / clinical
governance / autonomous coordination, versioned interfaces, agent
never bypasses governance.

## Governance hold + fs envelope decisions (2026-12-31)
- Clinical screening requires granted consent AND known age. Unknown
  consent or unknown age: recording stored, band=held,
  state=on_hold_governance, no score, no inference provenance,
  governance_hold task. Urgent symptoms still escalate. Release
  (POST /recordings/{id}/release-hold, clinician/admin) re-checks the
  gate and scores the stored waveform in place. Declined/withdrawn
  consent still blocks ingest outright. Research/development governed
  by their own approvals.
- fs outside validated 200-500 Hz: unreadable, no AFib/quality score,
  no inference provenance, re-record on supported device. Rationale:
  models validated at 300 Hz; presenting unvalidated scores as
  screening is unsafe. analyze() remains for offline validation only.
