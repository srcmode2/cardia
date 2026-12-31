# Quality-gate mission v2: final status

**Result on untouched CPSC recordings (indices 1000-1424, pre-registered v2): PASS on all four criteria, with caveats.**

- Frozen candidate: accept if existing gate accepts, OR template_corr >= 0.90 AND wander_ratio <= 0.10 (selected by the exact-count development rule).
- AF detections: 1531/2168 (70.6%, CI 68.7-72.5) vs existing 1467/2168 (67.7%, CI 65.7-69.6). Recording-cluster bootstrap difference +1.7 to +4.6 points.
- NSR false alarms: 5/140 under both gates (3.6%, CI 1.5-8.1). Exact rise 0.0 points. Bootstrap CI is degenerate at zero; with 140 windows, a rise of up to ~4 points cannot be excluded.
- Recording-level AF detection (>=50% windows): 138/182 vs 131/182.
- Sanity criterion 3: 66 accepted odd windows under both gates; the candidate admits none.
- Gains: 64 AF windows across 30 recordings, quality 0.051-0.276 (median 0.104). Same pattern as the earlier holdout.

## Caveats (must travel with any statement of this result)
- Retrospective screening evaluation on one public dataset (CPSC 2021, ambulatory 250 Hz, lead I). Not clinical validation.
- Criterion 3 is descriptive; by construction the override cannot admit odd-looking windows.
- The ungated comparator admits 438 odd-looking accepted windows, so removing the quality gate is not safe.
- The NSR false-alarm evidence is weak (5 events per arm).
- The live gate, thresholds and production code are unchanged. This is a candidate on branch qgate-mission only.

## Robustness (adversarial inputs to core.analyze)
- Tested: empty, single value, NaN, inf, strings, nested lists, None, booleans, 2-D arrays, huge and tiny amplitude, pure noise, step, clipped, zero/negative/non-numeric/huge sample rates.
- Every malformed input raised InputError or returned an unreadable band. No crashes, no silent accepts. No weakness found, so no fix was needed.

## Decision needed from owner
- Whether to pursue a clinical-engineering change: a candidate gate in production needs clinical approval and a prospective field study. This branch does not authorise it.
