# Overnight engineering report — 2026-12-31
Spec: CARDIA Master Product Specification (Glen, 2026-12-31 00:01 Dubai).
Baseline: 22/22 tests before changes. Interim final at first handover:
48 tests (agent 22, clinical 7, interop 13, drift 6); suite grew in
later batches below (162 collected at report audit, 1 parallel-lane
flake passing in isolation).

## Task register summary
30 PASS, 17 PARTIAL, 3 BLOCKED. Full register: overnight-task-register.json.
Lane evidence: model-validation-lane.md, interop-lane.md, platform-resona-lane.md.

## Key measured results
- AFDB external patient/record-level: window AUC 0.979, unit AUC 1.000 (44 units, CI degenerate, flagged)
- fs subgroup AUC 250Hz 0.985 / 300Hz 0.994 / 500Hz 0.987 (in-sample, labelled); quality gate fs-sensitive
- Duration: 10s AUC 0.950, 30s 0.992, 60s 0.993
- Noise: gate fails safe, unreadable 62-87% at 0dB, scored AUC >=0.97 (survivorship noted)
- Decision curve: net benefit negative at 1% prevalence pt=0.15 — targeted screening load-bearing
- Resona threshold fix: anomaly flagged 0.108->0.317 at baseline-10, balanced 0.513->0.592
- Load test: 0 errors, ingest mean 621ms p95 996ms (shared CPU, directional)

## Safety invariants proven by tests
Urgent symptom + low score still escalates; cross-tenant denied; declined
consent blocks; unreadable never scored; waveform access logged + tenant-checked.

## BLOCKED (honest)
32 Apple Watch, 33 KardiaMobile, 36 DICOM — no verified real export samples;
parsers against guessed formats would be fabrication. Need one real sample each.

## PARTIAL highlights
Tenant isolation (app-level, no DB row-level security yet); Postgres path
documented not migrated; Docker/CI
written not executed (no Docker binary / no GitHub push yet); notifications
no provider; prospective pilot protocol needs clinical owner + approvals.

## Regulatory
No clinical deployment claim. PPB MDSW classification + DHA certification
applicability + DPIA required before facility pilot. See docs/kenya-regulatory-readiness.md.

## Next five priorities
1. GitHub push (Glen approval code) -> CI runs, Pages public link
2. Postgres + row-level tenant security
3. Durable async ingest queue
4. Real Apple/Kardia/DICOM samples -> parsers
5. Clinical owner + prospective pilot protocol approval

## External review incorporated 2026-12-31
Clinician-supervised platform framing accepted. Added: protocol engine
(draft, needs named clinical owner), rhythm-characteristic descriptive
flags layer, task acknowledgement. Kenya Core FHIR profiles prioritised
over vendor parsers. Success metric = whole pathway, not detection.

## Clinical Integrity and Model Provenance batches 2026-12-31
- Provenance registry per inference: model hashes, locked thresholds
  (0.05/0.05/0.15), input hash; tenant-checked; pre-registry recordings
  reported as no-provenance, never reconstructed. Commit fb59e83.
- Unresolved-findings view (age, overdue) + clinician disagreement
  matrix with denominators. Commit 953f060.
- Referral lifecycle: creation gated on clinician-confirmed AFib,
  destination explicit, guarded transitions, overdue view. e31cb63.
- Facility metrics (coverage by site, denominators) + offline sync
  states. Commit 486f352.
- API wiring with RBAC/tenant scope, live-verified. Commit 0a61c82.
Tests: 55 passed. Thresholds untouched. No diagnosis/treatment autonomy.
Register statuses unchanged: remaining PARTIAL/BLOCKED need external
inputs (samples, Postgres/Docker execution, clinical owner, approvals).

## Batches 7-12
Audit tenant stamping (b76a19a), notification outbox (ebebc7f),
acquisition taxonomy (b8a95ac), real-data regression (3d80a40),
integrity verifier (21e9178), integrity doc. Tests: 59 passed.
Morning handover due 07:00 Asia/Dubai 2026-12-31. NOTE: hourly cron
was removed by Glen 01:12 Dubai — run-now agents, not schedule.

## Integrity batches continued (tests 59 -> 70)
- Model/protocol/preprocessing/threshold/environment stamp on every
  recording; research vs clinical separation (939a41d); real bug found:
  research low-band audit/repeat tasks now gated (a9a65db).
- Active v1 standalone vs backend v2 metrics separated in UI/docs (1659751).
- Urgent override, incomplete CHA, duplicate, failed-notification tests (d91f972).
- Clinical integrity report with evidence (7c7da5b).
- Verifier environment/version checks + SBOM (c94b5e3).
- Stats clinical-only tenant-scoped (de02102); backup/restore drill (34d7177).
- Referral wording as clinician considerations (444f137).
Register counts unchanged 30/17/3 honest; PARTIALs need external inputs.

## Continuation batches (78 tests)
- Stats/programme/facility fully tenant + clinical-environment scoped;
  research records cannot inflate programme numbers.
- Duplicate candidates via keyed phone hash (HMAC when key configured);
  cleared on patient deletion. Plain SHA-256 fallback is enumerable -
  set CARDIA_PHONE_HASH_KEY in production.
- Referential integrity enforced by triggers (SQLite cannot ALTER-add
  FKs); deletion cascade leaves no orphans. Postgres schema carries
  real FKs/RLS, still not executed (no Postgres server).
- Notification provider abstraction: dispatch only through a registered
  real provider, retry-bounded, honest queued_no_provider otherwise.
  No provider configured in this environment; nothing fake-sent.
- Waveform viewer: peak-preserving min-max render, 1s grid, sha256,
  uncalibrated-units honesty.
- Resona repo sync verified; Python/browser ratio thresholds 1.3/1.75
  consistency-tested.
- Audit export tenant isolation via write-time tenant stamp.
Honest limits unchanged: app-level tenant isolation, Docker/CI and
Postgres not executed, Apple/Kardia/DICOM BLOCKED, prospective
validation + clinical owner + PPB/DHA/DPIA required. Not clinical
validation. Locked thresholds untouched, clinician-supervised only.

## Continuation batches (104 tests)
- Audit hash chain: tamper-evident prev/entry hashes, verifier recomputes
  and reports legacy unchained rows honestly (never backfilled).
- Sweep escalates once per tier with priority bump; repeated sweeps no
  longer spam audit/inflate priority. Cancelled tasks cannot complete;
  bad clinician label is InputError, not assert.
- Patient/recording input validation: name/age/sex/risk types, NaN fs,
  non-numeric samples rejected as InputError.
Concurrent lanes active in same tree; counts verified solo at 104 passed.
Register unchanged 30 PASS / 17 PARTIAL / 3 BLOCKED: PARTIALs need
external inputs (Postgres/Docker execution, samples, clinical owner,
PPB/DHA/DPIA, prospective validation). Locked thresholds untouched.

## Test isolation batch 2026-12-31
Per-test DB isolation (conftest tmp_path + dynamic CARDIA_DB + core.DB patch),
stats test seeds own real CinC records, leak regression test added.
Full suite 107 passed; two concurrent suite runs 39/39 each, no shared-DB races.
Register counts unchanged honestly: 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Continuation batch (111 tests)
- API input bounds: extra=forbid on all models, field length caps,
  fs 1-10000, samples cap 300k (10min@500Hz), due_days 1-90, note cap.
- X-Request-ID tracing header + security headers regression test.
- Full suite 111 passed solo. Register 30/17/3 unchanged honestly.

## Continuation batches (127 tests)
- API endpoints wired: task acknowledge, referral transition, admin
  audit-export, overdue referrals, duplicates, sync-status, admin
  notification dispatch; role/tenant tested with real AFib trace.
- Fresh real-data batch (records offset 200-250/class, n=200) through
  full clinical pipeline: Normal 44 low/6 unreadable/0 high; AFib
  42 high/1 borderline/1 low/6 unreadable; Other 7 high/5 borderline/
  33 low/5 unreadable; Noisy 50/50 unreadable, none scored.
  Integrity issues 0, audit chain breaks 0.
  Script validation/fresh_batch_invariants.py, locked thresholds.
Register 30 PASS / 17 PARTIAL / 3 BLOCKED unchanged honestly.

## Concurrency batch 2026-12-31 (bit-by-bit continuation)
Real races found by probing, fixed, regression-tested:
- Audit hash-chain fork: 3 breaks/40 concurrent writes -> BEGIN IMMEDIATE
  serializes chain append; 0 breaks.
- Concurrent same-key ingest 500s (locked/UNIQUE) -> replay winner,
  bounded locked-retry, busy_timeout before DDL.
- Concurrent clinician decisions duplicated history+referral tasks ->
  BEGIN IMMEDIATE check-then-act, rollback on guard raises (lock-leak
  caught by consent-release test, fixed incl. release-hold/reopen).
- Pagination/ingest bounds/sweep idempotence/held-decision locked as tests.
Suite 139+ passed. Locked thresholds untouched.

## Continuation batch 2026-12-31 (141 tests)
- Fixed clinician_decision UnboundLocalError on bad label (rollback before
  connection); research urgent-symptom rejection now asserted in test.
- Full suite 141 passed solo.
- Fresh real-data batch offset 250-300/class (n=184; noisy exhausted at 34):
  Normal 46 low/4 unreadable/0 high; AFib 43 high/7 unreadable/0 missed;
  Other 6 high/11 borderline/26 low/7 unreadable; Noisy 34/34 unreadable.
  Integrity issues 0, audit chain breaks 0. Locked thresholds.
Register 30 PASS / 17 PARTIAL / 3 BLOCKED unchanged honestly.

## Adversarial API batch 2026-12-31 (147 tests)
- Chunked/no-content-length body bypassed 20MB cap (21MB parsed -> 422);
  guard now caps actual bytes -> 413. Regression test added.
- X-Request-ID echoed unsanitized (CRLF injection surface); strict
  [A-Za-z0-9-]{1,64} else regenerated.
- Consistency sweep: no HR150 / CHA2DS2-VASc / stale repeat text in
  code/docs/UI; locked thresholds 0.05/0.05/0.15 single source.
Register 30 PASS / 17 PARTIAL / 3 BLOCKED unchanged honestly;
PARTIALs need external inputs (clinical owner, Postgres/Docker
execution, samples, PPB/DHA/DPIA, prospective validation).

## Continuation batch 2026-12-31 (adversarial + fresh real data)
- Adversarial probe (real AFib trace): patient deletion left referral
  orphaned; acknowledge succeeded on done tasks; deleting unknown
  patient lied success. Fixed: deletion cascades referrals +
  notifications, unknown patient raises, ack only open tasks with
  named actor. Integrity verifier now orphan-checks referrals/
  notifications. Regression tests added.
- Fresh real-data batch offset 300-350/class (n=150; noisy exhausted):
  Normal 44 low/6 unreadable/0 high; AFib 43 high/1 borderline/
  6 unreadable/0 missed low; Other 3 high/12 borderline/31 low/
  4 unreadable. Integrity issues 0, audit chain breaks 0.
- engine2 entropy divide-by-zero warning guarded with identical
  output value (feature semantics unchanged; locked thresholds).
- Consistency scan: no HR>150, no stale repeat schedule, no
  CHA2DS2-VASc-as-current outside historical/test contexts.
Register 30 PASS / 17 PARTIAL / 3 BLOCKED unchanged honestly.

## Adversarial UI batch 2026-12-31
Clinician workspace interpolated patient_name/detail/kind/band/recording_id
into innerHTML unescaped: stored-XSS surface (ingest-controlled name ->
clinician browser holding API key). All queue fields now esc()-escaped;
consistency test scans for unescaped interpolations.

## Adversarial CSV batch 2026-12-31
parse_csv silently dropped extra leads (width>2 took first columns) and
silently skipped non-numeric rows mid-trace (timeline corruption). Now:
width>2 rejected with single-lead export instruction; only one leading
header line may be non-numeric. Regression tests added.

## Fresh real-data batch offset 350-400
AFib 47 high/3 unreadable/0 missed; Other 35 low/7 borderline/5 high/
3 unreadable; Normal in fresh-batch-invariants.json. Integrity 0,
audit chain breaks 0. Locked thresholds.

## Continuation batch 2026-12-31 (fresh 350/400, adversarial)
- Fresh offset 350-400 (n=150): Normal 42 low/2 borderline/1 high/
  5 unreadable; AFib 47 high/3 unreadable/0 missed; Other 35 low/
  7 borderline/5 high/3 unreadable. Integrity 0, chain breaks 0.
- Fresh offset 400-450 (n=150): Normal 44 low/4 borderline/0 high/
  2 unreadable; AFib 44 high/3 borderline/3 unreadable/0 missed low;
  Other 36 low/5 borderline/6 high/3 unreadable. Integrity 0.
- Fresh-batch script: stale WAL + shared /tmp DB across lanes caused
  unknown-patient failures; unique per-run DB + WAL cleanup.
- Adversarial: readonly role could read patient-level programme views
  (unresolved/duplicates/referrals-overdue/alert-aggregation/integrity);
  now clinician/admin, aggregates remain readonly.
- Adversarial: research recordings leaked into unresolved findings;
  environment filter added (also disagreement). Regression tests.
Locked thresholds untouched, clinician-supervised only.
- Fresh offset 450-500 (n=150): Normal 39 low/3 borderline/1 high/
  7 unreadable; AFib 45 high/1 borderline/4 unreadable/0 missed low;
  Other 36 low/4 borderline/4 high/6 unreadable. Integrity 0.
- Timeline now labels research-environment events distinctly.
- Full suite 166 passed solo. Locked thresholds untouched.

## Test isolation + adversarial corners (2026-12-31)
- conftest: per-test DB + snapshot/restore CARDIA_* env, api KEYS/_hits,
  notify providers, core DB/PHI key; session DB unique per process
  (was shared .pytest-session.db parallel lanes could race).
- Removed import-time CARDIA_DB assignments from pytest modules.
- Leak-pair isolation tests (pollute -> restored). Reversed-order
  full suite: 167 passed.
- Adversarial fixes: tenant_id validated (control/huge/int rejected);
  API samples bool/string no longer coerced by pydantic; audit choke
  point strips control chars (log injection), complete_task actor/note
  validated. Locked thresholds untouched, real data only.

## Batch 2026-12-31 fresh offset 550 + notification consent
Fresh real CinC offset 550-600/class (n=150, noisy exhausted):
Normal 45 low/5 unreadable/0 high; AFib 44 high/1 borderline/5 unreadable/0 missed low;
Other 32 low/4 borderline/5 high/9 unreadable. Integrity 0, audit breaks 0.
Bug fixed: queue_notification accepted unknown/withdrawn consent; now requires
granted, dispatch rechecks consent and cancels. Regression test added.

## Fresh offset 550 + deletion aftermath
Fresh CinC offset 550/class n=150 (noisy exhausted): Normal 45 low/5 unreadable/0 high; AFib 44 high/1 borderline/5 unreadable/0 missed low; Other 32 low/4 borderline/5 high/9 unreadable. Integrity 0, audit breaks 0.
Adversarial: ack roles held (ingest/readonly 403, clinician 200, unknown 404); deletion aftermath clean except double-delete re-ran + audit spam — fixed, already-deleted raises. Suite 174 (parallel lanes included).

## Batch 2026-12-31 audit-tenant + jobs idempotency + fresh 600
Fresh CinC offset 600/class n=150 (noisy exhausted): Normal 37 low/2 borderline/
1 high/10 unreadable; AFib 41 high/1 borderline/0 low/8 unreadable; Other
32 low/5 borderline/5 high/8 unreadable. Integrity 0, audit breaks 0.
Bugs fixed: (1) consent/acknowledge API endpoints returned 500 on ordinary
invalid actions (InputError uncaught) — now 422; ack claim atomic
(20 concurrent acknowledgers: 1 winner, 19 replays, 1 audit row);
consent transitions serialised. (2) Audit tenant stamping resolved only
recordings/patients and recording tenant was patched after ingest, so
task/referral/notification + recording_ingested/task_created audit rows
stamped 'default' and leaked into the default tenant export — tenant now
stamped at recording insert and resolved via all entity tables.
(3) Jobs: same (tenant,idempotency key) with a different patient's trace
silently reported duplicate and dropped the recording — payload hash now
stored and mismatch rejected, including after completion; dead-letter
jobs clear waveform payload; offline envelope structure validated;
enqueue tenant/key validated. Locked thresholds untouched, real data only.

## Fresh offsets 600/650 + boundary adversarial (2026-12-31)
Offset 600 (n=150): N 37 low/10 unreadable/2 borderline/1 high; A 41 high/8 unreadable/1 borderline/0 missed low; O 32 low/5 high/5 borderline/8 unreadable. Integrity 0, audit breaks 0.
Offset 650 (n=150): N 41 low/7 unreadable/2 high; A 42 high/8 unreadable/0 missed; O 33 low/5 borderline/4 high/8 unreadable. Integrity 0, audit breaks 0. Noisy exhausted.
Boundaries held: fs 199/501 unreadable unscored, 200/500 scored; age 17 blocked, 18 scored; double release-hold and double reopen rejected; delete aftermath referral/waveform/provenance/decision all unknown, timeline empty, queue clean. Locked as regression test. Suite 177 passed.
Offset 700 (n=138, AFib exhausted at 38): N 44 low/1 high/3 unreadable/2 borderline; A 32 high/6 unreadable/0 missed; O 35 low/3 unreadable/4 high/8 borderline. Integrity 0, audit breaks 0.

## Batch 2026-12-31 duplicates/audit-export/WFDB bounds
duplicate_candidates was O(n^2) pairwise with per-pair phone-hash recompute
and unbounded output (800 patients: 1,750 candidates); now grouped by
phone-hash / name+age, deleted patients excluded, capped highest-first.
audit_export limit clamped in core (LIMIT -1 was SQLite-unlimited).
WFDB ingest: bool channel/sampfrom rejected, sampfrom strict int,
max_seconds bounded (0,600] (was unbounded: 9.2M-sample read).
Concurrency verified: 20 concurrent acknowledgers 1 winner/19 replays/
1 audit row; consent grant/withdraw race ends safe, notification never
resurrected after withdrawal. Locked thresholds untouched.

## Batch 2026-12-31 notification terminal states + acquisition robustness
Late notification_failed on a consent-cancelled notification resurrected it
to failed_retry_pending; cancelled_consent is now terminal. Dispatch
rechecks consent after atomic claim, immediately before send; stale-claim
recovery tenant-scoped; provider message id cleaned/capped.
classify_acquisition no longer crashes on non-numeric samples and rejects
bool/NaN fs. Locked thresholds untouched, real data only.

## Batch 2026-12-31 provenance + bounded views + fresh 750
- Fresh CinC offset 750 (n=100; AFib/Noisy exhausted): Normal 35 low/
  1 borderline/3 high/11 unreadable; Other 38 low/4 borderline/5 high/
  3 unreadable. Integrity 0, audit breaks 0. Locked thresholds.
- Adversarial/consistency: provenance thresholds_locked now derived from
  recorded inference columns, not current protocol (history cannot be
  redressed); unresolved/timeline/alert-aggregation responses capped
  with totals + truncated flags (count/overdue are totals, not page);
  corrupt recording detail JSON no longer 500s timeline.
- Research wide check: ESC2024 opportunistic >=65, systematic >=75 or
  >=65+stroke-risk, >=30s ECG physician confirmation; USPSTF Grade I.
  Consistent with intended-use doc (targeted >=65, >=30s preferred,
  physician reference). Sources: PMC12258508, PMC13721880.
Suite 182 passed solo at batch end. Register 30/17/3 honest.
- Fresh offset 800 (n=100): Normal 39 low/2 borderline/1 high/8 unreadable;
  Other 31 low/3 borderline/7 high/9 unreadable. Integrity 0, breaks 0.
- Ack endpoint tenant check now uses task tenant (authoritative, same as
  complete) with patient tenant only as legacy fallback.

## Batch 2026-12-31 integrity tenant scoping + backup symlink guard
Integrity verifier waveform-hash and orphan checks were chain/DB-wide:
one tenant's tampered waveform appeared in another tenant's report.
Waveform check now tenant-joined, orphan checks tenant-scoped where the
child carries tenant_id and labelled global otherwise, audit counts
labelled global-chain, undecided-high counts clinical environment only.
Backup destination guard uses realpath (symlink to live DB refused);
verify_restore reports missing file/tables honestly instead of crashing.
Locked thresholds untouched, real data only.

