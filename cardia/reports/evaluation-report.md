# Cardia evaluation report (real data)

Production system at locked thresholds (quality 0.05, borderline 0.05, high 0.15). The override candidate is not evaluated here. Retrospective screening evaluation, not clinical validation.

## 1. Accuracy: untouched CPSC 2021 holdout

Source: reports/qgate-windows-untouched.csv (CPSC 2021 indices >= 1000, untouched holdout). 2308 windows from 209 recordings (2168 AF, 140 NSR). Positive = AF flagged `high`.

### Confusion matrix (all windows, unreadable = not flagged)

| | Flagged high | Not flagged |
|---|---|---|
| AF (true) | TP 1467 | FN 701 |
| NSR (true) | FP 5 | TN 135 |

- Sensitivity 0.6767 (Wilson95 [0.6567, 0.696]; cluster bootstrap [0.6225, 0.7274])
- Specificity 0.9643 (Wilson95 [0.9191, 0.9847]; cluster bootstrap [0.9124, 1.0])
- PPV 0.9966, NPV 0.1615 (these depend on this sample's prevalence, which is not population prevalence)

### Readable-only view (unreadable windows excluded)

- TP 1467, FN 25, FP 5, TN 116; sensitivity 0.9832, specificity 0.9587
- This view is conditional on the gate accepting the window. It does not describe the 30% of windows the gate rejects, so it is not the system's headline sensitivity.

### ROC-AUC (ungated AF score)

- AUC on 2183 windows with an ungated score: 0.988 (cluster bootstrap95 [0.9762, 0.9965])
- 125 windows have no ungated score (live gate rejected them before rhythm analysis) and are excluded from AUC only.

### Per-class results

| Class | n | flagged high | borderline | low | unreadable |
|---|---|---|---|---|---|
| AF | 2168 | 1467 | 20 | 5 | 676 |
| NSR | 140 | 5 | 11 | 105 | 19 |

## 2. Failure analysis

- Unreadable windows: 695 (30.11%), by live gate reason: {'accepted': 1613, 'quality_reject': 690, 'too_few_beats': 5}
- AF misses by reason: {'quality_reject': 671, 'accepted': 25, 'too_few_beats': 5}; by band: {'unreadable': 676, 'borderline': 20, 'low': 5}; median quality of misses 0.622
- NSR false alarms: 5 windows in 3 recordings: ['data_90_1', 'data_96_8', 'data_96_9']
- NSR evidence is weak: only 140 NSR windows exist in this holdout.

## 3. Processing speed (real CinC recordings)

- 200 records, errors 0; median 4.93 ms, p95 7.65 ms, max 8.58 ms
- About 200.49 records per second on one thread (2 CPUs, Linux-6.18.44-fc-v5796-aarch64-with-glibc2.39)
- Band counts on these records: {'low': 138, 'unreadable': 33, 'high': 21, 'borderline': 8}. Early-rejected records are fast, so the median does not describe a full-pipeline run alone.
- Speed only. These recordings were used in training, so band counts are not an accuracy result.

## 4. Not in this report

- Patient-level sensitivity and specificity: CPSC windows lack a patient-level mapping in this repo; CinC has no patient IDs.
- CinC per-class confusion (`confusion_cinc_oof.json`): its inputs `data/features_v2.json` and `data/oof_scores_v2.json` are not in this checkout, so it cannot be reproduced here and is not used.
- Longer, noisy and real-world recordings, API concurrency throughput, and prospective clinician validation: not done in this run.
