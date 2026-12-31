"""Reliability under failure: restarts, duplicate uploads, interrupted
processing, task recovery. Real traces only (CinC2017 CSV exports).
Subprocess tests kill -9 a real child mid-transaction / mid-job so
recovery is proved across a process boundary, not simulated in-process.
Honest limit: kill -9 proves process-crash recovery; OS/power loss
durability rests on WAL + synchronous=FULL (pinned, asserted here),
not on a power-cut test no CI can run."""
import csv, os, signal, subprocess, sys, threading, time
import pytest
from agent import core, clinical, jobs, integrity

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(name):
    with open(os.path.join(ROOT, "data", name)) as f:
        return [float(r[0]) for r in csv.reader(f) if r]

AFIB = load("ecg_afib_real.csv")      # A00004, high
NORMAL = load("ecg_normal_real.csv")  # A00001, low

def patient(age=72, risk=None):
    return core.add_patient("Reliability Patient", age=age, sex="female",
                            risk=risk or {"hypertension": True},
                            consent_status="granted", consent_version="v1")

def child(code, db):
    env = {**os.environ, "CARDIA_DB": db}
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)

def test_durability_pragmas_pinned():
    c = core.db()
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL

def test_kill_mid_transaction_no_partial_write(tmp_path):
    db = str(tmp_path / "kill.db")
    pid = None
    os.environ["CARDIA_DB"] = db
    try:
        pid = patient()
        # Child: begin write txn, insert a partial recording, kill -9
        # itself before commit. WAL recovery must roll it back whole.
        code = f"""
import os, signal
from agent import core
c = core.db()
c.execute("BEGIN IMMEDIATE")
c.execute("INSERT INTO recordings(id,patient_id,band,state) VALUES('partial1','{pid}','high','awaiting_clinician')")
c.execute("INSERT INTO tasks(id,recording_id,patient_id,kind,priority,due,state) VALUES('partialt','partial1','{pid}','clinician_confirm',9,0,'open')")
os.kill(os.getpid(), signal.SIGKILL)
"""
        r = child(code, db)
        assert r.returncode == -signal.SIGKILL
        c = core.db()
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT COUNT(*) FROM recordings WHERE id='partial1'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM tasks WHERE id='partialt'").fetchone()[0] == 0
        # DB still usable after recovery: real ingest works.
        res = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="after-kill")
        assert res["band"] == "high"
        assert integrity.verify()["verdict"] == "clean"
    finally:
        pass

def test_crash_after_ingest_before_job_done_recovers_once(tmp_path):
    db = str(tmp_path / "job.db"); os.environ["CARDIA_DB"] = db
    pid = patient()
    job = jobs.enqueue_ingest(pid, AFIB, 300, idempotency_key="job-crash-1")
    # Child claims the job, ingests (commits recording+tasks), then
    # dies before marking the job done -- the classic restart window.
    code = f"""
import os, signal, csv
from agent import core, clinical, jobs
c = core.db(); jobs._ensure(c)
c.execute("UPDATE jobs SET state='running', updated=strftime('%s','now')-10000 WHERE id='{job['job_id']}'")
c.commit()
samples = [float(r[0]) for r in csv.reader(open('data/ecg_afib_real.csv')) if r]
clinical.ingest_with_safety('{pid}', samples, 300, idempotency_key='job-crash-1')
os.kill(os.getpid(), signal.SIGKILL)
"""
    r = child(code, db)
    assert r.returncode == -signal.SIGKILL, r.stderr
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM recordings").fetchone()[0] == 1
    tasks_before = c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    # Restart: stale-claim recovery re-runs; idempotent replay must
    # finish the job without a second recording or duplicated tasks.
    out = jobs.run_worker_once()
    assert out["state"] == "done"
    assert c.execute("SELECT COUNT(*) FROM recordings").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == tasks_before
    assert integrity.verify()["verdict"] == "clean"

