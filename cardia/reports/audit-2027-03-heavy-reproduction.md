# Audit 2027-03: heavy reproduction (CI run 53108702568, branch audit-2027)

Source: `.github/workflows/audit-heavy.yml`. Results were NOT committed back to the branch (the CI commit step did not push); the figures below are copied from the CI job logs.

## HF PTB-XL mass test (21,799 ECGs, Hugging Face)
- Reproduced: `identical_to_committed = True` against `reports/hf-mass-test.json`.

## Chapman (PhysioNet ecg-arrhythmia, 40 systematic offsets) - NOT reproduced
- Combined result from this run: n = 11,963 (unique 11,963).
- Committed combined result (`external-chapman-results-combined.json`): n = 12,007.
- Per-offset files: 8 of 40 identical to committed (offsets 24, 28, 29, 30, 31, 33, 34, 38); 32 differ.
- Sampling: the six pre-dedupe offsets (0, 25, 50, 75, 100, 125) were committed with universe 46,277. The current code sees universe 45,152 in both modes, and `--universe sha-order` did not change the universe, so the 46,277 universe is from a code or data version not in the repository. Sample sizes for those offsets (300/299) therefore differ from the committed 307/306.
- The 32 differing per-offset files are not explained by sampling alone for offsets whose sample sizes matched. Likely causes: later code changes to the evaluation pipeline than when the committed offsets were made. This is not yet confirmed.
- Conclusion: the committed combined Chapman result cannot be reproduced from the current code. Do not cite 12,007 as reproduced.

## Other reproductions (earlier CI runs on this branch)
- Full agent suite: 367 passed, 0 skipped (real CinC and PhysioNet AFDB).
- Pre-registered AFDB test (Hugging Face): reproduced PASS.
- HF transfer experiment: identical to committed.
- Quality-gate diagnostic and untouched CPSC holdout: as recorded in qgate reports.

## Still open
- Explain the 46,277 vs 45,152 universe and the per-offset differences (requires the historical SHA256SUMS or commit-level rerun).
- Clinical and prospective validation: not possible from code; requires clinical approval and a field study.
