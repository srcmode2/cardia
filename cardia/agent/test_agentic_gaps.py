"""Tests for the four agentic gaps: trace IDs, guardrails, plan review and
checkpointed jobs. Real ECG records only (data/ecg_afib_real.csv)."""
import importlib
import numpy as np
import pytest
from . import core, jobs, plans, tracing

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))

KEYS = ("ik:ingest:worker,ck:clinician:dr,ak:admin:root,"
        "ak2:admin:second,rk:readonly:ro")


def _client(monkeypatch, env=None):
    monkeypatch.setenv("CARDIA_API_KEYS", KEYS)
    monkeypatch.delenv("CARDIA_CASE_VIEW", raising=False)
    from agent import api
    importlib.reload(api)
    if env is not None:
        monkeypatch.setattr(api, "ENVIRONMENT", env)
    from fastapi.testclient import TestClient
    return api, TestClient(api.app)


def _patient(cl):
    return cl.post("/patients", json={"name": "AG", "age": 70, "sex": "F",
                                      "consent_status": "granted",
                                      "consent_version": "v1"},
                   headers={"X-API-Key": "ik"}).json()["patient_id"]


def _audit_details(like):
    c = core.db()
    return [r["detail"] for r in c.execute(
        "SELECT detail FROM audit WHERE detail LIKE ?", (like,)).fetchall()]


def _audit_trace(trace):
    c = core.db()
    return c.execute("SELECT COUNT(*) n FROM audit WHERE trace=?", (trace,)).fetchone()["n"]


# ---- gap 1: trace IDs ------------------------------------------------------

def test_valid_request_id_is_the_trace_and_reaches_the_audit_trail(monkeypatch):
    _, cl = _client(monkeypatch)
    r = cl.post("/patients", json={"name": "T", "age": 50, "sex": "F",
                                   "consent_status": "granted", "consent_version": "v1"},
                headers={"X-API-Key": "ik", "X-Request-ID": "trace-abc-123"})
    assert r.status_code == 201
    assert r.headers["X-Request-ID"] == "trace-abc-123"
    assert _audit_trace("trace-abc-123"), "audit row must carry the trace"


def test_traced_chain_still_verifies(monkeypatch):
    from agent import integrity
    _, cl = _client(monkeypatch)
    cl.post("/patients", json={"name": "C", "age": 50, "sex": "F",
                               "consent_status": "granted", "consent_version": "v1"},
            headers={"X-API-Key": "ik", "X-Request-ID": "chain-check-1"})
    assert _audit_trace("chain-check-1")
    report = integrity.verify("default")
    assert report["audit_chained"] > 0 and report["audit_chain_breaks"] == 0, report


def test_invalid_request_id_is_replaced_and_cannot_inject(monkeypatch):
    _, cl = _client(monkeypatch)
    evil = "x y\nFAKE|AUDIT"
    r = cl.post("/patients", json={"name": "T", "age": 50, "sex": "F",
                                   "consent_status": "granted", "consent_version": "v1"},
                headers={"X-API-Key": "ik", "X-Request-ID": evil})
    assert r.status_code == 201
    assert r.headers["X-Request-ID"] != evil
    assert tracing.accept(evil) != evil
    assert not _audit_details("%FAKE|AUDIT%")


def test_job_carries_the_accepting_trace_to_the_worker(monkeypatch, tmp_path):
    api, cl = _client(monkeypatch)
    pid = _patient(cl)
    tracing.set_trace("job-trace-1")
    enq = jobs.enqueue_ingest(pid, AFIB, 300, tenant_id="default")
    tracing.set_trace(None)
    assert enq["job_id"]
    assert jobs.run_worker_once()["ran"]
    assert _audit_trace("job-trace-1"), "worker audit rows must carry the job's trace"


# ---- gap 2: guardrails -----------------------------------------------------

