"""Clinical safety + programme layer (spec tasks 01-10, 16-20).
Deterministic rules only. Symptoms escalate independently of model score.
Missing = unknown, never normal. No autonomous diagnosis/treatment."""
import hashlib, json, time
from . import core
from .protocol import DEFAULT_PROTOCOL
from .reasoning import longitudinal_trend

URGENT_SYMPTOMS = ("chest_pain", "syncope", "severe_breathlessness")
SYMPTOMS = URGENT_SYMPTOMS + ("breathlessness", "palpitations", "dizziness", "fatigue")

def _int_limit(limit, cap=5000):
    if type(limit) is not int:
        raise core.InputError("limit must be an integer")
    return max(1, min(limit, cap))

def _deny_cross_tenant(c, actor, action, entity, requesting, owner, exc):
    """Existence-oracle guard: a cross-tenant ID must be
    indistinguishable from an unknown ID to the caller (same
    exception type + message, hence same API status + body), while
    the attempt is still audited server-side under the OWNING
    tenant (never visible in the requester's audit export)."""
    core.audit(c, actor, action, entity,
               f"cross-tenant attempt by tenant={requesting}",
               tenant_id=owner)
    c.commit()
    raise exc

def validate_symptoms(symptoms):
    if symptoms is not None and not isinstance(symptoms, dict):
        raise core.InputError("symptoms must be an object")
    symptoms = symptoms or {}
    for k, v in symptoms.items():
        if k not in SYMPTOMS or not (v is None or type(v) is bool):
            raise core.InputError(f"symptom {k} must be boolean/null among {SYMPTOMS}")
    return symptoms

def eligibility(patient):
    """Task 05: unknown stays unknown; exclusions need facility approval."""
    if not isinstance(patient, dict):
        raise core.InputError("patient must be an object")
    age, known, pace = patient.get("age"), patient.get("known_afib"), patient.get("pacemaker")
    if age is not None and (isinstance(age, bool) or not isinstance(age, (int, float))
                            or age != age or age in (float("inf"), float("-inf"))
                            or not (0 <= age <= 130)):
        return {"eligible": None, "reason": "age not a plausible number: unknown"}
    for _k, _v in (("known_afib", known), ("pacemaker", pace)):
        if _v is not None and not (isinstance(_v, bool) or _v in (0, 1)):
            return {"eligible": None, "reason": f"{_k} not boolean: unknown"}
    if known: return {"eligible": False, "reason": "known AFib: management pathway, not screening"}
    if pace: return {"eligible": False, "reason": "pacemaker: clinician review route"}
    if age is None: return {"eligible": None, "reason": "age unknown"}
    if age < DEFAULT_PROTOCOL["eligibility"]["min_age"]: return {"eligible": False, "reason": f"under {DEFAULT_PROTOCOL['eligibility']['min_age']}: outside validated population"}
    return {"eligible": True, "reason": "adult, no known AFib/pacemaker recorded",
            "unknowns": [k for k, v in (("known_afib", known), ("pacemaker", pace)) if v is None]}

def _ensure_clinical_extras(c, rid, patient_id, patient, res, symptoms,
                            tenant_id, environment, now):
    """Clinical-layer tasks (urgent/audit/repeat), idempotent by kind.

    core.ingest commits recording+pathway tasks first; this layer
    commits second. A crash/restart between the two transactions
    previously lost urgent-symptom, low-band-audit and repeat tasks
    permanently (retry replay restored only urgent, verified live
    2026-12-31: high-risk low band, repeat protocol gone). Both the
    first pass and idempotent replay now ensure each extra exists
    exactly once -- any state counts, so a completed urgent task is
    never resurrected by a duplicate upload."""
    out = {}
    if environment != "clinical":
        return out
    def _exists(kind):
        return c.execute("SELECT 1 FROM tasks WHERE recording_id=? AND kind=?",
                         (rid, kind)).fetchone() is not None
    urgent = [s for s in URGENT_SYMPTOMS if symptoms.get(s)]
    hr = res.get("heart_rate_bpm") or 0
    # Task 02: candidate thresholds, configurable, clinical approval required
    if hr and (hr > DEFAULT_PROTOCOL["urgent_hr_bpm"][1]
               or hr < DEFAULT_PROTOCOL["urgent_hr_bpm"][0]):
        urgent.append(f"heart_rate_{hr:.0f}bpm_candidate_threshold")
    if urgent:
        out["urgent_escalation"] = urgent
        if not _exists("urgent_symptom_review"):
            core._task(c, rid, patient_id, "urgent_symptom_review", 10.0,
                       now + DEFAULT_PROTOCOL["review_sla_hours"]["urgent"]*3600,
                       "Same-day clinician review: " + ", ".join(urgent) +
                       " (independent of screening score; facility escalation protocol applies)")
            c.execute("UPDATE tasks SET tenant_id=? WHERE recording_id=? AND kind='urgent_symptom_review'",
                      (tenant_id, rid))
            if res.get("band") != "held":  # governance hold never overwritten
                c.execute("UPDATE recordings SET state='awaiting_clinician' WHERE id=?", (rid,))
                out["state"] = "awaiting_clinician"
    # Task 03: reproducible 1-in-20 low-band audit sampling
    if res.get("band") == "low" and int(hashlib.sha256(rid.encode()).hexdigest(), 16) % DEFAULT_PROTOCOL["low_band_audit_every"] == 0:
        out["audit_sampled"] = True
        if not _exists("low_band_audit"):
            core._task(c, rid, patient_id, "low_band_audit", 1.0,
                       now + DEFAULT_PROTOCOL["low_band_audit_due_days"]*86400,
                       "Low-band audit sample (1-in-20): clinician review for false-negative measurement")
            c.execute("UPDATE tasks SET tenant_id=? WHERE recording_id=? AND kind='low_band_audit'",
                      (tenant_id, rid))
    # Task 04: high-risk low result repeat protocol
    if res.get("band") == "low" and core.risk_weight(patient) >= 2.0 and not urgent:
        out["repeat_protocol"] = list(DEFAULT_PROTOCOL["repeat_days_borderline"])
        if not _exists("repeat_recording"):
            for d in DEFAULT_PROTOCOL["repeat_days_borderline"]:
                core._task(c, rid, patient_id, "repeat_recording", 2.0,
                           now + d*86400, f"High stroke-risk, low result: repeat ECG day +{d}")
            c.execute("UPDATE tasks SET tenant_id=? WHERE recording_id=? AND kind='repeat_recording'",
                      (tenant_id, rid))
    return out

def _recheck_live_for_extras(c, recording_id, patient_id):
    """Deletion between core commit and the clinical-extras commit
    must not let extras resurrect tasks for an erased patient
    (delete-vs-ingest chaos race). Write lock + re-read both rows;
    deletion holds BEGIN IMMEDIATE, so no interleaving survives."""
    c.rollback()  # end read snapshot before upgrading to write lock
    c.execute("BEGIN IMMEDIATE")
    patient = c.execute("SELECT name FROM patients WHERE id=?",
                        (patient_id,)).fetchone()
    rec = c.execute("SELECT id FROM recordings WHERE id=?",
                    (recording_id,)).fetchone()
    if patient is None or patient["name"] == "[deleted]" or rec is None:
        c.rollback()
        raise core.InputError(
            "patient data deleted: ingest not authorised")


