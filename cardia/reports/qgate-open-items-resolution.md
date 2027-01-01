# Open items: resolution (branch qgate-mission)

## 1. Quality threshold discrepancy (0.5 vs 0.05): RESOLVED
- Runtime thresholds are 0.05 / 0.05 / 0.15. They come from `DEFAULT_PROTOCOL["thresholds_locked"]` in `agent/protocol.py`, and `core.py` refuses to score if the meta file differs (fail-closed, `_verify_model_meta`). `agent/test_consistency.py` also asserts this.
- `cardia/train_v2.py` writes `data/model_v2.json` with 0.5 / 0.2 / 0.5. Nothing at runtime reads that file (verified by grep: 0 runtime uses). It is a stale output of an early training script and does not affect the product.
- Shipped ONNX SHA-256 values match `model_v2_meta.json` for both models.
- No change made. The locked clinical thresholds must not be edited without clinical approval.

## 2. Quality-model label provenance: PARTIALLY RESOLVED, GAP REMAINS
- Training labels: the model card records PhysioNet CinC 2017 (8,528 records: N 5,050 / A 738 / O 2,456 / noisy 284). `train_v2.py` defines the quality label as the "~" (noisy) class.
- GAP: No script in the repository exports `model_v2_quality.onnx` or `model_v2_afib.onnx`. The exact training-to-ONNX path cannot be reproduced from this repo. This must be documented by the model owner before any clinical review.

## 3. NSR false-alarm evidence: STILL WEAK (sample size stated)
- The untouched holdout has 140 NSR windows and 5 false alarms per arm.
- To detect a 0.5-point rise (3.6% to 4.1%) with 80% power at alpha 0.05, a window-level comparison needs about 23,000 NSR windows per arm, before adjusting for clustering within recordings. This is far beyond the CPSC NSR supply in the repository.
- Therefore the candidate's NSR safety is not established by this data. Any claim of "no increase in false alarms" must be limited to "not detected in 140 windows".

## 4. Dropping the quality gate: RESOLVED AS UNSAFE
- The ungated comparator accepts 438 odd-looking windows on the untouched set. Not to be used.

## 5. Clinical and prospective validation: OPEN, OWNER DECISION
- The candidate is a retrospective screening result on one public dataset. No prospective field data exists. Any production change requires clinical approval and a prospective study.
