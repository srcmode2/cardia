"""Morphology probe: do waveform features the model lacks separate
AFib-TP from Other-FP? P-wave region energy, beat-template variance,
fibrillatory baseline power. Real records, OOF-defined groups."""
import json, sys
import numpy as np
from scipy.io import loadmat
from scipy.signal import butter, filtfilt
from sklearn.metrics import roc_auc_score
sys.path.insert(0, ".")
from engine2 import r_peaks

rows = {r["name"]: r for r in json.load(open("data/features_v2.json"))}
oof = {r["name"]: r["oof"] for r in json.load(open("data/oof_scores_v2.json"))["afib"]}

def morph(name, fs=300):
    x = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
    peaks, y = r_peaks(x, fs)
    if len(peaks) < 8: return None
    # beat templates +-0.25s, correlation to median template
    w = int(0.25 * fs)
    beats = [y[p-w:p+w] for p in peaks if p-w >= 0 and p+w < len(y)]
    if len(beats) < 8: return None
    B = np.array(beats); med = np.median(B, axis=0)
    corrs = [np.corrcoef(b, med)[0, 1] for b in B]
    # P-wave region: -0.20..-0.08s before R, energy relative to QRS
    pw = B[:, int(0.05*fs):int(0.17*fs)]
    qrs = B[:, int(0.20*fs):int(0.30*fs)]
    p_ratio = float(np.median(np.std(pw, axis=1)) / (np.median(np.std(qrs, axis=1)) + 1e-9))
    # fibrillatory baseline: 4-9Hz power in TP segments (between beats)
    b, a = butter(2, [4/(fs/2), 9/(fs/2)], btype="band")
    try:
        fb = filtfilt(b, a, y)
        fib = float(np.std(fb) / (np.std(y) + 1e-9))
    except Exception:
        fib = 0.0
    return {"template_corr_med": float(np.median(corrs)),
            "template_corr_iqr": float(np.percentile(corrs, 75) - np.percentile(corrs, 25)),
            "p_wave_ratio": p_ratio, "fib_power_ratio": fib,
            "beat_amp_cv": float(np.std(B.max(axis=1)) / (np.mean(B.max(axis=1)) + 1e-9))}

def sample(label, lo, hi, n=150):
    names = [nm for nm, s in oof.items() if rows[nm]["label"] == label and lo <= s < hi]
    rng = np.random.default_rng(7); rng.shuffle(names)
    out = []
    for nm in names[:n]:
        m = morph(nm)
        if m: out.append(m)
    return out

tp = sample("A", 0.15, 2); fp = sample("O", 0.15, 2); tn = sample("O", 0, 0.05)
print(f"AFib-TP n={len(tp)} Other-FP n={len(fp)} Other-TN n={len(tn)}")
for k in tp[0]:
    y = [1]*len(tp) + [0]*len(fp)
    x = [r[k] for r in tp] + [r[k] for r in fp]
    print(f"{k:20s} AUC TP-vs-FP {roc_auc_score(y, x):.3f}  "
          f"median TP {np.median([r[k] for r in tp]):.3f} "
          f"FP {np.median([r[k] for r in fp]):.3f} "
          f"TN {np.median([r[k] for r in tn]):.3f}")
