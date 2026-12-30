"""Fairness/subgroup report from real labels that exist.
CinC2017 publishes NO age/sex/comorbidity/patient identity: fairness by
demographics is UNMEASURABLE here, stated as gap, never imputed.
Measurable subgroups: rhythm class, recording duration (header), HR proxy
via beat rate in sqi vector is not labelled - not used. Duration only."""
import json, os, re
rows = {r["name"]: r for r in json.load(open("data/features_v2.json"))}
oof = json.load(open("data/oof_scores_v2.json"))
oq = {r["name"]: r["oof"] for r in oof["quality"]}
oa = {r["name"]: r["oof"] for r in oof["afib"]}
def band(n):
    if oq.get(n, 1) >= 0.05 or n not in oa: return "unreadable"
    return "high" if oa[n] >= 0.15 else "borderline" if oa[n] >= 0.05 else "low"
def dur(n):
    try:
        h = open(f"data/training2017/{n}.hea").readline().split()
        return int(h[3]) / float(h[2])  # samples / fs
    except Exception: return None
groups = {}
for n, r in rows.items():
    d = dur(n)
    g = "dur<30s" if d and d < 30 else "dur30-60s" if d and d <= 60 else "dur>60s" if d else "dur_unknown"
    groups.setdefault((r["label"], g), []).append(band(n))
print("label subgroup n unreadable% high% low%")
for k in sorted(groups):
    v = groups[k]; n = len(v)
    print(k, n, f"{v.count('unreadable')/n:.1%}", f"{v.count('high')/n:.1%}", f"{v.count('low')/n:.1%}")
print("\nDEMOGRAPHIC FAIRNESS: age/sex/comorbidity labels do not exist in")
print("CinC2017 or AFDB releases used. Unmeasurable, not assumed equal.")
print("Prospective silent-mode must collect and report these subgroups.")
json.dump({str(k): {b: v.count(b) for b in set(v)} for k, v in groups.items()},
          open("reports/fairness_subgroups.json", "w"), indent=1)
