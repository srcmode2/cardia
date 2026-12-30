# Cardia Deep Research — 2026-12-31

Clinician-supervised cardiac screening and follow-up platform. Not autonomous
diagnosis, not treatment, not mass screening. Evidence separated: hard-outcome
proof / detection accuracy / guideline opinion / vendor claims. No invented
facts; unverified items flagged.

## 1. AF screening evidence: detection is not health benefit

### USPSTF (2022)
Asymptomatic adults ≥50, no AF/symptoms/prior TIA-stroke: Grade I —
evidence insufficient to assess balance of benefits/harms. Consistent 2018.
Expanded review incl. BP cuffs, pulse oximeters, smartwatches still
insufficient. Prevalence <0.2% <55y to ~10% ≥85y. Subclinical AF stroke risk
and anticoagulation threshold uncertain.
https://uspstf.ahrq.gov/uspstf/recommendation/atrial-fibrillation-screening
https://jamanetwork.com/journals/jama/fullarticle/2788340
Implication: never claim USPSTF recommends screening. Programme must justify
targeting, confirmation, treatment cascade, outcome monitoring itself.

### LOOP (Lancet 2021, n=6,004, Denmark, 70-90y + risk factor)
ILR 1,501 vs usual 4,503, median 64.5mo. AF diagnosed 31.8% vs 12.2%
(HR 3.17), anticoagulation 29.7% vs 13.1% (HR 2.72), stroke/systemic
embolism 4.5% vs 5.6% HR 0.80 (0.61-1.05) p=0.11 NS, major bleeding
4.3% vs 3.5% HR 1.26 NS. Triple detection did not significantly prevent
stroke. Brief subclinical AF likely lower risk; bleeding offsets.
https://cardiodoc.org/trials/loop/

### STROKESTOP (Lancet 2021, n=28,768, 75-76y Sweden)
Handheld single-lead twice daily 2 weeks, 51.3% uptake, 6.9y. Composite
stroke/embolism/bleeding admission/death 31.9% vs 33.0% HR 0.96
(0.92-1.00) p=0.045, NNI ~91. Small, borderline, narrow population,
healthy-participant bias. Strongest hard-outcome support, still modest.
https://pubmed.ncbi.nlm.nih.gov/34469764/

### ESC 2024
ECG confirmation (12/multi/single-lead) Class I A to establish clinical AF;
physician ECG review Class I; single-lead ≥30s usual; PPG cannot confirm.
Routine rhythm assessment ≥65 at healthcare contact Class I C.
Population prolonged ECG screening consider ≥75 or ≥65+CHA2DS2-VA factors
Class IIa B. CHA2DS2-VA sex-neutral, OAC ≥2 recommended, consider 1.
AF-CARE framework. doi:10.1093/eurheartj/ehae176
https://www.atrialharmony.org/learn/looking-for-af

### ACC/AHA/ACCP/HRS 2023
Clinician visual ECG interpretation for initial AF diagnosis regardless of
device; ≥30s rhythm strip or 12-lead. Screening high-risk asymptomatic not
shown to improve survival/stroke; no routine population screening
recommendation. Concordant USPSTF. Secondary class assignments unverified
against full text — check before publication.

### Targeted vs mass
Meta-analysis 25 studies n=88,786: new AF 1.5%, systematic 1.8% vs
opportunistic 1.1%, repeated 2.1% vs single 1.2% (detection only).
Cochrane/SAFE UK ≥65: systematic ≈ opportunistic detection, opportunistic
cheaper per case (£337 vs £1,514, 2001-03 UK, not transferable).
Overlap of guidelines: targeted older/higher-risk, ECG-confirmed.

### PPV arithmetic (Cardia-relevant)
Cardia locked t=0.15: sens 0.860 spec 0.944 readable (OOF). PPV measured:
0.122 @1% prevalence, 0.419 @5%, 0.604 @10%. At TEFF-AF Ethiopia 0.43%
overall prevalence (n=3,000, median 31y, KardiaMobile; 1% >40y, 6.67% ≥70
small n; 2/13 anticoagulated) mass screening PPV collapses ~<10%.
Algorithm-positive ≠ diagnosis; clinician ECG review filters false
positives at cost of time/referrals/anxiety. Report algorithm PPV,
clinician-confirmed PPV, inconclusive rate, time-to-confirm separately.
Paroxysmal AF: single tracing poor rule-out; repeat raises yield + burden.

