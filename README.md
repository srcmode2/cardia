# Everest startup products

## Cardia — autonomous cardiac screening agent
Quality-gated single-lead ECG ingest, danger-ordered clinician queue,
referral + follow-up tasks, audit trail, reasoning layer.
Backend: `cardia/agent/` (FastAPI + ONNX models, hash-verified).
Validation: AFib AUC 0.964 (95% CI 0.958-0.970), quality AUC 0.954,
calibration + external MIT-BIH AFDB in `cardia/ARCHITECTURE.md`.
Screening only, clinician confirms. Not a diagnosis.

## Resona — acoustic baseline monitoring
Enroll a machine's normal sound, scan for deviation (physics + CLAP fusion),
agent triage and route planning. Validated on DCASE/MIMII, mean AUC 0.729.

No demo data in either product. Datasets excluded (licence/size);
download scripts and measured results included.
