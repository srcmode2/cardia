"""Challenge Cardia classifier on EXTERNAL real data never used in training:
MIT-BIH Atrial Fibrillation Database (PhysioNet afdb 1.0.0), 250 Hz,
10-hour ambulatory records with expert rhythm annotations.
30s windows of pure annotated rhythm (AFIB vs N), scored by shipped classifier.
Also stress CinC2017 features: FP burden per 1000 screened at thresholds."""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ecg import features

CLF = json.load(open("data/classifier.json"))
MU, SD, W = np.array(CLF["mu"]), np.array(CLF["sd"]), np.array(CLF["w"])
def score(vec):
    z = (np.array(vec) - MU) / SD
    return float(1 / (1 + np.exp(-(W[0] + W[1:] @ z))))

os.makedirs("data/afdb", exist_ok=True)
records = open("data/afdb/RECORDS").read().split()
for r in records:
    for ext in ("hea", "dat", "atr"):
        p = f"data/afdb/{r}.{ext}"
        if not os.path.exists(p):
            subprocess.run(["curl", "-sL", f"https://physionet.org/files/afdb/1.0.0/{r}.{ext}", "-o", p], check=False)

import wfdb
rng = np.random.default_rng(7)
rows = []  # (record, rhythm, score, hr)
for r in records:
    try:
        rec = wfdb.rdrecord(f"data/afdb/{r}")
        ann = wfdb.rdann(f"data/afdb/{r}", "atr")
    except Exception as e:
        print(r, "skip", e); continue
    fs = rec.fs
    x = rec.p_signal[:, 0].astype(float)
    # rhythm segments from aux notes like (AFIB (N (AFL (J
    segs = []
    for s, note in zip(ann.sample, ann.aux_note):
        if note and note.startswith("("):
            segs.append((int(s), note[1:].strip()))
    segs.append((len(x), "END"))
    for (s0, rhythm), (s1, _) in zip(segs, segs[1:]):
        if rhythm not in ("AFIB", "N"):
            continue
        win = int(30 * fs)
        starts = list(range(s0, s1 - win, win))
        rng.shuffle(starts)
        for st in starts[:4]:
            f = features(x[st:st + win], fs=int(fs))
            if f:
                rows.append((r, rhythm, score(f["_vec"]), f["heart_rate_bpm"]))

import collections
print(f"AFDB external windows: {len(rows)} from {len(set(r for r,_,_,_ in rows))} records")
for rhythm in ("AFIB", "N"):
    sc = np.array([s for _, rh, s, _ in rows if rh == rhythm])
    print(f"{rhythm}: n={len(sc)} median score={np.median(sc):.3f} "
          f">=0.5: {np.mean(sc>=0.5):.3f}  0.2-0.5: {np.mean((sc>=0.2)&(sc<0.5)):.3f}  <0.2: {np.mean(sc<0.2):.3f}")
af = np.array([s for _, rh, s, _ in rows if rh == "AFIB"])
no = np.array([s for _, rh, s, _ in rows if rh == "N"])
# AUC
allv = np.concatenate([af, no]); ranks = allv.argsort().argsort() + 1
auc = (ranks[:len(af)].sum() - len(af)*(len(af)+1)/2) / (len(af)*len(no))
print(f"AFDB external AUC AFIB vs N: {auc:.4f}")
per_rec = collections.defaultdict(list)
for r, rh, s, _ in rows: per_rec[(r, rh)].append(s)
print("Per-record median scores:")
for (r, rh), v in sorted(per_rec.items()):
    print(f"  {r} {rh}: n={len(v)} median={np.median(v):.3f} frac>=0.5={np.mean(np.array(v)>=0.5):.2f}")
json.dump(rows, open("data/afdb_challenge.json", "w"))

# CinC2017 stress: FP burden
data = json.load(open("data/features.json"))
print("\nCinC2017 features.json keys:", type(data), list(data)[:3] if isinstance(data, dict) else len(data))
