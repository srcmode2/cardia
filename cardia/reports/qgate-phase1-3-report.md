# Quality-gate mission: Phases 1-3 report

Source run: GitHub Actions `qgate-mission` (run 52978692184), `cardia/validation/qgate_diagnostic.py`. Outputs: `qgate-diagnostic.json`, `qgate-windows.csv`, `qgate-diagnostic.log`.

## Phase 1: reproduction
- Matches `hf-cpsc-test.json` on every count: 5356 windows, 3742 scored, 457 recordings, locked unreadable AF 1443 / NSR 171, locked high AF 2899/2999, normal FA 29/743, candidate AF 2951/2999, FA 37/743.
- Independent gate trace agrees with live `core.analyze` on 100% of windows.

## Phase 2: rejections by reason and label
- AF: 1427 quality_reject, 16 too_few_beats, 0 nonfinite_sqi.
- NSR: 170 quality_reject, 1 too_few_beats, 0 nonfinite_sqi.
- Concentration: 240 of 378 AF recordings have >= 1 rejected AF window; 39 have all rejected.

## Phase 3: mechanisms (descriptive; medians, IQR in json)
- Rejected AF vs accepted AF: wander ratio 0.21 vs 0.04; template correlation 0.85 vs 0.98; kurtosis 5.6 vs 13.6; amplitude CV 0.20 vs 0.09.
- Clipping and flatness near zero in all groups: not a driver.
- Rejected AF and rejected NSR have overlapping SQI profiles on these features; the gate is not separating "AF in noise" from "normal in noise" on SQI alone.
- Rhythm-level finding (diagnostic only): ungated AF score on rejected AF windows median 0.69; 1033 of 1164 with a rhythm vector would exceed 0.15. This shows the signal is often rhythmically readable, but it is not a gate decision.

## Caveats
- CPSC has no flutter label; 543 of 1000 recordings had no eligible labelled window.
- Windows are capped at 20 per recording; not all windows are used.
- Quality-model training labels (CinC "~" class) and the 0.5 vs 0.05 threshold discrepancy in `train_v2.py` are still unresolved.