## Batch 2026-12-31 reasoning single-source + defensive unknowns
Red-flag HR thresholds, protocol version and borderline repeat days in
reasoning output now rendered from DEFAULT_PROTOCOL (was hardcoded copies
that could drift). CHA2DS2-VA: invalid age / non-boolean risk factors are
missing inputs, never counted; differential tolerates None/NaN features.
Locked thresholds untouched, real data only.

## Batch 2026-12-31 pipeline/kill-criteria/rhythm-flags robustness
parse_csv invalid UTF-8 / non-text now InputError, not crash; referral
letter strips embedded newlines from patient name/outcome label (forged
letter lines). Kill-criteria: bool/>1/NaN/negative metrics FAIL, never
PASS. Rhythm flags tolerate None/NaN features. Locked thresholds untouched.

## Batch 2026-12-31 concurrency stress (distinct ingest + sweep)
40 concurrent real CinC ingests (20 AFib + 20 Normal, distinct patients,
clinicA) with 3 concurrent sweeps: 5.4s, 15 high/19 low/6 unreadable,
0 errors, integrity issues 0, audit chain breaks 0, queue 60 tasks.
Regression test added at 12-trace scale. Locked thresholds untouched.

## Batch 2026-12-31 fresh offsets 950/1000 + consent provenance validation
Fresh offsets 950 and 1000 (N/O only; AFib 738 and Noisy 284 exhausted):
950 Normal 47 low/3 unreadable/0 high, Other 33 low/9 borderline/4 high/
4 unreadable; 1000 Normal 40 low/1 borderline/1 high/8 unreadable, Other
32 low/9 borderline/2 high/7 unreadable. Integrity issues 0, audit chain
breaks 0 both. Adversarial probe found consent version accepted newline/
5000-char and empty actor; now clean_text version (64) + named actor
required. Locked thresholds untouched, real data only.

## Batch 2026-12-31 fresh offsets 1050/1100 + job payload bounds
Fresh offsets 1050/1100 (N/O only): 1050 Normal 41 low/2 borderline/
1 high/6 unreadable, Other 25 low/13 borderline/2 high/10 unreadable;
1100 Normal 36 low/1 borderline/1 high/12 unreadable, Other 35 low/
5 borderline/1 high/9 unreadable. Integrity 0, chain breaks 0.
Adversarial probe: jobs.enqueue_ingest accepted 2M samples, bool/str
fs, int patient_id, string samples (unbounded storage, worker crash
later); offline device_id and notification template vars accepted
newlines (forged message lines). All now validated at enqueue/render
with same caps as API ingest. Locked thresholds untouched.

## Batch 2026-12-31 fresh offsets 1150/1200 + interop/backup validation
Fresh 1150 Normal 41 low/1 borderline/0 high/8 unreadable, Other
29 low/6 borderline/5 high/10 unreadable; 1200 Normal 37 low/
6 borderline/1 high/6 unreadable, Other 34 low/4 borderline/9 high/
3 unreadable. Integrity 0, chain breaks 0. Probe fixes: BP cuff
string values crashed TypeError, device newline stored, render vars
int/100k accepted, backup/verify on directory crashed sqlite errors,
FHIR/HL7 non-dict screening crashed. All clean InteropError/InputError.
Locked thresholds untouched.

## Research check 2026-12-31 guidance unchanged
Web check: USPSTF Grade I insufficient stands, ESC 2024 targeted
>=65 opportunistic / >=75 systematic stands, SAFER single-lead RCT
follow-up finishes 2027 (no outcome verdict yet). Cardia targeted
clinician-supervised framing remains aligned; no protocol change.

## Batch 2026-12-31 ~02:23 Dubai
Fresh offsets 1250/1300 clean (N/O only, AFib exhausted at 738):
1250 N 43 low/1 bord/6 unrd, O 32/6/1 high/11; 1300 N 43/3/4,
O 31/11/3 high/5. Integrity 0, audit breaks 0.
Adversarial corners held: path traversal ids 404, DELETE/PUT 403,
sweep/dispatch role-gated, consent bogus 422, huge note 422,
unicode label 422, queue param abuse clamped/422, programme
endpoints 403 for ingest. Consent-by-ingest (point of care) actor+
version attributed in audit, regression test added. Suite 195.
Offline envelope now carries symptoms+lead_config through jobs to
ingest (urgent syncope captured offline escalates after sync, tested
real normal trace); symptoms validated at enqueue fail-fast instead
of dead-letter. Duplicate/huge/mismatched envelopes held. Suite 196.
Fresh offset 1350 clean: N 43 low/2 bord/5 unrd, O 32/4/4 high/10.
Research check: guidance unchanged, AMALFI/SAFER pending.

## Batch 2026-12-31 fresh 1400/1450 + interop type leaks + AMALFI correction
Fresh offsets 1400/1450 (N/O only): 1400 Normal 37 low/1 bord/2 high/
10 unrd, Other 31/5/4 high/10; 1450 Normal 45/1/0/4, Other 39/4/
3 high/4. Integrity 0, audit breaks 0 both.
Adversarial probe held: newline in name/phone/sex/source/device/site/
worker/idempotency, symptoms/risk non-bool, timeline/unresolved/audit
limit abuse clamped. Found+fixed interop TypeError leaks: BP cuff
non-dict and unknown fields (incl. injected diagnosis field), HL7 ACK
non-str, IVR flow/locale non-str, message template unknown variables.
All clean InteropError, regression test added.
Research correction: AMALFI is published (JAMA 2025;334:1349-1357),
not pending: 14-day patch, AF record 6.8% vs 5.4% at 2.5y (RR 1.26),
55% patch AF burden <10%, stroke 2.7% vs 2.5% (not powered for stroke).
SAFER single-lead still ongoing. Detection != outcome benefit stands;
targeted clinician-supervised framing unchanged. Locked thresholds
untouched, real data only.

## Batch fresh 1500 + job payload identity
Fresh offset 1500: Normal 42 low/1 bord/1 high/6 unrd, Other 32/8/
6 high/4. Integrity 0, audit breaks 0. Adversarial: enqueue payload
hash excluded lead_config, so same idempotency key with a different
lead was silently suppressed as duplicate (lead context lost). Hash
now includes lead_config; regression test added. Suite 198.
Fresh offset 1550: Normal 39 low/2 bord/2 high/7 unrd, Other 36/0/
9 high/5. Integrity 0, audit breaks 0. Core ingest idempotency hash
verified to include fs+environment+lead.

## Batch fresh 1600/1650 + type-leak fixes; suite 199
Fresh offset 1600: Normal 38 low/2 bord/2 high/8 unrd, Other 26/5/
17 high/2 (other-rhythm FP cluster, dominant error, threshold NOT
raised). 1650: Normal 36/2/1/11, Other 33/2/6 high/9. Integrity 0,
audit breaks 0 both.
Adversarial probe found type leaks: kill_criteria.evaluate(non-dict)
crashed AttributeError (now all-UNKNOWN, never pass), backup to
nonexistent dir / verify_restore on non-sqlite crashed sqlite errors
(now InputError / restorable=False), notify dispatch limit str
ValueError + register_provider non-str channel (now InputError),
offline_envelope device_id=None accepted (now required non-empty).
Regression test added. Suite 199.
Research check: SAFER recruitment/screening complete, follow-up
finishes 2027, no stroke verdict yet (Thromb Haemost 2026 programme
paper). Kenya DHA certification mandatory under HIM Reg 37, SHA
portal migration deadlines late 2026 (secondary vendor sources,
confirm with DHA); targeted clinician-supervised framing and
certification-before-pilot stance unchanged. Locked thresholds
untouched, real data only.

## Batch fresh 1700/1750 + clinical type leaks; suite 200
Fresh 1700: Normal 39 low/2 bord/0 high/9 unrd, Other 34/5/6 high/5.
1750: Normal 45/0/1/4, Other 28/5/12 high/5. Integrity 0, breaks 0.
Clinical probe leaks fixed: bleeding_checklist/eligibility/
validate_symptoms non-dict AttributeError, anticoagulation assert
(now InputError + named clinician required), retention_sweep str/
negative/str-legal-hold, limit str/float in duplicate/audit/timeline/
provenance/unresolved (shared _int_limit). Unknown stays unknown.
Regression test added. Suite 200. Locked thresholds untouched.

## Batch fresh 1800/1850 + core/reasoning type leaks; suite 201
Fresh 1800: Normal 38 low/2 bord/1 high/9 unrd, Other 29/4/8 high/9.
1850: Normal 45/1/1/3, Other 33/8/2 high/7. Integrity 0, breaks 0.
Probe leaks fixed: differential/reason/risk_weight non-dict crashes
(risk_weight unknown age now raises weight 2.2, never crashes),
queue limit float/offset str, sweep now str (silently no-op before),
alert per_patient_limit str. Regression test added. Suite 201.
Locked thresholds untouched, real data only.

## Batch fresh 1900/1950 + interop probe; suite 202
Fresh 1900: Normal 43 low/2 bord/1 high/4 unrd, Other 28/6/8 high/8.
1950: Normal 41/0/2/7, Other 28/6/8 high/8. Integrity 0, breaks 0.
Interop probe held (WFDB/HL7 ACK/BP/IVR/template clean InteropError);
FHIR patient_ref int was coerced via str() - now must be string.
Suite 202. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2000/2050 + pipeline/protocol/integrity/drift type leaks; suite 203
Fresh 2000: Normal 42 low/1 bord/2 high/5 unrd, Other 33/6/4 high/7.
2050: Normal 46/2/1/1, Other 31/9/3 high/7. Integrity 0, breaks 0.
(AFib/Noisy classes exhausted at these offsets; N/O only.)
Probe leaks fixed: referral_letter non-dict patient/detail/reasoning/
stroke_risk AttributeError + components/missing_inputs non-list join
crash + age newline forging (now cleaned); rhythm_flags non-dict;
integrity.verify non-string tenant silently empty (now InputError);
drift PSI/score/feature non-numeric, bins type/range, thresholds type
(now clear ValueError; score_drift counts finite values only).
Regression test added. Suite 203.
Research check: SAFER follow-up finishes 2027, results expected 2028,
no stroke verdict; Kenya DHA official portal shows 251 applications /
57 certified systems, certification mandatory before facility use
(HIM Reg 37), ODPC+DPIA+encryption at rest/in transit gate submission.
Targeted clinician-supervised, certification-before-pilot unchanged.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2100/2150 + tenant-type silent-empty fix; suite 204
Fresh 2100: Normal 45 low/0 bord/0 high/5 unrd, Other 34/5/9 high/2.
2150: Normal 42/1/0/7, Other 38/6/2 high/4. Integrity 0, breaks 0.
Adversarial: non-string tenant_id silently returned empty clinic
across stats/queue/sweep/alerts/unresolved/disagreement/facility/
referral-overdue/provenance/dispatch/sync/integrity (typo tenant =
false empty). All now validate via core.validate_tenant_id (optional
variant where None=all); now= non-numeric/NaN validated too.
Regression test added. Suite 204. Locked thresholds untouched.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2200/2250 + HL7 type leak; suite 205
Fresh 2200: Normal 42 low/2 bord/1 high/5 unrd, Other 33/4/7 high/6.
2250: Normal 38/0/1/11, Other 36/3/5 high/6. Integrity 0, breaks 0.
Reasoning/interop probe mostly held (CHA unknown stays incomplete,
strict bool risk factors, BP/template/IVR/WFDB clean InteropError).
Leak fixed: hl7_oru now= non-datetime AttributeError, patient_ref
non-string coerced. Regression test added. Suite 205.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch 2026-12-31 (suite 206)
Fresh real-data offsets 2300/2350 (n=100 each, N/O only as A/~ exhausted):
2300 N 40 low/7 unreadable/1 high/2 borderline, O 33/8/4/5;
2350 N 37 low/13 unreadable/0 high, O 34 low/9 borderline/5 high/2 unreadable.
Integrity 0, audit breaks 0. Adversarial: bleeding checklist non-bool
values, referral_v2 non-dict/non-text, anticoagulation note type,
retention inf — all now InputError; unknown bleeding stays unknown.
Locked thresholds untouched.