def ingest_with_safety(patient_id, samples, fs=300, source="upload",
                       idempotency_key=None, symptoms=None, tenant_id="default",
                       device=None, site=None, worker=None, environment="clinical", lead_config=None):
    """Tasks 01/02/11: urgent symptoms and extreme HR create same-day tasks
    regardless of AFib band. Tenant stamped on recording/tasks."""
    core.validate_tenant_id(tenant_id)
    symptoms = validate_symptoms(symptoms)
    for _f, _v in (("device", device), ("site", site), ("worker", worker)):
        core.clean_text(_v, _f, 128)
    if environment != "clinical" and any(symptoms.get(s) for s in URGENT_SYMPTOMS):
        raise core.InputError(
            "urgent symptoms require the clinical environment; "
            "research/development ingest cannot escalate them")
    c = core.db()
    patient = c.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()
    if patient is None: raise core.InputError("unknown patient_id")
    if (patient["tenant_id"] or "default") != tenant_id:
        _deny_cross_tenant(c, "agent", "ingest_cross_tenant_denied",
                           patient_id, tenant_id,
                           patient["tenant_id"] or "default",
                           core.InputError("unknown patient_id"))
    elig = eligibility(dict(patient))
    if elig["eligible"] is False:
        raise core.InputError("not eligible for screening: " + elig["reason"])
    if patient["consent_status"] in ("declined", "withdrawn"):
        raise core.InputError("consent declined: screening not authorised")
    res = core.ingest(patient_id, samples, fs, source, idempotency_key, environment=environment, lead_config=lead_config)
    if res.get("idempotent_replay"):
        _recheck_live_for_extras(c, res["recording_id"], patient_id)
        if symptoms:
            # Symptoms reported on replay are part of the record:
            # merge into both copies (column + detail) so the
            # escalation reason cannot be erased by one edit.
            _row = c.execute("SELECT symptoms,detail FROM recordings "
                             "WHERE id=?", (res["recording_id"],)).fetchone()
            try:
                _existing = json.loads(_row["symptoms"] or "{}")
                if not isinstance(_existing, dict):
                    _existing = {}
            except Exception:
                _existing = {}
            # A reported symptom is sticky: replaying the same upload
            # with chest_pain=False previously ERASED the recorded
            # True in both copies and verified clean (hostile test
            # 2026-12-31) - the urgent task survived but its evidence
            # read 'no chest pain', inviting downgrade. True can be
            # added on replay, never removed by one.
            _merged = {**_existing, **symptoms}
            for _k, _v in _existing.items():
                if _v is True:
                    _merged[_k] = True
            symptoms = _merged
            try:
                _detail = json.loads(_row["detail"] or "{}")
            except Exception:
                _detail = None  # corrupt detail: never overwrite it
            if isinstance(_detail, dict):
                _detail["symptoms"] = _merged
                c.execute("UPDATE recordings SET symptoms=?,detail=? "
                          "WHERE id=?", (json.dumps(_merged),
                                         json.dumps(_detail),
                                         res["recording_id"]))
            else:
                c.execute("UPDATE recordings SET symptoms=? WHERE id=?",
                          (json.dumps(_merged), res["recording_id"]))
        # Crash between core commit and clinical commit: replay is
        # the recovery path, so ensure ALL clinical extras, not
        # only urgent (repeat/audit were lost, verified live).
        extras = _ensure_clinical_extras(
            c, res["recording_id"], patient_id, patient, res, symptoms,
            tenant_id, environment, time.time())
        c.commit()
        if extras:
            res.update(extras)
        return res
    rid, now = res["recording_id"], time.time()
    _recheck_live_for_extras(c, rid, patient_id)
    # Symptoms are two copies (column + detail): urgent symptoms
    # stored in the column alone could be forged away to {} and
    # still verify clean (verified live 2026-12-31).
    _row = c.execute("SELECT detail FROM recordings WHERE id=?",
                     (rid,)).fetchone()
    try:
        _detail = json.loads(_row["detail"] or "{}")
        if not isinstance(_detail, dict):
            _detail = {}
    except Exception:
        _detail = {}
    _detail["symptoms"] = symptoms
    # Acquisition attribution is two copies (columns + detail):
    # forging device/site/worker alone verified 'clean' and moved
    # the recording in facility metrics (verified live 2026-12-31).
    _detail["acquisition"] = {"device": device, "site": site,
                              "worker": worker}
    c.execute("UPDATE recordings SET tenant_id=?, symptoms=?, device=?, site=?, worker=?, detail=? WHERE id=?",
              (tenant_id, json.dumps(symptoms), device, site, worker,
               json.dumps(_detail), rid))
    c.execute("UPDATE tasks SET tenant_id=? WHERE recording_id=?", (tenant_id, rid))
    res.update(_ensure_clinical_extras(
        c, rid, patient_id, patient, res, symptoms, tenant_id,
        environment, now))
    c.commit()
    return res

def set_consent(patient_id, status, version, actor):
    """Task 16."""
    if status not in ("granted", "declined", "withdrawn", "unknown"):
        raise core.InputError("consent status must be granted/declined/withdrawn/unknown")
    if status == "granted" and not (version and str(version).strip()):
        raise core.InputError("consent granted requires consent form version (traceability)")
    if version is not None:
        core.clean_text(version, "consent version", 64)
    if not (actor and str(actor).strip()):
        raise core.InputError("consent actor required (accountability)")
    core.clean_text(actor, "actor", 64)
    c = core.db()
    # Serialise consent transitions: concurrent grant/withdraw must
    # not interleave outreach cancellation with a stale status read.
    c.execute("BEGIN IMMEDIATE")
    row = c.execute("SELECT name, consent_status, consent_version FROM patients WHERE id=?",
                    (patient_id,)).fetchone()
    if not row:
        c.rollback(); raise ValueError("unknown patient")
    if row["name"] == "[deleted]":
        # Tombstone cannot re-acquire consent: re-granting would revive
        # outreach/notification paths for an erased patient.
        c.rollback()
        raise core.InputError("patient data deleted: consent cannot be recorded")
    if row["consent_status"] == "granted" and status == "unknown":
        # Downgrading granted->unknown erases the consent record and
        # bypasses outreach cancellation; withdrawal must be explicit.
        c.rollback()
        raise core.InputError("granted consent cannot revert to unknown; "
                              "record withdrawn or declined explicitly")
    if version is None:
        version = row["consent_version"]  # preserve provenance
    c.execute("UPDATE patients SET consent_status=?, consent_version=? WHERE id=?",
              (status, version, patient_id))
    core.audit(c, actor, "consent_" + status, patient_id, version or "")
    cancelled = {"tasks": 0, "notifications": 0}
    if status in ("withdrawn", "declined"):
        # stop outreach; clinician_confirm/urgent stay for duty-of-care review
        cur = c.execute("UPDATE tasks SET state='cancelled' WHERE patient_id=? AND state='open' "
                        "AND kind IN ('rerecord','repeat_recording','low_band_audit')", (patient_id,))
        cancelled["tasks"] = cur.rowcount
        try:
            from . import notify as _notify
            _notify._ensure(c)  # recipient_clinician_id column exists
            # failed_retry_pending must also stop: dispatch would
            # otherwise send after consent withdrawal (2026-12-31).
            # Unknown/corrupt state is not terminal either: it must
            # not survive withdrawal to be resurrected later.
            cur = c.execute("UPDATE notifications SET state='cancelled_consent' WHERE patient_id=? "
                            "AND recipient_clinician_id IS NULL "
                            "AND (state IS NULL OR state NOT IN "
                            "('sent','delivered','delivery_failed',"
                            "'failed_escalated','cancelled_consent'))", (patient_id,))

            cancelled["notifications"] = cur.rowcount
        except Exception:
            pass
        core.audit(c, actor, "consent_outreach_stopped", patient_id, str(cancelled))
    c.commit(); return {"patient_id": patient_id, "consent_status": status,
                        "outreach_cancelled": cancelled}

