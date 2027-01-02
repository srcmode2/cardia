"""Clinician case view: the deterministic reasoning layer applied to one stored recording.

READ-ONLY. It never changes a band, score, alert, task or decision.

How it works
- Loads the recording, patient and hash-checked stored waveform.
- Recomputes rhythm features with the same steps as analyze(): validate, then
  rhythm_features. The stored waveform is float32, so the recomputed heart rate
  is compared with the stored heart rate first. If they disagree beyond 1 bpm,
  the reasoning is withheld and the mismatch is shown, rather than presenting
  evidence that cannot be verified.
- Passes the result to agent.reasoning.reason(), which is deterministic and
  makes no diagnosis.

Enabled only when CARDIA_CASE_VIEW=1. Turning it on for clinical use is a
clinical-governance decision (see docs/project/roadmap-2027.md).
"""
import json, os

import numpy as np

from engine2 import rhythm_features
from . import core, clinical
from .reasoning import reason

HR_TOLERANCE_BPM = 1.0


def enabled():
    return os.environ.get("CARDIA_CASE_VIEW") == "1"


def _json_or(value, default):
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def build_case(recording_id, tenant_id="default"):
    c = core.db()
    rec = c.execute("SELECT * FROM recordings WHERE id=?", (recording_id,)).fetchone()
    if rec is None or (rec["tenant_id"] or "default") != tenant_id:
        raise ValueError("no such recording")
    pat = c.execute("SELECT * FROM patients WHERE id=?", (rec["patient_id"],)).fetchone()
    patient = {"age": pat["age"] if pat else None,
               "sex": pat["sex"] if pat else None,
               "risk": _json_or(pat["risk"] if pat else None, {})}
    analysis = {"band": rec["band"], "afib_score": rec["afib_score"],
                "quality_score": rec["quality_score"],
                "symptoms": _json_or(rec["symptoms"] if "symptoms" in rec.keys() else None, None)}

    rhy, check = None, {"performed": False}
    if rec["band"] not in ("held", "unreadable"):
        wf = core.get_waveform(recording_id)  # hash-checked; raises on integrity failure
        x = core.validate_recording(np.asarray(wf["samples"], dtype=float), wf["fs"])
        rhy_full = rhythm_features(x, wf["fs"])
        if rhy_full is not None:
            rhy = {k: v for k, v in rhy_full.items() if not k.startswith("_")}
        recomputed = None if rhy is None else rhy.get("heart_rate_bpm")
        stored = rec["hr"]
        match = (recomputed is not None and stored is not None
                 and abs(float(recomputed) - float(stored)) <= HR_TOLERANCE_BPM)
        check = {"performed": True, "stored_hr_bpm": stored,
                 "recomputed_hr_bpm": recomputed, "tolerance_bpm": HR_TOLERANCE_BPM,
                 "match": bool(match)}

    if check["performed"] and not check["match"]:
        return {"recording_id": recording_id, "band": rec["band"], "display_only": True,
                "reasoning": None, "recompute_check": check,
                "withheld": "Stored and recomputed heart rate disagree. Evidence cannot be "
                            "verified, so the reasoning is not shown. Escalate to integrity review."}

    history = clinical.patient_timeline(rec["patient_id"])
    out = reason(patient, analysis, rhy, history=history)
    return {"recording_id": recording_id, "band": rec["band"], "display_only": True,
            "reasoning": out, "recompute_check": check, "withheld": None}