## Batch fresh 2400/2450 + jobs lead fail-fast; suite 207
Fresh 2400: Normal 42 low/1 bord/0 high/7 unrd, Other 31/7/5 high/7.
2450: Normal 41/2/0/7, Other 4 low/2 high (Other class exhausted
2456; Normal continues). Integrity 0, breaks 0.
Adversarial probe jobs/backup/kill-criteria/notify mostly held
(kill invalid metrics FAIL never PASS by design). Leak fixed:
enqueue_ingest/offline_envelope accepted non-string/bogus lead_config
(dead-letter later); now fail-fast InputError, canonical lead stored
so MLII/mlii alias same payload identity. Symptoms validated in
envelope too. Regression test added. Suite 207.
Research check: Kenya DHA certification mandatory before facility
use (HIM Reg 37), official portal 251 applications/57 certified,
ODPC+DPIA+encryption at rest/in transit gate submission, readiness
35/30/20/15 functionality/security/reporting/interop. Certification-
before-pilot unchanged. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2500/2550 + classify_acquisition fail-safe; suite 208
Fresh 2500: Normal 39 low/2 bord/1 high/8 unrd. 2550: Normal
42/2/0/6. Integrity 0, breaks 0. Other/AFib/Noisy exhausted at
these offsets; Normal continues (5050 total).
Adversarial probe classify/queue-notification/notification-failed/
DeliveryTracker/limits/backup mostly held. Leak fixed:
classify_acquisition unknown/non-string band (incl typo'd
"unreadable", "HIGH", 123, list/dict) fell through to
valid/score_allowed=True; now ambiguous/score_allowed=False.
Held band explicitly governance-hold not scored. Bool samples
coerced to 1.0/0.0 valid; now unsupported_format, mirroring
validate_recording. Regression test added.
Research check: ESC 2024 AF guideline - ECG confirmation
(12-lead/multiple/single-lead) + physician review Class I for
clinical AF diagnosis; single-lead consensus >=30s (limited
evidence); routine rhythm assessment >=65, population screening
consider >=75 or >=65+CHA2DS2-VA factors. Cardia remains targeted
clinician-supervised screening, not diagnosis; short-duration
(<30s) performance gap already measured, minimum-duration is
clinical-owner/protocol decision, not changed here.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2600/2650 + notify channel/referral text; suite 209
Fresh 2600: Normal 36 low/2 bord/2 high/10 unrd. 2650: Normal
43/1/0/6. Integrity 0, breaks 0.
Adversarial probe notify/pipeline/protocol/reasoning mostly held
(rhythm_flags/CHA unknown inputs stay unknown/incomplete).
Leaks fixed: register_provider accepted "SMS"/" sms "/"pigeon"
claiming configured channels dispatch (exact sms/whatsapp lookup)
could never match - silent never-send; now canonicalised and
whitelisted sms/whatsapp. referral_letter crashed TypeError on
non-string red_flags and assessment newlines could forge letter
lines; both cleaned/capped. Regression test added.
Research check: Kenya DPA 2019 health data = sensitive personal
data; health administration/patient care excluded from small-
business ODPC registration exemption, registration mandatory
regardless of size; KMPDC facility registration requires ODPC
certificate from Jan 2025. Vendor/clinic controller-processor
roles + DPIA remain pilot gates. Locked thresholds untouched.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2700/2750 + referral/CSV/interop type safety; suite 210
Fresh 2700: Normal 41 low/0 bord/0 high/9 unrd. 2750: Normal
45/0/1 high/4 unrd. Integrity 0, breaks 0. Other/AFib/Noisy
exhausted; Normal continues (5050 total).
Adversarial probe pipeline/interop found leaks, fixed: referral_letter
band/score/HR/RR-CV/CHA score/components/missing inputs were
interpolated raw - embedded newlines forged clinical letter lines;
all fields now _clean_line capped. parse_csv accepted Python
underscore numerals (1_0=10.0) and silently dropped the second of
two non-monotonic columns (possible second lead); underscore tokens
rejected, two-column only accepted with a monotonic time column
(first or second), otherwise InputError. DeliveryTracker accepted
dict message_id and raised TypeError on unhashable transition;
render_message TypeError on unhashable template_key; intake_bp_cuff
TypeError sorting mixed-type unknown keys. All now InteropError.
Regression test added. Suite 210.
Research check: STARD-AI (Sounderajah et al, Nat Med 2025) 40-item
checklist for AI diagnostic accuracy: dataset source/annotation,
device+software version, acquisition/preprocessing replication,
training/validation/external sample sizes, pre-specified cut-offs,
end-user expertise, indeterminate/missing handling, fairness/error
analysis. Cardia reports already separate OOF/external/indeterminate
(unreadable) and lock thresholds; prospective consecutive cohort,
annotator/reference detail and demographic fairness remain gaps -
not clinical validation. Locked thresholds untouched, real data.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2800/2850 + referral_v2/bleeding/retention safety; suite 211
Fresh 2800: Normal 42 low/2 bord/0 high/6 unrd. 2850: Normal
41/2/0/7. Integrity 0, breaks 0.
Adversarial probe clinical helpers found leaks, fixed: referral_v2
patient/age/recording/band interpolated raw (newline line-forging in
clinical letter); all show() fields cleaned/capped. bleeding_checklist
silently ignored typo'd/unknown fields (prior_bleeding read as all
unknown); unknown fields now InputError. episode_transition raised
TypeError on unhashable current; now InputError. retention_sweep
consumed legal_hold_ids twice (generator exhausted -> holds lost on
second pass) and now=0/NaN mishandled; holds materialised once,
now finite-checked. Regression test added. Suite 211.
Research check: DECIDE-AI (Vasey et al, BMJ 2022;377:e070904)
27-item reporting for early small-scale LIVE clinical evaluation:
clinical utility, safety, human factors, preparation for summative
trials; distinct from in-silico STARD-AI/TRIPOD-AI and shadow mode.
Cardia silent-mode design must pre-specify human-factors and safety
reporting before any live pilot; no live evaluation exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 2900/2950 + reasoning fail-safe; suite 212
Fresh 2900: Normal 40 low/3 bord/0 high/7 unrd. 2950: Normal
46/1/0/3. Integrity 0, breaks 0.
Adversarial probe reasoning/protocol found safety leak, fixed:
reason() unknown/garbage/held band fell through to low-band
"regular rhythm, no AFib signal" text - held/unscored trace could
read as reassuring. Unknown band now ValueError, held gets explicit
no-inference governance text. Corrupt risk JSON crashed reason();
now all-unknown incomplete CHA, score None. Non-finite (inf)
rhythm features manufactured AFib evidence and irregularly-irregular
flag; differential/rhythm_flags now finite-guarded. Regression
test added. Suite 212.
Research check: TRIPOD+AI (Collins et al, BMJ 2024;385:e078378)
27 items/52 subitems for prediction-model reporting: intended use,
data representativeness, outcome/predictor definitions, sample
size, class imbalance, fairness, threshold rationale, ethics, open
science. Cardia locks thresholds and reports calibration/coverage/
external sets; demographic fairness, prospective sample-size and
registration remain gaps - not clinical validation.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh 3000/3050 + drift fail-safe; suite 213
Fresh 3000: Normal 41 low/0 bord/0 high/9 unrd. 3050: Normal
45/2/0/3. Integrity 0, breaks 0.
Adversarial probe drift monitor found report-integrity leak, fixed:
score_drift accepted inverted thresholds (borderline 0.2 > high 0.1),
inf borderline (band fractions low=1.0 + high=0.7, summing >1),
negative/>1 thresholds, and scores outside [0,1] as AFib scores - a
drift report that cannot add up can mask real drift. Now finite
0<=borderline<high<=1 and scores in [0,1] enforced, ValueError else.
feature_drift silently ignored features present only in current
window (new device/site signal); now surfaced as error entry.
Regression test added. Suite 213.
Research check: harmful data-shift detection in clinical AI
(JAMA Network Open 2025;8:e2513685, 143,049 inpatients, 7 Toronto
hospitals): label-agnostic monitoring detected demographic, hospital
type, assay and pandemic shifts; drift-triggered updating mitigated
degradation. Cardia PSI/band drift is a review trigger only, never
auto-retraining or threshold change; no live labelled outcome feed
exists yet - not clinical validation.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3100 + log-redaction fail-safe; suite 214
Fresh 3100: Normal 45 low/0 bord/0 high/5 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe structured logging found secret/PHI leak, fixed:
redact() only caught key=value, so "Authorization: Bearer ...",
"password: ...", "api_key: ...", X-API-Key and patient_name= passed
through unredacted into JSON logs; raw bytes passed through too.
Now Bearer and key[:=] (incl. quoted JSON) forms redacted, bytes
never logged. JsonFormatter extra_fields could spoof level/msg/
correlation_id; reserved keys now ignored. Correlation middleware
echoed unsanitised inbound header; now [A-Za-z0-9-]{1,64} or minted.
Regression test added. Suite 214.
Research check: OWASP Logging Cheat Sheet data-to-exclude (access
tokens, passwords, session IDs, sensitive personal data) and CWE-532
sensitive information in log files: redact centrally at the logger by
field name and pattern, test with known values; pattern redaction is
defence-in-depth, not a substitute for not logging PHI. Cardia logs
must stay PHI/secret-free; no production log pipeline exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3150 + backup sidecar/alias fail-safe; suite 215
Fresh 3150: Normal 40 low/2 bord/0 high/8 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe backup found live-DB alias leak, fixed: backup()
guarded only realpath equality, so dest=live.db-journal succeeded
(writing a backup over the rollback-journal sidecar path),
dest=-wal/-shm attempted the overwrite and leaked raw sqlite
DatabaseError, and a hardlink alias of the live DB leaked raw
OperationalError. Sidecars are part of the live database; overwriting
them risks committed-transaction loss/corruption. Now -wal/-shm/
-journal dests and samefile (hardlink) aliases refused as InputError,
and backup-copy sqlite errors wrapped as InputError. Regression
test added. Suite 215.
Research check: SQLite WAL documentation/guidance - the -wal file
holds committed transactions not yet checkpointed and is part of
the database, -shm is its shared-memory index; online backup API
(Connection.backup, already used) is the coherent-snapshot method,
never file copies or sidecar manipulation. No production backup
schedule/offsite copy exists yet - drill only.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3250 + offline content-dedupe/sync-state fail-safe; suite 216
Fresh 3250: Normal 40 low/3 bord/1 high/6 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe offline sync found duplicate + mislabelled states,
fixed: idempotency-key dedupe only caught same-key retries, so the
same envelope body re-uploaded under a new local_id created a second
job (duplicate recording/tasks downstream). Content identity
(payload_hash, tenant-scoped, pending/running/done only so dead-letter
re-upload still works) now suppresses it. accept_offline_tracked
labelled every InputError rejected_checksum, including malformed body
with a correct checksum; only actual checksum mismatch keeps that
state, others are rejected_invalid. sync_status counted dead_letter
as rejected_checksum; now its own state. Regression test added.
Suite 216.
Research check: offline-first sync practice distinguishes idempotency
(was this attempt completed?) from deduplication (have I seen this
content under a different attempt?); a content hash is the second key,
without which re-imports/regenerated keys silently duplicate. Sync
states must tell device/ops the true failure class or retry/discard
logic acts on a fiction. No real device/offline client exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3300 + CSV/core sample-type fail-safe; suite 218
Fresh 3300: Normal 47 low/0 bord/0 high/3 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe CSV/core found coercion + silent-drop leaks, fixed:
parse_csv treated a BOM-prefixed or quoted first sample as a header and
silently dropped it (Excel/device exports), filtered empty fields so
"0.1,,0.2" shifted columns, and had no row/size cap (400k rows
accepted vs 300k cap on every other ingest path). BOM stripped, quoted
numerics parsed, empty/leading fields rejected (trailing delimiter
still allowed), 300k-row + 20MB + line-length caps added.
core.validate_recording coerced bool numpy arrays to 1.0/0.0 and
string/bytes samples to floats - a boolean/text "waveform" could be
scored at core while API/jobs reject it. Sample types now strict at
the core choke point (numeric list/tuple or f/i/u-dtype array only);
numpy scalar fs from internal callers accepted. Regression tests
added. Suite 218.
Research check: CWE-20 improper input validation - validate size,
type, well-formedness and equivalence at entry; equivalent inputs
must be treated the same, which is exactly the API/jobs/core
consistency fixed here. No real device CSV export sample exists yet;
Apple/Kardia/DICOM remain BLOCKED on verified samples.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3350 + eligibility implausible-age fail-safe; suite 219
Fresh 3350: Normal 42 low/2 bord/1 high/5 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe eligibility/governance found corrupt-value leaks,
fixed: eligibility() read NaN/inf/200 age as eligible adult (NaN
comparisons are false, so every guard fell through) and known_afib=
"no" as known AFib (truthy string). governance_hold_reasons had the
same NaN-age fall-through, so a corrupt age could bypass the
validated-population hold. Implausible age (non-finite, outside
0-130, non-number) is now unknown -> eligible None / governance
hold; non-boolean known_afib/pacemaker is unknown, never silently
excluded or cleared. DB int 0/1 still honoured. Regression test
added. Suite 219.
Research check: IMDRF SaMD clinical evaluation - output must achieve
its intended purpose in the target population; use outside the
intended population is an evidence gap, so unknown/implausible age
must hold for clinician review, never default to adult. Prospective
validation in the intended population still does not exist.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3400 + sweep/actor/risk-weight fail-safe; suite 220
Fresh 3400: Normal 47 low/0 bord/1 high/2 unrd (n=50; other classes
exhausted). Integrity 0, breaks 0.
Adversarial probe queue/escalation/accountability found corrupt-value
leaks, fixed: sweep(now=inf) escalated EVERY open task to tier 3
(priority +3, audit spam), sweep(now=NaN) silently escalated none,
sweep(now=0) meant now. sweep now uses validate_now (finite only,
epoch 0 preserved). risk_weight read inf/200 age as >=75 (+1.0),
NaN age as known-young, and risk "no"/"false"/1 as present - corrupt
values inflated danger-queue priority; implausible age and non-bool
risk are now unknown (+0.2), matching CHA2DS2-VA handling. Empty or
newline actors were accepted for clinician decision, task completion,
acknowledgement (stored verbatim in acknowledged_by, shown in queue),
reopen (newline reason forged task detail) and patient deletion;
all now require a named clean actor via core.require_actor, reopen
reason clean-text, delete legal_hold must be boolean. Corrupt
rhythm_flags structure (list of non-dicts) crashed core.queue with
AttributeError; non-dict flags filtered, queue survives corrupt
detail. Regression test added. Suite 220.
Research check: clinical alert/escalation safety practice - escalation
must be a visible, owned, time-bound rule with named actor and audit
trail; mass-escalation or silent non-escalation both destroy trust in
the danger queue (alert fatigue / missed urgent work). No real clinic
queue, roster or escalation policy exists yet; SLA tiers remain
protocol-draft values awaiting clinical owner.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3450/3500 + PHI-access accountability fail-safe; suite 221
Fresh 3450: Normal 46 low/0 bord/0 high/4 unrd; fresh 3500: Normal
45 low/1 bord/0 high/4 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe accountability/tenant surfaces found leaks, fixed:
waveform_access (PHI read) accepted empty/forged actor and purpose,
so the audit trail could not attribute who read a patient's ECG;
now require_actor + non-empty clean purpose + validated tenant,
checked before any waveform leaves. programme_report,
duplicate_candidates and audit_export with non-string tenant
silently reported an empty clinic (same class fixed elsewhere);
now validate_tenant_id. dispatch_outbox, referral_transition and
notification_failed accepted empty/None actors (clean_text only);
now require_actor, notification error must be clean non-empty text.
create_referral/queue_notification tenant validated at entry.
Regression test added. Suite 221.
Research check: HIPAA Security Rule audit controls 45 CFR
164.312(b) require mechanisms that record and examine activity in
systems containing ePHI, with unique user identification; an audit
entry with no actor records nothing examinable. Kenya DPA health
data is sensitive personal data; accountability of access is a
pilot gate. No real clinic identity/SSO system exists yet; actor
strings remain caller-asserted, stated honestly.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3550/3600 + governance-release actor fail-safe; suite 222
Fresh 3550: Normal 48 low/0 bord/1 high/1 unrd; fresh 3600: Normal
47 low/0 bord/0 high/3 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe governance/accountability surfaces found leaks,
fixed: release_governance_hold accepted empty/newline/int/None/huge
actor and scored the held trace anyway, storing the forged actor in
governance_hold_released_by and the audit trail - the one action that
turns an unscored held recording into a scored screening result was
unattributable. Now require_actor at entry, checked before any
scoring; bad actor leaves the recording held and unscored (asserted).
patient_alert_summary and patient_timeline with non-string patient
id silently reported an empty patient (same silent-empty class as
tenant); now validate_entity_id, unknown string ids keep empty
semantics for deleted-patient timelines. phone_hash coerced int 123
to the hash of "123" (duplicate-detection identity confusion); now
string-or-None only. Regression test added. Suite 222.
Research check: 21 CFR Part 11 / ALCOA+ data-integrity practice -
audit trails must record who did what and when, attributable to a
unique named person; a release action with no actor is not an
examinable record. Cardia actor strings remain caller-asserted, no
clinic identity/SSO system exists yet, stated honestly; Part 11
compliance is a property of the operated system, not claimed here.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3650/3700 + audit tenant-stamp fail-safe; suite 223
Fresh 3650: Normal 47 low/0 bord/0 high/3 unrd; fresh 3700: Normal
50 low/0/0/0 (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe audit/accountability choke point found leak, fixed:
core.audit() accepted a forged explicit tenant_id (123, newline,
empty, oversize), filing the audit row under a clinic that does not
own it - leaking into that tenant's audit export, disappearing from
the owner's, with the forged tenant hashed into the tamper-evident
chain. Explicit tenant now validate_tenant_id at the choke point
(resolved-from-DB tenants were validated on write); rejected audit
writes no row (asserted). Also unresolved_findings/referral_overdue/
facility_metrics treated now=0 as wall-clock now (`now or time.time()`)
while validate_now/sweep preserve epoch 0 - now consistent, epoch 0
is a real now. anticoagulation_decision_record accepted a
whitespace-only clinician; now named non-blank required. Probed and
held: non-string entity ids across decision/complete/ack/delete/
release/reopen/referral/notification/consent/waveform/provenance all
unknown-entity errors, no coercion. Regression test added. Suite 223.
Research check: tamper-evident audit practice - hash chain makes
alteration detectable, not impossible; per-tenant separation means a
tenant stamp is an isolation boundary, so a forged stamp breaks both
confidentiality (wrong export) and evidence (owner cannot produce
their trail). Append-only enforcement and external anchoring remain
production properties not present here, stated honestly.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3750/3800 + API-key config + streaming body cap; suite 224
Fresh 3750: Normal 47 low/1 bord/1 high/1 unrd; fresh 3800: Normal
45 low/0/0/5 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe API guard/config found leaks, fixed:
(1) CARDIA_API_KEYS parsing silently ignored malformed entries
(typo'd role vanished, blank actor/invalid tenant surfaced later as
422/500), a duplicate key silently overwrote the earlier
role/actor/tenant binding - same credential quietly becoming
another clinic's role - and legacy CARDIA_API_KEY overwrote a
scoped entry with admin/default. Now malformed/unknown-role/
blank-actor/invalid-tenant/duplicate/legacy-collision config raises
at startup; fields stripped, role whitelist enforced.
(2) Chunked/no-content-length body cap read the WHOLE body into
memory (`await request.body()`) before checking the 20MB cap, so a
chunked sender could grow memory without bound before the 413
fired. Now bytes are counted as they stream and the request is
aborted the moment the cap is crossed (tail never consumed,
asserted); within-cap bodies are buffered and replayed to the
handler (real normal trace via chunked generator still ingests
201/low). Auth/role/rate checks now run before body buffering, so
unauthenticated/wrong-role senders cannot force 20MB reads.
Regression test added. Suite 224.
Research check: OWASP API4:2023 Unrestricted Resource Consumption
(CWE-400/770) - body-size limits must be enforced as bytes are
read, before buffering/parsing, with 413 at the limit; a check
after full buffering does not bound memory. Honest limit: 20MB
per-request buffering remains by design for waveform JSON; no
reverse-proxy body limit or per-IP limit exists yet, rate limit is
per API key only.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3850/3900 + startup env config fail-closed; suite 225
Fresh 3850: Normal 42 low/1 bord/0 high/7 unrd; fresh 3900: Normal
43 low/0/0/7 (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe startup/config found fail-open leaks, fixed:
only the exact string CARDIA_ENV=production required API keys, so
Production/PRODUCTION/prod/whitespace variants silently served an
unauthenticated API (verified by subprocess import), unknown env
names (staging/live) fell back to open development mode, and
production without CARDIA_PHI_KEY silently stored PHI plaintext
(core no-key encryption fallback; compose made the key optional).
Now env is normalised, production/prod require keys AND a valid
Fernet PHI key, unknown env names refuse startup, compose requires
CARDIA_PHI_KEY. Regression test added. Suite 225.
Research check: OWASP secure-by-default / API08 security
misconfiguration - fail closed, deny by default, missing config
stops startup rather than falling back to a dev value. Honest
limit: unset CARDIA_ENV still means local development (Dockerfile
pins production); no deployment config scanning in CI yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 3950/4000 + PHI decrypt fail-safe; suite 226
Fresh 3950: Normal 47 low/1 bord/0 high/2 unrd; fresh 4000: Normal
44 low/1 bord/0 high/5 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe PHI encryption found queue-killing leak, fixed:
_dec raised InvalidToken on corrupt ciphertext, wrong/rotated key,
or legacy plaintext merely starting "enc:" (stored before a key was
enabled) - one such patient took down the whole clinician danger
queue, duplicate scan and notification dispatch (verified: real
AFib trace, queue raised InvalidToken). Invalid PHI key also
crashed raw ValueError on encrypt. Now _dec returns a visible
"[undecryptable]" placeholder (notify refuses it as a destination,
duplicate scan ignores it as identity), _enc raises clean
InputError before any PHI row is stored, right-key round-trip
verified. Regression test added. Suite 226.
Research check: Fernet is authenticated encryption - InvalidToken
on tamper/wrong key is correct behaviour, the application must
handle it as a security event, never return garbage or crash the
clinical queue (cryptography.io Fernet docs). Honest limit: single
key only, no MultiFernet rotation/re-encryption path yet - rotating
CARDIA_PHI_KEY without the old key orphans existing ciphertext
(now visible as undecryptable, not recoverable); key backup/
rotation procedure remains a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4050/4100 + failed-auth throttle; suite 227
Fresh 4050: Normal 45 low/2 bord/0 high/3 unrd; fresh 4100: Normal
35 low/1 bord/2 high/12 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe authentication found unlimited key guessing,
fixed: the 240/min rate limit only ever counted VALID keys, so 300
wrong keys received 300 401s with no slowdown (verified live).
Now failed attempts are throttled per source address (30/min,
429 + Retry-After), valid key included past the limit - otherwise
an attacker ignores the 429-vs-401 distinction and keeps guessing
until a 200. Bucket dict is size-capped with an overflow bucket so
rotating source addresses cannot grow it without bound; key lookup
is constant-time compare. Production startup additionally refuses
API keys under 32 characters: a short human-chosen key is
guessable however the throttle is tuned (length is a floor, not
proof of entropy). Regression test added. Suite 227.
Research check: OWASP API2:2023 Broken Authentication / CWE-307 -
anti-brute-force controls must be stricter than ordinary rate
limiting and cover every credential path. Honest limits: throttle
is in-process per source address, so behind a shared proxy/NAT the
source is the proxy and one attacker could throttle a clinic for
the window - deployment needs edge/trusted-forwarded per-client
keying; distributed guessing across many addresses is slowed, not
stopped, which is why the production key-length floor matters.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4150/4200 + queue offset overflow; suite 228
Fresh 4150: Normal 38 low/0 bord/1 high/11 unrd; fresh 4200: Normal
37 low/3 bord/2 high/8 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe pagination found overflow 500, fixed:
GET /queue?offset=10**30 raised OverflowError (Python int too large
for SQLite INTEGER) in core.queue and HTTP 500 at the API, verified
live; limit was already clamped, offset was not. Offset now clamped
to 10**12 (far beyond any real queue, inside int64) at the core
choke point and the API, so a page beyond the queue is an empty
200, semantics unchanged. Probed and held: NaN/Infinity/1e999
samples 422, duplicate JSON keys last-wins to unknown patient 422,
deep/big risk and symptoms dicts rejected on unknown keys.
Regression test added. Suite 228.
Research check: OWASP API4:2023 Unrestricted Resource Consumption
(CWE-770/400) - server decides size/cost of every request, cap all
pagination parameters server-side regardless of client ask; a 500
on an absurd page parameter tells an attacker the payload reached
something. Honest limit: offset pagination still walks skipped
rows in SQLite; cursor/keyset pagination is the scale answer if a
real clinic queue ever grows large, not needed at current size.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4250/4300 + huge-epoch overflow; suite 229
Fresh 4250: Normal 46 low/1 bord/0 high/3 unrd; fresh 4300: Normal
38 low/1 bord/0 high/11 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe numeric time found overflow, fixed: now=10**400
raised raw OverflowError (float/SQLite conversion) in sweep,
unresolved, referral-overdue, facility and retention paths,
verified live; finite-but-absurd 1e308 would mass-escalate every
task exactly like the earlier inf bug. validate_now now
range-checks a plausible clinical epoch [0, 4102444800]
(1970..2100, epoch 0 preserved) BEFORE float conversion or SQLite
binding, so every caller inherits it. retention_days capped at
36500 (100 years; audit retention is >=20y): 10**400 overflowed
the cutoff arithmetic and 1e308 silently meant nothing ever
eligible. Internal far-future test nows moved from year 2286 to
the 2100 bound, intent unchanged. Regression test added.
Suite 229.
Research check: CWE-190 integer overflow - validate numeric
input within its expected range, minimum and maximum, before
arithmetic/conversion; time values feeding security/clinical
decisions are a named overflow consequence. Honest limit: the
2100 bound is a plausibility guard, not clock integrity - a
wrong-but-plausible host clock still shifts due/escalation times;
no trusted-time source or clock-drift monitor exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4350/4400 + offline envelope body cap; suite 230
Fresh 4350: Normal 43 low/1 bord/1 high/5 unrd; fresh 4400: Normal
43 low/3 bord/0 high/4 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe offline sync found unbounded envelope body, fixed:
accept_offline hashed and JSON-parsed a body of any size, so a
padded/corrupt upload forced unbounded memory/CPU work at sync time
even though the API caps bodies at 20MB. Envelope body now capped at
the same 20MB BEFORE checksum/parse, rejected_invalid (never
rejected_checksum). Creation side also fail-fast now: offline_envelope
wrapped garbage patient_id/samples/fs into an envelope that could
never sync; it validates payload exactly like enqueue_ingest (shared
_validate_payload), same rule as symptoms/lead. Regression test
added. Suite 230.
Research check: OWASP API4:2023 Unrestricted Resource Consumption
(CWE-400/770) - enforce body-size limit before parsing; a parser
that has already allocated has already lost. Honest limit: 20MB is
still a large single-envelope allowance by design for waveform JSON;
no per-device sync quota or decompression path exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4450/4500 + model-meta tamper fail-closed; suite 231
Fresh 4450: Normal 42 low/0 bord/0 high/8 unrd; fresh 4500: Normal
39 low/1 bord/0 high/10 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe model provenance found fail-open, fixed: scoring
thresholds are read from data/model_v2_meta.json while stamped
thresholds_locked come from protocol, so editing meta (e.g. raising
afib_high_t to suppress flags) would silently score at the new
threshold while provenance still claimed locked 0.05/0.05/0.15; and a
missing onnx hash in meta skipped hash verification entirely, loading
an unverified model. Startup now refuses (RuntimeError) unless meta
thresholds exactly equal locked protocol thresholds and both model
hashes are present 64-hex and match the files. Regression test added.
Suite 231.
Research check: FDA PCCP final guidance (Dec 2024) - threshold/
operating-point changes are device modifications needing a
pre-authorized change protocol or new submission; locked models are
the norm. Cardia stays locked; any threshold change remains a
separate experimental version + clinical approval, never a file edit.
Honest limit: meta and model files are both local - an attacker with
filesystem write can edit both consistently; signed releases / verified
deployment remain a pilot gate. Not clinical validation.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4550/4600 + poison-job head-of-line fix; suite 232
Fresh 4550: Normal 42 low/5 bord/0 high/3 unrd; fresh 4600: Normal
36 low/1 bord/1 high/12 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe job worker found poison-message wedge, fixed:
json.loads sat outside run_worker_once's try, so one corrupt payload
row crashed the worker before attempts incremented; stale-claim
recovery then re-crashed on the same oldest job every 15 min,
head-of-line blocking every later valid recording forever (verified
live). Payload parse/validation now inside the try so corrupt rows
burn attempts and dead-letter with payload cleared; corrupt
attempts/max_attempts (NULL/text) no longer crash the failure path;
running rows with NULL updated now recover via COALESCE instead of
wedging in 'running'. Regression test added. Suite 232.
Research check: poison-message/DLQ practice - deterministic failures
(malformed payload) must be bounded by max attempts and set aside,
or an ordered consumer blocks everything behind the head message;
DLQ depth needs watching/replay, which Cardia does not yet alert on
(sync_status exposes dead_letter count only). Honest limit: corrupt
jobs still burn 3 attempts rather than dead-lettering at once, and
no DLQ alerting/replay tooling exists yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4650/4700 + deletion-resurrection fix; suite 233
Fresh 4650: Normal 48 low/1 bord/0 high/1 unrd; fresh 4700: Normal
40 low/2 bord/0 high/8 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe deletion found resurrection: delete_patient_data
left pending ingest jobs (full waveform payload) untouched, so the
worker recreated a recording + queue tasks for the tombstoned
patient after controlled deletion (verified live), and direct
re-upload after deletion also ingested. Fix: deletion purges queued
jobs for the patient (counted in audit/return), and core ingest
refuses a [deleted] patient at the choke point, so a job/upload
arriving after deletion dead-letters instead of resurrecting.
Regression test added. Suite 233.
Research check: Kenya DPA 2019 s.40(1)(b) + General Regulations
2021 reg.12 - erasure where data no longer necessary / consent
withdrawn / processing unlawful; erasure that leaves queued copies
which then reprocess the data is not erasure. Honest limit: audit
rows and tombstone remain by design (accountability), backups are
not purged by this path, and legal-hold/retention exceptions remain
a controller decision with DPIA/ODPC process, not code.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4750/4800 + deletion tombstone scrub; suite 234
Fresh 4750: Normal 40 low/2 bord/1 high/7 unrd; fresh 4800: Normal
45 low/0 bord/0 high/5 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe deletion found tombstone retained health data,
fixed: delete_patient_data cleared only name/phone, leaving age,
sex, risk factors, known_afib/pacemaker and consent_status='granted'
on the tombstone (verified live). Retained 'granted' revived
notification queueing for the erased patient, set_consent accepted
re-grant, and enqueue_ingest retained a full waveform payload in
the job row until dead-letter. Tombstone now scrubbed to
id/tenant/created linkage only (consent withdrawn, version null);
set_consent, queue_notification and enqueue_ingest all refuse a
deleted patient fail-fast. Regression test added; prior
resurrection test updated to the stronger fail-fast semantics.
Suite 234.
Research check: erasure practice (GDPR Art.17 / Kenya DPA s.40) -
a retained tombstone may keep only the minimal pseudonymous
linkage needed to prove erasure; personal/health fields and live
consent state on the tombstone are retained personal data, and
copies queued for reprocessing undo the erasure. Honest limit:
audit rows remain by design, backups are not purged by this path,
and restore-time erasure replay does not exist yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4850/4900 + inconclusive flip cancels referral; suite 235
Fresh 4850: Normal 33 low/2 bord/2 high/13 unrd; fresh 4900: Normal
38 low/1 bord/2 high/9 unrd (n=50 each; other classes exhausted).
Integrity 0, audit chain breaks 0 both.
Adversarial probe decision-flip found withdrawn-diagnosis referral
leak, fixed: clinician_decision afib_confirmed -> inconclusive left
referral_12lead_echo_labs + treatment_check tasks open and the
referral row pending, still transitionable to sent (verified live on
real AFib trace); only the not_afib branch cancelled downstream work.
Any non-confirmed label now cancels referral/treatment tasks and
active referrals before creating rerecord/closure state;
re-confirmation creates a fresh pathway. Corrupt referral history
JSON also crashed referral_transition with raw JSONDecodeError; now
clean InputError, state unchanged, history never silently overwritten.
Regression test added. Suite 235.
Research check: closed-loop referral practice (IHI/NPSF framework;
CMS closing-the-loop) - every referral needs an owner, tracked state
and explicit closure with reason communicated; a referral whose
clinical basis was withdrawn must be visibly cancelled, not left
sendable. Honest limit: cancellation is internal state only - no
external specialist system exists to notify, and a referral already
sent outside Cardia cannot be recalled by this code.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch fresh Normal 4950/5000 + duplicate active referral; suite 236
Fresh 4950: Normal 43 low/3 bord/0 high/4 unrd; fresh 5000: Normal
38 low/1 bord/1 high/10 unrd (n=50 each; other classes exhausted).
Offset 5000+50=5050 exhausts CinC2017 Normal: every class has now
been fresh-batched through the full pipeline. Integrity 0, audit
chain breaks 0 both.
Adversarial probe referral lifecycle found duplicate-active-referral
leak, fixed: the single-active guard and unique index covered only
pending/sent, so once a referral was acknowledged/appointment_booked
a second active referral could be created for the same recording
(verified live on real AFib trace) - two clinics chasing one patient,
neither owning closure. Guard + index (referrals_one_active_v2) now
cover every non-terminal state; decision flip/reopen also cancel
missed/failed/unreachable pathways, not only pending..booked.
Integrity verifier now flags legacy duplicate active referrals
instead of the comment claiming it did. Regression test added.
Suite 236.
Research check: closed-loop referral practice - one traceable
referral identity tracked sent -> acknowledged -> booked -> outcome
returned -> closed, unresolved escalated, never duplicated or aged
out (CMS Closing the Referral Loop measure is the floor). Honest
limit: internal state only; no external specialist system exists to
acknowledge, and a duplicate already sent outside Cardia cannot be
recalled by this code.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman + stale-send recovery; suite 237
CinC2017 fresh batches exhausted, so new external real data:
PhysioNet ecg-arrhythmia 1.0.0 (Chapman-Shaoxing+Ningbo), systematic
sample every 151st .hea of 46,277 (n=307), files SHA256-verified
against published sums (0 mismatches), lead I, 500 Hz, 10 s.
AFIB n=16: 12 high / 4 unreadable / 0 low (coverage 75.0% - quality
gate rejects a quarter of AFIB in this 10s/500Hz domain, the clear
weakness); scored sensitivity 12/12 Wilson [0.758,1.0], small-n.
SR-only n=42: 41 low / 1 unreadable / 0 high; specificity 41/41
Wilson [0.914,1.0]; AUC AFIB vs SR-only scored 1.0 (small-n, not
certainty). Atrial flutter n=51: 32 high / 5 borderline / 7 low /
7 unreadable (72.7% of scored flagged high - clinically reviewable,
false positive for an AFib label). OTHER_noSR n=186: 9 high (5.1%
of scored). Age/sex subgroups recorded in
reports/external-chapman-results.json (AFIB scored: >=65 10/10 high,
<65 2/2, female 4/4, male 8/8; SR-only 0 high in every subgroup) -
counts too small for fairness claims. Caveats: 10s below >=30s
preferred, AFIB concentrated in early record IDs (site mix), known
label errata in this dataset, systematic sample not full database.
Script: validation/external_chapman_eval.py. Not clinical validation.
Adversarial probe notification dispatch found stale-claim recovery
never counted an attempt: dispatcher dying mid-send (provider may
already have accepted) recovered to retry-pending with attempts
unchanged, so a crash loop could re-send unboundedly (attempts=3
stale 'sending' still sent, verified live). Recovery now counts the
crashed send, escalates failed_escalated at 3 without re-sending,
audits recovery, and invalid limit no longer mutates state before
raising. Regression test added. Suite 237.
Research check: at-least-once delivery practice - a send whose
outcome is unknown after a crash must be bounded and visible, never
silently retried forever; true exactly-once needs a provider
idempotency key, which does not exist yet (stated in code).
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman expansion + corrupt notification attempts; suite 238
Chapman expansion: second disjoint systematic sample (every 151st
.hea from offset 75, n=306, hash mismatches 0; script now takes
--step/--offset/--out). Offset-75 alone: AFIB n=12, 8 high /
2 borderline / 2 unreadable / 0 low; SR-only 40 low / 2 unreadable /
0 high; flutter 37 high of 48 scored (77.1%); OTHER_noSR 9 high of
180 scored (5.0%).
Combined offsets 0+75 (n=613, 613 unique, 0 overlap;
reports/external-chapman-results-combined.json): AFIB n=28,
20 high / 2 borderline / 6 unreadable / 0 low - coverage 78.6%
Wilson [0.605,0.898] remains the clear weakness (quality gate
rejects ~1 in 5 AFIB in this 10s/500Hz domain); scored sensitivity
high 20/22 Wilson [0.722,0.975], high-or-borderline 22/22
[0.851,1.0], missed-low 0. SR-only n=84: 81 low / 3 unreadable /
0 high, specificity 81/81 Wilson [0.955,1.0], AUC AFIB vs SR-only
scored 1.0 (still small-n AFIB, not certainty). Flutter n=104:
69 high / 8 borderline / 15 low / 12 unreadable (75.0% of scored
high - clinically reviewable, false positive for an AFib label).
OTHER_noSR n=374: 18 high (5.0% of scored). Subgroups combined:
AFIB scored >=65 15/17 high, <65 5/5, female 9/10, male 11/12;
SR-only 0 high in every subgroup - counts still too small for
fairness claims. Caveats unchanged: 10s below >=30s preferred,
known label errata (71 identical cross-site waveform pairs, 12
labelled AF at Shaoxing vs flutter at Ningbo - errata repo), site
mix, systematic sample not full database. Thresholds NOT changed
to chase coverage. Not clinical validation.
Adversarial probe notification corrupt rows found head-of-line
block: attempts='x' crashed dispatch_outbox (TypeError, valid
notification behind it never sent, verified live) and
notification_failed; negative attempts silently extended the
3-attempt bound; NULL updated wedged a row in 'sending' forever
(updated<? never true); non-string provider message id was stored
via str() as fake delivery evidence. Fix: core.sane_attempts -
unknown/corrupt/negative attempt history escalates visibly
(failed_escalated) instead of crashing or granting fresh retries;
stale-claim recovery also covers NULL/non-numeric updated;
provider id must be a non-empty string or it is a bounded failure.
Regression test added. Suite 238.
Research check: cross-database AF detection literature finds
discrimination transfers but calibration/abstention (coverage)
breaks first - consistent with Chapman coverage being Cardia's
weak point here, not scored discrimination; abstention must be
reported with coverage, never hidden in sensitivity. Locked
thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 25 + job retry bounds; suite 239
Chapman third disjoint systematic sample (every 151st .hea from
offset 25, n=307, hash mismatches 0; reports/external-chapman-
offset25.json): AFIB n=9, 8 high / 1 unreadable / 0 low; SR-only
40 low / 1 borderline / 2 unreadable / 0 high; flutter 34 high of
46 scored (73.9%); OTHER_noSR 6 high of 182 scored (3.3%).
Combined offsets 0+25+75 (n=920, 920 unique records, 0 overlap;
reports/external-chapman-results-combined.json): AFIB n=37,
28 high / 2 borderline / 7 unreadable / 0 low - coverage 81.1%
Wilson [0.658,0.905] remains the clear weakness (quality gate
rejects ~1 in 5 AFIB in this 10s/500Hz domain); scored sensitivity
high 28/30 Wilson [0.787,0.982], high-or-borderline 30/30
[0.887,1.0], missed-low 0. SR-only n=127: 121 low / 1 borderline /
5 unreadable / 0 high, specificity 122/122 Wilson [0.970,1.0],
AUC AFIB vs SR-only scored 1.0 (AFIB n still small, not certainty).
Flutter n=157: 103 high / 12 borderline / 23 low / 19 unreadable
(74.6% of scored high - clinically reviewable, false positive for
an AFib label). OTHER_noSR n=563: 24 high (4.4% of scored).
Subgroups combined: AFIB scored >=65 21/23 high, <65 7/7,
female 12/13, male 16/17; SR-only 0 high in every subgroup -
still too small for fairness claims. Caveats unchanged: 10s below
>=30s preferred, known label errata, site mix, systematic sample
not full database. Thresholds NOT changed to chase coverage.
Not clinical validation.
Adversarial probe job retry bounds found unbounded retries:
attempts=-100 stayed pending for ~103 runs as the oldest job
(head-of-line blocking later recordings, waveform payload
retained), max_attempts=10**9 was effectively unbounded, and
stale-claim recovery never counted an attempt so a worker
crashing mid-ingest re-ran the same job every 15 min forever;
non-numeric updated also wedged a row in 'running' (text compares
greater than any number in SQLite). All verified live. Fix:
attempt bound clamped to 3 (smaller stored bound honoured),
unknown attempt history dead-letters visibly with payload cleared,
stale recovery counts the crashed attempt and dead-letters at the
bound. Regression test added. Suite 239.
Research check: poison-message/DLQ practice - deterministic
failures must be bounded by a max receive count and set aside or
an ordered consumer blocks everything behind the head message;
crash recovery is a receive and must count toward that bound.
Honest limit: no DLQ alerting/replay tooling yet, dead-letter
count is visible via sync_status only. Locked thresholds
untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 50 + corrupt-timestamp views; suite 240
Chapman fourth disjoint systematic sample (every 151st .hea from
offset 50, n=307, hash mismatches 0; reports/external-chapman-
offset50.json): AFIB n=12, 9 high / 1 low / 2 unreadable - first
missed-low AFIB in Chapman (JS03691, score 0.0416, HR 74.3, age 69
male, quality clean); SR-only 37 low / 2 borderline / 2 unreadable /
0 high; flutter 72.3% of scored high; OTHER_noSR 7.5% high.
Combined offsets 0+25+50+75 (n=1227, 1227 unique, 0 overlap;
reports/external-chapman-results-combined.json): AFIB n=49,
37 high / 2 borderline / 1 low / 9 unreadable - coverage 81.6%
Wilson [0.686,0.900] remains the clear weakness (quality gate
rejects ~1 in 5 AFIB in this 10s/500Hz domain); scored sensitivity
high 37/40 Wilson [0.801,0.974], high-or-borderline 39/40
[0.871,0.996], missed-low 1 (no longer 0 - stated, not hidden).
SR-only n=168: 158 low / 3 borderline / 7 unreadable / 0 high,
specificity 161/161 Wilson [0.977,1.0], AUC AFIB vs SR-only scored
0.9995 (small-n AFIB, not certainty). Flutter n=209: 74.1% of
scored high (clinically reviewable, false positive for an AFib
label). OTHER_noSR n=748: 5.2% high. Subgroups combined: AFIB
scored >=65 28/31 high, <65 9/9, female 16/17, male 21/23;
SR-only 0 high in every subgroup - still too small for fairness
claims. Caveats unchanged: 10s below >=30s preferred, known label
errata, site mix, systematic sample not full database. Thresholds
NOT changed to chase coverage or the missed low. Not clinical
validation.
Adversarial probe corrupt timestamps found verifier/view crashes:
integrity.verify itself died formatting a corrupt audit ts
(text/NULL), unresolved_findings and facility_metrics died on
corrupt recording created, timeline sort and alert window bounds
died on mixed-type timestamps - all verified live on a real AFib
trace. Fix: core.finite_number guard; verifier counts corrupt ts
as an audit chain break, unresolved lists the finding with
age_days None + created_corrupt flag (corrupt due never claims
overdue), timeline/alert bounds use readable timestamps only.
Regression test added. Suite 240.
Research check: selective-prediction practice - abstention is a
designed pathway; report coverage with selective risk and the
deferred-case burden by subgroup, never accuracy on answered cases
alone. Consistent with Chapman reporting here (coverage 81.6%
beside scored sensitivity, missed-low counted). Locked thresholds
untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 100 + corrupt task queue/sweep; suite 241
Chapman fifth disjoint systematic sample (every 151st .hea from
offset 100, n=306, hash mismatches 0; reports/external-chapman-
offset100.json): AFIB n=11, 7 high / 1 borderline / 3 unreadable /
0 low; SR-only 36 low / 2 unreadable / 0 high; flutter 72.7% of
scored high; OTHER_noSR 5.2% high.
Combined offsets 0+25+50+75+100 (n=1533, 1533 unique, 0 overlap;
validation/combine_chapman.py now reproduces the combined file and
refuses overlap/model/threshold mismatch;
reports/external-chapman-results-combined.json): AFIB n=60,
44 high / 3 borderline / 1 low / 12 unreadable - coverage 80.0%
Wilson [0.682,0.882] remains the clear weakness (quality gate
rejects 1 in 5 AFIB in this 10s/500Hz domain); scored sensitivity
high 44/48 Wilson [0.805,0.967], high-or-borderline 47/48
[0.891,0.996], missed-low 1. SR-only n=206: 194 low /
3 borderline / 9 unreadable / 0 high, specificity 197/197 Wilson
[0.981,1.0], AUC AFIB vs SR-only scored 0.9997 (AFIB n still
small, not certainty). Flutter n=260: 73.8% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=942: 5.2% high. Subgroups combined: AFIB scored
>=65 33/37 high, <65 11/11, female 20/22, male 24/26; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage. Not clinical validation.
Adversarial probe corrupt task rows found queue/sweep failures,
all verified live on a real AFib trace: escalated_tier='x' crashed
sweep with TypeError and leaked the BEGIN IMMEDIATE write lock
(database locked for later writers); text/NULL due never matched
due<now so the task silently never escalated; text priority sorts
above every numeric priority in SQLite storage-class order
(NULL < numbers < text < blob), jumping a junk row to the
danger-queue head. Fix: sweep surfaces corrupt-due tasks in
corrupt_due_tasks claiming no overdue age, unknown tier counts as
never-escalated (clamped 0..3), corrupt priority escalates from a
0 base and is flagged, transaction rolls back on any error;
queue sorts unknown priority/due last and returns them as None
with priority_corrupt/due_corrupt flags. Regression test added.
Suite 241.
Research check: SQLite storage-class ordering is documented
behaviour, not a bug - any danger-ordered queue built on dynamic
typing must guard typeof() explicitly or corrupt values reorder
clinical work. Honest limit: corrupt tasks are surfaced, not
auto-repaired; no operator repair tooling or alerting yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 125 + corrupt referral due/state; suite 242
Chapman sixth disjoint systematic sample (every 151st .hea from
offset 125, n=306, hash mismatches 0; reports/external-chapman-
offset125.json): AFIB n=13, 12 high / 1 borderline / 0 unreadable /
0 low (coverage 100% this sample); SR-only 36 low / 1 unreadable /
0 high; flutter 82.0% of scored high; OTHER_noSR 2.9% high.
Combined offsets 0+25+50+75+100+125 (n=1839, 1839 unique, 0
overlap; reports/external-chapman-results-combined.json): AFIB
n=73, 56 high / 4 borderline / 1 low / 12 unreadable - coverage
83.6% Wilson [0.734,0.903] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 56/61 Wilson [0.822,0.965], high-or-borderline 60/61
[0.913,0.997], missed-low 1. SR-only n=243: 230 low / 3 borderline
/ 10 unreadable / 0 high, specificity 233/233 Wilson [0.984,1.0],
AUC AFIB vs SR-only scored 0.9998 (small-n AFIB, not certainty).
Flutter n=317: 75.3% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=1126: 4.8% high.
Subgroups combined: AFIB scored >=65 43/47 high, <65 13/14,
female 23/26, male 33/35; SR-only 0 high in every subgroup -
still too small for fairness claims. Caveats unchanged: 10s below
>=30s preferred, known label errata, site mix, systematic sample
not full database. Thresholds NOT changed to chase coverage. Not
clinical validation.
Adversarial probe corrupt referral rows found three failures, all
verified live on a real AFib trace: text/NULL due never satisfies
due<now in SQLite (text sorts above numbers), so referral_overdue
silently never listed the referral - the pathway aged invisibly;
unknown state ('weird_state') passed the single-active allowlist
guard in create_referral, allowing a second active referral for
the same recording; integrity.verify reported both 'clean'. Fix:
create guard blocks on any state not completed/cancelled (matching
the verifier duplicate definition); referral_overdue surfaces
corrupt-due/state rows flagged due_corrupt/state_corrupt claiming
no overdue age, after readable overdue rows; verifier flags
corrupt_referral_state_or_due. Regression test added. Suite 242.
Research check: closed-loop referral practice (CMS Closing the
Referral Loop measure; IHI/NPSF) - every open referral needs a
named owner, current status and dated next action, with an aging
queue that flags overdue referrals; a referral whose status/due
cannot be read has none of these and must surface as an exception,
not vanish from the queue. Honest limit: corrupt referrals are
surfaced, not auto-repaired; no operator repair tooling, external
specialist system, or named-owner roster yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 1 (deduped) + corrupt recording band/score/state; suite 243
Report anomaly found and fixed first: SHA256SUMS.txt lists 46,277
.hea lines but only 45,152 unique paths (duplicate lines), so
pre-dedupe systematic offsets were not guaranteed disjoint -
offset 150 overlapped offset 0 by one record (JS44033) and the
combine script correctly refused it. Sampler now deduplicates the
universe before sampling; offset 150 discarded, offset 1 drawn
from the deduped universe (n=300, hash mismatches 0;
reports/external-chapman-offset1.json): AFIB n=5, 4 high /
1 borderline / 0 unreadable / 0 low; SR-only 36 low / 1 borderline /
1 unreadable / 0 high; flutter 75.5% of scored high; OTHER_noSR
5.8% high. Earlier offsets 0/25/50/75/100/125 were drawn
pre-dedupe; combined uniqueness is asserted, not assumed.
Combined n=2139, 2139 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=78,
60 high / 5 borderline / 1 low / 12 unreadable - coverage 84.6%
Wilson [0.750,0.910] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 60/66 Wilson [0.816,0.958], high-or-borderline 65/66
[0.919,0.997], missed-low 1. SR-only n=281: 266 low /
4 borderline / 11 unreadable / 0 high, specificity 270/270
Wilson [0.986,1.0], AUC AFIB vs SR-only scored 0.9998 (small-n
AFIB, not certainty). Flutter n=372: 75.3% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=1312: 5.0% high. Subgroups combined: AFIB scored
>=65 46/51 high, <65 14/15, female 24/27, male 36/39; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage. Not clinical validation.
Adversarial probe corrupt recording rows verified live on a real
AFib trace: band='low' with afib_score~0.79 (screening-positive
filed as routine), band='weird', afib_score='x', afib_score=5.0,
high+closed_routine, and state='weird_state' all verified
'clean' in integrity.verify - band-based views (unresolved,
undecided-high, stats) silently lose or misfile such rows. Fix:
verifier flags corrupt_recording_band_score_state when band/state
is unknown, scored band is not the locked-threshold function of
the stored score, score/quality is non-finite or outside [0,1],
unreadable/held carries a score, or high/borderline/unreadable/
held sits in closed_routine. Regression test added. Suite 243.
Research check: silent-failure practice in clinical AI - a
well-formed but wrong output passes uptime monitoring; independent
output-validation/plausibility layers outside the model's own
logic are the detection route, which is what band-vs-score
consistency checking is. Honest limit: corrupt recordings are
surfaced, not auto-repaired or re-queued; no operator repair
tooling or alerting yet, and detail-JSON band/score are not yet
cross-checked against the columns.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 2 + detail/provenance tamper; suite 244
Eighth disjoint systematic Chapman sample, offset 2 from the
deduplicated universe (n=300, hash mismatches 0;
reports/external-chapman-offset2.json): AFIB n=6, 4 high / 1 low /
1 unreadable - a second missed-low AFIB, counted not hidden;
SR-only 40 low / 2 unreadable / 0 high; flutter 72.9% of scored
high; OTHER_noSR 3.6% high.
Combined n=2439, 2439 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=84,
64 high / 5 borderline / 2 low / 13 unreadable - coverage 84.5%
Wilson [0.753,0.907] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 64/71 Wilson [0.810,0.951], high-or-borderline 69/71
[0.903,0.992], missed-low 2. SR-only n=323: 306 low /
4 borderline / 13 unreadable / 0 high, specificity 310/310
Wilson [0.988,1.0], AUC AFIB vs SR-only scored 0.9996 (small-n
AFIB, not certainty). Flutter n=427: 75.0% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=1489: 4.8% high. Subgroups combined: AFIB scored
>=65 48/53 high, <65 16/18, female 25/29, male 39/42; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe detail/provenance copies verified live on a real
AFib trace (A00004, high 0.792): detail JSON is a second copy of
band/score/thresholds and is what idempotent replay reads -
tampering detail alone (band high->low, afib_score->0.01,
thresholds_locked high->0.99) verified 'clean' and replay returned
the forged low/0.01 result; corrupt detail JSON also verified
clean and crashed replay with JSONDecodeError; editing
inference_provenance alone (band->low) verified clean, so the
registry that proves what ran could be rewritten undetected.
Fix: verifier cross-checks detail band/afib_score/quality_score
against the columns and thresholds_locked against the locked
protocol (unparseable/non-dict detail is corrupt), and provenance
band/scores/thresholds against the recording and protocol
(corrupt_provenance_band_score_thresholds). Regression test
test_detail_and_provenance_tamper_not_verified_clean added; the
prior corrupt-recording test now restores the exact score, since
approximate restores no longer verify clean. Suite 244.
Research check: FDA data-integrity guidance (ALCOA, Dec 2018) -
data must be complete, consistent and accurate, copies must be
true copies preserving content and meaning; redundant copies of
the same result that disagree are a data-integrity failure, not a
display detail. Honest limit: disagreement is surfaced, not
auto-repaired; no operator repair tooling or alerting yet, and an
attacker editing all copies consistently is only caught by the
audit chain / waveform hash, not by copy agreement.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 3 + replay integrity; suite 245
Ninth disjoint systematic Chapman sample, offset 3 from the
deduplicated universe (n=299, hash mismatches 0;
reports/external-chapman-offset3.json): AFIB n=12, 9 high / 1 low /
2 unreadable - a third missed-low AFIB, counted not hidden;
SR-only 33 low / 2 borderline / 3 unreadable / 0 high; flutter
66.7% of scored high; OTHER_noSR 5.6% high.
Combined n=2738, 2738 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=96,
73 high / 5 borderline / 3 low / 15 unreadable - coverage 84.4%
Wilson [0.758,0.903] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 73/81 Wilson [0.817,0.949], high-or-borderline 78/81
[0.897,0.987], missed-low 3. SR-only n=361: 339 low /
6 borderline / 16 unreadable / 0 high, specificity 345/345
Wilson [0.989,1.0], AUC AFIB vs SR-only scored 0.998 (small-n
AFIB, not certainty). Flutter n=484: 74.1% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=1661: 4.9% high. Subgroups combined: AFIB scored
>=65 55/61 high, <65 18/20, female 28/32, male 45/49; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial follow-through on the previous batch: the verifier
flagged tampered detail JSON, but idempotent replay still read
detail alone - replay returned the forged low/0.01 result for a
stored high recording and crashed with JSONDecodeError on corrupt
detail (verified live on real A00004). Fix in agent/core.py:
replay cross-checks detail band/afib_score/quality_score against
the recording columns and thresholds_locked against the locked
protocol; any disagreement or unparseable/non-dict detail raises
InputError (fail closed, integrity review) and the column state
wins over any detail state. Regression test
test_idempotent_replay_refuses_tampered_detail added; clean replay
still returns high. Suite 245.
Research check: idempotency practice - a replay must receive the
same stored outcome as the original attempt; a stored copy that
disagrees with the authoritative record is not a replayable
outcome, and returning it would let the caller believe a
screening result that never happened. Honest limit: replay now
refuses, but there is still no operator repair tooling/alerting,
and an attacker editing all copies consistently is only caught by
audit chain / waveform hash.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 4 + outcome attribution; suite 246
Tenth disjoint systematic Chapman sample, offset 4 from the
deduplicated universe (n=299, hash mismatches 0;
reports/external-chapman-offset4.json): AFIB n=14, 10 high /
4 unreadable / 0 low (coverage 71.4% this sample); SR-only 41 low /
0 high; flutter 77.8% of scored high; OTHER_noSR 6.0% high.
Combined n=3037, 3037 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=110,
83 high / 5 borderline / 3 low / 19 unreadable - coverage 82.7%
Wilson [0.746,0.887] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 83/91 Wilson [0.836,0.955], high-or-borderline 88/91
[0.908,0.989], missed-low 3. SR-only n=402: 380 low /
6 borderline / 16 unreadable / 0 high, specificity 386/386
Wilson [0.990,1.0], AUC AFIB vs SR-only scored 0.998 (small-n
AFIB, not certainty). Flutter n=536: 74.4% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=1836: 5.0% high. Subgroups combined: AFIB scored
>=65 64/70 high, <65 19/21, female 33/37, male 50/54; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe clinician-outcome copies verified live on a real
AFib trace: a garbage outcomes label ('banana', no history)
verified 'clean', cleared undecided_high_band, and diluted stats
PPV as a decided non-confirmed case; a forged afib_confirmed row
with no append-only history passed the referral gate and could
close clinician-review tasks - a diagnosis no clinician made.
Fix: core.attributable_outcome requires a valid label whose latest
outcome_history entry agrees; referral gate, review-task closure
and decision idempotent-replay all use it (a real decision repairs
a forged row instead of replaying it, without duplicating open
downstream tasks); stats/disagreement exclude corrupt labels from
denominators and count them visibly as corrupt_outcomes_excluded;
integrity flags corrupt_outcome_label_or_history (history without
a current outcome stays legitimate after governed reopen).
Regression test test_corrupt_or_forged_outcome_not_decided_or_referable
added. Suite 246.
Research check: FDA data-integrity guidance (ALCOA, Dec 2018) -
records must be attributable to a person and consistent; a current
decision that its own append-only history cannot attribute is not
an examinable clinical record. Honest limit: actor strings remain
caller-asserted with no clinic identity/SSO yet, and an attacker
editing outcome + history + audit consistently is only caught by
the audit hash chain, not copy agreement.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 5 + corrupt task state/kind; suite 247
Eleventh disjoint systematic Chapman sample, offset 5 from the
deduplicated universe (n=299, hash mismatches 0;
reports/external-chapman-offset5.json): AFIB n=17, 15 high / 1 low /
1 unreadable (coverage 94.1% this sample) - a fourth missed-low
AFIB, counted not hidden; SR-only 41 low / 0 high; flutter 73.5% of
scored high; OTHER_noSR 3.8% high.
Combined n=3336, 3336 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=127,
98 high / 5 borderline / 4 low / 20 unreadable - coverage 84.2%
Wilson [0.769,0.896] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 98/107 Wilson [0.848,0.955], high-or-borderline 103/107
[0.908,0.985], missed-low 4. SR-only n=443: 421 low /
6 borderline / 16 unreadable / 0 high, specificity 427/427
Wilson [0.991,1.0], AUC AFIB vs SR-only scored 0.998 (small-n
AFIB, not certainty). Flutter n=590: 74.3% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=2005: 4.9% high. Subgroups combined: AFIB scored
>=65 73/79 high, <65 25/28, female 39/43, male 59/64; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe task copies verified live on a real AFib trace:
a clinician_confirm task with corrupt state ('weird_state'/NULL)
vanished from queue and sweep (both filter state='open'), counted
as zero open tasks in unresolved findings, and verified 'clean' -
open clinician work invisible. Renaming the kind to garbage made
it freely completable, bypassing the recorded-decision
requirement. Fix: core.TASK_KINDS/TASK_STATES whitelists; queue
surfaces unknown-state tasks flagged state_corrupt/kind_corrupt;
sweep surfaces them in corrupt_state_tasks without escalating
(unknown state is not done and not safely escalatable); unresolved
counts them as open work; complete_task refuses unknown kind;
integrity flags corrupt_task_state_or_kind. Regression test
test_corrupt_task_state_or_kind_not_invisible_or_closable added.
Suite 247. (First sweep patch had an SQL precedence bug leaking
another tenant's escalation; existing tenant-scope test caught it,
fixed before commit.)
Research check: closed-loop work-queue practice - every actionable
item needs a visible owner, status, due time and escalation path,
and exceptions must surface rather than vanish from the queue; a
task whose status or type cannot be read is an exception, not
completed work. Honest limit: corrupt tasks are surfaced, not
auto-repaired; no operator repair tooling, named-owner roster, or
alerting yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 6 + corrupt notification state/channel; suite 248
Twelfth disjoint systematic Chapman sample, offset 6 from the
deduplicated universe (n=299, hash mismatches 0;
reports/external-chapman-offset6.json): AFIB n=14, 12 high /
1 borderline / 1 unreadable / 0 low (coverage 92.9% this sample);
SR-only 42 low / 1 borderline / 1 unreadable / 0 high; flutter
79.6% of scored high; OTHER_noSR 7.3% high.
Combined n=3635, 3635 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=141,
110 high / 6 borderline / 4 low / 21 unreadable - coverage 85.1%
Wilson [0.783,0.901] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain); scored sensitivity
high 110/120 Wilson [0.853,0.954], high-or-borderline 116/120
[0.917,0.987], missed-low 4. SR-only n=487: 463 low /
7 borderline / 17 unreadable / 0 high, specificity 470/470
Wilson [0.992,1.0], AUC AFIB vs SR-only scored 0.999 (small-n
AFIB, not certainty). Flutter n=643: 74.7% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=2177: 5.1% high. Subgroups combined: AFIB scored
>=65 78/84 high, <65 32/36, female 41/45, male 69/75; SR-only
0 high in every subgroup - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe notification copies verified live: a queued
notification with corrupt state ('weird_state') vanished from
dispatch (known-state filter), verified 'clean', survived consent
withdrawal (cancellation filtered known states only), and a late
failure report resurrected it to failed_retry_pending - outreach
neither sent, cancelled, nor visible, revivable after withdrawal.
Fix: core.NOTIFICATION_STATES/NOTIFICATION_TERMINAL/
NOTIFICATION_CHANNELS whitelists; dispatch surfaces
corrupt_notifications and never sends them; consent withdrawal
(in set_consent and dispatch) cancels unknown state as
non-terminal; notification_failed refuses unknown state instead
of resurrecting it; integrity flags
corrupt_notification_state_or_channel. Regression test
test_corrupt_notification_state_not_invisible_or_resurrectable
added. Suite 248.
Research check: transactional-outbox practice - delivery is
at-least-once, permanent failures are parked visibly with reason
(dead-letter), and in-flight state must stay visible; a message
whose state cannot be read is an exception to surface, not a row
to skip or revive. Honest limit: corrupt notifications are
surfaced, not auto-repaired; no DLQ alerting/replay tooling or
provider idempotency key yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 8 + corrupt job state/kind; suite 249
Report anomaly: offset 7 from the deduplicated universe overlapped
8 records already in the pre-dedupe samples; combine correctly
refused it, offset 7 was discarded, and offset 8 (verified disjoint
against all prior samples before scoring) was drawn instead. The
combined file's stale sampling string (still claiming ten samples,
offsets 1-4) was also corrected.
Thirteenth disjoint systematic Chapman sample, offset 8 (n=299,
hash mismatches 0; reports/external-chapman-offset8.json): AFIB
n=12, 6 high / 2 borderline / 1 low / 3 unreadable (coverage 75.0%
this sample, a fifth missed-low counted not hidden); SR-only
38 low / 1 unreadable / 0 high; flutter 71.1% of scored high;
OTHER_noSR 3.9% high.
Combined n=3934, 3934 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=153,
116 high / 8 borderline / 5 low / 24 unreadable - coverage 84.3%
Wilson [0.777,0.892] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 116/129 Wilson [0.835,0.940], high-or-borderline 124/129
[0.913,0.983], missed-low 5. SR-only n=526: 501 low / 7 borderline
/ 18 unreadable / 0 high, specificity 508/508 Wilson [0.993,1.0],
AUC AFIB vs SR-only scored 0.999 (small-n AFIB, not certainty).
Flutter n=695: 74.5% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=2361: 5.0% high.
Subgroups combined: AFIB scored >=65 83/91 high, <65 33/38,
female 44/49, male 72/80; SR-only 0 high in every subgroup -
still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe job copies verified live on a real AFib trace:
a job with corrupt state ('weird_state') never ran (worker claims
only pending/stale-running), sync_status misreported it as
uploaded_unconfirmed, integrity verified 'clean', and its full
waveform payload was retained indefinitely - a recording neither
processed, failed, nor visible as an exception. Unknown kind
would have been executed as an ingest.
Fix: core.JOB_KINDS/JOB_STATES whitelists; sync_status surfaces
corrupt_jobs and never labels them uploaded_unconfirmed; worker
refuses unknown kind (bounded dead-letter, payload cleared, no
recording created); integrity flags corrupt_job_state_or_kind.
Regression test
test_corrupt_job_state_or_kind_not_invisible_or_executed added.
Suite 249.
Research check: dead-letter/poison-message practice - deterministic
failures are quarantined visibly with context after a bounded
budget, never silently dropped or left indistinguishable from
in-flight work; a DLQ nobody watches is slower data loss. Honest
limit: corrupt jobs are surfaced, not auto-repaired; no DLQ
alerting/replay tooling or provider idempotency key yet.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 9 + corrupt recording environment; suite 250
Fourteenth disjoint systematic Chapman sample, offset 9 (n=299,
hash mismatches 0; reports/external-chapman-offset9.json, verified
disjoint against all prior samples before scoring): AFIB n=13,
10 high / 1 borderline / 1 low / 1 unreadable (coverage 92.3% this
sample, a sixth missed-low counted not hidden); SR-only 36 low /
2 unreadable / 0 high; flutter 80.0% of scored high; OTHER_noSR
2.9% high.
Combined n=4233, 4233 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=166,
126 high / 9 borderline / 6 low / 25 unreadable - coverage 84.9%
Wilson [0.787,0.896] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain); scored sensitivity
high 126/141 Wilson [0.832,0.935], high-or-borderline 135/141
[0.910,0.980], missed-low 6. SR-only n=564: 537 low / 7 borderline
/ 20 unreadable / 0 high, specificity 544/544 Wilson [0.993,1.0],
AUC AFIB vs SR-only scored 0.998 (small-n AFIB, not certainty).
Flutter n=745: 74.8% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=2544: 4.8% high.
Subgroups combined: AFIB scored >=65 91/101 high, <65 35/40,
female 53/59, male 73/82; SR-only 0 high in every subgroup -
still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe environment copies verified live on a real AFib
trace: a research recording relabelled 'clinical' in the column
alone (detail copy still 'research') verified 'clean' and entered
the clinician decision pathway - afib_confirmed decision recorded
and referral task created for a research trace. Environment
separation rested on one editable label; unknown environment
('weird') likewise had no verifier check.
Fix: core.recording_environment requires a known environment and
column/detail agreement (legacy NULL column only when detail does
not say otherwise; unparseable detail fails closed); clinician
decision, reopen, governance-hold release and referral creation
all gate on it with rollback, no lock leak. Integrity flags
corrupt_recording_environment. Regression test
test_relabelled_research_recording_cannot_enter_clinical_pathway
added. Suite 250.
Research check: ISO 27001 Annex A 8.31 separation of development,
test and production environments - a test/research action must not
create production records or participant decisions. Honest limit:
Cardia environments are labels in one database, not separate
databases/accounts; an attacker editing both copies consistently
is only caught by audit chain/waveform hash, and queue/stats SQL
still reads the column (decision/referral gates now refuse, the
verifier flags). Separate stores remain a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 10 + corrupt tenant linkage; suite 251
Fifteenth disjoint systematic Chapman sample, offset 10 (n=299,
hash mismatches 0; reports/external-chapman-offset10.json, verified
disjoint against all prior samples before scoring): AFIB n=9,
7 high / 1 borderline / 0 low / 1 unreadable (coverage 88.9% this
sample); SR-only 40 low / 1 borderline / 0 high; flutter 77.8% of
scored high; OTHER_noSR 5.4% high.
Combined n=4532, 4532 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=175,
133 high / 10 borderline / 6 low / 26 unreadable - coverage 85.1%
Wilson [0.791,0.897] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain); scored sensitivity
high 133/149 Wilson [0.833,0.933], high-or-borderline 143/149
[0.915,0.981], missed-low 6. SR-only n=605: 577 low / 8 borderline
/ 20 unreadable / 0 high, specificity 585/585 Wilson [0.994,1.0],
AUC AFIB vs SR-only scored 0.998 (small-n AFIB, not certainty).
Flutter n=795: 75.0% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=2723: 4.9% high.
Subgroups combined: AFIB scored >=65 93/104 high, <65 40/45,
female 55/61, male 78/88; SR-only 0 high in every subgroup -
still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe tenant copies verified live on a real AFib
trace: relabelling a recording's tenant_id to another clinic
alone (patient/tasks still in the owning clinic) verified 'clean'
in both tenants, left the owning clinic's danger queue pointing
at a recording now filed elsewhere with no flag, and still
entered the clinician decision pathway. Tenant isolation rested
on each row's editable label, never on linked rows agreeing.
Fix: core.recording_tenant requires recording/patient tenant
stamps to agree (NULL = legacy default); clinician decision,
reopen, governance-hold release and referral creation all gate
on it with rollback, no lock leak. Queue rows carry a
tenant_corrupt flag when task/patient/recording stamps disagree.
Integrity flags corrupt_tenant_linkage across recordings, tasks,
referrals and notifications. Regression test
test_relabelled_recording_tenant_not_clean_or_decidable added.
Suite 251.
Research check: OWASP tenant-isolation testing (WSTG-ATHZ-06) -
every component handling tenant data must enforce the boundary,
and a check covering the tenant named in the request but not the
objects that request names is a named failure cause. Honest
limit: tenant isolation remains app-level labels in one database
(Postgres RLS not executed); editing every linked stamp
consistently is only caught by audit chain, and queue/stats SQL
still reads the task/recording column (gates now refuse, queue
flags, verifier flags). Separate stores/RLS remain a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 11 + corrupt patient linkage; suite 252
Sixteenth disjoint systematic Chapman sample, offset 11 (n=299,
hash mismatches 0; reports/external-chapman-offset11.json, verified
disjoint against all prior samples before scoring): AFIB n=11,
8 high / 2 borderline / 0 low / 1 unreadable (coverage 90.9% this
sample); SR-only 34 low / 3 unreadable / 0 high; flutter 67.4% of
scored high; OTHER_noSR 7.3% high.
Combined n=4831, 4831 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=186,
141 high / 12 borderline / 6 low / 27 unreadable - coverage 85.5%
Wilson [0.797,0.898] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain); scored sensitivity
high 141/159 Wilson [0.828,0.927], high-or-borderline 153/159
[0.920,0.983], missed-low 6. SR-only n=642: 611 low / 8 borderline
/ 23 unreadable / 0 high, specificity 619/619 Wilson [0.994,1.0],
AUC AFIB vs SR-only scored 0.998 (small-n AFIB, not certainty).
Flutter n=850: 74.5% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=2900: 5.0% high.
Subgroups combined: AFIB scored >=65 99/111 high, <65 42/48,
female 59/65, male 82/94; SR-only 0 high in every subgroup -
still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or the missed lows. Not clinical
validation.
Adversarial probe patient copies verified live on a real AFib
trace: relabelling recordings.patient_id to another patient alone
(tasks still naming the original) verified 'clean', left the queue
showing the original patient unflagged, and a clinician decision +
referral were then created for the wrong patient. Patient identity
rested on each row's editable label, never on their agreement.
Fix: core.recording_patient requires task/referral/idempotency
patient links to agree with the recording; clinician decision,
reopen, governance-hold release, referral creation, task
completion and referral transition all gate on it with rollback,
no lock leak. Queue rows carry a patient_corrupt flag when task
and recording patient links disagree. Integrity flags
corrupt_patient_linkage. Regression test
test_relabelled_recording_patient_not_clean_or_decidable added.
Suite 252.
Research check: Joint Commission National Patient Safety Goal 1 -
use at least two patient identifiers when providing care, to
reliably identify the individual and match the service to that
individual; wrong-patient EHR attribution is a named failure mode.
Honest limit: Cardia has no second identifier check at the point
of care (no wristband/barcode/DOB confirmation in the workflow);
agreement of stored copies cannot prove the recording was taken
from the named patient in the first place. Point-of-care identity
verification remains a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 12 + forged model/lead identity; suite 253
Seventeenth disjoint systematic Chapman sample, offset 12 (n=299,
hash mismatches 0; reports/external-chapman-offset12.json, verified
disjoint against all prior samples before scoring): AFIB n=13,
7 high / 0 borderline / 1 low / 5 unreadable (coverage 61.5% this
sample, a seventh missed-low); SR-only 38 low / 1 unreadable /
1 high - the first SR-only high in Chapman, counted not hidden;
flutter 83.3% of scored high; OTHER_noSR 4.2% high.
Combined n=5130, 5130 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=199,
148 high / 12 borderline / 7 low / 32 unreadable - coverage 83.9%
Wilson [0.782,0.884] remains the clear weakness (quality gate
rejects ~1 in 6 AFIB in this 10s/500Hz domain); scored sensitivity
high 148/167 Wilson [0.829,0.926], high-or-borderline 160/167
[0.916,0.980], missed-low 7. SR-only n=682: 649 low / 8 borderline
/ 24 unreadable / 1 high, specificity 657/658 Wilson [0.991,1.000]
(no longer perfect), AUC AFIB vs SR-only scored 0.998 (small-n
AFIB, not certainty). Flutter n=903: 75.0% of scored high
(clinically reviewable, false positive for an AFib label).
OTHER_noSR n=3074: 5.0% high.
Subgroups combined: AFIB scored >=65 106/119 high, <65 42/48,
female 64/70, male 84/97; SR-only high 1 (<65, male), 0 in
>=65/female subgroups - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage, missed lows, or the SR-only high.
Not clinical validation.
Adversarial probe provenance-identity copies verified live on a
real AFib trace (lead V5): forging recordings.model_version/
protocol_version/lead_config alone (detail JSON + provenance
registry still naming the real model and lead v5) verified
'clean', the danger queue displayed lead_i/forged-v9/9.9, and a
clinician afib_confirmed decision was accepted. Which model and
lead produced a screening result rested on one editable label.
Fix: core.recording_provenance requires column/detail/registry
agreement on model, protocol, lead, fs and n_samples (absent
legacy copy is not a disagreement); clinician decision, reopen,
governance-hold release, referral creation/transition and task
completion all gate on it with rollback. Queue rows carry a
provenance_corrupt flag. Integrity flags
corrupt_provenance_identity. Regression test
test_forged_model_lead_identity_not_clean_or_decidable added.
Suite 253.
Research check: FDA PCCP final guidance (Dec 2024) - model
changes are device modifications needing a pre-authorized change
protocol with traceability mapping each change to its methods,
or a new submission; a result whose model/protocol version
cannot be proved cannot be tied to any authorized version.
Single-lead AF screening literature likewise reports specificity
below 100% with false positives in sinus rhythm, consistent
with the first SR-only high here rather than the earlier
perfect run. Honest limit: agreement of stored copies cannot
prove the named model actually ran; editing every copy
consistently is only caught by audit chain/model hashes, and
signed releases/verified deployment remain a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch external Chapman offset 13 + forged provenance model hashes; suite 254
Eighteenth disjoint systematic Chapman sample, offset 13 (n=299,
hash mismatches 0; reports/external-chapman-offset13.json, verified
disjoint against all prior samples before scoring): AFIB n=10,
10 high / 0 borderline / 0 low / 0 unreadable (coverage 100% this
sample); SR-only 40 low / 0 high; flutter 71.7% of scored high;
OTHER_noSR 6.8% high.
Combined n=5429, 5429 unique, 0 overlap
(reports/external-chapman-results-combined.json): AFIB n=209,
158 high / 12 borderline / 7 low / 32 unreadable - coverage 84.7%
Wilson [0.792,0.889] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain); scored sensitivity
high 158/177 Wilson [0.838,0.930], high-or-borderline 170/177
[0.921,0.981], missed-low 7. SR-only n=722: 689 low / 8 borderline
/ 24 unreadable / 1 high, specificity 697/698 Wilson [0.992,1.000],
AUC AFIB vs SR-only scored 0.998 (small-n AFIB, not certainty).
Flutter n=955: 74.8% of scored high (clinically reviewable, false
positive for an AFib label). OTHER_noSR n=3250: 5.1% high.
Subgroups combined: AFIB scored >=65 113/126 high, <65 45/51,
female 67/73, male 91/104; SR-only high 1 (<65, male), 0 in
>=65/female subgroups - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, known label errata,
site mix, systematic sample not full database. Thresholds NOT
changed to chase coverage or missed lows.
Not clinical validation.
Adversarial probe provenance model hashes (real AFib trace): the
model version encodes the AFib model digest prefix, but forging
inference_provenance quality/afib model hashes alone verified
'clean' and a clinician decision was accepted - the registry that
proves which model ran could name a model that never existed.
Fix: core.model_hash_corrupt requires well-formed 64-hex hashes
and AFib-hash agreement with the model-version digest prefix
(absent legacy hashes and historical hashes differing from today's
models are not flagged); recording_provenance gate, queue
provenance_corrupt flag, and integrity corrupt_provenance_identity
all enforce it. Regression test
test_forged_provenance_model_hash_not_clean_or_decidable added.
Suite 254.
Research check: FDA PCCP final guidance (Dec 2024, reissued
Aug 2025) - model modifications need a pre-authorized change
protocol with traceability mapping each change to its methods, or
a new submission; a result whose recorded model hash cannot be
tied to its named model version cannot be tied to any authorized
version. Honest limit: hash/version agreement cannot prove the
named model actually ran; editing every copy consistently is only
caught by audit chain/model-file hashes, and signed
releases/verified deployment remain a pilot gate.
Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Chapman offset14 combined + swapped waveform (2026-12-31 ~05:15 Dubai)
Nineteenth disjoint systematic sample, offset 14 (verified disjoint,
hash mismatches 0): AFIB n=11 (10 high/1 unreadable/0 low), SR-only
37 low/1 borderline/0 high, flutter 81.8% of scored high.
Combined n=5,728 unique, 0 overlap: AFIB n=220, 168 high/12
borderline/7 low/33 unreadable, coverage 85.0% Wilson [0.797,0.891]
remains the clear weakness (quality gate rejects ~1 in 7 AFIB in
this 10s/500Hz domain), scored sensitivity high 168/187
[0.847,0.934], high-or-borderline 180/187 [0.925,0.982],
missed-low 7. SR-only n=760 specificity 735/736 [0.992,1.000],
AUC 0.998. Flutter 75.2% of scored high; OTHER_noSR 5.1% high.
Subgroups AFIB scored >=65 122/135 high, <65 46/52, female
74/80, male 94/107; SR-only high 1 (<65 male). Caveats unchanged:
10s below >=30s preferred, label errata, systematic sample.
Thresholds NOT changed.

