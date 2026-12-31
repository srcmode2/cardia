"""Quality-gate candidate evaluation (Phases 4 and 6). Uses only recorded per-window values from
reports/qgate-windows.csv (produced by qgate_diagnostic.py). No signal reprocessing.

Candidate family (pre-specified): the existing gate, plus an OVERRIDE that accepts a window the
quality model would reject ONLY IF it is also template-consistent and low-wander:
    accept = (quality_score < Q_T) OR (template_corr >= TC AND wander_ratio <= WR)
Q_T = 0.05 (shipped quality_reject_t). The grid is TC in {0.90,0.95}, WR in {0.10,0.20,0.30}.

Decision per window (same for every gate): high if accepted AND ungated_afib_score >= 0.15.
AF sensitivity = high AF / all AF windows (unreadable counts as a miss).
NSR false-alarm = high NSR / all NSR windows.

Dev selection: among grid candidates satisfying the dev criteria, take max AF sensitivity;
ties -> smaller WR, then larger TC. Holdout is read only after this choice is committed.
"""
import csv, hashlib, json, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.join(HERE, "..")
REP = os.path.join(BASE, "reports")
Q_T, AFH = 0.05, 0.15
GRID = [(tc, wr) for tc in (0.90, 0.95) for wr in (0.10, 0.20, 0.30)]

def split(name):
    return "holdout" if int(hashlib.sha256(name.encode()).hexdigest(), 16) % 5 == 0 else "dev"

def f(v):
    return None if v in ("", None) else float(v)

def wilson(k, n):
    if not n: return None
    p, z = k/n, 1.96; d = 1 + z*z/n
    c = (p + z*z/(2*n))/d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [round(100*(c-h), 2), round(100*(c+h), 2)]

def accept(r, tc, wr):
    if tc is None:  # existing gate
        return r["gate_reason"] == "accepted"
    if r["gate_reason"] == "accepted":
        return True
    if r["gate_reason"] != "quality_reject":
        return False  # nonfinite / too_few_beats / input_error stay rejected
    t, w = f(r["sqi_template_corr"]), f(r["sqi_wander_ratio"])
    return t is not None and w is not None and t >= tc and w <= wr

def metrics(rows, tc, wr):
    af = [r for r in rows if r["label"] == "1"]; nsr = [r for r in rows if r["label"] == "0"]
    def high(r):
        s = f(r["ungated_afib_score"])
        return accept(r, tc, wr) and s is not None and s >= AFH
    af_hit = sum(high(r) for r in af); nsr_fa = sum(high(r) for r in nsr)
    acc = [r for r in rows if accept(r, tc, wr)]
    # unreadable protection: accepted windows that look unreadable (low template consistency or high wander)
    bad = sum(1 for r in acc if (f(r["sqi_template_corr"]) or 0) < 0.5 or (f(r["sqi_wander_ratio"]) or 0) > 0.5)
    return {"af_n": len(af), "af_hit": af_hit, "af_sens": round(100*af_hit/len(af), 2), "af_ci": wilson(af_hit, len(af)),
            "nsr_n": len(nsr), "nsr_fa": nsr_fa, "nsr_fa_pct": round(100*nsr_fa/len(nsr), 2) if nsr else None,
            "nsr_ci": wilson(nsr_fa, len(nsr)), "accepted": len(acc), "accepted_unreadable_like": bad,
            "unreadable_like_share_pct": round(100*bad/len(acc), 3) if acc else 0.0}

def main(stage):
    rows = list(csv.DictReader(open(os.path.join(REP, "qgate-windows.csv"))))
    dev = [r for r in rows if split(r["recording_name"]) == "dev"]
    hold = [r for r in rows if split(r["recording_name"]) == "holdout"]
    if stage == "dev":
        base = metrics(dev, None, None)
        res = []
        for tc, wr in GRID:
            m = metrics(dev, tc, wr)
            ok = (m["af_hit"] > base["af_hit"]) and (m["nsr_fa_pct"] - base["nsr_fa_pct"] <= 0.5) \
                 and (m["unreadable_like_share_pct"] <= base["unreadable_like_share_pct"])
            res.append({"tc": tc, "wr": wr, "dev": m, "passes_dev": ok})
        passing = [x for x in res if x["passes_dev"]]
        chosen = None
        if passing:
            chosen = sorted(passing, key=lambda x: (-x["dev"]["af_hit"], x["wr"], -x["tc"]))[0]
        out = {"stage": "development (no holdout data used)", "existing_gate_dev": base, "grid": res,
               "chosen": {"tc": chosen["tc"], "wr": chosen["wr"]} if chosen else None,
               "decision": "candidate frozen" if chosen else "INCONCLUSIVE: no development candidate meets criteria"}
        json.dump(out, open(os.path.join(REP, "qgate-dev-selection.json"), "w"), indent=1)
        print(json.dumps({"existing": base, "chosen": out["chosen"], "decision": out["decision"],
                          "passing": [(x["tc"], x["wr"]) for x in passing]}, indent=1))
    elif stage == "holdout":
        sel = json.load(open(os.path.join(REP, "qgate-dev-selection.json")))
        if not sel.get("chosen"):
            print("No frozen candidate; holdout not evaluated."); return
        tc, wr = sel["chosen"]["tc"], sel["chosen"]["wr"]
        ex, ca, un = metrics(hold, None, None), metrics(hold, tc, wr), metrics(hold, 0.0, 9.9)
        # ungated: accept everything (every window passes to the rhythm model)
        un = metrics(hold, 0.0, 9.9)
        crit = {
            "1_af_sens_gt_existing": ca["af_hit"] > ex["af_hit"],
            "2_nsr_fa_rise_le_0.5pt": ca["nsr_fa_pct"] - ex["nsr_fa_pct"] <= 0.5,
            "3_unreadable_like_share_not_worse": ca["unreadable_like_share_pct"] <= ex["unreadable_like_share_pct"],
        }
        out = {"stage": "holdout (candidate frozen before this run)", "frozen_candidate": {"tc": tc, "wr": wr},
               "existing_gate": ex, "candidate": ca, "ungated_comparator": un, "criteria": crit,
               "result": "PASS" if all(crit.values()) else "FAIL",
               "note": "Screening-only retrospective evaluation on CPSC 2021; not clinical validation."}
        json.dump(out, open(os.path.join(REP, "qgate-holdout-result.json"), "w"), indent=1)
        print(json.dumps({k: out[k] for k in ("frozen_candidate", "criteria", "result")}, indent=1))
        print("existing", ex); print("candidate", ca); print("ungated", un)

if __name__ == "__main__":
    main(sys.argv[1])
