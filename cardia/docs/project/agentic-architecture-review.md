# Agentic architecture review: comparison and step 1 (production hardening)

Status: research and gap analysis. No clinical behaviour, threshold, alert rule,
score or protocol is changed by this document. Step 2 (real patients under
clinician supervision) is gated on the step 1 exit criteria below.

Date of review: 2027-01-02. Baseline: master `c2196b5`; agent suite 370 passed,
1 skipped; full audit run 53252698125 passed and published to
`results/audit-53252698125`.

## 1. Decision rule

We adopt the **patterns** that current agent platforms use to make agents
safe to run unattended: tool policy, guardrails, human approval gates, durable
state, tracing, and delegation. We do not adopt their **purposes**. Those
platforms build general assistants and coding agents. Cardia is a clinical
screening workflow.

Consequences:

- Autonomy is allowed in **operations**: watching queues, escalating overdue
  tasks, requesting re-recordings, chasing acknowledgements, and recording
  every step.
- Autonomy is **not** allowed in **clinical judgement**: no generative model
  decides a band, a diagnosis, a treatment, or an alert rule. The existing
  deterministic reasoning layer stays display-only.
- Anything that changes clinical behaviour needs named clinical or owner
  approval first, as the mission restrictions already require.

## 2. What the current platforms offer (primary sources where stated)

| Capability | OpenAI Agents SDK | Claude Agent SDK | Google ADK 2.0 | Microsoft Agent Framework 1.0 |
|---|---|---|---|---|
| Agent loop with termination | Runner loop until final output or max turns | Agent loop with built-in tools, permissions, sessions | Graph workflow runtime (routing, loops, retries, state) | Sequential, concurrent, handoff, group chat, Magentic |
| Delegation | Handoffs and agents-as-tools | Subagents (depth and concurrency limits reported) | Hierarchies; Task API | Handoff and group-chat patterns |
| Guardrails (input/output checks) | Built-in guardrails | Hooks can deny a call even in bypass mode | Tool confirmation | Middleware pipeline to intercept behaviour |
| Human approval | Approval interruptions pause risky tool calls | Permission modes; PreToolUse deny | Human-in-the-loop; tool confirmation | Plan sign-off; HITL on all five patterns |
| Durable state and resume | Sessions and resumable run state | Session resume and fork | Workflow state, retry | Checkpointing and hydration; pause/resume |
| Tracing and audit | Built-in traces of model, tool, handoff, guardrail spans | Hooks and OpenTelemetry | Observability integrations | Checkpoints and streaming |
| Interoperability | MCP (hosted and local) | MCP | MCP and A2A (v1.0 spec, April 2026) | A2A and MCP |

Sources (retrieved 2027-01-02; summaries come from the search results, so the
primary pages should be re-read before any external claim):
- OpenAI Agents SDK: https://openai.github.io/openai-agents-python/ and https://developers.openai.com/api/docs/guides/agents/integrations-observability
- Claude Agent SDK hooks and subagents: https://code.claude.com/docs/en/agent-sdk/hooks and https://code.claude.com/docs/en/sub-agents
- Google ADK 2.0 README: https://github.com/google/adk-python
- Microsoft Agent Framework 1.0: https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-version-1-0/ and Magentic orchestration: https://learn.microsoft.com/en-us/agent-framework/workflows/orchestrations/magentic

Two warnings from the platform docs apply to us directly:

- Subagents inherit the parent's permission mode unless it is set explicitly.
  Cardia's equivalent is role scoping in `ROUTE_ROLES`; any new internal
  worker must have an explicit role, never an inherited one.
- Hooks that deny a call hold even when a bypass mode is on. Our equivalent
  is fail-closed routing and the pilot gate; these must stay above any
  convenience path.

Secondary reports state that Microsoft archived AutoGen on 2026-11-20 and
moved users to Agent Framework. This has not been checked against Microsoft's
own page, so it is not relied on here.

## 3. Where Cardia already stands

Evidence is from files in this repo.

