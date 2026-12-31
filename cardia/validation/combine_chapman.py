"""Combine disjoint Chapman systematic samples (offsets 0/25/50/75/100/125 pre-dedupe + offsets 1/2/3/4/5/6/8/9/10/11/12/13/14/15/16/17/18/20/21/22/23/24/26/27/28/29/30/31 deduped,
step 151) into one external-results file. Rows must be unique by path;
overlap is an error, never silently deduplicated. Locked thresholds
are carried from the source files and must agree. No simulation."""
import collections, json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from validation.external_chapman_eval import wilson, auc

BASE = os.path.join(os.path.dirname(__file__), "..")
FILES = ["external-chapman-results.json", "external-chapman-offset25.json",
         "external-chapman-offset50.json",
         "external-chapman-results-offset75.json",
         "external-chapman-offset100.json",
         "external-chapman-offset125.json",
         "external-chapman-offset1.json",
         "external-chapman-offset2.json",
         "external-chapman-offset3.json",
         "external-chapman-offset4.json",
         "external-chapman-offset5.json",
         "external-chapman-offset6.json",
         "external-chapman-offset8.json",
         "external-chapman-offset9.json",
         "external-chapman-offset10.json",
         "external-chapman-offset11.json",
         "external-chapman-offset12.json",
         "external-chapman-offset13.json",
         "external-chapman-offset14.json",
         "external-chapman-offset15.json",
         "external-chapman-offset16.json",
         "external-chapman-offset17.json",
         "external-chapman-offset18.json",
         "external-chapman-offset20.json",
         "external-chapman-offset21.json",
         "external-chapman-offset22.json",
         "external-chapman-offset23.json",
         "external-chapman-offset24.json",
         "external-chapman-offset26.json",
         "external-chapman-offset27.json",
         "external-chapman-offset28.json",
         "external-chapman-offset29.json",
         "external-chapman-offset30.json",
         "external-chapman-offset31.json"]

def main():
    rows, seen, meta = [], set(), None
    for name in FILES:
        d = json.load(open(os.path.join(BASE, "reports", name)))
        if meta is None:
            meta = d
        assert d["model_version"] == meta["model_version"], name
        assert d["thresholds_locked"] == meta["thresholds_locked"], name
        assert d["hash_mismatches"] == 0, name
        for r in d["rows"]:
            assert r["path"] not in seen, f"overlap {r['path']}"
            seen.add(r["path"]); rows.append(r)
    summary = {}
    for g in sorted({r["group"] for r in rows}):
        rs = [r for r in rows if r["group"] == g]
        scored = [r for r in rs if r["afib_score"] is not None]
        summary[g] = {"n": len(rs),
                      "bands": dict(collections.Counter(r["band"] for r in rs)),
                      "coverage": round(len(scored) / len(rs), 4),
                      "high_rate_scored": round(
                          sum(r["band"] == "high" for r in scored)
                          / len(scored), 4) if scored else None}
    af = [r for r in rows if r["group"] == "AFIB" and r["afib_score"] is not None]
    af_all = [r for r in rows if r["group"] == "AFIB"]
    sr = [r for r in rows if r["group"] == "SR_only" and r["afib_score"] is not None]
    sens = sum(r["band"] == "high" for r in af)
    sens_b = sum(r["band"] in ("high", "borderline") for r in af)
    spec = sum(r["band"] != "high" for r in sr)
    metrics = {
        "auc_afib_vs_sr_only_scored": auc(
            [r["afib_score"] for r in af], [r["afib_score"] for r in sr]),
        "sensitivity_high_afib": [sens, len(af), wilson(sens, len(af))],
        "sensitivity_high_or_borderline_afib":
            [sens_b, len(af), wilson(sens_b, len(af))],
        "specificity_not_high_sr_only": [spec, len(sr), wilson(spec, len(sr))],
        "afib_missed_low": sum(r["band"] == "low" for r in af),
        "afib_coverage": [len(af), len(af_all), wilson(len(af), len(af_all))],
    }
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
    out = {"dataset": meta["dataset"],
           "universe_records": 45152,  # unique .hea; SHA256SUMS lists 46277 lines with duplicates
           "hash_mismatches": 0, "lead": "I", "fs": 500, "duration_s": 10,
           "model_version": meta["model_version"],
           "thresholds_locked": meta["thresholds_locked"],
           "sampling": "thirty-four disjoint systematic samples: every 151st .hea "
                       "from offsets 0, 25, 50, 75, 100, 125 (pre-dedupe universe) "
                       "and offsets 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 23, 24, 26, 27, 28, 29, 30, 31 (deduplicated universe; "
                       "offsets 7 and 19 discarded, overlapped pre-dedupe samples); "
                       "uniqueness asserted",
           "header_errata": [r["path"] for r in rows if r.get("header_erratum")],
           "sample_n": len(rows), "summary": summary, "metrics": metrics,
           "subgroups": subgroups, "rows": rows}
    path = os.path.join(BASE, "reports", "external-chapman-results-combined.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"combined n={len(rows)} unique={len(seen)}")
    for g, s in summary.items(): print(g, s)
    print(metrics); print(subgroups)

if __name__ == "__main__":
    main()
