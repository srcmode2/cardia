# External real-data test — MIT-BIH Arrhythmia Database
Date: 2026-12-31 (Dubai). Model `cardia-v2-onnx-3583d4962b34`.
Locked thresholds untouched: quality reject 0.05, borderline 0.05, high 0.15.
No simulation, no synthetic data, no threshold tuning on this dataset.

## Dataset (new to Cardia)
MIT-BIH Arrhythmia Database, PhysioNet `mitdb` v1.0.0, downloaded
2026-12-31 from physionet.org/files/mitdb/1.0.0/ (48 records, .hea/.dat/.atr;
two files initially returned HTTP 502 HTML and were re-downloaded and verified).
Not used in training (CinC 2017) and not the earlier external set (MIT-BIH AFDB).
Raw data kept locally at `data/mitdb/` and excluded from the repo.
Method: `validation/external_mitdb_eval.py` — 30 s non-overlapping windows,
channel 0, fs 360 Hz (inside the validated 200–500 Hz envelope), through
`agent.core.analyze` (quality gate first, unreadable = no AFib score).
Window rhythm label from `.atr` aux-note rhythm segments; ≥80% coverage =
pure, else MIXED. Beat-symbol composition recorded per window.
2,880 windows (60/record). Results: `reports/external-mitdb-results.json`.

## Class imbalance — the headline caveat
- AFIB windows: 245/2,880 (8.5%), concentrated in only **7 of 48 records**
  (201, 202, 203, 210, 217, 219, 221). Window counts massively overstate
  independent evidence: effective AF sample is ~7 patients.
- N (sinus) windows 1,969 (68%); paced (P) 209; MIXED 294; everything else ≤60.
- Accuracy would be meaningless here; all metrics below carry denominators.
- PPV is prevalence- and case-mix-driven: at observed pure-window prevalence
  PPV(high)=230/410=0.561. With sensitivity 0.954 and specificity 0.920
  (all non-AF pure) PPV at 1% prevalence = 0.108, at 5% = 0.386, at 10% = 0.570.
  Against low-ectopy sinus only (specificity 0.993) the same prevalences give
  0.579 / 0.878 / 0.938. **Who is screened matters more than the model.**

## Results by group (bands at locked thresholds)
| Group | n | low | borderline | high | unreadable | coverage | median score |
|---|---|---|---|---|---|---|---|
| AFIB | 245 | 3 | 8 | 230 | 4 | 98.4% | 0.618 |
| N, ectopy <5% | 1,483 | 1,399 | 57 | 10 | 17 | 98.9% | 0.0013 |
| N, ectopy ≥5% | 486 | 235 | 84 | 135 | 32 | 93.4% | 0.047 |
| MIXED rhythm | 294 | 108 | 40 | 117 | 29 | 90.1% | 0.108 |
| Paced (P) | 209 | 182 | 10 | 3 | 14 | 93.3% | 0.0029 |
| Sinus bradycardia (SBR, record 232 only) | 60 | 13 | 38 | 9 | 0 | 100% | 0.100 |
| Bigeminy (B) | 35 | 15 | 3 | 6 | 11 | 68.6% | 0.027 |
| Atrial flutter (AFL) | 16 | 1 | 2 | 11 | 2 | 87.5% | 0.371 |
| Trigeminy (T) | 13 | 6 | 5 | 2 | 0 | 100% | 0.051 |
| VT / SVTA / IVR / VFL | 2/2/3/2 | — | — | 2/1/0/0 | 0/0/3/2 | — | too few to conclude |
| BII / PREX / AB (omitted rows, audit-added) | 21/8/1 | — | — | — | — | — | in overall totals; table rows + these 30 = 2,880 |

- AUC AFIB vs low-ectopy sinus (readable): **0.998** (241 vs 1,466 windows) —
  inflated by within-patient correlation; do not quote as patient-level AUC.
- Sensitivity (high | readable AFIB): 230/241 = 0.954, Wilson 95% [0.920, 0.974].
  Per AF record: 201 18/18, 202 16/17, 203 44/46 readable, 210 52/57,
  217 2/2, 219 43/43, 221 55/58. Missed-low AFIB windows: 3 (203 w7,
  210 w33/w50, HR 75–87, scores 0.024–0.044 — regularised AF, known ceiling).
  Borderline AFIB: 8, all scores 0.076–0.145, i.e. the borderline band works.