| Capability | Status | Evidence |
|---|---|---|
| Durable ingest jobs, idempotent, bounded retries, dead-letter | Present | `agent/jobs.py` (header), tests `test_jobs.py` |
| Role-based routing, fail-closed for unknown routes | Present | `agent/api.py` `ROUTE_ROLES` |
| Human acknowledgement sequence with named escalation | Present | `agent/human_response.py` |
| Integrity verifier (read-only, reports gaps) | Present | `agent/integrity.py` |
| Fail-closed release gate with signed, hash-chained approvals | Present | `agent/pilot_gate.py` |
| Kill-criteria metrics that report UNKNOWN, never pass | Present | `agent/kill_criteria.py` |
| Deterministic display-only reasoning with clinician decision required | Present | `agent/reasoning.py`, `agent/case_view.py` |
| Scheduled overdue sweep and notification dispatch | Present | `/sweep`, `/programme/notifications/dispatch` in `agent/api.py` |
| Checkpoint or resume of long agentic work | Partial | `checkpoint` appears in one file only |
| Structured tracing with trace IDs across requests | Missing | no `traceparent` or OpenTelemetry in `agent/` or `docs/` |
| Guardrail layer shared by all inputs and outputs | Missing | no guardrail module; checks are per-endpoint |
| Plan review before a multi-step agent run | Missing | no plan-review gate |
| Agent-to-agent protocol | Not needed internally; decision needed for external use | no A2A code |

## 4. Gap list, ranked by production risk

1. **Trace IDs across requests and jobs (missing).** Without them a clinician
   cannot follow one recording from upload, through gate and triage, to the
   human decision. Add a request and job trace ID, written to the audit trail.
   No clinical change. Needs engineering review only.
2. **Shared guardrail layer (missing).** Checks on every input (format,
   tenant, consent state, lead config, size, rate) and every output (no
   diagnosis or treatment language from automated paths). Implement as one
   module called by the routes, so checks cannot be skipped per endpoint.
   The output check must not change any band. Needs engineering review.
3. **Plan-review gate for multi-step operational runs (missing).** For
   example, a bulk re-triage or a bulk notification run shows the planned
   actions and counts first, and needs a named human to approve. This is the
   main safe way to add more autonomy. Needs owner approval of the gated
   action list.
4. **Checkpoint and resume for long jobs (partial).** Extend the job row with
   step checkpoints so a crash resumes instead of restarting. Must keep
   waveform data minimisation (`jobs.py` clears payloads on completion).
5. **Agent-to-agent protocol (decision, not a build).** Do not expose A2A in
   step 1. Any external agent access is a clinical-governance decision.
6. **Hook-style policy layer (optional).** Pre-action checks on internal tool
   calls, as hooks do in the Claude SDK. Deny-wins, fail-closed. Only if it
   removes duplicated checks; not required for step 1.

Items 1–4 are non-clinical hardening. Each needs an engineering review and the
test evidence listed in section 5. None of them needs clinical approval
unless the change alters an output a clinician sees. If one does, it stops
and goes to the owner.

## 5. Step 1 production test plan (real data only)

Step 1 passes only when every corner below has a test that runs on real
records, with results committed. No synthetic data, no simulated faults that
change a recording, and no smaller stand-in test in place of a full run.

Corners to cover:

- **Ingest:** malformed CSV, wrong sampling rate, duplicate upload, oversize
  payload, mixed lead configs, all 8,528 CinC 2017 records end to end.
- **Isolation:** cross-tenant reads and writes on every route (already
  attack-tested on Postgres row-level security per `postgres_schema.sql`;
  re-run on the API).
- **Jobs:** worker crash mid-job, duplicate submission, stale claim recovery,
  dead-letter after max attempts, payload cleared on completion.
- **Clock and ordering:** out-of-order timestamps, clock skew between device
  and server, overdue sweep at a boundary.
- **Human loop:** provider accepted but no delivery receipt, acknowledgement
  after deadline, escalation to a roster member who is absent.
- **Load:** the API load test at 1–16 clients (`reports/api-load-test.md`),
  re-run on the final build; rate-limit behaviour at 240/min.
- **Backup and restore:** restore and replay of the deletion log
  (`agent/backup.py`), with integrity verification after restore.
- **Case view:** the mass check on 8,528 records (`reports/case-view-mass.md`)
  re-run after any change to reasoning or rhythm code.
- **Audit:** full audit on master after every merge, published per run.
- **Drift:** the weekly drift guard must stay at NO DRIFT.

Exit criteria for step 1:

1. Every corner above has a passing test or a committed, named limitation.
2. Full audit and drift guard are green on the release commit.
3. No test uses simulated or fabricated data. Checked by grep in CI.
4. Trace IDs appear in the audit trail for one full recording lifecycle.
5. The pilot gate remains NO-GO until the seven readiness areas are signed.
   Step 1 does not change that gate.

