import os, tempfile
# DB isolation owned by conftest.py (per-test temp DB)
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

def test_job_key_reuse_different_payload_rejected():
    # Regression: same (tenant,key) with another patient's trace was
    # silently reported duplicate and the recording dropped.
    p1 = core.add_patient("Job One", age=70, consent_status="granted")
    p2 = core.add_patient("Job Two", age=70, consent_status="granted")
    j = jobs.enqueue_ingest(p1, load("A00004"), 300, idempotency_key="dup-k")
    again = jobs.enqueue_ingest(p1, load("A00004"), 300, idempotency_key="dup-k")
    assert again["duplicate"] is True and again["job_id"] == j["job_id"]
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest(p2, load("A00001"), 300, idempotency_key="dup-k")
    # mismatch still rejected after completion (payload cleared, hash kept)
    assert jobs.run_worker_once()["state"] == "done"
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest(p2, load("A00001"), 300, idempotency_key="dup-k")

def test_dead_letter_clears_waveform_payload_and_envelope_validated():
    jobs.enqueue_ingest("no-such-patient", load("A00004"), 300,
                        idempotency_key="dead-k")
    for _ in range(3):
        out = jobs.run_worker_once()
    assert out["state"] == "dead_letter"
    row = core.db().execute(
        "SELECT payload FROM jobs WHERE idempotency_key='dead-k'").fetchone()
    assert row["payload"] == "{}"
    with pytest.raises(core.InputError):
        jobs.accept_offline({"body": "{}"})
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest("p", load("A00004"), 300,
                            tenant_id="bad\ntenant", idempotency_key="t-k")

def test_enqueue_validates_payload_bounds():
    pid = core.add_patient("Bounds", 70, consent_status="granted")
    sig = load("A00004")
    for bad in (lambda: jobs.enqueue_ingest(pid, [0.1] * 300001, 300),
                lambda: jobs.enqueue_ingest(pid, sig, True),
                lambda: jobs.enqueue_ingest(pid, sig, "300"),
                lambda: jobs.enqueue_ingest(123, sig, 300),
                lambda: jobs.enqueue_ingest(pid, ["x"] * 9000, 300),
                lambda: jobs.offline_envelope(pid, sig, 300, "dev\nFORGED")):
        with pytest.raises(core.InputError):
            bad()
    # valid real trace still enqueues
    assert jobs.enqueue_ingest(pid, sig, 300)["state"] == "pending"

def test_notification_template_vars_no_control_chars():
    from agent import clinical
    pid = core.add_patient("Notify", 70, consent_status="granted")
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "appointment_reminder",
                                    clinic="X\nDiagnosis: AFib", when="tomorrow")

def test_offline_envelope_preserves_symptoms_and_lead():
    import numpy as np
    from agent import core, jobs
    pid = core.add_patient("Offline Urgent", 70, consent_status="granted")
    sig = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",", skiprows=1)[:9000])
    env = jobs.offline_envelope(pid, sig, 300, "dev1",
                                symptoms={"syncope": True}, lead_config="lead_i")
    assert jobs.accept_offline_tracked(env)["sync_state"] == "pending_upload"
    assert jobs.run_worker_once()["state"] == "done"
    kinds = [t["kind"] for t in core.queue(limit=50)]
    assert "urgent_symptom_review" in kinds  # offline syncope not dropped

def test_enqueue_same_key_different_lead_not_duplicate():
    import numpy as np, pytest
    from agent import core, jobs
    sig = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",",
                          skiprows=1)[:9000])
    a = jobs.enqueue_ingest("p1", sig, 300, idempotency_key="leadk",
                            lead_config="lead_i")
    assert jobs.enqueue_ingest("p1", sig, 300, idempotency_key="leadk",
                               lead_config="lead_i")["duplicate"]
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest("p1", sig, 300, idempotency_key="leadk",
                            lead_config="v5")

def test_enqueue_and_envelope_bogus_lead_fail_fast():
    import numpy as np, pytest
    from agent import core, jobs
    pid = core.add_patient("Lead Jobs", 70, consent_status="granted")
    sig = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",",
                          skiprows=1)[:9000])
    for bad in (123, True, "bogus_lead", "x" * 40):
        with pytest.raises(core.InputError):
            jobs.enqueue_ingest(pid, sig, 300, lead_config=bad)
        with pytest.raises(core.InputError):
            jobs.offline_envelope(pid, sig, 300, "dev1", lead_config=bad)
    # alias canonicalises: MLII then mlii same key = duplicate, not conflict
    a = jobs.enqueue_ingest(pid, sig, 300, idempotency_key="aliaslead",
                            lead_config="MLII")
    assert jobs.enqueue_ingest(pid, sig, 300, idempotency_key="aliaslead",
                               lead_config="mlii")["duplicate"]

