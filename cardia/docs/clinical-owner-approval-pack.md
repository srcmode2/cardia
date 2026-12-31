# Cardia clinical-owner approval pack

Status date: 2026-12-31. Protocol `0.1-draft`, `approved_by: None`,
`effective: None` (`agent/protocol.py:7-12`).

## The blocker, plainly

**No clinician has approved any rule in this document.** Engineering implemented
and tested a complete workflow; implementation and test coverage are not clinical
authorisation. Every value below — heart-rate thresholds, repeat intervals,
escalation SLAs, referral gating — is a candidate engineering choice that must not
become an operational clinical rule merely because it is coded, tested, and
passing. A qualified, named clinical owner must approve, change, or reject each
rule before any patient-facing or pilot use. Engineering cannot self-approve, and
no clinician is named in this pack because none has agreed to own it.

Until a named clinical owner signs: silent-mode / retrospective use only, no
screening of real patients, no autonomous diagnosis or treatment. This is the
critical-path dependency for the multi-site pilot
(`docs/pilot-readiness-package.md` item 4, now **BLOCKED** on this).

How to use this pack: for each rule, the clinical owner records
**Approve / Change (state new value) / Reject**, signs, and dates. Any "Change"
creates protocol `0.2` (or later) with `approved_by` set to the named clinician
and an effective date; the code change follows the signature, never precedes it.
Threshold changes additionally require a separate experimental model version with
re-validation — never a file edit (startup already refuses scoring if model-meta
thresholds differ from the locked protocol).

Signature block template (repeated per rule below):

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

---

## Rule 1 — Intended population and eligibility — UNAPPROVED

- **Current value:** Adults ≥18 (`eligibility.min_age = 18`); exclude known AFib
  (management pathway, not screening) and pacemaker (clinician review route);
  unknown age/known-AFib/pacemaker status = eligibility unknown → governance hold,
  recording held unscored (`agent/clinical.py: eligibility()`,
  `agent/protocol.py:14`). Intended-use framing elsewhere targets risk-enriched
  case-finding (≥65, or ≥65 with stroke-risk factors; ESC 2024) — but the code
  admits any adult ≥18.
- **Evidence/source:** ESC 2024 opportunistic ≥65 / systematic ≥75 with ≥30 s ECG
  + physician confirmation (research reports 2026-12-31); PPV at locked threshold
  collapses at low prevalence (0.122 @1%, 0.419 @5%, 0.604 @10% —
  `docs/technical-vs-clinical-performance.md`). Validation datasets are not the
  intended population; demographic fairness unmeasurable in CinC/AFDB.
- **Risk if wrong:** Screening low-prevalence adults ≥18 floods clinicians with
  false positives (other-rhythm high 14.0% gate-passed) and dilutes the queue
  away from high-risk patients; excluding pacemaker/known-AFib without a defined
  alternative route abandons those patients; age floor unvalidated below the
  dataset age mix.
- **Decision needed:** Confirm intended population (≥65 targeted vs ≥18 adult),
  exclusions and their alternative routes, and what happens to ineligible/unknown
  patients at each site.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 2 — Quality / borderline / high score thresholds — UNAPPROVED

- **Current value:** Locked: quality reject t=0.05, borderline t=0.05,
  high t=0.15 (`thresholds_locked`, `agent/protocol.py:24`). Unreadable = no
  AFib score shown. Model `cardia-v2-onnx-3583d4962b34`.
- **Evidence/source:** CinC2017 OOF (n=8,528): sensitivity 0.860, specificity
  0.944, coverage 84.3%; intention-to-diagnose high sensitivity 75.9% (unreadable
  counted as not detected). Chapman external (10 s, n=9,316): AFIB coverage
  86.7%, ITD high 77.8%, missed-low 9 counted. Rejection concentrates in the
  intended population (Chapman rejected AFIB median age 77.5, 37/44 ≥65 at
  n=9,017). Other-rhythm false positives investigated; threshold explicitly not
  raised to suppress them (Glen, 2026-12-31) because that can suppress genuine
  AFib. Full separation: `docs/technical-vs-clinical-performance.md`.
- **Risk if wrong:** Too-high high threshold misses AFib (stroke risk, false
  reassurance); too-low floods referral pathway and erodes clinician trust;
  quality gate rejecting ~1 in 7–8 AFIB in 10 s recordings silently removes the
  oldest, hardest-to-record patients from detection unless the rejected cohort
  is recaptured (Rule 10).
- **Decision needed:** Accept these operating points for the intended population
  and acquisition protocol (≥30 s preferred), or require re-derivation on
  prospective/site data before pilot. Any change = new experimental version +
  re-validation + this signature.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 3 — Urgent heart-rate thresholds (>130 / <40 bpm) — UNAPPROVED