Step 2 (real patients with clinician supervision) starts only after step 1
exit, clinician and ethics approval, and a signed pilot gate.

## 6. Explicitly out of scope for step 1

- New clinical features, alert rules, thresholds or bands.
- Any generative model in a clinical path.
- Exposing agent-to-agent endpoints.
- Virtualization of clinician lists. No virtualization code exists on master;
  the owner has not yet said where it lives.
- Any market-readiness or clinical-validation claim.

## 7. Status of the four gaps

All four are closed in code, with tests. No clinical output, band, threshold,
score or alert rule changed. Full agent suite: 388 passed, 1 skipped
(370 existing plus 18 new in `agent/test_agentic_gaps.py`).

1. **Trace IDs: closed.** `agent/tracing.py`. One ID per request, taken from a
   valid X-Request-ID or generated. It is stored in the audit row's own
   `trace` column and is covered by the hash chain
   (`core.audit_entry_hash`). Jobs carry it from enqueue to worker.
   Rows without a trace hash exactly as before, so existing chains still verify.
   An earlier attempt put the trace into `detail`; that broke core's structural
   reads of audit detail, and the tests caught it.
2. **Guardrail layer: closed.** `agent/guardrails.py`, applied in the API
   middleware to every route. Input: writes must be JSON (415 otherwise).
   Output: a JSON response asserting `diagnosis_made` or `treatment_ordered`
   true, or waiving `clinician_decision_required`, is withheld (500) and audited
   under the trace ID. Uninspectable JSON is withheld, not passed. Cost on a
   maximum-size waveform response (2.16 MB): about 46 ms per check.
   Evidence: the invariant check ran on 10,036 real JSON 200 responses from the
   mass test, with zero violations and zero uninspectable bodies.
   Not exercised by real data: the WITHHOLD branch. The product never produces a
   response that asserts a diagnosis or treatment, and I will not construct one,
   so that branch has no real-data test. It is covered only by code review.
3. **Plan review: closed for patient-facing dispatch.** `agent/plans.py` and the
   `/plans` routes. In production, notification dispatch needs an approved plan
   (X-Plan-Id, 409 otherwise). The plan snapshots the exact notification IDs that
   are pending (up to 500, oldest first) and the total pending count. The run is
   bound to those IDs (`dispatch_outbox(only_ids=...)`), so anything queued after
   the snapshot is not touched. Two-person rule, one-hour window, consumed once.
   Pending states are one shared list (`notify.PENDING_STATES`).
   Correction to the earlier version of this section: the overdue sweep is NOT
   plan-gated. The runbook runs it unattended on a cron schedule; it only escalates
   and audits, and it changes no band, result or message. Gating it would have
   broken the schedule.
   Earlier versions of this change also had two defects, both found in this pass:
   the plan counted only one of the two pending states, and it bound the run to a
   count rather than to the reviewed items.
   Operational note: in production, dispatch needs a propose by one admin and an
   approval by a second admin. Owner sign-off on that workflow is still needed.
4. **Checkpoints: closed for ingest jobs.** `jobs.py` records a `stage`
   (ingesting, ingested, done) and stores the ingest result as the checkpoint.
   After a crash, a job that reached `ingested` resumes from the stored result if
   the recording still exists for that tenant. Ingest is also idempotent on
   (patient, key), so a repeat is safe even without the checkpoint.
   Not covered: notification dispatch has its own stale-claim handling, and
   sweep is stateless; neither has a step checkpoint.
   Evidence: `validation/real_crash_recovery.py` runs 300 real SIGKILLs against
   a worker processing real CinC recordings, then recovers after the real
   900 s stale-claim window. 273 jobs were interrupted; 4 were killed after the
   ingest checkpoint and all 4 resumed from it without re-ingesting. All 400 jobs
   finished, with exactly one recording per patient. Report:
   `reports/real-crash-recovery.{json,md}`.
   The checkpoint window is well under a millisecond, so only 4 of 300 kills
   landed in it. That is why a large campaign was needed.

Remaining limits, stated plainly:
- The plan count is a snapshot. New items after approval wait for the next plan.
- If a plan-bound run fails after consumption, the plan stays consumed. A new
  plan is needed. Nothing retries silently.
- The output guardrail checks invariants the product already promises. It does
  not judge clinical content, and it cannot catch a clinical error that does not
  assert a diagnosis or treatment. Clinical review is still required.