def test_offline_content_dedupe_and_sync_state_honesty():
    # Regression: same envelope body under a new local_id created a
    # duplicate job/recording; non-checksum rejections were labelled
    # rejected_checksum; dead_letter counted as checksum failure.
    import hashlib
    pid = core.add_patient("Dedupe Test", age=68, consent_status="granted")
    env = jobs.offline_envelope(pid, load("A00001"), 300, "device-d")
    r1 = jobs.accept_offline_tracked(env)
    env2 = dict(env); env2["local_id"] = "regenerated-key"
    r2 = jobs.accept_offline_tracked(env2)
    assert r2["sync_state"] == "duplicate_suppressed"
    assert r2["job_id"] == r1["job_id"]
    body = "{}"
    malformed = {"body": body, "local_id": "m1",
                 "checksum": hashlib.sha256(body.encode()).hexdigest()}
    assert jobs.accept_offline_tracked(malformed)["sync_state"] == "rejected_invalid"
    bad_sum = dict(env); bad_sum["checksum"] = "0" * 64
    assert jobs.accept_offline_tracked(bad_sum)["sync_state"] == "rejected_checksum"
    # dead-letter job reads as dead_letter, never rejected_checksum
    jobs.enqueue_ingest("nonexistent-patient", load("A00004"), 300)
    for _ in range(4):
        jobs.run_worker_once()
    s = jobs.sync_status()["sync_states"]
    assert s["dead_letter"] == 1 and s["rejected_checksum"] == 0

def test_offline_envelope_body_cap_and_fail_fast_creation():
    # Regression: accept_offline hashed/JSON-parsed an unbounded body
    # (padded upload = unbounded sync-time work), and offline_envelope
    # happily wrapped garbage patient/samples/fs into an envelope
    # that could never sync. Body now capped at the API's 20MB
    # before checksum/parse; creation validates like enqueue.
    import hashlib
    pid = core.add_patient("Envelope Cap", age=67, consent_status="granted")
    big = " " * (jobs.MAX_ENVELOPE_BODY_BYTES + 1)
    env = {"body": big, "local_id": "big1",
           "checksum": hashlib.sha256(big.encode()).hexdigest()}
    assert jobs.accept_offline_tracked(env)["sync_state"] == "rejected_invalid"
    with pytest.raises(core.InputError):
        jobs.accept_offline(env)
    sig = load("A00001")
    for bad_pid, bad_sig, bad_fs in ((123, sig, 300), (pid, "notsamples", 300),
                                     (pid, sig, "300"), (pid, [True] * 3000, 300),
                                     (pid, sig * 100, 300)):
        with pytest.raises(core.InputError):
            jobs.offline_envelope(bad_pid, bad_sig, bad_fs, "dev1")
    # clean real trace still envelopes, accepts and runs
    env = jobs.offline_envelope(pid, sig, 300, "dev1")
    assert jobs.accept_offline_tracked(env)["sync_state"] == "pending_upload"
    assert jobs.run_worker_once()["state"] == "done"

def test_corrupt_job_payload_dead_letters_not_head_of_line_block():
    # Regression: json.loads sat outside the worker try, so one corrupt
    # payload row crashed run_worker_once before attempts incremented;
    # stale-claim recovery re-crashed on the same oldest job forever,
    # blocking every later (valid) recording behind it.
    import time
    pid = core.add_patient("Corrupt Job", age=70, consent_status="granted")
    good = jobs.enqueue_ingest(pid, load("A00001"), 300)
    c = core.db(); jobs._ensure(c)
    c.execute("INSERT INTO jobs(id,kind,payload,state,attempts,max_attempts,"
              "created,updated,tenant_id,idempotency_key,payload_hash) "
              "VALUES('corrupt1','ingest','{not json','pending',NULL,NULL,"
              "?,?,'default','k-corrupt','h1')",
              (time.time() - 100, time.time() - 100))
    c.execute("INSERT INTO jobs(id,kind,payload,state,attempts,max_attempts,"
              "created,updated,tenant_id,idempotency_key,payload_hash) "
              "VALUES('corrupt2','ingest','[1,2]','running',0,3,"
              "?,NULL,'default','k-corrupt2','h2')",
              (time.time() - 90,))
    c.commit()
    states = [jobs.run_worker_once().get("state") for _ in range(8)]
    assert "done" in states  # valid job behind corrupt rows still ran
    rows = {r["id"]: r["state"] for r in
            c.execute("SELECT id,state FROM jobs").fetchall()}
    assert rows["corrupt1"] == "dead_letter"
    assert rows["corrupt2"] == "dead_letter"  # NULL updated recovered
    assert rows[good["job_id"]] == "done"
    # corrupt payload cleared on dead-letter (data minimisation)
    assert c.execute("SELECT payload FROM jobs WHERE id='corrupt1'"
                     ).fetchone()["payload"] == "{}"

