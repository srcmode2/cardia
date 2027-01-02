"""Tests for the four agentic gaps: trace IDs, guardrails, plan review and
checkpointed jobs. Real ECG records only (data/ecg_afib_real.csv)."""
import importlib, time
import numpy as np
import pytest
from . import core, guardrails, jobs, plans, tracing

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


def test_output_guardrail_withholds_an_automated_diagnosis():
    assert guardrails.check_output({"a": {"diagnosis_made": True}}) == ["diagnosis_made=true"]
    assert guardrails.check_output({"x": [{"treatment_ordered": True}]}) == ["treatment_ordered=true"]
    assert guardrails.check_output({"reasoning": {"clinician_decision_required": False}}) == \
        ["clinician_decision_required=false"]


def test_output_guardrail_passes_the_current_no_diagnosis_contract():
    ok = {"reasoning": {"clinician_decision_required": True, "diagnosis_made": False,
                        "treatment_ordered": False}}
    assert guardrails.check_output(ok) == []


def test_output_guardrail_fails_closed_on_uninspectable_bodies():
    obj, reason = guardrails.inspect_body("application/json", b"{not json")
    assert obj is None and reason == "response is not valid JSON"
    obj, reason = guardrails.inspect_body("application/json", b"x" * (guardrails.MAX_INSPECT_BYTES + 1))
    assert obj is None and reason == "response too large to inspect"
    assert guardrails.inspect_body("text/html", b"<p>") == (None, None)


def test_output_guardrail_withholds_end_to_end(monkeypatch):
    api, cl = _client(monkeypatch)
    from fastapi.responses import JSONResponse

    @api.app.get("/__probe_bad_output")
    def _bad():
        return JSONResponse({"reasoning": {"diagnosis_made": True}})

    # A probe route must still declare roles (fail-closed router), so the
    # test declares one for admin only and reaches it through the middleware.
    monkeypatch.setattr(api, "ROUTE_ROLES",
                        [("GET", "/__probe_bad_output", {"admin"})] + api.ROUTE_ROLES)
    r = cl.get("/__probe_bad_output", headers={"X-API-Key": "ak"})
    assert r.status_code == 500
    assert r.json()["detail"] == "response withheld by output guardrail"
    rows = core.db().execute("SELECT detail FROM audit WHERE action='guardrail.output_withheld'").fetchall()
    assert rows and "diagnosis_made=true" in rows[-1]["detail"], "withheld output must be audited"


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
    p = plans.propose("sweep", "default", "root", now=1000.0)
    with pytest.raises(core.InputError, match="expired"):
        plans.approve(p["plan_id"], "default", "second", now=1000.0 + plans.PLAN_WINDOW_S + 1)
    q = plans.propose("sweep", "default", "root", now=2000.0)
    plans.approve(q["plan_id"], "default", "second", now=2001.0)
    with pytest.raises(core.InputError, match="not sweep|dispatch"):
        plans.consume(q["plan_id"], "dispatch", "default", "root", now=2002.0)
    with pytest.raises(ValueError):
        plans.consume(q["plan_id"], "sweep", "other", "root", now=2002.0)


def test_production_bulk_run_refuses_without_an_approved_plan(monkeypatch):
    _, cl = _client(monkeypatch, env="production")
    assert cl.post("/sweep", headers={"X-API-Key": "ak"}).status_code == 409
    pid = cl.post("/plans", json={"kind": "sweep"}, headers={"X-API-Key": "ak"}).json()["plan_id"]
    cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak2"})
    assert cl.post("/sweep", headers={"X-API-Key": "ak", "X-Plan-Id": pid}).status_code == 200
    again = cl.post("/sweep", headers={"X-API-Key": "ak", "X-Plan-Id": pid})
    assert again.status_code == 409  # consumed once


def test_dispatch_with_empty_approved_scope_sends_nothing(monkeypatch):
    _, cl = _client(monkeypatch, env="production")
    pid = cl.post("/plans", json={"kind": "dispatch"}, headers={"X-API-Key": "ak"}).json()["plan_id"]
    cl.post(f"/plans/{pid}/approve", headers={"X-API-Key": "ak2"})
    r = cl.post("/programme/notifications/dispatch", headers={"X-API-Key": "ak", "X-Plan-Id": pid})
    assert r.status_code == 200 and r.json()["sent"] == 0


# ---- gap 4: checkpointed jobs ---------------------------------------------

def test_crashed_job_resumes_from_its_checkpoint_without_reingesting(monkeypatch):
    api, cl = _client(monkeypatch)
    pid = _patient(cl)
    jid = jobs.enqueue_ingest(pid, AFIB, 300, tenant_id="default")["job_id"]
    assert jobs.run_worker_once()["ran"]
    c = core.db()
    first = c.execute("SELECT result FROM jobs WHERE id=?", (jid,)).fetchone()["result"]
    n_before = c.execute("SELECT COUNT(*) n FROM recordings").fetchone()["n"]
    # simulate a worker that died after the ingest checkpoint but before done
    c.execute("UPDATE jobs SET state='running', stage='ingested', updated=? WHERE id=?",
              (time.time() - 10_000, jid))
    c.commit()
    out = jobs.run_worker_once()
    assert out["ran"]
    n_after = c.execute("SELECT COUNT(*) n FROM recordings").fetchone()["n"]
    assert n_after == n_before, "resume must not create a second recording"
    import json
    res = json.loads(c.execute("SELECT result FROM jobs WHERE id=?", (jid,)).fetchone()["result"])
    assert res["resumed"] is True
    assert json.loads(first)["recording_id"] == res["recording_id"]
