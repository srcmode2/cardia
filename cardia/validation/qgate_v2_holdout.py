"""Pre-registration v2 evaluation on UNTOUCHED CPSC recordings (indices 1000-1424).
Frozen candidate: accept = existing OR (template_corr >= 0.90 AND wander_ratio <= 0.10).
Exact counts only. Reads reports/qgate-windows-untouched.csv. Writes reports/qgate-v2-result.json."""
import csv, json, math, os, random
REP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports")
TC, WR, AFH = 0.90, 0.10, 0.15

def f(v): return None if v in ("", None) else float(v)
def wilson(k, n):
    if not n: return None
    p, z = k/n, 1.96; d = 1+z*z/n
    c = (p+z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [round(100*(c-h), 2), round(100*(c+h), 2)]

def acc(r, mode):
    if mode == "existing": return r["gate_reason"] == "accepted"
    if mode == "ungated": return r["gate_reason"] in ("accepted", "quality_reject")
    if r["gate_reason"] == "accepted": return True
    if r["gate_reason"] != "quality_reject": return False
    t, w = f(r["sqi_template_corr"]), f(r["sqi_wander_ratio"])
    return t is not None and w is not None and t >= TC and w <= WR

def high(r, mode):
    s = f(r["ungated_afib_score"])
    return acc(r, mode) and s is not None and s >= AFH

def counts(rows, mode):
    af = [r for r in rows if r["label"] == "1"]; nsr = [r for r in rows if r["label"] == "0"]
    a = sum(high(r, mode) for r in af); n = sum(high(r, mode) for r in nsr)
    acc_ = [r for r in rows if acc(r, mode)]
    odd = sum(1 for r in acc_ if (f(r["sqi_template_corr"]) or 0) < 0.5 or (f(r["sqi_wander_ratio"]) or 0) > 0.5)
    recs = {}
    for r in af: recs.setdefault(r["recording_name"], []).append(r)
    rec_ok = sum(1 for g in recs.values() if sum(high(r, mode) for r in g) >= 0.5*len(g))
    return {"af_n": len(af), "af_hit": a, "af_pct": round(100*a/len(af), 2), "af_ci": wilson(a, len(af)),
            "nsr_n": len(nsr), "nsr_fa": n, "nsr_pct": round(100*n/len(nsr), 2) if nsr else None,
            "nsr_ci": wilson(n, len(nsr)), "accepted": len(acc_), "accepted_odd": odd,
            "af_recordings": len(recs), "af_recs_ge50": rec_ok}

def boot(rows, ma, mb, B=2000, seed=7):
    by = {}
    for r in rows: by.setdefault(r["recording_name"], []).append(r)
    names = sorted(by); rng = random.Random(seed); dA, dF = [], []
    for _ in range(B):
        flat = [r for n in (rng.choice(names) for _ in names) for r in by[n]]
        a, b = counts(flat, ma), counts(flat, mb)
        if a["af_n"] and b["af_n"]: dA.append(100*(b["af_hit"]/b["af_n"]-a["af_hit"]/a["af_n"]))
        if a["nsr_n"] and b["nsr_n"]: dF.append(100*(b["nsr_fa"]/b["nsr_n"]-a["nsr_fa"]/a["nsr_n"]))
    q = lambda v: [round(sorted(v)[int(.025*len(v))], 2), round(sorted(v)[int(.975*len(v))], 2)] if v else None
    return {"af_sens_diff_pts_95ci": q(dA), "nsr_fa_diff_pts_95ci": q(dF)}

rows = list(csv.DictReader(open(os.path.join(REP, "qgate-windows-untouched.csv"))))
ex, ca, un = counts(rows, "existing"), counts(rows, "candidate"), counts(rows, "ungated")
crit = {
    "1_af_detections_gt_existing": ca["af_hit"] > ex["af_hit"],
    "2_nsr_fa_rise_le_0.5pt_exact": (ca["nsr_fa"]/ca["nsr_n"] - ex["nsr_fa"]/ex["nsr_n"])*100 <= 0.5,
    "3_accepted_odd_not_more": ca["accepted_odd"] <= ex["accepted_odd"],
    "4_af_recordings_ge50_not_fewer": ca["af_recs_ge50"] >= ex["af_recs_ge50"],
}
enough = ex["nsr_n"] >= 30 and ca["af_recordings"] >= 20
result = "INCONCLUSIVE" if not enough else ("PASS" if all(crit.values()) else "FAIL")
out = {"frozen": {"tc": TC, "wr": WR}, "existing": ex, "candidate": ca, "ungated": un,
       "cluster_bootstrap_B2000": boot(rows, "existing", "candidate"), "criteria": crit,
       "sample_sufficient": enough, "result": result,
       "scope": "Retrospective screening evaluation, CPSC 2021 untouched recordings. Not clinical validation."}
json.dump(out, open(os.path.join(REP, "qgate-v2-result.json"), "w"), indent=1)
print(json.dumps({k: out[k] for k in ("criteria", "sample_sufficient", "result")}, indent=1))
for k in ("existing", "candidate", "ungated"): print(k, out[k])
print("bootstrap", out["cluster_bootstrap_B2000"])
