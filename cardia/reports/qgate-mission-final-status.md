# Quality-gate mission: final status

**Status: INCONCLUSIVE.** The holdout PASS recorded in `qgate-holdout-result.json` is INVALID and must not be reported.

## What went wrong (disclosed)
1. Development selection used rounded percentages. With exact counts, the pre-specified rule selects
   (tc 0.90, wr 0.10), not (0.90, 0.30). The frozen candidate (0.90, 0.30) fails development criterion 2
   (NSR false-alarm rise 0.508 points > 0.5). `qgate-dev-selection.json` (commit 0ccdd86) records the wrong choice.
2. The freeze and the holdout run were committed in sequence, so the pre-registration's "frozen before
   holdout" requirement was not met for the candidate that was run.
3. Criterion definitions in code differ from the pre-registration: criterion 2 uses all NSR windows (not accepted
   windows); criterion 4 (recording-level) was computed but not included in the PASS; the "ungated comparator" is the
   live 250 Hz score at 0.15, not the pre-registered 500 Hz model at 0.20316.
4. Criterion 3 (unreadable-like share among accepted windows) cannot fail for this override: admitted windows
   already satisfy template >= 0.90 and wander <= 0.30. It does not test the 19 unreadable-like windows the
   existing gate accepts.
5. The holdout for (0.90, 0.10) has now been seen during adversarial review (reviewer computed it: AF 628/863,
   NSR FA 2/126). It cannot serve as a clean test for any future candidate.

## Evidence that remains usable
- Phase 1 reproduction matches the saved CPSC baseline exactly.
- Phases 2–3 descriptive findings: rejections are almost all quality_reject; rejected AF windows have high wander,
  low template correlation and low kurtosis; clipping and flatness are not drivers.
- The gate can't be relaxed safely on the evidence here. Under the ungated comparator, NSR false alarms in holdout
  rise to 7/126 (5.6%) and unreadable-like accepted windows rise to 153 of 982 (15.6%). Any future relaxation must
  be tested against these failure modes.

## Not done and why
- No candidate is recommended for production. No change was made to master, the live model, or clinical thresholds.
- Another holdout run requires a new, untouched holdout (a new dataset or a new recording split). Re-splitting
  the same 88 recordings until a result appears would be fishing and is not allowed.

## Next steps (for owner decision)
- Correct the rule and criteria in a fresh pre-registration (exact counts, accepted-window denominators,
  a real unreadable-signal test, and the 0.20316 model as comparator).
- Source an untouched holdout (other CPSC recordings, or a different dataset) before any further holdout evaluation.
