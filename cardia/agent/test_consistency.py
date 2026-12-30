"""Consistency audit tests: one source for clinical numbers.
Scans code/docs/UI for contradictory thresholds, schedules, CHA naming,
and active-vs-historical metric mixing. Real files only."""
import json, os, re
from .protocol import DEFAULT_PROTOCOL, PROTOCOL_VERSION
from .reasoning import cha2ds2_va
from .pipeline import referral_letter

BASE = os.path.join(os.path.dirname(__file__), "..")
def read(p): return open(os.path.join(BASE, p)).read()
SURFACES = ["agent/core.py", "agent/clinical.py", "agent/reasoning.py",
            "agent/pipeline.py", "agent/protocol.py", "agent/README.md",
            "ARCHITECTURE.md", "cardia-standalone.html",
            "static/clinician.html"] + \
           [f"docs/{f}" for f in os.listdir(os.path.join(BASE, "docs"))
            if f.endswith(".md")]

def test_locked_thresholds_match_meta_and_protocol():
    meta = json.load(open(os.path.join(BASE, "data/model_v2_meta.json")))
    t = DEFAULT_PROTOCOL["thresholds_locked"]
    assert (meta["quality_reject_t"], meta["afib_borderline_t"],
            meta["afib_high_t"]) == (t["quality"], t["borderline"], t["high"]) \
        == (0.05, 0.05, 0.15)

def test_no_stale_hr_escalation_threshold():
    for p in SURFACES:
        s = read(p)
        assert "HR>150" not in s and "hr > 150" not in s, p
    assert DEFAULT_PROTOCOL["urgent_hr_bpm"] == [40, 130]
    # rendered from protocol single source, not a hardcoded copy
    from agent.reasoning import reason as _reason
    assert "HR>130 or <40" in _reason(None, {"band": "low"}, None)["red_flags"]
    assert "HR>130" not in read("agent/reasoning.py")
    # narrower low-band gate is distinct and named as such
    assert DEFAULT_PROTOCOL["low_band_safety_hr_bpm"] == [50, 110]

def test_repeat_schedule_single_source():
    assert DEFAULT_PROTOCOL["repeat_days_borderline"] == [2, 4]
    for p in SURFACES:
        s = read(p)
        assert "within 7 days" not in s, p
        assert "for d in (2, 4)" not in s, f"hardcoded repeat in {p}"
    assert "day +2 and day +4" in read("cardia-standalone.html")

def test_cha_va_incomplete_never_zero_and_sex_not_missing():
    out = cha2ds2_va(70, None, {"hypertension": True, "diabetes": False,
        "heart_failure": False, "prior_stroke": False, "vascular": False})
    assert out["status"] == "calculated" and out["score"] == 2
    assert "sex" not in out["missing_inputs"]
    inc = cha2ds2_va(None, None, {})
    assert inc["status"] == "incomplete" and inc["score"] is None
    letter = referral_letter({"name": "T", "age": None},
        {"band": "high", "afib_score": 0.9, "reasoning":
         {"assessment": "a", "stroke_risk": inc, "red_flags": "r"}})
    assert "CHA2DS2-VA" in letter and "INCOMPLETE" in letter
    assert "CHA2DS2-VASc" not in letter
    assert not any("CHA2DS2" in l and "None" in l for l in letter.splitlines())
    for p in SURFACES:
        assert "CHA2DS2-VASc" not in read(p), p

def test_active_vs_historical_metrics_labelled():
    page = read("cardia-standalone.html")
    assert "cardia-v1-logistic-standalone" in page
    assert "does <b>not</b> run on this page" in page
    assert "0.20" in page and "0.50" in page
    card = read("docs/model-card-and-validation-report.md")
    assert "cardia-v2-onnx-3583d4962b34" in card
    assert "do NOT validate v1" in card

def test_afdb_numbers_agree_with_denominators():
    for p in ["agent/README.md", "docs/model-card-and-validation-report.md"]:
        s = read(p)
        assert "89.9%" in s and "8.1%" in s and "889" in s and "972" in s, p
        assert "864 windows" not in s and "6.6% high" not in s, p

def test_protocol_version_consistent():
    assert DEFAULT_PROTOCOL["version"] == PROTOCOL_VERSION == "0.1-draft"
    from agent.reasoning import reason as _reason
    assert "protocol 0.1-draft" in _reason(None, {"band": "low"}, None)["red_flags"]

def test_clinician_ui_escapes_queue_fields():
    html = open("static/clinician.html").read()
    assert "const esc=" in html
    for field in ("patient_name", "detail", "band", "kind", "recording_id"):
        assert f"${{t.{field}" not in html, f"unescaped {field} in clinician UI"

def test_cha_and_differential_defensive_unknowns():
    # non-boolean risk / invalid age = missing, never counted
    out = cha2ds2_va("70", None, {"hypertension": "yes", "diabetes": False,
        "heart_failure": False, "prior_stroke": False, "vascular": False})
    assert out["status"] == "incomplete" and out["score"] is None
    assert "age" in out["missing_inputs"]
    assert "hypertension" in out["missing_inputs"]
    from agent.reasoning import differential
    d = differential({"rr_cv": None, "heart_rate_bpm": None}, "low")
    assert d and d[0]["condition"]
