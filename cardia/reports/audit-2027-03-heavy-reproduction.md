# Audit 2027-03: Chapman headline figure, resolved

## Status: RESOLVED by recomputation (reproducible from repository code)

- Old headline n = 12,007 came from six pre-dedupe offsets (0/25/50/75/100/125) sampled from a universe of 46,277 records. The sampling code for that universe was never committed. No version in git reproduces it, so it is superseded. Files kept in `cardia/reports/superseded/chapman-pre-dedupe-12007/`.
- New canonical result: all 40 offsets recomputed with the current code on the deduplicated universe (45,152 records). Run: `audit-heavy.yml` on `chapman-recompute`, CI run 53120006064. Results branch: `results/heavy-53120006064`.
- Combined: n = 11,963 unique, hash mismatches 0, uniqueness asserted.

## What changed and what did not

| Item | Superseded (12,007) | Recomputed (11,963) |
|---|---|---|
| AFIB n / unreadable / high / low / borderline | 465 / 69 / 359 / 11 / 26 | identical |
| All 8 AFIB metric sets (AUC, sensitivity, specificity, ITD, coverage, missed-low) | as stored | identical |
| AFLUTTER, OTHER_noSR, SR-only, SR+other totals | as stored | 44 fewer records in total |

So every AFIB clinical figure is unchanged. Only the total sample and non-AFIB subgroup counts moved.

## Fixes made in this resolution
- `external_chapman_eval.py`: `--universe` option (default `dedup`); transient 5xx/429/timeout retries (transport only, bytes still hash-verified).
- `chapman_matrix.py`: all 40 jobs use `dedup`.
- `combine_chapman.py`: universe size derived, not hard-coded; sampling description corrected (the earlier comment about duplicate SHA256SUMS lines was wrong: the current file has no duplicate `.hea` lines).
- `audit-heavy.yml`: results published to a per-run branch; the push now fails loudly instead of being hidden by `|| echo`.
- Clinical document `cardia/docs/technical-vs-clinical-performance.md`: total updated to 11,963, provenance stated, superseded run referenced.

## Other items checked in this audit
- HF PTB-XL mass test: identical to committed (earlier CI run).
- Agent test suite: 366 passed, 1 skipped locally (MIT-BIH record absent in this sandbox); 367 passed in CI with real data.