### Anticoagulation
Clinical AF: warfarin stroke -64% (Hart 2007, 29 trials n=28,044), major
bleed +≤0.3%/yr. DOAC vs warfarin COMBINE-AF n=71,683 stroke/embolism
HR 0.81, ICH HR 0.45. Subclinical AF: NOAH-AFNET6 n=2,536 edoxaban NS
benefit, major bleed HR 2.10; ARTESiA n=4,012 apixaban stroke HR 0.63,
bleed up; meta ischaemic RR 0.68, major bleed RR 1.62, no mortality gain.
Never borrow 64% as programme benefit for brief screen-detected AF.
Individual decision: CHA2DS2-VA, bleeding, valvular (DOAC contraindicated
moderate-severe MS/mechanical valve), renal, interactions, supply/adherence.

### SSA context
AF/flutter <1% general, 16-22% heart failure, 10-28% rheumatic, 3-7%
cardiology admissions; OAC use CHA2DS2-VASc≥2 9-79% across countries.
Younger, more rheumatic valvular, undertreated, INR monitoring hard.
European age cutoffs may not transfer; HF/rheumatic/hypertension/prior
stroke/irregular pulse may out-yield age alone. Validate locally.

## 2. Validation standards vs Cardia state

### STARD-AI (Nat Med 2025, 40 items)
Primary framework for retrospective diagnostic accuracy. Requires intended
use, ethics, eligibility participant+data level, dataset source/annotation,
devices/software versions, preprocessing replication, index test development
train/val/test/external sizes, prespecified cutoffs, reference standard,
blinding, indeterminate/missing handling, variability, sample size, error/
bias/fairness analysis, participant flow, demographics per set, cross-tab,
accuracy+CI, adverse events, limitations/generalisability.
https://www.nature.com/articles/s41591-025-03953-8
Cardia has: OOF confusion all 8,528, coverage 84.3%, Wilson CIs, locked
thresholds, AFDB external, calibration Brier 0.036 AUC CI 0.958-0.970,
other-rhythm error analysis. Gaps: participant demographics/flow (CinC
patient identity unpublished), device provenance, fairness subgroups
(age/sex/comorbidity absent), prospective reference standard, adverse
events, sample-size rationale for pilot.

### DECIDE-AI (BMJ/Nat Med 2022, 27 items)
Early-stage live clinical evaluation: human factors, workflow, safety,
learning curve, modifications. Cardia not yet live; silent-mode prospective
phase is DECIDE-AI territory. Gap: no user/workflow evaluation, no
clinician disagreement prospective data (retrospective matrix exists).

### TRIPOD+AI (BMJ 2024, 27 items)
Prediction model development/evaluation reporting: data sources,
representativeness, predictors/outcome timing, missing data, sample size,
full specification/access, internal validation, discrimination+calibration
+clinical utility, external validation/transportability, subgroups/fairness.
https://www.bmj.com/content/bmj/385/bmj-2023-078378.full.pdf
Cardia: decision curve done (net benefit negative @1% pt0.15 — targeted
screening load-bearing), calibration done. Gaps: transportability to Kenyan
clinic population unproven, subgroup fairness absent.

### Quality standards
ISO 14971 risk management, IEC 62304 software lifecycle, ISO 13485 QMS,
IEC 62366-1 usability. Cardia has hazard register, SBOM, integrity verifier,
audit hash chain; no certified QMS, no usability engineering file, no
formal risk management file to standard. Reporting guidelines ≠ approvals.

### Prospective milestone (next evidence)
Consecutive eligible, intended setting, silent mode first, independent
clinician reference, unreadable/excluded recorded, workflow comparator,
missed/false/adverse documented, referral/follow-up completion, by
clinic/device/subgroup. DECIDE-AI + STARD-AI reporting. Ethics + approvals.

## 3. Kenya regulation: two workstreams, never conflated

### PPB Medical Device Software guideline
HPT/PER/GUD/099 Rev 0, Feb 2026, published portal Apr 2026 (16 Apr cited).
SaMD/SiMD/AI-enabled, platform-independent, medical purpose triggers.
IMDRF 4-category matrix: condition critical/serious/non-serious ×
treat-diagnose/drive/inform. Cardia screening driving referral likely
Category II-III — formal determination required, do not assume.
Registration via PPB portal/PRIMS, IMDRF essential principles, ten document
sets, IEC 62304/ISO 14971/IEC 62366-1/ISO 13485 referenced, cybersecurity
as safety, GMLP 10 principles, representative Kenyan training data,
train/test separation, post-market monitoring, bias documentation,
Data Protection Act 2019 + Digital Health Act 2023 compliance named.
Local Technical Representative machinery (Health Act 2017).
https://www.lawlab.africa/analysis/kenya-mdsw-samd-guideline.html
https://clay-law.com/ai-enabled-medical-devices-regulation-kenya-ppb/
Vendor/consultant pages are claims, confirm fees/classification with PPB.