Adversarial: swapping the stored waveform for a normal trace and
fixing waveforms.sha256 alone verified clean, queue unflagged,
clinician decision accepted on a trace that never produced the
high result (provenance input_sha256 is over float64+fs/env/lead
and cannot verify the float32 stored trace). Waveform hash is now
three copies (waveforms.sha256, detail waveform_sha256,
provenance waveform_sha256, incl. held + governance-release
paths; legacy absent copy not a disagreement): recording_provenance
gate, queue provenance_corrupt flag, integrity
corrupt_provenance_identity. Regression test
test_swapped_waveform_not_clean_or_decidable. Research: ALCOA+
original/true-copy — source data must be the original record or a
verified exact copy; a result whose source trace cannot be proved
is not reconstructable. Honest limit: editing all copies
consistently is only caught by audit chain; signed releases /
WORM source storage remain a pilot gate.
Suite 255 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Chapman offset15 combined + backdated recording (2026-12-31 ~05:25 Dubai)
Twentieth disjoint systematic sample, offset 15 (combine asserted
uniqueness, hash mismatches 0): AFIB scored 12, 11 high/1 low (an
eighth missed-low, counted), SR-only 39 low/1 unreadable/0 high.
Combined n=6,027 unique, 0 overlap: AFIB n=234, 179 high/12
borderline/8 low/35 unreadable, coverage 85.0% Wilson
[0.799,0.890] remains the clear weakness, scored sensitivity high
179/199 [0.850,0.934], high-or-borderline 191/199 [0.923,0.980],
missed-low 8. SR-only specificity 774/775 [0.993,1.000], AUC
0.998. Flutter 74.9% of scored high; OTHER_noSR 5.2% high.
Subgroups AFIB scored >=65 131/144, <65 48/55, female 76/83,
male 103/116. Caveats unchanged; thresholds NOT changed.

