"""Cardia autonomous screening agent — backend core.
Autonomy in operations, humans own diagnosis:
 ingest -> quality gate (auto re-record) -> triage (danger-ordered queue)
 -> clinician confirmation -> referral -> follow-up/escalation -> outcome learning.
SQLite state, full audit trail. No demo data: empty until real recordings arrive."""
import hashlib, json, os, re, sqlite3, sys, time, uuid, zlib
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine2 import sqi_features, rhythm_features
from .reasoning import reason
from .protocol import (PROTOCOL_VERSION, PREPROCESSING_VERSION, ENVIRONMENTS,
                       DEFAULT_PROTOCOL, normalize_lead_config, LEAD_REVIEW_STATUSES)

BASE = os.path.join(os.path.dirname(__file__), "..")
META = json.load(open(os.path.join(BASE, "data/model_v2_meta.json")))
def _verify_model_meta(meta):
    """Fail closed: scoring thresholds come from META, stamped thresholds
    from protocol — a tampered/drifted meta must refuse startup, never
    silently score at one threshold while provenance claims another.
    Locked thresholds change only via separate experimental version +
    clinical approval, never by editing this file."""
    locked = DEFAULT_PROTOCOL["thresholds_locked"]
    for meta_key, locked_key in (("quality_reject_t", "quality"),
                                 ("afib_borderline_t", "borderline"),
                                 ("afib_high_t", "high")):
        if meta.get(meta_key) != locked[locked_key]:
            raise RuntimeError(
                f"model meta {meta_key}={meta.get(meta_key)!r} != locked "
                f"{locked[locked_key]}: refusing to score")
    for name in ("quality", "afib"):
        h = meta.get(f"onnx_{name}_sha256")
        if not (isinstance(h, str) and len(h) == 64):
            raise RuntimeError(f"model {name} hash missing/invalid in meta: "
                               "refusing unverified model")
_verify_model_meta(META)
# ONNX runtime only — no pickle execution path. Hash-verified at startup.
import onnxruntime as _ort
class _OnnxModel:
    def __init__(self, name):
        path = os.path.join(BASE, f"data/model_v2_{name}.onnx")
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        if digest != META[f"onnx_{name}_sha256"]:
            raise RuntimeError(f"model {name} hash mismatch: refusing unverified model")
        self.sess = _ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        self.input = self.sess.get_inputs()[0].name
        self.digest = digest
    def predict_proba(self, X):
        X = np.asarray(X, dtype=np.float32)
        return self.sess.run(None, {self.input: X})[1]
MODELS = {"quality": _OnnxModel("quality"), "afib": _OnnxModel("afib")}
MODEL_VERSION = "cardia-v2-onnx-" + MODELS["afib"].digest[:12]
DB = os.environ.get("CARDIA_DB", os.path.join(BASE, "data", "cardia_agent.db"))

