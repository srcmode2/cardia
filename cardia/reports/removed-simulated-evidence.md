# Removed: simulated or artificial evidence (2027-01-01)

Policy: no simulated, synthetic or artificially perturbed data is used as evidence or in claims. Real recorded noise is used instead (NSTDB, pre-registered v4).

## What was removed
| Item | Where | Why |
|---|---|---|
| Artificial hum, wander and muscle perturbations (task 24) | `validation/run_validation_lane.py`, its result in `reports/model-validation-results.json`, and section 24 of `reports/model-validation-lane.md` | Added sine and filtered-noise signals to real records. Not field noise. |
| Artificial hum, wander and muscle arms | `validation/mass_real_data_test.py`; their rows and counts in `reports/mass-real-data-test-2026-12-31.md` and `reports/mass-real-data-results.json` | Same reason. Clean, resampled and cropped real conditions are kept. |
| Section 24 and robustness wording | `validation/make_reports.py`, `docs/model-card-and-validation-report.md` | Described the removed arms as evidence. |
| Gaussian-noise and clipping unit test | `agent/test_robustness.py` | Built a synthetic noisy signal from a real record. Replaced by real-noise evaluation. |

## What was kept and why
- Unit tests that build malformed inputs (NaN, flat, wrong sampling rate, injection strings). These check code contracts, not performance, and no result is claimed from them.
- Seeded random shuffles in `challenge.py` and `embed_variants.py` (random baselines). They do not generate signals.
- Real-data resampling and cropping of CinC records in the mass test.

## Replacement evidence
- Noise: PhysioNet NSTDB real noise added to real AF and normal windows, pre-registered v4 (`reports/physionet-suite.md`).
- Longer monitoring: LTAFDB, 84 real ambulatory recordings (`reports/ltafdb-suite.md`).