- Specificity (not-high | readable non-AF pure): 2,080/2,260 = 0.920
  [0.909, 0.931]; vs low-ectopy sinus only 1,456/1,466 = 0.993 [0.988, 0.996].
- Overall bands: low 1,991, borderline 248, high 527, unreadable 114 (4.0%
  rejection — far below CinC's 15.7%; curated inpatient Holter ≠ field device).

## Failure modes (measured, ranked)
1. **Ectopy dose–response is the dominant false-positive mechanism.**
   Within sinus rhythm, high-band rate by ectopic-beat fraction:
   <1%: 5/1,206 (0.4%); 1–5%: 5/277 (1.8%); 5–10%: 12/176 (6.8%);
   10–20%: 33/147 (22.4%); 20–40%: 68/122 (55.7%); ≥40%: 22/41 (53.7%).
   Median score rises 0.0009 → 0.24 across the same bins. This confirms the
   other-rhythm investigation on independent data with beat-level ground
   truth: RR-irregularity features cannot separate frequent ectopy from AF.
   Raising the threshold would suppress genuine AF (Glen's instruction stands);
   the ectopy-pattern descriptive flag + clinician review is the mitigation.
2. **Per-record false-alert concentration:** 23/41 non-AF records have ≥1
   high window in 30 min; 11/41 have ≥5. Worst: 233 (47/60 high), 208 (43/60),
   222 (32/60, includes AFL), 200 (31/60), 214 (22/60) — all ectopy-heavy.
   A per-window alert design would flood a clinic; per-patient aggregation
   and clinician queue are load-bearing, not optional.
3. **Atrial flutter flags high** (11/16, median 0.371) — clinically adjacent
   (needs clinician review anyway) but must never be labelled AFib.
4. **Sinus bradycardia sits borderline** (38/60 borderline, 9 high, record
   232 only — single patient, do not generalise). Slow regular rhythm with
   pauses mimics irregularity in RR features.
5. **Quality gate behaviour varies by rhythm:** unreadable 1.6% AFIB,
   2.5% sinus, 6.7% paced, 9.9% MIXED, 31.4% bigeminy; IVR/VFL windows
   (3+2) all unreadable — fails safe (no score) but a ventricular rhythm
   producing only "re-record" is a pathway risk if symptoms are absent.
6. **Channel inconsistency:** channel 0 is MLII in 45 records but V5 in
   102/104/114 (180 windows). V5 non-AF windows: 0 high but 10.0% unreadable
   vs MLII 3.7% — lead placement changes coverage; device/lead must be
   recorded and validated per configuration (protocol item, still draft).
7. **Paced rhythm mostly low** (182/209 low, 3 high) despite pacemaker being
   an exclusion in the draft protocol — reassuring, not a reason to drop the
   exclusion without clinical-owner decision.

## Inconsistencies with earlier evidence
- Sensitivity here (0.954) > CinC OOF (0.860): MIT-BIH AF episodes are
  sustained, inpatient, curated; CinC includes short/paroxysmal field-like
  traces. External ≠ representative.
- Rejection 4.0% here vs 15.7% CinC: quality gate tuned on CinC noise;
  field rejection will look like CinC, not MIT-BIH.
- Specificity 0.920 (all non-AF) vs 0.944 CinC OOF: ectopy-enriched case mix
  (this database was selected for arrhythmia) — specificity is a property of
  the screened population, not a constant of the model.

## Verdict
Encouraging external behaviour: AF detection strong, borderline band catches
near-threshold AF, quality gate fails safe. Not clinical validation: 7 AF
patients, 1970s–80s inpatient Holter, single dataset, window correlation.
Ectopy false positives are now quantified with dose–response on independent
beat-labelled data — the top model limitation. Clinician-supervised only;
no autonomous diagnosis or treatment. Next: ectopy-labelled training data
or a validated rhythm-characteristic classifier (separate experimental
version, locked thresholds unchanged), per-patient alert aggregation
evaluation, lead-configuration validation.
