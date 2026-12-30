# Other-rhythm false positives — investigation (no threshold change)
Owner instruction: do not raise threshold to suppress flags; genuine AFib
would be suppressed too. Investigate subtypes/waveform first. Done.

## Data
CinC2017, out-of-fold scores, rhythm-present denominator (incl.
gate-rejected; live pipeline never scores unreadable). AFib high n=595, Other high (FP) n=338,
Other low n=1657, Normal high n=94, AFib missed-low n=54.

## Finding 1: RR irregularity does not separate FP from AFib
Other-FP median rr_cv 0.244 vs AFib-TP 0.235; entropy 2.10 vs 2.25;
frac_dev identical 0.317. The model flags them because on irregularity
amount they genuinely look like AFib. Weak separators only: heart rate
(AUC 0.613, AFib faster 92 vs 81 bpm), rr_entropy 0.577, rr_autocorr
0.579, RMSSD/SD1 flipped 0.609 (FP more variable beat-to-beat).

## Finding 2: FP subtypes (clusters, hypotheses not diagnoses)
- 49% AFib-like irregular, no ectopy pattern: likely flutter variable
  conduction / multifocal atrial tachycardia / sinus arrhythmia variants.
  Indistinguishable on single-lead RR features.
- 28% ectopy pattern: short-long 0.167, autocorr -0.261 (premature beats
  + compensatory pause). Structured irregularity.
- 23% fast + wide QRS: HR 115, qrs_width 0.037 (flutter/SVT/aberrancy
  hypothesis).
- 1% bigeminy-like: autocorr -0.99.
(Cluster shares sum to 101% — rounding.)

## Finding 3: morphology probe also weak
P-wave ratio AUC 0.439, template correlation 0.421, fibrillatory power
0.526, beat amplitude CV 0.457 (150/group real records). Single-lead
morphology at this quality does not rescue separation.

## Conclusion
This is a single-lead information ceiling, not a threshold problem.
Raising threshold trades FP for missed AFib (missed-low already 7.8%;
their rr_cv 0.123 overlaps Other-TN 0.105). Correct responses:
1. Clinician waveform review remains mandatory (already enforced).
2. Ectopy-pattern + fast-wide-QRS subtypes can be *labelled* for the
   clinician (differential note), not auto-suppressed.
3. Longer recordings help (60s AUC 0.993 vs 10s 0.950 measured).
4. Multi-lead / 12-lead confirmation pathway (already referral task).
5. Ectopy-labelled dataset needed to train subtype classifier — BLOCKED
   on data, not faked.
Scripts: validation/other_rhythm_investigation.py, morphology_probe.py
