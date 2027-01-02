"""Durable async ingest jobs + offline store-and-forward (tasks 13, 38).
Jobs persisted before acknowledgement; idempotent per (tenant, key);
bounded retries; dead-letter after max attempts. Offline envelopes
checksum-verified. Worker claims are atomic (pending->running) so two
workers cannot run the same job; a claim stale >15 min (crashed worker)
returns to pending. On completion the waveform payload is cleared from
the job row (data minimisation; the recording store keeps the trace)."""
import hashlib, json, time, uuid
from . import core, clinical, tracing
from .protocol import normalize_lead_config

def _validate_lead(lead_config):
    # Fail fast at enqueue/envelope, not dead-letter in worker:
    # bogus/non-string lead is caller error, canonical form stored
    # so alias spellings (MLII vs mlii) are same payload identity.
    if lead_config is None:
        return None
    try:
        return normalize_lead_config(lead_config)[0]
    except ValueError as e:
        raise core.InputError(str(e))

STALE_CLAIM_S = 900
MAX_ATTEMPTS = 3

def _attempt_bound(value):
    """Stored max_attempts, clamped to the system bound: a corrupt or
    inflated bound (10**9) must never extend retries beyond 3, and a
    smaller stored bound is honoured. Corrupt/zero/negative falls
    back to the standard bound; unknown attempt HISTORY is handled
    by core.sane_attempts (dead-letter, no fresh retries)."""
    if isinstance(value, int) and not isinstance(value, bool) \
            and 1 <= value <= MAX_ATTEMPTS:
        return value
    return MAX_ATTEMPTS
# Same 20MB ceiling as the API body cap: an offline envelope body is
# hashed and JSON-parsed on accept, so it must be bounded BEFORE
# either, or a padded/corrupt upload forces unbounded memory/CPU
# work at sync time (CWE-400/770).
MAX_ENVELOPE_BODY_BYTES = 20 * 1024 * 1024

def _validate_payload(patient_id, samples, fs):
    if not isinstance(patient_id, str) or not patient_id or len(patient_id) > 64:
        raise core.InputError("patient_id must be a string up to 64 chars")
    if not isinstance(samples, (list, tuple)) or not samples:
        raise core.InputError("samples must be a non-empty list")
    if len(samples) > 300000:  # same 10 min @ 500 Hz cap as API ingest
        raise core.InputError("samples over 300000 cap")
    if any(isinstance(x, (bool, str)) or not isinstance(x, (int, float))
           for x in samples):
        raise core.InputError("samples must be numbers")
    core.validate_recording(list(samples), fs)

