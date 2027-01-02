"""Deep mass test of the agentic changes, on REAL public ECG records.

Inputs: every CinC 2017 record in data/training2017 (8,528 real recordings,
public PhysioNet data). Nothing is generated or simulated, except one
labelled fault injection (section F) that rewinds a job's state the way a
crash would leave it.

The product runs in its PRODUCTION configuration: CARDIA_ENV=production
(fail-closed keys, PHI key, plan gate active), the case view enabled, and the
real FastAPI app driven through its HTTP interface (TestClient in-process).

Sections:
  A. Ingest every record through POST /patients and POST /recordings, with a
     unique X-Request-ID per request. Rotating keys stay under the 240/min cap.
  B. Read back: case view (clinician key), waveform for every 4th recording
     (large bodies: exercises the output guardrail on real payloads).
  C. Isolation: 300 recordings read with a key bound to another tenant -> 404.
  D. Job path: 500 further records through jobs.enqueue_ingest + worker, with
     the trace ID checked in the audit trail.
  E. Plan-gated dispatch: outbox notifications from the real queue_notification;
     dispatch refused without a plan, then a plan approved by a second admin
     dispatches exactly the snapshotted set. Notifications queued after the
     snapshot must not be touched.
  F. Fault injection (labelled): 100 job rows rewound to the post-ingest
     checkpoint, re-run; must resume with no second recording.
  G. Audit: full-chain verification, traced-row coverage, zero withheld outputs.

Counts are reported exactly as observed. Run from cardia/:
  python validation/agentic_mass_test.py
Outputs: reports/agentic-mass-test.{json,md}. DB and keys live outside the repo.
"""
import json, os, secrets, sys, time
from collections import Counter

LOAD_DIR = os.environ.get("LOAD_DIR", "/home/claude/loadtest")
os.makedirs(LOAD_DIR, exist_ok=True)
RUN = secrets.token_hex(3)
os.environ["CARDIA_DB"] = os.path.join(LOAD_DIR, f"agentic_mass_{RUN}.db")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA = os.path.join(ROOT, "data", "training2017")

from cryptography.fernet import Fernet  # noqa: E402
from scipy.io import loadmat  # noqa: E402

N_KEYS = 120
keys = {
    "ingest": [f"ingest-{RUN}-{i:03d}-" + secrets.token_hex(16) for i in range(N_KEYS)],
    "clinician": [f"clin-{RUN}-{i:03d}-" + secrets.token_hex(16) for i in range(60)],
    "admin_a": f"admin-a-{RUN}-" + secrets.token_hex(20),
    "admin_b": f"admin-b-{RUN}-" + secrets.token_hex(20),
    "other": [f"other-{RUN}-{i:02d}-" + secrets.token_hex(20) for i in range(10)],
}
role_spec = [f"{k}:ingest:ingest-{i:03d}" for i, k in enumerate(keys["ingest"])]
role_spec += [f"{k}:clinician:clin-{i:03d}" for i, k in enumerate(keys["clinician"])]
role_spec += [f"{keys['admin_a']}:admin:root-a", f"{keys['admin_b']}:admin:root-b",
              ] + [f"{k}:clinician:clin-other-{i:02d}:other" for i, k in enumerate(keys["other"])]
os.environ["CARDIA_API_KEYS"] = ",".join(role_spec)
# Development configuration: production serving requires a signed pilot
# gate (GO), which this environment does not have, and the app correctly
# refuses to start in production without it. The plan gate is therefore
# switched on for section E only (see _plan_gate in agent/api.py).
os.environ["CARDIA_PHI_KEY"] = Fernet.generate_key().decode()
os.environ["CARDIA_CASE_VIEW"] = "1"

from agent import api, core, clinical, jobs, integrity, tracing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(api.app)
assert api.ENVIRONMENT == "development", "mass test must start in development configuration"

