# Cardia multi-site pilot readiness package

Status date: 2026-12-31. Owner of this package: Glen (product), Everest (engineering evidence).
Verdict: **NOT pilot-ready.** This package maps each readiness item to evidence that
exists today, the honest gap, the acceptance criterion that closes it, and who owns
closing it. Nothing here is clinical validation, certification, or approval to screen
patients. Protocol `0.1-draft`, `approved_by: None` (`agent/protocol.py`).
Model `cardia-v2-onnx-3583d4962b34`. Locked thresholds, unchanged all night:
quality reject 0.05, borderline 0.05, high 0.15. Any threshold change is a separate
experimental version with clinical approval, never a file edit (model-meta tamper now
refuses scoring at startup).
Overnight register: **30 PASS / 17 PARTIAL / 3 BLOCKED**
(`reports/overnight-task-register.json`). Test suite: **265 passed** verified at package creation (2026-12-31);
adversarial file alone holds 126 tests.

---

## 1. Reproducible model evaluation — PARTIAL (strong retrospective, no prospective)

Evidence that exists:
- CinC2017 (PhysioNet, single-lead 300 Hz, 8,528 records: Normal 5,050 / AFib 738 /
  Other 2,456 / Noisy 284), record-level OOF (patient identity unpublished, stated):
  `reports/confusion_cinc_oof.json` — Normal 653 unreadable/4,191 low/142 borderline/
  64 high; AFib 87/51/40/560; Other 311/1,593/252/300; Noisy 284/284 unreadable.
  Sensitivity 0.860 Wilson [0.831,0.885], specificity 0.944 [0.939,0.950],
  PPV 0.606 at dataset prevalence, coverage 84.3%, rejection 15.7%.
  Corrected denominators: other-rhythm high 14.0% gate-passed (300/2,145),
  Normal high 1.5% gate-passed (64/4,397) — `reports/report-audit-2026-12-31.md`.
- External AFDB: 23/25 records, 1,861 pure-rhythm 30 s windows, window AUC 0.979,
  AFib high 89.9%, Normal high 8.1% (small-n, stated).
- External MIT-BIH: 48 records, 2,880×30 s windows, sensitivity 0.954 [0.920,0.974],
  specificity 0.920 all non-AF / 0.993 low-ectopy sinus, coverage 96%,
  PPV 0.561 observed / 0.108 at 1% prevalence. Ectopy dose-response: sinus high
  0.4% at <1% ectopy → 55.7% at 20–40% (`reports/external-mitdb-results.json`).
- External Chapman-Shaoxing+Ningbo (PhysioNet ecg-arrhythmia 1.0.0, lead I, 500 Hz,
  10 s): 29 disjoint systematic samples, **n=8,718 unique, 0 overlap, 0 hash
  mismatches** (`reports/external-chapman-results-combined.json`, reproduced by
  `validation/combine_chapman.py`, which refuses overlap/model/threshold mismatch).
  AFIB n=331: 258 high/20 borderline/9 low/44 unreadable; coverage **86.7%**
  [0.826,0.900] — the clear weakness, quality gate rejects ~1 in 7–8 AFIB in this
  10 s domain; scored sensitivity high 258/287 [0.859,0.929], high-or-borderline
  278/287 [0.942,0.983], missed-low **9, counted not hidden**. SR-only specificity
  1103/1104 [0.995,1.000], AUC 0.9986. Flutter 75.8% of scored high (reviewable,
  false positive for an AFib label). OTHER_noSR 5.0% high.
- All 8,528 CinC records fresh-batched through the full clinical pipeline
  (`validation/fresh_batch_invariants.py`, `reports/fresh-batch-invariants.json`):
  integrity issues 0, audit chain breaks 0 in every batch.
- PPV by prevalence (t=0.15): 0.122 @1%, 0.419 @5%, 0.604 @10% — targeted,
  risk-enriched screening is load-bearing; mass screening is out of scope.
- Other-rhythm false positives investigated, not threshold-suppressed
  (`reports/other-rhythm-investigation.md`): RR irregularity overlaps AFib,
  single-lead ceiling.
