import os, tempfile
os.environ.setdefault("CARDIA_DB", tempfile.mktemp(suffix=".db"))
import pytest
from scipy.io import loadmat
from agent import core, jobs
def load(n): return loadmat(f"data/training2017/{n}.mat")["val"][0].astype(float).tolist()
def test_async_job_and_offline():
    pid = core.add_patient("Job Test", age=70, consent_status="granted")
    j = jobs.enqueue_ingest(pid, load("A00004"), 300)
    out = jobs.run_worker_once()
    assert out["state"] == "done"
    env = jobs.offline_envelope(pid, load("A00001"), 300, "device-1")
    jobs.accept_offline(env)
    assert jobs.run_worker_once()["state"] == "done"
    bad = dict(env); bad["body"] = bad["body"] + "x"
    with pytest.raises(core.InputError):
        jobs.accept_offline(bad)
def test_dead_letter():
    j = jobs.enqueue_ingest("nonexistent", load("A00001"), 300)
    for _ in range(3): out = jobs.run_worker_once()
    assert out["state"] == "dead_letter"

def test_sync_states():
    from agent import jobs
    s = jobs.sync_status()
    assert set(s["sync_states"]) == set(jobs.SYNC_STATES)
    bad = jobs.accept_offline_tracked({"body": "{}", "checksum": "0"*64, "local_id": "x"})
    assert bad["sync_state"] == "rejected_checksum"

def test_duplicate_offline_suppressed_and_tenant_scoped_sync():
    pid = core.add_patient("Tenant A Job", age=66, tenant_id="tenant-a")
    env = jobs.offline_envelope(pid, load("A00001"), 300, "device-a")
    r1 = jobs.accept_offline_tracked(env, tenant_id="tenant-a")
    r2 = jobs.accept_offline_tracked(env, tenant_id="tenant-a")
    assert r1["sync_state"] == "pending_upload"
    assert r2["sync_state"] == "duplicate_suppressed"
    assert r2["job_id"] == r1["job_id"]
    a = jobs.sync_status("tenant-a")["sync_states"]
    b = jobs.sync_status("tenant-b")["sync_states"]
    assert a["pending_upload"] >= 1
    assert all(v == 0 for v in b.values()), "tenant-b must not see tenant-a jobs"
    assert jobs.run_worker_once()["state"] == "done"
    # waveform payload cleared from the completed job row
    row = core.db().execute("SELECT payload FROM jobs WHERE id=?",
                            (r1["job_id"],)).fetchone()
    assert row["payload"] == "{}"

def test_stale_claim_recovered():
    import time
    pid = core.add_patient("Stale Claim", age=71, tenant_id="tenant-a")
    j = jobs.enqueue_ingest(pid, load("A00004"), 300, tenant_id="tenant-a")
    c = core.db()
    c.execute("UPDATE jobs SET state='running', updated=? WHERE id=?",
              (time.time() - jobs.STALE_CLAIM_S - 60, j["job_id"]))
    c.commit()
    out = jobs.run_worker_once()
    assert out["job_id"] == j["job_id"] and out["state"] == "done"