### DHA certification
Digital Health Act 2023; Health Information Management Procedures
Regulations 2025 LN76. Reg 36-37: DHA certifies; facility must not use
uncertified solution. Self-attestation first, Form HMIS 4, incorporation,
data controller particulars, system manual/spec, ODPC registration evidence.
Scoring domains reported: functionality 35%, security/privacy 30%,
reporting 20%, interoperability 15% (secondary source, verify portal).
Blockers: ODPC registration, DPIA, encryption at rest+transit.
https://admin.dha.go.ke/uploads/The_Digital_Health_Health_Information_Management_Procedures_Regulations_2025_09301b40fa.pdf
https://health.nanto.com/blog/dha-certification-kenya

### Kenya Core FHIR IG
v1.0.0 active, FHIR R4 4.0.1, 25 profiles, 42 value sets, 37 code systems
(secondary reporting dates differ Aug/Oct 2026 — verify fhir.dha.go.ke).
Patient Summary IG draft 0.1.0. Registries: Client, Health Worker,
Facility, Terminology, Shared Health Record. Cardia FHIR Observation+
DiagnosticReport preliminary, no Condition — correct; profile meta tagged
conformance-unverified. Next: validate with HL7 validator vs Kenya Core
package, patient/facility/worker identifiers, referral/encounter resources.
https://health.nanto.com/blog/dha-fhir-conformance-testing-kenya

### Data governance
ODPC registration, DPIA maintained, consent/lawful basis, purpose limitation,
RBAC+MFA, encryption/key management, backup/restore tested, tamper-evident
audit (hash chain built), data subject rights, retention schedules separate
for clinical record / audit log (20y cited in regs — verify text) / research.
Breach: 48h DHA + 72h ODPC where applicable (verify current regs/guidance).
Cardia gaps: MFA absent, pentest absent, DB-enforced tenant isolation
(Postgres RLS written not executed), DPIA not done, ODPC not registered.

## 4. Competitors: detection commoditized, workflow gap real

- AliveCor KardiaMobile 1L/6L/Card: FDA 510(k) cleared, ~$75-149 retail
  Nov 2026 secondary prices, 6L sens/specificity high in cardiology cohorts,
  BASEL 2023 single-lead inconclusive 26%, sens 79% spec 69% automated,
  physician overread resolves ~99%. Subscription KardiaCare optional.
- Apple Watch ECG FDA-cleared 2018, pooled sens ~95%; worst-case broad-rhythm
  study sens 69.1% spec 72.6%, unclassified 20.1%; false positives flutter/AT
  62.5%, sinus 31.3%. Physician read >94% sens, other rhythms still poor.
  https://pmc.ncbi.nlm.nih.gov/articles/PMC12287963/
- iRhythm Zio patch: prolonged ambulatory, US payer model, not LMIC clinic
  screening economics.
- Philips/GE ECG AI: hospital 12-lead installed base, enterprise sales.
- Tricog India: hub-and-spoke 12-lead, AI first read + 24x7 doctor verify,
  stated critical ≤10min others ≤20min (company target, no published SLA),
  Odisha STEMI median ECG-diagnosis 5.0min n=172,189 programme paper with
  Tricog co-author (timing, not accuracy), Karnataka STEMI network scale
  vendor-reported. Lesson: service + verified report + referral path sells,
  algorithm alone doesn't. http://tricog.com/instaecg-for-gp-clinics-india/
Gap: none owns closed-loop targeted screening + follow-up coordination for
clinics without cardiologists in LMIC at sustainable price. Unproven that
anyone pays; no sustained self-financing LMIC AF screening service found.

## 5. LMIC economics + access bridge
WHO HEARTS: 6 modules, team-based, protocols, medicines/tech, monitoring;
38 countries, 22.9M treated by 2024 reported; Bangladesh quasi-exp control
62.0% vs 49.7%. Attach AF case-finding to hypertension/NCD clinics where
prevalence + treatment pathway exist, not standalone mass screening.
https://www.ovid.com/journals/hart/fulltext/10.1136/heartjnl-2024-324253~evaluation-of-the-world-health-organization-hearts
Bridge = CHW/CHP/pharmacist/nurse intermediary with smartphone; patient
needs nothing (no app/literacy/button-phone assumption). BP cuff/pulse
first filter → ECG confirm → result in person/voice, Kiswahili reviewed
scripts, never unconfirmed diagnosis as fact. Measure cost/completed
screen, cost/confirmed case, staff min/review, repeat rate, referral
completion, OAC persistence. Kill if clinics won't pay after PPV/inconclusive
burden shown, or referral/treatment cascade cannot complete.