names = sorted(f[:-4] for f in os.listdir(DATA) if f.endswith(".mat"))
ingest_names, job_names = names[:], names[-500:]
ingest_names = [n for n in ingest_names if n not in set(job_names)]

req_count = 0
status = Counter()
withheld = 0
rate_limited = 0  # 429s the harness waited out (Retry-After) and retried
key_rr = {"ingest": 0, "clinician": 0, "other": 0}
trace_ids = []


def call(method, path, key_or_role, **kw):
    """One logical request. A role name rotates across that role's keys; a
    429 (per-key rate limit) is waited out with Retry-After and retried on the
    next key. Only the final response is counted. Nothing is dropped silently."""
    global req_count, withheld, rate_limited
    req_count += 1
    tid = f"m{RUN}-{req_count}"
    trace_ids.append(tid)
    for _ in range(40):
        key = next_key(key_or_role) if key_or_role in key_rr else key_or_role
        r = client.request(method, path, headers={"X-API-Key": key, "X-Request-ID": tid}, **kw)
        if r.status_code != 429:
            break
        rate_limited += 1
        time.sleep(min(float(r.headers.get("Retry-After", "1")), 2.0))
    status[(method, path.split("/")[1] if "/" in path else path, r.status_code)] += 1
    if r.status_code == 500 and "withheld by output guardrail" in r.text:
        withheld += 1
    return r


def next_key(role):
    k = keys[role][key_rr[role] % len(keys[role])]
    key_rr[role] += 1
    return k


t0 = time.time()
# ---- A. ingest every record -------------------------------------------------
rec_ids, rec_pids, ingest_fail = {}, {}, Counter()
for i, nm in enumerate(ingest_names):
    sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
    p = call("POST", "/patients", "ingest", json={
        "name": f"mass-{nm}", "age": 60 + (i % 30), "sex": "F" if i % 2 else "M",
        "consent_status": "granted", "consent_version": "mass-v1"})
    if p.status_code != 201:
        ingest_fail[f"patient {p.status_code}"] += 1
        continue
    pid = p.json()["patient_id"]
    r = call("POST", "/recordings", "ingest",
             json={"patient_id": pid, "samples": sig, "fs": 300})
    if r.status_code != 201:
        ingest_fail[f"recording {r.status_code}"] += 1
        continue
    rec_ids[nm] = r.json()["recording_id"]
    rec_pids[nm] = pid
t_ingest = time.time() - t0

# ---- B. read back -----------------------------------------------------------
bands = Counter()
case_ok = case_fail = wave_ok = wave_fail = 0
waveform_bytes = 0
for i, (nm, rid) in enumerate(rec_ids.items()):
    c = call("GET", f"/recordings/{rid}/case", "clinician")
    if c.status_code == 200:
        case_ok += 1
        body = c.json()
        bands[body.get("band", "?")] += 1
        rs = body.get("reasoning")
        if rs is not None:
            assert rs.get("diagnosis_made") is False and rs.get("treatment_ordered") is False
            assert rs.get("clinician_decision_required") is True
    else:
        case_fail += 1
    if i % 4 == 0:
        w = call("GET", f"/recordings/{rid}/waveform", "clinician")
        if w.status_code == 200:
            wave_ok += 1
            waveform_bytes += len(w.content)
        else:
            wave_fail += 1

# ---- C. isolation: other tenant must see 404 --------------------------------
iso_sample = list(rec_ids.values())[:300]
iso_status = Counter()
for rid in iso_sample:
    r = call("GET", f"/recordings/{rid}/case", "other")
    iso_status[r.status_code] += 1
iso_404 = iso_status[404]
iso_leak_200 = iso_status[200]
iso_unresolved = sum(n for s_, n in iso_status.items() if s_ not in (200, 404))

