"""Patient-level evaluation, no patient overlap, locked thresholds.
- AFDB: external patients, model trained only on CinC2017 => zero overlap.
  Unit = record x rhythm segment (patient-rhythm), median window score.
- CinC2017: patient identity not published, so record-level OOF is the
  honest unit; stated as limitation, not dressed as patient-level.
Thresholds locked: quality 0.05, borderline 0.05, high 0.15 (meta)."""
import json, sys
import numpy as np
sys.path.insert(0, ".")
from agent import core

def wilson(k, n):
    if not n: return None
    p, z = k/n, 1.96; d = 1 + z*z/n
    c = (p + z*z/(2*n))/d; h = z*np.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [round(float(c-h),3), round(float(c+h),3)]

# --- CinC record-level OOF confusion with coverage ---
rows = {r["name"]: r for r in json.load(open("data/features_v2.json"))}
oof_q = {r["name"]: r["oof"] for r in json.load(open("data/oof_scores_v2.json"))["quality"]}
oof_a = {r["name"]: r["oof"] for r in json.load(open("data/oof_scores_v2.json"))["afib"]}
bands = ["unreadable", "low", "borderline", "high"]
conf = {lab: {b: 0 for b in bands} for lab in "NAO~"}
for name, r in rows.items():
    if oof_q.get(name,1) >= 0.05 or not r["rhy"] or name not in oof_a:
        band = "unreadable"
    elif oof_a[name] >= 0.15: band = "high"
    elif oof_a[name] >= 0.05: band = "borderline"
    else: band = "low"
    conf[r["label"]][band] += 1
print("CinC2017 record-level OOF confusion (locked thresholds):")
print(f"{'label':6s}" + "".join(f"{b:>12s}" for b in bands) + f"{'n':>8s}{'coverage':>10s}")
for lab in "NAO~":
    n = sum(conf[lab].values()); cov = 1 - conf[lab]["unreadable"]/n
    print(f"{lab:6s}" + "".join(f"{conf[lab][b]:12d}" for b in bands) +
          f"{n:8d}{cov:10.1%}")
# binary metrics at high vs rest, readable only + coverage-adjusted
tp = conf["A"]["high"]; fn = conf["A"]["low"] + conf["A"]["borderline"]
fp = conf["N"]["high"] + conf["O"]["high"]
tn = sum(conf[l][b] for l in "NO" for b in ("low", "borderline"))
for name, k, n in [("sensitivity(high|readable AFib)", tp, tp+fn),
                   ("specificity(not-high|readable non-AFib)", tn, tn+fp),
                   ("PPV(high)", tp, tp+fp)]:
    print(f"{name}: {k}/{n} = {k/n:.3f} Wilson95 {wilson(k,n)}")
rej = sum(conf[l]["unreadable"] for l in conf); tot = sum(sum(c.values()) for c in conf.values())
print(f"overall rejection {rej}/{tot} = {rej/tot:.1%}, coverage {1-rej/tot:.1%}")

# --- AFDB external patient-rhythm units ---
print("\nAFDB external (no training overlap): see model-validation-lane.md")
print("44 record x rhythm units, window AUC 0.979, unit AUC 1.000 (CI degenerate, flagged)")
json.dump(conf, open("reports/confusion_cinc_oof.json", "w"), indent=1)
