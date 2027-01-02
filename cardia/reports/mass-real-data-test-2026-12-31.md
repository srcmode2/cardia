# Cardia mass real-data test — 2026-12-31

Model `cardia-v2-onnx-3583d4962b34`, locked thresholds quality-reject >= 0.05, borderline >= 0.05, high >= 0.15 (unchanged). Screening only, clinician-supervised; no autonomous diagnosis or treatment. Runtime 8.9s, 4 parallel shards. Raw aggregates + per-record CinC rows: `reports/mass-real-data-results.json`. Reproduce: `.venv/bin/python -m validation.mass_real_data_test`.

## Honesty frame
- Shipped ONNX was trained on ALL CinC2017: CinC pipeline numbers are **in-sample (optimistic)**. The OOF section is the unbiased record-level read. AFDB is external, never trained on.
- CinC patient identity/demographics are not published; patient shells were consented adults (age 60, consent granted, as the governance gate requires) with sex/risk unknown. No age/sex subgroup is possible on CinC — stated, not faked. The governance_hold_unknown scenario shows unknown consent/age recordings are held unscored.
- Artificial noise arms were removed. Noise evidence is real NSTDB noise in the v4 analysis. Resampled fs is not a native device front-end.
- Harness reuses one pooled SQLite connection per shard; equivalence vs stock per-call path on 160 records: band mismatches 0, task-kind mismatches (excl. random audit sampling) 0.

## 1. Full CinC2017 through the agent pipeline (n=8,528, in-sample)

| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| Normal (N) | 5050 | 640 (12.7%) | 4223 (83.6%) | 128 (2.5%) | 59 (1.2%) | 0 | 87.3% |
| AFib (A) | 738 | 86 (11.7%) | 1 (0.1%) | 19 (2.6%) | 632 (85.6%) | 0 | 88.3% |
| Other rhythm (O) | 2456 | 300 (12.2%) | 1604 (65.3%) | 287 (11.7%) | 265 (10.8%) | 0 | 87.8% |
| Noisy (~) | 284 | 284 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 | 0.0% |

Overall coverage 84.6%, rejection 15.4%. AUC scored AFib vs Normal+Other 0.993 (in-sample), AFib vs Normal 0.9983.
- sensitivity_high_readable_afib: 632/652 = 0.969 (Wilson 95% CI [0.9531, 0.9801])
- specificity_not_high_readable_non_afib: 6242/6566 = 0.951 (Wilson 95% CI [0.9451, 0.9556])
- ppv_high_dataset_prevalence: 632/956 = 0.661 (Wilson 95% CI [0.6305, 0.6904])
- npv_not_high_readable: 6242/6262 = 0.997 (Wilson 95% CI [0.9951, 0.9979])
- afib_high_frac_of_all_afib_incl_unreadable: 632/738 = 0.856 (Wilson 95% CI [0.8292, 0.8798])
- safety-flagged recordings: 8528; urgent HR (>130/<40) escalations: 133; low-band audit sampled: 292
- final states: {'awaiting_clinician': 8528}

Score quantiles by class (scored only):
- Normal: n=4410 p5=0.0001 p25=0.0002 median=0.0008 p75=0.0041 p95=0.0408
- AFib: n=652 p5=0.2038 p25=0.5773 median=0.8008 p75=0.8967 p95=0.9664
- Other rhythm: n=2156 p5=0.0001 p25=0.0014 median=0.0095 p75=0.0512 p95=0.3368

### Queue task multiplicity (full CinC, distinct unknown-risk shells)
- 22697 tasks from 8528 recordings (2.661 per recording); 0 recordings generated zero tasks, 7644 generated multiple.
- by kind: {'repeat_recording': 12434, 'clinician_confirm': 8528, 'rerecord': 1310, 'low_band_audit': 292, 'urgent_symptom_review': 133}
- per-recording distribution: {'1': 884, '2': 1424, '3': 5915, '4': 305}
- borderline: 1318 tasks / 434 recordings {'repeat_recording': 868, 'clinician_confirm': 434, 'urgent_symptom_review': 16}
- high: 1028 tasks / 956 recordings {'clinician_confirm': 956, 'urgent_symptom_review': 72}
- low: 17731 tasks / 5828 recordings {'repeat_recording': 11566, 'clinician_confirm': 5828, 'low_band_audit': 292, 'urgent_symptom_review': 45}
- unreadable: 2620 tasks / 1310 recordings {'clinician_confirm': 1310, 'rerecord': 1310}
- UPDATE 2027-01-02 (repeat protocol): the float-boundary finding in the 2026-12-31 committed report is resolved. Sequential 0.2 additions gave 1.9999999999999998 < 2.0, so unknown-risk low-band repeat tasks never fired (low repeat_recording = 0 then; all 870 repeats were borderline protocol). `core.risk_weight` now rounds (`round(w, 10)`), restoring exactly 2.0 for the age-60 shell with 5 unknown factors, and the intended low-band repeat +2/+4 protocol fires: low repeat_recording = 11566 in this run. Unknown-risk shells therefore now generate materially more tasks than known-no-risk shells (section 6); no threshold was changed.

