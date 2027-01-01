import time
"""External real-data test: Chapman-Shaoxing + Ningbo 12-lead ECG database
(PhysioNet ecg-arrhythmia 1.0.0, 45,152 unique .hea records, 10s, 500 Hz).
SHA256SUMS.txt lists 46,277 .hea lines with duplicate paths; the
universe is deduplicated before sampling (found 2026-12-31 when
pre-dedupe offset 150 overlapped offset 0 by one record). Earlier
offsets 0/25/50/75/100/125 were drawn pre-dedupe; the combine
script's uniqueness assertion is the authority on disjointness.

NEW dataset for Cardia (not CinC2017 training, not AFDB, not MIT-BIH).
Systematic sample: every 151st .hea in SHA256SUMS order (~307 records;
--offset N gives a disjoint interleaved sample), files hash-verified
against the published SHA256SUMS before use.
Lead I only (channel 0, name verified), fs=500 (envelope boundary),
10s duration (below the >=30s preferred; stated, not hidden).
Labels from header #Dx SNOMED-CT codes. Locked thresholds via
agent.core.analyze - never modified here. No simulation.

Caveats: single systematic sample, not the full database; published
label-errata exist for this dataset (duplicate waveform pairs with
differing AF/flutter labels across sites), so label noise is possible;
10s/500Hz/12-lead-device domain differs from the intended single-lead
>=30s screening device. This is pipeline/external evidence, not
clinical validation.
"""
import argparse, collections, concurrent.futures, hashlib, json, math, os, sys, urllib.request, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, wfdb
from agent.core import analyze, MODEL_VERSION, META

BASE = os.path.join(os.path.dirname(__file__), "..")
CACHE = os.path.join(BASE, "data", "chapman")
ROOT = "https://physionet.org/files/ecg-arrhythmia/1.0.0/"
STEP = 151
AFIB, AFLUTTER, SR = "164889003", "164890007", "426783006"


def fetch(rel):
    path = os.path.join(CACHE, rel)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(ROOT + rel, headers={"User-Agent": "cardia-eval"})
    # Transport retry only: a transient 5xx/timeout re-requests the same URL. The bytes
    # are hash-verified against SHA256SUMS elsewhere, so retries cannot change results.
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as ex:
            transient = not isinstance(ex, urllib.error.HTTPError) or ex.code >= 500 or ex.code == 429
            if not transient or attempt == 5:
                raise
            time.sleep(2 ** attempt * 5)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    return path


def wilson(k, n):
    if not n:
        return None
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def auc(pos, neg):
    if not pos or not neg:
        return None
    vals = np.concatenate([pos, neg])
    order = np.argsort(vals)
    r = np.empty(len(vals), float)
    i = 0
    sv = vals[order]
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and sv[j + 1] == sv[i]:
            j += 1
        r[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return round(float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2)
                       / (len(pos) * len(neg))), 4)


