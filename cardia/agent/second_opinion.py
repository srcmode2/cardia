"""Escalate-only second rhythm check (atrial activity + beat timing).

It never changes the locked model's score, band or thresholds. When the
locked band is "low" and this model disagrees, agent.core adds a safety
flag so a clinician looks. Plain-JSON trees, hash-verified, no pickle.
Evidence and limits: docs/second-opinion-model.md
"""
import hashlib, json, os
import numpy as np
from scipy.signal import welch
from ecg import r_peaks
from engine2 import rhythm_features

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "second_opinion_v1.json")
SHA256 = "f638d2871481ea9d3d133e8e0d5fbbffcd2c85ae2086d41b5de3f454a6e55c87"
THRESHOLD = 0.5

_raw = open(PATH, "rb").read()
if hashlib.sha256(_raw).hexdigest() != SHA256:
    raise RuntimeError("second-opinion model hash mismatch: refusing unverified model")
_MODEL = json.loads(_raw)

def atrial_features(x, fs):
    peaks, y = r_peaks(x, fs)
    a, b = int(0.08 * fs), int(0.40 * fs)
    keep = [p for p in peaks if p - a >= 0 and p + b < len(y)]
    if len(keep) < 4:
        return [np.nan] * 10
    T = np.median([y[p-a:p+b] for p in keep], axis=0)
    res = y.copy()
    for p in peaks:  # subtract the median QRS-T, least-squares scaled
        lo, hi = max(0, p - a), min(len(y), p + b)
        t = T[lo-(p-a):hi-(p-a)]
        res[lo:hi] -= t * (np.dot(y[lo:hi], t) / (np.dot(t, t) + 1e-12))
    f, P = welch(res, fs=fs, nperseg=min(2048, len(res)), nfft=4096)
    band = (f >= 3) & (f <= 12)
    fb, pb = f[band], P[band] / (P[band].sum() + 1e-12)
    i = int(np.argmax(pb))
    pw = [y[p-int(.25*fs):p-int(.06*fs)] for p in peaks if p - int(.25*fs) >= 0]
    pm = np.median(pw, axis=0)
    pc = float(np.nanmedian([np.corrcoef(w, pm)[0, 1] for w in pw]))
    qrs = np.ptp(T) + 1e-9
    return [float(fb[i]), float(pb[np.abs(fb - fb[i]) <= 0.5].sum()),
            float(-(pb * np.log(pb + 1e-12)).sum()), float(np.std(res) / qrs),
            float(P[band].sum() / (P.sum() + 1e-12)), pc, float(np.ptp(pm) / qrs),
            float(np.mean([np.std(w) for w in pw]) / qrs),
            float(len(peaks) / (len(x) / fs) * 60), float(np.std(np.diff(peaks)) / fs)]

def features(x, fs):
    x = np.asarray(x, float)
    rhy = rhythm_features(x, fs)
    v = (rhy["_vec"] if rhy else [np.nan] * 17) + atrial_features(x, fs)
    v = np.array(v, float)
    v[~np.isfinite(v)] = np.nan
    return v

def predict(v):
    raw = _MODEL["baseline"]
    for tree in _MODEL["trees"]:
        n = tree[0]
        while not n[0]:  # [leaf, value, feature, threshold, nan_left, left, right]
            val = v[n[2]]
            left = n[4] if np.isnan(val) else val <= n[3]
            n = tree[n[5] if left else n[6]]
        raw += n[1]
    return float(1.0 / (1.0 + np.exp(-raw)))

def score(samples, fs):
    return predict(features(samples, fs))
