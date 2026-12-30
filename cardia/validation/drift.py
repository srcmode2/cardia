"""Score/feature drift monitor for Cardia (task 29).

Compares a reference distribution (e.g. validation OOF scores, or a site's
first-month scores) with a current window. PSI thresholds 0.10/0.25 are the
conventional credit-scoring heuristics, NOT clinically validated cut-offs:
they trigger human review of case-mix/device/site changes, never automatic
model changes. No patient data is stored by this module.
"""
import numpy as np

BANDS = ("low", "borderline", "high")  # shipped thresholds 0.05 / 0.15


def _finite_array(values, name):
    if isinstance(values, (str, bytes, dict)):
        raise ValueError(f"{name} must be a sequence of numbers")
    try:
        arr = np.asarray(values, float)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a sequence of numbers") from None
    if arr.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    return arr[np.isfinite(arr)]

def population_stability_index(expected, actual, bins=10):
    """PSI of `actual` against `expected` using expected-quantile bins."""
    if type(bins) is not int or not 2 <= bins <= 50:
        raise ValueError("bins must be an integer between 2 and 50")
    expected = _finite_array(expected, "expected")
    actual = _finite_array(actual, "actual")
    if len(expected) < 20 or len(actual) < 20:
        raise ValueError("drift check needs >=20 finite values per window")
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        raise ValueError("reference distribution too degenerate for PSI")
    edges[0], edges[-1] = -np.inf, np.inf
    e = np.histogram(expected, edges)[0] / len(expected)
    a = np.histogram(actual, edges)[0] / len(actual)
    e = np.clip(e, 1e-4, None)
    a = np.clip(a, 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def _band_fracs(scores, borderline_t=0.05, high_t=0.15):
    s = np.asarray(scores, float)
    return {
        "low": float(np.mean(s < borderline_t)),
        "borderline": float(np.mean((s >= borderline_t) & (s < high_t))),
        "high": float(np.mean(s >= high_t)),
    }


def score_drift(reference_scores, current_scores,
                borderline_t=0.05, high_t=0.15):
    """Drift report for AFib scores. Alert levels are review triggers only."""
    for _t in (borderline_t, high_t):
        if type(_t) not in (int, float) or not np.isfinite(_t):
            raise ValueError("band thresholds must be finite numbers")
    if not 0 <= borderline_t < high_t <= 1:
        # Inverted/equal/out-of-range thresholds made band fractions
        # sum to >1 (inf borderline gave low=1.0 and high=0.7):
        # a drift report that cannot add up can mask real drift.
        raise ValueError("require 0 <= borderline_t < high_t <= 1")
    ref = _finite_array(reference_scores, "reference_scores")
    cur = _finite_array(current_scores, "current_scores")
    for _name, _arr in (("reference_scores", ref), ("current_scores", cur)):
        if len(_arr) and (float(_arr.min()) < 0 or float(_arr.max()) > 1):
            raise ValueError(f"{_name} must be AFib scores in [0, 1]")
    psi = population_stability_index(ref, cur)
    level = "stable" if psi < 0.10 else "moderate" if psi < 0.25 else "major"
    ref_b = _band_fracs(ref, borderline_t, high_t)
    cur_b = _band_fracs(cur, borderline_t, high_t)
    return {
        "n_reference": int(len(ref)), "n_current": int(len(cur)),
        "psi": psi, "alert_level": level,
        "mean_reference": float(ref.mean()), "mean_current": float(cur.mean()),
        "median_reference": float(np.median(ref)),
        "median_current": float(np.median(cur)),
        "band_fracs_reference": ref_b, "band_fracs_current": cur_b,
        "band_frac_delta": {k: cur_b[k] - ref_b[k] for k in BANDS},
        "action": ("none" if level == "stable" else
                   "human review: check case-mix, device, site, quality-gate "
                   "rejection rate before any model/threshold change"),
    }


def feature_drift(reference, current):
    """PSI per named feature. Inputs: dict name -> sequence of values."""
    if not isinstance(reference, dict) or not isinstance(current, dict):
        raise ValueError("feature drift inputs must be dicts of name -> values")
    out = {}
    for name, ref_vals in reference.items():
        if name not in current:
            out[name] = {"error": "missing in current window"}
            continue
        try:
            psi = population_stability_index(ref_vals, current[name])
            out[name] = {"psi": psi,
                         "alert_level": ("stable" if psi < 0.10 else
                                         "moderate" if psi < 0.25 else "major")}
        except ValueError as e:
            out[name] = {"error": str(e)}
    for name in current:
        if name not in reference:
            out[name] = {"error": "present in current window, absent in reference"}
    return out
