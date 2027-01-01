"""Evaluate pre-registration v3 (qgate-preregistration-v3-chapman.md) on the combined per-record features.
Reads reports/chapman-override-*.json (written by chapman_override_features.py).
Writes reports/qgate-v3-chapman-result.json. Exact counts only."""
import glob, json, os
REP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports")
Q_T, TC, WR, AFH = 0.05, 0.90, 0.10, 0.15

rows, errors, sample_total = [], [], 0
files = sorted(glob.glob(os.path.join(REP, "chapman-override-*.json")))
for f in files:
    d = json.load(open(f))
    rows += d["rows"]; errors += d["errors"]; sample_total += d["sample_n"]
seen = set(); dup = 0
for r in rows:
    if r["record"] in seen: dup += 1
    seen.add(r["record"])

def existing(r): return r["quality_score"] < Q_T
def candidate(r): return r["quality_score"] < Q_T or (r["template_corr"] >= TC and r["wander_ratio"] <= WR)
def high(r, gate):
    s = r["ungated_afib_score"]
    return gate(r) and s is not None and s >= AFH

sr = [r for r in rows if r["group"] == "SR_only"]
af = [r for r in rows if r["group"] == "AFIB"]
ex_fa = sum(high(r, existing) for r in sr); ca_fa = sum(high(r, candidate) for r in sr)
ex_af = sum(high(r, existing) for r in af); ca_af = sum(high(r, candidate) for r in af)
admitted_sr = [r for r in sr if candidate(r) and not existing(r)]
admitted_af = [r for r in af if candidate(r) and not existing(r)]
enough = len(admitted_sr) >= 30 and len(sr) >= 30
rise = (ca_fa / len(sr) - ex_fa / len(sr)) * 100 if sr else None
criteria = {"1_sr_fa_rise_le_0.5pt": rise is not None and rise <= 0.5, "2_afib_detections_not_fewer": ca_af >= ex_af}
result = "INCONCLUSIVE" if not enough else ("PASS" if all(criteria.values()) else "FAIL")
out = {"files": len(files), "sample_total_from_offsets": sample_total, "rows": len(rows),
       "duplicate_records": dup, "errors": len(errors), "error_types": sorted({e["error"] for e in errors}),
       "sr_only": {"n": len(sr), "existing_fa": ex_fa, "candidate_fa": ca_fa,
                   "rise_points": round(rise, 3) if rise is not None else None,
                   "admitted_by_override": len(admitted_sr)},
       "afib": {"n": len(af), "existing_detected": ex_af, "candidate_detected": ca_af,
                "admitted_by_override": len(admitted_af)},
       "admitted_sr_profile": {"tc_median": sorted(r["template_corr"] for r in admitted_sr)[len(admitted_sr)//2] if admitted_sr else None,
                               "wander_median": sorted(r["wander_ratio"] for r in admitted_sr)[len(admitted_sr)//2] if admitted_sr else None},
       "criteria": criteria, "sample_sufficient": enough, "result": result,
       "scope": "Retrospective screening evaluation on Chapman 10 s, 500 Hz records. Not clinical validation."}
json.dump(out, open(os.path.join(REP, "qgate-v3-chapman-result.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
