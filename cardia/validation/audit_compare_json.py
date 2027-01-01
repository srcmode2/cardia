"""Audit step: compare a fresh result JSON with its committed copy and record identical=True/False.
Usage: python audit_compare_json.py <committed_copy> <fresh_copy> <label>"""
import json, os, sys
committed, fresh, label = sys.argv[1], sys.argv[2], sys.argv[3]
same = json.load(open(committed)) == json.load(open(fresh))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports", f"audit-ci-repro-{label}.txt")
open(out, "w").write(f"{label}: identical_to_committed={same}\n")
print(label, "identical_to_committed", same)