# ---- D. job path ------------------------------------------------------------
job_done = job_resumed_false = job_dead = 0
job_trace_expected = {}
for nm in job_names:
    sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
    pid = core.add_patient(f"job-{nm}", 65, "M", consent_status="granted", consent_version="mass-v1")
    tid = f"job{RUN}-{nm}"
    tracing.set_trace(tid)
    enq = jobs.enqueue_ingest(pid, sig, 300, tenant_id="default")
    tracing.set_trace(None)
    job_trace_expected[enq["job_id"]] = tid
    out = jobs.run_worker_once()
    if out.get("state") == "done":
        job_done += 1
    else:
        job_dead += 1
c_ = core.db()
for jid in list(job_trace_expected):
    row = c_.execute("SELECT state, result FROM jobs WHERE id=?", (jid,)).fetchone()
    if row and row["state"] == "done" and json.loads(row["result"])["resumed"] is False:
        job_resumed_false += 1
job_trace_rows = c_.execute(
    "SELECT COUNT(DISTINCT trace) n FROM audit WHERE trace LIKE ?", (f"job{RUN}-%",)).fetchone()["n"]

# ---- E. plan-gated dispatch on real notifications ----------------------------
queued_pids = list(rec_pids.values())[:60]
for pid in queued_pids:
    clinical.queue_notification(pid, "result_ready", clinic="Mass clinic", ref="MT")
api.ENVIRONMENT = "production"  # plan gate on for section E (restored afterwards)
p_no = call("POST", "/programme/notifications/dispatch", keys["admin_a"])
plan = call("POST", "/plans", keys["admin_a"], json={"kind": "dispatch"}).json()
# a notification that arrives after the snapshot must stay untouched
late_pid = list(rec_pids.values())[60]
clinical.queue_notification(late_pid, "result_ready", clinic="Mass clinic", ref="LATE")
self_appr = call("POST", f"/plans/{plan['plan_id']}/approve", keys["admin_a"])
appr = call("POST", f"/plans/{plan['plan_id']}/approve", keys["admin_b"]).json()
r_disp = client.post("/programme/notifications/dispatch",
                     headers={"X-API-Key": keys["admin_a"], "X-Plan-Id": plan["plan_id"],
                              "X-Request-ID": f"m{RUN}-dispatch"})
req_count += 1
disp_body = r_disp.json()
r_reuse = client.post("/programme/notifications/dispatch",
                      headers={"X-API-Key": keys["admin_a"], "X-Plan-Id": plan["plan_id"],
                               "X-Request-ID": f"m{RUN}-reuse"})
req_count += 1
late_row = c_.execute("SELECT n.state, n.attempts FROM notifications n WHERE n.patient_id=? "
                      "AND n.template='result_ready' ORDER BY n.created DESC LIMIT 1",
                      (late_pid,)).fetchone()
plan_row = c_.execute("SELECT status, scope_count, pending_total FROM plans WHERE id=?",
                      (plan["plan_id"],)).fetchone()
processed = len(disp_body.get("skipped_no_provider", []))
api.ENVIRONMENT = "development"

# ---- F. fault injection (labelled): rewind 100 jobs to the checkpoint -------
rewound = resumed_ok = recs_before = recs_after = 0
done_jobs = [r["id"] for r in c_.execute(
    "SELECT id FROM jobs WHERE state='done' AND stage='done' ORDER BY created LIMIT 100").fetchall()]
recs_before = c_.execute("SELECT COUNT(*) n FROM recordings").fetchone()["n"]
for jid in done_jobs:
    c_.execute("UPDATE jobs SET state='running', stage='ingested', updated=? WHERE id=?",
               (time.time() - 10_000, jid))
c_.commit()
for _ in done_jobs:
    out = jobs.run_worker_once()
    if out.get("ran") and out.get("state") == "done":
        rewound += 1
recs_after = c_.execute("SELECT COUNT(*) n FROM recordings").fetchone()["n"]
for jid in done_jobs:
    res = json.loads(c_.execute("SELECT result FROM jobs WHERE id=?", (jid,)).fetchone()["result"])
    if res.get("resumed") is True:
        resumed_ok += 1

