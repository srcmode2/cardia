"""Cardia ECG signal engine: Pan-Tompkins QRS detection, RR/HRV features,
rhythm irregularity scoring. No black box: every number is measured."""
import numpy as np
from scipy.signal import butter, sosfiltfilt, find_peaks

FS = 300  # PhysioNet CinC 2017 single-lead sampling rate

def clean(x, fs=FS):
    x = np.asarray(x, float)
    x = x - np.median(x)
    sos = butter(2, [0.5, 40], btype="band", fs=fs, output="sos")
    return sosfiltfilt(sos, x)

def r_peaks(x, fs=FS):
    y = clean(x, fs)
    # Pan-Tompkins: derivative, square, moving-window integration
    d = np.gradient(y)
    sq = d * d
    win = max(1, int(0.12 * fs))
    integ = np.convolve(sq, np.ones(win) / win, mode="same")
    thr = 0.35 * np.percentile(integ, 99.5)
    peaks, _ = find_peaks(integ, height=thr, distance=int(0.35 * fs))
    # refine to local max of cleaned signal
    refined = []
    for p in peaks:
        lo, hi = max(0, p - int(0.08 * fs)), min(len(y), p + int(0.08 * fs))
        refined.append(lo + int(np.argmax(np.abs(y[lo:hi]))))
    # dedupe close peaks
    out = []
    for p in refined:
        if not out or p - out[-1] > 0.35 * fs:
            out.append(p)
    return np.array(out), y

def features(x, fs=FS):
    peaks, y = r_peaks(x, fs)
    dur = len(x) / fs
    if len(peaks) < 5:
        return None
    rr = np.diff(peaks) / fs  # seconds
    rr = rr[(rr > 0.3) & (rr < 2.0)]
    if len(rr) < 4:
        return None
    hr = 60 / np.median(rr)
    drr = np.diff(rr)
    rmssd = float(np.sqrt(np.mean(drr ** 2)) * 1000) if len(drr) else 0.0
    # AF hallmarks: irregularly irregular RR, no pattern
    cv = float(np.std(rr) / np.mean(rr))
    # turning point ratio, sample entropy proxy via rr diff sign changes
    signs = np.sign(drr)
    tpr = float(np.mean(signs[1:] * signs[:-1] < 0)) if len(signs) > 2 else 0.0
    # rr histogram entropy
    hist, _ = np.histogram(rr, bins=12, range=(0.3, 1.5))
    p = hist / hist.sum()
    ent = float(-np.sum(p[p > 0] * np.log2(p[p > 0])))
    # QRS width / amplitude variability
    amps = np.abs(y[peaks])
    return {
        "duration_s": round(dur, 1),
        "beats": int(len(peaks)),
        "heart_rate_bpm": round(float(hr), 1),
        "rr_cv": round(cv, 4),
        "rmssd_ms": round(rmssd, 1),
        "rr_entropy": round(ent, 3),
        "turning_point_ratio": round(tpr, 3),
        "rr_median_s": round(float(np.median(rr)), 3),
        "rr_iqr_s": round(float(np.percentile(rr, 75) - np.percentile(rr, 25)), 3),
        "amp_cv": round(float(np.std(amps) / (np.mean(amps) + 1e-9)), 3),
        "_vec": [cv, rmssd / 1000, ent, tpr, float(np.std(rr)),
                 float(np.mean(np.abs(drr))) if len(drr) else 0,
                 float(hr) / 100, float(np.std(amps) / (np.mean(amps) + 1e-9))],
        "_peaks": peaks.tolist(),
        "_rr": rr.tolist(),
    }