def waveform_access(recording_id, actor, purpose, tenant_id="default"):
    """Task 17: every waveform read logged; tenant checked.
    PHI access must be attributable: named actor + stated purpose,
    validated before any waveform leaves (empty/forged actor made
    the audit trail worthless)."""
    core.require_actor(actor)
    core.clean_text(purpose, "purpose", 200)
    if not isinstance(purpose, str) or not purpose.strip():
        raise core.InputError("purpose required for waveform access")
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    rec = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not rec: raise ValueError("unknown recording")
    if (rec["tenant_id"] or "default") != tenant_id:
        _deny_cross_tenant(c, actor, "waveform_access_denied",
                           recording_id, tenant_id,
                           rec["tenant_id"] or "default",
                           ValueError("unknown recording"))
    core.audit(c, actor, "waveform_access", recording_id, purpose); c.commit()
    return core.get_waveform(recording_id)

def duplicate_candidates(tenant_id="default", limit=1000):
    """Task 19: candidates for human reconciliation, never auto-merge.
    Grouped lookup (phone hash / name+age) instead of O(n^2) pairwise:
    score>=3 requires phone+name, phone+age or name+age, so only
    pairs sharing a group can qualify. Deleted patients excluded.
    Output capped; highest scores first."""
    limit = _int_limit(limit)
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    rows = [dict(r) for r in c.execute(
        "SELECT id,name,age,sex,phone,phone_hash FROM patients "
        "WHERE tenant_id=? AND COALESCE(name,'') != '[deleted]'", (tenant_id,))]
    for r in rows:
        r["_name"] = core._dec(r["name"]) if r["name"] else None
        if r["_name"] == core.UNDECRYPTABLE:
            r["_name"] = None  # placeholder is not a shared identity
        r["_hash"] = r.get("phone_hash") or core.phone_hash(core._dec(r["phone"]))
    from collections import defaultdict
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        if r["_hash"]:
            groups[("phone", r["_hash"])].append(i)
        if r["_name"] and r["age"]:
            groups[("name_age", r["_name"], r["age"])].append(i)
    pairs = set()
    for idxs in groups.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                pairs.add((idxs[x], idxs[y]))
    out = []
    for i, j in pairs:
        a, b = rows[i], rows[j]
        score = 0
        if a["_hash"] and a["_hash"] == b["_hash"]: score += 2
        if a["_name"] and a["_name"] == b["_name"]: score += 2
        if a["age"] and a["age"] == b["age"]: score += 1
        if score >= 3:
            out.append({"a": a["id"], "b": b["id"], "match_score": score})
    out.sort(key=lambda d: (-d["match_score"], d["a"], d["b"]))
    return out[:limit]

def audit_export(tenant_id="default", limit=1000):
    """Task 20: tenant-scoped, export itself audited."""
    # Clamp in core too: LIMIT -1 is SQLite-unlimited, not "none".
    limit = _int_limit(limit)
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    # tenant stamped at write time; legacy unstamped rows fall back to
    # entity lookup, never to 'default' for unknown entities of others
    rows = [dict(r) for r in c.execute(
        """SELECT a.* FROM audit a LEFT JOIN recordings r ON r.id=a.entity
           LEFT JOIN patients p ON p.id=a.entity
           WHERE COALESCE(a.tenant_id, r.tenant_id, p.tenant_id)=?
           ORDER BY a.id DESC LIMIT ?""", (tenant_id, limit))]
    core.audit(c, "system", "audit_export", tenant_id, f"{len(rows)} rows",
               tenant_id=tenant_id); c.commit()
    return rows

def programme_report(tenant_id="default"):
    """Tasks 09/10: loss-to-follow-up + unreadable by site/worker/device.
    Non-string tenant must not silently report an empty clinic."""
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    def q(sql, *a): return [dict(r) for r in c.execute(sql, a)]
    return {
        "unreadable_by_site": q("""SELECT COALESCE(site,'unknown') site, COUNT(*) n,
            SUM(band='unreadable') unreadable FROM recordings WHERE tenant_id=? AND COALESCE(environment,'clinical')='clinical'
            GROUP BY site""", tenant_id),
        "unreadable_by_device": q("""SELECT COALESCE(device,'unknown') device, COUNT(*) n,
            SUM(band='unreadable') unreadable FROM recordings WHERE tenant_id=? AND COALESCE(environment,'clinical')='clinical'
            GROUP BY device""", tenant_id),
        "open_tasks_by_kind": q("""SELECT kind, COUNT(*) n, SUM(due<?) overdue FROM tasks
            WHERE tenant_id=? AND state='open' GROUP BY kind""", time.time(), tenant_id),
        "states": q("""SELECT state, COUNT(*) n FROM recordings WHERE tenant_id=?
            AND COALESCE(environment,'clinical')='clinical' GROUP BY state""", tenant_id),
        "environment": "clinical",
        "note": "denominators shown; unknown site/device not hidden",
    }

def bleeding_checklist(record):
    """Task 06: collect only; unknown != absent; no score, no recommendation."""
    if not isinstance(record, dict):
        record = {}  # unknown != absent: all fields unknown
    fields = ("prior_bleed", "uncontrolled_hypertension", "renal_impairment",
              "liver_impairment", "interacting_meds", "alcohol_excess", "fall_risk")
    _extra = set(record) - set(fields)
    if _extra:  # a typo'd field must not silently read as unknown
        raise core.InputError(f"unknown bleeding checklist fields: {sorted(_extra, key=str)}")
    for f in fields:
        v = record.get(f)
        if v is not None and not isinstance(v, bool):
            raise core.InputError(f"{f} must be true, false, or unknown")
    out = {f: record.get(f) for f in fields}
    out["unknown"] = [f for f in fields if record.get(f) is None]
    out["note"] = "clinician assessment required; no autonomous recommendation"
    return out

def referral_v2(patient, recording, meds=None, allergies=None, renal=None,
                contraindications=None):
    """Task 07: missing data explicit, never invented."""
    if not isinstance(patient, dict) or not isinstance(recording, dict):
        raise core.InputError("patient and recording must be objects")
    for _lbl, _v in (("meds", meds), ("allergies", allergies),
                     ("renal", renal), ("contraindications", contraindications)):
        if _v is not None:
            core.clean_text(_v, _lbl, 500)
    def _clean(v):
        return "".join(ch if 32 <= ord(ch) != 127 else " "
                       for ch in str(v))[:200]
    def show(label, v): return f"{label}: {_clean(v) if v else 'UNKNOWN - not recorded'}"
    return "\n".join([
        "CARDIA SCREENING REFERRAL v2 (screening result, not a diagnosis)",
        show("Patient", patient.get("name")), show("Age", patient.get("age")),
        show("Recording", recording.get("recording_id")),
        show("Band", recording.get("band")),
        show("Medications", meds), show("Allergies", allergies),
        show("Renal function", renal), show("Contraindications", contraindications),
        "Clinician-review considerations (approved protocol, not automatic instructions): 12-lead ECG, labs, echo; clinician anticoagulation decision.",
        "Waveform available in Cardia for clinician review."])

