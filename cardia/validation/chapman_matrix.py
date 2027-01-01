"""Emit the CI matrix for the Chapman per-offset runs, derived from combine_chapman.FILES so the
two cannot drift. Output: JSON list of {offset, file} for each committed systematic sample."""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
src = open(os.path.join(HERE, "combine_chapman.py"), encoding="utf-8").read()
files = [f for f in re.findall(r'"(external-chapman[^"]*\.json)"', src) if "combined" not in f]
rows = []
for f in files:
    m = re.search(r"offset(\d+)\.json$", f)
    off = int(m.group(1)) if m else 0
    # All 40 offsets use the deduplicated universe (reproducible from repository code).
    # The pre-dedupe sha-order variant is kept only to document the superseded 12,007 run.
    rows.append({"offset": off, "file": f, "universe": "dedup"})
print(json.dumps({"include": rows}))