Adversarial: backdating recordings.created by a year verified
clean, queue unflagged, decidable — and created drives retention
eligibility and unresolved age. created now cross-checked
against the recording's earliest audit timestamp (>600s
disagreement corrupt; absent legacy audit not flagged):
recording_provenance gate, queue provenance_corrupt, integrity
corrupt_provenance_identity. Regression test
test_backdated_recording_not_clean_or_decidable. Research:
ALCOA+ contemporaneous — records must be created at the time of
the activity; a date its own audit trail contradicts is not
contemporaneous evidence. Honest limit: host clock itself is
trusted; no trusted-time source, and editing created+audit
consistently is only caught by the audit hash chain.
Suite 256 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Chapman offset16 combined + forged waveform fs / HR (2026-12-31 ~05:35 Dubai)
Twenty-first disjoint systematic sample, offset 16 (combine
asserted uniqueness, hash mismatches 0): AFIB n=12 (9 high/
3 unreadable/0 low, coverage 75.0% this sample), SR-only
44 low/1 unreadable/0 high, flutter 83.7% of scored high.
Combined n=6,326 unique, 0 overlap: AFIB n=246, 188 high/
12 borderline/8 low/38 unreadable, coverage 84.6% Wilson
[0.795,0.885] remains the clear weakness (quality gate rejects
~1 in 6-7 AFIB in this 10s/500Hz domain), scored sensitivity
high 188/208 [0.856,0.937], high-or-borderline 200/208
[0.926,0.980], missed-low 8. SR-only specificity 818/819
[0.993,1.000], AUC 0.998. Flutter 75.3% of scored high;
OTHER_noSR 5.2% high. Subgroups AFIB scored >=65 138/151,
<65 50/57, female 79/86, male 109/122; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: forging waveforms.fs alone (300->150) verified
clean, queue unflagged, decidable - get_waveform renders the
clinician trace at that fs, so review would run at half speed
and every interval would read double. Forging recordings.hr
alone also verified clean while detail heart_rate_bpm still
showed the real rate. waveforms.fs must now agree with
recordings.fs (recording_provenance gate, queue
provenance_corrupt, integrity corrupt_provenance_identity,
and get_waveform fails closed); hr copies must agree within
rounding (absent legacy/held copy is not a disagreement).
Regression test test_forged_waveform_fs_or_hr_not_clean_or_decidable.
Research: ECG time scale (paper speed / sampling rate) must be
verified before interpretation - a wrong time base makes every
rate and interval measurement wrong by that factor. Honest
limit: copy agreement cannot prove the device truly sampled at
the recorded fs; device attestation remains a pilot gate.
Suite 257 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Chapman offset17 combined + forged urgent symptoms (2026-12-31 ~05:45 Dubai)
Twenty-second disjoint systematic sample, offset 17 (combine
asserted uniqueness, hash mismatches 0; first fetch attempt hit a
remote disconnect, retry completed from cache): AFIB n=12
(11 high/1 unreadable/0 low, coverage 91.7% this sample),
SR-only 32 low/1 unreadable/0 high, flutter 73.3% of scored
high, OTHER_noSR 5.8% high.
Combined n=6,625 unique, 0 overlap: AFIB n=258, 199 high/
12 borderline/8 low/39 unreadable, coverage 84.9% Wilson
[0.800,0.887] remains the clear weakness (quality gate rejects
~1 in 6-7 AFIB in this 10s/500Hz domain), scored sensitivity
high 199/219 [0.863,0.940], high-or-borderline 211/219
[0.930,0.981], missed-low 8. SR-only specificity 850/851
[0.993,1.000], AUC 0.998. Flutter 75.2% of scored high;
OTHER_noSR 5.2% high. Subgroups AFIB scored >=65 145/158,
<65 54/61, female 82/89, male 117/130; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: urgent symptoms lived only in recordings.symptoms.
Forging syncope away to {} on a real AFib trace verified clean,
queue unflagged, decidable - the recorded reason for same-day
escalation erased by one edit (verified live). Clinical ingest
now writes symptoms as two copies (column + detail JSON, incl.
merge on idempotent replay, corrupt detail never overwritten);
copies must agree and be well-formed (known keys, boolean/null)
in the recording_provenance gate, queue provenance_corrupt
flag, and integrity corrupt_provenance_identity. Absent copy
(legacy/core-only ingest) is not a disagreement. Regression
test test_forged_symptoms_not_clean_or_decidable. Research:
red-flag presenting symptoms (syncope, chest pain, severe
breathlessness) drive escalation and disposition independent of
the ECG result, and record amendments must preserve the
original entry with an audit trail - a symptom history that
silently becomes "no symptoms" is exactly the alteration that
must surface. Honest limit: copy agreement cannot prove the
symptoms were truly reported; editing both copies consistently
is only caught by the audit hash chain / urgent-task detail,
and pre-fix legacy rows have only the column copy.
Suite 258 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch: Chapman offset18 + forged consent (suite 259)