def anticoagulation_decision_record(state, clinician, note=""):
    """Task 08: verify clinician decision exists; never initiate treatment."""
    if state not in ("discussed", "decision_made", "deferred",
                     "contraindication_documented", "prescription_recorded",
                     "verification_pending", "monitoring_arranged"):
        raise core.InputError("unknown anticoagulation decision state")
    core.clean_text(clinician, "clinician", 128)
    if not isinstance(clinician, str) or not clinician.strip():
        raise core.InputError("clinician must be a named (non-blank) string")
    core.clean_text(note, "note", 1000)
    return {"state": state, "clinician": clinician, "note": note,
            "recorded": time.time(),
            "boundary": "clinician decision only; system does not prescribe"}

def retention_sweep(retention_days=3650, legal_hold_ids=(), now=None):
    """Task 18: report-only by default; deletion audited, legal hold respected."""
    # Cap at 100 years (audit retention is >=20y): 10**400 raised raw
    # OverflowError in the cutoff arithmetic, 1e308 silently meant
    # "nothing ever eligible" - both corrupt a retention decision.
    if isinstance(retention_days, bool) or not isinstance(retention_days, (int, float)) \
            or retention_days != retention_days or not (0 <= retention_days <= 36500):
        raise core.InputError("retention_days must be a number in [0, 36500]")
    if isinstance(legal_hold_ids, (str, bytes)) or legal_hold_ids is None:
        raise core.InputError("legal_hold_ids must be a collection of ids")
    now = core.validate_now(now)
    if now is None:
        now = time.time()
    try:
        _holds = set(legal_hold_ids)  # materialise once: generators exhaust
    except TypeError:
        raise core.InputError("legal_hold_ids must be a collection of ids")
    c = core.db()
    cutoff = now - retention_days * 86400
    rows = c.execute("SELECT id FROM recordings WHERE created<?", (cutoff,)).fetchall()
    eligible = [r["id"] for r in rows if r["id"] not in _holds]
    return {"eligible_for_review": eligible, "legal_hold_skipped":
            [r["id"] for r in rows if r["id"] in _holds],
            "action": "none taken; authorised deletion required"}

