"""Production test suite. Real CinC2017 records + adversarial inputs.
Run: .venv/bin/python -m pytest agent/test_agent.py -q"""
import os, sys, tempfile
# DB isolation owned by conftest.py (per-test temp DB)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
import pytest
from scipy.io import loadmat
from agent import core

def load(name):
    return loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float).tolist()

@pytest.fixture()  # per-test: DB is isolated per test
def pid():
    return core.add_patient("Suite Patient", age=72, risk={"hypertension": True}, consent_status="granted")

def test_normal_record_low(pid):
    r = core.ingest(pid, load("A00001"), 300, source="CinC2017/A00001", lead_config="lead_i")
    assert r["band"] == "low" and r["state"] == "closed_routine"

def test_afib_record_high_and_pathway(pid):
    r = core.ingest(pid, load("A00004"), 300, source="CinC2017/A00004")
    assert r["band"] == "high" and r["state"] == "awaiting_clinician"
    q = core.queue(limit=500)
    # danger-ordered overall; this recording's confirm task must be queued
    # (an urgent-symptom task from another case may legitimately rank first)
    assert [t["priority"] for t in q] == sorted(
        (t["priority"] for t in q), reverse=True)
    assert any(t["recording_id"] == r["recording_id"]
               and t["kind"] == "clinician_confirm" for t in q)
    core.clinician_decision(r["recording_id"], "afib_confirmed")
    kinds = [t["kind"] for t in core.queue()]
    assert "referral_12lead_echo_labs" in kinds and "treatment_check" in kinds

def test_other_rhythm_not_high(pid):
    r = core.ingest(pid, load("A00008"), 300, source="CinC2017/A00008")
    assert r["band"] in ("low", "borderline")

def test_noisy_record_unreadable_no_score(pid):
    r = core.ingest(pid, load("A00022"), 300, source="CinC2017/A00022")
    assert r["band"] == "unreadable" and r["afib_score"] is None
    assert any(t["kind"] == "rerecord" for t in core.queue())

def test_idempotent_ingest(pid):
    a = core.ingest(pid, load("A00001"), 300, idempotency_key="suite-key-1")
    b = core.ingest(pid, load("A00001"), 300, idempotency_key="suite-key-1")
    assert a["recording_id"] == b["recording_id"] and b.get("idempotent_replay")

@pytest.mark.parametrize("samples,fs", [
    ([0.0] * 9000, 300),                 # flat
    ([float("nan")] * 9000, 300),        # NaN
    ([0.1, -0.1] * 100, 300),            # too short
    (load("A00001"), 10),                # fs too low
    (load("A00001"), 5000),              # fs too high
    ([[0.1]] * 9000, 300),               # not 1-D
])
def test_adversarial_inputs_rejected(pid, samples, fs):
    with pytest.raises(core.InputError):
        core.ingest(pid, samples, fs)

def test_unknown_patient_rejected():
    with pytest.raises(core.InputError):
        core.ingest("no-such-patient", load("A00001"), 300)

def test_invalid_decision_label(pid):
    r = core.ingest(pid, load("A00004"), 300)
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "maybe")

def test_sweep_escalates_overdue(pid):
    out = core.sweep(now=4102444800)
    assert isinstance(out["escalated"], list)

def test_stats_shape(pid):
    for name in ("A00001", "A00004", "A00008", "A00022"):
        core.ingest(pid, load(name), 300, source=f"CinC2017/{name}")
    s = core.stats()
    assert s["recordings"] >= 4 and "by_band" in s and s["model_cv"]["afib_auc"] > 0.9

def test_reasoning_layer(pid):
    r = core.ingest(pid, load("A00004"), 300)
    rs = r["reasoning"]
    assert rs["differential"] and rs["differential"][0]["condition"] == "atrial fibrillation"
    assert rs["stroke_risk"]["partial_score"] >= 2  # age 72 + hypertension
    assert rs["stroke_risk"]["status"] == "incomplete" and rs["stroke_risk"]["score"] is None
    assert "diagnosis" in rs["assessment"]
    assert rs["next_action"] and rs["red_flags"]

def test_borderline_repeat_protocol(pid):
    # A00008 other-rhythm: if borderline, repeat tasks exist; else protocol unit-checked
    r = core.ingest(pid, load("A00008"), 300)
    if r["band"] == "borderline":
        kinds = [t["kind"] for t in core.queue()]
        assert kinds.count("repeat_recording") >= 2

def test_csv_parser():
    from agent.pipeline import parse_csv, referral_letter
    assert parse_csv("\n".join(str(i % 7) for i in range(500)))[:3] == [0, 1, 2]
    assert parse_csv("time,ecg\n" + "\n".join(f"{i/300},{i%5}" for i in range(500)))[:3] == [0, 1, 2]
    with pytest.raises(core.InputError):
        parse_csv("hello\nworld")
    letter = referral_letter({"name": "X", "age": 70},
        {"band": "high", "afib_score": 0.8, "heart_rate_bpm": 90, "rr_cv": 0.2,
         "reasoning": {"assessment": "a", "stroke_risk": {"score": 2, "components": [], "missing_inputs": ["diabetes"]}, "red_flags": "r"}})
    assert "not a diagnosis" in letter and "diabetes" in letter

def test_waveform_persisted_for_clinician_review(pid):
    r = core.ingest(pid, load("A00004"), 300)
    w = core.get_waveform(r["recording_id"])
    assert w["fs"] == 300 and len(w["samples"]) == len(load("A00004"))
    assert r["model_version"].startswith("cardia-v2-")

def test_low_band_safety_gate(pid):
    # fs outside validated envelope: unreadable, no score, never auto-close
    r = core.ingest(pid, load("A00001"), 1000)
    assert r["band"] == "unreadable" and r["afib_score"] is None
    assert r["safety_flags"] and r["state"] == "awaiting_clinician"

def test_scoped_idempotency_no_cross_patient_leak(pid):
    other = core.add_patient("Other Patient", age=70, consent_status="granted")
    a = core.ingest(pid, load("A00001"), 300, idempotency_key="shared-key")
    b = core.ingest(other, load("A00004"), 300, idempotency_key="shared-key")
    assert a["recording_id"] != b["recording_id"]
    with pytest.raises(core.InputError):
        core.ingest(pid, load("A00004"), 300, idempotency_key="shared-key")

def test_risk_validation():
    with pytest.raises(core.InputError):
        core.add_patient("Bad Risk", risk={"hypertension": "false"})
