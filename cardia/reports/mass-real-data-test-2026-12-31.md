# Cardia mass real-data test — 2026-12-31

Model `cardia-v2-onnx-3583d4962b34`, locked thresholds quality-reject >= 0.05, borderline >= 0.05, high >= 0.15 (unchanged). Screening only, clinician-supervised; no autonomous diagnosis or treatment. Runtime 1092.6s, 4 parallel shards. Raw aggregates + per-record CinC rows: `reports/mass-real-data-results.json`. Reproduce: `.venv/bin/python -m validation.mass_real_data_test`.

## Honesty frame
- Shipped ONNX was trained on ALL CinC2017: CinC pipeline numbers are **in-sample (optimistic)**. The OOF section is the unbiased record-level read. AFDB is external, never trained on.
- CinC patient identity/demographics are not published; patient shells were consented adults (age 60, consent granted, as the governance gate requires) with sex/risk unknown. No age/sex subgroup is possible on CinC — stated, not faked. The governance_hold_unknown scenario shows unknown consent/age recordings are held unscored.
- Noise arms are artificial perturbations of real records, labelled; they are not field noise. Resampled fs is not a native device front-end.
- Harness reuses one pooled SQLite connection per shard; equivalence vs stock per-call path on 160 records: band mismatches 0, task-kind mismatches (excl. random audit sampling) 0.

## 1. Full CinC2017 through the agent pipeline (n=8,528, in-sample)

| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| Normal (N) | 5050 | 630 (12.5%) | 4232 (83.8%) | 129 (2.6%) | 59 (1.2%) | 0 | 87.5% |
| AFib (A) | 738 | 85 (11.5%) | 1 (0.1%) | 19 (2.6%) | 633 (85.8%) | 0 | 88.5% |
| Other rhythm (O) | 2456 | 297 (12.1%) | 1606 (65.4%) | 287 (11.7%) | 266 (10.8%) | 0 | 87.9% |
| Noisy (~) | 284 | 284 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 | 0.0% |

Overall coverage 84.8%, rejection 15.2%. AUC scored AFib vs Normal+Other 0.9929 (in-sample), AFib vs Normal 0.9984.
- sensitivity_high_readable_afib: 633/653 = 0.969 (Wilson 95% CI [0.9532, 0.9801])
- specificity_not_high_readable_non_afib: 6254/6579 = 0.951 (Wilson 95% CI [0.9451, 0.9556])
- ppv_high_dataset_prevalence: 633/958 = 0.661 (Wilson 95% CI [0.6302, 0.69])
- npv_not_high_readable: 6254/6274 = 0.997 (Wilson 95% CI [0.9951, 0.9979])
- afib_high_frac_of_all_afib_incl_unreadable: 633/738 = 0.858 (Wilson 95% CI [0.8307, 0.8811])
- safety-flagged recordings: 534; urgent HR (>130/<40) escalations: 133; low-band audit sampled: 283
- final states: {'closed_routine': 5564, 'awaiting_rerecord': 1296, 'awaiting_clinician': 1668}

Score quantiles by class (scored only):
- Normal: n=4420 p5=0.0001 p25=0.0002 median=0.0008 p75=0.0041 p95=0.0408
- AFib: n=653 p5=0.2042 p25=0.5776 median=0.8013 p75=0.8968 p95=0.9663
- Other rhythm: n=2159 p5=0.0001 p25=0.0014 median=0.0094 p75=0.0512 p95=0.3376

