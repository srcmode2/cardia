"""Per-record features for pre-registration v3 (qgate-preregistration-v3-chapman.md).
Same universe, offsets and loader as external_chapman_eval.py (deduplicated, step 151).
For each record: group, live quality score, template_corr and wander_ratio (engine2.sqi_features
on the full 500 Hz record), and the ungated AF score (rhythm_features -> AF model).
Writes reports/chapman-override-<offset>.json. Read-only with respect to the production model."""
import argparse, json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.join(HERE, "..")
sys.path.insert(0, BASE); sys.path.insert(0, HERE)
from external_chapman_eval import fetch, read_lead_i, CACHE, AFIB, AFLUTTER, SR
from engine2 import sqi_features, rhythm_features
from agent import core

def universe():
    heas = []
    for line in open(fetch("SHA256SUMS.txt")):
        parts = line.split()
        if len(parts) == 2 and parts[1].endswith(".hea"):
            heas.append(parts[1])
    return sorted(set(heas))

def group_of(dx):
    if AFIB in dx: return "AFIB"
    if AFLUTTER in dx: return "AFLUTTER"
    if dx == [SR]: return "SR_only"
    if SR in dx: return "SR_plus_other"
    return "OTHER_noSR"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offset", type=int, required=True)
    ap.add_argument("--step", type=int, default=151)
    args = ap.parse_args()
    sample = universe()[args.offset::args.step]
    out_rows, errors = [], []
    for hea in sample:
        rec_path = os.path.join(CACHE, hea[:-4])
        try:
            fetch(hea); fetch(hea[:-4] + ".mat")
            x, fs, comments, _ = read_lead_i(rec_path)
            x = np.asarray(x, float)
            dx = [d.strip() for d in comments.get("Dx", "").split(",") if d.strip()]
            sq = sqi_features(x, fs)
            q = float(core.MODELS["quality"].predict_proba([sq["_vec"]])[0, 1]) if np.all(np.isfinite(sq["_vec"])) else 1.0
            rhy = rhythm_features(x, fs)
            s = float(core.MODELS["afib"].predict_proba([rhy["_vec"]])[0, 1]) if (rhy is not None and np.all(np.isfinite(rhy["_vec"]))) else None
            out_rows.append({"record": hea[:-4], "group": group_of(dx), "fs": fs,
                             "quality_score": q, "template_corr": float(sq["template_corr"]),
                             "wander_ratio": float(sq["wander_ratio"]), "ungated_afib_score": s})
        except Exception as ex:
            errors.append({"record": hea[:-4], "error": type(ex).__name__})
    out = {"offset": args.offset, "step": args.step, "universe_records": len(universe()),
           "sample_n": len(sample), "rows": out_rows, "errors": errors,
           "model_version": core.META.get("model_version", "") or core.META.get("model_sha256", "")[:12]}
    path = os.path.join(BASE, "reports", f"chapman-override-{args.offset}.json")
    json.dump(out, open(path, "w"), indent=1)
    print(f"offset {args.offset}: rows {len(out_rows)} errors {len(errors)} -> {path}")

if __name__ == "__main__":
    main()
