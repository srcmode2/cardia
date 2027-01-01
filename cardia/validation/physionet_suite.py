"""Pre-registered v4 analysis (cardia/reports/patient-level-preregistration-v4.md).

Patient-level sensitivity / specificity, real-noise stress test, and full-length
record analysis, all with the LOCKED product (agent.core.analyze) at locked thresholds.

Data: PhysioNet AFDB (AF patients), NSRDB (normal-sinus patients), NSTDB (real noise).
Every downloaded file is checked against the PhysioNet SHA256SUMS.txt for its
database. Any download or checksum failure stops the run: nothing is dropped silently.

Run from cardia/:  python validation/physionet_suite.py
Outputs: reports/physionet-suite.json and reports/physionet-suite.md
"""
import hashlib, json, os, platform, random, sys, time
from collections import Counter
from fractions import Fraction

import numpy as np
import requests
import wfdb
from scipy.signal import resample_poly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # cardia/
sys.path.insert(0, ROOT)
from agent import core  # noqa: E402

FS = 250
WIN = 30 * FS
SEED = 7
N_NOISE_PER_CLASS = 60
SNRS = [24, 18, 12, 6, 0]
NOISE_TYPES = ["em", "ma", "bw"]
DL = os.environ.get("PL_DATA", os.path.join(ROOT, "data", "physionet"))  # git-ignored
REPORTS = os.path.join(ROOT, "reports")


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


# ---------- verified download ----------
_sums_cache = {}


def _get(url, timeout=120):
    """GET with bounded retry on transient network errors (connect or read timeouts, 5xx, 429)."""
    last = None
    for attempt in range(5):
        try:
            r = requests.get(url, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                last = RuntimeError(f"HTTP {r.status_code}")
            else:
                r.raise_for_status()
                return r
        except requests.RequestException as e:
            last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"failed after retries: {url}: {last}")


def _sums(db):
    if db not in _sums_cache:
        r = _get(f"https://physionet.org/files/{db}/1.0.0/SHA256SUMS.txt")
        d = {}
        for line in r.text.splitlines():
            p = line.split()
            if len(p) == 2:
                name = p[1].lstrip("*")
                while name.startswith("./"):
                    name = name[2:]
                d[name] = p[0]
        if not d:
            raise RuntimeError(f"{db}/SHA256SUMS.txt parsed to no entries")
        _sums_cache[db] = d
    return _sums_cache[db]


def fetch(db, name):
    """Download one file and verify its SHA-256. Raises on any failure."""
    os.makedirs(os.path.join(DL, db), exist_ok=True)
    path = os.path.join(DL, db, name)
    expect = _sums(db).get(name)
    if expect is None:
        sample = sorted(_sums(db))[:3]
        raise RuntimeError(f"{db}/{name} not listed in SHA256SUMS.txt (sample entries: {sample})")
    if os.path.exists(path) and sha256(path) == expect:
        return path
    last = None
    for attempt in range(4):
        try:
            r = requests.get(f"https://physionet.org/files/{db}/1.0.0/{name}", timeout=300)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
            if sha256(path) != expect:
                raise RuntimeError(f"checksum mismatch for {db}/{name}")
            return path
        except Exception as e:  # retry transient network errors only
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"failed to fetch {db}/{name}: {last}")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def records_of(db):
    r = _get(f"https://physionet.org/files/{db}/1.0.0/RECORDS")
    return [x.strip() for x in r.text.splitlines() if x.strip()]


def fetch_record(db, rec):
    for ext in ("hea", "dat", "atr"):
        if db == "nstdb":
            continue
        fetch(db, f"{rec}.{ext}")
    return os.path.join(DL, db, rec)


# ---------- rhythm spans ----------
def af_spans(ann, sig_len):
    """(start, end, note) for each rhythm segment from '+' rhythm annotations."""
    rhy = [(int(s), str(n)) for s, sym, n in zip(ann.sample, ann.symbol, ann.aux_note) if sym == "+"]
    spans = []
    for i, (s, note) in enumerate(rhy):
        e = rhy[i + 1][0] if i + 1 < len(rhy) else sig_len
        spans.append((s, e, note.strip("\x00")))
    return spans


def is_af(note):
    return note.startswith("(AFIB")


# ---------- scoring ----------
def to_250(x, fs):
    if fs == FS:
        return x
    r = Fraction(FS, fs)
    return resample_poly(x, r.numerator, r.denominator)


