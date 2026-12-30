"""Unit tests for drift monitor. Constructed arrays test code behaviour only;
they are not clinical/performance evidence."""
import numpy as np
import pytest
from validation.drift import (population_stability_index, score_drift,
                              feature_drift)

rng = np.random.default_rng(7)
REF = np.clip(rng.beta(1.2, 8, 2000), 0, 1)  # low-score-heavy like screening


def test_identical_distribution_is_stable():
    r = score_drift(REF, REF.copy())
    assert r["psi"] < 0.01 and r["alert_level"] == "stable"
    assert r["action"] == "none"


def test_same_distribution_new_sample_is_stable():
    cur = np.clip(np.random.default_rng(11).beta(1.2, 8, 2000), 0, 1)
    assert score_drift(REF, cur)["alert_level"] == "stable"


def test_shifted_scores_trigger_major_alert():
    cur = np.clip(REF + 0.45, 0, 1)
    r = score_drift(REF, cur)
    assert r["psi"] >= 0.25 and r["alert_level"] == "major"
    assert r["band_frac_delta"]["high"] > 0.2
    assert "human review" in r["action"]


def test_band_fracs_sum_to_one():
    r = score_drift(REF, REF)
    assert abs(sum(r["band_fracs_current"].values()) - 1.0) < 1e-9


def test_small_window_rejected():
    with pytest.raises(ValueError):
        population_stability_index([0.1] * 5, [0.2] * 5)


def test_feature_drift_flags_only_shifted_feature():
    ref = {"rr_cv": rng.normal(0.08, 0.03, 1000),
           "hr": rng.normal(70, 10, 1000)}
    cur = {"rr_cv": rng.normal(0.20, 0.03, 1000),
           "hr": rng.normal(70, 10, 1000)}
    out = feature_drift(ref, cur)
    assert out["rr_cv"]["alert_level"] == "major"
    assert out["hr"]["alert_level"] == "stable"

def test_score_drift_rejects_inverted_or_out_of_range_inputs():
    # Inverted/inf thresholds gave band fractions summing >1; scores
    # outside [0,1] are not AFib scores. Both must fail, never report.
    for kw in (dict(borderline_t=0.2, high_t=0.1),
               dict(borderline_t=float("inf")),
               dict(borderline_t=-0.1), dict(high_t=1.5),
               dict(borderline_t=0.15, high_t=0.15)):
        with pytest.raises(ValueError):
            score_drift(REF, REF, **kw)
    with pytest.raises(ValueError):
        score_drift([5.0] * 50 + list(REF[:50]), REF)
    out = feature_drift({"hr": REF}, {"hr": REF, "new_device": REF})
    assert "absent in reference" in out["new_device"]["error"]
