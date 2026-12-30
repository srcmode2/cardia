# Cron batch 01:04 Dubai 2026-12-31 (cardia-overnight-mission)

Note: main-chat batch agents were concurrently editing cardia/agent
(core/api/clinical) during this run; this batch avoided those files
except two small tenant fixes that landed in the shared tree, and
took the jobs/offline lane (tasks 13/38, PARTIAL).

## Findings (verified on real CinC2017 A00001, isolated DB)
1. Patient tenant entry bug: API-created patients landed in the
   default tenant regardless of the API key's tenant, so a
   non-default tenant's first ingest was denied cross-tenant.
   Fix in shared tree: `core.add_patient(..., tenant_id=...)`,
   API passes key tenant; verified patient row tenant=tenant-a.
2. Queue tenant filter applied after LIMIT in the API layer, so
   another tenant's tasks could crowd a tenant's page empty.
   Fix in shared tree: `core.queue(..., tenant_id=...)` filters
   in SQL before LIMIT.
3. Jobs: duplicate offline upload created a second job (sync note
   claimed suppression that did not exist); `sync_status(tenant)`
   ignored tenant and reported all tenants' counts; worker claim
   was select-then-run (two workers could run one job); completed
   job rows retained the full waveform payload indefinitely.

## Jobs fix (agent/jobs.py, agent/test_jobs.py)
- tenant_id + idempotency_key columns, backfilled from payload;
  dedupe per (tenant, key) inside BEGIN IMMEDIATE; duplicate
  returns original job, tracked sync_state=duplicate_suppressed.
- Atomic claim pending->running; stale claim >15 min recovered
  to pending (crashed worker).
- sync_status scoped to the requested tenant.
- Waveform payload cleared from job row on completion.
- Tests: agent/test_jobs.py 5 passed (2 new: duplicate+tenant
  sync isolation+payload cleared; stale claim recovery).

## Register
Counts unchanged 30 PASS / 17 PARTIAL / 3 BLOCKED: tasks 13/38
remain PARTIAL (single-node SQLite queue, no external broker;
offline client itself not built). Remaining PARTIAL/BLOCKED still
need external inputs (Apple/Kardia/DICOM samples, Postgres/Docker
execution, notification/telephony providers, clinical owner,
PPB/DHA/DPIA). No thresholds changed, no demo data.

## Addendum: suite pollution fixed
Full suite initially 91 passed / 4 failed, each failure passing alone:
test_adversarial used a fixed /tmp DB path, so tampered/polluted rows
persisted across runs and became the shared suite DB. Fixed to a
fresh temp DB; one queue assertion that assumed an empty queue now
checks priority ordering + this recording's task (urgent-symptom
tasks legitimately rank first). Full suite after: 104 passed
(agent/ + validation/test_drift.py). Jobs fix committed by the
concurrent main batch in 3a3e088; register counts unchanged.