def score_windows(x):
    """Score every non-overlapping 30 s window of a 250 Hz signal with the locked product."""
    bands, nonfinite, errors = [], 0, 0
    for i in range(len(x) // WIN):
        w = x[i * WIN:(i + 1) * WIN]
        if not np.all(np.isfinite(w)):
            nonfinite += 1
            continue
        try:
            bands.append(core.analyze(w.tolist(), fs=FS).get("band", "error"))
        except Exception:
            errors += 1
            bands.append("error")
    return bands, nonfinite, errors


def patient_flags(bands):
    readable = [b for b in bands if b not in ("unreadable", "error")]
    n = len(readable)
    high = sum(b == "high" for b in readable)
    p1 = high >= 1
    p2 = (high / n >= 0.5) if n >= 10 else None
    return {"windows": len(bands), "readable": n, "high": high,
            "unreadable_or_error": len(bands) - n,
            "P1_any_high": bool(p1), "P2_majority_high": p2,
            "hours": round(len(bands) * 30 / 3600, 2)}


# ---------- main analysis ----------
def main():
    t0 = time.time()
    os.makedirs(DL, exist_ok=True)
    out = {"protocol": "cardia/reports/patient-level-preregistration-v4.md",
           "seed": SEED, "fs_analysis": FS, "window_s": 30,
           "server_env": {"platform": platform.platform(), "cpus": os.cpu_count(),
                          "python": platform.python_version()}}

    # --- Stage 1: patient-level pass over AF and normal-sinus patients ---
    afdb_recs = records_of("afdb")
    nsrdb_recs = records_of("nsrdb")
    patients = {"AF": [], "NSR": []}
    excluded = {"nsr_with_afib_annotation": [], "af_without_afib_annotation": []}
    clean_af_cands, clean_nsr_cands = [], []  # (rec, start) for noise stage

    for group, db, recs in (("AF", "afdb", afdb_recs), ("NSR", "nsrdb", nsrdb_recs)):
        for rec in recs:
            # Amendment A: a record whose .dat has no published checksum is excluded by name.
            if f"{rec}.dat" not in _sums(db):
                excluded.setdefault("no_published_checksum_for_dat", []).append(f"{db}/{rec}")
                continue
            base = fetch_record(db, rec)
            sig = wfdb.rdrecord(base, channels=[0])
            ann = wfdb.rdann(base, "atr")
            spans = af_spans(ann, sig.sig_len)
            has_af = any(is_af(n) for _, _, n in spans)
            if group == "NSR" and has_af:
                excluded["nsr_with_afib_annotation"].append(rec)
                continue
            if group == "AF" and not has_af:
                excluded["af_without_afib_annotation"].append(rec)
                continue
            x = to_250(np.asarray(sig.p_signal[:, 0], dtype=float), sig.fs)
            bands, nonfinite, errors = score_windows(x)
            f = patient_flags(bands)
            f.update({"record": rec, "fs_native": sig.fs, "nonfinite_windows": nonfinite,
                      "scoring_errors": errors, "band_counts": dict(Counter(bands))})
            patients[group].append(f)
            # candidate windows for noise stage (fully inside AF span or in a record with no AF)
            nwin = len(x) // WIN
            if group == "AF":
                for s, e, note in spans:
                    if not is_af(note):
                        continue
                    s250 = int(s * FS / sig.fs); e250 = int(e * FS / sig.fs)
                    for k in range(-(-s250 // WIN), e250 // WIN):  # windows fully inside the span
                        clean_af_cands.append((rec, k * WIN))
            else:
                for k in range(nwin):
                    clean_nsr_cands.append((rec, k * WIN))
            print(f"{group} {rec}: windows {f['windows']} readable {f['readable']} high {f['high']}", flush=True)

    def endpoints(group_list, key):
        if key == "P1_any_high":
            af_flag = sum(p["P1_any_high"] for p in patients["AF"])
            nsr_flag = sum(p["P1_any_high"] for p in patients["NSR"])
        else:
            af_rows = [p for p in patients["AF"] if p["P2_majority_high"] is not None]
            nsr_rows = [p for p in patients["NSR"] if p["P2_majority_high"] is not None]
            af_flag = sum(p["P2_majority_high"] for p in af_rows)
            nsr_flag = sum(p["P2_majority_high"] for p in nsr_rows)
            n_af_total, n_nsr_total = len(af_rows), len(nsr_rows)
            return {"AF_patients_evaluable": n_af_total,
                    "sensitivity": [af_flag, n_af_total, af_flag / n_af_total if n_af_total else None, wilson(af_flag, n_af_total)],
                    "NSR_patients_evaluable": n_nsr_total,
                    "specificity": [n_nsr_total - nsr_flag, n_nsr_total,
                                    (n_nsr_total - nsr_flag) / n_nsr_total if n_nsr_total else None,
                                    wilson(n_nsr_total - nsr_flag, n_nsr_total)]}
        n_af, n_nsr = len(patients["AF"]), len(patients["NSR"])
        return {"AF_patients": n_af,
                "sensitivity": [af_flag, n_af, af_flag / n_af if n_af else None, wilson(af_flag, n_af)],
                "NSR_patients": n_nsr,
                "specificity": [n_nsr - nsr_flag, n_nsr, (n_nsr - nsr_flag) / n_nsr if n_nsr else None,
                                wilson(n_nsr - nsr_flag, n_nsr)]}

    out["patients"] = patients
    out["exclusions"] = excluded
    out["endpoints_P1_primary"] = endpoints(None, "P1_any_high")
    out["endpoints_P2_secondary"] = endpoints(None, "P2_majority_high")
    out["hours"] = {"AF": round(sum(p["hours"] for p in patients["AF"]), 2),
                    "NSR": round(sum(p["hours"] for p in patients["NSR"]), 2)}
    nsr_hours = out["hours"]["NSR"]
    out["false_flags_per_NSR_hour"] = {
        "P1_any_high_windows_total": sum(p["high"] for p in patients["NSR"]),
        "per_hour": round(sum(p["high"] for p in patients["NSR"]) / nsr_hours, 3) if nsr_hours else None}
    out["stage1_seconds"] = round(time.time() - t0, 1)

    # --- Stage 2: real-noise stress on clean windows (seeded, chosen before scoring) ---
    rng = random.Random(SEED)
    af_pick = sorted(rng.sample(sorted(set(clean_af_cands)), N_NOISE_PER_CLASS))
    nsr_pick = sorted(rng.sample(sorted(set(clean_nsr_cands)), N_NOISE_PER_CLASS))
    clean = []  # (group, rec, start, 250 Hz samples)
    for group, db, picks in (("AF", "afdb", af_pick), ("NSR", "nsrdb", nsr_pick)):
        for rec in sorted({r for r, _ in picks}):
            base = fetch_record(db, rec)
            sig = wfdb.rdrecord(base, channels=[0])
            x = to_250(np.asarray(sig.p_signal[:, 0], dtype=float), sig.fs)
            for r, st in picks:
                if r != rec:
                    continue
                clean.append((group, rec, st, x[st:st + WIN]))
    noise = {}
    for nt in NOISE_TYPES:
        fetch("nstdb", f"{nt}.hea"); fetch("nstdb", f"{nt}.dat")
        nsig = wfdb.rdrecord(os.path.join(DL, "nstdb", nt), channels=[0])
        noise[nt] = to_250(np.asarray(nsig.p_signal[:, 0], dtype=float), nsig.fs)

    stress = {"clean": {}}
    def score_set(sigs):
        res = {"AF": Counter(), "NSR": Counter()}
        for group, _, _, w in sigs:
            try:
                band = core.analyze(w.tolist(), fs=FS).get("band", "error") if np.all(np.isfinite(w)) else "error"
            except Exception:
                band = "error"
            res[group][band] += 1
        return res

    def summarise(c):
        af, nsr = c["AF"], c["NSR"]
        n_af = sum(af.values()); n_nsr = sum(nsr.values())
        af_hi = af.get("high", 0); nsr_ok = n_nsr - nsr.get("high", 0)
        return {"AF_windows": n_af, "AF_high": af_hi,
                "AF_sensitivity": [af_hi, n_af, af_hi / n_af if n_af else None, wilson(af_hi, n_af)],
                "AF_unreadable": af.get("unreadable", 0) + af.get("error", 0),
                "NSR_windows": n_nsr, "NSR_not_high": nsr_ok,
                "NSR_specificity": [nsr_ok, n_nsr, nsr_ok / n_nsr if n_nsr else None, wilson(nsr_ok, n_nsr)],
                "NSR_unreadable": nsr.get("unreadable", 0) + nsr.get("error", 0)}

    stress["clean"] = summarise(score_set(clean))
    for nt in NOISE_TYPES:
        nrng = random.Random(SEED + NOISE_TYPES.index(nt))
        n = noise[nt]
        # one noise offset per clean window, shared by every SNR level
        offsets = [nrng.randrange(0, len(n) - WIN) for _ in clean]
        stress[nt] = {}
        for snr in SNRS:
            noisy = []
            for (group, rec, st, w), off in zip(clean, offsets):
                seg = n[off:off + WIN]
                p_c = float(np.mean((w - w.mean()) ** 2))
                p_n = float(np.mean((seg - seg.mean()) ** 2))
                scale = np.sqrt(p_c / (p_n * 10 ** (snr / 10)))
                noisy.append((group, rec, st, w + scale * seg))
            stress[nt][f"{snr}dB"] = summarise(score_set(noisy))
            print(f"noise {nt} {snr} dB done", flush=True)
    out["noise_stress"] = stress
    out["noise_selection"] = {"AF_candidates": len(set(clean_af_cands)), "NSR_candidates": len(set(clean_nsr_cands)),
                              "AF_selected": len(af_pick), "NSR_selected": len(nsr_pick), "seed": SEED}
    out["total_seconds"] = round(time.time() - t0, 1)

    with open(os.path.join(REPORTS, "physionet-suite.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(REPORTS, "physionet-suite.md"), "w") as f:
        f.write(to_md(out))
    print(to_md(out))


def _fmt_ep(e):
    s = e["sensitivity"]; p = e["specificity"]
    return (f"sensitivity {s[0]}/{s[1]} = {s[2]:.3f} (95% CI {s[3][0]:.3f}–{s[3][1]:.3f}); "
            f"specificity {p[0]}/{p[1]} = {p[2]:.3f} (95% CI {p[3][0]:.3f}–{p[3][1]:.3f})") if s[2] is not None and p[2] is not None else str(e)


def to_md(o):
    L = ["# Pre-registered v4 analysis: PhysioNet AFDB / NSRDB / NSTDB\n",
         f"Locked product at locked thresholds; 30 s windows at 250 Hz; seed {o['seed']}. Protocol: `{o['protocol']}`.\n",
         "## Patient-level (primary P1: any high-band window flags the patient)\n",
         f"- AF patients (AFDB): {o['endpoints_P1_primary']['AF_patients']}; normal-sinus patients (NSRDB): {o['endpoints_P1_primary']['NSR_patients']}",
         f"- {_fmt_ep(o['endpoints_P1_primary'])}",
         f"- Analysed hours: AF {o['hours']['AF']}, normal-sinus {o['hours']['NSR']}",
         f"- False high-band windows per normal-sinus hour: {o['false_flags_per_NSR_hour']['per_hour']}\n",
         "## Patient-level secondary (P2: at least 50% of readable windows high)\n",
         f"- {_fmt_ep(o['endpoints_P2_secondary'])}\n",
         "## Real-noise stress (window level, clean vs noisy, same windows)\n",
         "| Noise | SNR | AF sensitivity | AF unreadable | NSR specificity | NSR unreadable |",
         "|---|---|---|---|---|---|"]
    c = o["noise_stress"]["clean"]
    L.append(f"| none | – | {c['AF_sensitivity'][0]}/{c['AF_sensitivity'][1]} ({c['AF_sensitivity'][3][0]:.3f}–{c['AF_sensitivity'][3][1]:.3f}) | {c['AF_unreadable']} | {c['NSR_specificity'][0]}/{c['NSR_specificity'][1]} ({c['NSR_specificity'][3][0]:.3f}–{c['NSR_specificity'][3][1]:.3f}) | {c['NSR_unreadable']} |")
    for nt in NOISE_TYPES:
        for snr in SNRS:
            r = o["noise_stress"][nt][f"{snr}dB"]
            L.append(f"| {nt} | {snr} dB | {r['AF_sensitivity'][0]}/{r['AF_sensitivity'][1]} ({r['AF_sensitivity'][3][0]:.3f}–{r['AF_sensitivity'][3][1]:.3f}) | {r['AF_unreadable']} | {r['NSR_specificity'][0]}/{r['NSR_specificity'][1]} ({r['NSR_specificity'][3][0]:.3f}–{r['NSR_specificity'][3][1]:.3f}) | {r['NSR_unreadable']} |")
    L.append("\n## Exclusions and coverage\n")
    L.append(f"- Excluded: {o['exclusions']}")
    L.append(f"- Noise selection: {o['noise_selection']}")
    L.append("- Descriptive only. No pass threshold. Not clinical validation.\n")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