- **Current value:** HR >130 or <40 bpm creates a same-day
  `urgent_symptom_review` task (priority 10.0, due within urgent SLA 4 h),
  independent of screening band; code itself labels it
  `candidate_threshold` (`agent/clinical.py: _ensure_clinical_extras`,
  `urgent_hr_bpm = [40, 130]`).
- **Evidence/source:** Engineering candidate, consistent with common tachy/brady
  escalation practice; no Cardia-specific outcome data, no guideline citation
  recorded in code, HR derived from single-lead RR features (measurement error
  under noise/ectopy unquantified for this rule).
- **Risk if wrong:** Too loose — a deteriorating patient waits in a routine
  queue; too tight — artefact/ectopy-driven HR floods the urgent queue and
  real emergencies are buried. HR from a 10–30 s strip is not a monitored rate.
- **Decision needed:** Approve/change the cut-offs, whether they apply regardless
  of symptoms and band, and the required response (same-day review vs immediate
  facility escalation protocol).

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 4 — Low-band safety gate (HR 50–110, wide QRS, fs, lead) — UNAPPROVED

- **Current value:** A low band does **not** auto-close if HR outside 50–110 bpm,
  QRS width proxy >0.12 s, fs outside 200–500 Hz (unreadable, no score), or
  unvalidated/coverage-warning lead — it routes to clinician review
  (`low_band_safety_hr_bpm = [50, 110]`, `wide_qrs_s = 0.12`,
  `agent/core.py: _pathway_tasks`). Distinct from, and narrower than, Rule 3.
- **Evidence/source:** Engineering safety design; MIT-BIH lead finding (V5
  unreadable 10.0% vs MLII 3.7%) supports lead caution; fs envelope from
  validation at 300 Hz with resampled subgroup checks only. The 50–110 window
  and 120 ms QRS proxy cut-off have no recorded clinical source.
- **Risk if wrong:** Too narrow — routine lows (athletes, beta-blocked, anxious
  tachycardia) consume clinician time; too wide — a low AFib score auto-closes
  a patient whose rate/conduction needed review anyway. QRS proxy is not a
  measured QRS duration.
- **Decision needed:** Approve/change the HR window and QRS proxy threshold, and
  confirm which leads/devices may ever auto-close a low band.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 5 — Urgent symptoms list — UNAPPROVED

- **Current value:** `chest_pain`, `syncope`, `severe_breathlessness` escalate
  to same-day urgent review independent of score; `breathlessness`,
  `palpitations`, `dizziness`, `fatigue` recorded but do not escalate
  (`agent/clinical.py:8-9`). Urgent symptoms are rejected in
  research/development environments.
- **Evidence/source:** Engineering candidate list; no guideline citation in
  code; symptom capture depends on worker/patient reporting (literacy, language,
  button-phone constraints untested).
- **Risk if wrong:** Missing red flags (e.g. focal neurology/stroke symptoms,
  haemodynamic instability) delay emergency care behind a screening workflow;
  over-inclusive list floods urgent queue. A screening queue is not an emergency
  pathway — the boundary must be clinically owned.
- **Decision needed:** Approve/change the urgent and non-urgent symptom lists,
  who may record them, and the explicit instruction that emergencies bypass
  Cardia entirely.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 6 — Repeat-recording intervals (borderline +2/+4 days; high-risk low) — UNAPPROVED

- **Current value:** Borderline band creates repeat ECG tasks at day +2 and +4
  alongside clinician confirmation; low band with stroke-risk weight ≥2.0 also
  repeats at +2/+4 (suppressed if urgent symptoms present)
  (`repeat_days_borderline = [2, 4]`, `agent/core.py: _pathway_tasks`,
  `agent/clinical.py: _ensure_clinical_extras`).
- **Evidence/source:** Engineering candidate. Paroxysmal AFib detection yield vs
  repeat timing/duration is a clinical-evidence question (longer/more frequent
  monitoring detects more; LOOP/AMALFI context in research reports); no Cardia
  data on return rates or yield at +2/+4.
- **Risk if wrong:** Intervals too short/too few miss paroxysmal AFib and falsely
  close borderline patients; too demanding and patients (travel, cost, literacy)
  never return — the repeat protocol exists on paper only. Borderline already
  inflates sensitivity figures 6–7 points; its workload must be owned.
- **Decision needed:** Approve/change intervals, number of repeats, what closes a
  borderline episode (all-low repeats? clinician decision only?), and the
  non-return escalation.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 7 — Rerecord interval and second-unreadable 12-lead rule — UNAPPROVED