### Subgroups (in-sample)
Duration:
- 15-30s: n=596 unreadable 29.9% high 8.4% (AFib high 0.7755, non-AFib high 0.0247)
- 30-45s: n=6521 unreadable 13.7% high 10.8% (AFib high 0.8681, non-AFib high 0.043)
- 45-60s: n=192 unreadable 9.9% high 9.4% (AFib high 0.8889, non-AFib high 0.0559)
- <15s: n=371 unreadable 43.9% high 14.6% (AFib high 0.6875, non-AFib high 0.0435)
- >=60s: n=848 unreadable 6.7% high 15.1% (AFib high 0.9462, non-AFib high 0.0534)
Heart rate (scored only):
- 50-110 bpm: n=6690 high 11.1% (AFib high 0.9583, non-AFib high 0.0452)
- <50 bpm: n=213 high 10.8% (AFib high 1.0, non-AFib high 0.0547)
- >110 bpm: n=315 high 61.0% (AFib high 1.0, non-AFib high 0.2065)
Median duration by class (s): {'N': 30.0, 'A': 30.0, 'O': 30.0, '~': 30.0}

## 2. CinC out-of-fold (unbiased record-level, locked thresholds)

| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| Normal (N) | 5050 | 653 (12.9%) | 4191 (83.0%) | 142 (2.8%) | 64 (1.3%) | 0 | 87.1% |
| AFib (A) | 738 | 87 (11.8%) | 51 (6.9%) | 40 (5.4%) | 560 (75.9%) | 0 | 88.2% |
| Other rhythm (O) | 2456 | 311 (12.7%) | 1593 (64.9%) | 252 (10.3%) | 300 (12.2%) | 0 | 87.3% |
| Noisy (~) | 284 | 284 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 | 0.0% |

Coverage 84.4%; AUC scored 0.9671.
- sensitivity_high_readable_afib: 560/651 = 0.860 (Wilson 95% CI [0.8315, 0.8847])
- specificity_not_high_readable_non_afib: 6178/6542 = 0.944 (Wilson 95% CI [0.9385, 0.9497])
- ppv_high_dataset_prevalence: 560/924 = 0.606 (Wilson 95% CI [0.5742, 0.6371])
- npv_not_high_readable: 6178/6269 = 0.986 (Wilson 95% CI [0.9822, 0.9882])
- afib_high_frac_of_all_afib_incl_unreadable: 560/738 = 0.759 (Wilson 95% CI [0.7267, 0.7883])

## 3. Calibration
### OOF (unbiased): n=7193 Brier=0.03416 ECE=0.00675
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

### Pipeline in-sample: n=7218 Brier=0.0197 ECE=0.017
| bin | n | mean predicted | observed AFib rate |
|---|---:|---:|---:|
| 0.0-0.1 | 6139 | 0.0087 | 0.0013 |
| 0.1-0.2 | 215 | 0.1431 | 0.1163 |
| 0.2-0.3 | 118 | 0.2476 | 0.2034 |
| 0.3-0.4 | 85 | 0.3493 | 0.3294 |
| 0.4-0.5 | 67 | 0.4482 | 0.4776 |
| 0.5-0.6 | 76 | 0.5434 | 0.7237 |
| 0.6-0.7 | 70 | 0.6507 | 0.8143 |
| 0.7-0.8 | 110 | 0.7543 | 0.8727 |
| 0.8-0.9 | 177 | 0.8532 | 0.9435 |
| 0.9-1.0 | 161 | 0.9408 | 0.9938 |

Note: calibration is at CinC dataset prevalence (~9.7% AFib among scored N/A/O); it does not transfer to low-prevalence screening, where PPV collapses (see prior decision-curve work).

## 4. AFDB external through full pipeline

1861 pure-rhythm 30s windows from 23 usable records (skipped: ['00735', '03665'] — truncated local download), 250 Hz, channel 0, max 6 windows/segment.
| class | n | unreadable | low | borderline | high | held | coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| AFIB (AFIB) | 889 | 68 (7.6%) | 8 (0.9%) | 15 (1.7%) | 798 (89.8%) | 0 | 92.3% |
| Normal (N) | 972 | 24 (2.5%) | 817 (84.1%) | 52 (5.3%) | 79 (8.1%) | 0 | 97.5% |

Coverage 95.1%; window AUC scored 0.9794; record x rhythm units 44, unit AUC (median score) 1.0, unit sensitivity 100.0%, unit specificity 95.2%.
- worst normal units (highest median): [('04015', 0.2774), ('06995', 0.1172), ('08219', 0.0736), ('05121', 0.0077), ('04126', 0.0073)]
- worst AFIB units (lowest median): [('06453', 0.4629), ('07859', 0.5065), ('08215', 0.5429), ('08378', 0.699), ('04936', 0.7128)]
- tasks: 3804 from 1861 windows {'clinician_confirm': 1861, 'repeat_recording': 1774, 'rerecord': 92, 'low_band_audit': 42, 'urgent_symptom_review': 35}; zero-task windows 0, multiple-task 1014
- Limit: pure-rhythm windows only; same patient can contribute AFIB and N units; ambulatory 250 Hz Holter lead, not clinic single-lead device. Unit AUC on 44 units must not be read as certainty.

