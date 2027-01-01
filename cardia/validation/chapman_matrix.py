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
    pre_dedupe = off in (0, 25, 50, 75, 100, 125)
    rows.append({"offset": off, "file": f, "universe": "sha-order" if pre_dedupe else "dedup"})
print(json.dumps({"include": rows}))