def test_input_guardrail_refuses_non_json_writes(monkeypatch):
    _, cl = _client(monkeypatch)
    r = cl.post("/patients", content=b"name=x&age=3",
                headers={"X-API-Key": "ik", "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415


# ---- gap 3: plan review ----------------------------------------------------

def test_plan_needs_a_different_approver_and_is_consumed_once(monkeypatch):
    _, cl = _client(monkeypatch)
    p = cl.post("/plans", json={"kind": "dispatch"}, headers={"X-API-Key": "ak"})
    assert p.status_code == 201
    pid = p.json()["plan_id"]
    self_approve = cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak"})
    assert self_approve.status_code == 409  # two-person rule
    ok = cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak2"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"


def test_plan_expires_and_refuses_the_wrong_kind_or_tenant():
    p = plans.propose("dispatch", "default", "root", now=1000.0)
    with pytest.raises(core.InputError, match="expired"):
        plans.approve(p["plan_id"], "default", "second", now=1000.0 + plans.PLAN_WINDOW_S + 1)
    q = plans.propose("dispatch", "default", "root", now=2000.0)
    plans.approve(q["plan_id"], "default", "second", now=2001.0)
    with pytest.raises(core.InputError, match="plan is for dispatch"):
        plans.consume(q["plan_id"], "sweep", "default", "root", now=2002.0)
    with pytest.raises(ValueError):
        plans.consume(q["plan_id"], "dispatch", "other", "root", now=2002.0)
    with pytest.raises(core.InputError, match="plan kind"):
        plans.propose("sweep", "default", "root", now=2003.0)


def test_production_sweep_stays_unattended_and_dispatch_needs_a_plan(monkeypatch):
    _, cl = _client(monkeypatch, env="production")
    # the cron sweep is not plan-gated (runbook: unattended escalation)
    assert cl.post("/sweep", headers={"X-API-Key": "ak"}).status_code == 200
    # patient-facing dispatch is gated
    assert cl.post("/programme/notifications/dispatch", headers={"X-API-Key": "ak"}).status_code == 409


def test_production_dispatch_plan_is_consumed_once(monkeypatch):
    _, cl = _client(monkeypatch, env="production")
    pid = cl.post("/plans", json={"kind": "dispatch"}, headers={"X-API-Key": "ak"}).json()["plan_id"]
    cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak2"})
    url = "/programme/notifications/dispatch"
    assert cl.post(url, headers={"X-API-Key": "ak", "X-Plan-Id": pid}).status_code == 200
    assert cl.post(url, headers={"X-API-Key": "ak", "X-Plan-Id": pid}).status_code == 409


def test_dispatch_with_empty_approved_scope_sends_nothing(monkeypatch):
    _, cl = _client(monkeypatch, env="production")
    pid = cl.post("/plans", json={"kind": "dispatch"}, headers={"X-API-Key": "ak"}).json()["plan_id"]
    cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak2"})
    r = cl.post("/programme/notifications/dispatch", headers={"X-API-Key": "ak", "X-Plan-Id": pid})
    assert r.status_code == 200 and r.json()["sent"] == 0


# ---- gap 4: checkpointed jobs ---------------------------------------------

def test_dispatch_plan_binds_to_the_reviewed_notifications(monkeypatch):
    """Real outbox: notifications queued through clinical.queue_notification.
    A notification queued AFTER the plan snapshot must not be dispatched."""
    from . import clinical, notify
    api, cl = _client(monkeypatch)
    pids = []
    for i in range(3):
        pid = _patient(cl)
        pids.append(pid)
        clinical.queue_notification(pid, "result_ready", clinic="Clinic", ref=f"R{i}")
    plan = plans.propose("dispatch", "default", "root")
    assert plan["scope_count"] == 3 and plan["pending_total"] == 3
    late_pid = _patient(cl)
    clinical.queue_notification(late_pid, "result_ready", clinic="Clinic", ref="LATE")
    plans.approve(plan["plan_id"], "default", "second")
    ids = plans.consume(plan["plan_id"], "dispatch", "default", "root")
    assert len(ids) == 3
    c = core.db()
    late_id = c.execute("SELECT id FROM notifications WHERE patient_id=? ", (late_pid,)).fetchone()["id"]
    assert late_id not in ids
    out = notify.dispatch_outbox("default", actor="root", only_ids=ids)
    # the late notification was not touched by the plan-bound run
    late_state = c.execute("SELECT state, attempts FROM notifications WHERE id=?", (late_id,)).fetchone()
    assert late_state["state"] in notify.PENDING_STATES
    assert (late_state["attempts"] or 0) == 0
    processed = [x.get("notification_id", x) if isinstance(x, dict) else x
                 for x in out["skipped_no_provider"]]
    assert len(processed) == 3, out
    assert late_id not in processed


def test_dispatch_rejects_malformed_only_ids():
    from . import notify
    with pytest.raises(core.InputError):
        notify.dispatch_outbox("default", only_ids=[])
    with pytest.raises(core.InputError):
        notify.dispatch_outbox("default", only_ids=["x" * 65])
    with pytest.raises(core.InputError):
        notify.dispatch_outbox("default", only_ids="not-a-list")




def test_coverage_counts_unreadable_as_not_screened_on_real_records(monkeypatch):
    """Real data only: a real AF recording (readable) and the first real CinC
    recording the quality gate rejects (found by ingesting real records)."""
    import os
    from . import clinical, coverage as cov
    from scipy.io import loadmat
    monkeypatch.setenv("CARDIA_DB", os.environ["CARDIA_DB"])
    afib = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
    pa = core.add_patient("cov-afib", 70, "F", consent_status="granted", consent_version="v1")
    ra = clinical.ingest_with_safety(pa, afib, 300)
    assert ra["band"] in ("low", "borderline", "high")
    data = "data/training2017"
    pb = None
    for nm in sorted(f[:-4] for f in os.listdir(data) if f.endswith(".mat"))[:200]:
        sig = loadmat(os.path.join(data, nm + ".mat"))["val"][0].astype(float).tolist()
        cand = core.add_patient(f"cov-{nm}", 70, "F", consent_status="granted", consent_version="v1")
        r = clinical.ingest_with_safety(cand, sig, 300)
        if r["band"] == "unreadable":
            pb = cand
            break
    assert pb is not None, "no unreadable real record in the first 200 CinC records"
    out = cov.coverage("default")
    assert out["patients_total"] >= 2
    assert out["patients_never_successfully_screened"] >= 1
    assert out["patients_with_readable_screening"] >= 1
    assert out["open_rerecord_tasks"] >= 1
    assert out["readable_share"] is not None and 0 < out["readable_share"] < 1
