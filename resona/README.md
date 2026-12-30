# Resona — acoustic baseline monitoring platform

Point a phone at a machine. Enroll what it sounds like when healthy.
Resona measures how far every later recording has drifted from that
machine's own baseline, and an agent layer triages, routes and learns.

**No simulation, no demo data, no fabricated numbers anywhere in this
product.** Assets, baselines and scans come only from real recordings.
Performance claims come only from measured validation on real machine
recordings (below), including where the engine is weak.

## Architecture

- **Physics engine (backend, `features.py`)** — 206-dim fingerprint per
  recording: log-mel spectral shape/dynamics/modulation + physics
  scalars (kurtosis, crest, flatness, band energy). Distance from
  baseline = robust median/MAD z-scores, centre + kNN, calibrated by
  leave-one-out distances inside the baseline.
- **CLAP engine (browser)** — `Xenova/clap-htsat-unfused` from Hugging
  Face via Transformers.js. 512-dim audio embedding; kNN cosine
  distance to baseline embeddings; zero-shot acoustic descriptors
  shown as hints, never as diagnosis.
- **Fused verdict** — 50% physics + 50% CLAP, each normalised by its
  baseline leave-one-out median.
- **Agent layer (`agent.py`)** — transparent, evidence-citing agents:
  triage (baseline quality, trend velocity, engine agreement,
  common-cause across fleet, outcome history → urgency, work order,
  re-scan interval), route planner, outcome learning loop.
- **Continuous monitor** — browser listens and scans every 6 s against
  baseline for critical machines.
- **Backend** — Python stdlib HTTP + SQLite. No framework, no build step.

## Measured validation (real data)

Dataset: DCASE 2020 Task 2 development set (MIMII fan/pump), Zenodo
3678171, CC BY-NC-SA 4.0 — evaluation only, no training on it.
Protocol: unsupervised; baseline = 40 train normal clips of one machine
id; test = 30 normal + 30 anomaly clips of the same id; AUC of the
fused verdict. Reproduce with `python3 eval_dcase.py`
(CLAP embeddings via `tools/embed.mjs`).

| Machine | Physics AUC | CLAP AUC | Fused AUC |
|---|---|---|---|
| fan id_00 | 0.588 | 0.558 | 0.591 |
| fan id_02 | 0.640 | 0.500 | 0.569 |
| pump id_00 | 0.912 | 0.833 | 0.923 |
| pump id_02 | 0.520 | 0.911 | 0.834 |
| **Mean** | 0.665 | 0.701 | **0.729** |

The engines fail on different machines — that complementarity is the
product's core technical bet. Fan recordings remain hard for both;
that limit is published in the app, not hidden.

## Honest limits

- Deviation is not diagnosis. Resona prioritises inspection; naming
  the failed part still takes a technician.
- Baseline quality is everything. Enroll a sick machine and the
  system defends sickness as normal.
- Validation covers two machine types from one dataset. Field
  performance is a pilot question: enroll, scan, record outcomes,
  measure precision per asset.

## Run

```bash
python3 server.py            # http://127.0.0.1:8765
python3 eval_dcase.py        # reproduce validation (downloads real clips)
```

## Pilot plan (next real steps)

1. Pick 5–10 assets at one site; enroll 5–10 baseline clips each.
2. Weekly route scans + continuous monitor on the most critical asset.
3. Record every inspection outcome; measure alert precision per asset.
4. Expand only where measured precision justifies it.
