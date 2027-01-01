# Everest startup products

Two products share this repository. Both are research and screening software. Neither is a diagnosis, and neither has prospective clinical validation.

| Product | Path | What it does |
|---|---|---|
| Cardia | `cardia/` | Quality-gated single-lead ECG screening for atrial fibrillation: ingest, danger-ordered clinician queue, referral and follow-up tasks, audit trail, reasoning layer. |
| Resona | `resona/` | Acoustic baseline monitoring: enroll a machine's normal sound, score deviation (physics and CLAP fusion), agent triage. |

## Layout

```
cardia/
  agent/            FastAPI backend, quality gate, rhythm model, reasoning, audit, tests (test_*.py)
  validation/       Pre-registered experiments and evaluators (one script per experiment)
  reports/          Results written by the experiments; start at reports/INDEX.md
  docs/             Model card, known limitations, clinical approval pack, device-study protocol
  data/             Models (ONNX, hash-verified). Raw datasets are NOT tracked (see Data below)
  .github/workflows/ CI that reproduces the experiments on real data
resona/             Acoustic product: server, features, static UI, tests
docs/project/       Project handoff and status notes
.github/workflows/  Repository-level CI (audit-full, audit-heavy, qgate, HF experiments)
```

## Run the tests

```bash
pip install -r cardia/requirements.txt pytest
cd cardia && python -m pytest agent -q          # Cardia; 366 pass locally, 1 skips if MIT-BIH AFDB absent
cd .. && python -m pytest resona -q             # Resona; real-world data is skipped if absent
```

Tests that need raw data skip with a stated reason; they never pass silently. The CI workflow `audit-full.yml` fetches the CinC 2017 mirror and the PhysioNet AFDB record, so that run has no skips for data.

## Data (not in git)

- CinC 2017 ECG recordings: public mirror `ishaan1539/AtrialFibrilation_ECG_Classification`, linked to `cardia/data/training2017` by CI.
- MIT-BIH AFDB record 04015: PhysioNet `afdb/1.0.0`, fetched by CI into `cardia/data/afdb/`.
- Hugging Face mirrors used by the pre-registered experiments: `dronefreak/MIT-BIH-Atrial-Fibrillation`, `dayveedd/ecg-af-250hz` (CPSC 2021), `longisland3/ptb-xl`, `huseyincavus/physionet-ecg-arrhythmia-1.0.0`.
- Chapman-Shaoxing/Ningbo: PhysioNet `ecg-arrhythmia/1.0.0`, cached into `cardia/data/chapman/` (git-ignored).

The repository never contains patient data, tokens, or synthetic inputs. Raw files are git-ignored.

## Where each result comes from

| Result | Script | CI workflow that reproduces it |
|---|---|---|
| Agent tests on real data | `cardia/agent/test_*.py` | `audit-full.yml` |
| MIT-BIH AFDB pre-registered test | `cardia/validation/hf_afdb_test.py` | `hf-afdb.yml`, `audit-full.yml` |
| Transfer experiment (Chapman, PTB-XL) | `cardia/validation/hf_experiment.py` | `hf-experiment.yml`, `audit-full.yml` |
| PTB-XL mass test (21,799 ECGs) | `cardia/validation/hf_mass_test.py` | `audit-heavy.yml` |
| CPSC 2021 quality-gate diagnostic | `cardia/validation/qgate_diagnostic.py` | `qgate-diagnostic.yml` |
| CPSC untouched holdout (v2) | `cardia/validation/qgate_v2_holdout.py` | `qgate-untouched.yml` |
| Chapman per-offset and combined | `cardia/validation/external_chapman_eval.py`, `combine_chapman.py` | `audit-heavy.yml` |

Start at `cardia/reports/INDEX.md` for every report family.

## Status, in one paragraph

The live quality gate, model files and clinical thresholds (0.05 / 0.05 / 0.15) are unchanged. A quality-gate candidate was developed and tested in the quality-gate mission: on untouched CPSC recordings it improves AF detection (67.7% to 70.6%) with no measured change in false alarms, but that evidence rests on 140 normal windows and is not clinical validation. The Chapman combined headline figure (12,007) is not reproduced from the current code; see `cardia/reports/audit-2027-03-heavy-reproduction.md`. Any production change needs clinical approval and a prospective study.

Project handoff and status notes: `docs/project/`.
