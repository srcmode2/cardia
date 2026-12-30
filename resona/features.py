"""Resona feature extraction + baseline anomaly scoring.

Method (the actual product):
  1. Enroll a baseline: several recordings of ONE machine in known-good state.
  2. Each recording -> feature vector: log-mel spectral shape/dynamics +
     signal-physics scalars (impulsiveness, crest, flatness, band energy...).
  3. A new recording is scored by robust distance (median/MAD z-scores)
     from that machine's own baseline. No universal "healthy" claim,
     no fabricated fault probabilities: deviation from self, calibrated
     against leave-one-out distances inside the baseline.
This is the unsupervised protocol of DCASE Task 2 / MIMII, productised.
"""
import math
import numpy as np

SR = 16000
N_FFT, HOP, N_MELS = 1024, 512, 64

_mel_fb = None
def mel_filterbank(sr=SR, n_fft=N_FFT, n_mels=N_MELS, fmin=50.0, fmax=8000.0):
    global _mel_fb
    if _mel_fb is not None:
        return _mel_fb
    def hz2mel(f): return 2595 * np.log10(1 + f / 700)
    def mel2hz(m): return 700 * (10 ** (m / 2595) - 1)
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(n_mels):
        lo, ce, hi = bins[i], bins[i + 1], bins[i + 2]
        for j in range(lo, ce):
            if ce > lo: fb[i, j] = (j - lo) / (ce - lo)
        for j in range(ce, hi):
            if hi > ce: fb[i, j] = (hi - j) / (hi - ce)
    _mel_fb = fb
    return fb

def log_mel(x: np.ndarray, sr=SR) -> np.ndarray:
    """(n_mels, frames) log-mel spectrogram, per-clip level normalised."""
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    rms = np.sqrt(np.mean(x ** 2)) + 1e-12
    x = x / rms * 0.1
    if len(x) < N_FFT:
        x = np.pad(x, (0, N_FFT - len(x)))
    frames = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    win = np.hanning(N_FFT)
    spec = np.abs(np.fft.rfft(x[idx] * win, axis=1)) ** 2   # frames x bins
    mel = spec @ mel_filterbank(sr).T                        # frames x mels
    return np.log(mel + 1e-10).T                             # mels x frames

def physics(x: np.ndarray, sr=SR) -> dict:
    x = np.asarray(x, dtype=np.float64); x = x - x.mean()
    rms = float(np.sqrt(np.mean(x ** 2))) or 1e-12
    peak = float(np.max(np.abs(x)))
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1 / sr)
    power = spec ** 2; total = float(power.sum()) or 1e-18
    bands_def = [(20,120),(120,400),(400,1200),(1200,3000),(3000,6000),(6000,sr/2)]
    bands = [float(power[(freqs>=lo)&(freqs<hi)].sum()/total) for lo,hi in bands_def]
    hp = np.fft.irfft(np.where(freqs>=400, np.fft.rfft(x), 0), len(x))
    hp_rms = float(np.sqrt(np.mean(hp**2))) or 1e-12
    hf_spec = np.where(freqs>=400, spec, 0); pk = int(np.argmax(hf_spec))
    tonal_freq = float(freqs[pk])
    neigh = spec[(freqs>tonal_freq*0.6)&(freqs<tonal_freq*1.7)]
    return {
        "rms_dbfs": round(20*math.log10(rms+1e-12),1),
        "crest_factor": round(peak/rms,2),
        "kurtosis": round(float(np.mean((x/rms)**4)-3),2),
        "hf_kurtosis": round(float(np.mean((hp/hp_rms)**4)-3),2),
        "hf_crest_factor": round(float(np.max(np.abs(hp))/hp_rms),2),
        "hf_energy_ratio": round(float(power[freqs>=400].sum()/total),4),
        "spectral_flatness": round(float(np.exp(np.mean(np.log(power+1e-18)))/(np.mean(power)+1e-18)),4),
        "spectral_centroid_hz": round(float((freqs*power).sum()/total)),
        "dominant_freq_hz": round(float(freqs[int(np.argmax(spec[1:])+1)]),1),
        "tonal_peak_hz": round(tonal_freq),
        "tonal_prominence": round(float(spec[pk]/(np.median(neigh)+1e-12)),1) if len(neigh) else 0.0,
        "band_energy": [round(b,4) for b in bands],
        "band_labels": ["20–120","120–400","400–1.2k","1.2–3k","3–6k","6k+"],
        "duration_s": round(len(x)/sr,2),
    }

PHYS_KEYS = ["crest_factor","kurtosis","hf_kurtosis","hf_crest_factor","hf_energy_ratio",
             "spectral_flatness"]