External Chapman expansion (PhysioNet ecg-arrhythmia 1.0.0,
lead I, 500 Hz, 10 s): twenty-third disjoint systematic
sample, offset 18 (combine asserted uniqueness, hash
mismatches 0): AFIB n=10 (9 high/1 borderline/0 low/0
unreadable, coverage 100% this sample); SR-only 35 low/0
high; flutter 66.7% of scored high; OTHER_noSR 2.9% high.
Combined n=6,924 unique, 0 overlap: AFIB n=268, 208 high/
13 borderline/8 low/39 unreadable, coverage 85.5% Wilson
[0.807,0.892] remains the clear weakness (quality gate
rejects ~1 in 7 AFIB in this 10s/500Hz domain), scored
sensitivity high 208/229 [0.864,0.939], high-or-borderline
221/229 [0.933,0.982], missed-low 8. SR-only specificity
885/886 [0.994,1.000], AUC 0.9985. Flutter 74.8% of scored
high; OTHER_noSR 5.1% high. Subgroups AFIB scored >=65
150/164, <65 58/65, female 84/92, male 124/137; SR-only
high 1 (<65 male) - still too small for fairness claims.
Caveats unchanged: 10s below >=30s preferred, label errata,
systematic sample not full database. Thresholds NOT changed
to chase coverage or missed lows. Not clinical validation.

Adversarial: consent lived only in patients.consent_status.
Forging withdrawn->granted in the row alone on a real AFib
trace verified clean, scored high and authorised outreach,
while the audit trail still recorded the withdrawal nobody
re-granted (verified live). Consent is now two copies from
patient creation (row + consent_* audit with form version;
deletion tombstone writes consent_withdrawn so copies agree);
core.consent_corrupt requires row/latest-audit agreement on
status and version (absent legacy audit copy is not a
disagreement). Governance hold (ingest + release), notification
queueing and dispatch recheck all refuse unprovable consent;
integrity flags corrupt_consent_status. A named set_consent
repairs by writing a new agreeing audit. Regression test
test_forged_consent_granted_not_clean_scored_or_notified.
Research: Kenya DPA 2019 s.32(1) - the controller/processor
bears the burden of proof for establishing consent for a
specified purpose, and s.32(2) withdrawal at any time; a
status label whose own audit trail contradicts it does not
discharge that burden. Honest limit: copy agreement cannot
prove consent was truly given (creation-time grant is
caller-asserted, actor strings unauthenticated, no clinic
identity/SSO or signed consent artefact yet); editing row
and audit consistently is only caught by the audit hash chain.
Suite 259 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch: Chapman offset19 discarded, offset20 + forged task kind/due (suite 260)