## 6. Other-rhythm false positives + single-lead ceiling
Literature: flutter/AT dominant FP, sinus+ectopy, sinus arrhythmia;
PAC burden drives single-lead FP (18.8 vs 5.4/min), six-lead AUC 0.971 vs
single 0.898 in ectopy-controlled study; P-waves obscured lead I/filtering,
flutter often invisible lead I.
https://www.frontiersin.org/journals/cardiovascular-medicine/articles/10.3389/fcvm.2023.1160242/full
Cardia measured: Other high 300/2,456, FP rr_cv/entropy ≈ AFib TP, weak
separators HR AUC 0.613, morphology probe P-wave AUC 0.439 — information
ceiling, not threshold. Do NOT raise threshold (Glen directive, suppresses
genuine AFib). Mitigations: descriptive rhythm flags (built), mandatory
clinician review, longer/repeat recording, 12-lead pathway, ectopy-labelled
dataset for future independently validated rhythm classifiers. Descriptive
flags ≠ diagnoses.

## 7. Ranked next improvements
1. Named clinical owner + protocol approval (unblocks governance, PPB/DHA).
2. Silent-mode prospective DECIDE-AI/STARD-AI evaluation design + ethics.
3. PPB classification determination + DHA self-attestation gap analysis.
4. Kenya Core FHIR validator conformance; identifiers/registries design.
5. DPIA + ODPC registration path; MFA; pentest; Postgres RLS executed.
6. Targeted eligibility in protocol: ≥65 contact, ≥75/≥65+risk prolonged,
   local HF/rheumatic/hypertension validation; cascade metrics dashboard.
7. Cost-per-confirmed-case instrumentation; buyer willingness-to-pay tests.
8. Ectopy/flutter-labelled external dataset; rhythm classifier research
   version separate from locked model.
9. Offline-first sync states, Kiswahili voice/SMS approved scripts.
10. Usability file IEC 62366-1, risk file ISO 14971, QMS ISO 13485 roadmap.

## Verdict
Defensible: targeted clinician-supervised ECG-confirmed case-finding with
closed-loop follow-up, measured accuracy/coverage, honest PPV.
Not defensible: mass screening benefit, autonomous diagnosis/treatment,
clinical validation, regulatory readiness, willingness to pay. Next
breakthrough consistency/traceability/operational safety, not AI features.

## Addendum: detailed lane findings

### Kenya specifics
PPB guideline face Feb 2026 Rev0; 16 Apr 2026 portal publication secondary.
Conditional category: diagnose serious=III, drive critical=III, inform
serious=II, diagnose critical=IV in play. Proposed fees local CatIII $1,000
foreign $2,000 + admin; confirm. Ten dossier sets incl clinical evidence
sens/spec/PPV/NPV in intended Kenyan population, Essential Principles,
labelling/version, V&V tested=registered version, cybersecurity, GMLP.
Locked model simpler than continuous learning; intended-use change = new
application.
DHA Reg37(1): facility shall not use uncertified solution. Reg38 HMIS4 +
self-attestation + ODPC + DPIA + security/backup policies + cyber assessment.
Certificate 2y. Fees vendor KES20k, testing mHealth 50k/outpatient 100k/
telemedicine 250k bucket unverified. Reg12 MFA/RBAC/encryption/audit all
actions tamper-proof retained ≥20y quarterly review. Breach DHA 48h HMIS1,
corrective 72h after; ODPC processor→controller 48h, controller→Commissioner
72h real risk. DPIA §31, 60-day pre-processing submission secondary-verified
— critical path. Kenya Core v1.0.0 Active 2026-10-02 primary, KPS draft
0.1.0 not normative. Intended-use lock + PPB/DHA written classification first.

### LMIC economics specifics
LMIC meta 37 reports: confirmed AF 1.24%, newly detected 0.95%, prediction
interval 0.08-9.97%; confirmation completion 57.5-61.8%, anticoagulation
coverage eligible 22.8%. Sri Lanka n=10,000 ≥50: targeted 47 cases $1,496
($31.83/new case derived) vs systematic 48 $2,123, systematic vs targeted
$628/additional case — targeted wins. Nigeria model $1.60/screened,
$1,363/QALY warfarin vs $12,587 NOAC, modelled not measured. VITAL-AF
screening new AF 1.72% vs 1.59% NS. BASEL intention-to-diagnose AliveCor
79/69 vs 95/96 excluding inconclusive — denominator honesty decisive.
Kill criteria proposed: ITD sens<85/spec<90, inconclusive>10% after repeat,
PPV<50% at real prevalence, confirmed yield<0.5% targeted, confirmation
<70%, treatment initiation<50% eligible, cost/confirmed >>$32 benchmark
without offset, no buyer for cascade.

### Standards gaps ranked
Intended use/reference/analysis unit definition; no prospective DECIDE-AI
live evaluation; AFDB 44-unit precision/representativeness; quality-gate
denominator reporting; fairness/subgroup absent; OOF leakage audit reporting;
calibration/output meaning; human factors untested; ISO14971 file not
evidenced; IEC62304/ISO13485 maturity unknown. STARD-AI primary now,
TRIPOD+AI if probability claims, DECIDE-AI to design live study.
