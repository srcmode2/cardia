# Cardia handoff (31 Dec 2026)

## Owner's rules
- Hugging Face data only. Nothing simulated, invented or demo.
- Professional standard; this is meant to be a live medical product.
- Mass testing (1,000+ records), not small checks.

## State
- `master` (7b77d0d): same code as 14072a4, the starting point. My second-opinion change was pushed, then reverted.
- `hf-mass-test`: mass test, experiment, candidate model, results. Not merged.
- Repo is public. Never commit patient data or tokens.

## Results (cardia/reports/ on hf-mass-test)
- hf-mass-test.json: 21,799 PTB-XL ECGs through the ingest path, no errors, integrity clean.
  Locked model, of scored: AF high 82.4% (high+borderline 93.6%), flutter high 15.7%, normal high 0.6%.
  122 of 1,514 AF unreadable.
- hf-experiment.json: 66,943 checksum-verified ECGs (PTB-XL + Chapman-Ningbo).
  Held out, high band, locked -> candidate:
  Chapman AF 89.4 -> 99.0%, flutter 74.2 -> 91.7%, false alarm 4.1 -> 3.9%.
  PTB-XL AF 79.9 -> 92.1%, flutter 2/6 -> 3/6, false alarm 2.6 -> 2.9%.
- Model: hf-experiment-candidate-model.json (sha256 is in hf-experiment.json).
  Features and code: cardia/validation/hf_experiment.py.

## Not proven
- No handheld or own-device data (none found on Hugging Face). An earlier similar model,
  built from GitHub dataset copies, did worse than the locked model on handheld CinC 2017.
- Candidate trained on other records from the same two sources; PTB-XL fold 10 had been viewed before.
- No clinical validation or clinical owner approval. API and clinician UI not tested by me.
- Quality gate looks strict (Chapman validation), but no noise data to justify loosening it.
- Existing CI fails without a dataset that is not in git. Older repo tests use constructed inputs;
  owner has not decided whether to remove them.

## How to run
Push a change to cardia/validation/hf_mass_test.py or hf_experiment.py on `hf-mass-test`;
GitHub Actions runs it and commits results to the branch. Hugging Face Jobs/Sandbox need payment.

## Next
1. Collect own-device recordings with ethics approval and consent, de-identified, cardiologist-labelled,
   ideally with simultaneous 12-lead. Aim for about 140 AF patients; pilot with a few dozen.
2. Upload to a private Hugging Face dataset; give the workflow a read token as a GitHub secret.
3. Test the candidate on it; get clinician approval before any live change.