- Scripts: `validation/patient_level_eval.py`, `external_chapman_eval.py`,
  `external_mitdb_eval.py`, `mass_real_data_test.py`, `test_drift.py` (7 tests).
  Docs: `docs/model-card-and-validation-report.md`, `docs/stard-ai-checklist-mapping.md`,
  `docs/intended-use-reference-units.md`.

Gaps: no prospective data; no Kenyan/site data; Chapman is 10 s (below ≥30 s
preferred) with known label errata; AFIB n still small; age/sex subgroups too small
for fairness claims (Chapman AFIB scored ≥65 190/211 high, <65 68/76, female
110/121, male 148/166; CinC/AFDB have no demographic labels — fairness unmeasurable,
not assumed); calibration/coverage breaks before discrimination cross-database.
Acceptance: locked evaluation script rerun by an independent party reproduces every
number above from hashed inputs; then prospective silent-mode study
(`docs/silent-mode-study-design.md`) with pre-specified DECIDE-AI endpoints,
cardiologist reference standard, consecutive enrolment, coverage+selective risk by
subgroup. Owner: clinical owner (unnamed — blocker) + Everest (scripts).
Kill criteria already coded (`agent/kill_criteria.py`, UNKNOWN never passes):
ITD sensitivity <85 / specificity <90, inconclusive >10%, yield <0.5%,
confirmation <70%, treatment <50%.

## 2. Verified database and tenant isolation — PARTIAL (Postgres/RLS executed; app port + Docker build remain)