- **Current value:** First unreadable → `rerecord` task due 24 h
  (`now + 86400`). Second unreadable for the patient
  (`repeated_unreadable_threshold = 2`) → clinician/operator review with
  "alternative ECG route (12-lead)" task due 24 h, priority ≥4.0. Note:
  `inconclusive_rerecord_days = 3` exists in protocol config but the implemented
  rerecord due time is 24 h — config and code disagree and the owner must settle
  which is intended.
- **Evidence/source:** Rejected-cohort analysis
  (`docs/technical-vs-clinical-performance.md`): Chapman 44–47 AFIB unreadable,
  genuinely poor signal (median quality 0.224 vs 0.0011 high-band), older
  patients; six pre-specified acceptance criteria proposed (≥90% AF coverage at
  ≥30 s, ≥90% re-recorded/reviewed in window, 100% accounted, subgroup coverage
  gap <5 points, never communicated as normal) — none yet clinically approved.
- **Risk if wrong:** Rejected patients are disproportionately the intended
  population; a 24 h rerecord nobody chases, or a 12-lead route that does not
  exist at the site, converts "unreadable" into silent non-detection. Two
  failures may be too many (delay) or too few (device/operator problem
  mislabelled as patient problem).
- **Decision needed:** Approve/change rerecord window (24 h vs 3 days), failure
  count before escalation, guaranteed alternative route per site, and the
  rejected-cohort acceptance criteria.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 8 — Review SLAs, escalation tiers, acknowledgement SLA — UNAPPROVED

- **Current value:** Review SLA: urgent 4 h, high 24 h, borderline 72 h
  (`review_sla_hours`). Overdue sweep escalates tier 1 (>0–2 days overdue),
  tier 2 (>2–7 days), tier 3 (>7 days), adding tier to queue priority
  (`agent/core.py: sweep`). Acknowledgement is stored/idempotent (first ack
  stands, actor+time recorded). The human-response acceptance sequence is now
  implemented (`agent/human_response.py`): named roster with escalation order,
  alert dispatch, provider delivery receipt as the only path to `delivered`
  (`sent` = provider accepted, never delivered), roster-bound acknowledgement,
  ack-deadline monitoring, missed-ack escalation to the next NAMED person
  (roster exhaustion recorded as escalation-to-nobody), full audit trail, and
  integrity checks for each broken step. Candidate ack SLA: urgent 30 min,
  high 240 min (`ack_sla.candidate_minutes`) — **UNAPPROVED, not operational**
  until you sign below; mechanics run for silent-mode measurement only.
  Still no notification provider and no real roster at any site
  (`queued_no_provider` / `no_roster`): nothing currently reaches a real
  clinician, and test-double receipts in tests prove mechanics, not delivery.
- **Evidence/source:** Engineering candidates; no site staffing model, no
  measured ack/review times, actor strings caller-asserted (no SSO) so
  accountability is not yet attributable to a verified person.
- **Risk if wrong:** SLAs nobody staffed become normalised breach; tier
  escalation that only reorders a queue nobody opens does not reach an
  accountable clinician; urgent 4 h may be far too slow for Rule 3/5 cases, or
  unachievable and therefore ignored.
- **Decision needed:** Approve/change the candidate ack SLA (urgent 30 min,
  high 240 min) and review SLAs per band (including out-of-hours), confirm
  named roster + second-human escalation per site, breach consequences, and
  the 30-day silent-mode evidence standard (100% of high/urgent cases
  receipt-delivered and acknowledged by a named clinician within SLA or
  escalated to a second named human; zero escalation-to-nobody). The SLA is
  not an operational clinical rule until you sign. This rule cannot be
  approved in the abstract — it needs named people.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 9 — Referral pathway and gating — UNAPPROVED

- **Current value:** Referral task (`referral_12lead_echo_labs`, due 7 days,
  `referral_days = 7`) and treatment check (due 30 days) are created **only**
  after an attributable clinician `afib_confirmed` decision; decision flip to
  inconclusive/not-AFib cancels the pathway; single active referral enforced;
  referral states pending→sent→acknowledged→appointment_booked, overdue/corrupt
  referrals surface, cannot close on silence.
- **Evidence/source:** Engineering closed-loop design; destination, investigations
  bundle (12-lead/echo/labs), 7-day and 30-day intervals have no recorded
  clinical source or site agreement. LMIC cascade evidence: confirmation
  ~58–62%, anticoagulation ~22.8% — detection without a working cascade does
  not benefit patients.
