"""Pooled vs stock connection equivalence on REAL CinC 2017 records.

The mass harness claims its pooled connection path gives the same bands and
task kinds as the stock path. Pooled mode had been broken against current core
(closed shared connection). This script runs the harness's own scenario worker
in two separate processes (stock and pooled; the pooled patch is process-wide)
on the same 160 real records (40 per class, REFERENCE.csv order) and compares.

Run from cardia/:  python validation/pooled_equivalence_check.py
Writes reports/pooled-equivalence-check.{json,md}
"""
import csv, json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cryptography.fernet import Fernet  # noqa: E402

labels = [(r[0], r[1]) for r in csv.reader(open(os.path.join(ROOT, "data/training2017/REFERENCE.csv")))]
items = []
for lab in "NAO~":
    items += [(n, l) for n, l in labels if l == lab][:40]

CHILD = r'''
import json, sys
sys.path.insert(0, "validation")
import mass_real_data_test as m
scenario, items = json.loads(sys.argv[1])
_, rows = m.scenario_worker((scenario, [tuple(x) for x in items]))
print(json.dumps(rows))
'''
env = dict(os.environ, CARDIA_PHI_KEY=Fernet.generate_key().decode())
results = {}
for sc in ["stock_distinct_unknown", "pooled_distinct_unknown"]:
    out = subprocess.run([sys.executable, "-c", CHILD, json.dumps([sc, items])],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=3000)
    if out.returncode != 0:
        raise SystemExit(f"{sc} failed:\n{out.stderr[-1500:]}")
    results[sc] = json.loads(out.stdout.strip().splitlines()[-1])

stock = {r["name"]: r for r in results["stock_distinct_unknown"]}
pooled = {r["name"]: r for r in results["pooled_distinct_unknown"]}
band_mismatch = [n for n in stock if stock[n]["band"] != pooled[n]["band"]]
task_mismatch = [n for n in stock if [t for t in stock[n]["tasks"] if t != "low_band_audit"]
                 != [t for t in pooled[n]["tasks"] if t != "low_band_audit"]]
score_mismatch = [n for n in stock if stock[n]["afib_score"] != pooled[n]["afib_score"]]
report = {
    "data": "CinC 2017 REFERENCE.csv, 40 per class (N, A, O, ~), real records",
    "n": len(stock),
    "stock_bands": {b: sum(1 for r in stock.values() if r["band"] == b) for b in sorted({r["band"] for r in stock.values()})},
    "band_mismatches": len(band_mismatch),
    "task_kind_mismatches_excl_audit_sampling": len(task_mismatch),
    "afib_score_mismatches": len(score_mismatch),
    "verdict": "EQUIVALENT" if not (band_mismatch or task_mismatch or score_mismatch) else "DIFFERS",
}
rdir = os.path.join(ROOT, "reports")
json.dump(report, open(os.path.join(rdir, "pooled-equivalence-check.json"), "w"), indent=2)
with open(os.path.join(rdir, "pooled-equivalence-check.md"), "w") as f:
    f.write("# Pooled vs stock connection equivalence (real CinC 2017 records)\n\n```json\n"
            + json.dumps(report, indent=2) + "\n```\n")
print(json.dumps(report, indent=2))
if report["verdict"] != "EQUIVALENT":
    raise SystemExit(1)