### Queue task multiplicity (full CinC, distinct unknown-risk shells)
- 4250 tasks from 8528 recordings (0.498 per recording); 5290 recordings generated zero tasks, 559 generated multiple.
- by kind: {'clinician_confirm': 1668, 'rerecord': 1296, 'repeat_recording': 870, 'low_band_audit': 283, 'urgent_symptom_review': 133}
- per-recording distribution: {'0': 5290, '1': 2679, '2': 122, '3': 421, '4': 16}
- borderline: 1321 tasks / 435 recordings {'repeat_recording': 870, 'clinician_confirm': 435, 'urgent_symptom_review': 16}
- high: 1030 tasks / 958 recordings {'clinician_confirm': 958, 'urgent_symptom_review': 72}
- low: 603 tasks / 5839 recordings {'low_band_audit': 283, 'clinician_confirm': 275, 'urgent_symptom_review': 45}
- unreadable: 1296 tasks / 1296 recordings {'rerecord': 1296}
- FINDING (float boundary): unknown risk should raise risk_weight to 2.0 (age-60 shell, 5 unknown factors x0.2) and trigger low-band repeat +2/+4 at threshold >=2.0, but 1.0+0.2*5 = 1.9999999999999998 in binary floating point, so NO low-band repeat tasks fired (low repeat_recording = 0; all 870 repeats are borderline protocol). Unknown-risk and known-no-risk scenarios therefore produce near-identical task loads. Fix belongs to the backend lane (round/epsilon), not a threshold change.
  FIXED after this run: commit 40a1ccb round(w,10) + regression test;
  task counts in this report predate the fix.

### Subgroups (in-sample)
Duration:
- 15-30s: n=596 unreadable 29.9% high 8.4% (AFib high 0.7755, non-AFib high 0.0247)
- 30-45s: n=6521 unreadable 13.7% high 10.8% (AFib high 0.8681, non-AFib high 0.043)
- 45-60s: n=192 unreadable 9.9% high 9.4% (AFib high 0.8889, non-AFib high 0.0559)
- <15s: n=371 unreadable 40.2% high 15.1% (AFib high 0.7031, non-AFib high 0.0478)
- >=60s: n=848 unreadable 6.7% high 15.1% (AFib high 0.9462, non-AFib high 0.0534)
Heart rate (scored only):
- 50-110 bpm: n=6701 high 11.1% (AFib high 0.9583, non-AFib high 0.0452)
- <50 bpm: n=213 high 10.8% (AFib high 1.0, non-AFib high 0.0547)
- >110 bpm: n=318 high 61.0% (AFib high 1.0, non-AFib high 0.2102)
Median duration by class (s): {'N': 30.0, 'A': 30.0, 'O': 30.0, '~': 30.0}

## 2. CinC out-of-fold (unbiased record-level, locked thresholds)

| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| Normal (N) | 5050 | 653 (12.9%) | 4191 (83.0%) | 142 (2.8%) | 64 (1.3%) | 0 | 87.1% |
| AFib (A) | 738 | 87 (11.8%) | 51 (6.9%) | 40 (5.4%) | 560 (75.9%) | 0 | 88.2% |
| Other rhythm (O) | 2456 | 311 (12.7%) | 1593 (64.9%) | 252 (10.3%) | 300 (12.2%) | 0 | 87.3% |
| Noisy (~) | 284 | 284 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 | 0.0% |

Coverage 84.3% (7,193/8,528); AUC scored 0.9671.
- sensitivity_high_readable_afib: 560/651 = 0.860 (Wilson 95% CI [0.8315, 0.8847])
- specificity_not_high_readable_non_afib: 6178/6542 = 0.944 (Wilson 95% CI [0.9385, 0.9497])
- ppv_high_dataset_prevalence: 560/924 = 0.606 (Wilson 95% CI [0.5742, 0.6371])
- npv_not_high_readable: 6178/6269 = 0.986 (Wilson 95% CI [0.9822, 0.9882])
- afib_high_frac_of_all_afib_incl_unreadable: 560/738 = 0.759 (Wilson 95% CI [0.7267, 0.7883])

## 3. Calibration
### OOF (unbiased): n=7193 gate-passed+rhythm-present N/A/O, Brier=0.03416 ECE=0.00675
| bin | n | mean predicted | observed AFib rate |
|---|---:|---:|---:|
| 0.0-0.1 | 6128 | 0.0083 | 0.0121 |
| 0.1-0.2 | 222 | 0.1423 | 0.1532 |
| 0.2-0.3 | 113 | 0.2468 | 0.2478 |
| 0.3-0.4 | 96 | 0.3484 | 0.4583 |
| 0.4-0.5 | 85 | 0.4517 | 0.4706 |
| 0.5-0.6 | 62 | 0.552 | 0.4516 |
| 0.6-0.7 | 80 | 0.6551 | 0.6625 |
| 0.7-0.8 | 102 | 0.7508 | 0.7353 |
| 0.8-0.9 | 159 | 0.8568 | 0.8553 |
| 0.9-1.0 | 146 | 0.9363 | 0.9521 |

