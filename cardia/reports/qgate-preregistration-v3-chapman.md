# Pre-registration v3: quality-gate candidate on the Chapman systematic sample (NSR false alarms)

Committed BEFORE any per-record override feature is computed. Addresses the open item "NSR false-alarm evidence is weak".

## Why this population
- The CPSC untouched holdout had 140 NSR windows, too few to detect a 0.5-point rise.
- The Chapman recomputed sample (11,963 records, 40 systematic offsets of the deduplicated universe, `cardia/reports/external-chapman-results-combined.json`) has 1,579 SR-only records, and 465 AFIB records.
- Declared differences from the CPSC test: 10-second, 500 Hz records (not 30-second, 250 Hz windows). The override rule was selected on CPSC development data only. Chapman records were not used to select it. Chapman was used earlier for the transfer experiment, but not for gate selection.

## Frozen rule (same as qgate v2)
- Accept = live gate accepts (quality score < 0.05), OR (template_corr >= 0.90 AND wander_ratio <= 0.10).
- Template correlation and wander come from `engine2.sqi_features` on the full record at 500 Hz (median-centred, as in the live gate).
- High = accepted AND ungated AF score >= 0.15, where the ungated score is `rhythm_features` then the AF model, the same model and threshold as the live gate.

## Comparator
- Existing gate: accepted = quality score < 0.05. High as above.

## Endpoints and criteria (exact counts, no rounding)
1. Primary: SR-only false-alarm rate, candidate minus existing, in percentage points. Must be <= 0.5.
2. AFIB detections: candidate >= existing (no loss).
3. Report: number of SR-only and AFIB records admitted by the override, and their template_corr and wander values.
4. Records that cannot be processed (exception, missing file) are counted and reported; they are not excluded silently.

## Result words
- PASS: criteria 1 and 2 hold. FAIL: either fails. INCONCLUSIVE: fewer than 30 SR-only records are admitted by the override or fewer than 30 SR-only records in total.

## Scope
- Retrospective screening evaluation on a public 10-second dataset. Not clinical validation. The result does not transfer to 30-second windows or other devices without a new test.