def delete_patient_data(patient_id, actor, legal_hold=False):
    """Task 16/18: controlled deletion, blocked under legal hold, audited."""
    core.require_actor(actor)
    if not isinstance(legal_hold, bool):
        raise core.InputError("legal_hold must be true/false")
    if legal_hold:
        raise core.InputError("legal hold: deletion blocked")
    c = core.db(); c.execute("BEGIN IMMEDIATE")
    prow = c.execute("SELECT name FROM patients WHERE id=?", (patient_id,)).fetchone()
    if not prow:
        c.rollback(); raise ValueError("unknown patient")
    if prow["name"] == "[deleted]":
        c.rollback(); raise core.InputError("patient data already deleted")
    recs = [r["id"] for r in c.execute(
        "SELECT id FROM recordings WHERE patient_id=?", (patient_id,))]
    for rid in recs:
        for tbl in ("waveforms", "tasks", "outcomes", "outcome_history",
                    "inference_provenance"):
            c.execute(f"DELETE FROM {tbl} WHERE recording_id=?", (rid,))
    # referrals/notifications carry patient linkage + destination/body:
    # deletion must not leave them orphaned (found by adversarial probe)
    _referrals_ensure(c)
    c.execute("DELETE FROM referrals WHERE patient_id=?", (patient_id,))
    c.execute("""CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,
        patient_id TEXT, tenant_id TEXT, channel TEXT, template TEXT,
        body TEXT, state TEXT, created REAL, updated REAL)""")
    c.execute("DELETE FROM notifications WHERE patient_id=?", (patient_id,))
    c.execute("DELETE FROM idempotency WHERE patient_id=?", (patient_id,))
    # Pending/running ingest jobs carry the full waveform payload:
    # leaving them would retain deleted PHI and let the worker
    # resurrect the patient after deletion (verified live).
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT,
        payload TEXT, state TEXT, attempts INT, max_attempts INT,
        last_error TEXT, result TEXT, created REAL, updated REAL)""")
    jobs_deleted = 0
    for r in c.execute("SELECT id, payload FROM jobs").fetchall():
        try:
            p = json.loads(r["payload"] or "{}")
        except Exception:
            p = {}
        if isinstance(p, dict) and p.get("patient_id") == patient_id:
            c.execute("DELETE FROM jobs WHERE id=?", (r["id"],))
            jobs_deleted += 1
    c.execute("DELETE FROM recordings WHERE patient_id=?", (patient_id,))
    # Tombstone keeps only id/tenant/created for audit linkage: age,
    # sex, risk factors, known_afib/pacemaker are health data, and a
    # retained consent_status='granted' revived notification queueing
    # for the erased patient (verified live). Scrub all of it.
    c.execute("UPDATE patients SET name='[deleted]', phone=NULL, phone_hash=NULL, "
              "age=NULL, sex=NULL, risk='{}', known_afib=NULL, pacemaker=NULL, "
              "consent_status='withdrawn', consent_version=NULL WHERE id=?", (patient_id,))
    # Tombstone consent copies must agree too (withdrawn + audit).
    core.audit(c, actor, "consent_withdrawn", patient_id, "")
    core.audit(c, actor, "patient_data_deleted", patient_id,
               f"{len(recs)} recordings, {jobs_deleted} queued jobs")
    c.commit()
    return {"patient_id": patient_id, "recordings_deleted": len(recs),
            "jobs_deleted": jobs_deleted}

def acknowledge_task(task_id, actor):
    """Task acknowledgement: urgent work is not handled by notification
    alone, and acknowledgement must be by a NAMED clinician. When the
    tenant has a clinician roster, an actor who is not on it cannot
    acknowledge (unnamed accountability is the gap this closes);
    with no roster configured, legacy ack still works but is audited
    as roster=none so the sequence is never claimed proven."""
    core.require_actor(actor)  # newline actor was stored verbatim
    # in acknowledged_by and shown in the queue (forgeable ownership)
    c = core.db()
    # Atomic claim: concurrent acknowledgers must not both win/audit.
    c.execute("BEGIN IMMEDIATE")
    t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not t:
        c.rollback(); raise ValueError("unknown task")
    if t["state"] != "open":
        c.rollback()
        raise core.InputError(f"task is {t['state']}; only open tasks can be acknowledged")
    if t["acknowledged_by"]:
        # first acknowledgement stands; repeats are replay, not new audit spam
        c.rollback()
        return {"task_id": task_id, "acknowledged_by": t["acknowledged_by"],
                "acknowledged_at": t["acknowledged_at"], "kind": t["kind"],
                "idempotent_replay": True}
    # Named-clinician binding: roster exists -> actor must be on it.
    roster_names = []
    try:
        roster_names = [r[0] for r in c.execute(
            "SELECT name FROM clinician_roster WHERE tenant_id=? "
            "AND COALESCE(active,1)=1",
            (t["tenant_id"] or "default",))]
    except Exception:
        roster_names = []  # no roster table yet = no roster configured
    if roster_names and actor not in roster_names:
        c.rollback()
        raise core.InputError(
            f"acknowledgement by {actor!r} refused: not a named "
            "clinician on this tenant's roster "
            f"({', '.join(roster_names)})")
    # Chained round-3: the BACKUP acknowledged before any alert was
    # sent to them, delivery went to the assignee, and the sequence
    # still read "proven". Acknowledgement is bound to the assignee;
    # a backup acknowledges only after escalation assigns them.
    _assigned = None
    try:
        _assigned = t["assigned_name"]
    except Exception:
        _assigned = None
    if roster_names and t["kind"] in ("clinician_confirm",
                                      "urgent_symptom_review"):
        if not _assigned:
            c.rollback()
            raise core.InputError(
                "high-priority task is not assigned to a named "
                "clinician yet; start the alert sequence before "
                "acknowledgement so accountability is attributable")
        if actor != _assigned:
            c.rollback()
            raise core.InputError(
                f"acknowledgement by {actor!r} refused: case is "
                f"assigned to {_assigned!r}; only the assignee "
                "acknowledges (escalation reassigns on missed ack)")
    now = time.time()
    cur = c.execute("UPDATE tasks SET acknowledged_by=?, acknowledged_at=? WHERE id=? AND acknowledged_by IS NULL",
              (actor, now, task_id))
    if cur.rowcount != 1:
        c.rollback()
        raise core.InputError("task acknowledgement raced; retry")
    assigned = None
    try:
        assigned = t["assigned_name"]
    except Exception:
        assigned = None
    core.audit(c, actor, "task_acknowledged", task_id,
               f"{t['kind']} named_clinician={actor} "
               f"assigned={assigned or '-'} "
               f"roster={'yes' if roster_names else 'none_legacy_unproven'}")
    c.commit()
    return {"task_id": task_id, "acknowledged_by": actor,
            "acknowledged_at": now, "kind": t["kind"],
            "assigned_to": assigned,
            "named_roster_ack": bool(roster_names)}

EPISODE_TRANSITIONS = {
    "CREATED": ["CONSENT_PENDING", "ELIGIBILITY_PENDING", "CANCELLED"],
    "CONSENT_PENDING": ["ELIGIBILITY_PENDING", "DECLINED", "ON_HOLD"],
    "ELIGIBILITY_PENDING": ["READY_FOR_CAPTURE", "NOT_ELIGIBLE", "MANUAL_REVIEW"],
    "READY_FOR_CAPTURE": ["CAPTURE_IN_PROGRESS", "CANCELLED"],
    "CAPTURE_IN_PROGRESS": ["QUALITY_REVIEW", "CAPTURE_FAILED"],
    "QUALITY_REVIEW": ["ACCEPTED_FOR_SCREENING", "REPEAT_REQUIRED", "MANUAL_REVIEW", "INVALID"],
    "ACCEPTED_FOR_SCREENING": ["INFERENCE_PENDING"],
    "INFERENCE_PENDING": ["SCREENING_RESULT_AVAILABLE", "INFERENCE_FAILED"],
    "SCREENING_RESULT_AVAILABLE": ["CLINICIAN_REVIEW_PENDING"],
    "CLINICIAN_REVIEW_PENDING": ["CLINICIAN_REVIEWED", "OVERDUE_ESCALATED"],
    "CLINICIAN_REVIEWED": ["REFERRAL_PENDING", "FOLLOW_UP_PENDING", "CLOSED", "FURTHER_TEST_REQUIRED"],
    "REFERRAL_PENDING": ["REFERRAL_SENT", "REFERRAL_FAILED", "REFERRAL_CANCELLED"],
    "FOLLOW_UP_PENDING": ["FOLLOW_UP_COMPLETED", "OVERDUE_ESCALATED", "UNREACHABLE", "DECLINED"],
    "CLOSED": [], "ON_HOLD": ["CONSENT_PENDING"], "CANCELLED": [], "DECLINED": [],
    "NOT_ELIGIBLE": [], "MANUAL_REVIEW": ["READY_FOR_CAPTURE", "NOT_ELIGIBLE"],
    "CAPTURE_FAILED": ["READY_FOR_CAPTURE"], "REPEAT_REQUIRED": ["READY_FOR_CAPTURE"],
    "INVALID": ["READY_FOR_CAPTURE"], "INFERENCE_FAILED": ["INFERENCE_PENDING", "MANUAL_REVIEW"],
    "OVERDUE_ESCALATED": ["CLINICIAN_REVIEWED", "FOLLOW_UP_COMPLETED", "UNREACHABLE"],
    "REFERRAL_SENT": ["FOLLOW_UP_PENDING", "CLOSED"], "REFERRAL_FAILED": ["REFERRAL_PENDING"],
    "REFERRAL_CANCELLED": ["CLOSED"], "FOLLOW_UP_COMPLETED": ["CLOSED"],
    "UNREACHABLE": ["FOLLOW_UP_PENDING", "CLOSED"], "FURTHER_TEST_REQUIRED": ["READY_FOR_CAPTURE"],
}
def episode_transition(current, nxt):
    if not isinstance(current, str) or not isinstance(nxt, str) \
            or nxt not in EPISODE_TRANSITIONS.get(current, []):
        raise core.InputError(f"illegal episode transition {current} -> {nxt}")
    return {"from": current, "to": nxt, "at": time.time()}

def _detail_model_version(detail):
    try:
        return json.loads(detail).get("model_version") if detail else None
    except Exception:
        return None  # corrupt detail must not 500 the timeline

def patient_timeline(patient_id, limit=1000):
    """History that never confuses AI prediction with confirmed diagnosis.
    Every entry is typed: ai_screening | clinician_decision | task | audit."""
    patient_id = core.validate_entity_id(patient_id)
    limit = _int_limit(limit)
    c = core.db(); events = []
    for r in c.execute("SELECT * FROM recordings WHERE patient_id=? ORDER BY created", (patient_id,)):
        d = dict(r)
        held = d.get("band") == "held"
        events.append({"type": "governance_hold" if held else "ai_screening",
                       "at": d.get("created"), "recording_id": d["id"],
                       "band": d.get("band"), "score": d.get("afib_score"),
                       "model_version": _detail_model_version(d.get("detail")),
                       "environment": d.get("environment") or "clinical",
                       "label": ("Held: consent/age incomplete, screening not run" if held
                                 else "Research recording - not a clinical screening result"
                                 if (d.get("environment") or "clinical") != "clinical"
                                 else "AI screening result - NOT a diagnosis")})
    try:
        for r in c.execute("SELECT recording_id,clinician_label,actor,created FROM outcome_history "
                           "WHERE recording_id IN (SELECT id FROM recordings WHERE patient_id=?) "
                           "ORDER BY created", (patient_id,)):
            events.append({"type": "clinician_decision", "at": r["created"],
                           "recording_id": r["recording_id"], "label": r["clinician_label"],
                           "actor": r["actor"], "note": "clinician conclusion, separate from AI output"})
    except Exception:
        pass
    # Corrupt at (text) vs float comparison crashed the sort; unknown
    # time sorts first and stays visible as-is, never invented.
    events.sort(key=lambda e: core.finite_number(e["at"]) or 0)
    limit = _int_limit(limit)
    total = len(events)
    if total > limit:
        events = events[-limit:]  # most recent; truncation never silent
    return {"patient_id": patient_id, "events": events,
            "longitudinal_trend": longitudinal_trend(events),
            "events_total": total, "events_returned": len(events),
            "truncated": total > len(events),
            "rule": "ai_screening entries never overwrite clinician_decision entries"}

def provenance(recording_id, tenant_id="default"):
    tenant_id = core.validate_tenant_id(tenant_id)
    """Model provenance per inference: exact model hashes + locked
    thresholds that produced this band. Verifiable against meta."""
    c = core.db()
    rec = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if not rec: raise ValueError("unknown recording")
    if (rec["tenant_id"] or "default") != tenant_id:
        _deny_cross_tenant(c, "agent", "provenance_access_denied",
                           recording_id, tenant_id,
                           rec["tenant_id"] or "default",
                           ValueError("unknown recording"))
    row = c.execute("SELECT * FROM inference_provenance WHERE recording_id=?",
                    (recording_id,)).fetchone()
    if not row:
        return {"recording_id": recording_id, "provenance": None,
                "note": "recorded before provenance registry; not reconstructed"}
    d = dict(row)
    d["hashes_match_current_models"] = (
        d["quality_model_sha256"] == core.MODELS["quality"].digest and
        d["afib_model_sha256"] == core.MODELS["afib"].digest)
    # Recorded at inference, never today's protocol dressed as history.
    d["thresholds_locked"] = {"quality": d.get("quality_threshold"),
                              "borderline": d.get("borderline_threshold"),
                              "high": d.get("high_threshold")}
    return d

def unresolved_findings(tenant_id="default", now=None, limit=500):
    tenant_id = core.validate_tenant_id(tenant_id); now = core.validate_now(now)
    """Findings not yet clinically closed: high/borderline/unreadable
    without clinician decision, plus open referral/treatment tasks.
    Age in days so nothing silently ages out."""
    now = time.time() if now is None else now  # epoch 0 is a real now
    c = core.db()
    limit = _int_limit(limit)
    base = """FROM recordings r LEFT JOIN outcomes o ON o.recording_id=r.id
        WHERE r.tenant_id=? AND COALESCE(r.environment,'clinical')='clinical' AND r.state NOT IN ('closed_routine','closed_not_afib','in_care')"""
    total = c.execute(f"SELECT COUNT(*) n {base}", (tenant_id,)).fetchone()["n"]
    overdue_total = c.execute(
        f"""SELECT COUNT(*) n {base} AND EXISTS (SELECT 1 FROM tasks t
            WHERE t.recording_id=r.id AND (t.state='open' OR t.state IS NULL
              OR t.state NOT IN ('open','done','cancelled'))
              AND typeof(t.due) IN ('integer','real') AND t.due<?)""",
        (tenant_id, now)).fetchone()["n"]
    rows = c.execute("""SELECT r.id recording_id, r.patient_id, r.band,
        r.afib_score, r.state, r.created, r.site,
        (SELECT COUNT(*) FROM tasks t WHERE t.recording_id=r.id
           AND (t.state='open' OR t.state IS NULL
                OR t.state NOT IN ('open','done','cancelled'))) open_tasks,
        (SELECT MIN(t.due) FROM tasks t WHERE t.recording_id=r.id
           AND (t.state='open' OR t.state IS NULL
                OR t.state NOT IN ('open','done','cancelled'))
           AND typeof(t.due) IN ('integer','real')) earliest_due
        FROM recordings r LEFT JOIN outcomes o ON o.recording_id=r.id
        WHERE r.tenant_id=? AND COALESCE(r.environment,'clinical')='clinical' AND r.state NOT IN ('closed_routine','closed_not_afib','in_care')
        ORDER BY r.created LIMIT ?""", (tenant_id, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        # Corrupt created (text/NULL) previously crashed this view and
        # facility_metrics with it; age is unknown (None, flagged),
        # never fabricated, and the finding stays listed.
        created = core.finite_number(d["created"])
        d["age_days"] = round((now - created) / 86400, 2) \
            if created is not None else None
        d["created_corrupt"] = created is None
        due = core.finite_number(d["earliest_due"])
        d["overdue"] = bool(due is not None and due < now)
        out.append(d)
    return {"tenant": tenant_id, "unresolved": out, "count": total,
            "returned": len(out), "truncated": total > len(out),
            "overdue_count": overdue_total}

def disagreement_report(tenant_id="default"):
    tenant_id = core.validate_tenant_id(tenant_id)
    """Clinician vs AI band: disagreement is signal, never hidden.
    high+not_afib and low+afib_confirmed counted with denominators."""
    c = core.db()
    rows = c.execute("""SELECT r.band, o.clinician_label, COUNT(*) n
        FROM recordings r JOIN outcomes o ON o.recording_id=r.id
        WHERE r.tenant_id=? AND COALESCE(r.environment,'clinical')='clinical'
        GROUP BY r.band, o.clinician_label""", (tenant_id,)).fetchall()
    matrix = {}; corrupt = 0
    for r in rows:
        if r["clinician_label"] not in core.CLINICIAN_LABELS:
            corrupt += r["n"]; continue
        matrix.setdefault(r["band"], {})[r["clinician_label"]] = r["n"]
    def rate(band, label):
        sel = matrix.get(band, {}); n = sum(sel.values())
        return {"n_decided": n, label: sel.get(label, 0),
                "rate": round(sel.get(label, 0)/n, 3) if n else None}
    return {"matrix": matrix, "corrupt_outcomes_excluded": corrupt,
            "high_band_rejected_by_clinician": rate("high", "not_afib"),
            "low_band_confirmed_afib": rate("low", "afib_confirmed"),
            "note": "decided cases only; verification bias possible; AI band never overwrites clinician label"}

REFERRAL_TRANSITIONS = {
    "pending": ["sent", "cancelled"],
    "sent": ["acknowledged", "failed", "cancelled"],
    "acknowledged": ["appointment_booked", "failed"],
    "appointment_booked": ["attended", "missed", "cancelled"],
    "missed": ["appointment_booked", "unreachable", "cancelled"],
    "failed": ["pending", "cancelled"],
    "unreachable": ["pending", "cancelled"],
    "attended": ["completed"],
    "completed": [], "cancelled": [],
}
# Every non-terminal state is an active referral: the single-active
# guard previously covered only pending/sent, so once a referral was
# acknowledged/booked a second active referral could be created for
# the same recording (verified live) - two clinics chasing one patient.
ACTIVE_REFERRAL_STATES = ("pending", "sent", "acknowledged",
    "appointment_booked", "missed", "failed", "unreachable", "attended")
def _referrals_ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS referrals(id TEXT PRIMARY KEY,
        recording_id TEXT, patient_id TEXT, tenant_id TEXT, destination TEXT,
        state TEXT, due REAL, created REAL, updated REAL, history TEXT)""")
    try:
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS referrals_one_active_v2 "
                  "ON referrals(recording_id) WHERE state IN "
                  "('pending','sent','acknowledged','appointment_booked',"
                  "'missed','failed','unreachable','attended')")
    except Exception:
        pass  # legacy duplicate active referrals: integrity verifier flags them
