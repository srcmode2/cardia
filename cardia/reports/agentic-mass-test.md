# Agentic mass test (real CinC 2017 records, production configuration)

Records on disk: 8528. HTTP requests made: 26397.

```json
{
  "run": "06d3ad",
  "data": "CinC 2017 public records (data/training2017), all .mat files",
  "records_on_disk": 8528,
  "ingested_direct": 8028,
  "ingest_failures": {},
  "bands_from_case_view": {
    "low": 5508,
    "unreadable": 1218,
    "high": 898,
    "borderline": 404
  },
  "case_view": {
    "ok": 8028,
    "failed": 0
  },
  "waveform": {
    "ok": 2007,
    "failed": 0,
    "sampled_every": 4,
    "bytes_total": 112471321
  },
  "isolation": {
    "other_tenant_checked": 300,
    "returned_404": 300,
    "returned_200_cross_tenant_leaks": 0,
    "unresolved_status": 0,
    "status_histogram": {
      "404": 300
    }
  },
  "job_path": {
    "records": 500,
    "done": 500,
    "not_done": 0,
    "resumed_false_on_first_run": 500,
    "distinct_job_traces_in_audit": 500
  },
  "plan_gate": {
    "dispatch_without_plan_status": 409,
    "plan_status": "executed",
    "scope_count": 60,
    "pending_total_at_proposal": 60,
    "self_approval_status": 409,
    "approval_by_second_admin": "approved",
    "dispatch_with_plan_status": 200,
    "processed_in_bound_run": 60,
    "reuse_status": 409,
    "late_notification_state": "queued_no_provider",
    "late_notification_attempts": 0,
    "note": "no SMS/WhatsApp provider is configured in this environment, so the bound run reports queued_no_provider; nothing was sent"
  },
  "fault_injection": {
    "label": "LABELLED FAULT INJECTION: job rows rewound to the post-ingest checkpoint, as a crash would leave them",
    "jobs_rewound": 100,
    "re_run_done": 100,
    "resumed_true": 100,
    "new_recordings_created": 0
  },
  "audit": {
    "chained": 50342,
    "chain_breaks": 0,
    "distinct_request_traces": 18066,
    "guardrail_withheld_responses": 0,
    "guardrail_withheld_audit_rows": 0,
    "integrity_verdict": "clean",
    "integrity_issues": []
  },
  "http_requests": 26397,
  "rate_limited_retries": 0,
  "http_status_counts": {
    "GET recordings 200": 10035,
    "GET recordings 404": 300,
    "POST patients 201": 8028,
    "POST plans 200": 1,
    "POST plans 201": 1,
    "POST plans 409": 1,
    "POST programme 409": 1,
    "POST recordings 201": 8028
  },
  "timing_seconds": {
    "ingest": 218.2,
    "total": 306.0
  }
}
```
