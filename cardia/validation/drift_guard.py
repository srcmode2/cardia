"""Drift guard: compare a fresh re-run of a pre-registered analysis with the committed result.

Usage (from cardia/): python validation/drift_guard.py <committed.json> <fresh.json> <out.md>
Ignores timing and environment fields. Any other difference fails the guard (exit 1).
"""
import json, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from compare_reproduction import diff  # noqa: E402

IGNORE = {"seconds", "total_seconds", "stage1_seconds", "server_env"}


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in IGNORE}
    if isinstance(o, list):
        return [strip(x) for x in o]
    return o


def main(committed, fresh, out):
    a = strip(json.load(open(committed))); b = strip(json.load(open(fresh)))
    d = diff(a, b)
    verdict = "NO DRIFT" if not d else f"DRIFT ({len(d)} differences)"
    lines = ["# Drift guard", "", f"Committed: `{committed}`", f"Fresh re-run: `{fresh}`",
             f"Verdict: **{verdict}**", ""]
    lines += [f"- {x}" for x in d[:50]] if d else ["Every pre-registered count and endpoint reproduced exactly."]
    open(out, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(1 if d else 0)


if __name__ == "__main__":
    main(*sys.argv[1:4])
