# Report audit — 2026-12-31
Every report in reports/ checked against code + raw JSON. Slow, steady.

## Anomalies found and fixed
1. **Denominator mislabel (main finding).** Task-25 OOF rates use
   rhythm-present denominators (N 4,633/A 693/O 2,272) including
   quality-gate-rejected records. Model card, ARCHITECTURE, known-
   limitations and consistency audit called 14.9% "gate-passed" — wrong.
   True gate-passed+rhythm-present: Other high 300/2,145=14.0%,
   Normal high 64/4,397=1.5%, AFib low 51/651=7.8%. All fixed;
   model-validation-lane now states denominator explicitly.
2. **Noisy OOF confusion** 284/284 unreadable is by construction (no
   AFib OOF scores for noisy); shipped pipeline measured 284/284
   in-sample separately. Now stated in model-validation-lane.
3. **Quality-reject vs unreadable gap** (N 8.5% vs 12.9%) unexplained —
   rhythm-extraction failure. Now stated.
4. **MIT-BIH table rows summed to 2,850 not 2,880** — BII/PREX/AB
   (21/8/1) omitted. Row added.
5. **Mass report float finding stale** — fixed post-run 40a1ccb; noted.
   Calibration n=7,193 denominator labelled; scenario 117-120 vs
   earlier 132 tasks explained (shells/audit sampling/pre-fix).
   Coverage rounding standardised 84.3% (7,193/8,528).
6. **Overnight report stale items** — header "Final: 48 tests" dated,
   duplicate fresh-batch section removed, cron handover note (cron
   removed by Glen), durable-jobs PARTIAL line removed.
7. **Consistency audit fs gap stale** — fs outside 200-500 now
   unreadable; corrected. Its item 4 denominator corrected (see 1).
8. **Other-rhythm clusters sum 101%** — rounding, noted; denominator
   labelled rhythm-present.
9. **Clinical integrity suite count** dated (67 at writing).

## Verified exact (no change)
- Register 30 PASS/17 PARTIAL/3 BLOCKED = 50, counted from JSON.
- All 19 overnight-report commit hashes exist in repo.
- Confusion JSON sums: N 5,050 A 738 O 2,456 ~ 284; fairness JSON
  reconciles to confusion per band; fresh-batch JSON = offset 300-350
  section (earlier offsets overwritten — file holds latest only).
- MIT-BIH JSON: 2,880 windows, bands 1,991/248/527/114, AFIB 230/241,
  specificity 2,080/2,260 — all match report.
- Mass task arithmetic: kinds sum 4,250, distribution sums 8,528/4,250.
- SBOM 74 packages match .venv exactly. wfdb 7.2.0 claim exact.
- Deep-research PPV 0.122/0.419/0.604 matches task-26 table.
- Suite at audit: 162 collected, 161 passed + 1 isolation flake
  passing alone (parallel lanes editing same tree).

Locked thresholds untouched. No numbers invented; corrections derived
from raw JSON in this repo.