def test_crash_between_core_and_clinical_commit_restores_extras():
    # High-risk low band: repeat protocol lives in the clinical-layer
    # transaction. Crash after core commit lost it permanently before
    # the fix (verified live); replay must restore urgent+repeat once.
    pid = patient(age=80, risk={"hypertension": True, "diabetes": True,
                                 "prior_stroke": True})
    res = core.ingest(pid, NORMAL, 300, idempotency_key="split-txn")
    assert res["band"] == "low"
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE kind='repeat_recording'").fetchone()[0] == 0
    # Replay (the retry after restart) restores the repeat protocol;
    # urgent symptoms reported on a later duplicate add urgent once.
    # (Repeat is suppressed when urgent present by design: same-day
    # review supersedes the repeat schedule.)
    res2 = clinical.ingest_with_safety(pid, NORMAL, 300,
                                       idempotency_key="split-txn")
    assert res2.get("idempotent_replay")
    clinical.ingest_with_safety(pid, NORMAL, 300,
                                idempotency_key="split-txn",
                                symptoms={"syncope": True})
    kinds = [r[0] for r in c.execute(
        "SELECT kind FROM tasks WHERE recording_id=? ORDER BY kind",
        (res["recording_id"],))]
    assert kinds.count("urgent_symptom_review") == 1
    assert kinds.count("repeat_recording") == 2  # +2d/+4d protocol
    # Duplicate upload again: nothing duplicated, nothing resurrected.
    clinical.ingest_with_safety(pid, NORMAL, 300,
                                idempotency_key="split-txn",
                                symptoms={"syncope": True})
    kinds2 = [r[0] for r in c.execute(
        "SELECT kind FROM tasks WHERE recording_id=?", (res["recording_id"],))]
    assert sorted(kinds2) == sorted(kinds)
    assert c.execute("SELECT COUNT(*) FROM recordings").fetchone()[0] == 1

def test_concurrent_duplicate_uploads_same_key():
    pid = patient()
    results, errors = [], []
    def up():
        try:
            results.append(clinical.ingest_with_safety(
                pid, AFIB, 300, idempotency_key="dup-concurrent"))
        except Exception as e:  # noqa: BLE001 - collected and asserted
            errors.append(e)
    threads = [threading.Thread(target=up) for _ in range(8)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert not errors, errors
    assert len({r["recording_id"] for r in results}) == 1
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM recordings").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE kind='clinician_confirm'").fetchone()[0] == 1
    assert integrity.verify()["audit_chain_breaks"] == 0

def test_duplicate_uploads_different_keys_and_offline_reupload():
    pid = patient()
    j1 = jobs.enqueue_ingest(pid, AFIB, 300, idempotency_key="key-a")
    j2 = jobs.enqueue_ingest(pid, AFIB, 300, idempotency_key="key-b")
    assert j2.get("duplicate") and j2["job_id"] == j1["job_id"]
    env = jobs.offline_envelope(pid, NORMAL, 300, "device-1")
    a1 = jobs.accept_offline_tracked(env)
    env2 = dict(env, local_id="regenerated-local-id")
    a2 = jobs.accept_offline_tracked(env2)
    assert a1["sync_state"] == "pending_upload"
    assert a2["sync_state"] == "duplicate_suppressed"
    while jobs.run_worker_once().get("ran"):
        pass
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM recordings").fetchone()[0] == 2
    assert jobs.sync_status()["sync_states"]["confirmed"] == 2

def test_task_state_survives_restart_no_loss_no_duplication(tmp_path):
    db = str(tmp_path / "tasks.db"); os.environ["CARDIA_DB"] = db
    pid = patient()
    res = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="t1",
                                      symptoms={"chest_pain": True})
    q = core.queue()
    assert q and q[0]["kind"] == "urgent_symptom_review"
    tid = q[0]["id"]
    clinical.acknowledge_task(tid, actor="dr-restart")
    # Escalate as overdue, then "restart": fresh process reads queue.
    core.sweep(now=time.time() + 10 * 86400)
    code = """
from agent import core
q = core.queue()
print([(t['kind'], t.get('acknowledged_by')) for t in q])
print(core.sweep(now=__import__('time').time() + 10*86400))
"""
    r = child(code, db)
    assert r.returncode == 0, r.stderr
    assert "urgent_symptom_review" in r.stdout
    assert "dr-restart" in r.stdout  # ack ownership survived restart
    # Re-sweep after restart must not re-escalate or duplicate tasks.
    c = core.db()
    n_tasks = c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    core.sweep(now=time.time() + 10 * 86400)
    assert c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == n_tasks
    assert integrity.verify()["verdict"] == "clean"