### Pipeline in-sample: n=7232 Brier=0.01973 ECE=0.0169
| bin | n | mean predicted | observed AFib rate |
|---|---:|---:|---:|
| 0.0-0.1 | 6151 | 0.0087 | 0.0013 |
| 0.1-0.2 | 215 | 0.1431 | 0.1163 |
| 0.2-0.3 | 118 | 0.2476 | 0.2034 |
| 0.3-0.4 | 85 | 0.3493 | 0.3294 |
| 0.4-0.5 | 67 | 0.4482 | 0.4776 |
| 0.5-0.6 | 76 | 0.5434 | 0.7237 |
| 0.6-0.7 | 71 | 0.6508 | 0.8028 |
| 0.7-0.8 | 110 | 0.7543 | 0.8727 |
| 0.8-0.9 | 177 | 0.8532 | 0.9435 |
| 0.9-1.0 | 162 | 0.9409 | 0.9938 |

Note: calibration is at CinC dataset prevalence (~9.7% AFib among scored N/A/O); it does not transfer to low-prevalence screening, where PPV collapses (see prior decision-curve work).

## 4. AFDB external through full pipeline

1861 pure-rhythm 30s windows from 23 usable records (skipped: ['00735', '03665'] — truncated local download), 250 Hz, channel 0, max 6 windows/segment.
| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| AFIB (AFIB) | 889 | 67 (7.5%) | 8 (0.9%) | 15 (1.7%) | 799 (89.9%) | 0 | 92.5% |
| Normal (N) | 972 | 24 (2.5%) | 817 (84.1%) | 52 (5.3%) | 79 (8.1%) | 0 | 97.5% |

Coverage 95.1%; window AUC scored 0.9794; record x rhythm units 44, unit AUC (median score) 1.0, unit sensitivity 100.0%, unit specificity 95.2%.
- worst normal units (highest median): [('04015', 0.2774), ('06995', 0.1172), ('08219', 0.0736), ('05121', 0.0077), ('04126', 0.0073)]
- worst AFIB units (lowest median): [('06453', 0.4629), ('07859', 0.5065), ('08215', 0.5429), ('08378', 0.699), ('04936', 0.7128)]
- tasks: 1267 from 1861 windows {'clinician_confirm': 956, 'repeat_recording': 134, 'rerecord': 91, 'low_band_audit': 51, 'urgent_symptom_review': 35}; zero-task windows 764, multiple-task 102
- Limit: pure-rhythm windows only; same patient can contribute AFIB and N units; ambulatory 250 Hz Holter lead, not clinic single-lead device. Unit AUC on 44 units must not be read as certainty.

## 5. Robustness (stratified 200/class N/A/O, >=30s records, in-sample)

| condition | coverage | AUC scored | N high | A high | O high | A unreadable | band changed vs native |
|---|---:|---:|---:|---:|---:|---:|---:|
| crop_10s | 80.7% | 0.9491 | 0.0% | 68.0% | 6.5% | 17.0% | 23.7% |
| crop_20s | 86.3% | 0.9728 | 1.5% | 80.0% | 10.0% | 12.5% | 14.0% |
| crop_30s | 90.3% | 0.9887 | 1.0% | 88.5% | 11.5% | 8.5% | 2.3% |
| hum50_snr0db | 46.3% | 0.9784 | 0.0% | 45.0% | 8.0% | 52.0% | 47.5% |
| hum50_snr10db | 75.7% | 0.9864 | 0.5% | 74.0% | 10.0% | 23.0% | 17.3% |
| muscle_snr0db | 18.7% | 0.9719 | 0.5% | 20.5% | 3.0% | 78.0% | 74.5% |
| muscle_snr10db | 65.8% | 0.9906 | 0.0% | 61.5% | 6.0% | 35.5% | 28.2% |
| native_300hz | 90.7% | 0.9897 | 1.0% | 90.0% | 12.0% | 7.5% | 0.0% |
| resampled_250hz | 84.0% | 0.9837 | 0.5% | 80.5% | 9.5% | 15.0% | 10.2% |
| resampled_500hz | 83.8% | 0.9841 | 0.5% | 81.0% | 11.0% | 14.5% | 10.2% |
| wander03_snr0db | 79.7% | 0.9895 | 0.0% | 80.5% | 9.0% | 16.5% | 12.0% |
| wander03_snr10db | 85.5% | 0.9901 | 0.5% | 84.5% | 11.0% | 13.0% | 5.2% |

