# Audit 2027-02: full run on real data (CI, branch audit-2027)

Run: `.github/workflows/audit-full.yml`, all steps successful. Sandbox blocks Hugging Face and PhysioNet; CI runners do not, so every real-data check below ran in CI.

## Data used (no synthetic or demo inputs)
- CinC 2017 (8,528 .mat): public GitHub mirror, linked in CI, not committed.
- MIT-BIH AFDB record 04015: official PhysioNet files fetched in CI, not committed.
- Hugging Face: dronefreak/MIT-BIH-Atrial-Fibrillation (AFDB experiment), dayveedd/ecg-af-250hz (CPSC 2021), Chapman/PTB-XL sets (transfer experiment).

## Results
| Check | Result |
|---|---|
| cardia agent test suite (real CinC + PhysioNet AFDB) | 367 passed, 0 skipped, 0 failed |
| resona test suite | 2 passed, 1 skipped (its real-world CLAP data is not in any source here; skip is explicit) |
| pyflakes undefined names | 0 |
| Pre-registered MIT-BIH AFDB test (HF) | reproduced: PASS; locked AF 96.4% -> candidate 99.4%; flutter 30.4% -> 78.8%; other false alarms 6.2% -> 4.0% |
| HF transfer experiment (hf_experiment.py) | reproduced byte-identical to committed result; its pre-registered transfer rules remain FAIL, as recorded |
| CPSC 2021 quality-gate diagnostic (HF) | matches saved baseline (Phase 1) in earlier CI run |
| Untouched CPSC holdout (v2, HF) | PASS on 4 pre-registered criteria (earlier CI run) |

## Fixes made in this audit
- Tests: path-independence (resona), non-tautological asset check, explicit skip reasons for absent data, one shadowing-import fix, one placeholder-free f-string.
- Restructure: derived mass-test checkpoint cache untracked and ignored; raw data directories ignored; `cardia/reports/INDEX.md` added, listing 27 report families.
- CI: new audit workflow; one broken intermediate push was corrected in a follow-up commit.

## Not re-run in this audit (and why)
- hf_mass_test.py (21,799 PTB-XL ECGs) and the external Chapman per-offset evaluations: these are multi-hour jobs with committed results from earlier CI runs. They were not re-executed here; re-run them from their own workflows before any release claim.
- Clinical thresholds, model files, and master: unchanged.

## Open, requiring owner decision
- Clinical and prospective validation of any candidate gate (not a code issue).
- Whether to move large committed result JSON files (several MB each) to release assets.
