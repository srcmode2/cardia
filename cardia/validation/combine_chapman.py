"""Combine disjoint Chapman systematic samples (offsets 0/25/50/75/100/125 pre-dedupe + offsets 1/2/3/4/5/6/8/9/10/11/12/13/14/15/16/17/18/20/21/22/23/24/26/27/28/29/30/31/33/34/35/36/37/38 deduped,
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
         "external-chapman-offset31.json",
         "external-chapman-offset33.json",
         "external-chapman-offset34.json",
         "external-chapman-offset35.json",
         "external-chapman-offset36.json",
         "external-chapman-offset37.json",
         "external-chapman-offset38.json"]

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
        # Intention-to-diagnose: unreadable counts as not detected.
        # This is the headline screening denominator; scored-only
        # sensitivity flatters by exactly the rejection rate.
        "itd_sensitivity_high_afib":
            [sens, len(af_all), wilson(sens, len(af_all))],
        "itd_sensitivity_high_or_borderline_afib":
            [sens_b, len(af_all), wilson(sens_b, len(af_all))],
    }
    # Rejected-cohort characterisation: who gets no score, by group.
    def _cov(part):
        if not part:
            return None
        k = sum(r["afib_score"] is not None for r in part)
        return [k, len(part), wilson(k, len(part))]
    def _med(vals):
        vals = sorted(vals)
        if not vals:
            return None
        m = len(vals) // 2
        return round(vals[m] if len(vals) % 2
                     else (vals[m - 1] + vals[m]) / 2, 4)
    rejected = {}
    for g in sorted({r["group"] for r in rows}):
        rs = [r for r in rows if r["group"] == g]
        rej = [r for r in rs if r["afib_score"] is None]
        sco = [r for r in rs if r["afib_score"] is not None]
        def _char(part):
            ages = [r["age"] for r in part if r.get("age") is not None]
            return {"n": len(part),
                    "age_median": _med(ages),
                    "age_ge65": [sum(a >= 65 for a in ages), len(ages)],
                    "sex": dict(collections.Counter(
                        r.get("sex") for r in part)),
                    "quality_median": _med(
                        [r["quality_score"] for r in part
                         if r.get("quality_score") is not None]),
                    "extra_dx_median": _med(
                        [max(len(r.get("dx") or []) - 1, 0) for r in part])}
        rejected[g] = {"n": len(rs), "rejected": len(rej),
                       "rejection_rate": round(len(rej) / len(rs), 4),
                       "coverage": round(len(sco) / len(rs), 4),
                       "rejected_char": _char(rej),
                       "scored_char": _char(sco),
                       "coverage_age_ge65": _cov(
                           [r for r in rs if r.get("age") is not None
                            and r["age"] >= 65]),
                       "coverage_age_lt65": _cov(
                           [r for r in rs if r.get("age") is not None
                            and r["age"] < 65]),
                       "coverage_female": _cov(
                           [r for r in rs if r.get("sex") == "Female"]),
                       "coverage_male": _cov(
                           [r for r in rs if r.get("sex") == "Male"])}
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
    universe_records = sorted({d["universe_records"] for d in (json.load(open(os.path.join(BASE, "reports", n))) for n in FILES)})
    assert len(universe_records) == 1, universe_records
    universe_records = universe_records[0]
    out = {"dataset": meta["dataset"],
           "universe_records": universe_records,  # unique .hea names in SHA256SUMS
           "hash_mismatches": 0, "lead": "I", "fs": 500, "duration_s": 10,
           "model_version": meta["model_version"],
           "thresholds_locked": meta["thresholds_locked"],
           "sampling": "forty disjoint systematic samples of the deduplicated, sorted .hea universe: "
                       "every 151st record from offsets 0, 25, 50, 75, 100, 125 and offsets "
                       "1-6, 8-18, 20-24, 26-31, 33-38 (offsets 7, 19, 32 not used); "
                       "uniqueness asserted. Recomputed 2027-01-01 with the current code; "
                       "the earlier pre-dedupe run (n=12,007) is superseded.",
           "header_errata": [r["path"] for r in rows if r.get("header_erratum")],
           "sample_n": len(rows), "summary": summary, "metrics": metrics,
           "rejected_cohort": rejected,
           "subgroups": subgroups, "rows": rows}
    path = os.path.join(BASE, "reports", "external-chapman-results-combined.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"combined n={len(rows)} unique={len(seen)}")
    for g, s in summary.items(): print(g, s)
    print(metrics); print(subgroups)
    print("rejected AFIB:", rejected.get("AFIB"))

if __name__ == "__main__":
    main()