def create_referral(recording_id, destination, due_days=7, tenant_id="default"):
    """Referral only after clinician confirmation; destination explicit.
    BEGIN IMMEDIATE serialises check-then-insert: concurrent creators
    must not both pass the single-active guard (flaky 2026-12-31)."""
    import uuid as _uuid
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db(); _referrals_ensure(c); c.commit()
    c.execute("BEGIN IMMEDIATE")
    try:
        rec = c.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
        if not rec: raise ValueError("unknown recording")
        if (rec["tenant_id"] or "default") != tenant_id:
            _deny_cross_tenant(c, "agent", "referral_cross_tenant_denied",
                               recording_id, tenant_id,
                               rec["tenant_id"] or "default",
                               ValueError("unknown recording"))
        core.recording_tenant(c, rec)  # patient stamp must agree too
        core.recording_patient(c, rec)  # linked patient copies must agree
        core.recording_provenance(c, rec)  # model/lead copies must agree
        if core.attributable_outcome(c, recording_id) != "afib_confirmed":
            raise core.InputError("referral requires clinician-confirmed AFib")
        if core.recording_environment(rec) != "clinical":
            raise core.InputError("research/development recordings cannot be referred")
        core.clean_text(destination, "destination", 200)
        if not destination or not destination.strip(): raise core.InputError("destination required, not invented")
        if isinstance(due_days, bool) or not isinstance(due_days, int) or not (1 <= due_days <= 90):
            raise core.InputError("due_days must be an integer 1-90")
        # Unknown/corrupt state is not terminal: an allowlist guard let a
        # 'weird_state' referral coexist with a second active referral
        # (verified live). Block on anything not completed/cancelled,
        # matching the integrity verifier's duplicate definition.
        # A referral forged to a terminal state in the row alone
        # (history/audit still pending) is not terminal: it blocks
        # a second pathway until integrity review (verified live).
        for _existing in c.execute(
                "SELECT * FROM referrals WHERE recording_id=?",
                (recording_id,)).fetchall():
            if _existing["state"] not in core.REFERRAL_TERMINAL \
                    or core.referral_corrupt(c, _existing):
                raise core.InputError(
                    "active referral already exists for this recording")
        rid = _uuid.uuid4().hex[:12]; now = time.time()
        hist = [{"state": "pending", "at": now}]
        due = now + due_days*86400
        c.execute("INSERT INTO referrals(id,recording_id,patient_id,tenant_id,destination,state,due,created,updated,history) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (rid, recording_id, rec["patient_id"], tenant_id, destination,
                   "pending", due, now, now, json.dumps(hist)))
        import hashlib as _hashlib
        core.audit(c, "agent", "referral_created", rid,
                   f"due={due:.0f} dest_sha256="
                   + _hashlib.sha256(destination.encode()).hexdigest()[:16])
        c.commit()
    except Exception:
        c.rollback(); raise
    return {"referral_id": rid, "state": "pending", "due": now + due_days*86400}
