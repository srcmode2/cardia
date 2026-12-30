"""Clinical protocol engine + rhythm-characteristic flags.
Protocol rules are versioned config approved by a named clinician;
the agent applies them, never invents them. Rhythm flags are
descriptive observations, not diagnoses."""
import json, time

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
    "referral_days": 7, "treatment_check_days": 30,
    "inconclusive_rerecord_days": 3, "repeated_unreadable_threshold": 2,
    "low_band_audit_every": 20, "low_band_audit_due_days": 14,
    "thresholds_locked": {"quality": 0.05, "borderline": 0.05, "high": 0.15},
}

def rhythm_flags(rhy, band):
    """Descriptive layer between screening and clinician interpretation."""
    if not rhy: return []
    flags = []
    if rhy.get("short_long_frac", 0) >= 0.08 and rhy.get("rr_autocorr1", 0) <= -0.15:
        flags.append({"flag": "ectopy_pattern_observed",
                      "evidence": f"short-long {rhy['short_long_frac']:.2f}, autocorr {rhy['rr_autocorr1']:.2f}",
                      "note": "descriptive only; clinician interpretation required"})
    if rhy.get("heart_rate_bpm", 0) > 110 and rhy.get("qrs_width_s", 0) > 0.03:
        flags.append({"flag": "fast_wide_complex_observed",
                      "evidence": f"HR {rhy['heart_rate_bpm']:.0f}, QRS width proxy {rhy['qrs_width_s']*1000:.0f}ms",
                      "note": "descriptive only"})
    if rhy.get("rr_cv", 0) >= 0.15 and abs(rhy.get("rr_autocorr1", 0)) < 0.15:
        flags.append({"flag": "irregularly_irregular_pattern",
                      "evidence": f"rr_cv {rhy['rr_cv']:.2f}, autocorr {rhy['rr_autocorr1']:.2f}",
                      "note": "AF-compatible pattern; not a diagnosis"})
    if rhy.get("rr_autocorr1", 0) >= 0.3:
        flags.append({"flag": "structured_rr_variation",
                      "evidence": f"autocorr {rhy['rr_autocorr1']:.2f}",
                      "note": "sinus arrhythmia pattern possible; descriptive only"})
    return flags
