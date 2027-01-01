"""Phase 6 analysis on the HOLDOUT with the FROZEN candidate (tc=0.90, wr=0.30). No re-tuning.
Adds recording-cluster bootstrap CIs (windows cluster within recordings), recording-level detection,
and subgroups by quality-model score. Reads reports/qgate-windows.csv only."""
import csv, json, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qgate_candidate import split, accept, f, AFH
REP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports")
TC, WR = 0.90, 0.30
rows = [r for r in csv.DictReader(open(os.path.join(REP, "qgate-windows.csv")))
        if split(r["recording_name"]) == "holdout"]

def high(r, gate):
    s = f(r["ungated_afib_score"])
    ok = (r["gate_reason"] == "accepted") if gate == "existing" else accept(r, TC, WR)
    return ok and s is not None and s >= AFH

def rates(rs, gate):
    af = [r for r in rs if r["label"] == "1"]; nsr = [r for r in rs if r["label"] == "0"]
    return (sum(high(r, gate) for r in af), len(af), sum(high(r, gate) for r in nsr), len(nsr))

def cluster_boot(gate_a, gate_b, B=2000, seed=7):
    by = {}
    for r in rows: by.setdefault(r["recording_name"], []).append(r)
    names = sorted(by); rng = random.Random(seed); d_af, d_fa = [], []
    for _ in range(B):
        samp = [by[n] for n in (rng.choice(names) for _ in names)]
        flat = [r for g in samp for r in g]
        a, b = rates(flat, gate_a), rates(flat, gate_b)
        if b[1] and a[1]: d_af.append(100*(b[0]/b[1]-a[0]/a[1]))
        if b[3] and a[3]: d_fa.append(100*(b[2]/b[3]-a[2]/a[3]))
    q = lambda v: [round(sorted(v)[int(0.025*len(v))], 2), round(sorted(v)[int(0.975*len(v))], 2)]
    return {"af_sens_diff_cand_minus_existing_pts_95ci": q(d_af), "nsr_fa_diff_pts_95ci": q(d_fa)}

def rec_level(gate):
    by = {}
    for r in rows:
        if r["label"] == "1": by.setdefault(r["recording_name"], []).append(r)
    caught = sum(1 for g in by.values() if sum(high(r, gate) for r in g) >= 0.5*len(g))
    return [caught, len(by)]

out = {"frozen": {"tc": TC, "wr": WR}, "holdout_recordings": len({r["recording_name"] for r in rows}),
       "existing": rates(rows, "existing"), "candidate": rates(rows, "candidate"),
       "cluster_bootstrap_B2000": cluster_boot("existing", "candidate"),
       "recording_level_AF_detected_ge50pct": {"existing": rec_level("existing"), "candidate": rec_level("candidate")}}
sub = {}
for lo, hi, nm in ((0.05, 0.5, "quality 0.05-0.5"), (0.5, 1.01, "quality >0.5"), (-1, 0.05, "quality <0.05 (accepted by existing)")):
    rs = [r for r in rows if lo <= (f(r["quality_score"]) or 0) < hi]
    sub[nm] = {"n_af": rates(rs, "existing")[1], "n_nsr": rates(rs, "existing")[3],
               "existing_af_hit": rates(rs, "existing")[0], "candidate_af_hit": rates(rs, "candidate")[0],
               "existing_nsr_fa": rates(rs, "existing")[2], "candidate_nsr_fa": rates(rs, "candidate")[2]}
out["subgroups_by_quality_score"] = sub
json.dump(out, open(os.path.join(REP, "qgate-holdout-phase6.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
