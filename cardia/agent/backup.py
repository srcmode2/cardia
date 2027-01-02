"""Backup/restore drill: sqlite online backup + integrity check on copy.
Restore is verified on a copy, never over the live DB."""
import hashlib, json, os, sqlite3, zlib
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
                   "afib_score", "quality_score",
                   "tenant_id", "environment", "model_version",
                   "protocol_version", "lead_config"},
    "tasks": {"id", "recording_id", "patient_id", "kind", "state",
              "tenant_id", "acknowledged_by"},
    "audit": {"id", "ts", "actor", "action", "entity", "detail", "tenant_id",
              "prev_hash", "entry_hash", "trace"},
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
                    "audit_chain_breaks": None, "audit_unchained": None,
                    "waveform_hash_mismatches": None,
                    "content_mismatches": None,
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
        chain_breaks = unchained = waveform_bad = content_bad = None
        if not missing:
            # Content integrity, not just schema: a backup whose audit
            # detail or waveform bytes were edited after backup passed
            # schema+orphan checks as restorable (2026-12-31 probe).
            # Recompute the audit hash chain and waveform hashes on
            # the copy; any break/mismatch/unchained row blocks restore.
            c.row_factory = sqlite3.Row
            chained = c.execute(
                "SELECT * FROM audit WHERE entry_hash IS NOT NULL "
                "ORDER BY id").fetchall()
            unchained = c.execute(
                "SELECT COUNT(*) FROM audit WHERE entry_hash IS NULL"
            ).fetchone()[0]
            chain_breaks, prev_hash = 0, "GENESIS"
            for r in chained:
                ts = core.finite_number(r["ts"])
                if ts is None:
                    chain_breaks += 1; prev_hash = r["entry_hash"]; continue
                expect = core.audit_entry_hash(r["prev_hash"], ts, r["actor"], r["action"],
                                               r["entity"], r["detail"], r["tenant_id"],
                                               r["trace"] if "trace" in r.keys() else None)
                if r["prev_hash"] != prev_hash or expect != r["entry_hash"]:
                    chain_breaks += 1
                prev_hash = r["entry_hash"]
            waveform_bad = 0
            for r in c.execute("SELECT sha256, compressed FROM waveforms"):
                try:
                    raw = zlib.decompress(r["compressed"])
                except Exception:
                    waveform_bad += 1; continue
                if hashlib.sha256(raw).hexdigest() != r["sha256"]:
                    waveform_bad += 1
            # Cross-copy agreement: editing recordings.band/state in
            # the backup alone (high->low, closed_routine, task done)
            # left audit chain + waveform hashes intact and verified
            # restorable=True (2026-12-31 probe) -- restoring would
            # resurrect a downgraded screening-positive. Column,
            # detail JSON, locked-threshold band function, waveform
            # and provenance copies must all agree.
            content_bad = 0
            thr = core.DEFAULT_PROTOCOL["thresholds_locked"]
            prov = {r["recording_id"]: r for r in c.execute(
                "SELECT recording_id, model_version, waveform_sha256,"
                " lead_config FROM inference_provenance")}
            waves = {r["recording_id"]: r["sha256"] for r in c.execute(
                "SELECT recording_id, sha256 FROM waveforms")}
            for r in c.execute(
                    "SELECT id, band, state, detail, afib_score,"
                    " model_version, lead_config FROM recordings"):
                try:
                    detail = json.loads(r["detail"] or "{}")
                except Exception:
                    detail = None
                score = core.finite_number(r["afib_score"]) \
                    if r["afib_score"] is not None else None
                if r["afib_score"] is not None and score is None:
                    content_bad += 1; continue
                if r["band"] in ("low", "borderline", "high"):
                    expect = ("high" if score is not None
                              and score >= thr["high"] else
                              "borderline" if score is not None
                              and score >= thr["borderline"] else
                              "low" if score is not None else None)
                    if expect != r["band"]:
                        content_bad += 1; continue
                elif r["band"] in ("unreadable", "held"):
                    if score is not None:
                        content_bad += 1; continue
                else:
                    content_bad += 1; continue
                if not isinstance(detail, dict) \
                        or detail.get("band") != r["band"]:
                    content_bad += 1; continue
                dscore = detail.get("afib_score")
                if (dscore is None) != (score is None) or (
                        score is not None and (
                            core.finite_number(dscore) is None
                            or abs(core.finite_number(dscore) - score)
                            > 1e-9)):
                    content_bad += 1; continue
                p = prov.get(r["id"])
                if p is not None and (
                        p["model_version"] != r["model_version"]
                        or p["lead_config"] != r["lead_config"]
                        or (r["id"] in waves
                            and p["waveform_sha256"] != waves[r["id"]])):
                    content_bad += 1
            # Chained attack (round 2): backup + restore + deletion.
            # A copy edited to resurrect a deleted patient (audit
            # still carries patient_data_deleted) or carrying queued
            # notifications that disagree on tenant/template/
            # recipient would, once restored and dispatched, send
            # outreach the live system had erased or never
            # authorised. Such copies are not restorable.
            deleted_ids = {r[0] for r in c.execute(
                "SELECT entity FROM audit "
                "WHERE action='patient_data_deleted'")}
            for pid in deleted_ids:
                row = c.execute(
                    "SELECT name FROM patients WHERE id=?",
                    (pid,)).fetchone()
                if row is not None and row[0] != "[deleted]":
                    content_bad += 1
                if c.execute(
                        "SELECT COUNT(*) FROM recordings "
                        "WHERE patient_id=?", (pid,)).fetchone()[0]:
                    content_bad += 1
                # Round-4 chained probe: remnants in OTHER tables
                # (a delivered notification body, a pending ingest
                # job payload with samples) verified restorable --
                # restoring resurrects erased PHI and a job that
                # re-ingests the deleted patient. Deletion removes
                # all of these live; a copy still carrying any of
                # them for a deleted patient is not restorable.
                for tbl in ("notifications", "tasks", "referrals",
                            "idempotency"):
                    if tbl in tables and "patient_id" in {
                            r[1] for r in c.execute(
                                f"PRAGMA table_info({tbl})")}:
                        if c.execute(
                                f"SELECT COUNT(*) FROM {tbl} "
                                "WHERE patient_id=?",
                                (pid,)).fetchone()[0]:
                            content_bad += 1
                if "jobs" in tables:
                    for (payload,) in c.execute(
                            "SELECT payload FROM jobs"):
                        try:
                            p = json.loads(payload or "{}")
                        except Exception:
                            continue
                        if isinstance(p, dict) \
                                and p.get("patient_id") == pid:
                            content_bad += 1
            if "notifications" in tables:
                ncols = {r[1] for r in
                         c.execute("PRAGMA table_info(notifications)")}
                if {"patient_id", "tenant_id", "template", "state"} \
                        <= ncols:
                    recip = ("n.recipient_clinician_id"
                             if "recipient_clinician_id" in ncols
                             else "NULL")
                    rname = ("n.recipient_name"
                             if "recipient_name" in ncols else "NULL")
                    taskid = ("n.task_id" if "task_id" in ncols
                              else "NULL")
                    roster = {}
                    if "clinician_roster" in tables and {
                            "id", "tenant_id", "name", "active"} <= {
                            r[1] for r in c.execute(
                                "PRAGMA table_info(clinician_roster)")}:
                        roster = {r["id"]: r for r in c.execute(
                            "SELECT id, tenant_id, name, active "
                            "FROM clinician_roster")}
                    taskrows = {r["id"]: r for r in c.execute(
                        "SELECT id, tenant_id, patient_id FROM tasks")}
                    for r in c.execute(
                            f"SELECT n.patient_id, n.tenant_id,"
                            f" n.template, n.state, {recip} recip,"
                            f" {rname} rname, {taskid} task_id,"
                            f" p.tenant_id ptenant, p.name pname,"
                            f" p.consent_status pconsent"
                            f" FROM notifications n"
                            f" LEFT JOIN patients p"
                            f" ON p.id=n.patient_id"
                            f" WHERE n.state IN ('queued_no_provider',"
                            f" 'failed_retry_pending','sending')"):
                        tenant = r["tenant_id"] or "default"
                        if r["pname"] == "[deleted]":
                            content_bad += 1
                        elif r["ptenant"] is not None and \
                                (r["ptenant"] or "default") != tenant:
                            content_bad += 1
                        elif r["template"] == "clinician_alert" \
                                and not r["recip"]:
                            content_bad += 1
                        elif r["template"] != "clinician_alert" \
                                and r["recip"]:
                            content_bad += 1
                        elif r["template"] != "clinician_alert" and \
                                r["patient_id"] is not None and \
                                (r["pconsent"] or "unknown") != "granted":
                            # Queued patient outreach in the copy
                            # whose consent is not granted would
                            # send on restore+dispatch if consent
                            # copies were also forged; not
                            # restorable (round 4).
                            content_bad += 1
                        elif r["template"] == "clinician_alert":
                            # Roster/task agreement, not just a
                            # recipient id: cross-tenant/inactive/
                            # renamed roster or mismatched task in
                            # the copy is a forged alert route.
                            ros = roster.get(r["recip"])
                            tsk = taskrows.get(r["task_id"])
                            if ros is None or not ros["active"] \
                                    or (ros["tenant_id"] or "default") \
                                    != tenant \
                                    or ros["name"] != r["rname"] \
                                    or tsk is None \
                                    or (tsk["tenant_id"] or "default") \
                                    != tenant \
                                    or tsk["patient_id"] \
                                    != r["patient_id"]:
                                content_bad += 1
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
        and chain_breaks == 0 and unchained == 0 and waveform_bad == 0 \
        and content_bad == 0 \
        and all(v is not None for v in counts.values())
    return {"integrity_check": ok, "counts": counts,
            "schema_ok": schema_ok, "missing": missing,
            "orphans": orphans, "audit_chain_breaks": chain_breaks,
            "audit_unchained": unchained,
            "waveform_hash_mismatches": waveform_bad,
            "content_mismatches": content_bad,
            "restorable": restorable}
