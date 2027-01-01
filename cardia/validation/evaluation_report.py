"""Reproducible Cardia evaluation report on REAL data only.

Part A (accuracy): the committed, untouched CPSC 2021 holdout windows
  (reports/qgate-windows-untouched.csv, recordings with index >= 1000).
  Decision = the PRODUCTION system at its locked thresholds
  (quality 0.05, borderline 0.05, high 0.15). The override candidate is NOT
  evaluated here: it is not production.
  Positive class = AF (label 1). A window is flagged when locked_band == "high".
  Unreadable windows are counted as NOT flagged (an AF miss), and reported
  separately on a readable-only view.
Part B (speed): wall-clock time of agent.core.analyze on the first N CinC 2017
  records by name (real recordings, files in data/training2017). Hardware-specific.

Uncertainty: Wilson intervals on counts, and a recording-cluster bootstrap
(B=2000, seed 7) for sensitivity, specificity and ROC-AUC, because windows from
one recording are not independent.

Run from the cardia/ directory:  python validation/evaluation_report.py
Outputs: reports/evaluation-report.json and reports/evaluation-report.md
"""
import csv, json, os, sys, time, platform
from collections import Counter, defaultdict
import numpy as np
from scipy.stats import rankdata

sys.path.insert(0, ".")
HERE = os.path.dirname(os.path.abspath(__file__))
REPORTS = os.path.join(os.path.dirname(HERE), "reports")
B, SEED, SPEED_N = 2000, 7, 200


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def auc(y, s):
    """Mann-Whitney AUC with average ranks for ties. None if one class missing."""
    y = np.asarray(y); s = np.asarray(s, dtype=float)
    pos, neg = y == 1, y == 0
    n1, n0 = pos.sum(), neg.sum()
    if n1 == 0 or n0 == 0:
        return None
    r = rankdata(s)
    return float((r[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def cluster_boot(rows, stat):
    """Resample recordings with replacement; stat(rows_subset) -> float or None."""
    by = defaultdict(list)
    for r in rows:
        by[r["recording_name"]].append(r)
    keys = sorted(by)
    rng = np.random.default_rng(SEED)
    vals = []
    for _ in range(B):
        pick = rng.choice(len(keys), size=len(keys), replace=True)
        sub = [w for i in pick for w in by[keys[i]]]
        v = stat(sub)
        if v is not None:
            vals.append(v)
    if not vals:
        return None
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return [round(float(lo), 4), round(float(hi), 4), len(vals)]


def metrics(rows):
    tp = sum(1 for r in rows if r["label"] == 1 and r["flag"])
    fn = sum(1 for r in rows if r["label"] == 1 and not r["flag"])
    fp = sum(1 for r in rows if r["label"] == 0 and r["flag"])
    tn = sum(1 for r in rows if r["label"] == 0 and not r["flag"])
    return {"TP": tp, "FN": fn, "FP": fp, "TN": tn,
            "sensitivity": tp / (tp + fn) if tp + fn else None,
            "specificity": tn / (tn + fp) if tn + fp else None,
            "ppv": tp / (tp + fp) if tp + fp else None,
            "npv": tn / (tn + fn) if tn + fn else None,
            "sens_wilson95": wilson(tp, tp + fn),
            "spec_wilson95": wilson(tn, tn + fp)}


def sens(sub):
    p = [r for r in sub if r["label"] == 1]
    return (sum(r["flag"] for r in p) / len(p)) if p else None


def spec(sub):
    n = [r for r in sub if r["label"] == 0]
    return (sum(not r["flag"] for r in n) / len(n)) if n else None


def part_a():
    rows = []
    with open(os.path.join(REPORTS, "qgate-windows-untouched.csv")) as f:
        for r in csv.DictReader(f):
            rows.append({
                "recording_name": r["recording_name"],
                "label": int(r["label"]),
                "band": r["locked_band"],
                "flag": r["locked_band"] == "high",
                "gate_reason": r["gate_reason"],
                "quality_score": float(r["quality_score"]),
                "score": float(r["ungated_afib_score"]) if r["ungated_afib_score"] != "" else None,
            })
    n_rec = len({r["recording_name"] for r in rows})
    all_m = metrics(rows)
    readable = [r for r in rows if r["band"] != "unreadable"]
    read_m = metrics(readable)
    scored = [r for r in rows if r["score"] is not None]

    # Per-class (AF vs NSR) on all windows and readable windows
    def per_class(sub):
        out = {}
        for name, lab in (("AF", 1), ("NSR", 0)):
            c = [r for r in sub if r["label"] == lab]
            out[name] = {"n": len(c),
                         "flagged_high": sum(r["flag"] for r in c),
                         "borderline": sum(r["band"] == "borderline" for r in c),
                         "low": sum(r["band"] == "low" for r in c),
                         "unreadable": sum(r["band"] == "unreadable" for r in c)}
        return out

    # Failure analysis
    af_miss = [r for r in rows if r["label"] == 1 and not r["flag"]]
    nsr_fa = [r for r in rows if r["label"] == 0 and r["flag"]]
    failure = {
        "gate_reason_counts_all": dict(Counter(r["gate_reason"] for r in rows)),
        "AF_misses_by_reason": dict(Counter(r["gate_reason"] for r in af_miss)),
        "AF_misses_by_band": dict(Counter(r["band"] for r in af_miss)),
        "AF_misses_quality_median": float(np.median([r["quality_score"] for r in af_miss])) if af_miss else None,
        "NSR_false_alarms": [{"recording": r["recording_name"], "quality": round(r["quality_score"], 4),
                              "score": round(r["score"], 4)} for r in nsr_fa],
        "NSR_false_alarm_recordings": sorted({r["recording_name"] for r in nsr_fa}),
        "unreadable_windows": sum(r["band"] == "unreadable" for r in rows),
        "unreadable_fraction": round(sum(r["band"] == "unreadable" for r in rows) / len(rows), 4),
    }

    return {
        "source": "reports/qgate-windows-untouched.csv (CPSC 2021 indices >= 1000, untouched holdout)",
        "windows": len(rows), "recordings": n_rec,
        "AF_windows": sum(r["label"] == 1 for r in rows),
        "NSR_windows": sum(r["label"] == 0 for r in rows),
        "all_windows_unreadable_as_miss": all_m,
        "readable_only": read_m,
        "per_class_all": per_class(rows),
        "per_class_readable": per_class(readable),
        "sensitivity_cluster_bootstrap95_all": cluster_boot(rows, sens),
        "specificity_cluster_bootstrap95_all": cluster_boot(rows, spec),
        "roc_auc_ungated_score": {
            "windows_with_score": len(scored),
            "windows_without_score_excluded": len(rows) - len(scored),
            "auc_windows_with_score": round(auc([r["label"] for r in scored], [r["score"] for r in scored]), 4),
            "auc_cluster_bootstrap95": cluster_boot(
                scored, lambda s: auc([r["label"] for r in s], [r["score"] for r in s])),
        },
        "failure_analysis": failure,
    }


def part_b():
    from scipy.io import loadmat
    from agent import core
    d = os.path.join("data", "training2017")
    names = sorted(f[:-4] for f in os.listdir(d) if f.endswith(".mat"))[:SPEED_N]
    times, bands, errors = [], Counter(), 0
    for nm in names:
        sig = loadmat(os.path.join(d, nm + ".mat"))["val"][0].astype(float)
        t0 = time.perf_counter()
        try:
            res = core.analyze(sig, fs=300)
            bands[res.get("band", "error")] += 1
        except Exception:
            errors += 1
            bands["error"] += 1
        times.append((time.perf_counter() - t0) * 1000)
    t = np.array(times)
    return {
        "source": "first %d CinC 2017 recordings by name, data/training2017 (real), fs=300" % len(names),
        "records": len(names),
        "errors": errors,
        "latency_ms_median": round(float(np.median(t)), 2),
        "latency_ms_p95": round(float(np.percentile(t, 95)), 2),
        "latency_ms_max": round(float(t.max()), 2),
        "records_per_second_single_thread": round(float(len(t) / (t.sum() / 1000)), 2),
        "band_counts_on_these_records": dict(bands),
        "hardware": {"platform": platform.platform(), "cpus": os.cpu_count(),
                     "python": platform.python_version()},
        "note": "Speed only. These recordings were used in training, so band counts are not an accuracy result.",
    }


def write_md(out):
    a, b = out["accuracy"], out["speed"]
    m = a["all_windows_unreadable_as_miss"]; r = a["readable_only"]
    L = []
    L.append("# Cardia evaluation report (real data)\n")
    L.append("Production system at locked thresholds (quality 0.05, borderline 0.05, high 0.15). "
             "The override candidate is not evaluated here. Retrospective screening evaluation, "
             "not clinical validation.\n")
    L.append("## 1. Accuracy: untouched CPSC 2021 holdout\n")
    L.append(f"Source: {a['source']}. {a['windows']} windows from {a['recordings']} recordings "
             f"({a['AF_windows']} AF, {a['NSR_windows']} NSR). Positive = AF flagged `high`.\n")
    L.append("### Confusion matrix (all windows, unreadable = not flagged)\n")
    L.append("| | Flagged high | Not flagged |\n|---|---|---|")
    L.append(f"| AF (true) | TP {m['TP']} | FN {m['FN']} |")
    L.append(f"| NSR (true) | FP {m['FP']} | TN {m['TN']} |\n")
    L.append(f"- Sensitivity {m['sensitivity']:.4f} (Wilson95 {m['sens_wilson95']}; cluster bootstrap {a['sensitivity_cluster_bootstrap95_all'][:2]})")
    L.append(f"- Specificity {m['specificity']:.4f} (Wilson95 {m['spec_wilson95']}; cluster bootstrap {a['specificity_cluster_bootstrap95_all'][:2]})")
    L.append(f"- PPV {m['ppv']:.4f}, NPV {m['npv']:.4f} (these depend on this sample's prevalence, which is not population prevalence)\n")
    L.append("### Readable-only view (unreadable windows excluded)\n")
    L.append(f"- TP {r['TP']}, FN {r['FN']}, FP {r['FP']}, TN {r['TN']}; sensitivity {r['sensitivity']:.4f}, specificity {r['specificity']:.4f}")
    L.append("- This view is conditional on the gate accepting the window. It does not describe the 30% of windows the gate rejects, so it is not the system's headline sensitivity.\n")
    L.append("### ROC-AUC (ungated AF score)\n")
    ra = a["roc_auc_ungated_score"]
    L.append(f"- AUC on {ra['windows_with_score']} windows with an ungated score: {ra['auc_windows_with_score']} (cluster bootstrap95 {ra['auc_cluster_bootstrap95'][:2]})")
    L.append(f"- {ra['windows_without_score_excluded']} windows have no ungated score (live gate rejected them before rhythm analysis) and are excluded from AUC only.\n")
    L.append("### Per-class results\n")
    L.append("| Class | n | flagged high | borderline | low | unreadable |\n|---|---|---|---|---|---|")
    for c, v in a["per_class_all"].items():
        L.append(f"| {c} | {v['n']} | {v['flagged_high']} | {v['borderline']} | {v['low']} | {v['unreadable']} |")
    L.append("")
    f = a["failure_analysis"]
    L.append("## 2. Failure analysis\n")
    L.append(f"- Unreadable windows: {f['unreadable_windows']} ({f['unreadable_fraction']:.2%}), by live gate reason: {f['gate_reason_counts_all']}")
    L.append(f"- AF misses by reason: {f['AF_misses_by_reason']}; by band: {f['AF_misses_by_band']}; median quality of misses {f['AF_misses_quality_median']:.3f}")
    L.append(f"- NSR false alarms: {len(f['NSR_false_alarms'])} windows in {len(f['NSR_false_alarm_recordings'])} recordings: {f['NSR_false_alarm_recordings']}")
    L.append("- NSR evidence is weak: only 140 NSR windows exist in this holdout.\n")
    L.append("## 3. Processing speed (real CinC recordings)\n")
    L.append(f"- {b['records']} records, errors {b['errors']}; median {b['latency_ms_median']} ms, p95 {b['latency_ms_p95']} ms, max {b['latency_ms_max']} ms")
    L.append(f"- About {b['records_per_second_single_thread']} records per second on one thread ({b['hardware']['cpus']} CPUs, {b['hardware']['platform']})")
    L.append(f"- Band counts on these records: {b['band_counts_on_these_records']}. Early-rejected records are fast, so the median does not describe a full-pipeline run alone.")
    L.append(f"- {b['note']}\n")
    L.append("## 4. Not in this report\n")
    L.append("- Patient-level sensitivity and specificity: CPSC windows lack a patient-level mapping in this repo; CinC has no patient IDs.")
    L.append("- CinC per-class confusion (`confusion_cinc_oof.json`): its inputs `data/features_v2.json` and `data/oof_scores_v2.json` are not in this checkout, so it cannot be reproduced here and is not used.")
    L.append("- Longer, noisy and real-world recordings, API concurrency throughput, and prospective clinician validation: not done in this run.\n")
    return "\n".join(L)


def main():
    out = {"protocol": {"thresholds_locked": {"quality_reject": 0.05, "borderline": 0.05, "high": 0.15},
                        "bootstrap_B": B, "seed": SEED, "speed_records": SPEED_N},
           "accuracy": part_a(), "speed": part_b()}
    with open(os.path.join(REPORTS, "evaluation-report.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(REPORTS, "evaluation-report.md"), "w") as f:
        f.write(write_md(out))
    print("wrote reports/evaluation-report.json and .md")


if __name__ == "__main__":
    main()