def test_verify_restore_rejects_schema_incompatible_backup(tmp_path):
    """Four table names are not a restorable backup: a foreign/crafted
    SQLite file verified restorable=True before this fix. Restore
    verification must require the current schema and no orphans."""
    import sqlite3
    from agent import backup
    fake = str(tmp_path / "fake.db")
    c = sqlite3.connect(fake)
    for t in ("patients", "recordings", "tasks", "audit"):
        c.execute(f"CREATE TABLE {t}(id TEXT)")
    c.execute("INSERT INTO patients VALUES('p1')"); c.commit(); c.close()
    v = backup.verify_restore(fake)
    assert v["restorable"] is False and v["schema_ok"] is False
    assert "recordings" in v["missing"]
    # Genuine backup of a live DB with a real trace verifies restorable.
    pid = patient()
    clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="bk1")
    real = backup.backup(str(tmp_path / "real.db"))
    v = backup.verify_restore(real["path"])
    assert v["restorable"] is True and v["schema_ok"] is True
    assert v["orphans"] == {} and v["counts"]["recordings"] >= 1
    # Orphaned rows in an otherwise schema-complete copy: not restorable.
    c = sqlite3.connect(real["path"])
    c.execute("PRAGMA foreign_keys=OFF")
    c.execute("DELETE FROM patients"); c.commit(); c.close()
    v = backup.verify_restore(real["path"])
    assert v["restorable"] is False and v["orphans"]

def test_verify_restore_rejects_tampered_backup_content(tmp_path):
    """Schema+orphans are not content integrity: editing an audit
    detail or waveform bytes inside a backup copy verified
    restorable=True before this fix. Restore verification must
    recompute the audit hash chain and waveform hashes."""
    import shutil, sqlite3, zlib
    from agent import backup
    pid = patient()
    clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="bk2")
    real = backup.backup(str(tmp_path / "real2.db"))
    v = backup.verify_restore(real["path"])
    assert v["restorable"] is True
    assert v["audit_chain_breaks"] == 0 and v["audit_unchained"] == 0
    assert v["waveform_hash_mismatches"] == 0
    # Tampered audit detail in the copy: chain break, not restorable.
    tampered = str(tmp_path / "tampered-audit.db")
    shutil.copy(real["path"], tampered)
    c = sqlite3.connect(tampered)
    c.execute("UPDATE audit SET detail='forged' WHERE id="
              "(SELECT MIN(id) FROM audit WHERE entry_hash IS NOT NULL)")
    c.commit(); c.close()
    v = backup.verify_restore(tampered)
    assert v["restorable"] is False and v["audit_chain_breaks"] >= 1
    # Nulling entry_hash to evade the chain: unchained, not restorable.
    nulled = str(tmp_path / "nulled-audit.db")
    shutil.copy(real["path"], nulled)
    c = sqlite3.connect(nulled)
    c.execute("UPDATE audit SET entry_hash=NULL WHERE id="
              "(SELECT MAX(id) FROM audit)")
    c.commit(); c.close()
    v = backup.verify_restore(nulled)
    assert v["restorable"] is False and v["audit_unchained"] >= 1
    # Tampered waveform bytes: hash mismatch, not restorable.
    wav = str(tmp_path / "tampered-waveform.db")
    shutil.copy(real["path"], wav)
    c = sqlite3.connect(wav)
    c.execute("UPDATE waveforms SET compressed=?",
              (zlib.compress(b"forged-samples"),))
    c.commit(); c.close()
    v = backup.verify_restore(wav)
    assert v["restorable"] is False and v["waveform_hash_mismatches"] >= 1

def test_verify_restore_rejects_downgraded_recording_in_backup(tmp_path):
    """Editing recordings.band/state in the backup alone (high->low,
    closed_routine) left audit chain and waveform hashes intact and
    verified restorable=True; restoring would resurrect a downgraded
    screening-positive. Column/detail/locked-threshold/provenance
    copies must agree."""
    import shutil, sqlite3
    from agent import backup
    pid = patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="bk3")
    assert r["band"] == "high"
    real = backup.backup(str(tmp_path / "real3.db"))
    v = backup.verify_restore(real["path"])
    assert v["restorable"] is True and v["content_mismatches"] == 0
    downgraded = str(tmp_path / "downgraded.db")
    shutil.copy(real["path"], downgraded)
    c = sqlite3.connect(downgraded)
    c.execute("UPDATE recordings SET band='low', state='closed_routine'")
    c.execute("UPDATE tasks SET state='done'")
    c.commit(); c.close()
    v = backup.verify_restore(downgraded)
    assert v["restorable"] is False and v["content_mismatches"] >= 1
    assert v["audit_chain_breaks"] == 0  # chain alone did not catch it