def referral_transition(referral_id, nxt, actor, tenant_id="default"):
    core.require_actor(actor)
    tenant_id = core.validate_tenant_id(tenant_id)
    # BEGIN IMMEDIATE: concurrent transitions must not both pass the
    # state guard and fork history (e.g. sent + cancelled both landing).
    c = core.db(); _referrals_ensure(c); c.commit()
    c.execute("BEGIN IMMEDIATE")
    try:
        r = c.execute("SELECT * FROM referrals WHERE id=?", (referral_id,)).fetchone()
        if not r: raise ValueError("unknown referral")
        if (r["tenant_id"] or "default") != tenant_id:
            _deny_cross_tenant(c, actor,
                               "referral_transition_cross_tenant_denied",
                               referral_id, tenant_id,
                               r["tenant_id"] or "default",
                               ValueError("unknown referral"))
        _rec = c.execute("SELECT * FROM recordings WHERE id=?",
                         (r["recording_id"],)).fetchone()
        if _rec is not None:
            # A referral whose patient link disagrees with its
            # recording must not be sent/booked for the wrong patient.
            core.recording_patient(c, _rec)
            core.recording_provenance(c, _rec)
        if core.referral_corrupt(c, r):
            raise core.InputError(
                "referral copies disagree (row vs history/audit); "
                "transition refused, integrity review required")
        if nxt not in REFERRAL_TRANSITIONS.get(r["state"], []):
            raise core.InputError(f"illegal referral transition {r['state']} -> {nxt}")
        try:
            hist = json.loads(r["history"])
        except (ValueError, TypeError):
            hist = None
        if not isinstance(hist, list) or not all(
                isinstance(h, dict) for h in hist):
            # Corrupt history must not crash raw or be silently
            # overwritten: the transition trail is the evidence.
            raise core.InputError(
                "referral history corrupt; transition refused, state unchanged")
        hist = hist + [{"state": nxt, "at": time.time(), "actor": actor}]
        c.execute("UPDATE referrals SET state=?, updated=?, history=? WHERE id=?",
                  (nxt, time.time(), json.dumps(hist), referral_id))
        core.audit(c, actor, "referral_" + nxt, referral_id, ""); c.commit()
    except Exception:
        c.rollback(); raise
    return {"referral_id": referral_id, "state": nxt, "history": hist}