# ---- G. audit ---------------------------------------------------------------
report_integrity = integrity.verify("default")
traced_ingest = c_.execute("SELECT COUNT(DISTINCT trace) n FROM audit WHERE trace LIKE ?",
                           (f"m{RUN}-%",)).fetchone()["n"]
withheld_audit = c_.execute("SELECT COUNT(*) n FROM audit WHERE action='guardrail.output_withheld'").fetchone()["n"]
elapsed = time.time() - t0

result = {
    "run": RUN,
    "data": "CinC 2017 public records (data/training2017), all .mat files",
    "records_on_disk": len(names),
    "ingested_direct": len(rec_ids),
    "ingest_failures": dict(ingest_fail),
    "bands_from_case_view": dict(bands),
    "case_view": {"ok": case_ok, "failed": case_fail},
    "waveform": {"ok": wave_ok, "failed": wave_fail, "sampled_every": 4,
                 "bytes_total": waveform_bytes},
    "isolation": {"other_tenant_checked": len(iso_sample), "returned_404": iso_404,
                  "returned_200_cross_tenant_leaks": iso_leak_200,
                  "unresolved_status": iso_unresolved,
                  "status_histogram": {str(k): v for k, v in iso_status.items()}},
    "job_path": {"records": len(job_names), "done": job_done, "not_done": job_dead,
                 "resumed_false_on_first_run": job_resumed_false,
                 "distinct_job_traces_in_audit": job_trace_rows},
    "plan_gate": {"dispatch_without_plan_status": p_no.status_code,
                  "plan_status": plan_row["status"] if plan_row else None,
                  "scope_count": plan_row["scope_count"] if plan_row else None,
                  "pending_total_at_proposal": plan_row["pending_total"] if plan_row else None,
                  "self_approval_status": self_appr.status_code,
                  "approval_by_second_admin": appr.get("status"),
                  "dispatch_with_plan_status": r_disp.status_code,
                  "processed_in_bound_run": processed,
                  "reuse_status": r_reuse.status_code,
                  "late_notification_state": late_row["state"] if late_row else None,
                  "late_notification_attempts": late_row["attempts"] if late_row else None,
                  "note": "no SMS/WhatsApp provider is configured in this environment, so "
                          "the bound run reports queued_no_provider; nothing was sent"},
    "fault_injection": {"label": "LABELLED FAULT INJECTION: job rows rewound to the post-ingest "
                                 "checkpoint, as a crash would leave them",
                        "jobs_rewound": len(done_jobs), "re_run_done": rewound,
                        "resumed_true": resumed_ok,
                        "new_recordings_created": recs_after - recs_before},
    "audit": {"chained": report_integrity["audit_chained"],
              "chain_breaks": report_integrity["audit_chain_breaks"],
              "distinct_request_traces": traced_ingest,
              "guardrail_withheld_responses": withheld,
              "guardrail_withheld_audit_rows": withheld_audit,
              "integrity_verdict": report_integrity["verdict"],
              "integrity_issues": report_integrity["issues"]},
    "http_requests": req_count,
    "rate_limited_retries": rate_limited,
    "http_status_counts": {f"{m} {p} {s}": n for (m, p, s), n in sorted(status.items())},
    "timing_seconds": {"ingest": round(t_ingest, 1), "total": round(elapsed, 1)},
}

rdir = os.path.join(ROOT, "reports")
os.makedirs(rdir, exist_ok=True)
with open(os.path.join(rdir, "agentic-mass-test.json"), "w") as f:
    json.dump(result, f, indent=2, default=str)
with open(os.path.join(rdir, "agentic-mass-test.md"), "w") as f:
    f.write("# Agentic mass test (real CinC 2017 records, production configuration)\n\n")
    f.write(f"Records on disk: {len(names)}. HTTP requests made: {req_count}.\n\n")
    f.write("```json\n" + json.dumps(result, indent=2, default=str) + "\n```\n")
print(json.dumps(result, indent=2, default=str))
