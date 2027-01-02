# Case view mass check (real CinC 2017 recordings)

Data: CinC 2017 public recordings (all .mat in data/training2017). Ingested through the product's own pipeline. Hardware: 2 CPUs.

- Listed 8528, ingested 8528, ingest errors none
- Case views built 8528; reasoning exceptions 0
- Bands: {'low': 5828, 'unreadable': 1310, 'high': 956, 'borderline': 434}
- Heart-rate check (stored vs recomputed, 1 bpm tolerance): match 7218, mismatch 0, not performed 1310
- Withheld (reasoning not shown): 0; reasons none
- Mismatch examples: none
- Absolute difference, matched recordings: median 0.0 bpm, p99 0.0 bpm, max 0.0 bpm (n=7218)
- Time: ingest 138.5 s, case views 28.0 s

Ingest uses the product's own pipeline, so results describe the shipped code on public data. CinC records were used to train the shipped model, so band counts are not accuracy results.

