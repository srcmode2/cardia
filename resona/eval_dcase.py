#!/usr/bin/env python3
"""Validate Resona's engine on REAL machine recordings.

Dataset: DCASE 2020 Task 2 development set (MIMII fan/pump), via the
Hugging Face redistribution LakoreAI/stgram-mfn-dcase2020-dev.
Original: Zenodo 3678171, CC BY-NC-SA 4.0 — evaluation only, no training,
no commercial use of the data itself.

Protocol (unsupervised, as in the challenge):
  baseline = train/ normal clips of one machine id
  test     = test/ normal + anomaly clips of the same id
  metric   = AUC of Resona distance (anomaly should score higher)
"""
import json, sys, urllib.request
from pathlib import Path
import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).parent))
from features import Baseline, feature_vector, auc, fused_score

ROOT = Path(__file__).parent
CACHE = ROOT / "data" / "dcase"
BASE = "https://huggingface.co/datasets/LakoreAI/stgram-mfn-dcase2020-dev/resolve/main"
MACHINES = ["fan", "pump"]
IDS = ["00", "02"]
N_TRAIN, N_TEST = 40, 30   # per class

def fetch(rel: str) -> Path:
    p = CACHE / rel
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"{BASE}/{rel}", p)
    return p

def load_vec(rel: str):
    sr, data = wavfile.read(fetch(rel))
    assert sr == 16000, (rel, sr)
    x = data.astype(np.float64) / 32768.0
    if x.ndim > 1: x = x[:, 0]
    vec, groups, _ = feature_vector(x, sr)
    return vec, groups

def prefetch():
    from concurrent.futures import ThreadPoolExecutor
    rels=[]
    for machine in MACHINES:
        for mid in IDS:
            rels += [f"{machine}/train/normal_id_{mid}_{i:08d}.wav" for i in range(N_TRAIN)]
            for label in ("normal","anomaly"):
                rels += [f"{machine}/test/{label}_id_{mid}_{i:08d}.wav" for i in range(N_TEST)]
    todo=[r for r in rels if not (CACHE/r).exists()]
    print(f"downloading {len(todo)} real clips...", flush=True)
    with ThreadPoolExecutor(max_workers=24) as ex:
        list(ex.map(fetch, todo))
    print("download complete", flush=True)

def main():
    prefetch()
    results = []
    for machine in MACHINES:
        for mid in IDS:
            train = [load_vec(f"{machine}/train/normal_id_{mid}_{i:08d}.wav")[0]
                     for i in range(N_TRAIN)]
            _, groups, _ = feature_vector(np.zeros(16000), 16000)
            base = Baseline(train)
            scores, labels = [], []
            for label, y in [("normal", 0), ("anomaly", 1)]:
                for i in range(N_TEST):
                    vec, _ = load_vec(f"{machine}/test/{label}_id_{mid}_{i:08d}.wav")
                    scores.append(fused_score(vec, groups, base)[0]); labels.append(y)
            a = auc(scores, labels)
            n_scores = [s for s,l in zip(scores,labels) if l==0]
            a_scores = [s for s,l in zip(scores,labels) if l==1]
            row = {"machine": machine, "machine_id": mid, "auc": round(a,4),
                   "_scores": scores, "_labels": labels,
                   "baseline_clips": N_TRAIN, "test_normal": N_TEST, "test_anomaly": N_TEST,
                   "median_distance_normal": round(float(np.median(n_scores)),3),
                   "median_distance_anomaly": round(float(np.median(a_scores)),3)}
            results.append(row)
            print(row, flush=True)
    # CLAP fusion over the same clips (embeddings via tools/embed.mjs)
    emb_path = ROOT / "data" / "clap_embeddings.json"
    if emb_path.exists():
        emb = json.loads(emb_path.read_text())
        def norm(v):
            v = np.array(v, float); return v / np.linalg.norm(v, axis=1, keepdims=True)
        for row in results:
            name = f"{row['machine']}_{row['machine_id']}"
            tr = norm(emb[name]["train"])
            te = np.concatenate([norm(emb[name]["normal"]), norm(emb[name]["anomaly"])])
            clap = np.mean(np.sort(1 - te @ tr.T, axis=1)[:, :3], axis=1)
            dtr = 1 - tr @ tr.T; np.fill_diagonal(dtr, 9)
            loo = np.mean(np.sort(dtr, axis=1)[:, :3], axis=1)
            phys = np.array(row["_scores"])
            fused = 0.5 * phys + 0.5 * clap / np.median(loo)
            row["physics_auc"] = row["auc"]
            row["clap_auc"] = round(auc(clap, row["_labels"]), 4)
            row["auc"] = round(auc(fused, row["_labels"]), 4)
            row["median_distance_normal"] = round(float(np.median(fused[:N_TEST])), 3)
            row["median_distance_anomaly"] = round(float(np.median(fused[N_TEST:])), 3)
    for row in results:
        row.pop("_scores"); row.pop("_labels")
    pooled = round(float(np.mean([r["auc"] for r in results])), 4)
    out = {
        "dataset": "DCASE 2020 Task 2 dev (MIMII fan/pump), Zenodo 3678171, CC BY-NC-SA 4.0, evaluation only",
        "protocol": "Unsupervised: baseline from train normal clips of same machine id; AUC on test normal vs anomaly",
        "engine": "Resona fused verdict: 50% log-mel/physics centre+kNN distance + 50% CLAP embedding kNN distance (k=3), each normalised by baseline leave-one-out median. No training on this data.",
        "results": results, "mean_auc": pooled,
    }
    (ROOT / "data" / "validation.json").write_text(json.dumps(out, indent=2))
    print("MEAN AUC", pooled)

if __name__ == "__main__":
    main()

