"""Screening coverage on a REAL database written by the product (read-only).

Run from cardia/:  CARDIA_DB=/path/to.db CARDIA_PHI_KEY=<key> python validation/coverage_report.py
Writes reports/programme-coverage.{json,md} for the database given.
"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agent import coverage  # noqa: E402

db = os.environ["CARDIA_DB"]
out = coverage.coverage("default")
out["database"] = os.path.basename(db)
rdir = os.path.join(ROOT, "reports")
json.dump(out, open(os.path.join(rdir, "programme-coverage.json"), "w"), indent=2)
with open(os.path.join(rdir, "programme-coverage.md"), "w") as f:
    f.write("# Screening coverage (real CinC 2017 records, product database)\n\n```json\n"
            + json.dumps(out, indent=2) + "\n```\n")
print(json.dumps(out, indent=2))
