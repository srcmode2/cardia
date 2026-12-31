"""Hostile model/input robustness (2026-12-31).

Real CinC2017 traces (A00001 Normal, A00004 AFib) with labelled
deterministic transforms. Transforms are stress probes, NOT
evidence of clinical performance. Fail-safe means unreadable /
awaiting_clinician / correct band -- never a silent wrong
low/closed_routine. Locked thresholds untouched.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
import pytest
from scipy.io import loadmat
from agent import core

def load(name):
    return np.array(loadmat(f"data/training2017/{name}.mat")["val"][0],
                    dtype=float)

@pytest.fixture()
def pid():
    return core.add_patient("Robustness Patient", age=74,
                            risk={"hypertension": True},
                            consent_status="granted",
                            consent_version="form-v1")

def ingest(pid, x, fs=300, lead="lead_i"):
    return core.ingest(pid, list(map(float, x)), fs, lead_config=lead)

def test_flat_dropout_segment_never_scored(pid):
    # Before fix: 75% exact-flat tail still scored, Normal low/
    # closed_routine on 7.5 s of live signal (quality gate blind).
    for name in ("A00001", "A00004"):
        x = load(name); y = x.copy(); y[len(x)//2:] = y[len(x)//2]
        r = ingest(pid, y)
        assert r["band"] == "unreadable" and r["afib_score"] is None
        assert r["state"] == "awaiting_clinician"
        assert any("flat/dropout" in f for f in r["safety_flags"])

def test_below_protocol_min_duration_not_scored(pid):
    # Protocol min_duration_s=10 was unenforced: 5 s Normal crop
    # scored low/closed_routine before fix.
    for name in ("A00001", "A00004"):
        r = ingest(pid, load(name)[:1500])  # 5 s at 300 Hz
        assert r["band"] == "unreadable" and r["afib_score"] is None
        assert r["state"] != "closed_routine"
    r = ingest(pid, load("A00004")[:3000])  # exactly 10 s: scored
    assert r["band"] == "high"

def test_unknown_lead_low_never_auto_closes(pid):
    # Before fix: missing lead auto-closed low while a declared
    # unvalidated lead routed to review -- less information was
    # treated as more validated.
    r = core.ingest(pid, list(load("A00001")), 300)
    assert r["lead_config"] == "unknown"
    assert r["band"] == "low" and r["state"] == "awaiting_clinician"
    assert any("not_recorded" in f for f in r["safety_flags"])
    ok = ingest(pid, load("A00001"))
    assert ok["state"] == "closed_routine"

def test_polarity_scale_dc_invariance(pid):
    # Electrode polarity / gain / DC offset must not flip the band.
    for name, band in (("A00001", "low"), ("A00004", "high")):
        x = load(name)
        for y in (-x, x * 0.01, x * 100, x + 1e6):
            assert ingest(pid, y)["band"] == band

def test_severe_noise_and_hard_clipping_unreadable(pid):
    rng = np.random.default_rng(7)
    for name in ("A00001", "A00004"):
        x = load(name)
        noisy = x + rng.normal(0, 2 * x.std(), len(x))
        assert ingest(pid, noisy)["band"] == "unreadable"
        clipped = np.clip(x, -0.2 * x.std(), 0.2 * x.std())
        assert ingest(pid, clipped)["band"] == "unreadable"

def test_fs_lies_caught_by_hr_safety_or_envelope(pid):
    a = load("A00004"); n = load("A00001")
    # Declared fs outside 200-500 envelope: never scored.
    for fs in (150, 600):
        r = ingest(pid, a, fs=fs)
        assert r["band"] == "unreadable" and r["afib_score"] is None
    # 2x fs lie inside envelope: HR safety gate must route to
    # clinician, never silent routine closure.
    r = ingest(pid, n[::2])          # 150 Hz data declared 300
    assert r["state"] == "awaiting_clinician" and r["safety_flags"]
    r = ingest(pid, np.repeat(n, 2))  # 600 Hz data declared 300
    assert r["state"] == "awaiting_clinician" and r["safety_flags"]

def test_dropout_gaps_never_silent_routine(pid):
    for name in ("A00001", "A00004"):
        x = load(name)
        y = np.where((np.arange(len(x)) // 300) % 2 == 0, x, 0.0)
        r = ingest(pid, y)
        assert r["state"] == "awaiting_clinician"
