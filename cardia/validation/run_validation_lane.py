"""Cardia model validation lane, tasks 21-27. Real data only.

21 patient/record-level AFDB (external, shipped ONNX, quality-gated)
22 fs subgroup: real CinC records resampled 300->250/500 Hz (resample_poly)
23 duration: 10s / 30s crops, 60s only on records >=60s
24 noise robustness: ARTIFICIAL perturbations (hum/wander/muscle) on real
   records, labelled as such; SNR relative to signal RMS
25 other-rhythm false-positive analysis (OOF); CinC has no ectopy subtype
   label, so ectopy cannot be isolated - stated, not faked
26 thresholds + decision curves (OOF)
27 quality gate per-class rejection (OOF)

Honesty notes baked into output:
- Shipped ONNX was trained on ALL CinC2017, so CinC results in 22/23/24 are
  IN-SAMPLE (optimistic). 25/26/27 use 5-fold out-of-fold scores from the
  identical GBM recipe (reproduces meta AUCs exactly).
- AFDB (21) is external, never trained on.
Writes reports/model-validation-results.json and data/oof_scores_v2.json.
Run: .venv/bin/python -m validation.run_validation_lane
"""
import csv, json, os, sys, collections
import numpy as np
from scipy.io import loadmat
from scipy.signal import resample_poly, butter, sosfiltfilt
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.chdir(os.path.join(os.path.dirname(__file__), ".."))
from engine2 import sqi_features, rhythm_features
from agent.core import MODELS, META

rng = np.random.default_rng(7)
QT, BT, HT = META["quality_reject_t"], META["afib_borderline_t"], META["afib_high_t"]
OUT = {"thresholds": {"quality_reject": QT, "borderline": BT, "high": HT},
       "model_version_note": "shipped ONNX GBM; CinC in-sample, AFDB external, "
                             "25/26/27 out-of-fold"}

def score_signal(x, fs):
    """Deployment path: quality gate first, no AFib score if unreadable."""
    sqi = sqi_features(x, fs)
    q = float(MODELS["quality"].predict_proba([sqi["_vec"]])[0, 1])
    if q >= QT:
        return {"quality": q, "afib": None, "band": "unreadable"}
    rhy = rhythm_features(x, fs)
    if rhy is None or not np.all(np.isfinite(rhy["_vec"])):
        return {"quality": q, "afib": None, "band": "unreadable"}
    s = float(MODELS["afib"].predict_proba([rhy["_vec"]])[0, 1])
    band = "high" if s >= HT else "borderline" if s >= BT else "low"
    return {"quality": q, "afib": s, "band": band}

def band_metrics(rows):
    """rows: list of (label, result). AUC on scored A vs N+O; rates per class."""
    out = {}
    for lab in sorted(set(l for l, _ in rows)):
        sel = [r for l, r in rows if l == lab]
        out[lab] = {"n": len(sel),
                    "unreadable_frac": float(np.mean([r["band"] == "unreadable" for r in sel])),
                    "high_frac_all": float(np.mean([r["band"] == "high" for r in sel])),
                    "borderline_frac_all": float(np.mean([r["band"] == "borderline" for r in sel])),
                    "low_frac_all": float(np.mean([r["band"] == "low" for r in sel]))}
    scored = [(l, r["afib"]) for l, r in rows if r["afib"] is not None and l in "NAO"]
    if len(set(l == "A" for l, _ in scored)) == 2:
        out["auc_scored_A_vs_NO"] = float(roc_auc_score(
            [1 if l == "A" else 0 for l, _ in scored], [s for _, s in scored]))
        out["n_scored"] = len(scored)
    return out