Report anomaly: offset 19 (drawn, n=299) overlapped the combined
samples by 8 records - the combine script correctly refused it,
same failure as offset 7 (pre-dedupe samples in the combined set).
Offset 19 discarded, file removed; offset 20 verified disjoint
against all prior samples BEFORE scoring (overlap 0), then scored.
External Chapman expansion (PhysioNet ecg-arrhythmia 1.0.0,
lead I, 500 Hz, 10 s): twenty-fourth disjoint systematic sample,
offset 20, n=299, hash mismatches 0: AFIB n=12 (11 high/1 low/
0 unreadable, coverage 100% this sample - a ninth missed-low,
counted not hidden); SR-only 37 low/2 unreadable/0 high;
flutter 79.6% of scored high; OTHER_noSR 4.1% high.
Combined n=7,223 unique, 0 overlap: AFIB n=280, 219 high/
13 borderline/9 low/39 unreadable, coverage 86.1% Wilson
[0.815,0.896] remains the clear weakness (quality gate rejects
~1 in 7 AFIB in this 10s/500Hz domain), scored sensitivity high
219/241 [0.866,0.939], high-or-borderline 232/241
[0.931,0.980], missed-low 9. SR-only specificity 922/923
[0.994,1.000], AUC 0.9985. Flutter 75.0% of scored high;
OTHER_noSR 5.1% high. Subgroups AFIB scored >=65 157/172,
<65 62/69, female 89/97, male 130/144; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: renaming a clinician_confirm task to another VALID
kind (rerecord) and pushing due a year out verified 'clean',
queue unflagged, never escalated in sweep, and completed with
no clinician decision (verified live on a real AFib trace): the
kind whitelist only caught garbage kinds and due had no second
copy. The task_created audit already recorded kind; it now
records due too (neither is ever legitimately updated), and
core.task_creation_corrupt requires row/audit agreement -
enforced in queue kind/due flags, sweep (surfaced in
corrupt_due_tasks, never escalated on a forged due),
complete_task (refused), and integrity
corrupt_task_state_or_kind. Legacy audit detail without due, or
no audit copy, is not a disagreement. Three existing tests that
simulated overdue by rewriting due now simulate it honestly via
sweep(now=...). Regression test
test_forged_task_kind_and_due_not_clean_escalated_or_completable.
Research: closed-loop clinical task practice - every actionable
item is owned, due-dated, escalated when overdue and closed
with an audit trail; a task whose type or due date can be
quietly rewritten is neither escalatable nor closable on its
original terms. Honest limit: copy agreement cannot prove the
task was created for the right reason; editing row and audit
consistently is only caught by the audit hash chain, and no
named-owner roster or operator repair tooling exists yet.
Suite 260 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Batch: Chapman offset21 + forged task priority/tier (suite 261)

External Chapman expansion (PhysioNet ecg-arrhythmia 1.0.0,
lead I, 500 Hz, 10 s): twenty-fifth disjoint systematic sample,
offset 21 (verified disjoint before scoring, overlap 0), n=299,
hash mismatches 0: AFIB n=13 (9 high/2 borderline/2 unreadable/
0 low, coverage 84.6% this sample); SR-only 37 low/1 borderline/
1 unreadable/0 high; flutter 81.8% of scored high; OTHER_noSR
6.2% high.
Combined n=7,522 unique, 0 overlap: AFIB n=293, 228 high/
15 borderline/9 low/41 unreadable, coverage 86.0% Wilson
[0.816,0.895] remains the clear weakness (quality gate rejects
~1 in 7 AFIB in this 10s/500Hz domain), scored sensitivity high
228/252 [0.862,0.935], high-or-borderline 243/252
[0.934,0.981], missed-low 9. SR-only specificity 960/961
[0.994,1.000], AUC 0.9985. Flutter 75.3% of scored high;
OTHER_noSR 5.1% high. Subgroups AFIB scored >=65 166/182,
<65 62/70, female 95/103, male 133/149; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: forging task priority=-100 buried urgent/clinician
tasks at the danger-queue tail and verified 'clean', and
forging escalated_tier=3 would block escalation entirely
(verified live on a real AFib trace with syncope): priority and
tier had no second copy. The task_created audit now records
priority; priority may afterwards change only by the tier bumps
recorded in escalated_overdue audits, and escalated_tier must
equal the highest recorded tier (core.task_escalation).
Queue ordering uses creation+escalation expected priority, so a
forged value can neither bury nor jump the queue, and the row
is flagged priority_corrupt with priority None. complete_task
refuses; integrity flags corrupt_task_state_or_kind; overdue
sweep escalates on audit-truth tier and restores the expected
base (audited), never building on a forged value. Legacy audit
detail without prio is not a disagreement. Regression test
test_forged_task_priority_and_tier_not_clean_buried_or_blocking.
Research: EHR/FHIR task practice - tasks are prioritised by
urgency/clinical rules with owner, due point, escalation on
ageing and recorded final disposition; a priority that can be
quietly rewritten defeats the danger ordering it exists for.
Honest limit: copy agreement cannot prove the original priority
was clinically right; editing row and audits consistently is
only caught by the audit hash chain; no named-owner roster or
operator repair tooling yet.
Suite 261 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

External Chapman offset22 (twenty-sixth disjoint systematic
sample, verified disjoint before scoring, hash mismatches 0):
AFIB n=11 (7 high/2 borderline/2 unreadable/0 low, coverage
81.8% this sample); SR-only 32 low/3 unreadable/0 high;
flutter 80.5% of scored high; OTHER_noSR 2.9% high.
Combined n=7,821 unique, 0 overlap: AFIB n=304, 235 high/
17 borderline/9 low/43 unreadable, coverage 85.9% Wilson
[0.815,0.893] remains the clear weakness (quality gate rejects
~1 in 7 AFIB in this 10s/500Hz domain), scored sensitivity high
235/261 [0.858,0.931], high-or-borderline 252/261
[0.936,0.982], missed-low 9. SR-only specificity 992/993
[0.994,1.000], AUC 0.9986. Flutter 75.5% of scored high;
OTHER_noSR 5.0% high. Subgroups AFIB scored >=65 172/190,
<65 63/71, female 96/106, male 139/155; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: forging referral state pending->completed,
destination redirected and due pushed a year out in the row
alone verified 'clean', vanished from overdue tracking, and
allowed a second active referral for the same recording
(verified live on a real AFib trace): state/destination/due
rested on one editable row while history and audit still
recorded pending at the original destination. Referral row
must now agree with its history (latest entry) and audit
copies (creation due + destination hash, latest referral_*
action) via core.referral_corrupt; creation audit records
due/dest_sha256 (legacy plain-destination copy still honoured,
absent audit copy is not a disagreement). referral_overdue
surfaces corrupt referrals flagged referral_corrupt in any
state, create_referral treats a corrupt referral as an active
blocker, referral_transition refuses, integrity flags
corrupt_referral_state_or_due. Decision-flip/reopen
cancellation now appends history + referral_cancelled audit
(core.cancel_referrals) so legitimate cancellation stays in
agreement. Regression test
test_forged_referral_state_destination_due_not_clean_or_duplicable.
Research: closed-loop referral practice (CMS Closing the
Referral Loop; IHI) - every open referral needs a named
owner, current status, destination and dated next action,
tracked until a known closure, never closed on silence; a
status/destination/due that can be quietly rewritten defeats
that tracking. Honest limit: copy agreement cannot prove the
referral was truly sent/received; editing row, history and
audit consistently is only caught by the audit hash chain; no
external specialist system, named-owner roster or operator
repair tooling yet.
Suite 262 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

External Chapman offset23 (twenty-seventh disjoint systematic
sample, verified disjoint before scoring, hash mismatches 0):
AFIB n=14 (12 high/2 borderline/0 unreadable/0 low, coverage
100% this sample); SR-only 39 low/1 unreadable/0 high;
flutter 81.4% of scored high; OTHER_noSR 5.4% high.
Combined n=8,120 unique, 0 overlap: AFIB n=318, 247 high/
19 borderline/9 low/43 unreadable, coverage 86.5% Wilson
[0.823,0.898] remains the clear weakness (quality gate rejects
~1 in 7 AFIB in this 10s/500Hz domain), scored sensitivity high
247/275 [0.857,0.929], high-or-borderline 266/275
[0.939,0.983], missed-low 9. SR-only specificity 1031/1032
[0.995,1.000], AUC 0.9986. Flutter 75.7% of scored high;
OTHER_noSR 5.0% high. Subgroups AFIB scored >=65 182/202,
<65 65/73, female 104/115, male 143/160; SR-only high 1
(<65 male) - still too small for fairness claims. Caveats
unchanged: 10s below >=30s preferred, label errata, systematic
sample not full database. Thresholds NOT changed to chase
coverage or missed lows. Not clinical validation.

Adversarial: forging patient demographics age 78->40, sex
female->male and risk factors (hypertension/diabetes/prior
stroke) to empty in the patient row alone verified 'clean',
queue unflagged, and a clinician afib_confirmed decision was
accepted (verified live on a real AFib trace): eligibility,
CHA2DS2-VA (age>=75 +2, hypertension/diabetes +1 each, prior
stroke +2; ESC 2024) and queue priority rested on one editable
row, and no legitimate demographics-update path exists.
Demographics are now two copies from creation: row + SHA256
hash (no PHI values) in the patient_added audit detail.
core.patient_demographics_corrupt enforces agreement in the
governance hold (new screening held, never scored on forged
age/risk), the recording_provenance gate (decision/reopen/
referral/task paths refuse), queue demographics_corrupt flag,
and integrity corrupt_patient_demographics. Governed deletion
tombstone must stay scrubbed and verifies clean; the same
regression exposed integrity crashing (no such column:
tenant_id) when the bare jobs table was created by the deletion
path before jobs._ensure - verifier now scopes jobs only when
the column exists. Regression test
test_forged_patient_demographics_not_clean_scored_or_decidable.
Research: ESC 2024 CHA2DS2-VA components/thresholds above;
medical-record amendment practice - corrections preserve the
original entry with author/date/reason in an audit trail, never
silent overwrite. Honest limit: hash agreement cannot prove
demographics were correct at creation, and there is still no
named audited correction workflow for a genuine demographics
error - that workflow is a pilot gate, not a silent edit.
Suite 263 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

External Chapman offset24 (twenty-eighth disjoint systematic
sample, combine asserted uniqueness, hash mismatches 0):
AFIB n=7 (7 high/0 unreadable/0 low, coverage 100% this sample);
SR-only 31 low/1 borderline/2 unreadable/0 high; flutter 76.2%
of scored high; OTHER_noSR 2.8% high. This sample hit a genuine
published header erratum: JS23074 (hash-verified) merges the
record line with the lead-I signal line and mistypes the record
name, so wfdb refused it and the whole sample crashed. Eval now
falls back to direct .mat parsing (val/gain, byte-identical to
wfdb p_signal on a neighbouring well-formed record, fs/gain/lead
asserted from header tokens) and flags the row header_erratum;
combined file lists header_errata paths. Never silently repaired.
Combined n=8,419 unique, 0 overlap: AFIB n=325, 254 high/
19 borderline/9 low/43 unreadable, coverage 86.8% Wilson
[0.827,0.900] remains the clear weakness (quality gate rejects
~1 in 7-8 AFIB in this 10s/500Hz domain), scored sensitivity high
254/282 [0.860,0.930], high-or-borderline 273/282 [0.941,0.983],
missed-low 9. SR-only specificity 1063/1064 [0.995,1.000], AUC
0.9986. Flutter 75.7% of scored high; OTHER_noSR 4.9% high.
Subgroups AFIB scored >=65 187/207, <65 67/75, female 107/118,
male 147/164; SR-only high 1 (<65 male) - still too small for
fairness claims. Caveats unchanged: 10s below >=30s preferred,
label errata, systematic sample not full database. Thresholds
NOT changed to chase coverage or missed lows. Not clinical
validation.

Adversarial: forging patient name+phone in the row alone
verified 'clean', queue showed the forged name, a result
notification dispatched to the forged number, and a clinician
afib_confirmed decision was accepted (verified live on a real
AFib trace): patient identification and notification destination
rested on one editable row, and no legitimate identity-update
path exists. Name+phone are now two copies from creation: row +
keyed hash (no PHI values) in the patient_added audit detail;
phone_hash must also agree with the stored phone, undecryptable
identity is corrupt. core.patient_identity_corrupt enforces
agreement in the governance hold (new screening held), the
recording_provenance gate (decision/reopen/referral/task paths
refuse), queue identity_corrupt flag, notification queueing
(refused), dispatch (never sent to a forged destination, left
queued and visible), and integrity corrupt_patient_identity.
Governed deletion tombstone must stay scrubbed and verifies
clean. One existing concurrency test that set phone by silent
row edit now creates the patient with the phone honestly.
Regression test
test_forged_patient_identity_not_clean_notified_or_decidable.
Research: Joint Commission NPSG.01.01.01 - at least two patient
identifiers (name, telephone number among acceptable identifiers)
to reliably identify the individual and match the service to
that individual; wrong-patient errors occur at virtually all
stages. Kenya DPA 2019: health data is sensitive personal data
(ss.44-47), processed only on a permitted ground by/under a
health-care provider or professional secrecy (s.46) - disclosure
to a wrong recipient is unlawful processing, not a clerical
detail. Honest limit: hash agreement cannot prove identity was
correct at creation or that the named person holds the phone;
point-of-care two-identifier verification and a named audited
identity-correction workflow remain pilot gates, not silent edits.
Suite 264 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

External Chapman offset26 (twenty-ninth disjoint systematic
sample, verified disjoint before scoring, hash mismatches 0;
offset 25 in the deduplicated universe overlaps the pre-dedupe
samples by 289 records and was not used): AFIB n=6 (4 high/
1 borderline/1 unreadable/0 low, coverage 83.3% this sample);
SR-only 40 low/1 unreadable/0 high; flutter 80.0% of scored
high; OTHER_noSR 5.1% high. Combined n=8,718 unique, 0 overlap:
AFIB n=331, 258 high/20 borderline/9 low/44 unreadable,
coverage 86.7% Wilson [0.826,0.900] remains the clear weakness
(quality gate rejects ~1 in 7-8 AFIB in this 10s/500Hz domain),
scored sensitivity high 258/287 [0.859,0.929],
high-or-borderline 278/287 [0.942,0.983], missed-low 9.
SR-only specificity 1103/1104 [0.995,1.000], AUC 0.9986.
Flutter 75.8% of scored high; OTHER_noSR 5.0% high. Subgroups
AFIB scored >=65 190/211, <65 68/76, female 110/121,
male 148/166; SR-only high 1 (<65 male) - still too small for
fairness claims. Caveats unchanged: 10s below >=30s preferred,
label errata, systematic sample not full database. Thresholds
NOT changed to chase coverage or missed lows. Not clinical
validation.

Adversarial: forging patients.tenant_id clinic-a->clinic-b
before any recording existed verified 'clean' in both clinics,
then a real AFib trace scored high into clinic-b's queue and a
clinician decision was accepted there (verified live): the
patient silently changed clinic because tenant rested on one
editable row, while the patient_added audit was stamped with
the owning tenant at insert. core.patient_tenant_corrupt now
requires row/audit-stamp agreement (NULL = legacy 'default',
absent audit copy is not a disagreement), enforced in the
governance hold (new screening held, never scored into the
wrong clinic), the recording_provenance gate
(decision/reopen/referral/task paths refuse), queue
tenant_corrupt flag, notification queueing (refused) and
dispatch (never sent, left queued and visible), and integrity
corrupt_patient_tenant counted for either tenant named by the
disagreeing copies so neither clinic sees clean. Regression
test test_forged_patient_tenant_not_clean_scored_or_decidable.
Research: OWASP Multi-Tenant Security Cheat Sheet / WSTG
WSTG-ATHZ-06 - tenant context must be server-verified, client-
or row-supplied tenant identifiers are selectors not proof, and
every component handling tenant data must enforce the boundary
on the objects named, not only the tenant in the request.
Honest limit: stamp agreement cannot prove the patient was
registered at the right clinic, and there is still no named
audited patient-transfer workflow between clinics - that
workflow is a pilot gate, not a silent relabel; isolation
remains app-level labels in one database (Postgres RLS not
executed).
Suite 265 passed. Locked thresholds untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

Reliability-under-failure lane (Glen priority 2026-12-31 06:16 Dubai):
restarts, duplicate uploads, interrupted processing, task recovery.
New agent/test_reliability.py (7 tests, real A00001/A00004 traces,
true subprocess kill -9 across a process boundary):
- Kill -9 mid-transaction (partial recording+task inserted, uncommitted):
  WAL recovery rolls back whole, integrity_check ok, no partial rows,
  DB usable after, integrity clean.
- Crash after ingest commit before job marked done (job left running,
  stale): recovery re-runs via idempotent replay, job done, exactly
  1 recording, task count unchanged, integrity clean.
- Concurrent duplicate uploads: 8 threads same idempotency key ->
  1 recording, 1 clinician_confirm, 0 errors, audit chain breaks 0.
- Duplicate different keys (content identity) and offline re-upload
  under regenerated local_id: duplicate_suppressed, 2 recordings for
  2 distinct traces, sync confirmed=2.
- Task recovery across restart: urgent task + acknowledgement owner
  survive a fresh process; re-sweep after restart neither duplicates
  tasks nor loses escalation state; integrity clean.
- Durability pinned: journal_mode=wal, synchronous=FULL asserted
  (WAL+NORMAL can lose last committed txn on power loss).
Real gap found and fixed: clinical ingest commits in two transactions
(core recording+pathway, then clinical urgent/audit/repeat tasks).
Crash between them lost repeat-recording protocol and low-band audit
permanently -- retry replay restored only urgent (verified live:
high-risk age-80 low band, repeat tasks gone). _ensure_clinical_extras
now ensures urgent/audit/repeat idempotently by kind on both first
pass and replay; any state counts, so completed urgent tasks are
never resurrected by duplicate uploads. Repeat remains suppressed
when urgent symptoms present (same-day review supersedes).
Honest limits: kill -9 proves process-crash recovery, not power loss
(no power-cut test possible here; rests on WAL+FULL); single-node
SQLite, no multi-node failover; notification delivery at-least-once
with no provider idempotency key; no DLQ alerting/replay tooling;
direct upload without idempotency key and without retry after a
crash in the clinical-commit window still relies on the client/job
retry to trigger replay recovery. Locked thresholds untouched.

External Chapman offset27 (thirtieth disjoint systematic sample,
verified disjoint before scoring, hash mismatches 0): AFIB n=7
(6 high/1 borderline/0 unreadable/0 low, coverage 100% this
sample); SR-only 44 low/0 high; flutter 73.2% of scored high;
OTHER_noSR 6.3% high. Combined n=9,017 unique, 0 overlap:
AFIB n=338, 264 high/21 borderline/9 low/44 unreadable,
coverage 87.0% Wilson [0.830,0.902] remains the clear weakness
(quality gate rejects ~1 in 8 AFIB in this 10s/500Hz domain),
scored sensitivity high 264/294 [0.858,0.928],
high-or-borderline 285/294 [0.943,0.984], missed-low 9.
SR-only specificity 1147/1148 [0.995,1.000], AUC 0.9987.
Flutter 75.8% of scored high; OTHER_noSR 5.0% high. Subgroups
AFIB scored >=65 195/217, <65 69/77, female 112/123,
male 152/171; SR-only high 1 (<65 male) - still too small for
fairness claims. Caveats unchanged: 10s below >=30s preferred,
label errata, systematic sample not full database. Thresholds
NOT changed to chase coverage or missed lows. Not clinical
validation.

Adversarial: acquisition attribution (device/site/worker) lived
only in the recordings columns: forging device-A/site-A/
worker-A -> device-B/site-B/worker-B verified 'clean', facility
metrics silently moved the recording to the forged site (a
failing device/site/worker unreadable rate can be hidden by
relabelling its recordings), queue unflagged, and a clinician
decision was accepted (verified live on a real AFib trace).
Acquisition is now two copies from clinical ingest (columns +
detail JSON), enforced via core.acquisition_corrupt in the
recording_provenance gate (decision/reopen/referral/task paths
refuse), queue provenance_corrupt flag, and integrity
corrupt_provenance_identity. Governance-hold release now
preserves the symptoms/acquisition detail copies it previously
overwrote with the scored result. Regression test
test_forged_acquisition_attribution_not_clean_or_decidable.
Research: device traceability practice (FDA UDI / ISO 13485
clause 7.5.9 traceability, 21 CFR Part 11 audit trails) - the
record must show which device, where, and who performed the
operation, captured as it happens and retrievable; attribution
that can be quietly rewritten defeats device/site quality
surveillance. Honest limit: copy agreement cannot prove the
named device/worker truly acquired the trace; device
attestation (signed UDI capture at point of care) and a named
audited attribution-correction workflow remain pilot gates.
Suite 273 passed (parallel lanes included). Locked thresholds
untouched, real data only.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.

## Chapman offset 28 + restore-verification fix (2026-12-31)
Offset 28 verified disjoint before combining (299 rows, 0 overlap vs
combined n=9,017; model/thresholds/hash-mismatches agree). Combined
n=9,316 unique, 0 overlap: AFIB n=352, 274 high / 22 borderline /
9 low / 47 unreadable; coverage 86.7% Wilson [0.827, 0.898] remains
the weakness. Scored sensitivity high 274/305 [0.859, 0.928],
high-or-borderline 296/305 [0.945, 0.984]; intention-to-diagnose
high 274/352 = 77.8%. SR-only specificity 1192/1193, AUC 0.9986.
Flutter 75.3% of scored high; OTHER_noSR 5.0% high. Caveats: 10 s
below >=30 s preferred, label errata, systematic sample, record-
level not patient-level. Thresholds not changed.
Reliability fix: backup.verify_restore accepted any SQLite file with
patients/recordings/tasks/audit table names as restorable (verified
live with a crafted id-only schema) - restoring it would lose every
clinical column. It now requires the current schema (tables+key
columns incl. tenant/environment/model/provenance copies) and zero
orphaned recordings/tasks/outcomes/waveforms/provenance, reporting
schema_ok/missing/orphans. Regression test
test_verify_restore_rejects_schema_incompatible_backup (fake rejected,
genuine real-trace backup restorable, orphaned copy rejected).
Honest limit: schema+orphan checks do not prove audit-chain or
content integrity of a restored copy; deletion replay after restore
remains a pilot gate.

