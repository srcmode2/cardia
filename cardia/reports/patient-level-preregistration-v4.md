# Pre-registration v4: patient-level sensitivity and specificity, noise stress, longer recordings

Committed BEFORE any script for this analysis is written or run.

## Why
Prior results were window- or record-level on MIT-BIH AFDB and CPSC. The open items were:
patient-level sensitivity and specificity; noisy and longer recordings. This file fixes the design.

## Data (all public PhysioNet, read in CI)
- **AF patients**: MIT-BIH Atrial Fibrillation Database, `afdb/1.0.0`, all records in its RECORDS file. A patient is AF-positive if it has at least one AFIB annotation.
- **Normal-sinus patients**: MIT-BIH Normal Sinus Rhythm Database, `nsrdb/1.0.0`, all records in its RECORDS file. A patient is negative if it has no AFIB annotation. Any record that does have one is excluded and counted.
- **Noise**: MIT-BIH Noise Stress Test Database, `nstdb/1.0.0`, records `em` (electrode motion), `ma` (muscle artefact) and `bw` (baseline wander). Real recorded noise, not simulated.
- Patients in AFDB and NSRDB are different individuals, so the two groups are disjoint by construction.
- Overlap with earlier work: AFDB windows were used in the earlier pre-registered AFDB test (hf_afdb_test.py). This is a DESCRIPTIVE re-analysis of the same locked model on the same records. No threshold was tuned. It is not a new holdout. NSRDB and NSTDB are new to Cardia.

## Processing (same for every record)
- Channel 0 in physical units (wfdb `p_signal`, mV), resampled to 250 Hz with `resample_poly` (NSRDB is 128 Hz, NSTDB is 360 Hz).
- Non-overlapping 30 s windows across the whole record. Windows with any non-finite sample are counted and excluded.
- Each window is scored by the locked product `agent.core.analyze(samples, fs=250)` at locked thresholds (quality 0.05, borderline 0.05, high 0.15). Unreadable windows are never flagged. They are counted and reported.

## Patient-level rules (decided now)
- **P1 (primary)**: a patient is flagged if at least one of its readable windows is in the `high` band. This matches the product: every high-band reading creates a clinician task.
- **P2 (secondary)**: a patient is flagged if at least 50% of its readable windows are `high`. Patients with fewer than 10 readable windows are excluded from P2 and counted.

## Primary endpoints
1. Patient sensitivity under P1 = flagged AF patients / AF patients, Wilson 95% CI.
2. Patient specificity under P1 = unflagged normal-sinus patients / normal-sinus patients, Wilson 95% CI.
P2 gives the same two endpoints as secondary.

## Noise stress (window level, real noise)
- Clean inputs: 60 AF windows drawn from AFIB-annotated spans of AFDB, and 60 normal windows drawn from NSRDB. Both drawn with seed 7 from sorted lists, before any scoring, so selection cannot depend on outcome.
- Noise records `em`, `ma`, `bw` are added at SNR 24, 18, 12, 6 and 0 dB. Noise power is scaled so that clean power / noise power equals the target SNR. The noise start offset is drawn with seed 7.
- Endpoints per noise type and SNR: AF-window sensitivity (window `high`) and normal-window specificity, Wilson 95% CI, plus unreadable counts.

## Longer recordings
- Every record is analysed in full (AFDB records are about 10 hours each). Report analysed hours, and the false-flag rate per normal-sinus hour for P1 and P2.

## Reporting rules
- All results are reported, including the ones that look poor. Small-sample CIs are reported as they are.
- Descriptive only. There is no PASS or FAIL threshold in this version.
- Not clinical validation. No claim about population prevalence, PPV or NPV from these case mixes.
- Data, logs and any intermediate files are kept in CI artifacts or the results branch only. No patient identifiers beyond the public record names are written.

## Amendment A (committed before any analysis result was seen)
- Reason: the first CI run stopped because PhysioNet's AFDB `SHA256SUMS.txt` has no `.dat` entry for some records (23 `.dat` lines for 25 records). Those signal files cannot be checksum-verified against PhysioNet's published list.
- Rule added: an AFDB or NSRDB record whose `.dat` file has no entry in its database's `SHA256SUMS.txt` is excluded by name, counted in the report under `exclusions`, and is NOT scored. Every other file is still verified, and any download or checksum mismatch on a listed file still stops the run.
- No outcome (flag, band or window count) had been computed when this amendment was written. The run that stopped on the missing checksum produced no patient results.
- Effect: AF patients analysed will be fewer than 25, and the report states the exact count.
