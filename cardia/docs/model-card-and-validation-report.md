# Cardia model card & validation report

## Active vs historical engines (read first)
- **Backend (clinical pathway):** `cardia-v2-onnx-3583d4962b34`, gradient
  boosting below, locked bands 0.05/0.15. Metrics in this card are v2.
- **Standalone page (`cardia-standalone.html`):** `cardia-v1-logistic-standalone`,
  8-feature RR/HRV logistic, bands 0.20/0.50, AUC 0.968/0.935. V2 metrics
  do NOT validate v1 page results, and vice versa.
- Every backend recording stamps model_version, protocol_version,
  preprocessing_version, thresholds_locked, environment.

## Model
- Two gradient-boosting models (HistGradientBoosting, 300 iters, lr 0.06,
  depth 3), exported ONNX, SHA-256 verified at startup
  (quality `45896fd50e8683f2...`,
  afib `3583d4962b343838...`).
- Quality gate first: 9 signal-quality features; unreadable => re-record,
  **no AFib score issued**. Reject threshold p>=0.05.
- AFib model: 17 measured RR/rhythm features (CV, RMSSD, entropy,
  turning-point, short-long ectopy pattern, autocorrelation, Poincare,
  QRS width, HR). Bands: low <0.05,
  borderline 0.05-0.15,
  high >=0.15.
- Intended use: targeted AFib **screening/triage** in clinics without
  cardiologists; clinician visually confirms every positive on the stored
  waveform. Not diagnosis, not autonomous treatment, not mass screening.

## Training data
PhysioNet CinC 2017 single-lead ECG, 300 Hz, all 8,528 records
(N 5,050 / A 738 / O 2,456 / noisy 284). No AFDB data in training.
HuBERT-ECG frozen embeddings measured worse for AFib (AUC 0.822 vs 0.976
signal features, AFib-vs-Normal subset) and are not shipped; its licence is
CC BY-NC research-only.

## Measured performance (real data; see lane report for full tables)
| measure | value | basis |
|---|---|---|
| AFib AUC | 0.964 (95% CI 0.9576-0.9702) | 5-fold CV, A vs N+O |
| Quality AUC | 0.954 | 5-fold CV, noisy vs usable |
| Calibration Brier | 0.036 | OOF |
| AFDB unit AUC | 1.000 (CI 1.000-1.000) | external, record x rhythm |
| AFDB AFIB windows high | 89.9% | external, % of all 889 AFIB windows incl. 7.5% unreadable |
| AFDB N windows high | 8.1% | external, % of all 972 N windows incl. 2.5% unreadable |
| Other-rhythm high (OOF) | 14.0% | of gate-passed+rhythm-present Other (300/2,145); 14.9% of rhythm-present incl. gate-rejected (338/2,272); 12.2% of all Other (300/2,456). Main FP source |
| Normal high (OOF) | 1.5% | of gate-passed+rhythm-present Normal (64/4,397); 2.0% of rhythm-present incl. gate-rejected (94/4,633) |
| AFib low = missed (OOF) | 7.8% | of gate-passed+rhythm-present AFib (51/651); repeat protocol mitigates |
| Noisy rejected @shipped t | 81.0% | OOF |
| Usable rejected @shipped t | N 8.5%, A 8.8%, O 8.5% | re-record burden |

PPV by prevalence and decision curves: lane report task 26. At 1% prevalence
most positives are false; screen targeted high-risk groups and confirm.

## Robustness measured
- fs 250/500 resampled, duration 10/30/60 s, artificial hum/wander/muscle
  SNR curves: lane report tasks 22-24 (in-sample CinC; stress curves, not
  field equivalence).

## Known failure modes
- Other rhythms (ectopy/flutter pattern) = main false positives.
- Irregular normal rhythm in some patients (AFDB worst units in lane report).
- Paroxysmal AFib missed in single snapshots; borderline/low high-risk
  repeat protocol required.
- Noise mimics AFib; quality gate is load-bearing and rejects some usable
  traces (re-record burden above).
- Unvalidated: field/CHW traces, devices, demographics, paediatric,
  paced rhythms, symptoms. Enforce intended-use envelope in software.

## Monitoring
`validation/drift.py` PSI drift on scores/features with human-review
triggers; live outcomes-by-band with Wilson CIs in agent stats.
Pre-registered pilot stopping rules still required before clinical use.

## Regulatory
AFib-from-signal is medical-device software (FDA 510(k) / EU MDR IIa /
Kenya PPB routes). Until cleared/registered: clinician-supervised pilot or
research protocol only, named accountable clinician, no diagnostic claims.
