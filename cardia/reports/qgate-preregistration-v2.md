# Pre-registration v2: quality-gate candidate on UNTOUCHED CPSC recordings

Committed BEFORE the untouched run. Supersedes the holdout in qgate-preregistration.md, which is exposed and invalid.

## Data
- CPSC 2021 (dayveedd/ecg-af-250hz), sorted by recording_name. Indices 0-999 were used by all earlier tests
  (development and the first holdout). Indices 1000-1424 (425 recordings) have never been used. These are the
  untouched holdout. Same window selection and labels as hf_cpsc_test.py (QGATE_SET=untouched).

## Frozen candidate
- Accept = existing gate accepted, OR (template_corr >= 0.90 AND wander_ratio <= 0.10).
- Chosen by the development rule with EXACT counts (qgate_candidate.py grid, development only). Development
  rule: AF hits > existing; NSR false-alarm rise <= 0.5 points (exact arithmetic); unreadable-like share not worse.

## Decision rule (identical for every gate)
- High = accepted AND ungated 250 Hz AF score >= 0.15 (equal to the live gate's score on accepted windows).
- Denominators are ALL windows of the class; a rejected window is never an alarm and never a detection.
- Comparators: existing gate; ungated (every window reaches the rhythm model).

## Criteria (all must hold; exact counts, no rounding)
1. AF detections (candidate) > AF detections (existing).
2. NSR false-alarm rate (candidate) - (existing) <= 0.5 percentage points.
3. Sanity: accepted windows with template_corr < 0.5 or wander > 0.5 are not more numerous under the candidate
   than under the existing gate. Descriptive safety check only; by construction the override does not admit such windows.
4. Recording-level: AF recordings with >= 50% of windows detected (candidate) >= (existing).

## Reporting
- 95% Wilson CIs and recording-cluster bootstrap CIs (B=2000, seed 7) on the AF and NSR differences.
- Subgroups by quality score. Result words: PASS, FAIL, or INCONCLUSIVE (fewer than 30 NSR windows in the holdout,
  or fewer than 20 AF recordings with rescued windows -> INCONCLUSIVE regardless of criteria).
- Not clinical validation. Retrospective screening, one public dataset.