def test_deleted_patient_not_resurrected_by_queued_job():
    # Regression: delete_patient_data left pending ingest jobs (full
    # waveform payload) in place; the worker then recreated a
    # recording + queue tasks for the tombstoned patient. Deletion
    # must purge queued jobs, and ingest must refuse a deleted
    # patient even if a job/upload arrives after deletion.
    from agent import clinical
    pid = core.add_patient("Delete Job", age=70, consent_status="granted")
    jobs.enqueue_ingest(pid, load("A00001"), 300, idempotency_key="del-k")
    out = clinical.delete_patient_data(pid, "admin1")
    assert out["jobs_deleted"] == 1
    assert jobs.run_worker_once() == {"ran": False}
    c = core.db()
    assert c.execute("SELECT COUNT(*) n FROM recordings WHERE patient_id=?",
                     (pid,)).fetchone()["n"] == 0
    assert core.queue() == []
    # post-deletion upload/job cannot resurrect either
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(pid, load("A00001"), 300)
    # enqueue now fail-fast for tombstones: queueing would retain the
    # waveform payload in the job row until dead-letter
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest(pid, load("A00004"), 300, idempotency_key="del-k2")
    assert jobs.run_worker_once() == {"ran": False}
    assert c.execute("SELECT COUNT(*) n FROM recordings WHERE patient_id=?",
                     (pid,)).fetchone()["n"] == 0

def test_corrupt_job_attempts_and_stale_crash_loop_bounded():
    # Regression: attempts=-100 stayed pending ~103 runs (oldest job,
    # head-of-line blocking later recordings, waveform retained),
    # max_attempts=10**9 was unbounded, and stale-claim recovery
    # never counted an attempt so a worker crashing mid-ingest
    # re-ran the same job every 15 min forever. All verified live.
    import json, time
    pid = core.add_patient("Bound Job", age=70, consent_status="granted")
    good = jobs.enqueue_ingest(pid, load("A00001"), 300)
    c = core.db(); jobs._ensure(c)
    payload = json.dumps({"patient_id": "nope", "samples": [0.0] * 3000,
                          "fs": 300, "tenant_id": "default",
                          "idempotency_key": "k"})
    rows = [("neg", "pending", -100, 3, time.time() - 50),
            ("huge", "pending", 0, 10 ** 9, time.time() - 40),
            ("crashloop", "running", 2, 3, time.time() - 10000),
            ("textupd", "running", 0, 3, "x")]
    for jid, state, att, mx, upd in rows:
        c.execute("INSERT INTO jobs(id,kind,payload,state,attempts,"
                  "max_attempts,created,updated,tenant_id,"
                  "idempotency_key,payload_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (jid, "ingest", payload, state, att, mx,
                   time.time() - 100, upd, "default", "k-" + jid, "h-" + jid))
    c.commit()
    states = [jobs.run_worker_once().get("state") for _ in range(12)]
    assert "done" in states  # valid job behind corrupt rows still ran
    got = {r["id"]: (r["state"], r["attempts"], r["payload"])
           for r in c.execute("SELECT id,state,attempts,payload FROM jobs")}
    assert got["neg"][0] == "dead_letter" and got["neg"][2] == "{}"
    assert got["huge"][0] == "dead_letter" and got["huge"][1] <= 3
    # stale recovery counted the crashed attempt: 2 -> 3 = bound
    assert got["crashloop"][0] == "dead_letter" and got["crashloop"][2] == "{}"
    # non-numeric updated recovered, then bounded like any failure
    assert got["textupd"][0] == "dead_letter"
    assert got[good["job_id"]][0] == "done"

def test_corrupt_job_state_or_kind_not_invisible_or_executed():
    # Regression: state='weird_state' never ran, sync reported it
    # uploaded_unconfirmed, integrity verified 'clean', waveform
    # payload retained indefinitely. Unknown kind would have been
    # executed as an ingest. All verified live on a real AFib trace.
    from agent import integrity
    pid = core.add_patient("Corrupt Job", age=70, consent_status="granted")
    j = jobs.enqueue_ingest(pid, load("A00004"), 300)
    c = core.db()
    c.execute("UPDATE jobs SET state='weird_state' WHERE id=?",
              (j["job_id"],)); c.commit()
    assert jobs.run_worker_once() == {"ran": False}
    s = jobs.sync_status()
    assert s["corrupt_jobs"] == 1
    assert s["sync_states"]["uploaded_unconfirmed"] == 0
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "corrupt_job_state_or_kind" in checks
    # unknown kind: bounded dead-letter, never executed as ingest
    c.execute("UPDATE jobs SET state='pending', kind='garbage' "
              "WHERE id=?", (j["job_id"],)); c.commit()
    states = [jobs.run_worker_once().get("state") for _ in range(3)]
    assert states[-1] == "dead_letter"
    assert c.execute("SELECT COUNT(*) n FROM recordings "
                     "WHERE patient_id=?", (pid,)).fetchone()["n"] == 0
    row = c.execute("SELECT payload FROM jobs WHERE id=?",
                    (j["job_id"],)).fetchone()
    assert row["payload"] == "{}"
