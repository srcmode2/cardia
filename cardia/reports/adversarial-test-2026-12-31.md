# Adversarial test — 2026-12-31 (real data only)
Real traces: data/ecg_afib_real.csv (A00004, high 0.792), ecg_normal_real.csv
(low 0.0005), CinC2017 via suite. No simulation. Locked thresholds untouched.
Baseline suite: 78 passed. Attack via FastAPI TestClient, keys per role/tenant.

## Critical/high found and FIXED (regression: agent/test_adversarial.py)
1. Tenant patient creation broken: POST /patients never stamped tenant, so
   clinicA ingest of its own patient -> 422 cross-tenant. Fixed: add_patient
   tenant_id + API passes key tenant.
2. Research leak: decision + referral succeeded on research recording,
   creating clinical referral/treatment tasks. Fixed: core decision and
   create_referral reject non-clinical environment (422).
3. Urgent task closable without decision: complete urgent_symptom_review
   200, recording stuck awaiting_clinician, queue empty. Fixed: urgent/
   clinician_confirm completion requires recorded outcome (422).
4. Cancelled task completion lied: returned done, state stayed cancelled.
   Fixed: non-open -> 422.
5. Referral abuse: duplicate active referrals, due_days=-5 accepted, and
   decision flip to not_afib left referrals pending. Fixed: 1-90 days,
   one active referral, flip cancels pending/sent referrals.
6. Idempotency blind spots: same key+samples with fs 250 or research env
   replayed original; urgent symptoms on replay ignored. Fixed: hash
   includes fs+environment; urgent symptoms on replay create escalation.
7. fs=60 real trace -> 500 (filter Nyquist). Fixed: supported 100-2000 Hz,
   clean 422. fs outside 200-500 still scored with safety flag (see below).
8. Waveform tamper -> 500, hash never verified on read. Fixed: decompress
   + SHA-256 verify, clean integrity error.
9. Queue tenant filter applied after LIMIT (other tenant could starve
   queue). Fixed: tenant predicate in SQL.

## Held under attack
No/bad key 401; readonly/ingest/clinician role violations 403; cross-tenant
waveform/decision/provenance/timeline 404, queue empty; extra tenant_id
field 422; symptom string/unknown 422; bogus environment 422; NaN/Inf 422;
empty/short 422; under-18 422; referral before decision 422; flip-back from
closed_not_afib 422; notification failure retries/escalates, tasks stay open;
provenance stamps present (model cardia-v2-onnx-3583d4962b34, protocol
0.1-draft).

## Still failing / open (not fixed here)
- Consent unknown + age unknown: screening proceeds (only declined/
  withdrawn and known under-18 block). Governance decision needed: require
  granted consent + known age before clinical screening.
- fs 100-199 / 501-2000: scored outside validated 200-500 envelope with
  safety flag only; protocol says supported 200-500. Should reject or
  unreadable, not score.
- /clinician page: any authenticated role (incl readonly) can load shell;
  data APIs still role-gated. Minor.
- Decision flip afib->not_afib is terminal (closed_not_afib, no reopen
  path); mistaken flip cannot be corrected. Needs governed reopen.
- Shared-DB test races: concurrent lanes + suite share DB; full-suite runs
  intermittently fail integrity/noisy tests that pass in isolation.
  Test isolation is not production-grade.
- Known limits unchanged: app-level tenant isolation, no Postgres RLS
  executed, no notification provider, protocol DRAFT, no prospective
  validation, PPB/DHA/DPIA pending.

## Verdict
Worth continuing, not worth clinical use yet. Core auth/tenant/quality-gate
held; workflow corners (research leak, urgent closure, referral lifecycle)
were genuinely unsafe and are now fixed+tested. Consent/age-unknown and
out-of-envelope scoring must close before any pilot. Not clinical validation.

## Open findings closed (follow-up batches)
- Consent unknown / age unknown: governance hold (band=held, no score,
  no provenance, governance_hold task cannot close while held), release
  path scores stored waveform after consent+age recorded. Consent API.
- fs outside 200-500: unreadable, no score, documented decision.
- Decision reopen: governed, reason required, history preserved.
- Test isolation: per-test temp DB (conftest + dynamic CARDIA_DB).
- Route-role shadowing fixed (clinician reopen/release/consent).
Remaining: /clinician shell role, app-level tenant isolation, protocol
DRAFT, prospective validation, PPB/DHA/DPIA. Not clinical validation.

## Round: governance hold/release/reopen (real AFib/normal traces)
Found and fixed, each with regression test:
1. CRITICAL replay bypass: idempotent replay with urgent symptoms overwrote
   on_hold_governance -> awaiting_clinician; release then impossible and a
   definitive decision + referral succeeded on an unscored held trace.
   Replay now preserves hold; clinician_decision refuses held band in any state.
2. Tenant leak/loss: tasks created by release/decision/reopen were stamped
   default tenant (clinic queue empty, default queue saw them). _task now
   stamps tenant from recording/patient at creation, audit included.
3. Release parity: low-band release skipped 1-in-20 audit sampling and
   high-risk repeat +2/+4 that ingest creates. Now applied on release.
4. Release eligibility: under-age/known-AFib/pacemaker now governance-hold
   reasons, so release cannot bypass validated-population eligibility.
5. Reopen required no previous decision (closed_routine reopened with
   previous_label=None). Now requires an outcome to correct.
6. set_consent invalid status raised AssertionError; now InputError.
Suite: 134 passed. Locked thresholds 0.05/0.05/0.15 untouched.

## Concurrency batch (suite 141 -> 156 with parallel lanes)
- Referral create/transition: check-then-act race (flaky single-active
  test) fixed with BEGIN IMMEDIATE; duplicate-transition race test added.
- complete_task + sweep: BEGIN IMMEDIATE; concurrent completers audit
  once, concurrent sweeps escalate each task once.
- Notification dispatch: atomic claim (state='sending', stale-claim
  recovery 10min); concurrent dispatchers cannot double-send.
  notification_failed terminal guard (sent/escalated never resurrect).
- Schema migration races: concurrent fresh-DB connections duplicate-
  column hardened in core/jobs/notify/clinical.
- Consent withdrawal now cancels failed_retry_pending notifications
  (dispatch could send after withdrawal); delete_patient_data atomic.
- Concurrent job workers: single recording verified.
Locked thresholds untouched, real data only.

## Concurrency batch (real AFib trace, locked thresholds)
- FOUND: concurrent same-key ingest losers leaked write lock (unclosed
  connection on UNIQUE conflict); all concurrent clinician decisions
  failed "database is locked", probe 226s. Also every db() ran full DDL
  and busy_timeout was clobbered 30000->5000.
- FIXED: schema fast-path (no DDL when initialised), busy_timeout stays
  30s, ingest wrapper rollback+close on error. Probe now 7s, one
  recording, decision succeeds. Regression test added.
- Clean: concurrent conflicting decisions (first wins, rest rejected),
  sweep x6 (one escalation, one audit), complete x6 (one done, five
  idempotent replay, one audit), referral x6 (one created, five
  rejected), audit hash chain 0 breaks.
- Suite 168 passed.
