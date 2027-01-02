"""Clinical integrity verifier: checks the record can prove what happened.
Read-only. Reports gaps honestly; never repairs silently."""
import hashlib, json, time, zlib
import numpy as np
from . import core

def verify(tenant_id="default", now=None):
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db(); issues = []
    recs = c.execute("SELECT id,band,state,detail,afib_score,quality_score,environment,created,"
                     "model_version,protocol_version,lead_config,fs,n_samples,hr,symptoms,device,site,worker "
                     "FROM recordings WHERE tenant_id=?",
                     (tenant_id,)).fetchall()
    # Corrupt band/score/state previously verified 'clean': band='low'
    # with afib_score=0.99 is a screening-positive filed as routine,
    # band='weird'/score='x'/score=5.0 vanish from every band-based
    # view, and high+closed_routine leaves unresolved tracking.
    # Band must be the locked-threshold function of the stored score;
    # surface inconsistency, never repair silently.
    _thr = core.DEFAULT_PROTOCOL["thresholds_locked"]
    _bands = ("low", "borderline", "high", "unreadable", "held")
    _states = ("awaiting_clinician", "awaiting_rerecord", "closed_routine",
               "closed_not_afib", "in_care", "referral_pending",
               "on_hold_governance")
    def _same_score(a, b):
        if a is None or b is None:
            return a is None and b is None
        fa, fb = core.finite_number(a), core.finite_number(b)
        return fa is not None and fb is not None and abs(fa - fb) <= 1e-9
    def _corrupt_recording(r):
        if r["band"] not in _bands or r["state"] not in _states:
            return True
        # Detail JSON is a second copy of band/score/thresholds and is
        # what idempotent replay and the patient timeline actually
        # read. Tampering detail alone (high->low, score->0.01,
        # thresholds raised) verified 'clean' and replay returned the
        # forged low result; corrupt detail JSON also verified clean
        # and crashed replay. The copies must agree, or it is corrupt.
        try:
            detail = json.loads(r["detail"] or "{}")
        except Exception:
            return True
        if not isinstance(detail, dict):
            return True
        if detail.get("band") != r["band"]:
            return True
        if not _same_score(detail.get("afib_score"), r["afib_score"]):
            return True
        if not _same_score(detail.get("quality_score"),
                           r["quality_score"]):
            return True
        thr = detail.get("thresholds_locked")
        if thr is not None and thr != _thr:
            return True
        if r["band"] in ("unreadable", "held"):
            if r["state"] == "closed_routine":
                return True
            return r["afib_score"] is not None
        s = core.finite_number(r["afib_score"])
        if s is None or not 0.0 <= s <= 1.0:
            return True
        expect = ("high" if s >= _thr["high"] else
                  "borderline" if s >= _thr["borderline"] else "low")
        if r["band"] != expect:
            return True
        if r["band"] in ("high", "borderline") \
                and r["state"] == "closed_routine":
            return True
        q = r["quality_score"]
        return q is not None and (core.finite_number(q) is None
                                  or not 0.0 <= q <= 1.0)
    corrupt_recs = sum(1 for r in recs if _corrupt_recording(r))
    if corrupt_recs:
        issues.append({"check": "corrupt_recording_band_score_state",
                       "count": corrupt_recs,
                       "severity": "critical: stored band is not the locked-"
                                   "threshold function of the stored score, "
                                   "or state hides an open finding"})
    # Environment is two copies (column + detail) and separation
    # rested on the column alone: relabelling a research recording
    # 'clinical' in the column verified 'clean' and entered the
    # decision/referral pathway. Unknown environment, or copies
    # that disagree, is corrupt. Column NULL is the legacy default
    # only when detail does not say otherwise.
    def _corrupt_environment(r):
        env = r["environment"] or "clinical"
        if env not in core.ENVIRONMENTS:
            return True
        try:
            detail = json.loads(r["detail"] or "{}")
        except Exception:
            return False  # already counted corrupt_recording above
        if not isinstance(detail, dict):
            return False
        detail_env = detail.get("environment")
        return detail_env is not None and detail_env != env
    corrupt_env = sum(1 for r in recs if _corrupt_environment(r))
    if corrupt_env:
        issues.append({"check": "corrupt_recording_environment",
                       "count": corrupt_env,
                       "severity": "critical: environment copies "
                                   "disagree or environment unknown; "
                                   "research/clinical separation "
                                   "cannot be proved"})
    # Tenant stamps are per-row labels and were never cross-checked:
    # relabelling a recording to another clinic verified 'clean' in
    # both tenants while its tasks/patient stayed behind and the
    # decision pathway still accepted it. Linked rows must agree on
    # tenant (NULL = legacy 'default'); disagreement is corrupt.
    def _tenant(v):
        return v or "default"
    corrupt_tenant = 0
    for r in c.execute(
            """SELECT r.tenant_id rt, p.tenant_id pt FROM recordings r
               LEFT JOIN patients p ON p.id=r.patient_id
               WHERE COALESCE(r.tenant_id,'default')=?""", (tenant_id,)):
        if r["pt"] is None and _tenant(r["rt"]) != "default":
            pass  # orphan patient counted below, not double-counted
        elif _tenant(r["rt"]) != _tenant(r["pt"]):
            corrupt_tenant += 1
    for r in c.execute(
            """SELECT t.tenant_id tt, r.tenant_id rt, p.tenant_id pt
               FROM tasks t
               LEFT JOIN recordings r ON r.id=t.recording_id
               LEFT JOIN patients p ON p.id=t.patient_id
               WHERE COALESCE(t.tenant_id,'default')=?""", (tenant_id,)):
        stamps = {_tenant(r["tt"])}
        if r["rt"] is not None or r["pt"] is not None:
            stamps.add(_tenant(r["rt"])); stamps.add(_tenant(r["pt"]))
        if len(stamps) > 1:
            corrupt_tenant += 1
    _tables_now = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if "referrals" in _tables_now:
        for r in c.execute(
                """SELECT x.tenant_id xt, r.tenant_id rt, p.tenant_id pt
                   FROM referrals x
                   LEFT JOIN recordings r ON r.id=x.recording_id
                   LEFT JOIN patients p ON p.id=x.patient_id
                   WHERE COALESCE(x.tenant_id,'default')=?""",
                (tenant_id,)):
            stamps = {_tenant(r["xt"])}
            if r["rt"] is not None or r["pt"] is not None:
                stamps.add(_tenant(r["rt"])); stamps.add(_tenant(r["pt"]))
            if len(stamps) > 1:
                corrupt_tenant += 1
    if "notifications" in _tables_now:
        for r in c.execute(
                """SELECT x.tenant_id xt, p.tenant_id pt
                   FROM notifications x
                   LEFT JOIN patients p ON p.id=x.patient_id
                   WHERE COALESCE(x.tenant_id,'default')=?""",
                (tenant_id,)):
            if r["pt"] is not None and _tenant(r["xt"]) != _tenant(r["pt"]):
                corrupt_tenant += 1
    if corrupt_tenant:
        issues.append({"check": "corrupt_tenant_linkage",
                       "count": corrupt_tenant,
                       "severity": "critical: linked patient/recording/"
                                   "task/referral/notification rows "
                                   "disagree on tenant; isolation "
                                   "cannot be proved"})
    # Patient links are per-row copies too: relabelling a recording
    # to another patient verified 'clean' while its tasks still named
    # the original, and decision/referral then followed the new label
    # - care attributed to the wrong patient. Linked rows must agree.
    corrupt_patient = 0
    for tbl in ("tasks", "referrals", "idempotency"):
        if tbl not in _tables_now:
            continue
        corrupt_patient += c.execute(
            f"""SELECT COUNT(*) n FROM {tbl} x
                JOIN recordings r ON r.id=x.recording_id
                WHERE COALESCE(r.tenant_id,'default')=?
                AND (x.patient_id IS NULL OR x.patient_id<>r.patient_id)""",
            (tenant_id,)).fetchone()["n"]
    if corrupt_patient:
        issues.append({"check": "corrupt_patient_linkage",
                       "count": corrupt_patient,
                       "severity": "critical: linked task/referral/"
                                   "idempotency rows disagree with the "
                                   "recording on patient; wrong-patient "
                                   "attribution cannot be excluded"})
    prov_rows = {r["recording_id"]: r for r in c.execute(
        "SELECT recording_id,band,afib_score,quality_score,"
        "quality_threshold,borderline_threshold,high_threshold,"
        "model_version,lead_config,fs,n_samples,"
        "quality_model_sha256,afib_model_sha256,waveform_sha256 "
        "FROM inference_provenance")}
    prov = set(prov_rows)
    _wf_sha = {r["recording_id"]: r["sha256"] for r in c.execute(
        "SELECT recording_id,sha256 FROM waveforms")}
    _wf_fs = {r["recording_id"]: r["fs"] for r in c.execute(
        "SELECT recording_id,fs FROM waveforms")}
    _audit_ts = {r["entity"]: r["t"] for r in c.execute(
        "SELECT entity,MIN(ts) t FROM audit GROUP BY entity")}
    # Provenance is the third copy of band/score/thresholds; editing it
    # alone (band high->low) verified 'clean', so the registry that
    # exists to prove what ran could be rewritten undetected.
    def _corrupt_provenance(r):
        p = prov_rows.get(r["id"])
        if p is None:
            return False
        return (p["band"] != r["band"]
                or not _same_score(p["afib_score"], r["afib_score"])
                or not _same_score(p["quality_score"], r["quality_score"])
                or not _same_score(p["quality_threshold"], _thr["quality"])
                or not _same_score(p["borderline_threshold"],
                                   _thr["borderline"])
                or not _same_score(p["high_threshold"], _thr["high"]))
    # Model/protocol/lead identity is also three copies: forging
    # the recording columns alone (lead v5->lead_i, model->forged)
    # verified 'clean' while detail + registry named the real
    # model/lead, and the queue displayed the forged identity.
    def _corrupt_identity(r):
        try:
            detail = json.loads(r["detail"] or "{}")
        except Exception:
            return False  # already counted corrupt_recording above
        if not isinstance(detail, dict):
            return False
        prov = prov_rows.get(r["id"])
        def _disagree(*vals):
            return len({v for v in vals if v is not None}) > 1
        return (_disagree(r["model_version"], detail.get("model_version"),
                          prov["model_version"] if prov else None)
                or _disagree(r["protocol_version"],
                             detail.get("protocol_version"))
                or _disagree(r["lead_config"], detail.get("lead_config"),
                             prov["lead_config"] if prov else None)
                or (prov is not None and _disagree(r["fs"], prov["fs"]))
                or (prov is not None
                    and _disagree(r["n_samples"], prov["n_samples"]))
                or (prov is not None and core.model_hash_corrupt(
                    r["model_version"], prov["quality_model_sha256"],
                    prov["afib_model_sha256"]))
                or _disagree(_wf_sha.get(r["id"]),
                             detail.get("waveform_sha256"),
                             prov["waveform_sha256"] if prov else None)
                or _disagree(r["fs"], _wf_fs.get(r["id"]))
                or core.hr_corrupt(r["hr"],
                                   detail.get("heart_rate_bpm"))
                or core.created_corrupt(r["created"],
                                        _audit_ts.get(r["id"]))
                or core.symptoms_corrupt(r["symptoms"], detail)
                or core.acquisition_corrupt(r["device"], r["site"],
                                            r["worker"], detail))
    corrupt_identity = sum(1 for r in recs if _corrupt_identity(r))
    if corrupt_identity:
        issues.append({"check": "corrupt_provenance_identity",
                       "count": corrupt_identity,
                       "severity": "critical: model/protocol/lead/fs "
                                   "copies disagree; which model and "
                                   "lead produced the result cannot "
                                   "be proved"})
    corrupt_prov = sum(1 for r in recs if _corrupt_provenance(r))
    if corrupt_prov:
        issues.append({"check": "corrupt_provenance_band_score_thresholds",
                       "count": corrupt_prov,
                       "severity": "critical: provenance registry disagrees "
                                   "with the recording it proves"})
    def _no_inference(r):
        # held (governance) and pre-inference rejections never ran a model, so
        # absent provenance is correct, not a gap. The ingest path stamps
        # _no_inference on every such rejection (fs envelope, duration envelope,
        # flatline). Previously only the fs envelope was recognised, so a
        # sub-10 s recording was reported as missing provenance.
        if r["band"] == "held": return True
        try: return json.loads(r["detail"] or "{}").get("_no_inference") is True
        except Exception: return False
    missing_prov = [r["id"] for r in recs if r["id"] not in prov and not _no_inference(r)]
    if missing_prov:
        issues.append({"check": "provenance_missing", "count": len(missing_prov),
                       "note": "recordings scored by a model with no provenance row; "
                               "not reconstructed"})
    bad_hash = []
    for r in c.execute("""SELECT w.recording_id,w.sha256,w.compressed
        FROM waveforms w JOIN recordings r ON r.id=w.recording_id
        WHERE r.tenant_id=?""", (tenant_id,)):
        try:
            raw = zlib.decompress(r["compressed"])
            if hashlib.sha256(raw).hexdigest() != r["sha256"]:
                bad_hash.append(r["recording_id"])
        except Exception:
            bad_hash.append(r["recording_id"])
    if bad_hash:
        issues.append({"check": "waveform_hash_mismatch", "count": len(bad_hash)})
    orphans = c.execute("""SELECT COUNT(*) n FROM tasks t LEFT JOIN recordings r
        ON r.id=t.recording_id WHERE t.tenant_id=? AND r.id IS NULL""",
        (tenant_id,)).fetchone()["n"]
    if orphans:
        issues.append({"check": "orphan_tasks", "count": orphans})
    scored_unreadable = c.execute("""SELECT COUNT(*) n FROM recordings
        WHERE tenant_id=? AND band='unreadable' AND afib_score IS NOT NULL""",
        (tenant_id,)).fetchone()["n"]
    if scored_unreadable:
        issues.append({"check": "unreadable_scored", "count": scored_unreadable,
                       "severity": "critical: quality gate bypass"})
    held_scored = c.execute("""SELECT COUNT(*) n FROM recordings
        WHERE tenant_id=? AND band='held' AND afib_score IS NOT NULL""",
        (tenant_id,)).fetchone()["n"]
    if held_scored:
        issues.append({"check": "held_scored", "count": held_scored,
                       "severity": "critical: governance hold bypass"})
    undecided_high = c.execute("""SELECT COUNT(*) n FROM recordings r
        LEFT JOIN outcomes o ON o.recording_id=r.id
          AND o.clinician_label IN ('afib_confirmed','not_afib','inconclusive')
        WHERE r.tenant_id=?
        AND r.band='high' AND o.recording_id IS NULL
        AND COALESCE(r.environment,'clinical')='clinical'""",
        (tenant_id,)).fetchone()["n"]
    # Corrupt/forged clinician outcome verified 'clean': garbage label
    # counted as decided (PPV diluted, undecided_high cleared), and an
    # afib_confirmed row with no/disagreeing append-only history passed
    # the referral gate - a diagnosis no clinician made. Current
    # outcome must be a valid label whose latest history entry agrees;
    # history labels themselves must be valid (history without a
    # current outcome is legitimate after a governed reopen).
    corrupt_outcome = 0
    for r in recs:
        out = c.execute("SELECT clinician_label FROM outcomes "
                        "WHERE recording_id=?", (r["id"],)).fetchone()
        hist = c.execute("SELECT clinician_label FROM outcome_history "
                         "WHERE recording_id=? ORDER BY id",
                         (r["id"],)).fetchall()
        if any(h["clinician_label"] not in core.CLINICIAN_LABELS
               for h in hist):
            corrupt_outcome += 1
        elif out is not None and (
                out["clinician_label"] not in core.CLINICIAN_LABELS
                or not hist
                or hist[-1]["clinician_label"] != out["clinician_label"]):
            corrupt_outcome += 1
    if corrupt_outcome:
        issues.append({"check": "corrupt_outcome_label_or_history",
                       "count": corrupt_outcome,
                       "severity": "critical: clinician outcome is not "
                                   "attributable to a recorded decision"})
    unstamped = c.execute("""SELECT COUNT(*) n FROM recordings WHERE tenant_id=?
        AND (model_version IS NULL OR protocol_version IS NULL
             OR environment IS NULL)""", (tenant_id,)).fetchone()["n"]
    if unstamped:
        issues.append({"check": "version_stamp_missing", "count": unstamped,
                       "note": "pre-stamp recordings; not backfilled"})
    research_tasks = c.execute("""SELECT COUNT(*) n FROM tasks t
        JOIN recordings r ON r.id=t.recording_id
        WHERE t.tenant_id=? AND t.state='open'
        AND COALESCE(r.environment,'clinical')!='clinical'""",
        (tenant_id,)).fetchone()["n"]
    if research_tasks:
        issues.append({"check": "research_in_clinical_queue", "count": research_tasks,
                       "severity": "critical: environment separation breach"})
    for tbl, col, ref in (("recordings", "patient_id", "patients"),
                          ("tasks", "patient_id", "patients"),
                          ("outcomes", "recording_id", "recordings"),
                          ("outcome_history", "recording_id", "recordings"),
                          ("waveforms", "recording_id", "recordings"),
                          ("inference_provenance", "recording_id", "recordings")):
        scope = " AND x.tenant_id=?" if tbl in ("recordings", "tasks") else ""
        args = (tenant_id,) if scope else ()
        n = c.execute(f"""SELECT COUNT(*) n FROM {tbl} x LEFT JOIN {ref} y
            ON y.id=x.{col} WHERE x.{col} IS NOT NULL AND y.id IS NULL{scope}""",
            args).fetchone()["n"]
        if n:
            issues.append({"check": f"orphan_{tbl}_{col}", "count": n,
                           "severity": "referential integrity breach (pre-trigger rows)",
                           "scope": "tenant" if scope else "global"})
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for tbl, col, ref in (("referrals", "recording_id", "recordings"),
                          ("referrals", "patient_id", "patients"),
                          ("notifications", "patient_id", "patients")):
        if tbl not in tables: continue
        n = c.execute(f"""SELECT COUNT(*) n FROM {tbl} x LEFT JOIN {ref} y
            ON y.id=x.{col} WHERE x.{col} IS NOT NULL AND y.id IS NULL
            AND x.tenant_id=?""", (tenant_id,)).fetchone()["n"]
        if n:
            issues.append({"check": f"orphan_{tbl}_{col}", "count": n,
                           "severity": "referential integrity breach",
                           "scope": "tenant"})
    if "referrals" in tables:
        dup_ref = c.execute(
            """SELECT COUNT(*) n FROM (SELECT recording_id FROM referrals
               WHERE tenant_id=? AND state NOT IN ('completed','cancelled')
               GROUP BY recording_id HAVING COUNT(*) > 1)""",
            (tenant_id,)).fetchone()["n"]
        if dup_ref:
            issues.append({"check": "duplicate_active_referrals",
                           "count": dup_ref,
                           "severity": "one recording, multiple live referral pathways"})
        # Corrupt state/due previously verified 'clean' while the
        # referral was invisible to overdue tracking and could be
        # duplicated. Unknown state is not terminal; non-numeric due
        # can never become overdue. Forging state/destination/due in
        # the row alone likewise verified 'clean' while history and
        # audit still recorded pending at the original destination
        # (verified live 2026-12-31): copies must agree.
        # Surface, never repair silently.
        corrupt_ref = sum(
            1 for r in c.execute(
                "SELECT * FROM referrals WHERE tenant_id=?",
                (tenant_id,))
            if core.referral_corrupt(c, r))
        if corrupt_ref:
            issues.append({"check": "corrupt_referral_state_or_due",
                           "count": corrupt_ref,
                           "severity": "live referral cannot be tracked to closure"})
    # Corrupt task state/kind previously verified 'clean' while the
    # task vanished from queue/sweep (state filter) or became freely
    # completable (kind rename bypassing the decision requirement).
    corrupt_tasks = sum(
        1 for r in c.execute(
            "SELECT id,kind,state,due,priority,escalated_tier FROM tasks WHERE tenant_id=?",
            (tenant_id,))
        if r["kind"] not in core.TASK_KINDS
        or r["state"] not in core.TASK_STATES
        # Valid-kind rename + due push also verified clean while
        # bypassing decision + escalation (verified live): the
        # row must agree with its task_created audit copy.
        or core.task_creation_corrupt(
            core.task_creation_detail(c, r["id"]), r["kind"], r["due"],
            r["priority"], core.task_escalation(c, r["id"])[0],
            r["escalated_tier"], core.task_escalation(c, r["id"])[1]))
    if corrupt_tasks:
        issues.append({"check": "corrupt_task_state_or_kind",
                       "count": corrupt_tasks,
                       "severity": "critical: clinical work is invisible "
                                   "to the queue or closable without "
                                   "its required decision"})
    # Corrupt notification state/channel previously verified 'clean'
    # while the row vanished from dispatch and consent cancellation.
    if "notifications" in tables:
        corrupt_notif = sum(
            1 for r in c.execute(
                "SELECT state,channel FROM notifications WHERE tenant_id=?",
                (tenant_id,))
            if r["state"] not in core.NOTIFICATION_STATES
            or r["channel"] not in core.NOTIFICATION_CHANNELS)
        if corrupt_notif:
            issues.append({"check": "corrupt_notification_state_or_channel",
                           "count": corrupt_notif,
                           "severity": "outreach is neither sendable, "
                                       "cancellable, nor visible"})
    # Corrupt job state/kind previously verified 'clean' while the
    # job never ran, sync misreported it as uploaded_unconfirmed,
    # and its waveform payload was retained indefinitely.
    if "jobs" in tables:
        # jobs may predate tenant_id (bare table created by deletion
        # path): scope only when column exists, never crash verifier.
        _jc = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
        _jsql = ("SELECT state,kind FROM jobs "
                 "WHERE COALESCE(tenant_id,'default')=?"
                 if "tenant_id" in _jc
                 else "SELECT state,kind FROM jobs")
        _jargs = (tenant_id,) if "tenant_id" in _jc else ()
        corrupt_jobs = sum(
            1 for r in c.execute(_jsql, _jargs)
            if r["state"] not in core.JOB_STATES
            or r["kind"] not in core.JOB_KINDS)
        if corrupt_jobs:
            issues.append({"check": "corrupt_job_state_or_kind",
                           "count": corrupt_jobs,
                           "severity": "recording neither processed "
                                       "nor failed; waveform payload "
                                       "retained in job row"})
    # Consent row vs latest consent_* audit copy: forging
    # withdrawn->granted in the row alone verified 'clean' and
    # scored screening (verified live 2026-12-31). Consent that
    # cannot be proved from both copies is corrupt, surfaced.
    corrupt_consent = sum(
        1 for r in c.execute(
            "SELECT id,consent_status,consent_version FROM patients "
            "WHERE tenant_id=?", (tenant_id,))
        if core.consent_corrupt(c, r["id"],
                                r["consent_status"] or "unknown",
                                r["consent_version"]))
    if corrupt_consent:
        issues.append({"check": "corrupt_consent_status",
                       "count": corrupt_consent,
                       "severity": "consent row disagrees with audit "
                                   "trail; screening/outreach consent "
                                   "not provable"})
    # Demographics row vs creation-audit hash: forging age/sex/risk
    # alone verified 'clean' (verified live 2026-12-31).
    corrupt_demo = sum(
        1 for r in c.execute(
            "SELECT id FROM patients WHERE tenant_id=?", (tenant_id,))
        if core.patient_demographics_corrupt(c, r["id"]))
    if corrupt_demo:
        issues.append({"check": "corrupt_patient_demographics",
                       "count": corrupt_demo,
                       "severity": "patient demographics disagree with "
                                   "creation audit hash; eligibility/"
                                   "stroke-risk/priority not provable"})
    # Identity row vs creation-audit hash: forging name/phone alone
    # verified 'clean' and a notification went to the forged number
    # (verified live 2026-12-31).
    corrupt_ident = sum(
        1 for r in c.execute(
            "SELECT id FROM patients WHERE tenant_id=?", (tenant_id,))
        if core.patient_identity_corrupt(c, r["id"]))
    if corrupt_ident:
        issues.append({"check": "corrupt_patient_identity",
                       "count": corrupt_ident,
                       "severity": "patient name/phone disagree with "
                                   "creation audit hash; identity and "
                                   "notification destination not provable"})
    # Patient tenant row vs creation-audit stamp: forging
    # patients.tenant_id before any recording verified 'clean' in
    # both clinics and scored into the wrong clinic's queue
    # (verified live 2026-12-31). Counted for either tenant named
    # by the disagreeing copies, so neither clinic sees clean.
    corrupt_ptenant = 0
    for r in c.execute("SELECT id,tenant_id FROM patients"):
        if not core.patient_tenant_corrupt(c, r["id"]):
            continue
        added = c.execute(
            "SELECT tenant_id FROM audit WHERE entity=? AND "
            "action='patient_added' ORDER BY rowid LIMIT 1",
            (r["id"],)).fetchone()
        stamps = {(r["tenant_id"] or "default"),
                  ((added["tenant_id"] or "default") if added else None)}
        if tenant_id in stamps:
            corrupt_ptenant += 1
    if corrupt_ptenant:
        issues.append({"check": "corrupt_patient_tenant",
                       "count": corrupt_ptenant,
                       "severity": "patient tenant disagrees with "
                                   "creation audit stamp; owning "
                                   "clinic not provable"})
    # Human-response sequence integrity: dispatched is not delivered,
    # acknowledged-by-anyone is not accountable, escalated-to-nobody
    # is not escalation. Each broken step is counted, never repaired.
    _now = core.validate_now(now)
    _now = time.time() if _now is None else _now
    _nc = ({r[1] for r in c.execute("PRAGMA table_info(notifications)")}
           if "notifications" in tables else set())
    if {"receipt_id", "dispatched_at", "task_id",
            "recipient_clinician_id"} <= _nc:
        from .human_response import RECEIPT_WINDOW_S
        dispatched_no_receipt = delivered_no_receipt = 0
        receipt_chronology = 0
        from .human_response import RECEIPT_CLOCK_SKEW_S
        for r in c.execute(
                "SELECT state,dispatched_at,receipt_id,receipt_at "
                "FROM notifications WHERE tenant_id=?", (tenant_id,)):
            if r["state"] == "sent":
                d = core.finite_number(r["dispatched_at"])
                # No dispatch stamp, or receipt window long past with
                # no receipt: delivery unproven, sequence broken.
                if d is None or _now - d > RECEIPT_WINDOW_S:
                    dispatched_no_receipt += 1
            if r["state"] in ("delivered", "delivery_failed") and (
                    not r["receipt_id"]
                    or core.finite_number(r["receipt_at"]) is None):
                delivered_no_receipt += 1
            if r["state"] in ("delivered", "delivery_failed"):
                _ra = core.finite_number(r["receipt_at"])
                _da = core.finite_number(r["dispatched_at"])
                if _ra is not None and (
                        _da is None
                        or _ra < _da - RECEIPT_CLOCK_SKEW_S
                        or _ra > _now + RECEIPT_CLOCK_SKEW_S):
                    receipt_chronology += 1
        if dispatched_no_receipt:
            issues.append({
                "check": "dispatched_no_delivery_receipt",
                "count": dispatched_no_receipt,
                "severity": "provider accepted but no delivery "
                            "receipt recorded; reaching a human "
                            "is unproven"})
        if receipt_chronology:
            issues.append({
                "check": "delivery_receipt_chronology_invalid",
                "count": receipt_chronology,
                "severity": "critical: delivery receipt timestamped "
                            "before dispatch or in the future; "
                            "delivery claim not evidence"})
        if delivered_no_receipt:
            issues.append({
                "check": "delivery_state_without_receipt_evidence",
                "count": delivered_no_receipt,
                "severity": "critical: delivered/failed claimed "
                            "without receipt id+timestamp"})
        # Alert addressed to nobody / non-roster recipient.
        if "clinician_roster" in tables:
            orphan_alerts = c.execute(
                """SELECT COUNT(*) n FROM notifications n
                   WHERE n.tenant_id=? AND n.task_id IS NOT NULL
                     AND (n.recipient_clinician_id IS NULL
                          OR NOT EXISTS (SELECT 1 FROM clinician_roster r
                            WHERE r.id=n.recipient_clinician_id
                              AND COALESCE(r.active,1)=1))""",
                (tenant_id,)).fetchone()["n"]
            if orphan_alerts:
                issues.append({
                    "check": "alert_to_unnamed_or_inactive_recipient",
                    "count": orphan_alerts,
                    "severity": "clinician alert addressed to nobody "
                                "on the active roster"})
    _tc = {r[1] for r in c.execute("PRAGMA table_info(tasks)")}
    if "clinician_roster" in tables:
        roster_names = {r[0] for r in c.execute(
            "SELECT name FROM clinician_roster WHERE tenant_id=? "
            "AND COALESCE(active,1)=1", (tenant_id,))}
        _phones = [core._dec(r[0]) for r in c.execute(
            "SELECT phone FROM clinician_roster WHERE tenant_id=? "
            "AND COALESCE(active,1)=1", (tenant_id,))]
        _seen, _dup_contact = set(), 0
        for _ph in _phones:
            if not isinstance(_ph, str) or _ph == core.UNDECRYPTABLE:
                _dup_contact += 1
            elif _ph.strip() in _seen:
                _dup_contact += 1
            else:
                _seen.add(_ph.strip())
        if _dup_contact:
            issues.append({
                "check": "duplicate_or_undecryptable_roster_contact",
                "count": _dup_contact,
                "severity": "roster backup shares a contact phone "
                            "with another named clinician (or is "
                            "undecryptable); escalation may reach "
                            "the same human, not a backup"})
        if roster_names:
            unnamed_ack = sum(
                1 for r in c.execute(
                    "SELECT acknowledged_by FROM tasks WHERE tenant_id=? "
                    "AND acknowledged_by IS NOT NULL", (tenant_id,))
                if r["acknowledged_by"] not in roster_names)
            if unnamed_ack:
                issues.append({
                    "check": "acknowledged_by_unnamed_clinician",
                    "count": unnamed_ack,
                    "severity": "acknowledgement not attributable to "
                                "a named roster clinician"})
    if "assigned_name" in _tc:
        # Escalation exhausted / assigned name with no roster backing:
        # the sequence reached nobody accountable.
        no_backup = c.execute(
            "SELECT COUNT(*) n FROM audit WHERE tenant_id=? "
            "AND action='ack_escalation_no_backup' AND entity IN "
            "(SELECT id FROM tasks WHERE tenant_id=? AND state='open' "
            " AND acknowledged_by IS NULL)",
            (tenant_id, tenant_id)).fetchone()["n"]
        if no_backup:
            issues.append({
                "check": "ack_escalation_to_nobody",
                "count": no_backup,
                "severity": "critical: missed acknowledgement "
                            "escalated past the end of the roster; "
                            "no accountable human reached"})
        overdue_unacked = sum(
            1 for r in c.execute(
                "SELECT ack_deadline FROM tasks WHERE tenant_id=? "
                "AND state='open' AND acknowledged_by IS NULL "
                "AND assigned_name IS NOT NULL", (tenant_id,))
            if (core.finite_number(r["ack_deadline"]) is not None
                and r["ack_deadline"] < _now))
        if overdue_unacked:
            issues.append({
                "check": "ack_deadline_missed_unacknowledged",
                "count": overdue_unacked,
                "severity": "named clinician has not acknowledged "
                            "within the candidate (UNAPPROVED) SLA; "
                            "monitor/escalation required"})
    # audit hash chain: verify linkage + recompute hashes
    chained = c.execute("SELECT * FROM audit WHERE entry_hash IS NOT NULL ORDER BY id").fetchall()
    unchained = c.execute("SELECT COUNT(*) n FROM audit WHERE entry_hash IS NULL").fetchone()["n"]
    if unchained:
        issues.append({"check": "audit_unchained_legacy", "count": unchained,
                       "note": "pre-chain rows; not backfilled"})
    prev_hash, chain_breaks = "GENESIS", 0
    for r in chained:
        # Corrupt ts (text/NULL) previously crashed the verifier itself
        # (ValueError/TypeError on format) - a verifier that dies on
        # corrupt data reports nothing. It is a chain break, counted.
        ts = core.finite_number(r["ts"])
        if ts is None:
            chain_breaks += 1
            prev_hash = r["entry_hash"]
            continue
        expect = core.audit_entry_hash(r["prev_hash"], ts, r["actor"], r["action"],
                                       r["entity"], r["detail"], r["tenant_id"],
                                       r["trace"] if "trace" in r.keys() else None)
        if r["prev_hash"] != prev_hash or expect != r["entry_hash"]:
            chain_breaks += 1
        prev_hash = r["entry_hash"]
    if chain_breaks:
        issues.append({"check": "audit_chain_break", "count": chain_breaks,
                       "severity": "critical: audit tampering or lost rows"})
    return {"tenant": tenant_id, "recordings": len(recs),
            "audit_chained": len(chained), "audit_chain_breaks": chain_breaks,
            "audit_scope": "global chain (all tenants); counts are chain-wide",
            "provenance_coverage": (round(1-len(missing_prov)/len(recs), 3)
                                    if recs else None),
            "undecided_high_band": undecided_high,
            "issues": issues,
            "verdict": "clean" if not issues else "gaps_found_see_issues"}