def read_lead_i(rec_path):
    """(signal_mV, fs, comments, header_erratum) for lead I.

    Normal path is wfdb. One published header (JS23074, hash-verified
    against SHA256SUMS) merges the record line with the lead-I signal
    line and mistypes the record name, so wfdb refuses it and the
    whole sample crashed (found offset 24, 2026-12-31). Fallback
    parses the .mat directly: val/1000 mV is byte-identical to
    wfdb p_signal on a neighbouring well-formed record (verified),
    fs/gain/lead are read from the header tokens and asserted, and
    the row is flagged header_erratum - never silently repaired."""
    try:
        rec = wfdb.rdrecord(rec_path)
        assert rec.sig_name[0] == "I", rec.sig_name
        comments = {c.split(":")[0].strip().lstrip("#"): c.split(":", 1)[1].strip()
                    for c in (rec.comments or []) if ":" in c}
        return list(rec.p_signal[:, 0]), int(rec.fs), comments, False
    except Exception:
        from scipy.io import loadmat
        lines = open(rec_path + ".hea").read().splitlines()
        head = lines[0].split()
        # merged line: <name> <nsig> <fs> <nsamp> <file> <fmt> <gain> ... I
        assert head[-1] == "I" and head[4].endswith(".mat"), lines[0]
        nsig, fs, nsamp = int(head[1]), int(head[2]), int(head[3])
        gain = float(head[6].split("/")[0])
        val = loadmat(rec_path + ".mat")["val"]
        assert val.shape == (nsig, nsamp), val.shape
        comments = {ln[1:].split(":")[0].strip(): ln.split(":", 1)[1].strip()
                    for ln in lines if ln.startswith("#") and ":" in ln}
        return list(val[0] / gain), fs, comments, True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", type=int, default=STEP)
    ap.add_argument("--offset", type=int, default=0,
                    help="disjoint systematic sample: heas[offset::step]")
    ap.add_argument("--out", default="external-chapman-results.json")
    ap.add_argument("--universe", choices=("dedup", "sha-order"), default="dedup",
                    help="dedup (default, current): unique .hea names, sorted. sha-order: the "
                         "pre-dedupe universe used for offsets 0/25/50/75/100/125 in the committed "
                         "combined result (every SHA256SUMS line in file order, duplicates kept).")
    args = ap.parse_args()
    if args.step <= 0 or not 0 <= args.offset < args.step:
        ap.error("need step > 0 and 0 <= offset < step")
    step, offset = args.step, args.offset
    sha_path = fetch("SHA256SUMS.txt")
    hashes, heas = {}, []
    for line in open(sha_path):
        parts = line.split()
        if len(parts) == 2:
            hashes[parts[1]] = parts[0]
            if parts[1].endswith(".hea"):
                heas.append(parts[1])
    if args.universe == "dedup":
        heas = sorted(set(heas))  # duplicate SHA256SUMS lines are one record
    # sha-order: keep SHA256SUMS file order and duplicates, exactly as the committed pre-dedupe runs did
    sample = heas[offset::step]
    print(f"universe {len(heas)} records, systematic sample {len(sample)} "
          f"(step {step}, offset {offset})")
    rels = [r for h in sample for r in (h, h[:-4] + ".mat")]
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        list(ex.map(fetch, rels))
    rows, bad_hash = [], 0
    for hea in sample:
        for rel in (hea, hea[:-4] + ".mat"):
            digest = hashlib.sha256(open(os.path.join(CACHE, rel), "rb").read()).hexdigest()
            if digest != hashes.get(rel):
                bad_hash += 1
        rec_path = os.path.join(CACHE, hea[:-4])
        signal, fs, comments, header_erratum = read_lead_i(rec_path)
        dx = [d.strip() for d in comments.get("Dx", "").split(",") if d.strip()]
        if AFIB in dx:
            group = "AFIB"
        elif AFLUTTER in dx:
            group = "AFLUTTER"
        elif dx == [SR]:
            group = "SR_only"
        elif SR in dx:
            group = "SR_plus_other"
        else:
            group = "OTHER_noSR"
        try:
            age = int(comments.get("Age", ""))
        except ValueError:
            age = None
        res = analyze(signal, fs)
        rows.append({"record": os.path.basename(hea)[:-4], "path": hea,
                     "dx": dx, "group": group, "age": age,
                     "sex": comments.get("Sex"), "fs": fs,
                     "header_erratum": header_erratum,
                     "duration_s": round(len(signal) / fs, 1),
                     "band": res["band"], "afib_score": res.get("afib_score"),
                     "quality_score": res.get("quality_score"),
                     "hr": res.get("heart_rate_bpm")})
    print(f"hash mismatches: {bad_hash}")
    summary = {}
    for g in sorted({r["group"] for r in rows}):
        rs = [r for r in rows if r["group"] == g]
        bands = collections.Counter(r["band"] for r in rs)
        scored = [r for r in rs if r["afib_score"] is not None]
        summary[g] = {"n": len(rs), "bands": dict(bands),
                      "coverage": round(len(scored) / len(rs), 4) if rs else None,
                      "high_rate_scored": round(
                          sum(r["band"] == "high" for r in scored) / len(scored), 4)
                      if scored else None}
        print(g, summary[g])
    af = [r for r in rows if r["group"] == "AFIB" and r["afib_score"] is not None]
    sr = [r for r in rows if r["group"] == "SR_only" and r["afib_score"] is not None]
    sens_k = sum(r["band"] == "high" for r in af)
    spec_k = sum(r["band"] != "high" for r in sr)
    metrics = {
        "auc_afib_vs_sr_only_scored": auc([r["afib_score"] for r in af],
                                          [r["afib_score"] for r in sr]),
        "sensitivity_high_afib": [sens_k, len(af), wilson(sens_k, len(af))],
        "specificity_not_high_sr_only": [spec_k, len(sr), wilson(spec_k, len(sr))],
        "afib_missed_low": sum(r["band"] == "low" for r in af),
    }
    print(metrics)
    subgroups = {}
    for name, key in (("age_ge65", lambda r: r["age"] is not None and r["age"] >= 65),
                      ("age_lt65", lambda r: r["age"] is not None and r["age"] < 65),
                      ("female", lambda r: r["sex"] == "Female"),
                      ("male", lambda r: r["sex"] == "Male")):
        sub = {}
        for g in ("AFIB", "SR_only"):
            rs = [r for r in rows if r["group"] == g and key(r)
                  and r["afib_score"] is not None]
            if rs:
                sub[g] = {"n_scored": len(rs),
                          "high": sum(r["band"] == "high" for r in rs)}
        subgroups[name] = sub
        print(name, sub)
    out = {"dataset": "PhysioNet ecg-arrhythmia 1.0.0 (Chapman-Shaoxing+Ningbo)",
           "sampling": f"every {step}th .hea from offset {offset} in SHA256SUMS order",
           "universe_records": len(heas), "sample_n": len(rows),
           "hash_mismatches": bad_hash, "lead": "I", "fs": 500,
           "duration_s": 10, "model_version": MODEL_VERSION,
           "thresholds_locked": {k: META[k] for k in
                                 ("quality_reject_t", "afib_borderline_t", "afib_high_t")},
           "summary": summary, "metrics": metrics, "subgroups": subgroups,
           "rows": rows}
    out_name = os.path.basename(args.out)
    with open(os.path.join(BASE, "reports", out_name), "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote reports/{out_name}")


if __name__ == "__main__":
    main()
