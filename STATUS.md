# Cardia status (31 Dec 2026)

Source: Hugging Face copies of PTB-XL and Chapman-Ningbo only. No simulated or invented data.

## Candidate vs locked model (high band, lead I, 500 Hz)

| Test | AF caught | Flutter caught | False alarm | Rule |
|---|---|---|---|---|
| Same-source held-out, Chapman (301 AF) | 89.4% -> 99.0% | 74.2% -> 91.7% | 4.1% -> 3.9% | pass |
| Same-source held-out, PTB-XL (139 AF) | 79.9% -> 92.1% | 2/6 -> 3/6 | 2.6% -> 2.9% | pass |
| Transfer: train Chapman, test PTB-XL (1,375 AF, 68 flutter, 19,724 other) | 82.7% -> 96.7% | 26.5% -> 73.5% | 2.9% -> 5.3% | **fail** |
| Transfer: train PTB-XL, test Chapman (1,558 AF, 6,992 flutter, 33,615 other) | 88.8% -> 99.1% | 75.4% -> 90.8% | 3.95% -> 6.8% | **fail** |

Rule (fixed before running): on each test set, AF and flutter caught must both rise, and false alarms may rise by at most 0.5 points.
Both transfer tests break the false-alarm limit (rises of 2.4 and 2.9 points).
Same-source passes are optimistic: those test sets were used in earlier design choices.

## Pre-registered escalation test (second check, locked-low recordings only)

| Test | AF caught | Flutter caught | False alarm (locked -> with escalation) | Result |
|---|---|---|---|---|
| Train Chapman, test PTB-XL | 94.0% -> 97.5% | 38.2% -> 47.1% | 6.9% -> 7.8% | Fail (rise 0.9 > 0.5) |
| Train PTB-XL, test Chapman | 97.2% -> 99.2% | 84.7% -> 89.4% | 7.5% -> 8.9% | Fail (rise 1.3 > 0.5) |

Thresholds were fixed on each training source's validation split. The rule was not changed after seeing results.

## Pre-registered test on MIT-BIH AF database (new data for both models)

Source: Hugging Face mirror dronefreak/MIT-BIH-Atrial-Fibrillation (ODC-By 1.0, built from PhysioNet afdb-1.0.0; mirror checks against SHA256SUMS). Ambulatory 2-lead Holter, 250 Hz, 30 s single-rhythm windows, ECG1, ADC at 200 adu/mV (WFDB default for uncalibrated gain). Not a handheld device.

| View | AF caught | Flutter caught | Other-rhythm false alarm |
|---|---|---|---|
| Pass rule (scored windows only): locked -> candidate | 96.4% -> 99.4% (9,371 -> 9,660 of 9,722) | 30.4% -> 78.8% | 6.2% -> 4.0% |
| Post-hoc, all windows, unreadable counted as miss: locked -> candidate | 85.5% -> 99.3% | 30.1% -> 79.0% | 6.0% -> 5.8% |

Pass rule: PASS. Post-hoc view is descriptive only; it was added after the pass rule was fixed.
Record level: all 22 AF records caught by both models (by majority of windows).

Caveats that block any product change:
- Locked model refused 1,234 of 10,956 AF windows (11%) as unreadable on this ambulatory signal. The candidate has no quality gate, so it scores those windows too. Swapping models would remove that gate, and the candidate has not been tested on noise for that reason.
- Gain is assumed (uncalibrated); the lead is not named on the card.
- Candidate threshold was fixed in an earlier run, not tuned here.
- Ambulatory 2-lead Holter is not the handheld device. This is one more external dataset, not a device test.

Across external tests so far: AFDB passes the rule; both cross-source transfer tests and both escalation tests failed on false alarms.

## Pre-registered test on CPSC 2021 paroxysmal AF (real Holter-type ECG, 2 leads, 250 Hz)

Source: Hugging Face release dayveedd/ecg-af-250hz, CPSC 2021 subset (CC BY 4.0). Set: first 1000 recordings by name; 457 contributed labelled windows; up to 20 windows per recording; labels from rhythm episodes; lead I; footer units mV for all used recordings. Flutter is not labelled in this set.

| View | AF caught | Normal false alarm |
|---|---|---|
| Pass rule (scored windows): locked -> candidate | 96.7% -> 98.4% | 3.9% -> 5.0% (rise 1.08 > 0.5) |
| Post-hoc (unreadable counted as miss): locked -> candidate | 65.3% -> 98.7% | 3.2% -> 12.9% |
| Post-hoc record level (AF recordings caught): locked -> candidate | 265/378 -> 375/378 | |

Result: FAIL on the pre-registered rule.

Important findings:
- The live model's quality gate refused 1,443 of 4,442 AF windows (32%) and 171 of 914 normal windows (19%) on this real data.
- The candidate has no gate. On the windows the live model refused, it raised false alarms; the post-hoc normal false-alarm rate of 12.9% is a safety concern.
- Limits: only 457 of 1000 recordings had eligible labelled windows; sampling is capped at 20 per recording; ambulatory, not handheld.

## Weaknesses

| Weakness | Status |
|---|---|
| Flutter missed by live model | Candidate catches more, but raises false alarms on transfer. Not safe to replace live model. |
| Rejected AF recordings (8% in PTB-XL) | Not fixed. No noise data to justify loosening the gate. |
| Only tested on the same sources | Transfer test done; it fails the false-alarm limit. |
| No handheld or own-device data | Not available on Hugging Face. Needs real device recordings with clinician labels. |
| No clinical validation or approval | Not started. Needs ethics approval, consent and clinician labelling. |
| API and clinician screens untested by me | Not done. |
| CI fails without a dataset not in git | Not fixed. |
| Older repo tests use constructed inputs | Owner has not decided; not removed. |

## Next
1. Do not replace the live model with the candidate yet. The quality gate is now the main issue: 32% of AF windows are refused on real Holter data. A quality-gate decision needs noise data before any swap.
2. Get own-device, cardiologist-labelled recordings (see HANDOFF.md).
3. Both transfer-tested options fail the false-alarm limit. Any new candidate needs a new pre-registered rule and a new untouched test set; do not retune on these.
