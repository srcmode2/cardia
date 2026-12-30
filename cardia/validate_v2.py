"""Deeper validation: calibration, subgroup (label class), patient-level AFDB.
Real data only. Writes data/validation_v2.json."""
import json, os, sys
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, brier_score_loss
sys.path.insert(0, ".")
rows = json.load(open("data/features_v2.json"))
a = [r for r in rows if r["label"] in "NAO" and r["rhy"]]
X = np.array([r["rhy"] for r in a]); y = np.array([1 if r["label"] == "A" else 0 for r in a])
oof = np.zeros(len(y))
for tr, te in StratifiedKFold(5, shuffle=True, random_state=7).split(X, y):
    m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_depth=3)
    m.fit(X[tr], y[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
out = {"afib_auc_cv": float(roc_auc_score(y, oof)),
       "brier": float(brier_score_loss(y, oof)), "calibration_bins": []}
for lo in np.arange(0, 1, 0.1):
    m = (oof >= lo) & (oof < lo + 0.1)
    if m.sum() >= 20:
        out["calibration_bins"].append({
            "bin": [round(float(lo), 1), round(float(lo + 0.1), 1)], "n": int(m.sum()),
            "mean_predicted": round(float(oof[m].mean()), 3),
            "observed_afib_rate": round(float(y[m].mean()), 3)})
for lab in "NAO":
    idx = [i for i, r in enumerate(a) if r["label"] == lab]
    out[f"class_{lab}"] = {"n": len(idx),
        "frac_high_t015": round(float(np.mean(oof[idx] >= 0.15)), 3),
        "frac_borderline": round(float(np.mean((oof[idx] >= 0.05) & (oof[idx] < 0.15))), 3),
        "frac_low": round(float(np.mean(oof[idx] < 0.05)), 3)}
# patient-level AFDB from challenge windows is in afdb_challenge.json (v1 scores);
# v2 patient-level recomputed in agent test; here bootstrap CI on window AUC
rng = np.random.default_rng(7)
aucs = []
for _ in range(200):
    idx = rng.integers(0, len(y), len(y))
    if len(set(y[idx])) == 2:
        aucs.append(roc_auc_score(y[idx], oof[idx]))
out["afib_auc_bootstrap_95ci"] = [round(float(np.percentile(aucs, 2.5)), 4),
                                  round(float(np.percentile(aucs, 97.5)), 4)]
json.dump(out, open("data/validation_v2.json", "w"), indent=1)
print(json.dumps(out, indent=1))
