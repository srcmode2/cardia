"""PRE-REGISTERED test on the MIT-BIH Atrial Fibrillation Database (ambulatory, 2 leads, 250 Hz).
Source: Hugging Face mirror dronefreak/MIT-BIH-Atrial-Fibrillation, ODC-By 1.0, built from the
official PhysioNet package afdb-1.0.0.zip (mirror states every file matched SHA256SUMS.txt).

Not used to train anything here. The locked model was trained on CinC 2017 (see docs);
the candidate was trained on Chapman + PTB-XL (see hf_experiment.py). AFDB is new to both.

Data: 30 s windows whose whole span is one manual rhythm; windows in zero-filled blocks excluded.
Lead: ECG1 only (the card does not name it). ADC -> mV at 200 adu/mV, the WFDB default for gain 0,
stated on the dataset card as uncalibrated.
Locked model: at its native 250 Hz (what the product would receive).
Candidate: at 500 Hz (resample_poly x2), because it was trained at 500 Hz. Threshold 0.2032 is the
validation threshold recorded in hf-experiment.json. Nothing was tuned here.
Positives: AFIB (AF) and AFL (flutter). Negatives: N and J (other rhythms).

PASS RULE (written before the run): candidate high band must catch MORE AF windows AND MORE flutter
windows than the locked high band (score >= 0.15), and its other-rhythm false-alarm rate may rise by
at most 0.5 points. All results are reported. Windows are clustered within 25 records; a record-level
check is included as a second view and is not part of the pass rule.
"""
import collections, json, math, os, sys
import numpy as np
import pyarrow.parquet as pq
from scipy.signal import resample_poly
from huggingface_hub import hf_hub_download

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hf_experiment import features, predict_candidate
from agent import core

REPO, FILE = "dronefreak/MIT-BIH-Atrial-Fibrillation", "data/train-00000-of-00001.parquet"
ADC_PER_MV, FS_LOCKED = 200.0, 250
REP = os.path.join(BASE, "reports")
CAND = json.load(open(os.path.join(REP, "hf-experiment-candidate-model.json")))
CAND_THR = json.load(open(os.path.join(REP, "hf-experiment.json")))["thresholds_from_validation"]["replacement"]
LOCKED_HIGH = 0.15

def wilson(k, n):
    if not n:
        return None
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * (c - h), 2), round(100 * (c + h), 2)]

def rate(hit, mask):
    k, n = int((hit & mask).sum()), int(mask.sum())
    return {"hit": k, "n": n, "pct": round(100 * k / n, 2) if n else None, "ci95": wilson(k, n)}

def main():
    path = hf_hub_download(REPO, FILE, repo_type="dataset")
    skipped, rows = collections.Counter(), []
    pf = pq.ParquetFile(path)
    cols = ["record", "window", "signal", "rhythm", "in_unreadable_block"]
    for batch in pf.iter_batches(batch_size=128, columns=cols):
        for r in batch.to_pylist():
            if r["rhythm"] is None or r["in_unreadable_block"]:
                skipped["not_single_rhythm_or_unreadable"] += 1; continue
            if r["rhythm"] not in ("AFIB", "AFL", "J", "N"):
                skipped["other_label"] += 1; continue
            sig = np.asarray(r["signal"], dtype=float)
            if sig.ndim == 1:
                sig = sig.reshape(2, -1)
            elif sig.shape[0] != 2 and sig.shape[1] == 2:
                sig = sig.T
            if sig.shape[0] != 2 or not np.isfinite(sig[0]).all():
                skipped["bad_signal"] += 1; continue
            mv = sig[0] / ADC_PER_MV
            y = {"AFIB": 1, "AFL": 2, "J": 0, "N": 0}[r["rhythm"]]
            try:
                s = core.analyze(mv.tolist(), FS_LOCKED).get("afib_score")
            except Exception as e:
                skipped["locked_error:" + type(e).__name__] += 1; continue
            try:
                c = predict_candidate(CAND, features(resample_poly(mv, 2, 1, padtype="line"), 500))
            except Exception as e:
                skipped["candidate_error:" + type(e).__name__] += 1; continue
            rows.append((r["record"], y, np.nan if s is None else s, c))
    rec = np.array([x[0] for x in rows]); y = np.array([x[1] for x in rows])
    s = np.array([x[2] for x in rows], float); c = np.array([x[3] for x in rows], float)
    ok = ~np.isnan(s)
    neg, af, fl = (y == 0) & ok, (y == 1) & ok, (y == 2) & ok
    locked_hit = s >= LOCKED_HIGH
    cand_hit = c >= CAND_THR
    res = {"windows": int(len(rows)), "scored_by_locked": int(ok.sum()), "records": int(len(set(rec))),
           "skipped": {k: int(v) for k, v in skipped.items()}, "candidate_threshold": CAND_THR, "locked_threshold": LOCKED_HIGH,
           "locked_unreadable_windows": {"af": int(((y == 1) & ~ok).sum()), "flutter": int(((y == 2) & ~ok).sum())},
           "locked_high": {"af": rate(locked_hit, af), "flutter": rate(locked_hit, fl), "other_false_alarm": rate(locked_hit, neg)},
           "candidate_high": {"af": rate(cand_hit, af), "flutter": rate(cand_hit, fl), "other_false_alarm": rate(cand_hit, neg)}}
    A, B = res["locked_high"], res["candidate_high"]
    rise = B["other_false_alarm"]["pct"] - A["other_false_alarm"]["pct"]
    res["pass"] = bool(B["af"]["hit"] > A["af"]["hit"] and B["flutter"]["hit"] > A["flutter"]["hit"] and rise <= 0.5)
    res["false_alarm_rise_points"] = round(rise, 2)
    # record-level view (not the pass rule): a record counts as AF/flutter if most of its windows are
    recs = sorted(set(rec))
    def rec_hit(mask_fn, hit_arr):
        out = []
        for rr in recs:
            m = (rec == rr) & ok & mask_fn
            if m.any():
                out.append(hit_arr[m].mean() >= 0.5)
        return out
    n_af_recs = sum(1 for rr in recs if ((rec == rr) & ok & (y == 1)).any())
    res["record_level_afib_caught"] = {"locked": [int(sum(rec_hit(y == 1, locked_hit))), int(n_af_recs)],
                                       "candidate": [int(sum(rec_hit(y == 1, cand_hit))), int(n_af_recs)]}
    # POST-HOC (not the pass rule): every window, with locked-unreadable windows counted as misses.
    # The candidate has no quality gate, so it also scores windows the locked model refused.
    af_all, fl_all, neg_all = (y == 1), (y == 2), (y == 0)
    res["post_hoc_all_windows_unreadable_counts_as_miss"] = {
        "locked_high": {"af": rate(locked_hit, af_all), "flutter": rate(locked_hit, fl_all), "other_false_alarm": rate(locked_hit, neg_all)},
        "candidate_high": {"af": rate(cand_hit, af_all), "flutter": rate(cand_hit, fl_all), "other_false_alarm": rate(cand_hit, neg_all)}}
    print(json.dumps(res, indent=1))
    json.dump(res, open(os.path.join(REP, "hf-afdb-test.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