def feature_vector(x: np.ndarray, sr=SR):
    """Returns (vector, groups) where groups maps name -> (start,end,weight)."""
    lm = log_mel(x, sr)
    shape = lm.mean(axis=1)                    # 64: spectral shape
    dyn = lm.std(axis=1)                       # 64: temporal dynamics per band
    delta = np.abs(np.diff(lm, axis=1)).mean(axis=1)  # 64: modulation rate
    p = physics(x, sr)
    phys = np.array([p[k] for k in PHYS_KEYS] +
                    [math.log10(p["spectral_centroid_hz"]+1),
                     math.log10(p["tonal_prominence"]+1)] +
                    p["band_energy"], dtype=np.float64)   # 14
    vec = np.concatenate([shape, dyn, delta, phys])
    groups = {"spectral_shape": (0,64,1.0), "spectral_dynamics": (64,128,0.7),
              "modulation": (128,192,0.7), "physics": (192,206,1.0)}
    return vec, groups, p

class Baseline:
    """Robust per-machine normal model: median + MAD per dimension."""
    def __init__(self, vectors):
        V = np.array(vectors, dtype=np.float64)
        self.n = len(V)
        self.median = np.median(V, axis=0)
        mad = np.median(np.abs(V - self.median), axis=0) * 1.4826
        # floor: avoid exploding z on near-constant dims
        scale = np.maximum(mad, 0.08 * (np.abs(self.median) + 0.5))
        self.scale = np.maximum(scale, 1e-3)
        self.vectors = V
    def z(self, vec):
        return np.clip((np.asarray(vec) - self.median) / self.scale, -12, 12)
    def distance(self, vec, groups):
        z = self.z(vec); out = {}; tot = 0.0; wsum = 0.0
        for name,(a,b,w) in groups.items():
            d = float(np.sqrt(np.mean(z[a:b] ** 2)))
            out[name] = round(d,3); tot += w * d * d; wsum += w
        return float(np.sqrt(tot / wsum)), out
    def loo_distances(self, groups):
        """Leave-one-out distances of baseline clips: the calibration set."""
        if self.n < 3:
            return []
        ds = []
        for i in range(self.n):
            sub = Baseline(np.delete(self.vectors, i, axis=0))
            ds.append(sub.distance(self.vectors[i], groups)[0])
        return ds

def _knn_distance(baseline: Baseline, vec, k=5, exclude=None):
    Z = np.clip((baseline.vectors - baseline.median) / baseline.scale, -12, 12)
    z = baseline.z(vec)
    d = np.sqrt(np.mean((Z - z) ** 2, axis=1))
    if exclude is not None:
        d = np.delete(d, exclude)
    return float(np.mean(np.sort(d)[:k]))

def fused_score(vec, groups, baseline: Baseline):
    """Centre distance + kNN-to-baseline distance, each normalised by its
    leave-one-out median inside the baseline, averaged 50/50.
    Measured on DCASE/MIMII: mean AUC 0.667 vs 0.661 centre-only."""
    cur, per_group = baseline.distance(vec, groups)
    knn = _knn_distance(baseline, vec)
    if baseline.n < 3:
        return cur, per_group, cur, knn, []
    cache = getattr(baseline, "_loo_cache", None)
    if cache is None:
        loo_cur, loo_knn = [], []
        for i in range(baseline.n):
            sub = Baseline(np.delete(baseline.vectors, i, axis=0))
            loo_cur.append(sub.distance(baseline.vectors[i], groups)[0])
            loo_knn.append(_knn_distance(sub, baseline.vectors[i]))
        cache = (loo_cur, loo_knn)
        baseline._loo_cache = cache
    loo_cur, loo_knn = cache
    med_cur, med_knn = float(np.median(loo_cur)), float(np.median(loo_knn))
    fused = 0.5 * cur / med_cur + 0.5 * knn / med_knn
    loo_fused = [0.5 * a / med_cur + 0.5 * b / med_knn for a, b in zip(loo_cur, loo_knn)]
    return fused, per_group, cur, knn, loo_fused

# Ratio thresholds measured on DCASE/MIMII (240 test clips, 4 machines):
# old p95 rule flagged 8-13% normal / 11-39% anomaly (baseline 10/40, fused);
# ratio>1.3 flags 16-32% normal / 36-63% anomaly — higher balanced accuracy
# and fixes the live pump case (anomaly ratio 1.47 labelled "consistent"
# because 10-clip p95 was 2.34). Trade-off: more false "deviating" on normal.
RATIO_DEVIATING, RATIO_ANOMALOUS = 1.3, 1.75

def status_from_ratio(ratio):
    if ratio is None:
        return "uncalibrated"
    if ratio <= RATIO_DEVIATING:
        return "consistent_with_baseline"
    if ratio <= RATIO_ANOMALOUS:
        return "deviating"
    return "anomalous"

