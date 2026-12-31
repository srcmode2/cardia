"""Clinical protocol engine + rhythm-characteristic flags.
Protocol rules are versioned config approved by a named clinician;
the agent applies them, never invents them. Rhythm flags are
descriptive observations, not diagnoses."""
import json, math, time

PROTOCOL_VERSION = "0.1-draft"
PREPROCESSING_VERSION = "engine2-sqi-rhythm-v2"
ENVIRONMENTS = ("clinical", "research", "development")

DEFAULT_PROTOCOL = {
    "version": "0.1-draft", "approved_by": None, "effective": None,
    "status": "DRAFT - requires named clinical owner approval",
    "eligibility": {"min_age": 18, "exclude_known_afib": True, "exclude_pacemaker": True},
    "supported_fs_hz": [200, 500], "fs_outside_envelope": "unreadable_no_score_rerecord_supported_device", "min_duration_s": 10,
    "urgent_hr_bpm": [40, 130], "repeat_days_borderline": [2, 4],
    # distinct, narrower gate: low band must not auto-close outside this
    "low_band_safety_hr_bpm": [50, 110], "wide_qrs_s": 0.12,
    "review_sla_hours": {"high": 24, "borderline": 72, "urgent": 4},
    # Acknowledgement SLA: CANDIDATE values for silent-mode
    # measurement only. UNAPPROVED pending a named clinical owner
    # (docs/clinical-owner-approval-pack.md Rule 8); not operational
    # clinical rules until signed. 30-day silent-mode log must prove
    # the sequence before any SLA is claimed as met in service.
    "ack_sla": {"status": "UNAPPROVED - pending named clinical owner",
                "approved_by": None,
                "candidate_minutes": {"urgent": 30, "high": 240},
                "silent_mode_evidence_days": 30},
    "referral_days": 7, "treatment_check_days": 30,
    "inconclusive_rerecord_days": 3, "repeated_unreadable_threshold": 2,
    "low_band_audit_every": 20, "low_band_audit_due_days": 14,
    "thresholds_locked": {"quality": 0.05, "borderline": 0.05, "high": 0.15},
    # MIT-BIH external finding 2026-12-31: lead placement changes coverage
    # (V5 unreadable 10.0% vs MLII 3.7%). Lead is recorded + validated on
    # every ingest; unvalidated leads never auto-close a low band.
    "lead_configurations": "see LEAD_CONFIGURATIONS registry below",
    "unvalidated_lead_action": "clinician_review_no_auto_close",
}

# canonical lead -> (validation status, evidence note). Statuses are
# evidence labels, not approvals: protocol itself is still DRAFT.
LEAD_CONFIGURATIONS = {
    "lead_i": ("validated_training",
               "CinC 2017 single-lead configuration the models were trained/validated on"),
    "mlii": ("external_evaluated",
             "MIT-BIH Arrhythmia channel 0 in 45/48 records; unreadable 3.7% (external test 2026-12-31)"),
    "v5": ("external_evaluated_coverage_warning",
           "MIT-BIH records 102/104/114 only (180 windows); unreadable 10.0% vs MLII 3.7%"),
    "lead_ii": ("known_unvalidated", "no Cardia validation data for this lead"),
    "lead_iii": ("known_unvalidated", "no Cardia validation data for this lead"),
    "avr": ("known_unvalidated", "no Cardia validation data for this lead"),
    "avl": ("known_unvalidated", "no Cardia validation data for this lead"),
    "avf": ("known_unvalidated", "no Cardia validation data for this lead"),
    "v1": ("known_unvalidated", "no Cardia validation data for this lead"),
    "v2": ("known_unvalidated", "no Cardia validation data for this lead"),
    "v3": ("known_unvalidated", "no Cardia validation data for this lead"),
    "v4": ("known_unvalidated", "no Cardia validation data for this lead"),
    "v6": ("known_unvalidated", "no Cardia validation data for this lead"),
    "unknown": ("not_recorded",
                "lead not supplied at ingest; recorded as unknown, never assumed lead_i"),
}
_LEAD_ALIASES = {
    "i": "lead_i", "lead1": "lead_i", "lead_1": "lead_i", "limb_i": "lead_i",
    "handheld_lead_i": "lead_i", "alivecor_lead_i": "lead_i",
    "ii": "lead_ii", "lead2": "lead_ii", "lead_2": "lead_ii",
    "iii": "lead_iii", "lead3": "lead_iii", "lead_3": "lead_iii",
    "ml_ii": "mlii", "modified_lead_ii": "mlii", "modified_ii": "mlii",
    "": "unknown", "none": "unknown", "not_recorded": "unknown",
}
# Leads whose score may be shown but must not auto-close / pass silently.
# not_recorded included (hostile robustness 2026-12-31): a missing
# lead auto-closed low/closed_routine while a declared unvalidated
# lead routed to clinician review -- less information must never
# be treated as more validated. Unknown is never assumed lead_i.
LEAD_REVIEW_STATUSES = ("external_evaluated_coverage_warning",
                        "known_unvalidated", "not_recorded")

def normalize_lead_config(value):
    """Validate a caller-supplied lead configuration.
    Returns (canonical, status, note). Raises ValueError on an
    unrecognised lead string: a typo'd lead must fail loudly at ingest,
    not be silently stored as if validated. None -> unknown/not_recorded
    (legacy callers), recorded honestly rather than assumed."""
    if value is None:
        canonical = "unknown"
    elif not isinstance(value, str) or len(value) > 32:
        raise ValueError("lead_config must be a short string, e.g. 'lead_i', 'MLII', 'V5'")
    else:
        key = value.strip().lower().replace(" ", "_").replace("-", "_")
        canonical = _LEAD_ALIASES.get(key, key)
        if canonical not in LEAD_CONFIGURATIONS:
            raise ValueError(
                f"unrecognised lead_config {value!r}; known leads: "
                + ", ".join(sorted(LEAD_CONFIGURATIONS)))
    status, note = LEAD_CONFIGURATIONS[canonical]
    return canonical, status, note

def rhythm_flags(rhy, band):
    """Descriptive layer between screening and clinician interpretation."""
    if not isinstance(rhy, dict) or not rhy: return []
    def _f(k):
        v = rhy.get(k, 0)
        return float(v) if type(v) in (int, float) and math.isfinite(v) else 0.0
    sl, ac1 = _f("short_long_frac"), _f("rr_autocorr1")
    hr, qrs, cv = _f("heart_rate_bpm"), _f("qrs_width_s"), _f("rr_cv")
    flags = []
    if sl >= 0.08 and ac1 <= -0.15:
        flags.append({"flag": "ectopy_pattern_observed",
                      "evidence": f"short-long {sl:.2f}, autocorr {ac1:.2f}",
                      "note": "descriptive only; clinician interpretation required"})
    if hr > 110 and qrs > 0.03:
        flags.append({"flag": "fast_wide_complex_observed",
                      "evidence": f"HR {hr:.0f}, QRS width proxy {qrs*1000:.0f}ms",
                      "note": "descriptive only"})
    if cv >= 0.15 and abs(ac1) < 0.15:
        flags.append({"flag": "irregularly_irregular_pattern",
                      "evidence": f"rr_cv {cv:.2f}, autocorr {ac1:.2f}",
                      "note": "AF-compatible pattern; not a diagnosis"})
    if ac1 >= 0.3:
        flags.append({"flag": "structured_rr_variation",
                      "evidence": f"autocorr {ac1:.2f}",
                      "note": "sinus arrhythmia pattern possible; descriptive only"})
    return flags
