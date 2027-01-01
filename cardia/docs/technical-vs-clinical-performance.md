# Technical performance vs clinical performance

Model `cardia-v2-onnx-3583d4962b34`. Locked thresholds: quality reject
0.05, borderline 0.05, high 0.15. No threshold was changed for this
report. Machine-readable companion:
`reports/technical-vs-clinical-performance.json`.

## The separation

**Technical performance** is what every number below is: retrospective
behaviour on recorded datasets, split by dataset, duration, unit of
analysis, coverage, band definition and rhythm. It proves the pipeline
scores, rejects and queues as designed on those recordings.

**Clinical performance** does not exist yet. It would require
prospective patients in the intended setting, a cardiologist reference
standard, a signed protocol with a named clinical owner, measured
referral/confirmation/treatment completion, and regulatory approval
(PPB/DHA/DPIA). No number in this document may be quoted as clinical
sensitivity, clinical specificity or patient benefit.

## Results, separated

### By dataset, duration and unit

| Dataset | Unit | Duration / fs | AF n | Coverage | Sens high (scored) | Sens high-or-borderline (scored) | ITD sens high* | ITD high-or-borderline* |
|---|---|---|---|---|---|---|---|---|
| CinC2017 OOF | record (patient ID unpublished) | mostly 30–60 s, 300 Hz | 738 | 88.2% | 560/651 = 86.0% | 600/651 = 92.2% | 560/738 = 75.9% | 81.3% |
| Chapman-Shaoxing+Ningbo | record | 10 s, 500 Hz | 465 | 85.2% | 359/396 = 90.7% | 385/396 = 97.2% | 359/465 = 77.2% | 82.8% |
| MIT-BIH AFDB | 30 s window (23 records, 44 record×rhythm units) | 30 s windows | 889 windows | 92.5% | 799/822 = 97.2% | 98.0% | 89.9% | 91.6% |
| MIT-BIH Arrhythmia | 30 s window (48 records, AF in 7) | 30 s, 360 Hz | 245 windows | 98.4% | 230/241 = 95.4% | 98.8% | 93.9% | 97.1% |

\* Intention-to-diagnose: unreadable counted as not detected. This is
the honest screening denominator. Scored-only sensitivity flatters the
system by exactly the rejection rate.

Window-level rows (AFDB, MIT-BIH) overstate independent evidence:
windows from one patient are correlated. AFDB record×rhythm units:
sensitivity 100%, specificity 95.2% (44 units, small-n). MIT-BIH AF is
~7 patients. Neither is patient-level performance. CinC patient
identity is unpublished, so record-level OOF is the honest unit there.
Chapman records are the closest to patient-level, still retrospective
and hospital-collected.

Reproducibility note (2027-01-01, audit-2027-03): the 12,007 figure below was produced with six pre-dedupe offsets (0/25/50/75/100/125) whose sampling code is not in the repository. Re-running all 40 offsets with the current code gives 11,963 unique records and the same AFIB rejected count (465). The 12,007 figure must be treated as not reproduced until the owner decides which result to adopt. See cardia/reports/audit-2027-03-heavy-reproduction.md.

Note on Chapman n: combined file now 12,007 unique records / 465 AFIB
(69 unreadable), 40 disjoint systematic samples (offsets 35–38 added
2026-12-31, verified disjoint before combining, hash mismatches 0;
offsets 7, 19 and 32 discarded for overlap with pre-dedupe samples,
never deduplicated).

### Signal-quality coverage

Coverage is a performance result, not a footnote:

- CinC OOF: 84.3% overall; AF 88.2%, Normal 87.1%, Other 87.3%,
  Noisy 0% (284/284 rejected). Short traces reject more: <30 s
  unreadable 22.5–24.7% vs 30–60 s 9.8–11.8%.
- Chapman 10 s: AF 85.2%, flutter 85.0%, SR-only 97.0%,
  OTHER_noSR 94.4%. The 10 s duration is below the ≥30 s preferred
  acquisition; coverage loss here is partly a duration effect and must
  not be averaged away with 30 s datasets.
- AFDB windows 95.1%, MIT-BIH windows 96.0% — curated inpatient
  Holter. Field coverage will look like CinC/Chapman, not these.

### High-band vs high-or-borderline sensitivity

Borderline is a clinician-review band, not a detection. Quoting
high-or-borderline as "sensitivity" without naming the band overstates
detection by 6–7 points on CinC/Chapman. Both are reported above,
always labelled. Borderline also creates workload: repeat ECG at
+2/+4 days plus clinician review.

### Rhythm-specific false positives (high band, scored)

