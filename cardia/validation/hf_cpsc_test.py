"""PRE-REGISTERED test on CPSC 2021 paroxysmal-AF recordings (real Holter-type ambulatory ECGs,
leads I and II, 250 Hz), from the Hugging Face release dayveedd/ecg-af-250hz.
Source dataset: PhysioNet CPSC 2021, CC BY 4.0. Neither model was trained on it.

SET (fixed before the run): the first 1000 recordings by recording_name, sorted. Not chosen by outcome.
LEAD: channel_0_I. Units: the parquet footer must say "mV"; otherwise the recording is skipped and counted.
WINDOWS: non-overlapping 30 s (7500 samples at 250 Hz). Up to 20 windows per recording, evenly spaced
across the eligible windows (fixed before the run, to bound CI time).
LABELS from rhythm_episodes, never from beat symbols (beats carry only N/V here):
  AF window     = the whole window lies inside one episode with rhythm_type "AF"
  Normal window = the whole window lies inside one episode with rhythm_type "NSR"
  anything else = excluded (no flutter label exists in this set; windows across boundaries excluded)
LOCKED: core.analyze at 250 Hz; high band = afib_score >= 0.15.
CANDIDATE: features at 500 Hz (resample x2), threshold 0.2032 (validation threshold in hf-experiment.json).

PASS RULE (same as the AFDB test): the candidate's high band must catch MORE AF windows than the locked
high band (scored windows), and its normal-window false-alarm rate may rise by at most 0.5 points.
Flutter is not labelled in this set and is not part of the rule. A post-hoc view counts locked-unreadable
windows as misses; it is descriptive only. Record-level results are reported as well.
"""
import collections, json, math, os, sys, tempfile
from multiprocessing import Pool
import numpy as np
import pyarrow.parquet as pq
from scipy.signal import resample_poly
from huggingface_hub import hf_hub_download

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hf_experiment import features, predict_candidate

REPO = "dayveedd/ecg-af-250hz"
SUB = "cpsc-2021-paroxysmal-af-event-detection-dataset"
REC_N, WIN, PER_REC, FS = 1000, 7500, 20, 250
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

def work(meta):
    from agent import core
    out, status = [], collections.Counter()
    tmp = tempfile.mkdtemp()
    try:
        ann_p = hf_hub_download(REPO, meta["annotations_path"], repo_type="dataset", local_dir=tmp)
        pq_p = hf_hub_download(REPO, meta["parquet_path"], repo_type="dataset", local_dir=tmp)
        ann = json.load(open(ann_p, encoding="utf-8"))
        t = pq.read_table(pq_p)
        units = (t.schema.metadata or {}).get(b"units", b"").decode(errors="replace").strip()
        if units != "mV":
            return out, {"units_not_mV:" + (units or "missing")}
        x_all = np.asarray(t.column("channel_0_I").to_numpy(zero_copy_only=False), float)
        eps = ann.get("rhythm_episodes") or []
        elig = []
        for s in range(0, len(x_all) - WIN + 1, WIN):
            e_ = s + WIN
            ep = [q for q in eps if q["start_sample"] <= s and q["end_sample"] >= e_]
            if len(ep) != 1 or ep[0]["rhythm_type"] not in ("AF", "NSR"):
                status["window_excluded_label"] += 1
                continue
            elig.append((s, 1 if ep[0]["rhythm_type"] == "AF" else 0))
        if not elig:
            return out, status | {"record_no_eligible_windows": 1}
        pick = sorted(set(np.linspace(0, len(elig) - 1, min(PER_REC, len(elig))).round().astype(int)))
        for i in pick:
            s, y = elig[i]
            x = x_all[s:s + WIN]
            if not np.isfinite(x).all():
                status["window_nonfinite"] += 1; continue
            try:
                sc = core.analyze(x.tolist(), FS).get("afib_score")
            except Exception as ex:
                sc = None; status["locked_error:" + type(ex).__name__] += 1
            try:
                c = predict_candidate(CAND, features(resample_poly(x, 2, 1, padtype="line"), 500))
            except Exception as ex:
                status["candidate_error:" + type(ex).__name__] += 1; continue
            out.append((meta["recording_name"], y, np.nan if sc is None else sc, c))
        status["recording_used"] += 1
        return out, status
    finally:
        for f in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, f))
            except OSError:
                pass

def rate(hit, mask):
    k, n = int((hit & mask).sum()), int(mask.sum())
    return {"hit": k, "n": n, "pct": round(100 * k / n, 2) if n else None, "ci95": wilson(k, n)}

def main():
    idx = [json.loads(l) for l in open(hf_hub_download(REPO, f"metadata/{SUB}.jsonl", repo_type="dataset"), encoding="utf-8") if l.strip()]
    idx = sorted(idx, key=lambda m: m["recording_name"])[:REC_N]
    rows, status = [], collections.Counter()
    with Pool(os.cpu_count()) as p:
        for r, st in p.imap_unordered(work, idx, chunksize=4):
            rows += r
            status.update(st)
    rec = np.array([r[0] for r in rows]); y = np.array([r[1] for r in rows])
    s = np.array([r[2] for r in rows], float); c = np.array([r[3] for r in rows], float)
    ok = ~np.isnan(s)
    locked_hit, cand_hit = s >= LOCKED_HIGH, c >= CAND_THR
    af, neg = (y == 1) & ok, (y == 0) & ok
    res = {"set": f"first {REC_N} recordings by name", "recordings_listed": len(idx),
           "status": {k: int(v) for k, v in status.items()},
           "windows": int(len(rows)), "scored_by_locked": int(ok.sum()),
           "records_with_windows": int(len(set(rec))),
           "locked_unreadable_windows": {"af": int(((y == 1) & ~ok).sum()), "normal": int(((y == 0) & ~ok).sum())},
           "candidate_threshold": CAND_THR, "locked_threshold": LOCKED_HIGH,
           "locked_high": {"af": rate(locked_hit, af), "normal_false_alarm": rate(locked_hit, neg)},
           "candidate_high": {"af": rate(cand_hit, af), "normal_false_alarm": rate(cand_hit, neg)}}
    A, B = res["locked_high"], res["candidate_high"]
    rise = B["normal_false_alarm"]["pct"] - A["normal_false_alarm"]["pct"]
    res["false_alarm_rise_points"] = round(rise, 2)
    res["pass"] = bool(B["af"]["hit"] > A["af"]["hit"] and rise <= 0.5)
    af_all, neg_all = (y == 1), (y == 0)
    res["post_hoc_all_windows_unreadable_counts_as_miss"] = {
        "locked_high": {"af": rate(locked_hit, af_all), "normal_false_alarm": rate(locked_hit, neg_all)},
        "candidate_high": {"af": rate(cand_hit, af_all), "normal_false_alarm": rate(cand_hit, neg_all)}}
    recs = sorted(set(rec))
    af_recs = [r_ for r_ in recs if ((rec == r_) & af_all).any()]
    def rec_caught(hit):
        return int(sum(((rec == r_) & af_all & hit).sum() >= 0.5 * ((rec == r_) & af_all).sum() for r_ in af_recs))
    res["record_level_af_caught"] = {"locked": [rec_caught(locked_hit), len(af_recs)],
                                     "candidate": [rec_caught(cand_hit), len(af_recs)]}
    print(json.dumps(res, indent=1))
    json.dump(res, open(os.path.join(REP, "hf-cpsc-test.json"), "w"), indent=1)

if __name__ == "__main__":
    main()