def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT,
        payload TEXT, state TEXT, attempts INT, max_attempts INT,
        last_error TEXT, result TEXT, created REAL, updated REAL)""")
    cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    for col in ("tenant_id", "idempotency_key", "payload_hash", "stage"):
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
            except Exception as e:
                if "duplicate column" not in str(e): raise
    # backfill tenant/key for rows written before these columns existed
    for r in c.execute("SELECT id, payload FROM jobs WHERE tenant_id IS NULL").fetchall():
        try:
            p = json.loads(r["payload"] or "{}")
        except Exception:
            p = {}
        c.execute("UPDATE jobs SET tenant_id=?, idempotency_key=? WHERE id=?",
                  (p.get("tenant_id") or "default", p.get("idempotency_key"), r["id"]))
    c.execute("CREATE INDEX IF NOT EXISTS idx_jobs_tenant_key "
              "ON jobs(tenant_id, idempotency_key)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_jobs_state ON jobs(state, created)")

def _payload_hash(patient_id, samples, fs, symptoms, lead_config=None):
    # lead_config is part of payload identity: same key + different lead
    # is a different recording context, not a duplicate to suppress.
    return hashlib.sha256(json.dumps(
        {"patient_id": patient_id, "samples": samples, "fs": fs,
         "symptoms": symptoms, "lead_config": lead_config},
        sort_keys=True, default=str).encode()).hexdigest()

def enqueue_ingest(patient_id, samples, fs=300, symptoms=None, tenant_id="default",
                   idempotency_key=None, lead_config=None):
    tenant_id = core.validate_tenant_id(tenant_id or "default")
    core.clean_text(idempotency_key, "idempotency_key", 64)
    _validate_payload(patient_id, samples, fs)
    clinical.validate_symptoms(symptoms)  # fail fast, not dead-letter
    lead_config = _validate_lead(lead_config)
    c = core.db(); _ensure(c); c.commit()
    # Fail fast for a deleted patient: queueing would retain the full
    # waveform payload in the job row until dead-letter, undoing the
    # erasure for that copy. Unknown patients keep queue-then-fail
    # semantics (offline patient sync may lag); tombstones do not.
    _prow = c.execute("SELECT name FROM patients WHERE id=?",
                      (patient_id,)).fetchone()
    if _prow and _prow["name"] == "[deleted]":
        raise core.InputError("patient data deleted: ingest not authorised")
    jid = uuid.uuid4().hex[:12]
    key = idempotency_key or jid
    payload = {"patient_id": patient_id, "samples": samples, "fs": fs,
               "symptoms": symptoms, "lead_config": lead_config,
               "tenant_id": tenant_id,
               "idempotency_key": key,
               # Trace ID of the accepting request, so the worker's audit
               # rows link back to it (agentic gap 1).
               "trace": tracing.current()}
    # BEGIN IMMEDIATE serialises check-then-insert: a duplicate offline
    # upload (same tenant + local_id) returns the original job instead
    # of creating a second one. Same key under another tenant is a
    # different job, never a cross-tenant replay.
    c.execute("BEGIN IMMEDIATE")
    try:
        prev = c.execute("SELECT id, state, payload_hash, payload FROM jobs "
                         "WHERE tenant_id=? AND idempotency_key=? "
                         "ORDER BY created LIMIT 1",
                         (tenant_id, key)).fetchone()
        if prev:
            # Same key + different payload is NOT a duplicate: silently
            # returning the first job would drop another patient's
            # recording while reporting success.
            prev_hash = prev["payload_hash"]
            if not prev_hash and prev["payload"] not in (None, "{}"):
                pp = json.loads(prev["payload"])
                prev_hash = _payload_hash(pp.get("patient_id"), pp.get("samples"),
                                          pp.get("fs"), pp.get("symptoms"), pp.get("lead_config"))
            if prev_hash and prev_hash != _payload_hash(patient_id, samples, fs, symptoms, lead_config):
                c.rollback()
                raise core.InputError(
                    "idempotency key reused with different payload")
            c.commit()
            return {"job_id": prev["id"], "state": prev["state"], "duplicate": True}
        # Content identity is a second key: idempotency-key dedupe only
        # catches same-key retries. Same body re-uploaded under a new
        # local_id (re-import, regenerated key) is the same recording
        # and must not create a duplicate recording/tasks. Dead-letter
        # does not suppress: re-upload after fixing the cause must work.
        dup = c.execute(
            "SELECT id, state FROM jobs WHERE tenant_id=? AND payload_hash=? "
            "AND state IN ('pending','running','done') ORDER BY created LIMIT 1",
            (tenant_id,
             _payload_hash(patient_id, samples, fs, symptoms, lead_config))).fetchone()
        if dup:
            c.commit()
            return {"job_id": dup["id"], "state": dup["state"], "duplicate": True}
        c.execute("INSERT INTO jobs(id,kind,payload,state,attempts,max_attempts,last_error,result,created,updated,tenant_id,idempotency_key,payload_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (jid, "ingest", json.dumps(payload), "pending", 0, 3, None, None,
                   time.time(), time.time(), tenant_id, key,
                   _payload_hash(patient_id, samples, fs, symptoms, lead_config)))
        c.commit()
    except Exception:
        c.rollback(); raise
    return {"job_id": jid, "state": "pending"}

def _claim_next(c):
    """Atomically claim the oldest pending job; recover stale claims."""
    now = time.time()
    # A running row with NULL/non-numeric updated (legacy or tampered)
    # must still recover, never wedge in 'running' forever (text
    # compares greater than any number in SQLite, so updated<? alone
    # never fires for it). Recovery COUNTS as an attempt: a worker
    # that crashes mid-ingest (OOM/kill during analysis) previously
    # recovered to pending with attempts unchanged, so a crash loop
    # re-ran the same oldest job every 15 min forever, head-of-line
    # blocking every later recording. At the bound it dead-letters
    # visibly and clears the waveform payload.
    stale_where = ("state='running' AND (updated IS NULL OR "
                   "typeof(updated) NOT IN ('integer','real') OR updated<?)")
    stale = c.execute(
        f"SELECT id, attempts, max_attempts FROM jobs WHERE {stale_where}",
        (now - STALE_CLAIM_S,)).fetchall()
    for s in stale:
        bound = _attempt_bound(s["max_attempts"])
        base = core.sane_attempts(s["attempts"])
        attempts = bound if base is None else base + 1
        if attempts >= bound:
            c.execute(
                f"""UPDATE jobs SET state='dead_letter', attempts=?,
                    last_error='stale claim recovered at attempt bound',
                    payload='{{}}', updated=? WHERE id=? AND {stale_where}""",
                (attempts, now, s["id"], now - STALE_CLAIM_S))
        else:
            c.execute(
                f"""UPDATE jobs SET state='pending', attempts=?, updated=?
                    WHERE id=? AND {stale_where}""",
                (attempts, now, s["id"], now - STALE_CLAIM_S))
    c.commit()
    while True:
        job = c.execute("SELECT * FROM jobs WHERE state='pending' "
                        "ORDER BY created LIMIT 1").fetchone()
        if not job:
            return None
        cur = c.execute("UPDATE jobs SET state='running', updated=? "
                        "WHERE id=? AND state='pending'", (time.time(), job["id"]))
        c.commit()
        if cur.rowcount == 1:
            return job
        # another worker claimed it first; try the next one

def _checkpoint(c, job, tenant):
    """Stored ingest result for a job that reached stage 'ingested' and
    whose recording still exists for this tenant; otherwise None."""
    if job["stage"] != "ingested":
        return None
    try:
        data = json.loads(job["result"] or "null")
    except ValueError:
        return None
    if not isinstance(data, dict) or "recording_id" not in data or "band" not in data:
        return None
    row = c.execute("SELECT 1 FROM recordings WHERE id=? AND COALESCE(tenant_id,'default')=?",
                    (data["recording_id"], tenant)).fetchone()
    if not row:
        return None
    return {"recording_id": data["recording_id"], "band": data["band"]}

def run_worker_once():
    c = core.db(); _ensure(c); c.commit()
    job = _claim_next(c)
    if not job: return {"ran": False}
    try:
        # Parse INSIDE the try: a corrupt payload row (bad JSON, non-dict,
        # missing keys) previously crashed the worker before attempts
        # incremented, so stale-claim recovery re-crashed on the same
        # oldest job forever and head-of-line blocked every later job.
        # Corrupt rows must burn attempts and dead-letter like any
        # other terminal failure.
        if job["kind"] not in core.JOB_KINDS:
            raise core.InputError(f"unknown job kind {job['kind']!r}")
        p = json.loads(job["payload"] or "{}")
        if not isinstance(p, dict):
            raise core.InputError("job payload is not an object")
        tenant = p.get("tenant_id") or job["tenant_id"] or "default"
        tracing.set_trace(p.get("trace") or tracing.new_trace_id())
        # Checkpoint (agentic gap 4). After a crash, a job whose ingest
        # already completed resumes from the stored result instead of
        # re-running the analysis, provided the recording still exists
        # for this tenant. Otherwise ingest runs again; it is idempotent
        # on (patient, key), so a repeat returns the same recording.
        ckpt = _checkpoint(c, job, tenant)
        resumed = ckpt is not None
        if ckpt is None:
            c.execute("UPDATE jobs SET stage='ingesting', updated=? WHERE id=?",
                      (time.time(), job["id"]))
            c.commit()
            res = clinical.ingest_with_safety(p["patient_id"], p["samples"], p["fs"],
                idempotency_key=p.get("idempotency_key") or job["id"],
                symptoms=p.get("symptoms"),
                tenant_id=tenant,
                lead_config=p.get("lead_config"))
            ckpt = {"recording_id": res["recording_id"], "band": res["band"]}
            c.execute("UPDATE jobs SET stage='ingested', result=?, updated=? WHERE id=?",
                      (json.dumps(ckpt), time.time(), job["id"]))
            c.commit()
        base = core.sane_attempts(job["attempts"])
        c.execute("UPDATE jobs SET state='done', stage='done', attempts=?, result=?, "
                  "payload='{}', updated=? WHERE id=?",
                  ((base or 0) + 1,
                   json.dumps({**ckpt, "resumed": resumed}),
                   time.time(), job["id"]))
        c.commit(); return {"ran": True, "job_id": job["id"], "state": "done"}
    except Exception as e:
        # Corrupt attempts/max_attempts must not crash the failure
        # path, wedge the job in 'running', or extend retries:
        # attempts=-100 previously stayed pending for ~103 runs
        # (head-of-line blocking later jobs, waveform retained) and
        # max_attempts=10**9 was effectively unbounded (both verified
        # live). Unknown history dead-letters visibly; the bound is
        # clamped to MAX_ATTEMPTS.
        bound = _attempt_bound(job["max_attempts"])
        base = core.sane_attempts(job["attempts"])
        attempts = bound if base is None else base + 1
        state = "dead_letter" if attempts >= bound else "pending"
        if state == "dead_letter":
            # Data minimisation: waveform payload cleared on terminal
            # failure too, not retained indefinitely in the job row.
            c.execute("UPDATE jobs SET state=?, attempts=?, last_error=?, payload='{}', updated=? WHERE id=?",
                      (state, attempts, str(e)[:200], time.time(), job["id"]))
        else:
            c.execute("UPDATE jobs SET state=?, attempts=?, last_error=?, updated=? WHERE id=?",
                      (state, attempts, str(e)[:200], time.time(), job["id"]))
        c.commit(); return {"ran": True, "job_id": job["id"], "state": state, "error": str(e)}

def offline_envelope(patient_id, samples, fs, device_id, symptoms=None,
                     lead_config=None):
    lead_config = _validate_lead(lead_config)
    clinical.validate_symptoms(symptoms)
    # Fail fast on device, not at sync: an envelope built around a
    # garbage patient/samples/fs can never be accepted, so creating
    # it only defers a certain rejection until upload (same rule as
    # symptoms/lead above).
    _validate_payload(patient_id, samples, fs)
    core.clean_text(device_id, "device_id", 128)
    if not isinstance(device_id, str) or not device_id:
        raise core.InputError("device_id must be a non-empty string")
    # symptoms/lead captured offline must survive sync: urgent symptoms
    # recorded on device cannot be dropped by the envelope format.
    body = json.dumps({"patient_id": patient_id, "samples": samples, "fs": fs,
                       "symptoms": symptoms, "lead_config": lead_config},
                      sort_keys=True)
    return {"local_id": uuid.uuid4().hex, "device_id": device_id,
            "created": time.time(), "checksum": hashlib.sha256(body.encode()).hexdigest(),
            "body": body}

def accept_offline(envelope, tenant_id="default"):
    if not isinstance(envelope, dict) or not all(
            isinstance(envelope.get(k), str)
            for k in ("body", "checksum", "local_id")):
        raise core.InputError(
            "offline envelope requires body/checksum/local_id strings")
    body = envelope["body"]
    if len(body) > MAX_ENVELOPE_BODY_BYTES or \
            len(body.encode()) > MAX_ENVELOPE_BODY_BYTES:
        raise core.InputError("offline envelope body over 20MB cap: rejected")
    if hashlib.sha256(body.encode()).hexdigest() != envelope["checksum"]:
        raise core.InputError("offline envelope checksum mismatch: rejected")
    try:
        p = json.loads(body)
        patient_id, samples, fs = p["patient_id"], p["samples"], p["fs"]
    except Exception:
        raise core.InputError("offline envelope body malformed")
    return enqueue_ingest(patient_id, samples, fs,
                          symptoms=p.get("symptoms"),
                          lead_config=p.get("lead_config"),
                          tenant_id=tenant_id, idempotency_key=envelope["local_id"])

SYNC_STATES = ("local_only", "pending_upload", "uploaded_unconfirmed",
               "confirmed", "rejected_checksum", "rejected_invalid",
               "dead_letter", "duplicate_suppressed")
def sync_status(tenant_id="default"):
    """Offline sync visibility for ONE tenant: job states -> sync states."""
    tenant_id = core.validate_tenant_id(tenant_id or "default")
    c = core.db(); _ensure(c); c.commit()
    rows = c.execute("SELECT state, kind, COUNT(*) n FROM jobs "
                     "WHERE COALESCE(tenant_id,'default')=? "
                     "GROUP BY state, kind",
                     (tenant_id or "default",)).fetchall()
    # dead_letter is not a checksum failure: it is terminal processing
    # failure (unknown patient, consent, ...) and must read as such,
    # or ops/device logic chases corruption that never happened.
    mapping = {"pending": "pending_upload", "running": "pending_upload",
               "done": "confirmed", "dead_letter": "dead_letter"}
    out = {s: 0 for s in SYNC_STATES}
    corrupt = 0
    for r in rows:
        # Unknown state/kind is an exception to surface, not
        # uploaded_unconfirmed: that label told device/ops logic the
        # upload merely awaited confirmation while the worker would
        # never claim the row and its waveform payload sat retained.
        if r["state"] not in core.JOB_STATES \
                or r["kind"] not in core.JOB_KINDS:
            corrupt += r["n"]
        else:
            out[mapping[r["state"]]] += r["n"]
    return {"sync_states": out, "corrupt_jobs": corrupt,
            "tenant": tenant_id or "default",
            "note": "local_only counted on device, not server; duplicate uploads suppressed by (tenant, idempotency key)"}
def accept_offline_tracked(envelope, tenant_id="default"):
    """Accept with explicit sync outcome; duplicates reported, not hidden."""
    try:
        res = accept_offline(envelope, tenant_id)
    except core.InputError as e:
        # Only an actual checksum mismatch is rejected_checksum;
        # malformed/oversize/invalid payloads are rejected_invalid.
        state = ("rejected_checksum" if "checksum mismatch" in str(e)
                 else "rejected_invalid")
        return {"sync_state": state, "error": str(e)}
    if res.get("duplicate"):
        return {"sync_state": "duplicate_suppressed", **res}
    return {"sync_state": "pending_upload", **res}
