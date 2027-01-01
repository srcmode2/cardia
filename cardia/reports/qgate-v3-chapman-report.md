# Pre-registration v3 result: quality-gate override on the Chapman sample

Status: **INCONCLUSIVE** (frozen rule in `qgate-preregistration-v3-chapman.md`, committed 435544f before the run; not adjusted after seeing results).
Run: GitHub Actions run 53124022304 on branch `chapman-override`; output in `qgate-v3-chapman-result.json`.
Scope: retrospective screening evaluation on the public Chapman-Shaoxing/Ningbo 10 s, 500 Hz sample. Not clinical validation.

## Data integrity
- 40 of 40 feature offsets processed (11,963 records), 0 duplicate records, 0 processing errors.
- Two offsets (12, 26) timed out on checksum download and were rerun; the rerun produced complete output.

## Results (exact counts)
| Group | n | Existing gate | Candidate (override) |
|---|---|---|---|
| SR-only false alarms | 1,579 | 2 | 3 |
| AFIB detections | 465 | 359 | 366 |

- SR-only false-alarm rise: +0.063 percentage points (criterion 1, must be ≤ 0.5): **met**.
- AFIB detections not fewer (criterion 2): **met** (+7).
- Records admitted by the override: 7 SR-only, 8 AFIB (15 total).
- Admitted SR-only profile: median template correlation 0.933, median wander ratio 0.030.

## Why INCONCLUSIVE
The pre-registered sample-sufficiency rule requires at least 30 SR-only records admitted by the override. Only 7 were admitted, so the result cannot be called PASS even though both criteria numerically hold.

## What this means for the open NSR question
- The Chapman test does not show the override raising NSR false alarms, but it admitted too few SR records to test that.
- The NSR false-alarm evidence remains weak. The override is not validated for production.
- Any future test needs a new pre-registered design, with enough admitted records, on untouched data.

## Not done (owner decision)
- No change to production, thresholds (0.05 / 0.05 / 0.15), ONNX models, or `agent/core.py`.
- Clinical and prospective validation of any gate candidate is outside what code can establish.