- CinC Other rhythm: 300/2,145 = 14.0% gate-passed (corrected
  denominator; Normal 64/4,397 = 1.5%).
- Chapman flutter: 1,339/1,784 = 75.1% high — clinically reviewable,
  false positive for an AFib label, never to be labelled AFib.
  OTHER_noSR 5.0% high; SR-only 2/1,532 high.
- MIT-BIH ectopy dose–response (sinus windows, high rate by ectopic
  fraction): <1% 0.4%, 1–5% 1.8%, 5–10% 6.8%, 10–20% 22.4%,
  20–40% 55.7%, ≥40% 53.7%. Frequent ectopy is the dominant FP
  mechanism; RR-irregularity features cannot separate it from AF.
  Mitigation is the ectopy-pattern flag + clinician review, not a
  threshold raise (which would suppress genuine AF).
- Specificity is a property of the screened population: MIT-BIH
  0.920 all non-AF vs 0.993 low-ectopy sinus; CinC OOF 0.944.

### Intended screening population

Intended use is targeted case-finding in risk-enriched adults
(≥65, or ≥65 with stroke-risk factors; ESC 2024), clinician-confirmed,
not mass screening. PPV from CinC OOF scored sens 0.860 / spec 0.944:
**0.135 at 1% prevalence, 0.449 at 5%, 0.632 at 10%** — before
coverage loss and confirmation attrition. Chapman SR-only specificity
(0.999) must never be used for field PPV; the field rhythm mix
contains flutter and ectopy. Chapman AF scored ≥65: 268/297 high;
<65: 91/99 — subgroups too small for fairness claims, and CinC/AFDB
carry no usable demographic labels.

## The rejected cohort: Chapman 69/465 AFIB unreadable

14.8% of AFIB recordings received no score. Characteristics from the
combined rows (machine-readable in the combined file's
`rejected_cohort` block):

- Median quality score 0.172 vs 0.0013 for scored AFIB — genuinely
  poor-signal traces, not near-threshold cases.
- Median age 74, same as scored; 58/69 aged ≥65. AF coverage
  ≥65 is 297/355 = 83.7% vs <65 99/110 = 90.0% — a 6.3-point gap,
  already outside the <5-point acceptance criterion below. Sex gap:
  female 162/195 = 83.1%, male 234/270 = 86.7% (3.6 points).
  Rejection concentrates in exactly the intended screening population.
- 36 male / 33 female; median 1 extra diagnosis code beyond AFIB
  (same as scored — comorbidity count does not explain rejection).
  Flutter rejects similarly (316/2,100 = 15.1%, median age 76);
  SR-only rejects only 47/1,579 = 3.0%, so rejection tracks rhythm/
  age/quality, not a uniform device effect in this dataset.

What happens to a rejected recording in the pathway (code, tested):
state `awaiting_rerecord`, a `rerecord` task due in 24 h, no score
shown as reassurance; a second unreadable trace escalates to
`clinician_confirm` with an alternative 12-lead route
(`repeated_unreadable_threshold = 2`); urgent symptoms or safety-gate
findings override straight to clinician review. Overdue tasks escalate
by tier in the sweep. What is **not** yet proved: that a real patient
returns for the re-record, that a clinician acts on the escalation,
or that anyone is notified — no notification provider or roster exists.

### Acceptable-performance criteria for the rejected cohort

A pilot must pre-specify and meet, per site and subgroup:

1. Coverage reported with every sensitivity figure; ITD sensitivity
   (unreadable = not detected) is the headline, scored-only secondary.
2. AF coverage ≥90% at the protocol acquisition (≥30 s), or the
   shortfall explained by measured acquisition failure, not hidden.
3. ≥90% of unreadable cases re-recorded or clinician-reviewed within
   the protocol window; 100% accounted for (none silently closed).
4. Repeat-unreadable patients reach an alternative ECG route; time
   from first unreadable to definitive rhythm recorded.
5. Coverage gap between age/sex/site subgroups <5 points, or a
   corrective acquisition intervention with re-measurement.
6. No unreadable result communicated to a patient as "normal".

Until a prospective study measures these, rejected-cohort performance
is a designed pathway, not a demonstrated one.

## Verdict

Technical performance: strong discrimination where scored (AUC
0.967 CinC OOF, 0.999 Chapman vs SR-only, 0.979 AFDB windows),
coverage 84–87% in field-like data, ectopy/flutter false positives
quantified, ITD sensitivity 76–78% on CinC/Chapman. Clinical
performance: unmeasured. The gap between those two sentences is the
pilot.
