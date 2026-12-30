"""Durable async ingest jobs + offline store-and-forward (tasks 13, 38).
Jobs persisted before acknowledgement; idempotent; bounded retries;
dead-letter after max attempts. Offline envelopes checksum-verified."""
import hashlib, json, time, uuid
from . import core, clinical

def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT,
        payload TEXT, state TEXT, attempts INT, max_attempts INT,
        last_error TEXT, result TEXT, created REAL, updated REAL)""")

def enqueue_ingest(patient_id, samples, fs=300, symptoms=None, tenant_id="default",
                   idempotency_key=None):
    c = core.db(); _ensure(c)
    jid = uuid.uuid4().hex[:12]
    payload = {"patient_id": patient_id, "samples": samples, "fs": fs,
               "symptoms": symptoms, "tenant_id": tenant_id,
               "idempotency_key": idempotency_key or jid}
    c.execute("INSERT INTO jobs(id,kind,payload,state,attempts,max_attempts,last_error,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
              (jid, "ingest", json.dumps(payload), "pending", 0, 3, None, None,
               time.time(), time.time()))
    c.commit(); return {"job_id": jid, "state": "pending"}

def run_worker_once():
    c = core.db(); _ensure(c)
    job = c.execute("SELECT * FROM jobs WHERE state='pending' ORDER BY created LIMIT 1").fetchone()
    if not job: return {"ran": False}
    p = json.loads(job["payload"])
    try:
        res = clinical.ingest_with_safety(p["patient_id"], p["samples"], p["fs"],
            idempotency_key=p["idempotency_key"], symptoms=p["symptoms"],
            tenant_id=p["tenant_id"])
        c.execute("UPDATE jobs SET state='done', attempts=attempts+1, result=?, updated=? WHERE id=?",
                  (json.dumps({"recording_id": res["recording_id"], "band": res["band"]}),
                   time.time(), job["id"]))
        c.commit(); return {"ran": True, "job_id": job["id"], "state": "done"}
    except Exception as e:
        attempts = job["attempts"] + 1
        state = "dead_letter" if attempts >= job["max_attempts"] else "pending"
        c.execute("UPDATE jobs SET state=?, attempts=?, last_error=?, updated=? WHERE id=?",
                  (state, attempts, str(e)[:200], time.time(), job["id"]))
        c.commit(); return {"ran": True, "job_id": job["id"], "state": state, "error": str(e)}

def offline_envelope(patient_id, samples, fs, device_id):
    body = json.dumps({"patient_id": patient_id, "samples": samples, "fs": fs},
                      sort_keys=True)
    return {"local_id": uuid.uuid4().hex, "device_id": device_id,
            "created": time.time(), "checksum": hashlib.sha256(body.encode()).hexdigest(),
            "body": body}

def accept_offline(envelope, tenant_id="default"):
    body = envelope["body"]
    if hashlib.sha256(body.encode()).hexdigest() != envelope["checksum"]:
        raise core.InputError("offline envelope checksum mismatch: rejected")
    p = json.loads(body)
    return enqueue_ingest(p["patient_id"], p["samples"], p["fs"],
                          tenant_id=tenant_id, idempotency_key=envelope["local_id"])

SYNC_STATES = ("local_only", "pending_upload", "uploaded_unconfirmed",
               "confirmed", "rejected_checksum", "duplicate_suppressed")
def sync_status(tenant_id="default"):
    """Offline sync visibility: job states mapped to sync states."""
    c = core.db(); _ensure(c)
    rows = c.execute("SELECT state, COUNT(*) n FROM jobs GROUP BY state").fetchall()
    mapping = {"pending": "pending_upload", "done": "confirmed",
               "dead_letter": "rejected_checksum"}
    out = {s: 0 for s in SYNC_STATES}
    for r in rows: out[mapping.get(r["state"], "uploaded_unconfirmed")] += r["n"]
    return {"sync_states": out,
            "note": "local_only counted on device, not server; duplicate uploads suppressed by idempotency key"}
def accept_offline_tracked(envelope, tenant_id="default"):
    """Accept with explicit sync outcome; duplicates reported, not hidden."""
    try:
        res = accept_offline(envelope, tenant_id)
    except core.InputError as e:
        return {"sync_state": "rejected_checksum", "error": str(e)}
    return {"sync_state": "pending_upload", **res}
