"""READ-ONLY diagnostic for the Cardia quality-gate mission (Phases 1-3).

Re-runs the exact window selection of hf_cpsc_test.py (same recordings, lead I, mV units rule,
30 s windows, AF/NSR labels from rhythm_episodes, up to 20 windows per recording) and for every
sampled window records:
  - the live gate result from core.analyze, and any exception it raised
  - an independent re-trace of the gate, split into its three unreadable routes:
      nonfinite_sqi | quality_reject | too_few_beats  (a window with no route is "accepted")
  - the SQI feature vector and the quality-model score
  - the rhythm features and the UNGATED AF score (diagnostic only; not a gate decision)
  - the candidate score (no quality gate), using the pre-registered candidate model and threshold
It changes no production file, model, threshold or configuration.

Outputs: reports/qgate-windows.csv (one row per sampled window) and reports/qgate-diagnostic.json.
Phase 1 check: the counts are compared with reports/hf-cpsc-test.json and must match.
"""
import collections, csv, json, os, sys, tempfile
from multiprocessing import Pool
import numpy as np
import pyarrow.parquet as pq
from scipy.signal import resample_poly
from huggingface_hub import hf_hub_download

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "..")
sys.path.insert(0, BASE)
sys.path.insert(0, HERE)
from hf_cpsc_test import REPO, SUB, REC_N, WIN, PER_REC, FS, CAND, CAND_THR, LOCKED_HIGH, wilson
from hf_experiment import features, predict_candidate
from engine2 import sqi_features, rhythm_features
from agent import core

REP = os.path.join(BASE, "reports")
SQI_KEYS = ["clip_frac", "flat_frac", "wander_ratio", "qrs_band_ratio", "muscle_ratio",
            "line_ratio", "kurtosis", "template_corr", "amp_cv", "beat_rate", "range"]

def trace_gate(x):
    """Independent re-trace of core.analyze's gate order. Returns (reason, fields)."""
    f = {}
    sqi = sqi_features(x, FS)
    for k in SQI_KEYS:
        f["sqi_" + k] = sqi[k]
    if not np.all(np.isfinite(sqi["_vec"])):
        reason, q = "nonfinite_sqi", 1.0
    else:
        q = float(core.MODELS["quality"].predict_proba([sqi["_vec"]])[0, 1])
        reason = "quality_reject" if q >= core.META["quality_reject_t"] else None
    f["quality_score"] = q
    rhy = None
    try:
        rhy = rhythm_features(x, FS)
    except Exception as ex:
        f["rhythm_error"] = type(ex).__name__
    if rhy is not None and np.all(np.isfinite(rhy["_vec"])):
        f["beats"] = rhy["beats"]
        f["heart_rate_bpm"] = rhy["heart_rate_bpm"]
        f["rr_cv"] = rhy["rr_cv"]
        f["ungated_afib_score"] = float(core.MODELS["afib"].predict_proba([rhy["_vec"]])[0, 1])
    else:
        f["ungated_afib_score"] = None
        if reason is None:
            reason = "too_few_beats"
    return reason, f

def work(meta):
    rows, status = [], collections.Counter()
    tmp = tempfile.mkdtemp()
    try:
        ann_p = hf_hub_download(REPO, meta["annotations_path"], repo_type="dataset", local_dir=tmp)
        pq_p = hf_hub_download(REPO, meta["parquet_path"], repo_type="dataset", local_dir=tmp)
        ann = json.load(open(ann_p, encoding="utf-8"))
        t = pq.read_table(pq_p)
        units = (t.schema.metadata or {}).get(b"units", b"").decode(errors="replace").strip()
        if units != "mV":
            return rows, {"units_not_mV:" + (units or "missing")}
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
            return rows, status | {"record_no_eligible_windows": 1}
        pick = sorted(set(np.linspace(0, len(elig) - 1, min(PER_REC, len(elig))).round().astype(int)))
        for i in pick:
            s, y = elig[i]
            x = x_all[s:s + WIN]
            r = {"recording_name": meta["recording_name"], "window_start": int(s), "label": int(y)}
            if not np.isfinite(x).all():
                status["window_nonfinite"] += 1
                continue
            try:
                live = core.analyze(x.tolist(), FS)
                r["locked_band"] = live.get("band")
                r["locked_score"] = live.get("afib_score")
                r["locked_error"] = ""
            except Exception as ex:
                r["locked_band"], r["locked_score"] = "error", None
                r["locked_error"] = type(ex).__name__
                status["locked_error:" + type(ex).__name__] += 1
            try:
                reason, f = trace_gate(x)
            except Exception as ex:
                reason, f = "trace_error:" + type(ex).__name__, {}
                status["trace_error:" + type(ex).__name__] += 1
            if r["locked_error"]:
                reason = "input_error:" + r["locked_error"]
            r["gate_reason"] = reason or "accepted"
            r["gate_agrees_with_live"] = int((reason is not None) == (r["locked_band"] == "unreadable"))
            r.update(f)
            try:
                c = predict_candidate(CAND, features(resample_poly(x, 2, 1, padtype="line"), 500))
            except Exception as ex:
                c = np.nan
                status["candidate_error:" + type(ex).__name__] += 1
            r["candidate_score"] = c
            rows.append(r)
        status["recording_used"] += 1
        return rows, status
    finally:
        for fn in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, fn))
            except OSError:
                pass

def med_iqr(vals):
    v = np.array([a for a in vals if a is not None and np.isfinite(a)], float)
    if not len(v):
        return None
    return [round(float(np.median(v)), 4), round(float(np.percentile(v, 25)), 4), round(float(np.percentile(v, 75)), 4)]

def rate(hit, mask):
    k, n = int((hit & mask).sum()), int(mask.sum())
    return {"hit": k, "n": n, "pct": round(100 * k / n, 2) if n else None, "ci95": wilson(k, n)}