Paired flips vs native (AFib high->low/unreadable / non-AFib ->high):
- crop_10s: 35 / 2
- crop_20s: 17 / 7
- crop_30s: 2 / 1
- hum50_snr0db: 88 / 4
- hum50_snr10db: 32 / 2
- muscle_snr0db: 139 / 5
- muscle_snr10db: 55 / 2
- resampled_250hz: 17 / 2
- resampled_500hz: 15 / 3
- wander03_snr0db: 18 / 0
- wander03_snr10db: 11 / 0

## 6. Task multiplicity scenarios (same 160 records, first 40/class)

- single_patient_unknown: 118 tasks, by kind {'clinician_confirm': 102, 'repeat_recording': 10, 'low_band_audit': 4, 'rerecord': 1, 'urgent_symptom_review': 1}, zero-task 53, multiple-task 6, per-recording {'0': 53, '1': 101, '2': 1, '3': 5}
- distinct_known_no_risk: 119 tasks, by kind {'rerecord': 58, 'clinician_confirm': 45, 'repeat_recording': 10, 'low_band_audit': 5, 'urgent_symptom_review': 1}, zero-task 52, multiple-task 6, per-recording {'0': 52, '1': 102, '2': 1, '3': 5}
- stock_distinct_unknown: 117 tasks, by kind {'rerecord': 58, 'clinician_confirm': 45, 'repeat_recording': 10, 'low_band_audit': 3, 'urgent_symptom_review': 1}, zero-task 54, multiple-task 6, per-recording {'0': 54, '1': 100, '2': 1, '3': 5}
- pooled_distinct_unknown: 120 tasks, by kind {'rerecord': 58, 'clinician_confirm': 45, 'repeat_recording': 10, 'low_band_audit': 6, 'urgent_symptom_review': 1}, zero-task 51, multiple-task 6, per-recording {'0': 51, '1': 103, '2': 1, '3': 5}
- governance_hold_unknown: 160 tasks, by kind {'governance_hold': 160}, zero-task 0, multiple-task 0, per-recording {'1': 160}

Note: scenario counts (117-120) differ from the earlier 132-task 160-record
batch: different patient shells (consented age-60, unknown risk), audit
sampling randomness, and pre-float-fix repeat behaviour. Not comparable
as a regression. Reading: borderline = clinician + repeat +2/+4 (3 tasks); high = clinician (1, +urgent if HR extreme); unreadable = rerecord first time per patient, clinician_confirm on repeats (single-patient scenario shows the escalation); low = 0 tasks unless safety-flagged (clinician_confirm), urgent HR, or audit-sampled (~1-in-20); unknown-risk repeat +2/+4 was intended but did not fire due to the float-boundary finding above. Task counts exceeding readable recordings are therefore expected workflow multiplicity, now documented per kind/band.

## 7. Weaknesses measured (not fixed here; thresholds locked)
- Other-rhythm false positives remain the dominant error: see OOF Other high rate above; single-lead information ceiling per prior investigation. Do not raise threshold to suppress (Glen instruction).
- Coverage loss: ~1 in 7 CinC records unreadable OOF; AFib coverage loss directly caps detection. Repeat-recording completion in the field is unmeasured.
- Unknown-risk repeat protocol silently never fired (float boundary, section 1) — FIXED post-run (40a1ccb). Intake completeness still matters for priority/CHA completeness.
- Short crops and resampled fs degrade coverage/AUC (table above); 10s recordings are materially weaker. Native-device fs behaviour unproven.
- Noise arms fail mostly safe (unreadable) but scored survivors are a selected subset; AUC under noise is survivorship-biased.
- No age/sex/site/device subgroups available in CinC/AFDB headers; fairness and site drift remain unmeasured. Prospective, clinician-supervised evaluation is still required; this is not clinical validation.
