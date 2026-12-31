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
1. Do not replace the live model with the candidate yet.
2. Get own-device, cardiologist-labelled recordings (see HANDOFF.md).
3. Both transfer-tested options fail the false-alarm limit. Any new candidate needs a new pre-registered rule and a new untouched test set; do not retune on these.
