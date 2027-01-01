"""Audit step: compare a fresh hf_experiment.json with the committed copy.
Usage: python audit_compare_hf_experiment.py <committed_copy> <fresh_copy>"""
import json, os, sys
committed, fresh = sys.argv[1], sys.argv[2]
a, b = json.load(open(committed)), json.load(open(fresh))
same = a == b
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports", "audit-ci-hf-experiment-reproduction.txt")
with open(out, "w") as fh:
    fh.write(f"identical_to_committed={same}\n")
print("identical_to_committed", same)
