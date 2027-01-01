# Pre-registration v5: ambulatory long-term AF database (LTAFDB), patient-level and window-level

Committed BEFORE any script for this analysis is written or run.

## Why
The v4 run used AFDB (ambulatory, 10 h) and NSRDB (normal sinus). Both are small. The LTAFDB adds 84 real long-term ambulatory recordings (about 24 h each) with expert rhythm annotations, so it tests longer real monitoring over more patients. It is not a new holdout for any tuned parameter: nothing was tuned on it.

## Data
- PhysioNet `ltafdb/1.0.0`, all records in its RECORDS file. Channel 0, 128 Hz, physical units (wfdb `p_signal`, mV). Every file is checksum-verified against the database's `SHA256SUMS.txt`.
- Annotations: `atr` rhythm-change annotations ('+' symbols). AF spans are those labelled `(AFIB`. Sinus spans are those labelled `(N`. Other rhythms (AFL, J, etc.) are not labelled as either and are excluded from window-level endpoints.
- Amendment A rule from v4 applies: a record whose `.dat` has no published checksum is excluded by name and counted. Nothing is dropped silently.

## Processing (same as v4)
- Resampled to 250 Hz (`resample_poly`, rational 250/128).
- Non-overlapping 30 s windows across the whole record. Non-finite windows are counted and excluded.
- Each window is scored by the locked product `agent.core.analyze(samples, fs=250)` at locked thresholds. Unreadable windows are never flagged. They are counted.

## Patient-level rules (same as v4, decided now)
- P1 (primary): a patient is flagged if at least one readable window is `high`.
- P2 (secondary): a patient is flagged if at least 50% of readable windows are `high`, with at least 10 readable windows.
- Patient truth: positive if the record has at least one AFIB span. Negative if none. If negatives are absent, patient specificity is reported as not estimable, not as 100%.

## Window-level endpoints
- AF windows: 30 s windows fully inside an AFIB span. Sensitivity = high / AF windows.
- Sinus windows: 30 s windows fully inside a `(N` span. Specificity = not high / sinus windows. Unreadable sinus windows count as not high, and a readable-only view is also reported.
- Uncertainty: Wilson 95% CI, plus a record-cluster bootstrap (B=2000, seed 7) because windows cluster within patients.

## Primary endpoints
1. Patient sensitivity under P1 (AF patients flagged / AF patients), Wilson CI.
2. Window-level specificity on sinus windows (not high / sinus windows), cluster bootstrap CI.
Every other number is secondary and descriptive.

## Reporting rules
- All results are reported, including the ones that look poor.
- Descriptive only. There is no PASS or FAIL threshold.
- Not clinical validation. This is a retrospective analysis of one public ambulatory cohort. It is not a prospective study and does not establish performance in any population.
- No patient identifiers beyond the public record names.
