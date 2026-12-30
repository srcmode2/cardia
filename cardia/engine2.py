"""Cardia engine v2: signal-quality gate + extended rhythm features.
Fixes measured weaknesses: noisy traces scored as AFib (66% high),
other rhythms false-flagged (28% high). Every feature is measured."""
import numpy as np
from scipy.signal import butter, sosfiltfilt, find_peaks, welch
from ecg import clean, r_peaks

def sqi_features(x, fs=300):
    x = np.asarray(x, float)
    x = x - np.median(x)
    n = len(x)
    # clipping / flatline
    rng = np.percentile(x, 99.9) - np.percentile(x, 0.1)
    clip = float(np.mean(np.abs(x) > 0.98 * np.max(np.abs(x)))) if np.max(np.abs(x)) > 0 else 1.0
    flat = float(np.mean(np.abs(np.diff(x)) < 1e-6))
    # spectral: muscle noise (20-100Hz) vs QRS band (5-20Hz), wander (<0.5Hz)
    f, p = welch(x, fs=fs, nperseg=min(1024, n))
    def band(a, b):
        m = (f >= a) & (f < b)
        return float(p[m].sum()) if m.any() else 0.0
    total = band(0.1, min(120, fs/2)) + 1e-12
    wander = band(0.1, 0.5) / total
    qrs_band = band(5, 20) / total
    muscle = band(20, min(100, fs/2)) / total
    line = band(48, 52) / total + band(58, 62) / total
    # kurtosis: clean ECG is spiky (high kurtosis), noise is Gaussian-ish
    z = (x - x.mean()) / (x.std() + 1e-12)
    kurt = float(np.mean(z**4))
    # peak template correlation: beats should look alike
    peaks, y = r_peaks(x, fs)
    tmpl_corr, amp_cv, beat_rate = 0.0, 1.0, 0.0
    if len(peaks) >= 5:
        w = int(0.25 * fs)
        beats = [y[p-w:p+w] for p in peaks if p-w >= 0 and p+w < len(y)]
        if len(beats) >= 5:
            B = np.array(beats)
            med = np.median(B, axis=0)
            corrs = [np.corrcoef(b, med)[0, 1] for b in B]
            tmpl_corr = float(np.nanmedian(corrs))
            amps = np.abs(y[peaks])
            amp_cv = float(np.std(amps) / (np.mean(amps) + 1e-9))
        beat_rate = len(peaks) / (n / fs) * 60
    return {
        "clip_frac": clip, "flat_frac": flat, "wander_ratio": wander,
        "qrs_band_ratio": qrs_band, "muscle_ratio": muscle, "line_ratio": line,
        "kurtosis": kurt, "template_corr": tmpl_corr, "amp_cv": amp_cv,
        "beat_rate": float(beat_rate), "range": float(rng),
        "_vec": [clip, flat, wander, qrs_band, muscle, line,
                 np.log1p(kurt), tmpl_corr, amp_cv],
    }

def rhythm_features(x, fs=300):
    """Extended features to separate AFib from other rhythms (ectopy, flutter,
    sinus arrhythmia): pattern of irregularity, not just amount."""
    peaks, y = r_peaks(x, fs)
    if len(peaks) < 6:
        return None
    rr = np.diff(peaks) / fs
    rr = rr[(rr > 0.3) & (rr < 2.0)]
    if len(rr) < 5:
        return None
    med = np.median(rr)
    hr = 60 / med
    drr = np.diff(rr)
    cv = float(np.std(rr) / np.mean(rr))
    rmssd = float(np.sqrt(np.mean(drr**2)))
    hist, _ = np.histogram(rr, bins=12, range=(0.3, 1.5))
    p = hist / hist.sum() if hist.sum() else np.zeros_like(hist, dtype=float)  # all RR outside 0.3-1.5s: entropy 0, unchanged value, no NaN warning
    ent = float(-np.sum(p[p > 0] * np.log2(p[p > 0])))
    signs = np.sign(drr)
    tpr = float(np.mean(signs[1:] * signs[:-1] < 0)) if len(signs) > 2 else 0.0
    # ectopy pattern: short-long couplets (premature beat + compensatory pause)
    # AFib irregularity is patternless; ectopy is structured short-long.
    dev = rr / med - 1
    short_long = float(np.mean((dev[:-1] < -0.15) & (dev[1:] > 0.10))) if len(dev) > 1 else 0.0
    frac_dev = float(np.mean(np.abs(dev) > 0.20))
    # RR autocorrelation lag1: sinus arrhythmia/flutter structured, AFib ~0
    ac1 = float(np.corrcoef(rr[:-1], rr[1:])[0, 1]) if len(rr) > 3 and np.std(rr) > 0 else 0.0
    # Poincaré SD1/SD2
    sd1 = float(np.std(drr) / np.sqrt(2))
    sd2 = float(np.sqrt(max(2*np.var(rr) - 0.5*np.var(drr), 0)))
    # QRS width proxy: template width at half amplitude
    w = int(0.25 * fs)
    beats = [y[p-w:p+w] for p in peaks if p-w >= 0 and p+w < len(y)]
    qrs_width = 0.0
    if len(beats) >= 5:
        med_beat = np.median(np.array(beats), axis=0)
        peak_i = int(np.argmax(np.abs(med_beat)))
        half = 0.5 * abs(med_beat[peak_i])
        above = np.where(np.abs(med_beat) > half)[0]
        near = above[np.abs(above - peak_i) < 0.1 * fs]
        if len(near):
            qrs_width = float((near.max() - near.min()) / fs)
    amps = np.abs(y[peaks])
    amp_cv = float(np.std(amps) / (np.mean(amps) + 1e-9))
    vec = [cv, rmssd, ent, tpr, float(np.std(rr)), float(np.mean(np.abs(drr))),
           hr/100, amp_cv, short_long, frac_dev, ac1, sd1, sd2,
           sd1/(sd2+1e-9), qrs_width, float(np.min(rr)/med), float(np.max(rr)/med)]
    return {"heart_rate_bpm": round(float(hr), 1), "beats": int(len(peaks)),
            "rr_cv": round(cv, 4), "rmssd_ms": round(rmssd*1000, 1),
            "rr_entropy": round(ent, 3), "short_long_frac": round(short_long, 3),
            "rr_autocorr1": round(ac1, 3), "qrs_width_s": round(qrs_width, 3),
            "_vec": vec, "_peaks": peaks.tolist()}
