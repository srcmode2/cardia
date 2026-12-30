"""Other-rhythm false-positive investigation. No threshold changes.
Question: what rhythm/waveform characteristics drive Other -> high band,
and do they separate from genuine AFib on features the model underuses?
Data: CinC2017 features_v2 + OOF scores (out-of-fold, honest)."""
import json
import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import roc_auc_score

rows = {r["name"]: r for r in json.load(open("data/features_v2.json"))}
oof = {r["name"]: r["oof"] for r in json.load(open("data/oof_scores_v2.json"))["afib"]}
# rhythm feature order from engine2.rhythm_features _vec
FEATS = ["rr_cv","rmssd_s","rr_entropy","turning_point","rr_std","mean_abs_drr",
         "hr_100","amp_cv","short_long_frac","frac_dev","rr_autocorr",
         "sd1","sd2","sd1_sd2","qrs_width_s","rr_min_med","rr_max_med"]

def group(label, lo, hi):
    return [rows[n] for n, s in oof.items()
            if rows[n]["label"] == label and lo <= s < hi and rows[n]["rhy"]]

groups = {
    "AFib high (true pos)": group("A", 0.15, 2),
    "AFib low (missed)": group("A", 0, 0.05),
    "Other high (false pos)": group("O", 0.15, 2),
    "Other low (true neg)": group("O", 0, 0.05),
    "Normal high (false pos)": group("N", 0.15, 2),
}
print({k: len(v) for k, v in groups.items()})
print("\nMedian feature values:")
print(f"{'feature':16s}" + "".join(f"{k[:18]:>20s}" for k in groups))
for i, f in enumerate(FEATS):
    meds = [np.median([r["rhy"][i] for r in v]) if v else float("nan")
            for v in groups.values()]
    print(f"{f:16s}" + "".join(f"{m:20.3f}" for m in meds))

# Which single features separate Other-FP from AFib-TP? (AUC, FP vs TP)
tp, fp = groups["AFib high (true pos)"], groups["Other high (false pos)"]
print("\nSingle-feature AUC separating AFib-TP from Other-FP (0.5=useless):")
for i, f in enumerate(FEATS):
    y = [1]*len(tp) + [0]*len(fp)
    x = [r["rhy"][i] for r in tp] + [r["rhy"][i] for r in fp]
    auc = roc_auc_score(y, x)
    print(f"{f:16s} AUC {auc:.3f}  (flipped {1-auc:.3f})")

# Cluster Other-FP into subtypes on rhythm pattern features
idx = [FEATS.index(f) for f in ("rr_cv","rr_autocorr","short_long_frac",
                                "qrs_width_s","hr_100","sd1_sd2")]
X = np.array([[r["rhy"][i] for i in idx] for r in fp], dtype=float)
Xn = (X - X.mean(0)) / (X.std(0) + 1e-9)
km = KMeans(n_clusters=4, n_init=10, random_state=7).fit(Xn)
print("\nOther-FP clusters (subtype hypotheses, NOT diagnoses):")
names = ["rr_cv","rr_autocorr","short_long","qrs_width","hr","sd1_sd2"]
for c in range(4):
    m = km.labels_ == c
    med = np.median(X[m], axis=0)
    print(f"cluster {c} n={m.sum()} ({m.mean():.0%}): " +
          ", ".join(f"{n}={v:.3f}" for n, v in zip(names, med)))
    ex = [fp[i]["name"] for i in np.where(m)[0][:5]]
    print("   examples:", ex)

# Ectopy-pattern share: short-long fraction distribution
for label, g in groups.items():
    sl = np.array([r["rhy"][FEATS.index("short_long_frac")] for r in g])
    ac = np.array([r["rhy"][FEATS.index("rr_autocorr")] for r in g])
    print(f"{label}: short_long>=0.05 {np.mean(sl>=0.05):.1%}, "
          f"autocorr<=-0.2 {np.mean(ac<=-0.2):.1%}, autocorr>=0.3 {np.mean(ac>=0.3):.1%}")
