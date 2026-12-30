"""External real-data test: MIT-BIH Arrhythmia Database (PhysioNet mitdb 1.0.0).
NEW dataset for Cardia (not CinC2017 training, not AFDB). Locked thresholds
from data/model_v2_meta.json via agent.core.analyze - never modified here.
30s non-overlapping windows, channel 0, fs=360 (inside 200-500 envelope).
Window rhythm label from .atr aux_note rhythm segments (>=80% coverage = pure).
Beat-symbol composition recorded for ectopy analysis. No simulation."""
import collections, json, math, os, warnings
warnings.filterwarnings("ignore")
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, wfdb
from agent.core import analyze, MODEL_VERSION, META

BASE = os.path.join(os.path.dirname(__file__), "..")
WIN = 30  # seconds

def wilson(k, n):
    if not n: return None
    p, z = k/n, 1.96; d = 1 + z*z/n
    c = (p + z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [round(c-h, 4), round(c+h, 4)]

def auc(pos, neg):
    if not pos or not neg: return None
    pos, neg = np.array(pos), np.array(neg)
    ranks = np.argsort(np.argsort(np.concatenate([pos, neg]))) + 1
    # average ranks for ties
    vals = np.concatenate([pos, neg]); order = np.argsort(vals)
    r = np.empty(len(vals), float); i = 0
    sv = vals[order]
    while i < len(vals):
        j = i
        while j+1 < len(vals) and sv[j+1] == sv[i]: j += 1
        r[order[i:j+1]] = (i+j)/2 + 1; i = j+1
    return float((r[:len(pos)].sum() - len(pos)*(len(pos)+1)/2) / (len(pos)*len(neg)))

def main():
    records = open(os.path.join(BASE, "data/mitdb/RECORDS")).read().split()
    rows = []
    for rec_id in records:
        rec = wfdb.rdrecord(os.path.join(BASE, f"data/mitdb/{rec_id}"))
        ann = wfdb.rdann(os.path.join(BASE, f"data/mitdb/{rec_id}"), "atr")
        fs, sig = rec.fs, rec.p_signal[:, 0]
        # rhythm segments
        segs = []
        starts = [(int(s), a.strip("\x00 ").lstrip("("))
                  for s, a in zip(ann.sample, ann.aux_note) if a and a.startswith("(")]
        for idx, (s, lab) in enumerate(starts):
            e = starts[idx+1][0] if idx+1 < len(starts) else len(sig)
            segs.append((s, e, lab))
        beat_s = np.asarray(ann.sample); beat_y = list(ann.symbol)
        nwin = len(sig) // (WIN*fs)
        for w in range(nwin):
            a, b = w*WIN*fs, (w+1)*WIN*fs
            cover = collections.Counter()
            for s, e, lab in segs:
                ov = max(0, min(b, e) - max(a, s))
                if ov: cover[lab] += ov
            top, topn = cover.most_common(1)[0] if cover else ("UNKNOWN", 0)
            purity = topn/(b-a)
            rhythm = top if purity >= 0.8 else "MIXED"
            m = (beat_s >= a) & (beat_s < b)
            syms = collections.Counter([beat_y[i] for i in np.where(m)[0]])
            beats = sum(syms.values())
            ect = sum(v for k, v in syms.items() if k in "VAFaJjSeE")
            res = analyze(list(sig[a:b]), fs)
            rows.append({
                "record": rec_id, "window": w, "channel": rec.sig_name[0],
                "rhythm": rhythm, "purity": round(purity, 3),
                "beats_ann": beats, "ectopy_frac": round(ect/beats, 4) if beats else None,
                "syms": dict(syms),
                "band": res["band"], "afib_score": res.get("afib_score"),
                "quality_score": res.get("quality_score"),
                "hr": res.get("heart_rate_bpm")})
        print(rec_id, "done", len(rows), flush=True)
    out = {"dataset": "MIT-BIH Arrhythmia Database, PhysioNet mitdb 1.0.0",
           "model_version": MODEL_VERSION,
           "thresholds_locked": {k: META[k] for k in
               ("quality_reject_t", "afib_borderline_t", "afib_high_t")},
           "window_s": WIN, "rows": rows}
    json.dump(out, open(os.path.join(BASE, "reports/external-mitdb-results.json"), "w"))
    # ---- summary ----
    def grp(r):
        if r["rhythm"] == "AFIB": return "AFIB"
        if r["rhythm"] == "N":
            return "N_high_ectopy" if (r["ectopy_frac"] or 0) >= 0.05 else "N_low_ectopy"
        if r["rhythm"] == "MIXED": return "MIXED"
        return f"OTHER:{r['rhythm']}"
    groups = collections.defaultdict(list)
    for r in rows: groups[grp(r)].append(r)
    print(f"\nTotal windows {len(rows)} records {len(records)}")
    for g in sorted(groups, key=lambda g: -len(groups[g])):
        rs = groups[g]; bands = collections.Counter(r["band"] for r in rs)
        scores = [r["afib_score"] for r in rs if r["afib_score"] is not None]
        print(f"{g:22s} n={len(rs):5d} ({len(rs)/len(rows):.1%}) bands={dict(bands)} "
              f"coverage={len(scores)/len(rs):.1%} "
              f"median_score={np.median(scores) if scores else None}")
    af = [r for r in rows if r["rhythm"] == "AFIB"]
    nlow = groups["N_low_ectopy"]
    af_s = [r["afib_score"] for r in af if r["afib_score"] is not None]
    n_s = [r["afib_score"] for r in nlow if r["afib_score"] is not None]
    print("AUC AFIB vs N_low_ectopy readable:", auc(af_s, n_s), len(af_s), len(n_s))
    nonaf = [r for r in rows if r["rhythm"] != "AFIB" and r["rhythm"] != "MIXED"]
    for name, pos, neg in [("AFIB vs all non-AF pure", af, nonaf),
                           ("AFIB vs N_low", af, nlow)]:
        tp = sum(r["band"] == "high" for r in pos); fn = sum(r["band"] in ("low", "borderline") for r in pos)
        fp = sum(r["band"] == "high" for r in neg); tn = sum(r["band"] in ("low", "borderline") for r in neg)
        print(name, f"sens {tp}/{tp+fn}={tp/(tp+fn):.3f} {wilson(tp,tp+fn)}",
              f"spec {tn}/{tn+fp}={tn/(tn+fp):.3f} {wilson(tn,tn+fp)}",
              f"PPV {tp}/{tp+fp}={tp/(tp+fp) if tp+fp else None}")
    # per-record false alert
    byrec = collections.defaultdict(list)
    for r in rows: byrec[r["record"]].append(r)
    print("\nPer-record: any-high windows / total, AFIB windows")
    for rec_id in records:
        rs = byrec[rec_id]
        print(rec_id, rs[0]["channel"], "high", sum(r["band"]=="high" for r in rs),
              "/", len(rs), "unreadable", sum(r["band"]=="unreadable" for r in rs),
              "AFIBwin", sum(r["rhythm"]=="AFIB" for r in rs),
              "rhythms", dict(collections.Counter(r["rhythm"] for r in rs)))

if __name__ == "__main__":
    main()