- **Risk if wrong:** Referral to a destination that has not agreed, investigations
  ordered by software default rather than clinician judgement, intervals
  unachievable at site → confirmed AFib patients lost after detection, the exact
  failure the cascade data warns about.
- **Decision needed:** Approve/change gating (confirmed-only), destination(s) per
  site with written agreement, investigation bundle ownership (clinician-ordered,
  never automatic), referral/treatment-check intervals, non-attendance escalation.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 10 — CHA₂DS₂-VA use and stroke-risk queue weighting — UNAPPROVED

- **Current value:** CHA₂DS₂-VA (ESC 2024) computed from recorded factors only;
  incomplete inputs → score `None`, status `incomplete`, never zero; labelled
  provisional until AFib clinician-confirmed, with note "anticoagulation
  recommended at ≥2, consider at 1; decision is the clinician's, with
  bleeding/contraindication check" (`agent/reasoning.py: cha2ds2_va`).
  Separately, an engineering `risk_weight` (age ≥75 +1.0, ≥65 +0.5, prior stroke
  +1.0, other factors +0.4, unknown +0.2) multiplies queue priority and triggers
  the high-risk-low repeat at ≥2.0 (`agent/core.py: risk_weight`).
- **Evidence/source:** CHA₂DS₂-VA components follow ESC 2024 as implemented;
  `risk_weight` weights are engineering inventions with no clinical source.
  No bleeding-risk (e.g. HAS-BLED) assessment is implemented.
- **Risk if wrong:** A provisional score displayed before confirmation anchors
  anticoagulation thinking; unknown-factor handling (+0.2 each) can push
  data-poor patients up the queue or trigger repeats on missing data alone;
  score without bleeding/contraindication context invites unsafe treatment
  decisions if misread as a recommendation.
- **Decision needed:** Approve/change whether CHA₂DS₂-VA is shown pre-confirmation
  at all, its wording, the `risk_weight` formula and ≥2.0 repeat trigger, and
  required bleeding-risk assessment before any treatment task.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 11 — Low-band audit sampling (1-in-20) — UNAPPROVED

- **Current value:** Deterministic 1-in-20 low-band recordings sampled for
  clinician audit (`low_band_audit_every = 20`, due 14 days) for false-negative
  measurement.
- **Evidence/source:** Engineering quality-assurance candidate; sampling fraction
  and review window not derived from a power calculation for the missed-AFib
  rate the pilot must detect.
- **Risk if wrong:** Too small a sample certifies safety it cannot measure;
  audit tasks without staffing become queue noise and are ignored.
- **Decision needed:** Approve/change sampling fraction, reviewer, window, and
  the false-negative rate that triggers protocol review/kill criteria.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

## Rule 12 — Acquisition envelope (duration, fs, lead, device) — UNAPPROVED

- **Current value:** `min_duration_s = 10`; fs 200–500 Hz scored, outside =
  unreadable/no score; lead registry — lead I validated (training), MLII/V5
  external-evaluated (V5 coverage warning), all other leads known-unvalidated
  and never auto-close; unknown lead recorded, never assumed. Apple/Kardia/DICOM
  ingestion BLOCKED (no verified samples).
- **Evidence/source:** CinC 30–60 s/300 Hz training domain; Chapman 10 s coverage
  86.7% vs preferred ≥30 s; ESC ≥30 s ECG for confirmation. 10 s minimum is
  below the preferred acquisition the evidence supports.
- **Risk if wrong:** Accepting 10 s traces as standard bakes in the Chapman
  rejection rate; unvalidated device/lead combinations present unvalidated
  numbers as screening.
- **Decision needed:** Set minimum duration (≥30 s?), approved devices/leads per
  site, and operator training/competency sign-off.

```
Decision:  [ ] Approve as implemented   [ ] Change to: ____________   [ ] Reject
Clinical owner (print name, qualification, registration no.): ____________
Signature: ____________   Date: ____________   Review-by date: ____________
```

---

## Critical-path statement

- Clinical ownership is the **biggest organisational blocker**: it gates pilot
  readiness items 1 (prospective evaluation design), 4 (workflow), 6 (clinical
  incident procedures), and 7 (SLA/roster), and the regulatory submissions
  (item 5) will require a named clinical responsible person.
- Engineering can prepare evidence, options, and this pack. Engineering cannot
  approve clinical rules, recruit itself a clinician, or convert test passes
  into clinical authorisation.
- Next step is Glen's: identify and engage a qualified clinical owner
  (cardiologist or appropriately qualified physician for the pilot setting),
  walk this pack rule by rule, and record decisions. On signature, protocol
  version increments, `approved_by`/`effective` are set in code, and every
  changed value is re-tested before any pilot activity.
