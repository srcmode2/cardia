# Cardia Clinical Integrity & Model Provenance — report

Date: 2026-12-31 (overnight). Clinician-supervised screening only.
No autonomous diagnosis/treatment. Locked thresholds unchanged
(quality 0.05, borderline 0.05, high 0.15). Suite at time of writing: 67 passed (grew later; see overnight report)
(`.venv/bin/python -m pytest agent/ validation/test_drift.py -q`).

## Acceptance criteria — evidence

1. **Exact model on live page identified** — `cardia-standalone.html`
   banner: active engine `cardia-v1-logistic-standalone`, 8 RR/HRV
   features, bands 0.20/0.50. Backend v2 explicitly not running there.
2. **Active vs historical metrics separated** — standalone validation
   panel split v1 (AUC 0.968/0.935) vs backend v2 (0.964/0.954);
   `docs/model-card-and-validation-report.md` "Active vs historical".
3. **Model + protocol version on every recording** — ingest stamps
   model_version, protocol_version (0.1-draft), preprocessing_version,
   thresholds_locked, environment, validation_report; DB columns
   environment/model_version/protocol_version. Test:
   `test_every_recording_stamps_model_protocol_environment`.
   Queue + clinician UI display model/protocol/environment.
4. **HR escalation discrepancy** — unified 130/40 in protocol.py,
   clinical.py, reasoning copy (was 150 in one string). Protocol still
   DRAFT: needs named clinical owner approval — PARTIAL by governance,
   not engineering.
5. **Incomplete CHA2DS2-VA never zero** — status incomplete, score None,
   partial_score + missing_inputs; unknown risk factors raise queue
   priority. Tests: `test_incomplete_cha_never_zero_and_unknown_risk_raises_priority`.
6. **Borderline repeat reconciliation** — protocol [2,4], real borderline
   record produces exactly repeat tasks due day +2/+4 with matching
   detail text. Test: `test_borderline_repeat_schedule_reconciled`.
7. **Research vs clinical separation** — environment flag
   clinical/research/development validated; research/development create
   no clinical tasks (incl. urgent-symptom), queue filters clinical only.
   Test: `test_research_recording_never_enters_clinical_queue`.
8. **Clinician decisions vs AI independently stored** — outcomes +
   append-only outcome_history separate from recording detail/provenance;
   timeline types ai_screening vs clinician_decision.
9. **Urgent / incomplete / duplicate / failed-notification tests** —
   urgent syncope overrides low band (priority ≥10); duplicate ingest
   idempotent, no duplicate tasks; notification failure retry-bounded,
   escalates at 3, never closes tasks (`notification_failed`).
10. **This report** with evidence per item.

## Honest limits
- Protocol 0.1-draft unapproved; no named clinical owner yet.
- Tenant isolation app-level; Postgres RLS schema not executed.
- Docker/CI written, not executed. No notification provider.
- Apple/Kardia/DICOM BLOCKED on verified samples.
- Prospective validation, PPB/DHA/DPIA, ethics: required before pilot.
- Register: 30 PASS / 17 PARTIAL / 3 BLOCKED (unchanged counts;
  integrity batches strengthen evidence, do not inflate status).