Postgres/RLS hard gate executed 2026-12-31 (Glen directive):
validation/postgres_gate.py on embedded Postgres 16.2, schema applied
twice, RLS forced on 13 tables, direct-SQL cross-tenant attacks as
cardia_app blocked on every table, insert spoofing refused, no-tenant
fail-closed, append-only audit/history/deletion_log, erase_patient
SECURITY DEFINER tenant-checked, pg_dump/pg_restore + deletion replay
verified. 36/36 PASS, reports/postgres-gate-results.json. MultiFernet
PHI key rotation implemented + tested. CI gained postgres-gate and
docker build+smoke jobs; gate/import steps executed locally. Docker
image NOT built: no docker/podman/buildah binary in environment;
local equivalent (production uvicorn CMD, /health 200) executed.
App still SQLite; Postgres port remains. Locked thresholds untouched.

## Chapman offset 29 + restore content-integrity fix (2026-12-31)
Offset 29 verified disjoint before combining (299 rows, 0 overlap vs
combined n=9,316; model/thresholds/hash-mismatches agree). Combined
n=9,615 unique, 0 overlap: AFIB n=362, 281 high / 23 borderline /
9 low / 49 unreadable; coverage 86.5% Wilson [0.826,0.896] remains
the weakness (quality gate rejects ~1 in 7-8 AFIB in this 10 s/500 Hz
domain). Scored sensitivity high 281/313 [0.859,0.927],
high-or-borderline 304/313 [0.946,0.985]; intention-to-diagnose
high 281/362 = 77.6%. SR-only specificity 1228/1229, AUC 0.9986.
Flutter 75.2% of scored high; OTHER_noSR 5.0% high. Subgroups too
small for fairness claims. Caveats: 10 s below >=30 s preferred,
label errata, systematic sample, record-level not patient-level.
Thresholds not changed to chase coverage or missed lows.
Reliability fix: backup.verify_restore checked schema+orphans only,
so a backup copy with an edited audit detail or waveform bytes
verified restorable=True. It now recomputes the audit hash chain
(linkage + entry hashes) and waveform SHA-256 on the copy, reports
audit_chain_breaks/audit_unchained/waveform_hash_mismatches, and
blocks restore on any break, unchained row (incl. entry_hash nulled
to evade the chain), or mismatch. Regression test
test_verify_restore_rejects_tampered_backup_content (genuine real-
trace backup restorable; tampered audit, nulled hash, and forged
waveform copies all rejected). Honest limit: chain/hash agreement
cannot prove the original backup was taken from an untampered live
DB, and deletion replay after restore remains a pilot gate.
Register unchanged honest 30 PASS / 17 PARTIAL / 3 BLOCKED.
Not clinical validation, not pilot-ready.

## Human-response acceptance sequence (2026-12-31)
Implemented `agent/human_response.py`: named clinician roster with
escalation order; high-priority alert assignment; dispatch where
`sent` = provider accepted and is never reported delivered; provider
delivery receipt as the only path to `delivered` (receipt before
dispatch and conflicting receipts fail closed); acknowledgement bound
to roster names (unnamed ack refused when a roster exists);
ack-deadline monitor; missed ack / delivery failure escalates to the
next NAMED person, roster exhaustion recorded as
escalation-to-nobody; every step in the hash-chained audit trail;
integrity checks for dispatched-no-receipt,
delivered-without-receipt, unnamed ack, alert-to-inactive-recipient,
escalation-to-nobody, deadline-missed-unacknowledged. Candidate ack
SLA urgent 30 min / high 240 min is UNAPPROVED pending the named
clinical owner (approval pack Rule 8), not operational; 30-day
silent-mode evidence still to collect. Tests use a labelled
test-double provider only; production remains `queued_no_provider` /
`no_roster` - no real provider, no site roster, no human yet reached.
Postgres schema: roster + receipt columns, delivered-requires-receipt
CHECK, RLS forced; gate 37 checks PASS. Suite 312 passed. Locked
thresholds untouched. Readiness item 7 remains NOT PROVEN.

## Batch 2026-12-31 (Chapman offset30 + backup downgrade fix)
- Chapman offset 30 (299, hash mismatches 0, verified disjoint): AFIB n=11, 7 high/1 low/3 unreadable, coverage 72.7% this sample, missed-low +1 counted. Combined n=9,914 unique 0 overlap: AFIB n=373, 288 high/23 borderline/10 low/52 unreadable, coverage 86.1% [0.822,0.892] clear weakness, scored high sens 288/321 [0.859,0.926], high-or-borderline 311/321, ITD high 288/373=77.2%, SR-only specificity 1267/1268, AUC 0.9985, flutter 75.2% scored high, OTHER_noSR 5.1% high. 10s below >=30s preferred, label errata, record-level not patient-level. Thresholds unchanged.
- Reliability fix: backup.verify_restore accepted a backup with recordings.band/state edited high->low/closed_routine (audit chain + waveform hashes intact) as restorable. Now cross-copy agreement (column/detail JSON/locked-threshold band function/provenance/waveform sha) required, content_mismatches reported. Regression test added.
- Suite 312 passed. /tmp tmpfs filled during parallel lanes (database or disk is full flakes); suite rerun with workspace TMPDIR. Register unchanged 30/17/3. Not clinical validation, not pilot-ready.

## Batch 2026-12-31 (Chapman offset31 + receipt chronology / roster contact fix)
- Chapman offset 31 (299, hash mismatches 0, verified disjoint 0 overlap vs prior combined n=9,914): AFIB n=10, 8 high/0 borderline/0 low/2 unreadable, coverage 80.0% this sample, missed-low 0. Combined n=10,213 unique 0 overlap (34 samples): AFIB n=383, 296 high/23 borderline/10 low/54 unreadable, coverage 85.9% [0.821,0.890] remains the clear weakness (quality gate rejects ~1 in 7 AFIB in 10s/500Hz domain), scored high sens 296/329 [0.863,0.928], high-or-borderline 319/329 [0.945,0.983], intention-to-diagnose high 296/383=77.3%, missed-low 10, SR-only specificity 1304/1305 [0.996,1.000], AUC 0.9985, flutter 75.0% scored high, OTHER_noSR 5.1% high. Subgroups too small for fairness claims. 10s below >=30s preferred, label errata, record-level not patient-level. Thresholds unchanged, not chased.
- Adversarial fix (verified live on real AFib trace): (1) a provider delivery receipt timestamped a day BEFORE dispatch was accepted as `delivered` and integrity verified clean - receipt chronology now enforced (provider_ts must be within 300s skew of [dispatched_at, now], missing dispatch stamp refuses), integrity flags `delivery_receipt_chronology_invalid` for forged rows. (2) Same contact phone could be rostered under a second name, so missed-ack escalation "to another named person" reached the same human/phone - add_clinician now refuses duplicate active contact (undecryptable roster contact fails closed), escalation skips same-id/same-phone rows, integrity flags `duplicate_or_undecryptable_roster_contact`. Regression tests test_backdated_or_future_receipt_refused_and_flagged, test_same_phone_backup_is_not_a_backup.
- Honest limits: chronology/contact agreement cannot prove the named clinician personally holds the phone or read the alert; point-of-care identity, real provider, named roster and clinical-owner-approved SLA remain gates. Production still queued_no_provider/no_roster. Register unchanged 30 PASS / 17 PARTIAL / 3 BLOCKED. Not clinical validation, not pilot-ready.
- Suite 314 passed (312 + 2 new regression tests), workspace TMPDIR.

## Hostile tester D — reliability/chaos (2026-12-31 morning)
- **Delete-vs-ingest race (major, fixed):** deletion landing during
  analysis let ingest insert a recording + open clinician task for a
  deleted/withdrawn patient, integrity clean — 20/20 races. Core now
  takes BEGIN IMMEDIATE and re-reads the patient immediately before
  inserting (held + scored paths; consent/governance change during
  analysis refuses scored storage), clinical extras re-check under
  write lock before resurrecting tasks. Residual 0/20 after fix.
- **Concurrent opposite decisions (fixed):** bare `not_afib` silently
  overturned `afib_confirmed` and cancelled the referral pathway.
  Overturning a definitive decision now requires a documented reason
  (>=10 chars), like reopen; correction path preserved.
- **Huge inputs:** name/risk/symptoms/source/idempotency caps already
  held; sample list now refused by length (>2000*600) before payload
  hashing/numpy conversion (memory exhaustion seam).
- **Disk full:** RLIMIT_FSIZE child — ingest fails loudly
  (OperationalError), no partial recording/task rows, integrity clean
  in a fresh process. Regression-tested.
- **Corrupt rows:** garbage detail/waveform/priority/due — queue and
  integrity surface, sweep flags corrupt due, decision refuses.
  Clock: sweep/monitor `now` range-validated; far-future monitor is
  operator time-travel input, deadlines set from it (stated limit).
- Locked thresholds untouched. Not clinical validation/pilot-ready.

## Hostile tester E — model/input robustness (2026-12-31)
Real CinC traces A00001/A00004/A00008, labelled deterministic transforms
(stress probes, not clinical evidence). Locked thresholds untouched.
- Invariant (correct band): polarity invert, gain x0.01/x100, DC offset,
  8-bit quantize, spikes, mains 50Hz, baseline wander, time-reverse.
- Fail-safe unreadable: noise 2sd, hard clip 0.2sd, rail clip p45-55,
  declared fs 150/600 (envelope), AFib crop 5s (quality gate).
- HR safety caught: 2x fs lies, 1s dropout gaps, declared 500 on 300 data.
- SILENT WRONG found+fixed: (1) exact-flat tail up to 75% scored, Normal
  low/closed_routine on 7.5s live signal -> >=1s exact-constant segment
  now unreadable/no-score/clinician safety (real traces max flat run 12
  samples). (2) protocol min_duration_s=10 unenforced, 5s Normal closed
  routine -> <10s unreadable/no-score. (3) unknown/missing lead low
  auto-closed while declared unvalidated lead routed to review ->
  not_recorded added to LEAD_REVIEW_STATUSES.
- Residual honest limits: fs lie ratio ~1.5 inside envelope can pass HR
  gate (declared 200 on 300 Normal: HR 52.7, low closed) -- fs is
  caller-asserted, device attestation is pilot gate; near-flat dithered
  dropout and looped single-beat (regularised) traces can score low;
  shuffled-chunk Normal scores high (FP, clinician-reviewed, fail-safe
  direction). Transforms prove fail-safe behaviour, not field performance.

## Security oracle / minimum-necessary batch (2026-12-31)
- Cross-tenant existence oracle closed for waveform, provenance,
  referral create/transition, ingest and queue_notification: same
  exception type + message (hence identical API status + body) as an
  unknown ID; attempt audited server-side under the owning tenant.
- queue_notification: tenant checked before consent/deleted state;
  consent status no longer echoed to caller.
- Validation errors stripped to loc/msg/type (no input/ctx/url echo).
- Readonly queue strips patient/recording IDs, detail, staff
  names/IDs (acknowledged_by, assigned_name/clinician_id).
- /ready throttled 60/min/source (429 + Retry-After).
- Regression: agent/test_security_oracle.py (3 tests, real AFib
  trace). Locked thresholds untouched. Note: parallel-lane edits
  carried in api.py/clinical.py tree, flagged in commit; parallel
  core.py decision-flip change in source tree broke 9 existing
  tests at full-suite time and was NOT committed here.

## Chapman external evidence round offsets 33/34 (2026-12-31)
- Offset 32 scored then DISCARDED: 10-record overlap with pre-dedupe
  samples (verified before combining, never silently deduplicated);
  disjointness pre-check now run before scoring. Offsets 33 and 34
  verified 0 overlap vs prior combined and each other, hash
  mismatches 0, model/thresholds agree.
- Combined n=10,811 unique, 36 samples: AFIB 406 (314 high / 24
  borderline / 10 missed-low / 58 unreadable). Coverage 85.7%
  Wilson [0.820, 0.888]; scored sens high 314/348 [0.867, 0.929],
  high-or-borderline 338/348 [0.948, 0.984]; ITD high 314/406 =
  77.3% [0.730, 0.811], ITD high-or-borderline 83.3%. SR-only
  specificity 1377/1379, AUC 0.9985. Flutter 75.0% of scored high;
  OTHER_noSR 5.1% high. Combine script now emits ITD metrics and a
  rejected_cohort block per group.
- Rejected cohort update: 58/406 AFIB unreadable (14.3%), median
  quality 0.218 vs 0.0013 scored, median age 75.5 vs 73.5, 49/58
  >=65. AF coverage >=65 84.0% vs <65 90.9% (6.9-point gap, outside
  the <5-point criterion); sex gap 1.0 point. Flutter rejection
  15.0%, SR-only 3.0%. Technical-vs-clinical doc/JSON updated.
  Caveats unchanged: 10s below >=30s preferred, label errata,
  record-level not patient-level, systematic sample. Locked
  thresholds untouched; not clinical validation, not pilot-ready.

## Chained attacks round 2 (2026-12-31)
Combined-weakness probes, all verified live before fixing:
- Tenant+consent+notification: dispatch JOINs had no tenant
  predicates -- a notification relabelled to clinic-a sent to
  clinic-b's patient phone; forging recipient_clinician_id onto a
  patient notification flipped it to "clinician alert", bypassing
  consent recheck and sending the patient body to a roster phone
  after withdrawal; clinician alert dispatched to another tenant's
  roster. Fix in notify.py: tenant/template/recipient/task copies
  must all agree post-claim or the row stays visible
  failed_retry_pending with a chain-mismatch audit; nothing sends.
- Roster+ack deadline: ack_deadline corrupted to text/NULL or
  forged years ahead left assigned unacknowledged high-priority
  tasks awaiting forever. Fix in human_response.py: invalid or
  implausibly-future deadline escalates to the next named backup
  (ack_deadline_invalid).
- Gate+expiry+approver: genuine signatures with decades-long
  expiry, or one approver signing all 7 areas, would be GO. Fix
  in pilot_gate.py: validity capped 366 days; at least 3 distinct
  approvers required (separation of duties).
- Backup+restore+deletion: a copy resurrecting a deleted patient
  (audit still records deletion) or carrying tenant/template-
  mismatched queued notifications verified restorable. Fix in
  backup.py: such copies are content mismatches, not restorable.
  Honest limit: a backup taken BEFORE deletion carries no deletion
  record; deletion replay after restore remains a pilot gate.
- Regression: agent/test_chained_attacks.py (8 tests, real AFib
  trace, test-double provider only). Locked thresholds untouched.

## Doctor-reasoning lane (2026-12-31)
Reasoning layer rebuilt like a doctor's read, display only: differential
now AF / flutter / ectopy / sinus tachycardia / sinus arrhythmia / regular
rate abnormality, each with evidence FOR and AGAINST tied to measured RR
features, what-would-change-mind, and discriminating test. Flutter/MAT
honestly not-excludable: atrial activity is not in the RR feature set
(not_measured list). Score context vs locked thresholds with margin and
near-threshold flag; score stated not a diagnosis probability. Uncertainty
as named sources. Next tests ordered with trigger (visual read, repeat,
12-lead, Holter if equivocal, labs/echo only post-confirmation).
Red flags present (measured HR, reported symptoms) separated from
red-flag questions. Pre-referral contraindication questions (bleeding,
anticoagulant/antiplatelet, BP, renal/liver, anaemia, alcohol/falls,
allergy/pregnancy/preference) asked, never assumed. CHA2DS2-VA incomplete
= partial is a floor, missing named, not for treatment decisions.
Longitudinal trend in patient timeline: AI bands vs clinician decisions
counted separately, mixed high/low and repeated-unreadable patterns,
corrupt values ignored+counted. diagnosis_made/treatment_ordered False,
clinician_decision_required True. 9 new tests on real CinC traces
(A00004 AF top + flutter considered, A00008 ectopy competes, A00022
unreadable total uncertainty) + labelled unit pattern logic.
Full suite 347 passed, 2 failed (parallel-lane adversarial notify/
decision edits; 1 of 2 passes isolated, other is notify skip-reason
mid-edit, unrelated). Locked thresholds untouched.

## Round 3 hostile: doctor-reasoning + chained attacks (2026-12-31)

Differential evaluated on real Chapman labelled traces (systematic
every-20th cached, n=599): AFIB scored 24, AF top 23; FLUTTER scored
88, AF top 77 (87.5%) - RR features cannot separate AF from flutter
with variable conduction, ranking now states indistinguishable_from
+ ranking_note with that number; SR-only scored 78, sinus arrhythmia
top 46 (overlabelled normal sinus; now requires RR CV >=0.05);
OTHER scored 369, AF top 45. File: reports/differential-chapman-eval.json.
Caveats: 10s/500Hz, label errata, heuristic ranking not calibrated,
evidence_strength is not a probability.

Overclaims found live and fixed: missing features defaulted to 0 and
invented "heart rate 0 bpm bradycardic" differential; unreadable and
governance-held traces still received an AF differential
(strength 6) contradicting no-inference; score/band/quality
inconsistency read as coherent (low band + score 0.95 = "regular,
routine"); red flag HR 180 beside low band still advised routine
re-screen; wide QRS vanished at normal rate; few-beat RR statistics
unflagged; longitudinal out-of-range score/HR trended as real.

Chained: backup clinician acknowledged before any alert to them,
delivery went to assignee, sequence read proven; purely forged
assigned/ack rows also read proven. Ack now bound to assignee
(unassigned high-priority ack refused when roster exists); proven
requires same person assigned+delivered+acknowledged, ack after
receipt, and audit agreement for assignment/dispatch/receipt/ack.

## Round 4 lane C: Chapman offsets 35-38 (2026-12-31)

Next systematic offsets 35, 36, 37, 38 (step 151, 299 each) run on real
Chapman-Shaoxing+Ningbo lead I, 10 s/500 Hz. Disjointness verified
BEFORE combining: 0 overlap with the existing 10,811 combined rows and
0 overlap among the four new samples; hash mismatches 0 in all four;
model cardia-v2-onnx-3583d4962b34 and locked thresholds (quality 0.05,
borderline 0.05, high 0.15) unchanged. Pre-check also showed offset 44
would overlap existing rows by 8 records (discard if reached; offsets
39-43 pre-check disjoint). Nothing overlapping was combined or
deduplicated.

Combined now n=12,007 unique, 40 samples: AFIB 465 (359 high / 26
borderline / 11 low / 69 unreadable), coverage 396/465 = 85.2%, scored
sens high 359/396 = 90.7% [0.8739, 0.9315], high-or-borderline
385/396 = 97.2%, ITD sens high 359/465 = 77.2% [0.7318, 0.8079], ITD
high-or-borderline 385/465 = 82.8%, AUC vs SR-only scored 0.9986,
specificity not-high SR-only 1530/1532. AFLUTTER 2,100 (coverage
85.0%, high scored 1339/1784 = 75.1%); SR-only 1,579 (coverage 97.0%,
2 high scored); OTHER_noSR 7,214 (coverage 94.4%, 5.0% high scored);
SR_plus_other 649 (coverage 95.5%).

Rejected cohort AFIB 69/465 = 14.8%: median quality 0.172 vs 0.0013
scored, median age 74 (same as scored), 58/69 aged >=65, 36 male / 33
female, median 1 extra Dx. Coverage >=65 297/355 = 83.7% vs <65
99/110 = 90.0% (6.3-point gap, still outside the <5-point criterion);
female 162/195 = 83.1%, male 234/270 = 86.7%. Subgroups scored AFIB
high: >=65 268/297, <65 91/99, female 147/162, male 212/234.
Files: reports/external-chapman-offset{35,36,37,38}.json,
reports/external-chapman-results-combined.json,
reports/technical-vs-clinical-performance.json,
docs/technical-vs-clinical-performance.md,
validation/combine_chapman.py. Technical performance only, not
clinical validation.
