"""Backup/restore drill: sqlite online backup + integrity check on copy.
Restore is verified on a copy, never over the live DB."""
import hashlib, os, sqlite3
from . import core

def backup(dest):
    if not isinstance(dest, str) or not dest or os.path.isdir(dest):
        raise core.InputError("backup destination must be a file path")
    # realpath: a symlink to the live DB must not bypass the guard;
    # samefile: nor a hardlink alias; sidecars (-wal/-shm/-journal)
    # are part of the live database and must never be overwritten
    live = os.path.realpath(core.DB)
    if os.path.realpath(dest) in (live, live + "-wal", live + "-shm",
                                  live + "-journal"):
        raise core.InputError("backup destination must not be the live database")
    if os.path.exists(dest) and os.path.exists(core.DB) \
            and os.path.samefile(dest, core.DB):
        raise core.InputError("backup destination must not be the live database")
    parent = os.path.dirname(os.path.abspath(dest))
    if not os.path.isdir(parent):
        raise core.InputError("backup destination directory does not exist")
    src = core.db()
    try:
        dst = sqlite3.connect(dest)
    except sqlite3.Error as e:
        raise core.InputError(f"backup destination not writable: {e}")
    try:
        with dst:
            src.backup(dst)
    except sqlite3.Error as e:
        raise core.InputError(f"backup failed: {e}")
    finally:
        dst.close(); src.close()
    return {"path": dest, "bytes": os.path.getsize(dest),
            "sha256": hashlib.sha256(open(dest, "rb").read()).hexdigest()}

# A backup is restorable only if it carries the current schema, not
# merely four table names: a crafted/foreign SQLite file with
# patients/recordings/tasks/audit(id) verified restorable=True
# (2026-12-31) though restoring it would lose every clinical column.
_REQUIRED = {
    "patients": {"id", "name", "tenant_id", "consent_status", "phone_hash"},
    "recordings": {"id", "patient_id", "band", "state", "detail",
                   "tenant_id", "environment", "model_version",
                   "protocol_version", "lead_config"},
    "tasks": {"id", "recording_id", "patient_id", "kind", "state",
              "tenant_id", "acknowledged_by"},
    "audit": {"id", "ts", "actor", "action", "entity", "tenant_id",
              "prev_hash", "entry_hash"},
    "outcomes": {"recording_id", "clinician_label"},
    "outcome_history": {"recording_id", "clinician_label"},
    "waveforms": {"recording_id", "fs", "sha256", "compressed"},
    "idempotency": {"patient_id", "key", "payload_hash", "recording_id"},
    "inference_provenance": {"recording_id", "model_version",
                             "waveform_sha256", "lead_config"},
}
_ORPHANS = [("recordings", "patient_id", "patients"),
            ("tasks", "recording_id", "recordings"),
            ("tasks", "patient_id", "patients"),
            ("outcomes", "recording_id", "recordings"),
            ("waveforms", "recording_id", "recordings"),
            ("inference_provenance", "recording_id", "recordings")]

def verify_restore(path):
    from urllib.parse import quote
    if not isinstance(path, str) or not os.path.isfile(path):
        raise core.InputError(f"backup not found: {path}")
    c = sqlite3.connect(f"file:{quote(os.path.abspath(path))}?mode=ro", uri=True)
    try:
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError:
            return {"integrity_check": "not_a_database", "counts": {},
                    "schema_ok": False, "missing": {}, "orphans": {},
                    "restorable": False}
        tables = {r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {t: (c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      if t in tables else None)
                  for t in ("patients", "recordings", "tasks", "audit")}
        missing = {}
        for t, cols in _REQUIRED.items():
            if t not in tables:
                missing[t] = sorted(cols)
            else:
                have = {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
                if cols - have:
                    missing[t] = sorted(cols - have)
        orphans = {}
        if not missing:
            for t, col, ref in _ORPHANS:
                n = c.execute(
                    f"SELECT COUNT(*) FROM {t} WHERE {col} IS NOT NULL "
                    f"AND {col} NOT IN (SELECT id FROM {ref})").fetchone()[0]
                if n:
                    orphans[f"{t}.{col}"] = n
    finally:
        c.close()
    schema_ok = not missing
    restorable = ok == "ok" and schema_ok and not orphans \
        and all(v is not None for v in counts.values())
    return {"integrity_check": ok, "counts": counts,
            "schema_ok": schema_ok, "missing": missing,
            "orphans": orphans, "restorable": restorable}