def referral_overdue(tenant_id="default", now=None):
    tenant_id = core.validate_tenant_id(tenant_id); now = core.validate_now(now)
    now = time.time() if now is None else now; c = core.db(); _referrals_ensure(c)
    # Text/NULL due never satisfies due<now in SQLite (text sorts above
    # numbers), so a corrupt-due referral silently never appeared
    # overdue - the referral pathway aged invisibly (verified live).
    # Surface it flagged, claiming no overdue age, after readable rows.
    # All states: a referral forged to 'completed' in the row alone
    # must surface here flagged, not vanish from tracking.
    rows = c.execute("SELECT * FROM referrals WHERE tenant_id=?",
                     (tenant_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r); due = core.finite_number(d["due"])
        d["due_corrupt"] = due is None
        d["state_corrupt"] = d["state"] not in REFERRAL_TRANSITIONS
        d["referral_corrupt"] = core.referral_corrupt(c, r)
        if d["state"] in core.REFERRAL_TERMINAL \
                and not d["referral_corrupt"]:
            continue
        if due is None:
            d["due"] = None; d["overdue"] = False
            out.append(d)
        elif due < now or d["referral_corrupt"]:
            d["due"] = due; d["overdue"] = due < now
            out.append(d)
    out.sort(key=lambda d: (not d["referral_corrupt"],
                            d["due_corrupt"], d["due"] or 0))
    return out

def facility_metrics(tenant_id="default", now=None):
    tenant_id = core.validate_tenant_id(tenant_id); now = core.validate_now(now)
    """Operational truth per facility/site: denominators always shown."""
    now = time.time() if now is None else now; c = core.db()
    def q(sql, *a): return [dict(r) for r in c.execute(sql, a)]
    sites = q("""SELECT COALESCE(site,'unknown') site, COUNT(*) recordings,
        SUM(band='unreadable') unreadable, SUM(band='high') high,
        SUM(band='borderline') borderline, SUM(band='low') low
        FROM recordings WHERE tenant_id=? AND COALESCE(environment,'clinical')='clinical' GROUP BY site""", tenant_id)
    for s in sites:
        s["coverage"] = round(1 - (s["unreadable"] or 0)/s["recordings"], 3) if s["recordings"] else None
    return {"tenant": tenant_id, "environment": "clinical", "by_site": sites,
            "open_tasks": q("""SELECT kind, COUNT(*) n, SUM(due<?) overdue FROM tasks
                WHERE tenant_id=? AND state='open' GROUP BY kind""", now, tenant_id),
            "decisions": q("""SELECT o.clinician_label, COUNT(*) n FROM outcomes o
                JOIN recordings r ON r.id=o.recording_id WHERE r.tenant_id=?
                AND COALESCE(r.environment,'clinical')='clinical'
                GROUP BY o.clinician_label""", tenant_id),
            "unresolved": unresolved_findings(tenant_id, now)["count"],
            "note": "counts from real records only; no rates without denominators"}

def queue_notification(patient_id, template, channel="sms", tenant_id="default", **vars):
    """Notification outbox: minimum-disclosure template rendered and
    queued. No provider configured = stays queued, never fake-sent."""
    import uuid as _uuid
    from .interop import render_message
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    c.execute("""CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,
        patient_id TEXT, tenant_id TEXT, channel TEXT, template TEXT,
        body TEXT, state TEXT, created REAL, updated REAL)""")
    p = c.execute("SELECT name, tenant_id, consent_status, consent_version FROM patients WHERE id=?", (patient_id,)).fetchone()
    if not p: raise ValueError("unknown patient")
    if (p["tenant_id"] or "default") != tenant_id:
        # Tenant BEFORE consent/deleted checks: consent state of
        # another clinic's patient must never leak (oracle).
        _deny_cross_tenant(c, "agent",
                           "notification_cross_tenant_denied",
                           patient_id, tenant_id,
                           p["tenant_id"] or "default",
                           ValueError("unknown patient"))
    if p["name"] == "[deleted]":
        raise core.InputError("patient data deleted: notification not authorised")
    if core.consent_corrupt(c, patient_id, p["consent_status"] or "unknown",
                            p["consent_version"]):
        # Forged granted row, audit still says withdrawn: outreach
        # must not queue on unprovable consent (2026-12-31).
        raise core.InputError("consent record copies disagree; "
                              "notification not authorised pending "
                              "integrity review")
    if core.patient_identity_corrupt(c, patient_id):
        # Forged name/phone row: outreach would disclose to a
        # wrong recipient (verified live 2026-12-31).
        raise core.InputError("patient identity copies disagree; "
                              "notification not authorised pending "
                              "integrity review")
    if core.patient_tenant_corrupt(c, patient_id):
        raise core.InputError("patient tenant copies disagree; "
                              "notification not authorised pending "
                              "integrity review")
    if (p["consent_status"] or "unknown") != "granted":
        # Never echo the consent status back to the caller.
        raise core.InputError("notification requires granted consent")
    for _k, _v in vars.items():
        core.clean_text(_v, f"template var {_k}", 200)
    msg = render_message(template, channel=channel, **vars)
    nid = _uuid.uuid4().hex[:12]; now = time.time()
    c.execute("INSERT INTO notifications(id,patient_id,tenant_id,channel,template,body,state,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
              (nid, patient_id, tenant_id, channel, template, msg["body"],
               "queued_no_provider", now, now))
    core.audit(c, "agent", "notification_queued", nid, template); c.commit()
    return {"notification_id": nid, "state": "queued_no_provider",
            "body": msg["body"],
            "note": "no SMS/WhatsApp provider configured; not sent"}

def classify_acquisition(samples, fs, band=None):
    """Distinct failure conditions, distinct workflow responses.
    unsupported_format / incomplete / unreadable / ambiguous / valid."""
    import numpy as _np
    if type(fs) not in (int, float) or not (50 <= fs <= 2000):
        return {"class": "unsupported_format", "action": "reject: unsupported sampling rate",
                "score_allowed": False}
    # Bool is not a numeric ECG sample (mirrors core.validate_recording);
    # numpy would otherwise silently coerce True/False to 1.0/0.0.
    if (isinstance(samples, (list, tuple))
            and any(isinstance(v, bool) for v in samples)) or (
            hasattr(samples, "dtype") and samples.dtype == bool):
        return {"class": "unsupported_format",
                "action": "reject: boolean samples are not numeric ECG",
                "score_allowed": False}
    try:
        x = _np.asarray(samples, dtype=float)
    except (TypeError, ValueError):
        return {"class": "unsupported_format", "action": "reject: non-numeric samples",
                "score_allowed": False}
    if x.ndim != 1:
        return {"class": "unsupported_format", "action": "reject: not single-lead 1-D",
                "score_allowed": False}
    if len(x) < fs * 5:
        return {"class": "incomplete", "action": "re-record: under 5 seconds",
                "score_allowed": False}
    if not _np.all(_np.isfinite(x)) or _np.std(x) == 0:
        return {"class": "unreadable", "action": "re-record: flat or non-finite signal",
                "score_allowed": False}
    clipping = float(_np.mean(_np.abs(x) >= 0.999 * _np.max(_np.abs(x)))) if len(x) else 0
    meta = {"fs": fs, "duration_s": round(len(x)/fs, 1), "clipping_frac": round(clipping, 4),
            "validated_fs_envelope": 200 <= fs <= 500}
    if not meta["validated_fs_envelope"]:
        return {"class": "unsupported_format",
                "action": "re-record on supported device: fs outside validated 200-500 Hz envelope, not scored",
                "score_allowed": False, **meta}
    if band == "unreadable":
        return {"class": "unreadable", "action": "re-record: quality gate rejected",
                "score_allowed": False, **meta}
    if band == "borderline":
        return {"class": "ambiguous", "action": "clinician review + repeat protocol",
                "score_allowed": True, **meta}
    if band == "held":
        return {"class": "ambiguous",
                "action": "governance hold: resolve consent/eligibility, not scored",
                "score_allowed": False, **meta}
    if band not in (None, "low", "high"):
        # Unknown/non-string band must fail safe, never fall through to
        # valid: a typo'd "unreadable" would otherwise allow scoring.
        return {"class": "ambiguous",
                "action": "clinician review: unknown screening band, not scored",
                "score_allowed": False, **meta}
    return {"class": "valid", "action": "screening band applies",
            "score_allowed": True, **meta}

def notification_failed(notification_id, error, actor="system"):
    """Failed delivery never closes clinical work. Retry-bounded, then
    escalates visibly; linked open tasks stay open."""
    core.require_actor(actor)
    core.clean_text(error, "error", 500)
    if not isinstance(error, str) or not error.strip():
        raise core.InputError("error required for notification failure")
    c = core.db()
    c.execute("""CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,
        patient_id TEXT, tenant_id TEXT, channel TEXT, template TEXT,
        body TEXT, state TEXT, created REAL, updated REAL)""")
    cols = {r[1] for r in c.execute("PRAGMA table_info(notifications)")}
    if "attempts" not in cols:
        try:
            c.execute("ALTER TABLE notifications ADD COLUMN attempts INT DEFAULT 0")
        except Exception as e:
            if "duplicate column" not in str(e): raise
    c.commit(); c.execute("BEGIN IMMEDIATE")
    n = c.execute("SELECT * FROM notifications WHERE id=?", (notification_id,)).fetchone()
    if not n:
        c.rollback(); raise ValueError("unknown notification")
    if n["state"] not in core.NOTIFICATION_STATES:
        # Unknown state previously resurrected to retry-pending on a
        # late failure report, reviving outreach nobody can account
        # for. Fail closed for integrity review; never guess.
        c.rollback()
        raise core.InputError(
            f"notification state {n['state']!r} is not a known state; "
            "integrity review required, not retried")
    if n["state"] in core.NOTIFICATION_TERMINAL:
        # terminal: late/duplicate failure reports must not resurrect
        c.rollback()
        return {"notification_id": notification_id, "state": n["state"],
                "attempts": core.sane_attempts(n["attempts"]),
                "idempotent_replay": True,
                "note": "terminal notification state unchanged"}
    # Corrupt/negative attempt history escalates visibly instead of
    # crashing ('x' + 1) or extending the retry bound (negative).
    base = core.sane_attempts(n["attempts"])
    attempts = 3 if base is None else base + 1
    state = "failed_escalated" if attempts >= 3 else "failed_retry_pending"
    c.execute("UPDATE notifications SET state=?, attempts=?, updated=? WHERE id=?",
              (state, attempts, time.time(), notification_id))
    core.audit(c, actor, "notification_failed", notification_id, f"{state}: {error}"[:200])
    c.commit()
    open_tasks = c.execute("SELECT COUNT(*) n FROM tasks WHERE patient_id=? AND state='open'",
                           (n["patient_id"],)).fetchone()["n"]
    return {"notification_id": notification_id, "state": state, "attempts": attempts,
            "open_tasks_unchanged": open_tasks,
            "note": "clinical tasks are not closed by notification failure"}