def main():
    idx = [json.loads(l) for l in open(hf_hub_download(REPO, f"metadata/{SUB}.jsonl", repo_type="dataset"), encoding="utf-8") if l.strip()]
    idx = sorted(idx, key=lambda m: m["recording_name"])
    # QGATE_SET=untouched: recordings never used by any earlier test (index >= REC_N)
    untouched = os.environ.get("QGATE_SET") == "untouched"
    idx = idx[REC_N:] if untouched else idx[:REC_N]
    suffix = "-untouched" if untouched else ""
    rows, status = [], collections.Counter()
    with Pool(os.cpu_count()) as p:
        for r, st in p.imap_unordered(work, idx, chunksize=4):
            rows += r
            status.update(st)
    rows.sort(key=lambda r: (r["recording_name"], r["window_start"]))
    fields = sorted({k for r in rows for k in r})
    with open(os.path.join(REP, f"qgate-windows{suffix}.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    y = np.array([r["label"] for r in rows])
    s = np.array([np.nan if r.get("locked_score") is None else r["locked_score"] for r in rows], float)
    c = np.array([r["candidate_score"] for r in rows], float)
    ok = ~np.isnan(s)
    locked_hit, cand_hit = s >= LOCKED_HIGH, c >= CAND_THR
    af, neg = (y == 1) & ok, (y == 0) & ok
    reasons = np.array([r["gate_reason"] for r in rows])
    rec = np.array([r["recording_name"] for r in rows])
    agree = np.array([r["gate_agrees_with_live"] for r in rows])

    by_reason = collections.Counter((r["gate_reason"], r["label"]) for r in rows)
    sqi_split = {}
    for lab, lname in ((1, "AF"), (0, "NSR")):
        for grp, m in (("accepted", reasons == "accepted"), ("rejected", reasons != "accepted")):
            mask = (y == lab) & m
            sqi_split[f"{lname}_{grp}"] = {k: med_iqr([rows[i].get(k) for i in np.where(mask)[0]]) for k in
                                           ["sqi_" + q for q in SQI_KEYS] + ["quality_score", "ungated_afib_score"]}

    af_rej = (y == 1) & (reasons != "accepted")
    rec_af_rej = {}
    for r_ in sorted(set(rec)):
        m = (rec == r_) & (y == 1)
        if m.any():
            rec_af_rej[r_] = round(float((m & (reasons != "accepted")).sum() / m.sum()), 3)
    ungated = np.array([r.get("ungated_afib_score") if r.get("ungated_afib_score") is not None else np.nan for r in rows], float)

    if untouched:
        base = None
    else:
        base = json.load(open(os.path.join(REP, "hf-cpsc-test.json")))
    mine = {
        "windows": int(len(rows)),
        "scored_by_locked": int(ok.sum()),
        "records_with_windows": int(len(set(rec))),
        "locked_unreadable_windows": {"af": int(((y == 1) & ~ok).sum()), "normal": int(((y == 0) & ~ok).sum())},
        "locked_high_af_hit": int((af & locked_hit).sum()),
        "locked_high_normal_fa_hit": int((neg & locked_hit).sum()),
        "candidate_af_hit": int((af & cand_hit).sum()),
        "candidate_normal_fa_hit": int((neg & cand_hit).sum()),
    }
    expected = {} if untouched else {
        "windows": base["windows"], "scored_by_locked": base["scored_by_locked"],
        "records_with_windows": base["records_with_windows"],
        "locked_unreadable_windows": base["locked_unreadable_windows"],
        "locked_high_af_hit": base["locked_high"]["af"]["hit"],
        "locked_high_normal_fa_hit": base["locked_high"]["normal_false_alarm"]["hit"],
        "candidate_af_hit": base["candidate_high"]["af"]["hit"],
        "candidate_normal_fa_hit": base["candidate_high"]["normal_false_alarm"]["hit"],
    }
    out = {
        "purpose": "READ-ONLY Phase 1-3 diagnostic of the live quality gate on CPSC 2021 windows",
        "set": f"first {REC_N} recordings by name (same as hf_cpsc_test.py)",
        "status": {k: int(v) for k, v in status.items()},
        "phase1_reproduction": {"mine": mine, "baseline_hf_cpsc_test_json": expected,
                                "matches_baseline": (mine == expected) if base else None},
        "gate_trace_agrees_with_live_pct": round(100 * float(agree.mean()), 3) if len(agree) else None,
        "live_locked_rates_recomputed": {"af": rate(locked_hit, af), "normal_false_alarm": rate(locked_hit, neg)},
        "rejections_by_reason_and_label": {f"{k[0]}|{'AF' if k[1] == 1 else 'NSR'}": int(v) for k, v in sorted(by_reason.items())},
        "sqi_median_iqr_by_label_and_gate": sqi_split,
        "af_recordings_by_share_of_windows_rejected": rec_af_rej,
        "diagnostic_only_ungated_afib_score_on_rejected_af_windows": {
            "n_with_rhythm_vector": int(np.sum(~np.isnan(ungated) & af_rej)),
            "n_ge_locked_high_threshold": int(np.sum((ungated >= LOCKED_HIGH) & af_rej)),
            "n_rejected_af": int(af_rej.sum())},
        "note": "Diagnostic only. Ungated scores are NOT a gate decision and are not used to evaluate any gate.",
    }
    json.dump(out, open(os.path.join(REP, f"qgate-diagnostic{suffix}.json"), "w"), indent=1, default=float)
    print(json.dumps({k: out[k] for k in ("status", "phase1_reproduction", "rejections_by_reason_and_label")}, indent=1, default=float))

if __name__ == "__main__":
    main()