## 5. Robustness (stratified 200/class N/A/O, >=30s records, in-sample)

| condition | coverage | AUC scored | N high | A high | O high | A unreadable | band changed vs native |
|---|---:|---:|---:|---:|---:|---:|---:|
| crop_10s | 80.7% | 0.9491 | 0.0% | 68.0% | 6.5% | 17.0% | 23.7% |
| crop_20s | 86.3% | 0.9728 | 1.5% | 80.0% | 10.0% | 12.5% | 14.0% |
| crop_30s | 90.3% | 0.9887 | 1.0% | 88.5% | 11.5% | 8.5% | 2.3% |
| native_300hz | 90.7% | 0.9897 | 1.0% | 90.0% | 12.0% | 7.5% | 0.0% |
| resampled_250hz | 84.0% | 0.9837 | 0.5% | 80.5% | 9.5% | 15.0% | 10.2% |
| resampled_500hz | 83.8% | 0.9841 | 0.5% | 81.0% | 11.0% | 14.5% | 10.2% |

Paired flips vs native (AFib high->low/unreadable / non-AFib ->high):
- crop_10s: 35 / 2
- crop_20s: 17 / 7
- crop_30s: 2 / 1
- resampled_250hz: 17 / 2
- resampled_500hz: 15 / 3

## 6. Task multiplicity scenarios (same 160 records, first 40/class)

- single_patient_unknown: 349 tasks, by kind {'clinician_confirm': 217, 'repeat_recording': 128, 'low_band_audit': 2, 'rerecord': 1, 'urgent_symptom_review': 1}, zero-task 0, multiple-task 123, per-recording {'1': 37, '2': 59, '3': 62, '4': 2}
- distinct_known_no_risk: 231 tasks, by kind {'clinician_confirm': 160, 'rerecord': 58, 'repeat_recording': 10, 'low_band_audit': 2, 'urgent_symptom_review': 1}, zero-task 0, multiple-task 66, per-recording {'1': 94, '2': 61, '3': 5}
- stock_distinct_unknown: 348 tasks, by kind {'clinician_confirm': 160, 'repeat_recording': 128, 'rerecord': 58, 'low_band_audit': 1, 'urgent_symptom_review': 1}, zero-task 0, multiple-task 123, per-recording {'1': 37, '2': 59, '3': 63, '4': 1}
- pooled_distinct_unknown: 352 tasks, by kind {'clinician_confirm': 160, 'repeat_recording': 128, 'rerecord': 58, 'low_band_audit': 5, 'urgent_symptom_review': 1}, zero-task 0, multiple-task 123, per-recording {'1': 37, '2': 59, '3': 59, '4': 5}
- governance_hold_unknown: 160 tasks, by kind {'governance_hold': 160}, zero-task 0, multiple-task 0, per-recording {'1': 160}

Reading: borderline = clinician + repeat +2/+4 (3 tasks); high = clinician (1, +urgent if HR extreme); unreadable = rerecord first time per patient, clinician_confirm on repeats (single-patient scenario shows the escalation); low = clinician_confirm plus, for high-risk/unknown-risk shells, repeat +2/+4, plus audit-sampled (~1-in-20) and urgent-HR tasks where flagged; unknown-risk repeat +2/+4 fires for unknown-risk shells since the rounding fix (40a1ccb) (section 1), so unknown-risk scenarios carry the full low-band repeat load while known-no-risk shells do not. Task counts exceeding readable recordings are therefore expected workflow multiplicity, now documented per kind/band.

## 7. Weaknesses measured (not fixed here; thresholds locked)
- Other-rhythm false positives remain the dominant error: see OOF Other high rate above; single-lead information ceiling per prior investigation. Do not raise threshold to suppress (Glen instruction).
- Coverage loss: ~1 in 7 CinC records unreadable OOF; AFib coverage loss directly caps detection. Repeat-recording completion in the field is unmeasured.
- Unknown-risk repeat protocol: FIXED in 40a1ccb, verified 2027-01-02 (section 1). The float-boundary dead code is gone; unknown-all-factors shells now correctly reach weight 2.0 and fire low-band repeat +2/+4. Consequence to monitor: unknown-risk intake now creates substantially more repeat work (see section 6 scenario gap), so intake completeness affects queue load as well as priority/CHA completeness.
- Short crops and resampled fs degrade coverage/AUC (table above); 10s recordings are materially weaker. Native-device fs behaviour unproven.
- Noise arms fail mostly safe (unreadable) but scored survivors are a selected subset; AUC under noise is survivorship-biased.
- No age/sex/site/device subgroups available in CinC/AFDB headers; fairness and site drift remain unmeasured. Prospective, clinician-supervised evaluation is still required; this is not clinical validation.