# ---------- OOF scores (25/26/27), identical recipe to shipped model ----------
def oof_scores():
    rows = json.load(open("data/features_v2.json"))
    if os.path.exists("data/oof_scores_v2.json"):
        cache = json.load(open("data/oof_scores_v2.json"))
        a_sel = [r for r in rows if r["label"] in "NAO" and r["rhy"]]
        assert [c["name"] for c in cache["quality"]] == [r["name"] for r in rows]
        assert [c["name"] for c in cache["afib"]] == [r["name"] for r in a_sel]
        print("OOF loaded from cache", flush=True)
        return (rows, np.array([c["oof"] for c in cache["quality"]]),
                a_sel, np.array([c["oof"] for c in cache["afib"]]))
    def run(sel, key, yfun):
        X = np.array([r[key] for r in sel]); y = np.array([yfun(r) for r in sel])
        oof = np.zeros(len(y))
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=7).split(X, y):
            m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_depth=3)
            m.fit(X[tr], y[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
        return oof
    q_oof = run(rows, "sqi", lambda r: 1 if r["label"] == "~" else 0)
    a_sel = [r for r in rows if r["label"] in "NAO" and r["rhy"]]
    a_oof = run(a_sel, "rhy", lambda r: 1 if r["label"] == "A" else 0)
    json.dump({"quality": [{"name": r["name"], "label": r["label"], "oof": float(s)}
                           for r, s in zip(rows, q_oof)],
               "afib": [{"name": r["name"], "label": r["label"], "oof": float(s),
                         "rhy": r["rhy"]} for r, s in zip(a_sel, a_oof)]},
              open("data/oof_scores_v2.json", "w"))
    print("OOF quality AUC", roc_auc_score([r["label"] == "~" for r in rows], q_oof),
          "afib AUC", roc_auc_score([r["label"] == "A" for r in a_sel], a_oof), flush=True)
    return rows, q_oof, a_sel, a_oof

# ---------- 21: AFDB record-level ----------
def task21():
    import wfdb
    records = open("data/afdb/RECORDS").read().split()
    windows = []  # dict record, rhythm, quality, afib, band
    for rec_name in records:
        try:
            rec = wfdb.rdrecord(f"data/afdb/{rec_name}", channels=[0])
            ann = wfdb.rdann(f"data/afdb/{rec_name}", "atr")
        except Exception as e:
            print("21 skip", rec_name, e); continue
        fs = int(rec.fs); x = rec.p_signal[:, 0].astype(float)
        segs = [(int(s), note[1:].strip()) for s, note in zip(ann.sample, ann.aux_note)
                if note and note.startswith("(")]
        segs.append((len(x), "END"))
        for (s0, rhythm), (s1, _) in zip(segs, segs[1:]):
            if rhythm not in ("AFIB", "N"):
                continue
            win = 30 * fs
            starts = list(range(s0, s1 - win + 1, win))
            if len(starts) > 6:  # deterministic evenly-spaced cap per segment
                idx = np.linspace(0, len(starts) - 1, 6).round().astype(int)
                starts = [starts[i] for i in sorted(set(idx))]
            for st in starts:
                r = score_signal(x[st:st + win], fs)
                windows.append({"record": rec_name, "rhythm": rhythm, **r})
        print("21", rec_name, "windows so far", len(windows), flush=True)
    # record x rhythm units (a record can contain both rhythms)
    units = []
    for (rec_name, rhythm), grp in collections.defaultdict(list).items():
        pass
    grouped = collections.defaultdict(list)
    for w in windows:
        grouped[(w["record"], w["rhythm"])].append(w)
    for (rec_name, rhythm), grp in sorted(grouped.items()):
        scored = [g["afib"] for g in grp if g["afib"] is not None]
        units.append({"record": rec_name, "rhythm": rhythm, "n_windows": len(grp),
                      "unreadable_frac": float(np.mean([g["band"] == "unreadable" for g in grp])),
                      "median_score": float(np.median(scored)) if scored else None,
                      "high_frac_all_windows": float(np.mean([g["band"] == "high" for g in grp]))})
    def unit_auc(unit_list):
        u = [x for x in unit_list if x["median_score"] is not None]
        if len(set(x["rhythm"] for x in u)) < 2:
            return None
        return float(roc_auc_score([x["rhythm"] == "AFIB" for x in u],
                                   [x["median_score"] for x in u]))
    # cluster bootstrap by record
    rec_names = sorted(set(u["record"] for u in units))
    boot = []
    for _ in range(1000):
        pick = rng.choice(rec_names, size=len(rec_names), replace=True)
        sample = [u for name in pick for u in units if u["record"] == name]
        a = unit_auc(sample)
        if a is not None:
            boot.append(a)
    scored_w = [w for w in windows if w["afib"] is not None]
    res = {
        "records": len(rec_names), "windows": len(windows),
        "window_cap": "max 6 evenly-spaced 30s windows per annotated segment",
        "fs_hz": 250, "lead": "channel 0",
        "window_auc_scored": float(roc_auc_score(
            [w["rhythm"] == "AFIB" for w in scored_w], [w["afib"] for w in scored_w])),
        "by_rhythm": {rh: {
            "windows": sum(w["rhythm"] == rh for w in windows),
            "unreadable_frac": float(np.mean([w["band"] == "unreadable" for w in windows if w["rhythm"] == rh])),
            "high_frac_all": float(np.mean([w["band"] == "high" for w in windows if w["rhythm"] == rh])),
            "borderline_frac_all": float(np.mean([w["band"] == "borderline" for w in windows if w["rhythm"] == rh])),
            "low_frac_all": float(np.mean([w["band"] == "low" for w in windows if w["rhythm"] == rh])),
        } for rh in ("AFIB", "N")},
        "record_rhythm_units": len(units),
        "unit_auc_median_score": unit_auc(units),
        "unit_auc_cluster_bootstrap_95ci": [float(np.percentile(boot, 2.5)),
                                            float(np.percentile(boot, 97.5))],
        "unit_sens_high_median_ge_t": float(np.mean(
            [u["median_score"] >= HT for u in units
             if u["rhythm"] == "AFIB" and u["median_score"] is not None])),
        "unit_spec_high_median_lt_t": float(np.mean(
            [u["median_score"] < HT for u in units
             if u["rhythm"] == "N" and u["median_score"] is not None])),
        "worst_normal_units": sorted(
            [u for u in units if u["rhythm"] == "N" and u["median_score"] is not None],
            key=lambda u: -u["median_score"])[:5],
        "worst_afib_units": sorted(
            [u for u in units if u["rhythm"] == "AFIB" and u["median_score"] is not None],
            key=lambda u: u["median_score"])[:5],
        "units": units,
        "limit": "record x rhythm unit, not patient diagnosis: same patient can "
                 "contribute AFIB and N units; pure-rhythm windows only",
    }
    print("21 done", res["unit_auc_median_score"], res["unit_auc_cluster_bootstrap_95ci"], flush=True)
    return res

# ---------- CinC sample for 22/23/24 ----------
def cinc_sample(per_class=150):
    labels = {r[0]: r[1] for r in csv.reader(open("data/training2017/REFERENCE.csv"))}
    by = collections.defaultdict(list)
    for name, lab in sorted(labels.items()):
        by[lab].append(name)
    sample = []
    for lab in "NAO":
        sample += [(n, lab) for n in rng.choice(by[lab], per_class, replace=False)]
    signals = {}
    for name, lab in sample:
        signals[name] = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
    return sample, signals

def task22(sample, signals):
    res = {"method": "scipy.signal.resample_poly 300->250 (up5/down6), "
                     "300->500 (up5/down3); features+model run at target fs; "
                     "IN-SAMPLE CinC, shipped model trained at 300Hz",
           "per_class_n": 150}
    base = {}
    for fs, updown in [(300, None), (250, (5, 6)), (500, (5, 3))]:
        up, down = updown if updown else (None, None)
        rows = []
        for name, lab in sample:
            x = signals[name] if up is None else resample_poly(signals[name], up, down)
            r = score_signal(x, fs)
            rows.append((lab, r))
            if fs == 300:
                base[name] = r["afib"]
        res[f"fs_{fs}"] = band_metrics(rows)
        if fs != 300:
            deltas = [abs(r["afib"] - base[n]) for (n, _), (_, r) in zip(sample, rows)
                      if r["afib"] is not None and base[n] is not None]
            res[f"fs_{fs}"]["median_abs_score_delta_vs_300"] = float(np.median(deltas))
    print("22 done", flush=True)
    return res

def task23(sample, signals):
    res = {"method": "first-seconds crop of real CinC records; IN-SAMPLE",
           "note_60s": "only records >=60s (848/8528 in CinC); separate subset"}
    for secs in (10, 30):
        rows = [(lab, score_signal(signals[n][:secs * 300], 300))
                for n, lab in sample if len(signals[n]) >= secs * 300]
        res[f"dur_{secs}s"] = band_metrics(rows)
    # 60s subset: stratified among long records
    labels = {r[0]: r[1] for r in csv.reader(open("data/training2017/REFERENCE.csv"))}
    long_by = collections.defaultdict(list)
    for name, lab in sorted(labels.items()):
        hea = open(f"data/training2017/{name}.hea").readline().split()
        if int(hea[3]) >= 18000 and lab in "NAO":
            long_by[lab].append(name)
    res["long_records_by_class"] = {k: len(v) for k, v in long_by.items()}
    rows60, rows30same = [], []
    for lab in "NAO":
        take = rng.choice(long_by[lab], min(100, len(long_by[lab])), replace=False)
        for n in take:
            x = loadmat(f"data/training2017/{n}.mat")["val"][0].astype(float)
            rows60.append((lab, score_signal(x[:18000], 300)))
            rows30same.append((lab, score_signal(x[:9000], 300)))
    res["dur_60s_long_subset"] = band_metrics(rows60)
    res["dur_30s_same_long_subset"] = band_metrics(rows30same)
    print("23 done", flush=True)
    return res

def task24(sample, signals):
    """Artificial perturbations on real records. SNR dB vs signal RMS."""
    res = {"method": "ARTIFICIAL perturbation of real CinC records (not field "
                     "noise): 50Hz hum sine, 0.3Hz wander sine, 20-100Hz "
                     "bandpassed white muscle noise; amplitude set by SNR "
                     "vs median-removed signal RMS; IN-SAMPLE",
           "snr_db_levels": [20, 10, 0]}
    base_rows = [(lab, score_signal(signals[n], 300)) for n, lab in sample]
    res["clean"] = band_metrics(base_rows)
    sos = butter(4, [20, 100], btype="band", fs=300, output="sos")
    for kind in ("hum50", "wander", "muscle"):
        res[kind] = {}
        for snr in (20, 10, 0):
            rows = []
            for name, lab in sample:
                x = signals[name].astype(float)
                xc = x - np.median(x)
                rms = np.sqrt(np.mean(xc ** 2)) + 1e-9
                t = np.arange(len(x)) / 300
                if kind == "hum50":
                    noise = np.sin(2 * np.pi * 50 * t)
                elif kind == "wander":
                    noise = np.sin(2 * np.pi * 0.3 * t)
                else:
                    noise = sosfiltfilt(sos, rng.standard_normal(len(x)))
                noise = noise / (np.sqrt(np.mean(noise ** 2)) + 1e-9)
                amp = rms * 10 ** (-snr / 20)
                rows.append((lab, score_signal(x + amp * noise, 300)))
            res[kind][f"snr_{snr}db"] = band_metrics(rows)
            print("24", kind, snr, flush=True)
    return res

# ---------- 25/26/27 from OOF ----------
RHY_NAMES = ["rr_cv", "rmssd_s", "rr_entropy", "turning_point_ratio", "rr_std",
             "mean_abs_drr", "hr_100", "amp_cv", "short_long_frac", "frac_dev",
             "rr_autocorr1", "sd1", "sd2", "sd1_sd2", "qrs_width_s",
             "rr_min_med", "rr_max_med"]

def task25(a_sel, a_oof):
    res = {"source": "5-fold OOF, CinC2017",
           "ectopy_limit": "REFERENCE.csv labels are only N/A/O/~; no ectopy "
                           "subtype exists, so ectopy-specific FP rate cannot "
                           "be measured from this data. Other-rhythm (O) is "
                           "the measurable proxy and is reported as such."}
    for lab in "NAO":
        idx = [i for i, r in enumerate(a_sel) if r["label"] == lab]
        s = a_oof[idx]
        res[lab] = {"n": len(idx), "high_frac": float(np.mean(s >= HT)),
                    "borderline_frac": float(np.mean((s >= BT) & (s < HT))),
                    "low_frac": float(np.mean(s < BT)),
                    "median_score": float(np.median(s))}
    # feature profile: Other FP (high) vs Other TN (low) vs AFib TP
    groups = {
        "other_false_high": [r for r, s in zip(a_sel, a_oof) if r["label"] == "O" and s >= HT],
        "other_true_low": [r for r, s in zip(a_sel, a_oof) if r["label"] == "O" and s < BT],
        "afib_true_high": [r for r, s in zip(a_sel, a_oof) if r["label"] == "A" and s >= HT],
        "normal_false_high": [r for r, s in zip(a_sel, a_oof) if r["label"] == "N" and s >= HT],
    }
    res["feature_medians"] = {
        g: {"n": len(v), **{RHY_NAMES[i]: float(np.median([r["rhy"][i] for r in v]))
                            for i in (0, 2, 6, 8, 9, 10, 14)}} if v else {"n": 0}
        for g, v in groups.items()}
    # short-long (ectopy-pattern) split within Other
    o_idx = [i for i, r in enumerate(a_sel) if r["label"] == "O"]
    for name, pred in [("short_long_ge_0.05", lambda r: r["rhy"][8] >= 0.05),
                       ("short_long_lt_0.05", lambda r: r["rhy"][8] < 0.05)]:
        idx = [i for i in o_idx if pred(a_sel[i])]
        res[f"other_{name}"] = {"n": len(idx),
                                "high_frac": float(np.mean(a_oof[idx] >= HT)) if idx else None}
    return res

def task26(a_sel, a_oof):
    y = np.array([1 if r["label"] == "A" else 0 for r in a_sel])
    res = {"source": "5-fold OOF, CinC2017 enriched prevalence "
                     f"{y.mean():.3f}; PPV reweighted to stated prevalence",
           "thresholds": []}
    for t in (0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50):
        sens = float(np.mean(a_oof[y == 1] >= t))
        spec = float(np.mean(a_oof[y == 0] < t))
        row = {"t": t, "sens": sens, "spec": spec}
        for prev in (0.01, 0.05, 0.10):
            row[f"ppv_prev_{prev}"] = sens * prev / (sens * prev + (1 - spec) * (1 - prev))
            row[f"fp_per_1000_prev_{prev}"] = 1000 * (1 - spec) * (1 - prev)
            row[f"tp_per_1000_prev_{prev}"] = 1000 * sens * prev
        res["thresholds"].append(row)
    # decision curve: net benefit, prevalence-standardised by case weights
    res["decision_curve"] = {}
    for prev in (0.01, 0.05, float(y.mean())):
        w = np.where(y == 1, prev / y.mean(), (1 - prev) / (1 - y.mean()))
        curve = []
        for pt in (0.01, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50):
            pred = a_oof >= pt
            tp = float(np.sum(w[(y == 1) & pred])); fp = float(np.sum(w[(y == 0) & pred]))
            n = float(np.sum(w))
            nb_model = tp / n - fp / n * pt / (1 - pt)
            nb_all = prev - (1 - prev) * pt / (1 - pt)
            curve.append({"pt": pt, "net_benefit_model": nb_model,
                          "net_benefit_treat_all": nb_all,
                          "net_benefit_treat_none": 0.0})
        res["decision_curve"][f"prev_{prev:.3f}"] = curve
    return res

def task27(rows, q_oof):
    res = {"source": "5-fold OOF, all 8528 CinC records", "by_class": {}}
    for lab in "NAO~":
        idx = [i for i, r in enumerate(rows) if r["label"] == lab]
        res["by_class"][lab] = {
            "n": len(idx),
            **{f"reject_frac_t{t}": float(np.mean(q_oof[idx] >= t))
               for t in (0.02, 0.05, 0.10, 0.20)},
            "median_quality_score": float(np.median(q_oof[idx]))}
    y = np.array([1 if r["label"] == "~" else 0 for r in rows])
    res["auc_noisy_vs_usable"] = float(roc_auc_score(y, q_oof))
    res["shipped_threshold"] = QT
    return res

if __name__ == "__main__":
    rows, q_oof, a_sel, a_oof = oof_scores()
    OUT["task27_quality_gate"] = task27(rows, q_oof)
    OUT["task25_other_rhythm_fp"] = task25(a_sel, a_oof)
    OUT["task26_thresholds_decision_curve"] = task26(a_sel, a_oof)
    json.dump(OUT, open("reports/model-validation-results.json", "w"), indent=1)
    print("25/26/27 saved", flush=True)
    sample, signals = cinc_sample(150)
    OUT["task22_fs"] = task22(sample, signals)
    OUT["task23_duration"] = task23(sample, signals)
    json.dump(OUT, open("reports/model-validation-results.json", "w"), indent=1)
    print("22/23 saved", flush=True)
    OUT["task24_noise"] = task24(sample, signals)
    json.dump(OUT, open("reports/model-validation-results.json", "w"), indent=1)
    print("24 saved", flush=True)
    OUT["task21_afdb_patient_level"] = task21()
    json.dump(OUT, open("reports/model-validation-results.json", "w"), indent=1)
    print("ALL DONE")
