# Cardia: status of the open items (2027-01-01)

Every number below comes from a committed, reproducible run on public data. Nothing is a claim of clinical validation. Production thresholds were not changed.

## Done

| Item | What was run | Result | Where |
|---|---|---|---|
| Agent test suite, fixed working directory | CI `audit-full` run 53097358047 (commit 5063c4d) | 367 passed, 1 warning; resona 2 passed, 1 skipped | `reports/audit-ci-agent.log` |
| Confusion matrix, ROC-AUC, per-class, speed, failure analysis | `validation/evaluation_report.py` on the untouched CPSC holdout | Sensitivity 67.7%, specificity 96.4%, AUC 0.988 (windows with a score); 200 real CinC records ~200/s on 1 thread | `reports/evaluation-report.md` |
| API concurrency throughput | `validation/api_load_test.py`, uvicorn, real CinC recordings, 600 requests per level | 41–51 req/s from 1 to 16 clients, 100% success, p95 rises from 36 ms to 1.5 s at 16 clients; rate limit verified at 240 accepted, 20 rejected per key | `reports/api-load-test.md` |
| CinC out-of-fold confusion reproduced from public data | CI run 53144377369 (`cinc-reproduce`), checksum-verified AFDB, seeded pipeline | CinC confusion matrix IDENTICAL to the committed file. `model-validation-results.json` differs only by float noise (max 2.4e-7) with no band changes | `reports/cinc-reproduction-check.md` |
| Patient-level sensitivity and specificity, real-noise stress, full-length records | Pre-registered v4 (`patient-level-preregistration-v4.md`, amendment A), CI run 53140341294 | See below | `reports/physionet-suite.md` |

### Patient-level (PhysioNet AFDB and NSRDB, 30 s windows, product at locked thresholds)

- **P1 (primary, any high-band reading flags the patient):** AF sensitivity 23/23 (95% CI 0.86–1.00). Normal-sinus specificity **3/18 (CI 0.06–0.39)**. 15 of 18 normal-sinus patients had at least one high-band window, about 1.4 high windows per normal-sinus hour.
- **P2 (secondary, at least 50% of readable windows high):** AF sensitivity 12/23 (CI 0.33–0.71). Normal-sinus specificity 18/18 (CI 0.82–1.00).
- Full-length analysis: 234 h of AF recordings and 437 h of normal-sinus recordings.

**The P1 specificity is the most important result here.** Under the rule that matches how the product creates clinician tasks today, most normal-sinus patients produce a high-band reading. Some records have sustained high-band output (record 16539 has 253 high windows). Whether these are genuine AF-like irregularity, ectopy or artefact has not been reviewed by a clinician. The decision on the alert rule belongs to the owner, and any change needs clinical approval.

### Real-noise stress (NSTDB em, ma, bw at 24 to 0 dB; same 60 AF and 60 normal windows)

- AF sensitivity falls with noise. Electrode motion at 0 dB gives 6/60. Most of the loss comes from more windows being rejected as unreadable, not from misclassification. Unreadable windows count as not flagged.
- Normal-window specificity stays at 59 to 60 of 60 under noise, with unreadable counts rising to 20 at most.

### Exclusions (stated, not hidden)

- AFDB records 00735 and 03665 have no `.dat` checksum in PhysioNet's `SHA256SUMS.txt`, so they were excluded by name under amendment A. AF patients analysed: 23 of 25.
- No scoring errors and no non-finite windows in any record.

### Longer real ambulatory monitoring (PhysioNet LTAFDB, pre-registered v5)

- 84 real long-term ambulatory patients, 1,961 hours, all files checksum-verified, none excluded (`reports/ltafdb-suite.md`).
- P1 (any high-band reading flags the patient): AF sensitivity 80/80 (95% CI 0.95–1.00). Non-AF patients flagged: 4/4, so specificity is 0/4. Four patients is too few for a stable estimate, but it matches the NSRDB result.
- Window level: AF-window sensitivity 0.855 (cluster bootstrap 0.81–0.89). Sinus-window specificity 0.968, with 2,847 high-band windows across 88,317 sinus windows (about 3.9 per sinus hour).
- P2 (at least 50% of readable windows high): AF-patient sensitivity 43/80.

This reinforces the alert-rule concern above. During sinus rhythm in real ambulatory recordings, single high-band readings are common.

## Blocked: needs your action

1. **Real patient wearable data (real-world recordings).** Two public sets fit the need:
   - SPHDB (Mendeley `dvb5mnhfc4`): 24 h wearable ECG from 250 paroxysmal-AF patients, 200 Hz, expert beat labels. The page says **CC BY 4.0**, but its footer reserves all rights, including text and data mining and AI training. An AI-model evaluation is exactly that use. I have not downloaded it until the licence is confirmed with the publisher.
   - CACHET-CADB (DTU Data `14547264`): 24 patients, 259 days of patient-operated ECG, expert labels. The licence and file layout could not be read.
   - Both hosts (`data.mendeley.com`, `data.dtu.dk`) are refused by this session's network policy. I have not tried other routes.
   - **To unblock:** allow those hosts for this session, or provide the files, and confirm the SPHDB licence. I would then pre-register a v5 analysis before running it.
   - The PhysioNet "Electrocardiogram-Capable Smartwatches" dataset was considered and **rejected**. Its recordings were generated by a METRON PS-440 patient simulator, so they are synthetic.

2. **Prospective clinician validation.** This needs clinicians, an ethics approval, enrolment of patients, and a pre-registered prospective protocol. Code cannot do any of it, and this document does not claim it.

3. **Owner decision on the P1 alert rule.** See the P1 specificity above. Options are to keep per-reading alerts and accept the false tasks, or to aggregate before creating a task. Either way it needs clinical sign-off.

## Limits of what was run

- Patient-level numbers come from two small samples: 23 AF patients and 18 normal-sinus patients. The confidence intervals are wide.
- AFDB was already used for windows in an earlier pre-registered test. The v4 analysis re-scores the same locked model on the same records and is descriptive only. NSRDB and NSTDB are new.
- Speed was measured on a 2-CPU host, and the load test used one uvicorn worker with SQLite. Production hardware and database will differ.
