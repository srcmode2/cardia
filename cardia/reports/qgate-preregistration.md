# Pre-registration: quality-gate candidate (Phase 5)

Committed BEFORE any candidate gate is evaluated on the holdout. Holdout outcomes have not been computed.

## Data and split (fixed)
- Source: CPSC 2021 windows from `reports/qgate-windows.csv` (produced by `qgate_diagnostic.py`, run 2026-12-31, reproduction matched `hf-cpsc-test.json`).
- Split is recording-level, by `sha256(recording_name) mod 5 == 0` -> holdout, else development. Fixed now.
- Development: 369 recordings (3579 AF windows, 788 NSR windows). Holdout: 88 recordings (863 AF, 126 NSR).
- The holdout NSR count is small. Normal false-alarm CIs on it will be wide; this is stated in advance, not a post-hoc excuse.

## Locked comparators (not changed)
- Existing gate: live `core.analyze`, quality reject threshold 0.05, high band >= 0.15.
- Ungated candidate: the 500 Hz tree model with threshold 0.20316.

## Development-only work
- Candidates may be designed and tuned only on the development split.
- Allowed inputs: the SQI features already recorded per window (no new signal processing).
- Candidate gates may only ADD protection against unreadable signals or change the quality decision. They may not remove the quality check to raise AF detection.

## Frozen before holdout (to be filled in and committed before the holdout run)
- Exact candidate rule (feature, threshold, code commit).
- The single candidate to evaluate. If development gives no candidate meeting the development criteria, the result is INCONCLUSIVE and no holdout run happens.

## Acceptance criteria (holdout, all must hold)
1. AF windows accepted by the candidate gate: sensitivity >= existing gate's sensitivity, with 95% Wilson CI reported.
2. Normal false-alarm rate among accepted windows: rise <= 0.5 points over the existing gate.
3. Unreadable-signal protection: among windows the candidate ACCEPTS, no more than the existing gate's share with template_corr < 0.5 or wander_ratio > 0.5.
4. Recording-level: at least as many AF recordings with >= 50% windows detected as the existing gate.
5. Results reported by SQI subgroup and by recording.

## Stop rules
- Any criterion failing -> the candidate FAILS. No retuning on holdout.
- Result language allowed: PASS (all criteria), FAIL (any criterion), or INCONCLUSIVE (insufficient data).
- Not clinical validation. Screening-only, retrospective, one public dataset.