def db():
    # CARDIA_DB read dynamically so tests can isolate per-test temp DBs
    c = sqlite3.connect(os.environ.get("CARDIA_DB", DB), timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    # Fast path: schema already initialised -> no DDL write lock per call.
    # Concurrent decisions previously all failed "database is locked"
    # because every db() ran full DDL (2026-12-31 concurrency probe).
    try:
        cols = {r[1] for r in c.execute("PRAGMA table_info(recordings)")}
        acols = {r[1] for r in c.execute("PRAGMA table_info(audit)")}
        # Every migrated audit column must be present, or the fast path
        # skips the migration and existing databases fail on first write
        # (found by validation/legacy_chain_check.py: the 'trace' column
        # was missing on a pre-change database).
        if ({"environment", "model_version", "lead_config"} <= cols
                and {"entry_hash", "prev_hash", "tenant_id", "trace"} <= acols):
            c.execute("PRAGMA journal_mode=WAL")
            # Pin durability: WAL+NORMAL can lose the last committed
            # transaction on power loss; a committed screening result
            # or clinician decision must survive restart/power cut.
            c.execute("PRAGMA synchronous=FULL")
            c.execute("PRAGMA foreign_keys=ON")
            return c
    except Exception:
        pass
    c.executescript("""
    CREATE TABLE IF NOT EXISTS patients(id TEXT PRIMARY KEY, name TEXT, age INT,
      sex TEXT, phone TEXT, risk TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS recordings(id TEXT PRIMARY KEY, patient_id TEXT,
      source TEXT, fs INT, n_samples INT, quality_score REAL, afib_score REAL,
      band TEXT, hr REAL, state TEXT, detail TEXT, created REAL, updated REAL);
    CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, recording_id TEXT,
      patient_id TEXT, kind TEXT, priority REAL, due REAL, state TEXT,
      detail TEXT, created REAL, done REAL);
    CREATE TABLE IF NOT EXISTS outcomes(recording_id TEXT PRIMARY KEY,
      clinician_label TEXT, note TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts REAL, actor TEXT, action TEXT, entity TEXT, detail TEXT);
    CREATE TABLE IF NOT EXISTS waveforms(recording_id TEXT PRIMARY KEY,
      fs INT, sha256 TEXT, compressed BLOB);
    CREATE TABLE IF NOT EXISTS idempotency(patient_id TEXT, key TEXT,
      payload_hash TEXT, recording_id TEXT, PRIMARY KEY(patient_id, key));
    CREATE TABLE IF NOT EXISTS outcome_history(id INTEGER PRIMARY KEY AUTOINCREMENT,
      recording_id TEXT, clinician_label TEXT, note TEXT, actor TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS inference_provenance(
      recording_id TEXT PRIMARY KEY, model_version TEXT,
      quality_model_sha256 TEXT, afib_model_sha256 TEXT,
      quality_threshold REAL, borderline_threshold REAL, high_threshold REAL,
      input_sha256 TEXT, fs INT, n_samples INT, band TEXT,
      quality_score REAL, afib_score REAL, created REAL);
    """)
    c.execute("PRAGMA journal_mode=WAL")  # busy_timeout stays 30000
    c.execute("PRAGMA synchronous=FULL")  # see fast path: durability pinned
    c.execute("PRAGMA foreign_keys=ON")
    # versioned migrations (task 14): additive columns, recorded once
    c.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INT PRIMARY KEY, applied REAL)")
    cols = {t: {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
            for t in ("patients", "recordings", "tasks", "audit", "inference_provenance")}
    for table, col, typ in [("patients", "tenant_id", "TEXT DEFAULT 'default'"),
                            ("patients", "consent_status", "TEXT DEFAULT 'unknown'"),
                            ("patients", "consent_version", "TEXT"),
                            ("patients", "known_afib", "INT"), ("patients", "pacemaker", "INT"),
                            ("patients", "phone_hash", "TEXT"),
                            ("recordings", "tenant_id", "TEXT DEFAULT 'default'"),
                            ("recordings", "symptoms", "TEXT"),
                            ("recordings", "device", "TEXT"), ("recordings", "site", "TEXT"),
                            ("recordings", "worker", "TEXT"),
                            ("recordings", "environment", "TEXT DEFAULT 'clinical'"),
                            ("recordings", "model_version", "TEXT"),
                            ("recordings", "protocol_version", "TEXT"),
                            ("recordings", "lead_config", "TEXT"),
                            ("inference_provenance", "lead_config", "TEXT"),
                            ("inference_provenance", "waveform_sha256", "TEXT"),
                            ("tasks", "tenant_id", "TEXT DEFAULT 'default'"),
                            ("tasks", "escalated_tier", "INT DEFAULT 0"),
                            ("tasks", "acknowledged_by", "TEXT"),
                            ("tasks", "acknowledged_at", "REAL"),
                            ("tasks", "assigned_clinician_id", "TEXT"),
                            ("tasks", "assigned_name", "TEXT"),
                            ("tasks", "ack_deadline", "REAL"),
                            ("tasks", "ack_escalation_level", "INT DEFAULT 0"),
                            ("audit", "tenant_id", "TEXT DEFAULT 'default'"),
                            ("audit", "prev_hash", "TEXT"),
                            ("audit", "entry_hash", "TEXT"),
                            ("audit", "trace", "TEXT")]:
        if col not in cols[table]:
            try:  # concurrent fresh-DB connections race migrations
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            except Exception as e:
                if "duplicate column" not in str(e): raise
    if not c.execute("SELECT 1 FROM schema_migrations WHERE version=2").fetchone():
        c.execute("INSERT OR IGNORE INTO schema_migrations VALUES(2,?)", (time.time(),))
    # Referential integrity: SQLite cannot ALTER-add FKs to existing tables,
    # so enforce with triggers (new DBs also get FKs in postgres_schema.sql).
    for name, table, col, ref in [
            ("fk_rec_patient", "recordings", "patient_id", "patients(id)"),
            ("fk_task_rec", "tasks", "recording_id", "recordings(id)"),
            ("fk_task_patient", "tasks", "patient_id", "patients(id)"),
            ("fk_outcome_rec", "outcomes", "recording_id", "recordings(id)"),
            ("fk_hist_rec", "outcome_history", "recording_id", "recordings(id)"),
            ("fk_wave_rec", "waveforms", "recording_id", "recordings(id)"),
            ("fk_prov_rec", "inference_provenance", "recording_id", "recordings(id)"),
            ("fk_idem_patient", "idempotency", "patient_id", "patients(id)")]:
        ref_table = ref.split("(")[0]
        c.execute(f"""CREATE TRIGGER IF NOT EXISTS {name} BEFORE INSERT ON {table}
            WHEN NEW.{col} IS NOT NULL AND NOT EXISTS
              (SELECT 1 FROM {ref_table} WHERE id=NEW.{col})
            BEGIN SELECT RAISE(ABORT, 'FK violation: {table}.{col}'); END""")
    for idx in ("CREATE INDEX IF NOT EXISTS idx_tasks_open ON tasks(state,priority,due)",
                "CREATE INDEX IF NOT EXISTS idx_rec_patient ON recordings(patient_id)",
                "CREATE INDEX IF NOT EXISTS idx_rec_tenant ON recordings(tenant_id,band)",
                "CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit(entity)"):
        c.execute(idx)
    c.commit()
    return c

def get_waveform(recording_id):
    """Clinician trace review: decompress stored waveform."""
    c = db()
    row = c.execute("SELECT * FROM waveforms WHERE recording_id=?", (recording_id,)).fetchone()
    if not row: raise ValueError("no waveform for recording")
    try:
        raw = zlib.decompress(row["compressed"])
    except Exception:
        raise InputError("waveform integrity failure: stored trace corrupt")
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise InputError("waveform integrity failure: hash mismatch")
    # waveforms.fs is what the clinician trace view renders at:
    # forging it alone (300->150) verified 'clean' and the trace
    # would be reviewed at half speed, doubling apparent intervals
    # (verified live 2026-12-31). It must agree with the recording.
    rec = c.execute("SELECT fs FROM recordings WHERE id=?",
                    (recording_id,)).fetchone()
    if rec is not None and rec["fs"] is not None \
            and row["fs"] != rec["fs"]:
        raise InputError("waveform integrity failure: fs copies disagree")
    samples = np.frombuffer(raw, dtype=np.float32)
    return {"recording_id": recording_id, "fs": row["fs"],
            "sha256": row["sha256"], "samples": samples.tolist()}

def _audit_clean(v, cap):
    # Audit is exported/logged: control chars are log injection.
    return "".join(ch if 32 <= ord(ch) != 127 else " "
                   for ch in str(v or ""))[:cap]

def audit_entry_hash(prev_hash, ts, actor, action, entity, detail, tenant_id, trace=None):
    """Chain hash for one audit row. Rows without a trace hash exactly as
    before (legacy and request-less rows stay verifiable); a trace is
    appended so altering it breaks the chain. Shared by the writer, the
    integrity verifier and the backup verifier so they cannot drift."""
    base = f"{prev_hash}|{ts:.6f}|{actor}|{action}|{entity}|{detail}|{tenant_id or 'default'}"
    if trace:
        base += f"|trace={trace}"
    return hashlib.sha256(base.encode()).hexdigest()

def audit(c, actor, action, entity, detail="", tenant_id=None):
    actor = _audit_clean(actor, 64); action = _audit_clean(action, 64)
    entity = _audit_clean(entity, 128)
    if tenant_id is not None:
        # Explicit tenant is an isolation stamp: a forged/non-string
        # tenant (123, newline, empty, oversize) filed the audit row
        # under a clinic that does not own it, leaking it into that
        # tenant's export and out of the owner's. Validate at the
        # choke point; resolved-from-DB tenants were validated on write.
        tenant_id = validate_tenant_id(tenant_id)
    if tenant_id is None:
        # Entity may be a recording, patient, task, referral or
        # notification; resolving only the first two stamped task/
        # referral/notification audit rows 'default', leaking them
        # into the default tenant's export and out of the owner's.
        row = None
        for table in ("recordings", "patients", "tasks", "referrals",
                      "notifications"):
            try:
                row = c.execute(
                    f"SELECT tenant_id FROM {table} WHERE id=?",
                    (entity,)).fetchone()
            except Exception:
                row = None  # table not created yet on this DB
            if row:
                break
        tenant_id = (row["tenant_id"] if row and row["tenant_id"] else "default")
    detail = _audit_clean(detail, 200)  # cap PHI leakage + log injection
    # Trace ID (agent/tracing.py) goes in its own column, never in detail:
    # core reads audit detail structurally (consent copies, task history),
    # so a prefix would break those reads. It is covered by the hash.
    from . import tracing
    trace = tracing.current()
    ts = time.time()
    # Tamper-evident chain: each entry hashes the previous entry hash +
    # its own fields. Legacy rows (pre-chain) stay unchained and are
    # reported by the verifier, never silently backfilled.
    # Serialize chain append: take write lock before reading prev hash,
    # else concurrent writers fork the chain (found 2026-12-31 probe:
    # 3 breaks / 40 concurrent writes). If caller already holds a write
    # transaction on this connection, BEGIN fails and lock is already ours.
    try:
        c.execute("BEGIN IMMEDIATE")
    except Exception:
        pass
    prev = c.execute("SELECT entry_hash FROM audit WHERE entry_hash IS NOT NULL "
                     "ORDER BY id DESC LIMIT 1").fetchone()
    prev_hash = prev["entry_hash"] if prev else "GENESIS"
    entry_hash = audit_entry_hash(prev_hash, ts, actor, action, entity, detail,
                                  tenant_id, trace)
    c.execute("INSERT INTO audit(ts,actor,action,entity,detail,tenant_id,prev_hash,entry_hash,trace) "
              "VALUES(?,?,?,?,?,?,?,?,?)",
              (ts, actor, action, entity, detail, tenant_id, prev_hash, entry_hash, trace))

# PHI field encryption at rest when CARDIA_PHI_KEY(S) set.
# Rotation: CARDIA_PHI_KEYS="new,old" (comma-separated, newest first):
# writes encrypt under the newest key only, reads decrypt under any
# listed key (MultiFernet). CARDIA_PHI_KEY remains the single-key form.
# Rotate procedure: deploy "new,old", run rotate_phi_keys() to
# re-encrypt stored PHI under new, then deploy "new" alone.
_PHI_KEY = os.environ.get("CARDIA_PHI_KEY")
UNDECRYPTABLE = "[undecryptable]"
def _phi_keys():
    raw = os.environ.get("CARDIA_PHI_KEYS") or _PHI_KEY or ""
    return [k.strip() for k in raw.split(",") if k.strip()]
def _fernet():
    from cryptography.fernet import Fernet, MultiFernet
    keys = _phi_keys()
    try:
        return MultiFernet([Fernet(k.encode()) for k in keys])
    except Exception:
        # Never echo key material; a bad key must fail before PHI is
        # stored, not crash raw (or worse, fall back to plaintext).
        raise InputError("CARDIA_PHI_KEY(S) is not a valid Fernet key list")
def _enc(v):
    if not _phi_keys() or v is None: return v
    return "enc:" + _fernet().encrypt(str(v).encode()).decode()
def _dec(v):
    if not _phi_keys() or not isinstance(v, str) or not v.startswith("enc:"): return v
    # Corrupt ciphertext, a rotated/wrong key, or legacy plaintext that
    # merely starts "enc:" (stored before a key was enabled) must not
    # crash the clinician queue/duplicates/dispatch with InvalidToken:
    # one bad row previously took down the whole danger queue. Show a
    # visible placeholder instead; callers must not treat it as data
    # (notify refuses it as a destination, duplicates ignore it).
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(v[4:].encode()).decode()
    except (InvalidToken, InputError, UnicodeDecodeError, ValueError):
        return UNDECRYPTABLE
def rotate_phi_keys(actor="key-rotation"):
    """Re-encrypt every stored PHI field under the newest key.
    Requires CARDIA_PHI_KEYS="new,old...". Rows that decrypt under no
    listed key are left untouched and counted, never overwritten."""
    actor = require_actor(actor)
    if len(_phi_keys()) < 1:
        raise InputError("no PHI key configured; nothing to rotate")
    c = db(); rotated = undecryptable = 0
    for row in c.execute("SELECT id, name, phone FROM patients").fetchall():
        updates = {}
        for col in ("name", "phone"):
            v = row[col]
            if isinstance(v, str) and v.startswith("enc:"):
                plain = _dec(v)
                if plain == UNDECRYPTABLE:
                    undecryptable += 1
                else:
                    updates[col] = _enc(plain)
        if updates:
            c.execute("UPDATE patients SET " +
                      ", ".join(f"{k}=?" for k in updates) + " WHERE id=?",
                      (*updates.values(), row["id"]))
            rotated += 1
    audit(c, actor, "phi_keys_rotated", "patients",
          f"{rotated} patients re-encrypted, {undecryptable} fields undecryptable")
    c.commit()
    return {"patients_rotated": rotated, "fields_undecryptable": undecryptable}

def phone_hash(phone):
    """Keyed hash for duplicate detection without plaintext comparison.
    Normalises to digits (+ kept); HMAC key from CARDIA_PHONE_HASH_KEY or
    CARDIA_PHI_KEY. Without a key, plain SHA-256 (labelled weak in docs:
    phone space is enumerable, set a key in production)."""
    if phone is None or phone == "": return None
    if not isinstance(phone, str):
        raise InputError("phone must be a string")
    import hmac, re
    norm = re.sub(r"[^0-9+]", "", phone)
    if norm.startswith("00"): norm = "+" + norm[2:]
    if not norm.strip("+"): return None
    key = os.environ.get("CARDIA_PHONE_HASH_KEY") or _PHI_KEY
    if key:
        return "hmac:" + hmac.new(key.encode(), norm.encode(), hashlib.sha256).hexdigest()
    return "sha256:" + hashlib.sha256(norm.encode()).hexdigest()

def validate_tenant_id(tenant_id):
    """Tenant is an isolation boundary: short clean identifier only."""
    if not isinstance(tenant_id, str) or not tenant_id.strip() \
            or len(tenant_id) > 64:
        raise InputError("tenant_id must be a non-empty string up to 64 chars")
    return clean_text(tenant_id, "tenant_id", 64)

def validate_tenant_optional(tenant_id):
    return None if tenant_id is None else validate_tenant_id(tenant_id)

def validate_now(now):
    if now is None:
        return None
    # Range-check BEFORE float()/SQLite binding: 10**400 raised raw
    # OverflowError, and finite-but-absurd 1e308 would mass-escalate
    # every task exactly like inf did. Plausible clinical epoch only:
    # 1970-01-01 .. 2100-01-01 (epoch 0 stays a real, explicit now).
    if type(now) not in (int, float) or now != now \
            or not (0 <= now <= 4102444800):
        raise InputError("now must be an epoch number in [0, 4102444800]")
    return float(now)

def sane_attempts(value):
    """Stored retry count, or None when corrupt/unknown (text, float,
    negative, bool). Callers must not grant fresh retries on unknown
    history: a corrupt count previously crashed dispatch outright
    ('x' + 1) or, when negative, silently extended the retry bound."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None

def finite_number(value):
    """Stored epoch/measure as float, or None when corrupt (text, NULL,
    bool, NaN/inf). Reporting views must surface unknown, never crash
    on one corrupt row or fabricate an age/order from it."""
    if type(value) in (int, float) and value == value \
            and abs(value) != float("inf"):
        return float(value)
    return None

RISK_KEYS = ("hypertension", "diabetes", "prior_stroke", "heart_failure", "vascular")
def demographics_hash(age, sex, risk, known_afib, pacemaker):
    """Hash (never values) of the immutable-at-creation demographics
    that drive eligibility, CHA2DS2-VA and queue priority. Stored in
    the patient_added audit detail: no PHI values in audit, but a
    second copy the patient row must agree with."""
    canon = {"age": age, "sex": sex,
             "risk": risk if isinstance(risk, dict) else {"_corrupt": str(risk)},
             "known_afib": None if known_afib is None else bool(known_afib)
             if known_afib in (0, 1, True, False) else str(known_afib),
             "pacemaker": None if pacemaker is None else bool(pacemaker)
             if pacemaker in (0, 1, True, False) else str(pacemaker)}
    return hashlib.sha256(json.dumps(canon, sort_keys=True).encode()).hexdigest()

def patient_demographics_corrupt(c, patient_id):
    """Patient row demographics vs patient_added audit hash copy.

    Forging age 78->40, sex and risk factors to empty in the row
    alone verified 'clean' and a clinician decision was accepted
    (verified live 2026-12-31): eligibility, stroke-risk score and
    queue priority rested on one editable row, and no legitimate
    demographics-update path exists. Absent audit copy (legacy row)
    is not a disagreement. A governed deletion tombstone must stay
    scrubbed. There is no repair path yet: a genuine correction
    needs a named, audited update workflow (pilot gate)."""
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables or "patients" not in tables:
        return False
    row = c.execute("SELECT age,sex,risk,known_afib,pacemaker "
                    "FROM patients WHERE id=?", (patient_id,)).fetchone()
    if row is None:
        return False
    deleted = c.execute(
        "SELECT 1 FROM audit WHERE entity=? AND "
        "action='patient_data_deleted' LIMIT 1",
        (patient_id,)).fetchone()
    try:
        risk = json.loads(row["risk"] or "{}")
    except (ValueError, TypeError):
        risk = {"_corrupt": str(row["risk"])}
    if deleted:
        return not (row["age"] is None and row["sex"] is None
                    and risk == {} and row["known_afib"] is None
                    and row["pacemaker"] is None)
    added = c.execute(
        "SELECT detail FROM audit WHERE entity=? AND "
        "action='patient_added' ORDER BY rowid LIMIT 1",
        (patient_id,)).fetchone()
    detail = (added["detail"] or "") if added else ""
    m = re.search(r"demo_sha256=([0-9a-f]{64})", detail)
    if not m:
        return False
    return demographics_hash(row["age"], row["sex"], risk,
                             row["known_afib"],
                             row["pacemaker"]) != m.group(1)

def identity_hash(name, phone):
    """Keyed hash (never values) of name+phone, the two identifiers
    shown in the queue and used as the notification destination.
    Stored in the patient_added audit detail as a second copy."""
    import hmac as _hmac
    canon = json.dumps({"name": name, "phone": phone},
                       sort_keys=True).encode()
    key = os.environ.get("CARDIA_PHONE_HASH_KEY") or _PHI_KEY
    if key:
        return _hmac.new(key.encode(), canon, hashlib.sha256).hexdigest()
    return hashlib.sha256(canon).hexdigest()

def patient_identity_corrupt(c, patient_id):
    """Patient row name/phone vs creation-audit identity hash.

    Forging name+phone in the row alone verified 'clean', the queue
    showed the forged name, a result notification was dispatched to
    the forged number and a clinician decision was accepted
    (verified live 2026-12-31): wrong-patient identification and
    wrong-recipient disclosure rested on one editable row, and no
    legitimate identity-update path exists. phone_hash must also
    agree with the stored phone. Absent audit copy (legacy row) is
    not a disagreement. Deletion tombstone must stay scrubbed.
    Genuine correction needs a named audited workflow (pilot gate),
    never a silent edit."""
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables or "patients" not in tables:
        return False
    cols = {r[1] for r in c.execute("PRAGMA table_info(patients)")}
    if not {"name", "phone"} <= cols:
        return False
    ph = "phone_hash" if "phone_hash" in cols else "NULL AS phone_hash"
    row = c.execute(f"SELECT name,phone,{ph} FROM patients WHERE id=?",
                    (patient_id,)).fetchone()
    if row is None:
        return False
    deleted = c.execute(
        "SELECT 1 FROM audit WHERE entity=? AND "
        "action='patient_data_deleted' LIMIT 1",
        (patient_id,)).fetchone()
    name, phone = _dec(row["name"]), _dec(row["phone"])
    if deleted:
        return not (name == "[deleted]" and phone is None
                    and row["phone_hash"] is None)
    if name == UNDECRYPTABLE or phone == UNDECRYPTABLE:
        return True  # identity unreadable: never provable, never send
    try:
        if phone_hash(phone) != row["phone_hash"]:
            return True
    except InputError:
        return True
    added = c.execute(
        "SELECT detail FROM audit WHERE entity=? AND "
        "action='patient_added' ORDER BY rowid LIMIT 1",
        (patient_id,)).fetchone()
    detail = (added["detail"] or "") if added else ""
    m = re.search(r"ident_sha256=([0-9a-f]{64})", detail)
    if not m:
        return False
    return identity_hash(name, phone) != m.group(1)

def patient_tenant_corrupt(c, patient_id):
    """Patient row tenant vs patient_added audit tenant stamp.

    Forging patients.tenant_id clinic-a->clinic-b before any
    recording existed verified 'clean' in both tenants, then a real
    AFib trace scored high into clinic-b's queue and a clinician
    decision was accepted there (verified live 2026-12-31): the
    patient silently changed clinic because tenant rested on one
    editable row. The creation audit was stamped with the owning
    tenant at insert; row and stamp must agree (NULL = legacy
    'default'). Absent audit copy (legacy row) is not a
    disagreement. No legitimate patient-transfer path exists yet:
    a genuine transfer needs a named audited workflow (pilot
    gate), never a silent relabel."""
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables or "patients" not in tables:
        return False
    pcols = {r[1] for r in c.execute("PRAGMA table_info(patients)")}
    acols = {r[1] for r in c.execute("PRAGMA table_info(audit)")}
    if "tenant_id" not in pcols or "tenant_id" not in acols:
        return False
    row = c.execute("SELECT tenant_id FROM patients WHERE id=?",
                    (patient_id,)).fetchone()
    if row is None:
        return False
    added = c.execute(
        "SELECT tenant_id FROM audit WHERE entity=? AND "
        "action='patient_added' ORDER BY rowid LIMIT 1",
        (patient_id,)).fetchone()
    if added is None:
        return False
    return (row["tenant_id"] or "default") != (added["tenant_id"] or "default")

def add_patient(name, age=None, sex=None, phone=None, risk=None, tenant_id='default', consent_status='unknown', consent_version=None, known_afib=None, pacemaker=None):
    validate_tenant_id(tenant_id)
    clean_text(name, "name", 200)
    if not isinstance(name, str) or not name.strip():
        raise InputError("name must be a non-empty string up to 200 chars")
    clean_text(sex, "sex", 32); clean_text(phone, "phone", 32)
    clean_text(consent_version, "consent_version", 64)
    if age is not None and (isinstance(age, bool) or not isinstance(age, int)
                            or not (0 <= age <= 130)):
        raise InputError("age must be an integer 0-130 or unknown (None)")
    if sex is not None:
        _sex = {"f": "female", "female": "female", "m": "male",
                "male": "male", "other": "other", "unknown": "unknown"}
        if not isinstance(sex, str) or sex.strip().lower() not in _sex:
            raise InputError("sex must be female/male/other/unknown or None")
        sex = _sex[sex.strip().lower()]
    if not isinstance(risk or {}, dict):
        raise InputError("risk must be an object of boolean factors")
    risk = risk or {}
    for k, v in risk.items():
        if k not in RISK_KEYS or not isinstance(v, bool):
            raise InputError(f"risk.{k} must be a boolean among {RISK_KEYS}")
    if consent_status not in ("granted", "declined", "withdrawn", "unknown"):
        raise InputError("consent_status must be granted/declined/withdrawn/unknown")
    for _k, _v in (("known_afib", known_afib), ("pacemaker", pacemaker)):
        if _v is not None and not isinstance(_v, bool):
            raise InputError(f"{_k} must be true/false or unknown (None)")
    c = db(); pid = uuid.uuid4().hex[:12]
    c.execute("INSERT INTO patients(id,name,age,sex,phone,risk,created,phone_hash,tenant_id,consent_status,consent_version,known_afib,pacemaker) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (pid, _enc(name), age, sex, _enc(phone), json.dumps(risk or {}), time.time(),
               phone_hash(phone), tenant_id, consent_status,
               consent_version or ('unrecorded' if consent_status == 'granted' else None),
               None if known_afib is None else int(known_afib),
               None if pacemaker is None else int(pacemaker)))
    audit(c, "agent", "patient_added", pid,
          "demo_sha256=" + demographics_hash(
              age, sex, risk, known_afib, pacemaker)
          + " ident_sha256=" + identity_hash(name, phone))  # hashes, no PHI
    # Consent is two copies from birth: patient row + audit trail.
    # Forging consent_status withdrawn->granted in the row alone
    # previously verified 'clean' and scored a real AFib trace
    # (verified live 2026-12-31): consent rested on one editable
    # label. Latest consent_* audit must agree with the row.
    audit(c, "agent", "consent_" + consent_status, pid,
          consent_version or ('unrecorded' if consent_status == 'granted'
                              else ""))
    c.commit()
    return pid

def risk_weight(patient):
    """Stroke-risk context raises queue priority (CHA2DS2-VA style factors)."""
    if not patient: return 1.0
    try:
        raw_risk, age = patient["risk"], patient["age"]
    except (TypeError, KeyError, IndexError):
        return 1.0
    try:
        risk = json.loads(raw_risk or "{}") if isinstance(raw_risk, str) else (raw_risk or {})
    except ValueError:
        risk = {}
    if not isinstance(risk, dict): risk = {}
    if isinstance(age, bool) or not isinstance(age, (int, float)) \
            or age != age or age in (float("inf"), float("-inf")) \
            or not (0 <= age <= 130):
        age = None  # implausible age is unknown: raises weight, never
        # counts as >=75 (inf/200) or as known-young (NaN comparisons)
    w = 1.0
    if age is not None and age >= 75: w += 1.0
    elif age is not None and age >= 65: w += 0.5
    for k in ("hypertension", "diabetes", "prior_stroke", "heart_failure", "vascular"):
        if risk.get(k) is True: w += 0.4 if k != "prior_stroke" else 1.0
        elif risk.get(k) is not False: w += 0.2  # unknown/non-bool
        # ("no"/"false"/1) is not zero-risk and never counts as present
    if age is None: w += 0.2
    # Round: sequential 0.2 additions give 1.9999999999999998 for five
    # unknown factors, silently missing the >=2.0 repeat threshold.
    return round(w, 10)

class InputError(ValueError):
    """Caller-supplied recording is invalid; message is safe to show."""

# Every task kind/state the pathway creates. A task whose state is
# outside TASK_STATES previously vanished from queue/sweep (both
# filter state='open') and verified 'clean' - open clinician work
# invisible. A task whose kind is outside TASK_KINDS could be
# completed freely: renaming clinician_confirm to garbage bypassed
# the recorded-decision requirement. Unknown state is not done;
# unknown kind is not completable. Surface, never repair silently.
TASK_KINDS = ("clinician_confirm", "urgent_symptom_review",
              "governance_hold", "rerecord", "repeat_recording",
              "low_band_audit", "referral_12lead_echo_labs",
              "treatment_check")
TASK_STATES = ("open", "done", "cancelled")

def task_creation_corrupt(detail, kind, due, priority=None,
                          escalation_total=0, tier=None, max_tier=None):
    """Task row vs its task_created audit copy (kind + due + priority).

    Renaming clinician_confirm to another VALID kind (rerecord)
    and pushing due a year out verified 'clean', never escalated
    in sweep, and completed with no clinician decision (verified
    live 2026-12-31): the whitelist only caught garbage kinds,
    and due had no second copy at all. Forging priority alone
    (-100) likewise buried urgent/clinician tasks at the queue
    tail and verified 'clean' (verified live 2026-12-31), and
    forging escalated_tier=3 would block escalation entirely.
    The creation audit records kind, due and priority; priority
    may afterwards change ONLY by the tier bumps recorded in
    escalated_overdue audits, and escalated_tier must equal the
    highest recorded tier. Legacy audit detail without due/prio,
    or no audit copy at all, is not a disagreement."""
    kind_bad, due_bad, prio_bad = task_creation_mismatch(
        detail, kind, due, priority, escalation_total)
    tier_bad = (max_tier is not None and tier != max_tier)
    return kind_bad or due_bad or prio_bad or tier_bad

def task_creation_mismatch(detail, kind, due, priority=None,
                           escalation_total=0):
    if detail is None:
        return False, False, False
    parts = str(detail).split()
    if not parts:
        return True, False, False
    kind_bad = parts[0] != kind
    due_bad = prio_bad = False
    for part in parts[1:]:
        if part.startswith("due="):
            try:
                recorded = float(part[4:])
            except ValueError:
                due_bad = True
            else:
                current = finite_number(due)
                due_bad = (current is None
                           or abs(current - recorded) > 1.0)
        elif part.startswith("prio=") and priority is not _UNSET:
            try:
                recorded = float(part[5:])
            except ValueError:
                prio_bad = True
            else:
                current = finite_number(priority)
                expected = recorded + (escalation_total or 0)
                prio_bad = (current is None
                            or abs(current - expected) > 0.001)
    return kind_bad, due_bad, prio_bad

_UNSET = object()

def task_escalation(c, task_id):
    """(total tier bumps, highest tier) from escalated_overdue audits.

    Sweep adds the tier value to priority on each escalation and
    audits it, so the audit trail alone determines both the
    legitimate priority and escalated_tier."""
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables:
        return 0, 0
    total = highest = 0
    for r in c.execute(
            "SELECT detail FROM audit WHERE entity=? AND "
            "action='escalated_overdue' ORDER BY rowid", (task_id,)):
        m = re.search(r"\btier (\d+)\s*$", str(r[0] or ""))
        if m:
            total += int(m.group(1))
            highest = max(highest, int(m.group(1)))
    return total, highest

def task_creation_detail(c, task_id):
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables:
        return None
    row = c.execute(
        "SELECT detail FROM audit WHERE entity=? AND "
        "action='task_created' ORDER BY rowid LIMIT 1",
        (task_id,)).fetchone()
    return row[0] if row else None

# Every notification state/channel the outbox creates. A notification
# whose state is outside NOTIFICATION_STATES previously vanished from
# dispatch and consent-withdrawal cancellation (both filter known
# states) and verified 'clean' - outreach neither sent, cancelled,
# nor visible, and a late failure report resurrected it to
# retry-pending. Unknown state is not terminal and not sendable;
# unknown channel can never match a provider. Surface, never
# repair silently.
# `sent` = provider ACCEPTED the message (dispatched), never
# "delivered": only a recorded provider delivery receipt moves a
# notification to `delivered` (human_response.record_delivery_receipt).
# Claiming delivery from dispatch alone was the queued_no_provider
# gap in reverse - a database row is not proof a human was reached.
NOTIFICATION_STATES = ("queued_no_provider", "sending", "sent",
                       "delivered", "delivery_failed",
                       "failed_retry_pending", "failed_escalated",
                       "cancelled_consent")
NOTIFICATION_TERMINAL = ("delivered", "delivery_failed",
                         "failed_escalated", "cancelled_consent")
NOTIFICATION_CHANNELS = ("sms", "whatsapp")

# Every ingest-job kind/state the worker creates. A job whose state
# is outside JOB_STATES previously never ran (worker claims only
# pending/running-stale), was misreported by sync_status as
# uploaded_unconfirmed, verified 'clean', and retained its full
# waveform payload indefinitely - a recording neither processed,
# failed, nor visible as an exception. Unknown kind must not be
# executed as an ingest. Surface, never repair silently.
JOB_KINDS = ("ingest",)
JOB_STATES = ("pending", "running", "done", "dead_letter")

# Every referral state the pathway creates. Forging a referral row
# alone (state pending->completed, destination redirected, due
# pushed a year out) verified 'clean', vanished from overdue
# tracking, and allowed a second active referral for the same
# recording (verified live 2026-12-31): state/destination/due
# rested on one editable row while history and the audit trail
# still recorded pending at the original destination. The row
# must agree with its history (latest entry) and audit copies
# (creation destination/due, latest referral_* action). Absent
# audit copy (legacy row) is not a disagreement; empty/corrupt
# history is. Surface, never repair silently.
REFERRAL_STATES = ("pending", "sent", "acknowledged",
                   "appointment_booked", "missed", "failed",
                   "unreachable", "attended", "completed", "cancelled")
REFERRAL_TERMINAL = ("completed", "cancelled")

def referral_corrupt(c, ref):
    """Referral row vs history/audit copies (see REFERRAL_STATES)."""
    def _get(k):
        try:
            return ref[k]
        except Exception:
            return None
    state = _get("state")
    if state not in REFERRAL_STATES:
        return True
    if finite_number(_get("due")) is None:
        return True
    try:
        hist = json.loads(_get("history") or "")
    except Exception:
        return True
    if not isinstance(hist, list) or not hist or not all(
            isinstance(h, dict) and h.get("state") in REFERRAL_STATES
            for h in hist):
        return True
    if hist[0]["state"] != "pending" or hist[-1]["state"] != state:
        return True
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables:
        return False
    rows = c.execute(
        "SELECT action,detail FROM audit WHERE entity=? AND "
        "action LIKE 'referral\\_%' ESCAPE '\\' ORDER BY rowid",
        (_get("id"),)).fetchall()
    if not rows:
        return False
    created = next((r for r in rows if r["action"] == "referral_created"),
                   None)
    if created is not None:
        detail = created["detail"] or ""
        if detail.startswith("due="):
            parts = detail.split()
            recorded = {}
            for part in parts:
                if "=" in part:
                    k, v = part.split("=", 1); recorded[k] = v
            try:
                due_bad = abs(float(recorded["due"])
                              - finite_number(_get("due"))) > 1.0
            except Exception:
                due_bad = True
            dest_hash = hashlib.sha256(
                str(_get("destination") or "").encode()).hexdigest()[:16]
            if due_bad or recorded.get("dest_sha256") != dest_hash:
                return True
        elif detail != (_get("destination") or ""):
            return True  # legacy plain-destination copy
    latest = rows[-1]["action"][len("referral_"):]
    if latest == "created":
        latest = "pending"
    return latest != state

def cancel_referrals(c, recording_id, now, actor, reason=""):
    """Cancel live referrals, appending history + audit copies so
    state/history/audit stay in agreement. Corrupt history is left
    untouched (verifier flags it) but the pathway still stops."""
    try:
        rows = c.execute(
            "SELECT id,history FROM referrals WHERE recording_id=? AND "
            "state IN ('pending','sent','acknowledged',"
            "'appointment_booked','missed','failed','unreachable')",
            (recording_id,)).fetchall()
    except Exception:
        return 0  # referrals table not created yet on this DB
    for r in rows:
        try:
            hist = json.loads(r["history"] or "")
        except Exception:
            hist = None
        if isinstance(hist, list) and all(
                isinstance(h, dict) for h in hist):
            hist = hist + [{"state": "cancelled", "at": now,
                            "actor": actor, "reason": reason}]
            c.execute("UPDATE referrals SET state='cancelled', updated=?, "
                      "history=? WHERE id=?",
                      (now, json.dumps(hist), r["id"]))
        else:
            c.execute("UPDATE referrals SET state='cancelled', updated=? "
                      "WHERE id=?", (now, r["id"]))
        audit(c, actor, "referral_cancelled", r["id"], reason)
    return len(rows)

def clean_text(value, field, max_len):
    """Reject control characters (log/UI injection) in stored free text."""
    if value is None: return None
    if not isinstance(value, str) or len(value) > max_len:
        raise InputError(f"{field} must be a string up to {max_len} chars")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise InputError(f"{field} must not contain control characters")
    return value

def validate_entity_id(value, field="patient_id"):
    """Non-string ids silently matched nothing and reported an empty
    patient/clinic; an id is a short clean string or it is an error.
    Unknown string ids keep their existing empty/404 semantics."""
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise InputError(f"{field} must be a non-empty string up to 64 chars")
    return clean_text(value, field, 64)

def require_actor(actor):
    """Accountability: clinical actions need a named, clean actor.
    Empty/newline actors made decisions, completions and deletions
    unattributable or forgeable in queue/audit views."""
    clean_text(actor, "actor", 64)
    if not isinstance(actor, str) or not actor.strip():
        raise InputError("actor required (named clinician/system actor)")
    return actor

_NON_HUMAN_ACTORS = {"", "admin", "administrator", "agent", "ai",
                     "anonymous", "auto", "automation", "bot", "everest",
                     "model", "muse", "none", "null", "root", "system",
                     "tbd", "unknown"}

def require_clinician_actor(actor):
    """Diagnosis/reopen are human clinical acts. Reserved non-human
    actor names (agent/system/Everest/admin/...) previously recorded
    afib_confirmed decisions in core (hostile test 2026-12-31): the
    API role gate is the primary control, this is defence in depth so
    no caller path can attribute a diagnosis to the agent itself.
    Actor strings remain caller-asserted; SSO is a pilot gate."""
    require_actor(actor)
    if actor.strip().lower() in _NON_HUMAN_ACTORS:
        raise InputError(
            f"actor {actor!r} is not a named clinician; clinical "
            "decisions cannot be attributed to the agent/system")
    return actor

def validate_recording(samples, fs):
    if isinstance(fs, (bool, np.bool_)) \
            or not isinstance(fs, (int, float, np.integer, np.floating)) \
            or fs != fs or fs in (float("inf"), float("-inf")) \
            or not (100 <= fs <= 2000):
        raise InputError(f"sample rate {fs} outside supported 100-2000 Hz")
    # Cap before scanning/converting: a hostile multi-million-sample
    # list must be refused by length, not copied into numpy first
    # (memory exhaustion before the duration check ever ran).
    if isinstance(samples, (list, tuple, np.ndarray)) \
            and len(samples) > 2000 * 600:
        raise InputError("recording too long: maximum 10 minutes per ingest")
    # Strict sample types at the core choke point, matching API/jobs:
    # numpy silently coerced bool arrays to 1.0/0.0 and string/bytes
    # samples to floats, so a boolean or text "waveform" could be scored.
    from decimal import Decimal
    if isinstance(samples, np.ndarray):
        if samples.dtype.kind not in "fiu":
            raise InputError("samples must be numeric (single-lead ECG values)")
    elif isinstance(samples, (list, tuple)):
        if any(isinstance(v, (bool, np.bool_))
               or not isinstance(v, (int, float, Decimal,
                                     np.integer, np.floating))
               for v in samples):
            raise InputError("samples must be numeric, not boolean/text")
    else:
        raise InputError("samples must be a list or array of numeric values")
    try:
        x = np.asarray(samples, dtype=float)
    except (TypeError, ValueError, OverflowError):
        raise InputError("samples must be numeric (single-lead ECG values)")
    if x.ndim != 1:
        raise InputError("samples must be a 1-D array (single lead)")
    if len(x) < fs * 5:
        raise InputError(f"recording too short: {len(x)/fs:.1f}s, minimum 5s")
    if len(x) > fs * 600:
        raise InputError("recording too long: maximum 10 minutes per ingest")
    if not np.all(np.isfinite(x)):
        raise InputError("samples contain NaN or infinite values")
    if np.std(x) == 0:
        raise InputError("flat signal: no variation in samples")
    return x

def analyze(samples, fs=300):
    """Quality gate first: noise never reaches the AFib classifier."""
    x = validate_recording(samples, fs)
    sqi = sqi_features(x, fs)
    if not np.all(np.isfinite(sqi["_vec"])):
        return {"quality_score": 1.0, "band": "unreadable", "afib_score": None,
                "action": "re-record: signal features degenerate"}
    q = float(MODELS["quality"].predict_proba([sqi["_vec"]])[0, 1])
    if q >= META["quality_reject_t"]:
        return {"quality_score": q, "band": "unreadable", "afib_score": None,
                "action": "re-record: check electrodes, sit still, dry skin",
                "sqi": {k: round(v, 4) for k, v in sqi.items() if not k.startswith("_")}}
    rhy = rhythm_features(x, fs)
    if rhy is None or not np.all(np.isfinite(rhy["_vec"])):
        return {"quality_score": q, "band": "unreadable", "afib_score": None,
                "action": "re-record: too few beats detected"}
    s = float(MODELS["afib"].predict_proba([rhy["_vec"]])[0, 1])
    band = "high" if s >= META["afib_high_t"] else "borderline" if s >= META["afib_borderline_t"] else "low"
    return {"quality_score": q, "afib_score": s, "band": band,
            "heart_rate_bpm": rhy["heart_rate_bpm"], "beats": rhy["beats"],
            "rr_cv": rhy["rr_cv"], "rmssd_ms": rhy["rmssd_ms"],
            "_rhy": {k: v for k, v in rhy.items() if not k.startswith("_")},
            "action": {"high": "clinician confirmation + 12-lead ECG referral",
                       "borderline": "clinician review; repeat recording",
                       "low": "routine; re-screen per program schedule"}[band]}

CONSENT_STATUSES = ("granted", "declined", "withdrawn", "unknown")

def consent_corrupt(c, patient_id, status, version):
    """Patient consent row vs latest consent_* audit copy.

    Forging patients.consent_status withdrawn->granted alone
    verified 'clean', scored screening and authorised outreach
    (verified live 2026-12-31): the audit trail still recorded
    the withdrawal nobody re-granted. Row and latest audit must
    agree on status and form version. Absent audit copy (legacy
    row created before consent auditing) is not a disagreement.
    A named set_consent repairs by writing a new agreeing audit."""
    if status not in CONSENT_STATUSES:
        return True
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "audit" not in tables:
        return False
    row = c.execute(
        "SELECT action,detail FROM audit WHERE entity=? AND action IN "
        "('consent_granted','consent_declined','consent_withdrawn',"
        "'consent_unknown') ORDER BY rowid DESC LIMIT 1",
        (patient_id,)).fetchone()
    if row is None:
        return False
    if row["action"] != "consent_" + status:
        return True
    return (row["detail"] or "") != (version or "")

def governance_hold_reasons(patient, environment, c=None):
    """Clinical screening requires granted consent AND known age.
    Unknown is not consent and not adult: hold, never screen silently.
    Research/development are governed by their own approvals, not this gate."""
    if environment != "clinical":
        return []
    reasons = []
    if (patient["consent_status"] or "unknown") != "granted":
        reasons.append(f"consent_status={patient['consent_status'] or 'unknown'} (granted required)")
    elif c is not None and consent_corrupt(
            c, patient["id"], patient["consent_status"],
            patient["consent_version"] if "consent_version" in patient.keys()
            else None):
        reasons.append("consent record copies disagree (row vs audit "
                       "trail); integrity review required, consent not "
                       "provable")
    if c is not None and patient_demographics_corrupt(c, patient["id"]):
        reasons.append("patient demographics copies disagree (row vs "
                       "creation audit hash); integrity review required, "
                       "eligibility/risk not provable")
    if c is not None and patient_identity_corrupt(c, patient["id"]):
        reasons.append("patient identity copies disagree (row vs "
                       "creation audit hash); integrity review required, "
                       "identity/destination not provable")
    if c is not None and patient_tenant_corrupt(c, patient["id"]):
        reasons.append("patient tenant copies disagree (row vs "
                       "creation audit stamp); integrity review "
                       "required, owning clinic not provable")
    _age = patient["age"]
    if _age is None or isinstance(_age, bool) or not isinstance(_age, (int, float)) \
            or _age != _age or _age in (float("inf"), float("-inf")) or not (0 <= _age <= 130):
        reasons.append("age unknown/implausible (validated population is adults; age required)")
    elif _age < DEFAULT_PROTOCOL["eligibility"]["min_age"]:
        reasons.append(f"age {_age} under {DEFAULT_PROTOCOL['eligibility']['min_age']}: outside validated population")
    keys = patient.keys() if hasattr(patient, "keys") else []
    for _k, _msg in (("known_afib", "known AFib: management pathway, not screening"),
                     ("pacemaker", "pacemaker: clinician review route, not screening")):
        if _k in keys:
            _v = patient[_k]
            if _v is True or _v == 1 and not isinstance(_v, str):
                reasons.append(_msg)
            elif _v is not None and not (isinstance(_v, bool) or _v in (0, 1)):
                reasons.append(f"{_k} not boolean: unknown, clinician review required")
    return reasons

def _ectopy_note(res):
    """Ectopy flag surfaced where the clinician works: the queue task.
    MIT-BIH dose-response: frequent ectopy is the dominant FP mechanism,
    so a high/borderline flag with ectopy pattern must say so up front.
    Descriptive only; never changes band or locked thresholds."""
    flags = ((res.get("reasoning") or {}).get("rhythm_flags") or [])
    for f in flags:
        if f.get("flag") == "ectopy_pattern_observed":
            return (f" Ectopy pattern observed ({f.get('evidence','')}) — "
                    "frequent ectopy mimics AFib on RR features; descriptive "
                    "flag only, clinician interpretation required.")
    return ""

def _pathway_tasks(c, rid, patient_id, patient, res, safety, now):
    """Autonomous next step for a scored clinical recording. Returns state."""
    state = {"unreadable": "awaiting_rerecord", "low": "closed_routine",
             "borderline": "awaiting_clinician", "high": "awaiting_clinician"}[res["band"]]
    if safety and state == "closed_routine":
        state = "awaiting_clinician"
    prio = risk_weight(patient) * (3 if res["band"] == "high" else 2 if res["band"] == "borderline" else 1)
    if safety and res["band"] in ("low", "unreadable"):
        state = "awaiting_clinician"
        _task(c, rid, patient_id, "clinician_confirm", max(prio, 4.0), now + 86400,
              "Safety gate: " + "; ".join(safety) + " \u2014 clinician review" + _ectopy_note(res))
    if res["band"] == "unreadable":
        fails = c.execute("SELECT COUNT(*) n FROM recordings WHERE patient_id=? AND band='unreadable'",
                          (patient_id,)).fetchone()["n"]
        if fails >= DEFAULT_PROTOCOL["repeated_unreadable_threshold"]:
            _task(c, rid, patient_id, "clinician_confirm", max(prio, 4.0), now + 86400,
                  "Repeated unreadable traces: clinician/operator review, alternative ECG route (12-lead)")
        else:
            _task(c, rid, patient_id, "rerecord", prio, now + 86400, res["action"])
    elif res["band"] in ("high", "borderline"):
        sla_h = DEFAULT_PROTOCOL["review_sla_hours"][res["band"]]
        _task(c, rid, patient_id, "clinician_confirm", prio,
              now + sla_h*3600, res["action"] + _ectopy_note(res))
        if res["band"] == "borderline":
            for d in DEFAULT_PROTOCOL["repeat_days_borderline"]:
                _task(c, rid, patient_id, "repeat_recording", prio,
                      now + d*86400, f"Repeat ECG day +{d} (borderline protocol)")
    return state


def _analyze_in_envelope(samples, fs):
    """DECISION (2026-12-31, adversarial finding): fs outside the validated
    200-500 Hz envelope is NOT scored. Models were validated at 300 Hz
    (CinC) with resampled-fs subgroup checks only; scoring 100 Hz or
    1000 Hz traces would present unvalidated numbers as screening.
    Result: unreadable, no AFib/quality score, re-record on a supported
    device. analyze() remains available for offline validation research,
    but the clinical ingest path never scores out-of-envelope."""
    fs_lo, fs_hi = DEFAULT_PROTOCOL["supported_fs_hz"]
    # Hostile robustness 2026-12-31 (real traces, labelled transforms):
    # protocol min_duration_s=10 was unenforced -- a 5 s Normal crop
    # scored low/closed_routine; and an exact-flat tail up to 75% of
    # a 30 s trace still scored (quality gate blind to dropout), low
    # auto-closing on 7.5 s of live signal. Both are acquisition
    # failures, not screening results: unreadable, no score, safety
    # flag routes to clinician + rerecord. Real CinC traces' longest
    # exact-constant run is 12 samples (40 ms); >=1 s exact-constant
    # is dropout/flatline, never physiology to auto-close.
    if not (fs_lo <= fs <= fs_hi):
        validate_recording(samples, fs)
        return ({"band": "unreadable", "afib_score": None, "quality_score": None,
                 "action": f"re-record on supported device: fs {fs} Hz outside validated {fs_lo}-{fs_hi} Hz envelope",
                 "_no_inference": True,
                 "fs_envelope": {"fs": fs, "validated_hz": [fs_lo, fs_hi], "scored": False}},
                None, [f"fs {fs} outside validated {fs_lo}-{fs_hi} Hz envelope"])
    _x = validate_recording(samples, fs)
    _dur = len(_x) / fs
    _min_dur = DEFAULT_PROTOCOL["min_duration_s"]
    if _dur < _min_dur:
        return ({"band": "unreadable", "afib_score": None,
                 "quality_score": None,
                 "action": f"re-record: {_dur:.1f}s below protocol minimum {_min_dur}s, not scored",
                 "_no_inference": True,
                 "duration_envelope": {"duration_s": round(_dur, 2),
                                       "min_duration_s": _min_dur,
                                       "scored": False}},
                None, [f"duration {_dur:.1f}s below protocol minimum {_min_dur}s"])
    _d = (np.diff(_x) == 0).view(np.int8)
    _idx = np.flatnonzero(np.diff(np.concatenate(([0], _d, [0]))))
    _longest_flat = int((_idx[1::2] - _idx[::2]).max()) + 1 if len(_idx) else 1
    if _longest_flat >= fs:  # >=1 s exact-constant segment
        return ({"band": "unreadable", "afib_score": None,
                 "quality_score": None,
                 "action": "re-record: flat/dropout segment "
                           f"{_longest_flat / fs:.1f}s in trace, not scored; "
                           "check electrodes and patient",
                 "_no_inference": True,
                 "flat_segment": {"longest_flat_s": round(_longest_flat / fs, 2),
                                  "scored": False}},
                None, [f"flat/dropout segment {_longest_flat / fs:.1f}s: "
                       "clinician/operator review, not a screening result"])
    if not (fs_lo <= fs <= fs_hi):
        validate_recording(samples, fs)
        return ({"band": "unreadable", "afib_score": None, "quality_score": None,
                 "action": f"re-record on supported device: fs {fs} Hz outside validated {fs_lo}-{fs_hi} Hz envelope",
                 "_no_inference": True,
                 "fs_envelope": {"fs": fs, "validated_hz": [fs_lo, fs_hi], "scored": False}},
                None, [f"fs {fs} outside validated {fs_lo}-{fs_hi} Hz envelope"])
    res = analyze(samples, fs)
    return res, res.pop("_rhy", None), []


def _recheck_patient_for_write(c, patient_id, environment, scored):
    """Chaos race (verified live 2026-12-31): analysis takes time;
    a deletion/consent-withdrawal landing during analysis was
    invisible to the pre-analysis patient read, so ingest then
    inserted a recording + open clinician task for a deleted,
    withdrawn patient and integrity verified clean (20/20 races).
    Take the write lock and re-read the patient immediately before
    inserting; deletion holds BEGIN IMMEDIATE, so either deletion
    commits first (we refuse) or we commit first (deletion then
    removes our rows). No interleaving resurrects erased data."""
    c.rollback()  # end read snapshot; upgrade would BUSY_SNAPSHOT
    c.execute("BEGIN IMMEDIATE")
    patient = c.execute("SELECT * FROM patients WHERE id=?",
                        (patient_id,)).fetchone()
    if patient is None or patient["name"] == "[deleted]":
        c.rollback()
        raise InputError("patient data deleted: ingest not authorised")
    if scored and governance_hold_reasons(patient, environment, c):
        c.rollback()
        raise InputError(
            "consent/governance state changed during ingest; "
            "recording not scored or stored, retry to apply the hold")
    return patient


def _ingest_once(patient_id, samples, fs=300, source="upload", idempotency_key=None, environment="clinical", lead_config=None):
    c = db()
    try:
        return _ingest_body(c, patient_id, samples, fs, source, idempotency_key, environment, lead_config)
    except Exception:
        c.rollback()  # loser of idempotency race must not leak write lock
        raise
    finally:
        c.close()

def _ingest_body(c, patient_id, samples, fs=300, source="upload", idempotency_key=None, environment="clinical", lead_config=None):
    """Agent intake: analyze, set state, create the next task autonomously.
    Idempotency: same key returns the original recording, never duplicates."""
    clean_text(source, "source", 64)
    clean_text(idempotency_key, "idempotency_key", 64)
    if environment not in ENVIRONMENTS:
        raise InputError(f"environment must be one of {ENVIRONMENTS}")
    if environment == "clinical":
        # Pilot entry control: pilot/production clinical activation
        # requires signed GO evidence for all 7 readiness areas,
        # re-checked on every ingest (expiry can pass mid-run).
        # No config flag grants GO; see agent/pilot_gate.py.
        from . import pilot_gate
        if pilot_gate.pilot_requested():
            pilot_gate.require_go(MODEL_VERSION, PROTOCOL_VERSION)
    try:
        lead, lead_status, lead_note = normalize_lead_config(lead_config)
    except ValueError as e:
        raise InputError(str(e))
    now = time.time()
    patient = c.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
    if patient is None:
        raise InputError(f"unknown patient_id {patient_id}")
    if patient["name"] == "[deleted]":
        # Tombstone: a queued/offline job or direct re-upload after
        # controlled deletion must not resurrect recordings/tasks
        # for a patient whose data was deleted (verified live).
        raise InputError("patient data deleted: ingest not authorised")
    if isinstance(samples, (list, tuple, np.ndarray)) \
            and len(samples) > 2000 * 600:
        raise InputError("recording too long: maximum 10 minutes per ingest")
    payload_hash = hashlib.sha256(
        np.asarray(samples, dtype=np.float64).tobytes()
        + f"|fs={fs}|env={environment}|lead={lead}".encode()).hexdigest()
    if idempotency_key:
        prev = c.execute("SELECT * FROM idempotency WHERE patient_id=? AND key=?",
                         (patient_id, idempotency_key)).fetchone()
        if prev:
            if prev["payload_hash"] != payload_hash:
                raise InputError("idempotency key reused with different payload")
            rec = c.execute("SELECT * FROM recordings WHERE id=?",
                            (prev["recording_id"],)).fetchone()
            if rec is None:
                # Deleted between the tombstone check and replay:
                # never resurrect or crash on the missing recording.
                raise InputError("patient data deleted: ingest not authorised")
            # Replay must not trust the detail-JSON copy alone: a
            # tampered/corrupt detail previously returned a forged
            # low band for a high recording (and crashed on bad
            # JSON). Columns + locked protocol are authoritative;
            # any disagreement fails closed, never reassures.
            try:
                detail = json.loads(rec["detail"] or "")
            except (TypeError, ValueError):
                detail = None
            if (not isinstance(detail, dict)
                    or detail.get("band") != rec["band"]
                    or detail.get("afib_score") != rec["afib_score"]
                    or detail.get("quality_score") != rec["quality_score"]
                    or detail.get("thresholds_locked")
                    != dict(DEFAULT_PROTOCOL["thresholds_locked"])):
                raise InputError(
                    "recording detail inconsistent with stored result; "
                    "idempotent replay refused pending integrity review")
            return {"recording_id": rec["id"], **detail,
                    "state": rec["state"], "idempotent_replay": True}
    rid = uuid.uuid4().hex[:12]
    hold = governance_hold_reasons(patient, environment, c)
    if hold:
        # Store waveform for later release; do NOT score. No band, no
        # AFib/quality score, no inference provenance (none ran).
        validate_recording(samples, fs)
        res = {"band": "held", "afib_score": None, "quality_score": None,
               "state": "on_hold_governance", "governance_hold": hold,
               "action": "obtain granted consent and/or record age, then release hold",
               "model_version": MODEL_VERSION, "protocol_version": PROTOCOL_VERSION,
               "preprocessing_version": PREPROCESSING_VERSION,
               "thresholds_locked": dict(DEFAULT_PROTOCOL["thresholds_locked"]),
               "environment": environment,
               "lead_config": lead,
               "lead_validation": {"status": lead_status, "note": lead_note},
               "validation_report": "docs/model-card-and-validation-report.md",
               "safety_flags": []}
        raw = np.asarray(samples, dtype=np.float32).tobytes()
        res["waveform_sha256"] = hashlib.sha256(raw).hexdigest()
        patient = _recheck_patient_for_write(c, patient_id, environment,
                                             scored=False)
        c.execute("INSERT INTO recordings(id,patient_id,source,fs,n_samples,quality_score,afib_score,band,hr,state,detail,created,updated,environment,model_version,protocol_version,lead_config,tenant_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, patient_id, source, fs, len(samples), None, None,
                   "held", None, "on_hold_governance", json.dumps(res), now, now,
                   environment, MODEL_VERSION, PROTOCOL_VERSION, lead,
                   patient["tenant_id"] or "default"))
        c.execute("INSERT INTO waveforms(recording_id,fs,sha256,compressed) VALUES(?,?,?,?)",
                  (rid, fs, res["waveform_sha256"], zlib.compress(raw, 6)))
        if idempotency_key:
            c.execute("INSERT INTO idempotency(patient_id,key,payload_hash,recording_id) VALUES(?,?,?,?)",
                      (patient_id, idempotency_key, payload_hash, rid))
        audit(c, "agent", "governance_hold", rid, "; ".join(hold))
        _task(c, rid, patient_id, "governance_hold", 3.0, now + 86400,
              "Governance hold, screening not run: " + "; ".join(hold))
        c.commit()
        return {"recording_id": rid, **res}
    res, rhy, envelope_safety = _analyze_in_envelope(samples, fs)
    res["model_version"] = MODEL_VERSION
    res["protocol_version"] = PROTOCOL_VERSION
    res["preprocessing_version"] = PREPROCESSING_VERSION
    res["thresholds_locked"] = dict(DEFAULT_PROTOCOL["thresholds_locked"])
    res["environment"] = environment
    res["lead_config"] = lead
    res["lead_validation"] = {"status": lead_status, "note": lead_note}
    res["validation_report"] = "docs/model-card-and-validation-report.md"
    # safety gate: low AFib score never auto-closes a dangerous trace
    hr = res.get("heart_rate_bpm") or 0
    qrs_w = (rhy or {}).get("qrs_width_s", 0)
    safety = list(envelope_safety)
    lo, hi = DEFAULT_PROTOCOL["low_band_safety_hr_bpm"]
    if hr and (hr > hi or hr < lo): safety.append(f"heart rate {hr:.0f} bpm outside {lo}-{hi}")
    if qrs_w and qrs_w > DEFAULT_PROTOCOL["wide_qrs_s"]: safety.append(f"wide QRS {qrs_w*1000:.0f} ms")
    if lead_status in LEAD_REVIEW_STATUSES:
        safety.append(f"lead {lead} {lead_status}: {lead_note}")
    res["safety_flags"] = safety
    res["reasoning"] = reason(dict(patient) if patient else None, res, rhy)
    state = {"unreadable": "awaiting_rerecord", "low": "closed_routine",
             "borderline": "awaiting_clinician", "high": "awaiting_clinician"}[res["band"]]
    if safety and state == "closed_routine":
        state = "awaiting_clinician"
    # Tenant stamped at insert from the patient: patching it later
    # (clinical layer) left recording_ingested/task_created audit
    # rows stamped 'default' and leaking across tenants.
    raw = np.asarray(samples, dtype=np.float32).tobytes()
    res["waveform_sha256"] = hashlib.sha256(raw).hexdigest()
    patient = _recheck_patient_for_write(c, patient_id, environment,
                                         scored=True)
    c.execute("INSERT INTO recordings(id,patient_id,source,fs,n_samples,quality_score,afib_score,band,hr,state,detail,created,updated,environment,model_version,protocol_version,lead_config,tenant_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (rid, patient_id, source, fs, len(samples), res["quality_score"],
               res.get("afib_score"), res["band"], res.get("heart_rate_bpm"),
               state, json.dumps(res), now, now, environment, MODEL_VERSION, PROTOCOL_VERSION, lead,
               patient["tenant_id"] or "default"))
    c.execute("INSERT INTO waveforms(recording_id,fs,sha256,compressed) VALUES(?,?,?,?)",
              (rid, fs, res["waveform_sha256"], zlib.compress(raw, 6)))
    if idempotency_key:
        c.execute("INSERT INTO idempotency(patient_id,key,payload_hash,recording_id) VALUES(?,?,?,?)",
                  (patient_id, idempotency_key, payload_hash, rid))
    if not res.pop("_no_inference", False):
        c.execute("INSERT OR REPLACE INTO inference_provenance(recording_id,model_version,quality_model_sha256,afib_model_sha256,quality_threshold,borderline_threshold,high_threshold,input_sha256,fs,n_samples,band,quality_score,afib_score,created,lead_config,waveform_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, MODEL_VERSION, MODELS["quality"].digest, MODELS["afib"].digest,
                   META["quality_reject_t"], META["afib_borderline_t"], META["afib_high_t"],
                   payload_hash, fs, len(samples), res["band"],
                   res["quality_score"], res.get("afib_score"), now, lead,
                   res["waveform_sha256"]))
    audit(c, "agent", "recording_ingested", rid, f"band={res['band']} safety={safety}")
    # autonomous next step (clinical environment only; research/dev never enter clinical queue)
    if environment != "clinical":
        c.commit()
        return {"recording_id": rid, "state": state, **res}
    state = _pathway_tasks(c, rid, patient_id, patient, res, safety, now)
    c.execute("UPDATE recordings SET state=? WHERE id=?", (state, rid))
    c.commit()
    return {"recording_id": rid, "state": state, **res}

def ingest(patient_id, samples, fs=300, source="upload", idempotency_key=None, environment="clinical", lead_config=None):
    """Concurrent same-key ingest must replay, not 500: on UNIQUE conflict
    the winner's recording is returned (payload mismatch still rejected)."""
    for attempt in range(5):
        try:
            return _ingest_once(patient_id, samples, fs, source, idempotency_key, environment, lead_config)
        except sqlite3.IntegrityError:
            if not idempotency_key:
                raise
            return _ingest_once(patient_id, samples, fs, source, idempotency_key, environment, lead_config)
        except sqlite3.OperationalError as e:
            if "locked" not in str(e) or attempt == 4:
                raise
            time.sleep(0.2 * (attempt + 1))

def release_governance_hold(recording_id, actor="clinician"):
    """Release a held recording once consent granted + age known.
    Scores the stored waveform in place: same recording id, full audit.
    Refuses if governance reasons remain; never bypasses the gate."""
    require_actor(actor)  # releasing a hold scores a held trace: attributable
    c = db(); now = time.time()
    # Serialize check-then-act: concurrent decisions must not both pass
    # the state guard and duplicate history/referral tasks (2026-12-31).
    c.execute("BEGIN IMMEDIATE")
    rec = c.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not rec:
        c.rollback(); raise ValueError("unknown recording")
    if rec["state"] != "on_hold_governance":
        c.rollback(); raise InputError(f"recording is {rec['state']}, not on governance hold")
    patient = c.execute("SELECT * FROM patients WHERE id=?", (rec["patient_id"],)).fetchone()
    try:
        _env = recording_environment(rec)
        recording_tenant(c, rec)
        recording_patient(c, rec)
        recording_provenance(c, rec)
    except InputError:
        c.rollback(); raise
    hold = governance_hold_reasons(patient, _env, c)
    if hold:
        c.rollback(); raise InputError("governance hold remains: " + "; ".join(hold))
    lead, lead_status, lead_note = normalize_lead_config(rec["lead_config"])
    wf = get_waveform(recording_id)
    res, rhy, envelope_safety = _analyze_in_envelope(wf["samples"], wf["fs"])
    res.update({"model_version": MODEL_VERSION, "protocol_version": PROTOCOL_VERSION,
                "preprocessing_version": PREPROCESSING_VERSION,
                "thresholds_locked": dict(DEFAULT_PROTOCOL["thresholds_locked"]),
                "environment": _env,
                "lead_config": lead,
                "lead_validation": {"status": lead_status, "note": lead_note},
                "validation_report": "docs/model-card-and-validation-report.md",
                "governance_hold_released_by": actor})
    hr = res.get("heart_rate_bpm") or 0
    qrs_w = (rhy or {}).get("qrs_width_s", 0)
    safety = list(envelope_safety)
    lo, hi = DEFAULT_PROTOCOL["low_band_safety_hr_bpm"]
    if hr and (hr > hi or hr < lo): safety.append(f"heart rate {hr:.0f} bpm outside {lo}-{hi}")
    if qrs_w and qrs_w > DEFAULT_PROTOCOL["wide_qrs_s"]: safety.append(f"wide QRS {qrs_w*1000:.0f} ms")
    if lead_status in LEAD_REVIEW_STATUSES:
        safety.append(f"lead {lead} {lead_status}: {lead_note}")
    res["safety_flags"] = safety
    res["reasoning"] = reason(dict(patient), res, rhy)
    res["waveform_sha256"] = wf["sha256"]
    # Detail is overwritten with the scored result below; the
    # symptoms/acquisition second copies written at ingest must
    # survive release or the escalation/attribution proof is lost.
    try:
        _old_detail = json.loads(rec["detail"] or "{}")
    except Exception:
        _old_detail = {}
    if isinstance(_old_detail, dict):
        for _k in ("symptoms", "acquisition"):
            if _k in _old_detail:
                res[_k] = _old_detail[_k]
    c.execute("""UPDATE recordings SET quality_score=?, afib_score=?, band=?, hr=?,
                 detail=?, updated=? WHERE id=?""",
              (res["quality_score"], res.get("afib_score"), res["band"],
               res.get("heart_rate_bpm"), json.dumps(res), now, recording_id))
    payload_hash = hashlib.sha256(
        np.asarray(wf["samples"], dtype=np.float64).tobytes()
        + f"|fs={wf['fs']}|env={res['environment']}|lead={lead}".encode()).hexdigest()
    if not res.pop("_no_inference", False):
        c.execute("INSERT OR REPLACE INTO inference_provenance(recording_id,model_version,quality_model_sha256,afib_model_sha256,quality_threshold,borderline_threshold,high_threshold,input_sha256,fs,n_samples,band,quality_score,afib_score,created,lead_config,waveform_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (recording_id, MODEL_VERSION, MODELS["quality"].digest, MODELS["afib"].digest,
                   META["quality_reject_t"], META["afib_borderline_t"], META["afib_high_t"],
                   payload_hash, wf["fs"], len(wf["samples"]), res["band"],
                   res["quality_score"], res.get("afib_score"), now, lead,
                   wf["sha256"]))
    c.execute("""UPDATE tasks SET state='done', done=? WHERE recording_id=?
                 AND kind='governance_hold' AND state='open'""", (now, recording_id))
    audit(c, actor, "governance_hold_released", recording_id, f"band={res['band']}")
    state = _pathway_tasks(c, recording_id, rec["patient_id"], patient, res, safety, now)
    # Parity with ingest_with_safety low-band protocol: release must not
    # silently skip audit sampling or high-risk repeat scheduling.
    if res["band"] == "low":
        import hashlib as _hl
        if int(_hl.sha256(recording_id.encode()).hexdigest(), 16) % DEFAULT_PROTOCOL["low_band_audit_every"] == 0:
            _task(c, recording_id, rec["patient_id"], "low_band_audit", 1.0,
                  now + DEFAULT_PROTOCOL["low_band_audit_due_days"]*86400,
                  "Low-band audit sample (1-in-20): clinician review for false-negative measurement")
            res["audit_sampled"] = True
        urgent_open = c.execute("SELECT 1 FROM tasks WHERE recording_id=? AND kind='urgent_symptom_review' AND state='open'",
                                (recording_id,)).fetchone()
        if risk_weight(patient) >= 2.0 and not urgent_open:
            for d in DEFAULT_PROTOCOL["repeat_days_borderline"]:
                _task(c, recording_id, rec["patient_id"], "repeat_recording", 2.0,
                      now + d*86400, f"High stroke-risk, low result: repeat ECG day +{d}")
            res["repeat_protocol"] = list(DEFAULT_PROTOCOL["repeat_days_borderline"])
    c.execute("UPDATE recordings SET state=? WHERE id=?", (state, recording_id))
    c.commit()
    return {"recording_id": recording_id, "state": state, **res}