def baseline_quality(baseline: Baseline, groups) -> dict:
    """0-100 enrollment quality: clip count, LOO dispersion, outlier clips.
    Guidance is actionable: add clips, re-record outliers, check placement."""
    if baseline.n < 3:
        return {"score": 0, "grade": "insufficient", "baseline_clips": baseline.n,
                "guidance": ["Enroll at least 3 known-good clips; 10+ recommended, 40 best."]}
    _, _, _, _, loo = fused_score(baseline.vectors[0], groups, baseline)
    loo = np.array(loo, dtype=float)
    med = float(np.median(loo)); p95 = float(np.percentile(loo, 95))
    dispersion = p95 / med if med > 0 else float("inf")   # ~1.3 tight, >2.3 wide
    outlier_frac = float(np.mean(loo / med > 2.0)) if med > 0 else 1.0
    count_score = min(baseline.n, 40) / 40 * 40
    dispersion_score = float(np.clip((2.5 - dispersion) / 1.2, 0, 1)) * 40
    outlier_score = (1 - min(outlier_frac * 3, 1)) * 20
    score = int(round(count_score + dispersion_score + outlier_score))
    guidance = []
    if baseline.n < 10:
        guidance.append(f"Only {baseline.n} baseline clips; enroll 10+ (40 best) in known-good state.")
    if dispersion > 2.0:
        guidance.append("Baseline clips vary widely (p95/median %.2f); check mic placement, "
                        "load state and background noise, then add consistent clips." % dispersion)
    if outlier_frac > 0:
        guidance.append(f"{int(outlier_frac*baseline.n)} baseline clip(s) look like outliers "
                        "(LOO ratio >2); re-record or remove them — a sick baseline defends sickness as normal.")
    if not guidance:
        guidance.append("Baseline looks consistent. Re-enroll after maintenance or sensor moves.")
    grade = "good" if score >= 70 else "fair" if score >= 45 else "poor"
    return {"score": score, "grade": grade, "baseline_clips": baseline.n,
            "loo_median": round(med, 3), "loo_p95": round(p95, 3),
            "dispersion_p95_over_median": round(dispersion, 2),
            "outlier_clip_fraction": round(outlier_frac, 3), "guidance": guidance}

def wrong_machine_guard(embedding, baseline_embeddings) -> dict:
    """Identity check via CLAP max-cosine vs baseline self-similarity.
    Measured DCASE baseline-10: catches ~52% of wrong-machine normals,
    flags ~10% of same-machine scans — a warning, never a hard reject.
    Physics distance alone does NOT separate wrong machines (AUC 0.48-0.80)."""
    if not embedding or not baseline_embeddings or len(baseline_embeddings) < 3:
        return {"available": False, "possible_wrong_machine": None,
                "note": "CLAP embedding/baseline unavailable; physics distance alone "
                        "cannot verify machine identity — confirm asset manually."}
    def _n(v):
        v = np.asarray(v, dtype=float)
        return v / (np.linalg.norm(v) + 1e-12)
    B = np.array([_n(b) for b in baseline_embeddings])
    self_max = [float(np.max(np.delete(B @ B[i], i))) for i in range(len(B))]
    threshold = float(np.percentile(self_max, 10)) - 0.05
    max_cos = float(np.max(B @ _n(embedding)))
    return {"available": True, "max_cosine_to_baseline": round(max_cos, 3),
            "identity_threshold": round(threshold, 3),
            "possible_wrong_machine": bool(max_cos < threshold),
            "note": "Warning only (~52% wrong-machine catch, ~10% same-machine flag "
                    "on DCASE baseline-10); confirm asset before acting."}

def score_against_baseline(vec, groups, baseline: Baseline) -> dict:
    dist, per_group, cur, knn, loo = fused_score(vec, groups, baseline)
    if loo:
        pct = float(np.mean([d <= dist for d in loo]) * 100)
        med = float(np.median(loo)); p95 = float(np.percentile(loo, 95))
        ratio = dist / med if med > 0 else float("inf")
    else:
        pct, med, p95, ratio = None, None, None, None
    status = status_from_ratio(ratio)
    # which mel bands moved most (shape group, first 64 dims)
    z = baseline.z(vec)
    band_z = z[:64]
    top_bands = np.argsort(-np.abs(band_z))[:5]
    mel_centres = [int(round(700*(10**((2595*np.log10(1+50/700) +
        (2595*np.log10(1+8000/700)-2595*np.log10(1+50/700))*(i+1)/65)/2595)-1))) for i in range(64)]
    return {
        "distance": round(dist,3),
        "centre_distance": round(cur,3),
        "knn_distance": round(knn,3),
        "per_group_distance": per_group,
        "baseline_clips": baseline.n,
        "baseline_loo_median": round(med,3) if med is not None else None,
        "baseline_loo_p95": round(p95,3) if p95 is not None else None,
        "percentile_vs_baseline": round(pct,1) if pct is not None else None,
        "distance_ratio_vs_typical": round(ratio,2) if ratio is not None else None,
        "status": status,
        "status_method": "ratio thresholds 1.3/1.75 (DCASE-measured); p95 reported for context",
        "baseline_quality": baseline_quality(baseline, groups),
        "most_deviant_bands": [{"band": int(i), "centre_hz": mel_centres[int(i)],
                                "z": round(float(band_z[i]),2)} for i in top_bands],
    }

def auc(scores, labels) -> float:
    """Mann-Whitney AUC. labels: 1=anomaly, 0=normal."""
    pos = [s for s,l in zip(scores,labels) if l==1]
    neg = [s for s,l in zip(scores,labels) if l==0]
    if not pos or not neg: return float("nan")
    wins = sum(1.0 if p>n else 0.5 if p==n else 0.0 for p in pos for n in neg)
    return wins / (len(pos)*len(neg))
