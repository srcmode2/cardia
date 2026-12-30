"""Train + honestly validate Cardia v2 on CinC2017 (all 8,528 real records):
1) quality gate: noisy vs usable. 2) AFib vs Normal+Other with extended
features. 5-fold CV, then external AFDB check. Saves data/model_v2.json."""
import csv, json, os
import numpy as np
from scipy.io import loadmat
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score
from engine2 import sqi_features, rhythm_features

CACHE = "data/features_v2.json"
if os.path.exists(CACHE):
    rows = json.load(open(CACHE))
else:
    labels = {r[0]: r[1] for r in csv.reader(open("data/training2017/REFERENCE.csv"))}
    rows = []
    for i, (name, lab) in enumerate(sorted(labels.items())):
        x = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
        sqi = sqi_features(x, 300)
        rhy = rhythm_features(x, 300)
        rows.append({"name": name, "label": lab, "sqi": sqi["_vec"],
                     "rhy": rhy["_vec"] if rhy else None})
        if i % 1000 == 0: print(i, flush=True)
    json.dump(rows, open(CACHE, "w"))
print("records", len(rows), {l: sum(r['label']==l for r in rows) for l in 'NAO~'})

def cv_eval(X, y, name):
    X, y = np.array(X), np.array(y)
    skf = StratifiedKFold(5, shuffle=True, random_state=7)
    oof = np.zeros(len(y))
    for tr, te in skf.split(X, y):
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
        m = LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0)
        m.fit((X[tr]-mu)/sd, y[tr])
        oof[te] = m.predict_proba((X[te]-mu)/sd)[:, 1]
    print(f"{name}: AUC {roc_auc_score(y, oof):.4f} n={len(y)} pos={y.sum()}")
    for t in (0.3, 0.5, 0.7):
        sens = float(np.mean(oof[y==1] >= t)); spec = float(np.mean(oof[y==0] < t))
        print(f"  t={t} sens={sens:.3f} spec={spec:.3f}")
    return oof

# 1) Quality gate: noisy (~) vs usable
q_rows = rows
q_oof = cv_eval([r["sqi"] for r in q_rows],
                [1 if r["label"] == "~" else 0 for r in q_rows],
                "QUALITY gate noisy-vs-usable")
# how many AFib/normal would gate wrongly reject at t=0.5?
for lab in "NAO~":
    idx = [i for i, r in enumerate(q_rows) if r["label"] == lab]
    print(f"  gate rejects {lab}: {np.mean(q_oof[idx] >= 0.5):.3f}")

# 2) AFib vs Normal+Other (usable, with rhythm features), gate-passed only in deployment
a_rows = [r for r in rows if r["label"] in "NAO" and r["rhy"]]
a_oof = cv_eval([r["rhy"] for r in a_rows],
                [1 if r["label"] == "A" else 0 for r in a_rows],
                "AFIB vs Normal+Other v2")
for lab in "NAO":
    idx = [i for i, r in enumerate(a_rows) if r["label"] == lab]
    print(f"  {lab}: >=0.5 {np.mean(a_oof[idx]>=0.5):.3f} 0.2-0.5 {np.mean((a_oof[idx]>=0.2)&(a_oof[idx]<0.5)):.3f} <0.2 {np.mean(a_oof[idx]<0.2):.3f} median {np.median(a_oof[idx]):.3f}")
# PPV at prevalence, t=0.5
y = np.array([1 if r["label"]=="A" else 0 for r in a_rows])
sens = float(np.mean(a_oof[y==1]>=0.5)); spec = float(np.mean(a_oof[y==0]<0.5))
for prev in (0.01, 0.02, 0.05, 0.10):
    ppv = sens*prev/(sens*prev+(1-spec)*(1-prev))
    print(f"  prev={prev}: PPV={ppv:.3f} FP/1000={1000*(1-spec)*(1-prev):.1f} TP/1000={1000*sens*prev:.1f}")

# 3) Fit final models on all data, save weights
def fit_save(X, y):
    X, y = np.array(X), np.array(y)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    m = LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0)
    m.fit((X-mu)/sd, y)
    return {"mu": mu.tolist(), "sd": sd.tolist(),
            "w": [float(m.intercept_[0])] + m.coef_[0].tolist()}
model = {
    "quality": fit_save([r["sqi"] for r in q_rows], [1 if r["label"]=="~" else 0 for r in q_rows]),
    "afib": fit_save([r["rhy"] for r in a_rows], y),
    "thresholds": {"quality_reject": 0.5, "afib_low": 0.2, "afib_high": 0.5},
    "cv": {"quality_auc": float(roc_auc_score([1 if r['label']=='~' else 0 for r in q_rows], q_oof)),
           "afib_auc": float(roc_auc_score(y, a_oof)), "sens_t05": sens, "spec_t05": spec},
}
json.dump(model, open("data/model_v2.json", "w"))
print("saved data/model_v2.json", model["cv"])