def _task(c, rid, pid, kind, prio, due, detail):
    tid = uuid.uuid4().hex[:12]
    row = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (rid,)).fetchone()
    if not row or not row["tenant_id"]:
        row = c.execute("SELECT tenant_id FROM patients WHERE id=?", (pid,)).fetchone()
    tenant = (row["tenant_id"] if row and row["tenant_id"] else "default")
    c.execute("INSERT INTO tasks(id,recording_id,patient_id,kind,priority,due,state,detail,created,done,tenant_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (tid, rid, pid, kind, prio, due, "open", detail, time.time(), None, tenant))
    # Creation copy of kind + due + priority: kind/due never
    # updated, so the audit trail can prove both (see
    # task_creation_corrupt - a valid-kind rename + due push
    # previously bypassed decision + escalation, verified live).
    audit(c, "agent", "task_created", tid,
          f"{kind} due={due:.3f} prio={float(prio):.3f}",
          tenant_id=tenant)
    return tid

def queue(limit=100, offset=0, tenant_id=None):
    tenant_id = validate_tenant_optional(tenant_id)
    """Danger-ordered work queue: priority desc, due asc. Not arrival order."""
    if type(limit) is not int or type(offset) is not int:
        raise InputError("limit/offset must be integers")
    # Offset beyond any possible row count is an empty page, but an
    # unbounded Python int overflows SQLite INTEGER (OverflowError ->
    # API 500 on ?offset=10**30, verified). Clamp to a value far
    # beyond any real queue yet inside int64: semantics unchanged.
    limit = min(max(limit, 1), 500); offset = min(max(offset, 0), 10**12)
    c = db()
    rows = c.execute("""SELECT t.*, p.name patient_name, p.tenant_id patient_tenant, r.tenant_id recording_tenant, r.patient_id recording_patient, r.band, r.afib_score, r.model_version, r.protocol_version, r.environment, r.lead_config, r.detail recording_detail, r.fs recording_fs, r.n_samples recording_n, ip.model_version prov_model, ip.lead_config prov_lead, ip.fs prov_fs, ip.n_samples prov_n, ip.quality_model_sha256 prov_qhash, ip.afib_model_sha256 prov_ahash, ip.waveform_sha256 prov_wfsha, w.sha256 wf_sha, w.fs wf_fs, r.hr recording_hr, r.created recording_created, r.symptoms recording_symptoms, r.device recording_device, r.site recording_site, r.worker recording_worker, (SELECT MIN(ts) FROM audit WHERE entity=r.id) audit_ts, (SELECT detail FROM audit WHERE entity=t.id AND action='task_created' ORDER BY rowid LIMIT 1) task_created_detail, (SELECT GROUP_CONCAT(detail,'|') FROM audit WHERE entity=t.id AND action='escalated_overdue') task_escalations
        FROM tasks t LEFT JOIN patients p ON p.id=t.patient_id
        LEFT JOIN recordings r ON r.id=t.recording_id
        LEFT JOIN inference_provenance ip ON ip.recording_id=r.id
        LEFT JOIN waveforms w ON w.recording_id=r.id
        WHERE (t.state='open' OR t.state IS NULL
               OR t.state NOT IN ('open','done','cancelled'))
        AND COALESCE(r.environment,'clinical')='clinical'
        AND (? IS NULL OR COALESCE(t.tenant_id,'default')=?)
        ORDER BY COALESCE(
                      (SELECT CAST(substr(detail, instr(detail,'prio=')+5)
                                   AS REAL) FROM audit
                       WHERE entity=t.id AND action='task_created'
                         AND instr(detail,'prio=')>0
                       ORDER BY rowid LIMIT 1)
                      + COALESCE((SELECT SUM(CAST(substr(detail,
                                   instr(detail,'tier ')+5) AS REAL))
                                  FROM audit WHERE entity=t.id
                                    AND action='escalated_overdue'),0),
                      CASE WHEN typeof(t.priority) IN ('integer','real')
                           THEN t.priority ELSE -1e18 END) DESC,
                 CASE WHEN typeof(t.due) IN ('integer','real')
                      THEN t.due ELSE 1e18 END ASC
        LIMIT ? OFFSET ?""", (tenant_id, tenant_id, limit, offset)).fetchall()
    # Corrupt priority (text) sorted ABOVE every numeric priority in
    # SQLite type order, jumping a junk row to the danger-queue head;
    # corrupt due sorted unpredictably. Unknown sorts last, is flagged,
    # and is never presented as a real priority/due value.
    out=[dict(r) for r in rows]
    for r in out:
        r["state_corrupt"] = r.get("state") not in TASK_STATES
        r["kind_corrupt"] = r.get("kind") not in TASK_KINDS
        # Tenant stamps are per-row labels: a recording relabelled to
        # another clinic left this queue (old clinic) pointing at it
        # with no signal. Disagreement is flagged, never hidden.
        _tenants = {(r.get("tenant_id") or "default"),
                    (r.pop("patient_tenant", None) or "default"),
                    (r.pop("recording_tenant", None) or "default")}
        r["tenant_corrupt"] = len(_tenants) > 1
        # Patient link is likewise per-row: a recording relabelled to
        # another patient left this queue naming the original patient
        # with no signal, while decisions/referrals followed the new
        # label. Disagreement is flagged, never hidden.
        r["patient_corrupt"] = (
            r.pop("recording_patient", None) != r.get("patient_id"))
        _esc_total = _esc_max = 0
        for _d in (r.pop("task_escalations", None) or "").split("|"):
            _m = re.search(r"\btier (\d+)\s*$", _d)
            if _m:
                _esc_total += int(_m.group(1))
                _esc_max = max(_esc_max, int(_m.group(1)))
        r["_esc"] = (_esc_total, _esc_max)
        r["priority_corrupt"] = finite_number(r.get("priority")) is None
        # Kind/due vs the task_created audit copy: a valid-kind
        # rename + due push verified clean and unflagged here
        # (verified live). Disagreement flags both, never hidden.
        _kind_bad, _due_bad, _prio_bad = task_creation_mismatch(
            r.pop("task_created_detail", None), r.get("kind"),
            r.get("due"), r.get("priority"), r["_esc"][0])
        if _prio_bad or r.get("escalated_tier") != r["_esc"][1]:
            # Forged priority buried urgent work at the queue tail
            # unflagged (verified live); ordering above uses the
            # creation+escalation expected priority, so a forged
            # value can neither bury nor jump the danger queue.
            r["priority_corrupt"] = True
        r.pop("_esc", None)
        if _kind_bad:
            r["kind_corrupt"] = True
        r["due_corrupt"] = (finite_number(r.get("due")) is None
                            or _due_bad)
        if r["priority_corrupt"]: r["priority"] = None
        if r["due_corrupt"]: r["due"] = None
        r["demographics_corrupt"] = patient_demographics_corrupt(
            c, r.get("patient_id"))
        r["identity_corrupt"] = patient_identity_corrupt(
            c, r.get("patient_id"))
        if patient_tenant_corrupt(c, r.get("patient_id")):
            r["tenant_corrupt"] = True
        r["patient_name"]=_dec(r.get("patient_name"))
        detail = r.pop("recording_detail", None)
        # Model/protocol/lead identity is three copies (recording
        # columns, detail JSON, provenance registry). Forging the
        # columns alone (lead v5->lead_i, model->forged-v9) verified
        # 'clean', this queue displayed the forged validated lead /
        # model, and a decision was accepted (verified live
        # 2026-12-31). Disagreement is flagged, never hidden.
        try:
            _d = json.loads(detail or "{}")
            if not isinstance(_d, dict): _d = {}
        except (ValueError, TypeError):
            _d = {}
        def _disagree(*vals):
            present = {v for v in vals if v is not None}
            return len(present) > 1
        _rec_fs = r.get("recording_fs")
        r["provenance_corrupt"] = (
            _disagree(r.get("model_version"), _d.get("model_version"),
                      r.pop("prov_model", None))
            or _disagree(r.get("protocol_version"),
                         _d.get("protocol_version"))
            or _disagree(r.get("lead_config"), _d.get("lead_config"),
                         r.pop("prov_lead", None))
            or _disagree(r.pop("recording_fs", None),
                         r.pop("prov_fs", None))
            or _disagree(r.pop("recording_n", None),
                         r.pop("prov_n", None))
            or model_hash_corrupt(r.get("model_version"),
                                  r.pop("prov_qhash", None),
                                  r.pop("prov_ahash", None))
            or _disagree(r.pop("wf_sha", None),
                         _d.get("waveform_sha256"),
                         r.pop("prov_wfsha", None))
            or _disagree(_rec_fs, r.pop("wf_fs", None))
            or hr_corrupt(r.pop("recording_hr", None),
                          _d.get("heart_rate_bpm"))
            or created_corrupt(r.pop("recording_created", None),
                               r.pop("audit_ts", None))
            or symptoms_corrupt(r.pop("recording_symptoms", None), _d)
            or acquisition_corrupt(r.pop("recording_device", None),
                                   r.pop("recording_site", None),
                                   r.pop("recording_worker", None), _d))
        flags = []
        try:
            flags = (json.loads(detail or "{}").get("reasoning") or {}).get("rhythm_flags") or []
        except (ValueError, AttributeError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        flags = [f for f in flags if isinstance(f, dict)]  # corrupt
        # detail structure must not crash the clinician queue
        r["rhythm_flags"] = flags
        r["ectopy_pattern_observed"] = any(
            f.get("flag") == "ectopy_pattern_observed" for f in flags)
        r["lead_config"] = r.get("lead_config") or "unknown"
    return out

CLINICIAN_LABELS = ("afib_confirmed", "not_afib", "inconclusive")

def attributable_outcome(c, recording_id):
    """Current outcome label only if it is a valid clinician label AND
    the append-only outcome_history's latest entry agrees. A forged or
    corrupt outcomes row (garbage label, or afib_confirmed with no /
    disagreeing history) previously verified 'clean', diluted PPV as a
    decided non-confirmed case, closed clinician-review tasks, and
    passed the referral gate - a diagnosis with no clinician behind it.
    Returns the label or None."""
    out = c.execute("SELECT clinician_label FROM outcomes WHERE recording_id=?",
                    (recording_id,)).fetchone()
    if not out or out["clinician_label"] not in CLINICIAN_LABELS:
        return None
    hist = c.execute("SELECT clinician_label FROM outcome_history "
                     "WHERE recording_id=? ORDER BY id DESC LIMIT 1",
                     (recording_id,)).fetchone()
    if not hist or hist["clinician_label"] != out["clinician_label"]:
        return None
    return out["clinician_label"]

def recording_environment(rec):
    """Environment only if the column is a known environment AND the
    detail copy agrees. Relabelling a research recording 'clinical'
    in the column alone previously verified 'clean' and entered the
    clinician decision/referral pathway (verified live 2026-12-31):
    environment separation rested on one editable label. Column NULL
    keeps the legacy clinical default only when detail does not say
    otherwise; unparseable detail fails closed. Raises InputError."""
    env = rec["environment"] or "clinical"
    if env not in ENVIRONMENTS:
        raise InputError(
            f"recording environment {env!r} is corrupt/unknown; "
            "integrity review required before any clinical pathway")
    try:
        detail = json.loads(rec["detail"] or "{}")
    except Exception:
        raise InputError("recording detail is corrupt; integrity "
                         "review required before any clinical pathway")
    if not isinstance(detail, dict):
        raise InputError("recording detail is corrupt; integrity "
                         "review required before any clinical pathway")
    detail_env = detail.get("environment")
    if detail_env is not None and detail_env != env:
        raise InputError(
            f"recording environment copies disagree (column {env!r}, "
            f"detail {detail_env!r}); integrity review required "
            "before any clinical pathway")
    return env

def recording_tenant(c, rec):
    """Tenant only if recording and patient tenant stamps agree.
    Relabelling a recording's tenant alone (patient/tasks still in
    the owning clinic) previously verified 'clean' in both tenants,
    left the danger queue in the old clinic pointing at a recording
    now filed under another, and still entered the decision pathway
    (verified live 2026-12-31): tenant isolation rested on each
    row's editable label, never on their agreement. NULL is the
    legacy 'default' on either side. Raises InputError."""
    rec_tenant = rec["tenant_id"] or "default"
    patient = c.execute("SELECT tenant_id FROM patients WHERE id=?",
                        (rec["patient_id"],)).fetchone()
    if patient is None:
        raise InputError("recording patient missing; integrity "
                         "review required before any clinical pathway")
    patient_tenant = patient["tenant_id"] or "default"
    if rec_tenant != patient_tenant:
        raise InputError(
            f"recording/patient tenant stamps disagree (recording "
            f"{rec_tenant!r}, patient {patient_tenant!r}); integrity "
            "review required before any clinical pathway")
    return validate_tenant_id(rec_tenant)

def recording_patient(c, rec):
    """Patient only if every linked copy agrees on who this recording
    belongs to. Relabelling recordings.patient_id to another patient
    alone (tasks still naming the original) previously verified
    'clean', left the queue showing the original patient, and a
    clinician decision + referral were then created for the wrong
    patient (verified live 2026-12-31). Tasks, referrals and the
    idempotency row are independent copies of the patient link;
    disagreement is a wrong-patient hazard, never a pathway.
    Raises InputError."""
    pid = rec["patient_id"]
    if not pid or c.execute("SELECT 1 FROM patients WHERE id=?",
                            (pid,)).fetchone() is None:
        raise InputError("recording patient missing; integrity "
                         "review required before any clinical pathway")
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for tbl in ("tasks", "referrals", "idempotency"):
        if tbl not in tables:
            continue
        bad = c.execute(
            f"SELECT COUNT(*) n FROM {tbl} WHERE recording_id=? "
            "AND (patient_id IS NULL OR patient_id<>?)",
            (rec["id"], pid)).fetchone()["n"]
        if bad:
            raise InputError(
                f"recording/{tbl} patient links disagree; integrity "
                "review required before any clinical pathway")
    return pid

def model_hash_corrupt(model_version, quality_hash, afib_hash):
    """Provenance model hashes must be well-formed and, where the
    model version encodes the AFib digest prefix (cardia-v2-onnx-
    <12 hex>), must actually carry that prefix. Forging the registry
    hashes alone previously verified 'clean' and remained decidable:
    the registry that proves which model ran could name a model that
    never existed. Absent legacy hashes are not a disagreement.
    Historical hashes differing from today's models are legitimate
    and are NOT flagged here."""
    for h in (quality_hash, afib_hash):
        if h is not None and not (isinstance(h, str)
                                  and re.fullmatch(r"[0-9a-fA-F]{64}", h)):
            return True
    m = re.search(r"-([0-9a-f]{12})$", model_version or "")
    if m and afib_hash is not None:
        return not afib_hash.lower().startswith(m.group(1))
    return False

def created_corrupt(created, audit_ts):
    """Recording created vs its earliest audit timestamp.

    Backdating recordings.created by a year verified 'clean' and
    decidable (verified live 2026-12-31), and created drives
    retention eligibility and unresolved age: a forged date makes
    a fresh recording retention-eligible / ancient. Ingest audit
    is written in the same transaction seconds later; >600s
    disagreement is corruption. Absent audit (legacy) is not."""
    a, b = finite_number(created), finite_number(audit_ts)
    return a is not None and b is not None and abs(a - b) > 600

def hr_corrupt(hr, detail_hr):
    """Recordings.hr vs detail heart_rate_bpm copies.

    Forging recordings.hr alone verified 'clean' (2026-12-31): the
    column a clinician/HL7 export reads could hide a red-flag rate
    the detail copy still showed. An absent copy (held/unreadable
    envelope, legacy) is not a disagreement, as with the other
    provenance copies; a present non-finite value, or copies
    disagreeing beyond rounding, is corrupt."""
    if hr is None or detail_hr is None:
        return False
    a, b = finite_number(hr), finite_number(detail_hr)
    if a is None or b is None:
        return True
    return abs(a - b) > 0.1

SYMPTOM_KEYS = ("chest_pain", "syncope", "severe_breathlessness",
                "breathlessness", "palpitations", "dizziness", "fatigue")

def symptoms_corrupt(column_value, detail):
    """Recordings.symptoms column vs detail symptoms copy.

    Urgent symptoms (syncope/chest pain) were stored only in the
    symptoms column: forging it to {} verified 'clean', queue
    unflagged, decidable - the recorded reason for same-day
    escalation erased by one edit (verified live 2026-12-31).
    Clinical ingest now writes both copies; they must agree and
    be well-formed (known keys, boolean/null). An absent copy
    (legacy/core-only ingest) is not a disagreement."""
    def _parse(v):
        if v is None:
            return None, False
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                return None, True
        if not isinstance(v, dict):
            return None, True
        if any(k not in SYMPTOM_KEYS or not (x is None or type(x) is bool)
               for k, x in v.items()):
            return None, True
        return v, False
    col, bad = _parse(column_value)
    if bad:
        return True
    det, bad = _parse(detail.get("symptoms") if isinstance(detail, dict)
                      else None)
    if bad:
        return True
    return col is not None and det is not None and col != det

def acquisition_corrupt(device, site, worker, detail):
    """Device/site/worker columns vs detail acquisition copy.

    Acquisition attribution was stored only in the columns:
    forging device/site/worker A->B verified 'clean', facility
    metrics silently moved the recording to the forged site
    (hiding a failing device/site/worker unreadable rate), the
    queue was unflagged, and a clinician decision was accepted
    (verified live 2026-12-31). Clinical ingest now writes both
    copies; they must agree and be well-formed. An absent detail
    copy (legacy/core-only ingest) is not a disagreement."""
    acq = detail.get("acquisition") if isinstance(detail, dict) else None
    if acq is None:
        return False
    if not isinstance(acq, dict) or set(acq) != {"device", "site", "worker"}:
        return True
    for v in acq.values():
        if v is not None and (not isinstance(v, str) or not v.strip()
                              or len(v) > 128
                              or any(ord(ch) < 32 for ch in v)):
            return True
    return (device, site, worker) != (acq["device"], acq["site"],
                                      acq["worker"])

def recording_provenance(c, rec):
    """Model/protocol/lead identity only if every copy agrees.
    Forging recordings.model_version/protocol_version/lead_config
    alone (detail + provenance registry still naming the real
    model and lead v5) verified 'clean', the danger queue
    displayed the forged lead_i/forged-v9, and a clinician
    decision was accepted (verified live 2026-12-31): which model
    and lead produced a screening result rested on one editable
    label. Column, detail JSON and provenance registry must
    agree (a copy absent on legacy rows is not a disagreement;
    fs/n_samples must match the registry when present).
    Raises InputError."""
    try:
        detail = json.loads(rec["detail"] or "{}")
    except Exception:
        raise InputError("recording detail is corrupt; integrity "
                         "review required before any clinical pathway")
    if not isinstance(detail, dict):
        raise InputError("recording detail is corrupt; integrity "
                         "review required before any clinical pathway")
    prov = None
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "inference_provenance" in tables:
        prov = c.execute(
            "SELECT model_version,lead_config,fs,n_samples,"
            "quality_model_sha256,afib_model_sha256,waveform_sha256 "
            "FROM inference_provenance WHERE recording_id=?",
            (rec["id"],)).fetchone()
    def _agree(name, *vals):
        present = {v for v in vals if v is not None}
        if len(present) > 1:
            raise InputError(
                f"recording {name} copies disagree {sorted(map(str, present))}; "
                "integrity review required before any clinical pathway")
    _agree("model_version", rec["model_version"],
           detail.get("model_version"),
           prov["model_version"] if prov else None)
    _agree("protocol_version", rec["protocol_version"],
           detail.get("protocol_version"))
    _agree("lead_config", rec["lead_config"], detail.get("lead_config"),
           prov["lead_config"] if prov else None)
    # Waveform identity is three copies too: swapping the stored
    # trace for a normal recording and fixing waveforms.sha256
    # alone verified 'clean' and a clinician decision was accepted
    # on a trace that never produced the high result (verified
    # live 2026-12-31). Detail + provenance copies must agree.
    _wf = _wf_fs = None
    if "waveforms" in tables:
        _row = c.execute("SELECT sha256,fs FROM waveforms "
                         "WHERE recording_id=?", (rec["id"],)).fetchone()
        _wf = _row["sha256"] if _row else None
        _wf_fs = _row["fs"] if _row else None
    _agree("waveform_sha256", _wf, detail.get("waveform_sha256"),
           prov["waveform_sha256"] if prov else None)
    # waveforms.fs renders the clinician trace: forging it alone
    # (300->150) verified 'clean' and decidable, trace reviewed at
    # half speed (verified live 2026-12-31).
    _agree("fs", rec["fs"], _wf_fs)
    if patient_demographics_corrupt(c, rec["patient_id"]):
        raise InputError(
            "patient demographics copies disagree; integrity review "
            "required before any clinical pathway")
    if patient_identity_corrupt(c, rec["patient_id"]):
        raise InputError(
            "patient identity copies disagree; integrity review "
            "required before any clinical pathway")
    if patient_tenant_corrupt(c, rec["patient_id"]):
        raise InputError(
            "patient tenant copies disagree; integrity review "
            "required before any clinical pathway")
    if symptoms_corrupt(rec["symptoms"] if "symptoms" in rec.keys()
                        else None, detail):
        raise InputError(
            "recording symptoms copies disagree or are corrupt; "
            "integrity review required before any clinical pathway")
    if acquisition_corrupt(
            rec["device"] if "device" in rec.keys() else None,
            rec["site"] if "site" in rec.keys() else None,
            rec["worker"] if "worker" in rec.keys() else None, detail):
        raise InputError(
            "recording acquisition copies disagree or are corrupt; "
            "integrity review required before any clinical pathway")
    if hr_corrupt(rec["hr"], detail.get("heart_rate_bpm")):
        raise InputError(
            "recording heart-rate copies disagree; integrity "
            "review required before any clinical pathway")
    if "audit" in tables:
        _ats = c.execute("SELECT MIN(ts) t FROM audit WHERE entity=?",
                         (rec["id"],)).fetchone()["t"]
        if created_corrupt(rec["created"], _ats):
            raise InputError(
                "recording created timestamp disagrees with its "
                "audit trail; integrity review required before any "
                "clinical pathway")
    if prov is not None:
        _agree("fs", rec["fs"], prov["fs"])
        _agree("n_samples", rec["n_samples"], prov["n_samples"])
        if model_hash_corrupt(rec["model_version"]
                              or detail.get("model_version"),
                              prov["quality_model_sha256"],
                              prov["afib_model_sha256"]):
            raise InputError(
                "provenance model hashes are malformed or disagree "
                "with the model version digest; integrity review "
                "required before any clinical pathway")
    return rec["model_version"] or detail.get("model_version")

def clinician_decision(recording_id, label, note="", actor="clinician"):
    """Human owns diagnosis. Append-only outcomes; guarded transitions."""
    require_clinician_actor(actor); clean_text(note, "note", 2000)
    if label not in ("afib_confirmed", "not_afib", "inconclusive"):
        raise InputError("label must be afib_confirmed, not_afib or inconclusive")
    c = db(); now = time.time()
    # Serialize check-then-act: concurrent decisions must not both pass
    # the state guard and duplicate history/referral tasks (2026-12-31).
    c.execute("BEGIN IMMEDIATE")
    rec = c.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not rec:
        c.rollback(); raise ValueError("unknown recording")
    try:
        _env = recording_environment(rec)
        recording_tenant(c, rec)
        recording_patient(c, rec)
        recording_provenance(c, rec)
    except InputError:
        c.rollback(); raise
    if _env != "clinical":
        c.rollback(); raise InputError("research/development recordings cannot enter clinical decision pathway")
    if rec["band"] == "held" or rec["state"] == "on_hold_governance":
        c.rollback(); raise InputError("governance-held recording was not screened; release the hold before any decision")
    if rec["state"] not in ("awaiting_clinician", "awaiting_rerecord", "referral_pending"):
        c.rollback(); raise InputError(f"decision not allowed from state {rec['state']}")
    if rec["band"] in ("unreadable", "held") and label != "inconclusive" and len((note or "").strip()) < 10:
        c.rollback(); raise InputError("definitive decision on unreadable recording requires "
                         "documented visual-read note (>=10 chars); otherwise inconclusive")
    prev = c.execute("SELECT * FROM outcomes WHERE recording_id=?", (recording_id,)).fetchone()
    if prev and prev["clinician_label"] in ("afib_confirmed", "not_afib") \
            and prev["clinician_label"] != label \
            and len((note or "").strip()) < 10:
        # Chaos race (verified live): two clinicians deciding
        # concurrently - afib_confirmed created the referral
        # pathway, then a bare not_afib silently overturned the
        # definitive diagnosis and cancelled it, no reason recorded.
        # Overturning a definitive decision is a correction: it
        # requires a documented reason, like reopen_decision.
        c.rollback()
        raise InputError(
            "overturning a definitive clinician decision requires a "
            "documented reason in note (>=10 chars)")
    if prev and prev["clinician_label"] == label \
            and attributable_outcome(c, recording_id) == label:
        c.rollback()  # do not leak the BEGIN IMMEDIATE write lock
        return {"recording_id": recording_id, "label": label,
                "next_task": None, "idempotent_replay": True}
    c.execute("INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?)", (recording_id, label, note, now))
    c.execute("INSERT INTO outcome_history(recording_id,clinician_label,note,actor,created) VALUES(?,?,?,?,?)",
              (recording_id, label, note, actor, now))
    c.execute("UPDATE tasks SET state='done', done=? WHERE recording_id=? AND kind='clinician_confirm' AND state='open'",
              (now, recording_id))
    audit(c, actor, "decision", recording_id, label)
    nxt = None
    if label == "afib_confirmed":
        c.execute("UPDATE recordings SET state='referral_pending', updated=? WHERE id=?", (now, recording_id))
        open_kinds = {r["kind"] for r in c.execute(
            "SELECT kind FROM tasks WHERE recording_id=? AND state='open'",
            (recording_id,))}
        if "referral_12lead_echo_labs" not in open_kinds:
            nxt = _task(c, recording_id, rec["patient_id"], "referral_12lead_echo_labs", 5.0, now + DEFAULT_PROTOCOL["referral_days"]*86400,
                        "Clinician-confirmed AFib: arrange referral per protocol; considerations 12-lead ECG, echo, labs, stroke-risk assessment; anticoagulation decision by clinician")
        if "treatment_check" not in open_kinds:
            _task(c, recording_id, rec["patient_id"], "treatment_check", 4.0, now + DEFAULT_PROTOCOL["treatment_check_days"]*86400,
                  "Verify anticoagulation started / adherence; escalate if not")
    else:
        # Any non-confirmed label withdraws the confirmed-AFib pathway:
        # flip afib_confirmed -> inconclusive previously left referral +
        # treatment tasks open and the referral row sendable (verified
        # live), so a withdrawn diagnosis still drove referral care.
        c.execute("""UPDATE tasks SET state='cancelled', done=? WHERE recording_id=?
                     AND state='open' AND kind IN ('referral_12lead_echo_labs','treatment_check')""",
                  (now, recording_id))
        cancel_referrals(c, recording_id, now, actor,
                         "decision_flip_" + label)
        if label == "inconclusive":
            c.execute("UPDATE recordings SET state='awaiting_rerecord', updated=? WHERE id=?", (now, recording_id))
            nxt = _task(c, recording_id, rec["patient_id"], "rerecord", 2.0, now + DEFAULT_PROTOCOL["inconclusive_rerecord_days"]*86400, "Repeat recording (inconclusive)")
        else:
            c.execute("UPDATE recordings SET state='closed_not_afib', updated=? WHERE id=?", (now, recording_id))
    c.commit()
    return {"recording_id": recording_id, "label": label, "next_task": nxt}

def reopen_decision(recording_id, reason, actor="clinician"):
    """Governed correction path for a mistaken terminal decision.
    Requires explicit reason + clinician actor; previous decision stays
    in append-only outcome_history and audit, current outcome cleared so
    a fresh decision is required, downstream referral work cancelled,
    recording returns to awaiting_clinician with a confirm task."""
    require_clinician_actor(actor); clean_text(reason, "reason", 2000)
    if not isinstance(reason, str) or len(reason.strip()) < 10:
        raise InputError("reopen requires a documented reason (min 10 chars)")
    reason = reason.strip()
    c = db(); now = time.time()
    # Serialize check-then-act: concurrent decisions must not both pass
    # the state guard and duplicate history/referral tasks (2026-12-31).
    c.execute("BEGIN IMMEDIATE")
    rec = c.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not rec:
        c.rollback(); raise ValueError("unknown recording")
    try:
        _env = recording_environment(rec)
        recording_tenant(c, rec)
        recording_patient(c, rec)
        recording_provenance(c, rec)
    except InputError:
        c.rollback(); raise
    if _env != "clinical":
        c.rollback(); raise InputError("research/development recordings cannot enter clinical decision pathway")
    if rec["state"] not in ("closed_not_afib", "in_care", "closed_routine"):
        c.rollback(); raise InputError(f"reopen not allowed from state {rec['state']}")
    prev = c.execute("SELECT clinician_label FROM outcomes WHERE recording_id=?",
                     (recording_id,)).fetchone()
    if not prev:
        c.rollback(); raise InputError("reopen requires a previous clinician decision; "
                         "routine-closed recordings have none to correct")
    prev_label = prev["clinician_label"]
    c.execute("DELETE FROM outcomes WHERE recording_id=?", (recording_id,))
    c.execute("""UPDATE tasks SET state='cancelled', done=? WHERE recording_id=?
                 AND state='open' AND kind IN ('referral_12lead_echo_labs','treatment_check')""",
              (now, recording_id))
    cancel_referrals(c, recording_id, now, actor, "decision_reopened")
    c.execute("UPDATE recordings SET state='awaiting_clinician', updated=? WHERE id=?",
              (now, recording_id))
    audit(c, actor, "decision_reopened", recording_id,
          f"from_state={rec['state']} prev_label={prev_label} reason={reason[:200]}")
    tid = _task(c, recording_id, rec["patient_id"], "clinician_confirm", 5.0,
                now + 86400, "Reopened for clinician re-review: " + reason[:200])
    c.commit()
    return {"recording_id": recording_id, "state": "awaiting_clinician",
            "previous_label": prev_label, "next_task": tid}


def complete_task(task_id, note="", actor="agent"):
    require_actor(actor); clean_text(note, "note", 2000)
    # BEGIN IMMEDIATE: concurrent completers must not both audit/flip
    c = db(); now = time.time()
    c.execute("BEGIN IMMEDIATE")
    t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not t: c.rollback(); raise ValueError("unknown task")
    if t["state"] == "done":
        c.rollback(); return {"task_id": task_id, "state": "done", "idempotent_replay": True}
    if t["state"] != "open":
        c.rollback(); raise InputError(f"task is {t['state']}; cannot complete")
    if t["state"] != "open":
        c.rollback(); raise InputError(f"task is {t['state']}, cannot complete")
    if t["kind"] not in TASK_KINDS:
        c.rollback(); raise InputError(
            "task kind is corrupt/unknown; cannot complete work whose "
            "type cannot be verified - integrity review required")
    _esc_total, _esc_max = task_escalation(c, task_id)
    if task_creation_corrupt(task_creation_detail(c, task_id),
                             t["kind"], t["due"], t["priority"],
                             _esc_total, t["escalated_tier"], _esc_max):
        # Valid-kind rename (clinician_confirm -> rerecord) + due
        # push completed with no decision, and forged priority
        # buried urgent work (both verified live): the row
        # disagrees with its creation/escalation audit copies.
        c.rollback(); raise InputError(
            "task kind/due/priority disagrees with its creation "
            "record; cannot complete - integrity review required")
    _rec = c.execute("SELECT * FROM recordings WHERE id=?",
                     (t["recording_id"],)).fetchone()
    if _rec is not None:
        try:
            recording_patient(c, _rec)
            recording_provenance(c, _rec)
        except InputError:
            c.rollback(); raise
    if t["kind"] == "governance_hold":
        rec = _rec
        if rec and rec["state"] == "on_hold_governance":
            c.rollback(); raise InputError("governance hold task cannot close while recording is held; release the hold instead")
    if t["kind"] in ("urgent_symptom_review", "clinician_confirm"):
        if attributable_outcome(c, t["recording_id"]) is None:
            c.rollback(); raise InputError("clinical review task cannot close without a recorded clinician decision")
    # Closure evidence (hostile test 2026-12-31): an urgent review
    # closed with no note after an INCONCLUSIVE AFib decision -
    # syncope unresolved, task done; referral/treatment tasks closed
    # by 'agent' with no referral ever created, recording moved to
    # in_care. These kinds now require a documented disposition note
    # (referral also satisfied by a sent-or-later referral record).
    if t["kind"] in ("urgent_symptom_review", "treatment_check") \
            and len((note or "").strip()) < 10:
        c.rollback(); raise InputError(
            f"{t['kind']} cannot close without a documented "
            "disposition note (>=10 chars)")
    if t["kind"] == "referral_12lead_echo_labs" \
            and len((note or "").strip()) < 10:
        _sent = False
        if c.execute("SELECT name FROM sqlite_master WHERE type='table' "
                     "AND name='referrals'").fetchone():
            _sent = c.execute(
                "SELECT 1 FROM referrals WHERE recording_id=? AND state IN "
                "('sent','acknowledged','booked','completed')",
                (t["recording_id"],)).fetchone() is not None
        if not _sent:
            c.rollback(); raise InputError(
                "referral task cannot close without a sent referral "
                "record or a documented disposition note (>=10 chars); "
                "in_care must not be reachable with no referral")
    c.execute("UPDATE tasks SET state='done', done=? WHERE id=? AND state='open'", (now, task_id))
    audit(c, actor, "task_completed", task_id, note)
    if t["kind"] == "referral_12lead_echo_labs":
        c.execute("UPDATE recordings SET state='in_care', updated=? WHERE id=?", (now, t["recording_id"]))
    c.commit(); return {"task_id": task_id, "state": "done"}

def sweep(now=None, tenant_id=None):
    tenant_id = validate_tenant_optional(tenant_id)
    """Autonomous escalation: overdue open tasks get priority bump + audit.
    tenant_id=None is the system scheduler (all tenants); the API passes
    the caller's tenant so one clinic's admin cannot escalate or even
    see another clinic's overdue tasks."""
    now = validate_now(now)  # inf escalated EVERY task to tier 3,
    # NaN silently escalated none; both corrupt the danger queue
    now = time.time() if now is None else now
    c = db(); escalated = []; corrupt = []; corrupt_state = []
    c.execute("BEGIN IMMEDIATE")  # concurrent sweeps: one escalates
    try:
        q = ("SELECT * FROM tasks WHERE (state='open' OR state IS NULL "
             "OR state NOT IN ('open','done','cancelled'))")
        args = []
        if tenant_id is not None:
            q += " AND COALESCE(tenant_id,'default')=?"; args.append(tenant_id)
        for t in c.execute(q, args).fetchall():
            if t["state"] not in TASK_STATES:
                # Unknown state is not done and not safely escalatable:
                # it previously never appeared in queue or sweep at
                # all. Surface it for integrity review, claim nothing.
                corrupt_state.append({"task_id": t["id"],
                                      "kind": t["kind"],
                                      "state_corrupt": True})
                continue
            _detail = task_creation_detail(c, t["id"])
            _esc_total, _esc_max = task_escalation(c, t["id"])
            _kind_bad, _due_bad, _prio_bad = task_creation_mismatch(
                _detail, t["kind"], t["due"], t["priority"], _esc_total)
            _tier_bad = t["escalated_tier"] != _esc_max
            if _kind_bad or _due_bad:
                # Forged kind/due (due pushed a year out) never
                # escalated and verified clean (verified live).
                # Surface it; claim no overdue age from a forged due.
                corrupt.append({"task_id": t["id"], "kind": t["kind"],
                                "due_corrupt": True,
                                "creation_copy_disagrees": True})
                continue
            due = finite_number(t["due"])
            if due is None:
                # Text/NULL due never matched due<now in SQLite, so the
                # task silently never escalated; surface it, claim no
                # overdue age from a corrupt value.
                corrupt.append({"task_id": t["id"], "kind": t["kind"],
                                "due_corrupt": True})
                continue
            if due >= now:
                continue
            overdue_days = (now - due) / 86400
            tier = 3 if overdue_days > 7 else 2 if overdue_days > 2 else 1
            # Corrupt escalated_tier ('x') crashed sweep with TypeError
            # and leaked the BEGIN IMMEDIATE write lock (database locked
            # for every later writer). Unknown tier = never escalated;
            # out-of-range clamps to the 0..3 tier scale.
            # Audit trail is the tier truth: a forged tier=3 column
            # must not block escalation, corrupt 'x' must not crash.
            prev = min(max(_esc_max, 0), 3)
            # Escalate once per tier: repeated sweeps must not spam
            # audit or inflate priority. Original due preserved.
            if tier <= prev:
                continue
            prio = finite_number(t["priority"])
            if _prio_bad or prio is None:
                # Restore the creation+escalation expected base
                # (audited below), never build on a forged value.
                _m = re.search(r"\bprio=([0-9.]+)", _detail or "")
                prio = (float(_m.group(1)) + _esc_total) if _m else 0.0
            c.execute("UPDATE tasks SET escalated_tier=?, priority=? WHERE id=?",
                      (tier, prio + tier, t["id"]))
            audit(c, "agent", "escalated_overdue", t["id"],
                  f"{t['kind']} overdue {overdue_days:.1f}d tier {tier}")
            escalated.append({"task_id": t["id"], "kind": t["kind"],
                              "overdue_days": round(overdue_days, 1),
                              "tier": tier,
                              "priority_corrupt": bool(_prio_bad or _tier_bad
                                             or finite_number(t["priority"]) is None)})
        c.commit()
    except Exception:
        c.rollback()  # never leak the write lock on a corrupt row
        raise
    return {"escalated": escalated, "corrupt_due_tasks": corrupt,
            "corrupt_state_tasks": corrupt_state}

def stats(tenant_id=None):
    tenant_id = validate_tenant_optional(tenant_id)
    """Measured program performance from clinician outcomes — the trust ledger."""
    c = db()
    # clinical environment only; research/dev never inflate programme stats
    where = "COALESCE(environment,'clinical')='clinical'"
    args = ()
    if tenant_id is not None:
        where += " AND tenant_id=?"; args = (tenant_id,)
    out = {"tenant": tenant_id, "environment": "clinical"}
    out["recordings"] = c.execute(f"SELECT COUNT(*) n FROM recordings WHERE {where}", args).fetchone()["n"]
    out["by_band"] = {r["band"]: r["n"] for r in c.execute(
        f"SELECT band, COUNT(*) n FROM recordings WHERE {where} GROUP BY band", args)}
    out["by_state"] = {r["state"]: r["n"] for r in c.execute(
        f"SELECT state, COUNT(*) n FROM recordings WHERE {where} GROUP BY state", args)}
    rows = c.execute(f"""SELECT r.band, o.clinician_label FROM recordings r
        JOIN outcomes o ON o.recording_id=r.id
        WHERE COALESCE(r.environment,'clinical')='clinical'
        {"AND r.tenant_id=?" if tenant_id is not None else ""}""", args).fetchall()
    def wilson(k, n):
        if not n: return None
        p, z = k / n, 1.96
        d = 1 + z*z/n
        c = (p + z*z/(2*n)) / d
        h = z * np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
        return [round(float(c-h), 3), round(float(c+h), 3)]
    corrupt_outcomes = sum(r["clinician_label"] not in CLINICIAN_LABELS
                           for r in rows)
    rows = [r for r in rows if r["clinician_label"] in CLINICIAN_LABELS]
    out["corrupt_outcomes_excluded"] = corrupt_outcomes
    out["outcomes_by_band"] = {}
    for band in ("high", "borderline", "low", "unreadable"):
        sel = [r for r in rows if r["band"] == band]
        if sel:
            k = sum(r["clinician_label"] == "afib_confirmed" for r in sel)
            out["outcomes_by_band"][band] = {
                "n_decided": len(sel), "afib_confirmed": k,
                "confirmed_rate": round(k/len(sel), 3),
                "wilson_95ci": wilson(k, len(sel)),
                "note": "decided cases only; verification bias possible"}
    conf = [r for r in rows if r["band"] == "high"]
    if conf:
        out["high_band_ppv"] = float(np.mean([r["clinician_label"] == "afib_confirmed" for r in conf]))
        out["high_band_confirmed_n"] = len(conf)
    out["open_tasks"] = c.execute(
        "SELECT COUNT(*) n FROM tasks t JOIN recordings r ON r.id=t.recording_id "
        "WHERE t.state='open' AND COALESCE(r.environment,'clinical')='clinical'"
        + (" AND t.tenant_id=?" if tenant_id is not None else ""), args).fetchone()["n"]
    out["model_cv"] = {"quality_auc": META["quality_auc_cv"], "afib_auc": META["afib_auc_cv"]}
    return out

def _alert_rows(tenant_id=None, patient_id=None):
    c = db()
    where = "COALESCE(r.environment,'clinical')='clinical'"
    args = []
    if tenant_id is not None:
        where += " AND COALESCE(r.tenant_id,'default')=?"; args.append(tenant_id)
    if patient_id is not None:
        where += " AND r.patient_id=?"; args.append(patient_id)
    return [dict(r) for r in c.execute(
        f"""SELECT r.id, r.patient_id, r.band, r.lead_config, r.detail, r.created,
            (SELECT COUNT(*) FROM tasks t WHERE t.recording_id=r.id AND t.state='open') open_tasks
            FROM recordings r WHERE {where} ORDER BY r.created""", args)]

def _summarise_alerts(rows):
    """Windows = recordings. Alert = high band (borderline counted apart).
    Concentration answers the MIT-BIH finding: per-window alerts flood a
    clinic when a few ectopy-heavy patients generate most of them."""
    bands = {b: sum(r["band"] == b for r in rows)
             for b in ("low", "borderline", "high", "unreadable", "held")}
    readable = bands["low"] + bands["borderline"] + bands["high"]
    ectopy = 0
    for r in rows:
        try:
            flags = (json.loads(r["detail"] or "{}").get("reasoning") or {}).get("rhythm_flags") or []
        except (ValueError, AttributeError):
            flags = []
        if not isinstance(flags, list):
            flags = []
        flags = [f for f in flags if isinstance(f, dict)]  # corrupt
        # detail structure must not crash the clinician queue
        ectopy += any(f.get("flag") == "ectopy_pattern_observed" for f in flags)
    return {
        "windows": len(rows), "readable_windows": readable,
        "coverage": round(readable / len(rows), 3) if rows else None,
        "by_band": bands, "alerts_high": bands["high"],
        "alert_rate_readable": round(bands["high"] / readable, 3) if readable else None,
        "ectopy_flagged_windows": ectopy,
        "open_tasks": sum(r["open_tasks"] for r in rows),
        "leads": {lead: sum((r["lead_config"] or "unknown") == lead for r in rows)
                  for lead in sorted({(r["lead_config"] or "unknown") for r in rows})},
        # Corrupt created (text/NULL mixed with floats) crashed min/max;
        # window bounds come from readable timestamps only.
        "first_window": min((t for r in rows
                             if (t := finite_number(r["created"])) is not None),
                            default=None),
        "last_window": max((t for r in rows
                            if (t := finite_number(r["created"])) is not None),
                           default=None),
    }

def patient_alert_summary(patient_id, tenant_id=None):
    patient_id = validate_entity_id(patient_id)
    tenant_id = validate_tenant_optional(tenant_id)
    """Per-patient aggregation: how many windows, how many alerts, and
    whether this patient is an alert concentrator. Clinical env only."""
    rows = _alert_rows(tenant_id=tenant_id, patient_id=patient_id)
    return {"patient_id": patient_id, "environment": "clinical",
            **_summarise_alerts(rows),
            "note": "windows are recordings, not independent patients; "
                    "alert concentration per patient is the operational unit"}

def alert_aggregation(tenant_id=None, per_patient_limit=100):
    tenant_id = validate_tenant_optional(tenant_id)
    """Programme view: per-patient windows/alerts + concentration shares.
    MIT-BIH: 23/41 non-AF records had >=1 high window, 11/41 >=5 — this
    view makes that flood visible before it reaches the queue."""
    if type(per_patient_limit) is not int:
        raise InputError("per_patient_limit must be an integer")
    rows = _alert_rows(tenant_id=tenant_id)
    by_patient = {}
    for r in rows:
        by_patient.setdefault(r["patient_id"], []).append(r)
    patients = [{"patient_id": pid, **_summarise_alerts(rs)}
                for pid, rs in by_patient.items()]
    patients.sort(key=lambda p: (-p["alerts_high"], -p["windows"]))
    total_alerts = sum(p["alerts_high"] for p in patients)
    def share(n):
        return round(sum(p["alerts_high"] for p in patients[:n]) / total_alerts, 3) \
            if total_alerts else None
    return {
        "tenant": tenant_id, "environment": "clinical",
        "patients": len(patients), "windows": len(rows),
        "alerts_high": total_alerts,
        "patients_with_alert": sum(p["alerts_high"] >= 1 for p in patients),
        "patients_with_5plus_alerts": sum(p["alerts_high"] >= 5 for p in patients),
        "max_alerts_one_patient": max((p["alerts_high"] for p in patients), default=0),
        "top_patient_alert_share": share(1), "top5_patient_alert_share": share(5),
        "per_patient": patients[:max(1, min(int(per_patient_limit), 1000))],
        "per_patient_total": len(patients),
        "per_patient_truncated": len(patients) > max(1, min(int(per_patient_limit), 1000)),
        "note": "concentration shares are of high-band alerts; a high share "
                "means review capacity should target those patients first, "
                "not that alerts are false",
    }