Evidence: SQLite with per-test DB isolation (`conftest.py`, order-independence
proven reversed/normal); tenant-scoped queue/sweep/stats/audit export; copy-agreement
gates — relabelled recording tenant, patient tenant, patient identity/demographics,
environment, model/lead/hash identity all fail closed and flag in queue/integrity
(`agent/test_adversarial.py`, `agent/test_isolation.py` 4 tests,
`agent/test_integrity.py` 32 tests); audit hash chain tamper-evident, tenant stamp
validated at choke point; PHI Fernet encryption, undecryptable rows surface visibly
instead of crashing the queue; backup refuses sidecars/hardlink aliases
(`agent/backup.py`); deletion scrubs tombstone, purges queued jobs, cannot resurrect.
Executed 2026-12-31 (Glen's hard gate): `validation/postgres_gate.py` ran the
real schema on embedded Postgres 16.2 (pgserver), twice (idempotent), RLS
enabled+forced on all 13 tables incl. outcome_history/idempotency/
inference_provenance/referrals/notifications/jobs/deletion_log, held band
accepted. **36/36 checks PASS** (`reports/postgres-gate-results.json`):
direct-SQL cross-tenant SELECT/UPDATE/DELETE blocked on every table as
non-superuser `cardia_app`, insert tenant-spoofing and child-of-other-tenant
inserts refused, no-tenant-set fail-closed, audit/outcome_history/deletion_log
append-only, cross-tenant `erase_patient()` refused, pg_dump -> pg_restore
into a fresh database -> deletion_log replay scrubbed the erased patient
(recordings gone, other tenant intact, RLS still enforced after restore).
Static gaps fixed to get there: missing tables/columns, child-table RLS
WITH CHECK, append-only grants, SECURITY DEFINER erasure (append-only
history vs erasure), pgcrypto dependency removed. Harness bug caught live:
rollback reverted SET ROLE, so attacks briefly ran as superuser — fixed to
autocommit/session tenant, and that failure mode is documented in the gate.
PHI key rotation executed: MultiFernet `CARDIA_PHI_KEYS=new,old`,
`core.rotate_phi_keys()` re-encrypts stored PHI, old-key records survive,
new writes unreadable under old key alone, old key then droppable
(`test_phi_key_rotation_old_records_survive`).
CI: `.github/workflows/ci.yml` now has postgres-gate and docker
build+smoke jobs; gate and import steps executed locally 2026-12-31.
Gaps remaining: **Docker image itself not built — no docker/podman/buildah
binary in this environment (honest blocker)**; local equivalent executed
(production env, fail-closed keys, uvicorn CMD, /health 200, model
cardia-v2-onnx-3583d4962b34). App layer still runs on SQLite — Postgres
schema/RLS proven, app port to Postgres not done. No MFA/SSO; actor strings
caller-asserted. No production backup schedule/offsite copy yet.
Acceptance: docker build+smoke green in CI on a runner with Docker; app
ported to Postgres with SET LOCAL tenant per transaction and gate rerun
against it; scheduled backups + offsite copy. Owner: Everest, Glen (hosting).

## 3. Durable ingestion and recovery — PARTIAL

Evidence: idempotency keys with payload-hash mismatch rejection; offline envelopes
carry symptoms+lead, content-identity dedupe, true sync states
(`rejected_checksum` vs `rejected_invalid` vs `dead_letter`); job retry bound
clamped to 3, corrupt/poison jobs dead-letter with payload cleared instead of
head-of-line blocking; stale-claim recovery counts the crashed attempt;
40 concurrent real ingests + 3 sweeps: 0 errors, integrity 0, chain breaks 0;
CSV/WFDB/HL7/FHIR parsers fail clean on garbage, caps enforced while streaming
(20 MB body, 300 k samples); fs outside 200–500 Hz = unreadable, never scored.
Tests: `agent/test_jobs.py` 18, `agent/test_interop.py` 16.
Gaps: **Apple/Kardia/DICOM ingestion BLOCKED — no verified samples** (register
BLOCKED items); HL7/FHIR profile-unverified, Kenya Core FHIR conformance-unverified;
no per-device sync quota; no DLQ alerting/replay tooling (count exposed only);
at-least-once delivery, no provider idempotency key; device attestation absent —
copy agreement cannot prove the device sampled at the recorded fs or from the
named patient.
Acceptance: verified sample files from each pilot device ingested end-to-end;
crash-recovery drill (kill worker mid-ingest, mid-send) with zero lost/duplicated
clinical tasks; DLQ alert reaches a named operator. Owner: Glen (device samples/
access), Everest (drills/tooling).

## 4. Clinician-reviewed workflow — BLOCKED on named clinical owner (critical path)

Evidence: three layers (`docs/three-layers.md`) — L1 intelligence (no decisions),
L2 governance (protocol/consent/episode states, agent cannot bypass), L3
coordination (tasks/queue/jobs/audit). Danger-ordered queue, urgent symptoms and
HR >130/<40 override band, low-band safety gate, borderline repeat +2/+4 days,
referral gated on attributable clinician-confirmed AFib only, decision flip cancels
referral pathway, single active referral enforced, acknowledgement stored/idempotent,
sweep escalation tiers with audit-truth priority (forged priority cannot bury urgent
work), clinician workspace at `/clinician`, longitudinal timeline separating AI
predictions from diagnoses, incomplete CHA₂DS₂-VA = score None (never zero).
Tests: `agent/test_clinical.py` 16, `agent/test_agent.py` 17,
`agent/test_lead_alerts.py` 8, `agent/test_consistency.py` 9.
Gaps: **no clinician has reviewed this workflow; protocol v0.1-draft, approved_by
None — CRITICAL-PATH BLOCKER.** Every implemented rule (eligibility, HR
thresholds, repeat/rerecord intervals, escalation/acknowledgement SLAs, referral
gating, CHA2DS2-VA use, urgent symptoms, second-unreadable 12-lead rule) is
UNAPPROVED pending a named clinical owner: see
`docs/clinical-owner-approval-pack.md` (rule-by-rule current value, evidence,
risk if wrong, decision needed, approve/change/reject signature blocks).
Engineering implemented and tested these rules; that is not clinical
authorisation and engineering cannot self-approve. No clinician is named
because none has agreed to own it. No named-owner roster, no SLA tiers approved, no demographics/identity
correction workflow, no point-of-care two-identifier check, queue is offset-paginated
(cursor needed at scale), corrupt rows surfaced not auto-repaired, no operator
repair tooling.
Acceptance: named clinical owner signs protocol (eligibility, thresholds, repeat
intervals, escalation SLAs, referral destinations); at least one pilot-site clinician
walks the queue on real traces and signs the workflow spec
(`docs/clinical-workflow-specification.md`). Owner: clinical owner (blocker),
Glen (recruiting them).

## 5. Regulatory and privacy readiness — NOT READY

Evidence: readiness analysis only (`docs/kenya-regulatory-readiness.md`,
`docs/security-and-privacy-assessment.md`, `reports/deep-research-2026-12-31.md`):
Kenya PPB MDSW guideline 16 Apr 2026 (Category II–III expected), Digital Health
Regulations 2025 / DHA certification (HIM Reg 37: uncertified facility use banned;
portal 251 applications / 57 certified at last check), ODPC registration mandatory
for health data, DPIA required (60-day), breach notice 48 h DHA / 72 h ODPC,
audit retention ≥20 years, Kenya Core FHIR v1.0.0. Consent is two-copy
(row+audit) with burden-of-proof handling; withdrawal cancels outreach; minimum-
disclosure notifications; log redaction tested.
Gaps: **PPB classification not applied for; DHA certification not applied for;
DPIA not done; no controller/processor contracts; no counsel review.** Production
startup fails closed without API keys + PHI key, but no deployment config scanning,
no pentest, no MFA.
Acceptance: written PPB classification, DHA certification granted (or written
exemption), DPIA filed/approved, ODPC registration, signed data-processing terms
per site. Owner: Glen + Kenyan regulatory counsel (blocker — cannot be done by
engineering alone).

## 6. Documented incident and escalation procedures — PARTIAL (code paths, no operated procedure)

Evidence: escalation sweep with tiers and corrupt-state surfacing; kill-criteria
dashboard (UNKNOWN never passes); integrity verifier flags corrupt
band/score/state/tenant/patient/provenance/consent/referral/task/notification/job
rows instead of verifying clean; hazard register
(`docs/clinical-safety-and-hazard-register.md`), runbook
(`docs/deployment-and-operations-runbook.md`), known limitations
(`docs/known-limitations-and-open-risks.md`); failed-auth throttle, streaming body
cap, startup fail-closed config.
Gaps: procedures are documents + code, **never exercised with real people**: no
on-call rota, no incident commander, no breach-notification drill (48 h/72 h clocks
untested), no DLQ/integrity alerting to a human, no trusted-time/clock-drift
monitor, readiness endpoint patch documented but the lane note says api.py was not
edited by that lane (`docs/readiness-patch.md` — verify before relying on `/ready`).
Acceptance: tabletop incident drill (breach, wrong-patient result, queue outage,
model-meta tamper) with named roles and timed notifications; alerting wired to a
named operator; runbook signed by clinical owner. Owner: Glen (roles/rota),
clinical owner (clinical incidents), Everest (alerting/drill script).

## 7. Every high-priority case reaches an accountable clinician — NOT PROVEN

Evidence toward it: high/borderline/unreadable/urgent bands always create clinician
tasks (full-CinC run: 4,250 tasks / 8,528 recordings; 160-record batch reconciled
task-by-task); queue danger-ordered with corrupt rows flagged, never vanished;
acknowledgement stored with actor+time, first ack stands; sweep escalates overdue
tiers; unresolved-findings view lists undecided high band with age; integrity
verifier reports `undecided_high_band` count; referral cannot close on silence —
overdue/corrupt referrals surface.
Sequence now implemented in code (`agent/human_response.py`, tests
`agent/test_human_response.py` with a labelled test-double provider): named
roster with escalation order → alert queued to a named clinician → dispatch
(`sent` = provider accepted, **never** reported delivered) → provider delivery
receipt recorded (only path to `delivered`; receipt-before-dispatch and
conflicting receipts fail closed) → acknowledgement bound to roster names
(unnamed ack refused when a roster exists) → ack-deadline monitor → missed ack
or delivery failure escalates to the next NAMED person, roster exhaustion
recorded as escalation-to-nobody → every step in the hash-chained audit trail.
Integrity verifier flags dispatched-no-receipt, delivered-without-receipt,
unnamed ack, alert-to-inactive-recipient, escalation-to-nobody, and
deadline-missed-unacknowledged. Postgres schema carries roster + receipt
columns with a delivered-requires-receipt CHECK, RLS-forced (gate 37 checks).
Gaps: **notification provider: none; no site roster exists.** Production still
honestly reports `queued_no_provider` / `no_roster`; no SMS/WhatsApp has ever
been delivered by this system, so "reaches a clinician" is proven only as
mechanics against a test double, not as a real human reached. Candidate ack
SLA (urgent 30 min, high 240 min) is **UNAPPROVED** pending the clinical owner
(approval pack Rule 8) and not operational. Actor strings caller-asserted
(no SSO). No SLA has been measured in service.
Acceptance: contracted notification provider with delivery receipts; per-site
named clinician roster + acknowledgement SLA (e.g. high band ack ≤4 working hours,
urgent ≤30 min — clinical owner sets numbers); 30-day silent-mode log proving
100% of high/urgent cases acknowledged by a named clinician within SLA or
escalated to a second named human; zero undecided high-band older than SLA.
Owner: Glen (provider contract, site rosters), clinical owner (SLA), Everest
(receipts/escalation wiring).

---

## Go / no-go summary

| # | Item | State | Single biggest blocker |
|---|------|-------|------------------------|
| 1 | Reproducible model evaluation | PARTIAL | No prospective/site data |
| 2 | Database + tenant isolation | PARTIAL | Postgres/RLS/Docker unexecuted |
| 3 | Durable ingestion + recovery | PARTIAL | No verified device samples |
| 4 | Clinician-reviewed workflow | BLOCKED | No named clinical owner — critical path; protocol 0.1-draft approved_by None, all rules UNAPPROVED (`docs/clinical-owner-approval-pack.md`) |
| 5 | Regulatory + privacy | NOT READY | PPB/DHA/DPIA not started |
| 6 | Incident + escalation procedures | PARTIAL | Never drilled with people |
| 7 | High-priority → accountable clinician | NOT PROVEN | No notification provider/roster |

Multi-site pilot starts when all seven acceptance criteria are met and signed.
Until then: silent-mode only, no patient-facing use, no autonomous diagnosis or
treatment — clinician confirmation mandatory on every flag.

---

## Pilot entry-control release gate — implemented, current verdict NO-GO

Enforced in code (`agent/pilot_gate.py`, tests
`agent/test_pilot_gate.py`), not a document promise:

- Pilot/production clinical activation (`CARDIA_PILOT_MODE` set, or
  `CARDIA_ENV=pilot|production|prod`) refuses API startup and refuses
  every clinical ingest unless the gate is GO. Re-checked per ingest,
  so an approval expiring mid-run stops clinical intake.
  Research/development/silent-mode are not pilot activation.
- GO requires signed evidence for **all seven** areas above, in
  order, each record carrying: named approver + qualification,
  evidence reference + evidence SHA-256, approval date, software +
  model + protocol version (must equal the running versions),
  expiry/review date, and outstanding conditions (**must be empty**).
- Each record is Ed25519-signed by its approver and hash-chained to
  the previous area. Editing, deleting, reordering, backdating or
  re-dating any record breaks chain/signature → NO-GO.
- Signatures verify only against approver public keys **pinned in a
  separate trust file** deployed out-of-band. Self-signed or
  unpinned approvals are NO-GO: an agent or administrator cannot
  self-approve by generating a keypair, and no environment variable
  or config flag grants GO (`CARDIA_PILOT_GO`/`_BYPASS`/`_FORCE`/
  `_OVERRIDE` are never read; env vars only locate the gate/trust
  files and request pilot mode).
- Unsigned, incomplete, expired, future-dated, version-mismatched
  or conditions-open → **NO-GO**, with named reasons; `/ready`
  reports the verdict.
- Adversarial tests cover forged approver, backdating, expiry
  extension, evidence-ref edit, wrong model/software/protocol
  version, deleted/duplicated/reordered area, self-signed unpinned
  key, non-human approver (`admin`/`Everest`), open conditions and
  config-bypass attempts — all NO-GO. A complete genuine gate
  (test-only fixtures, clearly labelled) is GO for that exact
  software/model/protocol version until expiry.
- Honest limits: whoever controls deployment can replace the trust
  file or the code — pinning the trust anchor in a signed release
  artefact is a deployment-governance requirement, not provable
  in-process. A genuine approver signing a false statement is made
  attributable by the signature, not impossible.

**Current real state: NO-GO.** No gate file, no trust file, no
pinned approvers, clinical owner unnamed (`clinical_owner: null`),
protocol 0.1-draft unapproved. The gate will stay NO-GO until seven
real named approvers sign real evidence for the exact versions to
be piloted.
