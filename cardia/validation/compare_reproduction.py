"""Compare regenerated CinC outputs with the committed copies.

Usage (from cardia/): python validation/compare_reproduction.py <committed_dir> <new_dir>
Writes reports/cinc-reproduction-check.md with an explicit verdict per file.
"""
import json, os, sys

FILES = ["confusion_cinc_oof.json", "model-validation-results.json"]


def canon(path):
    with open(path) as f:
        return json.load(f)


def diff(a, b, path=""):
    out = []
    if type(a) != type(b):
        return [f"{path}: type {type(a).__name__} vs {type(b).__name__}"]
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}/{k}: missing on one side")
            else:
                out += diff(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f"{path}: length {len(a)} vs {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f"{path}[{i}]")
    elif isinstance(a, float):
        if abs(a - b) > 1e-9:
            out.append(f"{path}: {a} vs {b}")
    elif a != b:
        out.append(f"{path}: {a!r} vs {b!r}")
    return out


def main(committed, new):
    lines = ["# CinC regeneration check\n",
             "Regenerated from public CinC 2017 files with the committed pipeline (seeded, 5-fold, random_state=7). "
             "Compared with the committed copies.\n"]
    for name in FILES:
        c = os.path.join(committed, name); n = os.path.join(new, name)
        if not os.path.exists(c) or not os.path.exists(n):
            lines.append(f"- {name}: MISSING ({'committed' if not os.path.exists(c) else 'regenerated'} file absent)")
            continue
        d = diff(canon(c), canon(n))
        if not d:
            lines.append(f"- {name}: IDENTICAL")
        else:
            lines.append(f"- {name}: DIFFERS ({len(d)} differences, first 10 below)")
            lines += [f"  - {x}" for x in d[:10]]
    out = os.path.join("reports", "cinc-reproduction-check.md")
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
