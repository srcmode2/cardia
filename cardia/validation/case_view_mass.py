"""Mass check of the clinician case view on REAL CinC 2017 recordings.

Ingests every public CinC 2017 record through the product's own ingest (core.ingest),
then builds the case view for every stored recording. Counts:
- how often the recomputed heart rate matches the stored one (within 1 bpm);
- how often the case is withheld, and why;
- any exception in the reasoning layer.
Nothing is simulated. The database is written outside the repo (LOAD_DIR).

Run from cardia/:  python validation/case_view_mass.py
Outputs: reports/case-view-mass.json and reports/case-view-mass.md
"""
import json, os, platform, sys, time
from collections import Counter

LOAD_DIR = os.environ.get("LOAD_DIR", "/home/claude/loadtest")
os.makedirs(LOAD_DIR, exist_ok=True)
os.environ.setdefault("CARDIA_DB", os.path.join(LOAD_DIR, "case_view_mass.db"))
if not os.environ.get("CARDIA_PHI_KEY") and not os.environ.get("CARDIA_PHI_KEYS"):
    from cryptography.fernet import Fernet
    os.environ["CARDIA_PHI_KEY"] = Fernet.generate_key().decode()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
from scipy.io import loadmat  # noqa: E402
from agent import core, case_view  # noqa: E402

LIMIT = int(os.environ.get("CASE_LIMIT", "0"))  # 0 = all
DATA = os.path.join(ROOT, "data", "training2017")


def main():
    t0 = time.time()
    names = sorted(f[:-4] for f in os.listdir(DATA) if f.endswith(".mat"))
    if LIMIT:
        names = names[:LIMIT]
    ingested, ingest_errors = [], Counter()
    for nm in names:
        sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
        pid = core.add_patient(f"cv-{nm}", 70, "F", consent_status="granted", consent_version="case-view-mass-v1")
        try:
            r = core.ingest(pid, sig, 300)
            ingested.append((nm, r["recording_id"]))
        except Exception as e:  # counted, never dropped silently
            ingest_errors[type(e).__name__] += 1
    t_ingest = time.time() - t0

    match = mismatch = withheld = reasoning_errors = no_check = 0
    hr_diffs = []
    bands = Counter(); withheld_reasons = Counter(); mismatch_examples = []
    t1 = time.time()
    for nm, rid in ingested:
        try:
            body = case_view.build_case(rid, "default")
        except Exception as e:
            reasoning_errors += 1
            withheld_reasons[f"exception:{type(e).__name__}"] += 1
            continue
        bands[body["band"]] += 1
        chk = body["recompute_check"]
        if not chk.get("performed"):
            no_check += 1
        elif chk["match"]:
            match += 1
            hr_diffs.append(abs(float(chk["recomputed_hr_bpm"]) - float(chk["stored_hr_bpm"])))
        else:
            mismatch += 1
            if len(mismatch_examples) < 20:
                mismatch_examples.append({"record": nm, "stored": chk["stored_hr_bpm"],
                                          "recomputed": chk["recomputed_hr_bpm"]})
        if body["reasoning"] is None:
            withheld += 1
            withheld_reasons[body.get("withheld", "unknown")[:80]] += 1
    t_case = time.time() - t1

    out = {
        "data": "CinC 2017 public recordings (all .mat in data/training2017)" if not LIMIT else f"first {LIMIT} CinC recordings",
        "records_listed": len(names),
        "ingested": len(ingested),
        "ingest_errors": dict(ingest_errors),
        "case_views_built": len(ingested) - reasoning_errors,
        "bands": dict(bands),
        "heart_rate_check": {"match": match, "mismatch": mismatch, "not_performed": no_check},
        "mismatch_examples": mismatch_examples,
        "hr_abs_difference_bpm": {
            "max": round(float(max(hr_diffs)), 4) if hr_diffs else None,
            "p99": round(float(np.percentile(hr_diffs, 99)), 4) if hr_diffs else None,
            "median": round(float(np.median(hr_diffs)), 4) if hr_diffs else None,
            "n": len(hr_diffs)},
        "withheld": withheld,
        "withheld_reasons": dict(withheld_reasons.most_common(10)),
        "reasoning_exceptions": reasoning_errors,
        "seconds": {"ingest": round(t_ingest, 1), "case_views": round(t_case, 1)},
        "hardware": {"platform": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version()},
        "note": "Ingest uses the product's own pipeline, so results describe the shipped code on public data. "
                "CinC records were used to train the shipped model, so band counts are not accuracy results.",
    }
    reports = os.path.join(ROOT, "reports")
    with open(os.path.join(reports, "case-view-mass.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(reports, "case-view-mass.md"), "w") as f:
        f.write(to_md(out))
    print(to_md(out))


def to_md(o):
    h = o["heart_rate_check"]
    L = ["# Case view mass check (real CinC 2017 recordings)\n",
         f"Data: {o['data']}. Ingested through the product's own pipeline. Hardware: {o['hardware']['cpus']} CPUs.\n",
         f"- Listed {o['records_listed']}, ingested {o['ingested']}, ingest errors {o['ingest_errors'] or 'none'}",
         f"- Case views built {o['case_views_built']}; reasoning exceptions {o['reasoning_exceptions']}",
         f"- Bands: {o['bands']}",
         f"- Heart-rate check (stored vs recomputed, 1 bpm tolerance): match {h['match']}, mismatch {h['mismatch']}, not performed {h['not_performed']}",
         f"- Withheld (reasoning not shown): {o['withheld']}; reasons {o['withheld_reasons'] or 'none'}",
         f"- Mismatch examples: {o['mismatch_examples'] or 'none'}",
         f"- Absolute difference, matched recordings: median {o['hr_abs_difference_bpm']['median']} bpm, p99 {o['hr_abs_difference_bpm']['p99']} bpm, max {o['hr_abs_difference_bpm']['max']} bpm (n={o['hr_abs_difference_bpm']['n']})",
         f"- Time: ingest {o['seconds']['ingest']} s, case views {o['seconds']['case_views']} s",
         f"\n{o['note']}\n"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
