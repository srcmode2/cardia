"""Doctor-reasoning layer tests. Real CinC2017 traces through ingest;
feature-dict unit cases only where no labelled real trace is bundled
(flutter/sinus-tach pattern logic), labelled as such."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from scipy.io import loadmat
from agent import core, clinical
from agent.reasoning import reason, differential, longitudinal_trend

def load(name):
    return loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float).tolist()

@pytest.fixture()
def pid():
    return core.add_patient("Reasoning Patient", age=72,
                            risk={"hypertension": True},
                            consent_status="granted")

def test_afib_trace_full_doctor_read(pid):
    r = core.ingest(pid, load("A00004"), 300, lead_config="lead_i")
    rs = r["reasoning"]
    assert r["band"] == "high"
    top = rs["differential"][0]
    assert top["condition"] == "atrial fibrillation"
    assert top["evidence_for"] and top["what_would_change_mind"]
    assert "12-lead" in top["discriminating_test"]
    # flutter must be considered and honestly not-excludable on RR data
    fl = [d for d in rs["differential"] if d["condition"] == "atrial flutter"]
    assert fl and any("not measured" in e or "not excludable" in e
                      for e in fl[0]["evidence_for"] + [fl[0]["what_would_change_mind"]])
    assert rs["diagnosis_made"] is False and rs["treatment_ordered"] is False
    assert rs["clinician_decision_required"] is True
    assert rs["measured_features"]["rr_cv"]["value"] > 0.12
    assert "atrial activity (P waves / flutter waves)" in rs["not_measured"]
    assert rs["score_context"]["locked_thresholds"] == {
        "quality": 0.05, "borderline": 0.05, "high": 0.15}
    assert "not the probability" in rs["score_context"]["interpretation"]
    assert rs["uncertainty_detail"]["level"] == "moderate"
    assert any("single-lead" in s for s in rs["uncertainty_detail"]["sources"])
    assert rs["what_would_change_mind"] and rs["next_tests"]
    assert any("Holter" in t["test"] for t in rs["next_tests"])
    # contraindication questions asked, never assumed
    assert any("bleeding" in q for q in rs["pre_referral_questions"])
    assert "never assumed safe" in rs["pre_referral_note"]
    # CHA incomplete: partial is a floor, missing named
    sr = rs["stroke_risk"]
    assert sr["status"] == "incomplete" and sr["score"] is None
    assert "floor, not the score" in sr["interpretation"]
    assert sr["missing_inputs"]

def test_normal_trace_low_still_humble(pid):
    r = core.ingest(pid, load("A00001"), 300, lead_config="lead_i")
    rs = r["reasoning"]
    assert r["band"] == "low"
    assert rs["differential"][0]["condition"] != "atrial fibrillation"
    assert "paroxysmal" in rs["uncertainty"]
    assert rs["pre_referral_questions"] == []
    assert rs["red_flags_present"] == []

def test_other_rhythm_ectopy_competes(pid):
    # A00008 other-rhythm: short-long couplets measured; ectopy must be
    # in the differential with evidence, AF evidence-against must cite it
    r = core.ingest(pid, load("A00008"), 300, lead_config="lead_i")
    rs = r["reasoning"]
    conds = [d["condition"] for d in rs["differential"]]
    assert "ectopy (premature beats)" in conds
    ec = rs["differential"][conds.index("ectopy (premature beats)")]
    assert any("short-long" in e for e in ec["evidence_for"])

def test_unreadable_no_score_no_differential_claim(pid):
    r = core.ingest(pid, load("A00022"), 300, lead_config="lead_i")
    rs = r["reasoning"]
    assert r["band"] == "unreadable" and r["afib_score"] is None
    assert rs["uncertainty_detail"]["level"] == "total"
    assert "not a normal result" in rs["score_context"]["interpretation"]
    assert rs["next_tests"][0]["test"].startswith("repeat")

def test_flutter_and_sinus_tach_pattern_logic_unit():
    # unit feature vectors (no bundled labelled flutter trace): logic only
    fl = differential({"heart_rate_bpm": 150, "rr_cv": 0.03,
                       "rr_entropy": 0.8, "rr_autocorr1": 0.4,
                       "short_long_frac": 0.0}, "high")
    names = [d["condition"] for d in fl]
    assert "atrial flutter" in names and "sinus tachycardia" in names
    st = differential({"heart_rate_bpm": 118, "rr_cv": 0.04,
                       "rr_entropy": 0.9, "rr_autocorr1": 0.5,
                       "short_long_frac": 0.0}, "borderline")
    assert st[0]["condition"] == "sinus tachycardia"
    af = [d for d in st if d["condition"] == "atrial fibrillation"]
    assert not af or af[0]["evidence_strength"] < st[0]["evidence_strength"]

def test_red_flags_measured_and_reported():
    rhy = {"heart_rate_bpm": 145, "rr_cv": 0.2, "rr_entropy": 2.2,
           "rr_autocorr1": 0.05, "short_long_frac": 0.0}
    out = reason({"age": 80, "risk": {}}, {"band": "high", "afib_score": 0.8,
                 "symptoms": {"chest_pain": True}}, rhy)
    assert any("145 bpm" in f for f in out["red_flags_present"])
    assert any("chest pain" in f for f in out["red_flags_present"])
    assert out["red_flag_questions"]

def test_corrupt_features_never_invented():
    out = reason(None, {"band": "low", "afib_score": "high"},
                 {"rr_cv": float("nan"), "heart_rate_bpm": "fast"})
    assert out["measured_features"] == {}
    assert out["score_context"] is None
    assert out["stroke_risk"]["status"] == "incomplete"

def test_longitudinal_trend_separates_ai_and_clinician(pid):
    core.ingest(pid, load("A00001"), 300, lead_config="lead_i")
    r = core.ingest(pid, load("A00004"), 300, lead_config="lead_i")
    core.clinician_decision(r["recording_id"], "afib_confirmed")
    tl = clinical.patient_timeline(pid)
    tr = tl["longitudinal_trend"]
    assert tr["recordings"] == 2
    assert tr["by_band"].get("low") == 1 and tr["by_band"].get("high") == 1
    assert tr["clinician_decisions"] == 1
    assert any("mixed high and low" in p for p in tr["patterns"])
    assert "not diagnoses" in tr["note"]

def test_longitudinal_corrupt_ignored_counted():
    tr = longitudinal_trend([{"band": "high", "score": 0.9},
                             {"band": "banana", "score": "x"}, "junk",
                             {"type": "clinician_decision"}])
    assert tr["recordings"] == 1 and tr["clinician_decisions"] == 1
    assert tr["ignored_corrupt_values"] >= 2
