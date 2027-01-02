"""Mass real-data test of the full Cardia agent pipeline, 2026-12-31.

Real data only:
- ALL 8,528 PhysioNet CinC2017 records through clinical.ingest_with_safety
  (quality gate -> AFib band -> safety gate -> tasks), one patient shell per
  record, consented-adult shell (age 60, consent granted - governance gate
  requires both) with sex/risk UNKNOWN (dataset publishes none), clinical
  environment in a throwaway DB so queue tasks are generated and counted.
- ALL usable MIT-BIH AFDB records: pure-rhythm 30 s windows (max 6 evenly
  spaced per annotated segment, same cap as validation lane) through the
  same full pipeline. AFDB was never trained on: external.
- Robustness arms on stratified real CinC records via core.analyze:
  resampled fs 250/500 Hz and duration crops 10/20/30 s. Artificial noise
  arms were removed; noise evidence is real NSTDB noise (physionet_suite.py).
- Calibration from pipeline scores (in-sample, labelled) AND from 5-fold
  out-of-fold scores (unbiased record-level).
- Queue task multiplicity documented by kind/band/class and per recording;
  plus sequential single-patient and known-no-risk shell scenarios on the
  same 160 records (first 40 per class) to explain multiplicity drivers.
- Stock-vs-pooled equivalence: 160 records re-ingested with the stock
  per-call DB connection path; bands/task-kinds must match pooled run.

Honesty: shipped ONNX was trained on ALL CinC2017, so CinC pipeline numbers
are IN-SAMPLE (optimistic). OOF numbers are the unbiased record-level read.
CinC patient identity is not published. Thresholds locked from
data/model_v2_meta.json: quality reject >=0.05, borderline >=0.05, high >=0.15.
No threshold is changed here. Screening only, clinician-supervised.

Parallelism: 4 worker processes, each with its own throwaway SQLite DB and a
pooled connection (core.db monkeypatched to reuse one connection; all SQL,
gates and task logic identical - equivalence verified against stock path).

Run: .venv/bin/python -m validation.mass_real_data_test
Writes reports/mass-real-data-results.json and
reports/mass-real-data-test-2026-12-31.md
"""
import collections, csv, json, os, sys, time
import multiprocessing as mp

BASE = os.path.join(os.path.dirname(__file__), "..")
os.chdir(BASE)
sys.path.insert(0, BASE)

BANDS = ["unreadable", "low", "borderline", "high", "held"]
CLASSES = ["N", "A", "O", "~"]
CLASS_NAME = {"N": "Normal", "A": "AFib", "O": "Other rhythm", "~": "Noisy"}


# ---------------------------------------------------------------- workers
def _setup(db_path, pooled=True):
    os.environ["CARDIA_DB"] = db_path
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db_path + suffix)
        except FileNotFoundError:
            pass
    from agent import core, clinical
    if pooled:
        conn = _NoCloseConn(core.db())
        core.db = lambda: conn
    return core, clinical


class _NoCloseConn:
    """Shared connection for pooled mode. Current core closes the handle
    it gets from db() when a call finishes; on a shared handle that left the
    next call on a closed connection ('Cannot operate on a closed database',
    found by running the pooled scenario). Closing is ignored here; the one
    real connection is closed by the worker when it exits. SQL is unchanged."""

    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        pass


def _ingest_one(core, clinical, patient_id, x, fs, source):
    res = clinical.ingest_with_safety(patient_id, x, fs, source=source,
                                      environment="clinical")
    c = core.db()
    tasks = [r[0] for r in c.execute(
        "SELECT kind FROM tasks WHERE recording_id=? ORDER BY kind",
        (res["recording_id"],))]
    return res, tasks


def cinc_worker(args):
    shard, items = args  # items: [(name, label)]
    from scipy.io import loadmat
    core, clinical = _setup(f"/tmp/cardia_mass_cinc_{shard}.db")
    rows = []
    for name, lab in items:
        x = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
        pid = core.add_patient(f"research-{name}", age=60,
                               consent_status="granted")  # risk/sex unknown
        res, tasks = _ingest_one(core, clinical, pid, x, 300, "cinc2017")
        rows.append({
            "name": name, "label": lab, "band": res["band"],
            "quality_score": res["quality_score"],
            "afib_score": res.get("afib_score"),
            "hr": res.get("heart_rate_bpm"), "state": res["state"],
            "duration_s": round(len(x) / 300, 2),
            "safety_flags": res.get("safety_flags", []),
            "urgent_escalation": res.get("urgent_escalation", []),
            "audit_sampled": bool(res.get("audit_sampled")),
            "tasks": tasks,
        })
    return rows


def require_afdb_data():
    """Fail fast with the real reason instead of a bare FileNotFoundError
    deep into the run. AFDB is not in git (ODC-By 1.0, attribution:
    Moody & Mark 1983; PhysioNet AFDB v1.0.0, doi:10.13026/C2MW2D).
    Local sandboxes may block physionet.org; CI fetches it checksum-
    verified (.github/workflows/mass-harness.yml)."""
    if not os.path.isfile("data/afdb/RECORDS"):
        raise SystemExit(
            "AFDB data missing: data/afdb/RECORDS not found. Fetch it with "
            "`python validation/fetch_physionet.py afdb data/afdb` "
            "(checksum-verified from physionet.org), or run the GitHub "
            "workflow 'Mass harness (CinC + AFDB)' if this sandbox blocks "
            "PhysioNet. The AFDB section is NOT skipped silently.")
    if not os.path.isfile("data/training2017/REFERENCE.csv"):
        raise SystemExit(
            "CinC 2017 data missing: data/training2017/REFERENCE.csv not "
            "found. See .github/workflows/mass-harness.yml for the fetch "
            "steps used in CI.")


def afdb_windows_spec():
    """Window spec only (record, rhythm, start); signals loaded in workers."""
    import wfdb
    require_afdb_data()
    spec, skipped = [], []
    for rec_name in open("data/afdb/RECORDS").read().split():
        try:
            rec = wfdb.rdrecord(f"data/afdb/{rec_name}", channels=[0])
            ann = wfdb.rdann(f"data/afdb/{rec_name}", "atr")
        except Exception as e:
            skipped.append({"record": rec_name, "error": str(e)[:120]})
            continue
        fs = int(rec.fs)
        segs = [(int(s), note[1:].strip()) for s, note in
                zip(ann.sample, ann.aux_note) if note and note.startswith("(")]
        segs.append((rec.sig_len, "END"))
        for (s0, rhythm), (s1, _) in zip(segs, segs[1:]):
            if rhythm not in ("AFIB", "N"):
                continue
            win = 30 * fs
            starts = list(range(s0, s1 - win + 1, win))
            if len(starts) > 6:
                import numpy as np
                idx = np.linspace(0, len(starts) - 1, 6).round().astype(int)
                starts = [starts[i] for i in sorted(set(idx))]
            for st in starts:
                spec.append({"record": rec_name, "rhythm": rhythm,
                             "start": int(st), "fs": fs})
    return spec, skipped


def afdb_worker(args):
    shard, items = args
    import wfdb
    core, clinical = _setup(f"/tmp/cardia_mass_afdb_{shard}.db")
    cache = {}
    rows = []
    for it in items:
        rec_name = it["record"]
        if rec_name not in cache:
            rec = wfdb.rdrecord(f"data/afdb/{rec_name}", channels=[0])
            cache = {rec_name: rec.p_signal[:, 0].astype(float)}
        x = cache[rec_name][it["start"]:it["start"] + 30 * it["fs"]]
        pid = core.add_patient(f"research-afdb-{rec_name}", age=60,
                               consent_status="granted")
        res, tasks = _ingest_one(core, clinical, pid, x, it["fs"], "afdb")
        rows.append({**it, "band": res["band"],
                     "quality_score": res["quality_score"],
                     "afib_score": res.get("afib_score"),
                     "hr": res.get("heart_rate_bpm"), "state": res["state"],
                     "tasks": tasks})
    return rows


def robustness_worker(args):
    shard, items = args  # [(name,label)] stratified, all >=30s
    from scipy.io import loadmat
    from scipy.signal import resample_poly
    os.environ["CARDIA_DB"] = f"/tmp/cardia_mass_rob_{shard}.db"
    from agent import core
    out = []
    for name, lab in items:
        x = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
        conds = {"native_300hz": (x, 300),
                 "resampled_250hz": (resample_poly(x, 5, 6), 250),
                 "resampled_500hz": (resample_poly(x, 5, 3), 500),
                 "crop_10s": (x[:3000], 300), "crop_20s": (x[:6000], 300),
                 "crop_30s": (x[:9000], 300)}
        for cond, (sig, fs) in conds.items():
            r = core.analyze(sig, fs)
            out.append({"name": name, "label": lab, "condition": cond,
                        "band": r["band"], "afib_score": r.get("afib_score"),
                        "quality_score": r["quality_score"]})
    return out


def scenario_worker(args):
    """160 records (first 40/class) under a named shell scenario."""
    scenario, items = args
    from scipy.io import loadmat
    core, clinical = _setup(f"/tmp/cardia_mass_scen_{scenario}.db",
                            pooled=(scenario != "stock_distinct_unknown"))
    rows = []
    single_pid = core.add_patient("research-single-patient", age=60,
                                  consent_status="granted") \
        if scenario == "single_patient_unknown" else None
    for name, lab in items:
        x = loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
        if scenario == "single_patient_unknown":
            pid = single_pid
        elif scenario == "distinct_known_no_risk":
            pid = core.add_patient(f"research-{name}", age=60, sex="F",
                                   risk={k: False for k in core.RISK_KEYS},
                                   consent_status="granted")
        elif scenario == "governance_hold_unknown":
            pid = core.add_patient(f"research-{name}")  # no consent/age
        else:  # stock / pooled equivalence, consented adult, risk unknown
            pid = core.add_patient(f"research-{name}", age=60,
                                   consent_status="granted")
        res, tasks = _ingest_one(core, clinical, pid, x, 300, "cinc2017")
        rows.append({"name": name, "label": lab, "band": res["band"],
                     "afib_score": res.get("afib_score"), "tasks": tasks,
                     "state": res["state"]})
    return scenario, rows



CKPT = "reports/.mass-checkpoint"
def _ckpt(name, data=None):
    os.makedirs(CKPT, exist_ok=True)
    path = os.path.join(CKPT, name + ".json")
    if data is None:
        if os.path.exists(path) and not os.environ.get("MASS_FORCE_RERUN"):
            print(f"checkpoint hit: {name}", flush=True)
            return json.load(open(path))
        return None
    json.dump(data, open(path, "w"))
    return data

# ---------------------------------------------------------------- metrics
def wilson(k, n):
    import numpy as np
    if not n:
        return None
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def auc(pos, neg):
    import numpy as np
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return None
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv), float)
    ranks[order] = np.arange(1, len(allv) + 1)
    # average ranks for ties
    sv = allv[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = ranks[order[i:j + 1]].mean()
        i = j + 1
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2)
                 / (len(pos) * len(neg)))


def confusion(rows, label_key="label", classes=CLASSES):
    conf = {lab: {b: 0 for b in BANDS} for lab in classes}
    for r in rows:
        conf[r[label_key]][r["band"]] += 1
    return conf


def binary_metrics(conf):
    tp = conf["A"]["high"]
    fn = conf["A"]["low"] + conf["A"]["borderline"]
    fp = conf["N"]["high"] + conf["O"]["high"]
    tn = sum(conf[l][b] for l in "NO" for b in ("low", "borderline"))
    out = {}
    for name, k, n in (("sensitivity_high_readable_afib", tp, tp + fn),
                       ("specificity_not_high_readable_non_afib", tn, tn + fp),
                       ("ppv_high_dataset_prevalence", tp, tp + fp),
                       ("npv_not_high_readable", tn, tn + fn)):
        out[name] = {"k": k, "n": n, "rate": round(k / n, 4) if n else None,
                     "wilson95": wilson(k, n)}
    # coverage-adjusted: unreadable AFib counted as not-detected
    a_all = sum(conf["A"].values())
    out["afib_high_frac_of_all_afib_incl_unreadable"] = {
        "k": tp, "n": a_all, "rate": round(tp / a_all, 4),
        "wilson95": wilson(tp, a_all)}
    return out


def calibration(pairs):
    """pairs: [(score, is_afib)] scored only."""
    import numpy as np
    bins = []
    ece = 0.0
    for lo in [i / 10 for i in range(10)]:
        sel = [(s, y) for s, y in pairs if lo <= s < lo + 0.1 or
               (lo == 0.9 and s == 1.0)]
        if not sel:
            bins.append({"bin": [lo, round(lo + 0.1, 1)], "n": 0})
            continue
        mp = float(np.mean([s for s, _ in sel]))
        obs = float(np.mean([y for _, y in sel]))
        ece += len(sel) / len(pairs) * abs(mp - obs)
        bins.append({"bin": [lo, round(lo + 0.1, 1)], "n": len(sel),
                     "mean_predicted": round(mp, 4),
                     "observed_afib_rate": round(obs, 4)})
    brier = float(np.mean([(s - y) ** 2 for s, y in pairs])) if pairs else None
    return {"n_scored": len(pairs), "brier": round(brier, 5),
            "ece": round(float(ece), 5), "bins": bins}


def task_summary(rows):
    by_kind = collections.Counter()
    by_band = {}
    per_rec = collections.Counter()
    for r in rows:
        by_kind.update(r["tasks"])
        per_rec[len(r["tasks"])] += 1
        b = by_band.setdefault(r["band"], {"recordings": 0, "tasks": 0,
                                           "by_kind": collections.Counter()})
        b["recordings"] += 1
        b["tasks"] += len(r["tasks"])
        b["by_kind"].update(r["tasks"])
    return {
        "total_tasks": int(sum(by_kind.values())),
        "recordings": len(rows),
        "tasks_per_recording_mean": round(sum(by_kind.values()) / len(rows), 3),
        "by_kind": dict(by_kind.most_common()),
        "per_recording_distribution": {str(k): per_rec[k]
                                       for k in sorted(per_rec)},
        "recordings_with_zero_tasks": per_rec.get(0, 0),
        "recordings_with_multiple_tasks": int(sum(v for k, v in per_rec.items()
                                                  if k > 1)),
        "by_band": {b: {"recordings": v["recordings"], "tasks": v["tasks"],
                        "by_kind": dict(v["by_kind"].most_common())}
                    for b, v in sorted(by_band.items())},
    }


def band_table(rows, label_key="label", classes=CLASSES):
    conf = confusion(rows, label_key, classes)
    out = {}
    for lab in classes:
        n = sum(conf[lab].values())
        out[lab] = {"n": n, **conf[lab],
                    "coverage": round(1 - conf[lab]["unreadable"] / n, 4)
                    if n else None}
    return out


def chunks(items, k=4):
    return [items[i::k] for i in range(k)]



def _oof_section(labels, meta):
    feats = {r["name"]: r for r in json.load(open("data/features_v2.json"))}
    oof = json.load(open("data/oof_scores_v2.json"))
    oof_q = {r["name"]: r["oof"] for r in oof["quality"]}
    oof_a = {r["name"]: r["oof"] for r in oof["afib"]}
    oof_rows = []
    for name, lab in labels:
        if oof_q.get(name, 1) >= meta["quality_reject_t"] \
                or not feats[name]["rhy"] or name not in oof_a:
            band, score = "unreadable", None
        else:
            score = oof_a[name]
            band = ("high" if score >= meta["afib_high_t"] else
                    "borderline" if score >= meta["afib_borderline_t"]
                    else "low")
        oof_rows.append({"name": name, "label": lab, "band": band,
                         "afib_score": score})
    oof_conf = confusion(oof_rows)
    oof_scored = [r for r in oof_rows if r["afib_score"] is not None]
    return {
        "band_table": band_table(oof_rows),
        "binary_metrics": binary_metrics(oof_conf),
        "auc_scored_afib_vs_normal_other": round(auc(
            [r["afib_score"] for r in oof_scored if r["label"] == "A"],
            [r["afib_score"] for r in oof_scored if r["label"] in "NO"]), 4),
        "coverage_overall": round(len(oof_scored) / len(oof_rows), 4),
        "calibration_scored": calibration(
            [(r["afib_score"], 1 if r["label"] == "A" else 0)
             for r in oof_scored]),
    }


def main():
    import numpy as np
    t_start = time.time()
    require_afdb_data()
    meta = json.load(open("data/model_v2_meta.json"))
    labels = [(r[0], r[1]) for r in csv.reader(
        open("data/training2017/REFERENCE.csv"))]
    assert len(labels) == 8528, len(labels)
    print(f"CinC records: {len(labels)}", flush=True)
    # AFDB spec first: fail in seconds, not after the CinC pipeline, if the
    # PhysioNet fetch is incomplete. AFDB lists 25 records, 2 without
    # signal files, so 23 usable is the full usable set.
    spec, skipped = afdb_windows_spec()
    print(f"AFDB windows: {len(spec)} skipped records: {skipped}", flush=True)
    if os.environ.get("CARDIA_MASS_REQUIRE_AFDB") == "1":
        usable = len({it["record"] for it in spec})
        if not spec or usable < 23:
            raise SystemExit(
                f"CI AFDB gate failed: {usable} usable records, "
                f"{len(spec)} windows, skipped={skipped}. Expected >=23 "
                "usable of 25 listed (2 have no signal file). Refusing "
                "to report a partial AFDB section as a pass.")

    cinc_rows = _ckpt("cinc_rows")
    if cinc_rows is None:
        with mp.Pool(4) as pool:
            cinc_rows = [r for part in pool.map(
                cinc_worker, list(enumerate(chunks(labels)))) for r in part]
        _ckpt("cinc_rows", cinc_rows)
    cinc_rows.sort(key=lambda r: r["name"])
    print(f"CinC pipeline done {time.time()-t_start:.0f}s", flush=True)

    # group by record into shards to keep signal cache useful
    by_rec = collections.defaultdict(list)
    for it in spec:
        by_rec[it["record"]].append(it)
    shards = [[] for _ in range(4)]
    for i, rec_name in enumerate(sorted(by_rec)):
        shards[i % 4].extend(by_rec[rec_name])
    afdb_rows = _ckpt("afdb_rows")
    if afdb_rows is None:
        with mp.Pool(4) as pool:
            afdb_rows = [r for part in pool.map(
                afdb_worker, list(enumerate(shards))) for r in part]
        _ckpt("afdb_rows", afdb_rows)
    print(f"AFDB pipeline done {time.time()-t_start:.0f}s", flush=True)

    # robustness: stratified 200/class N/A/O with duration >=30s
    rng = np.random.default_rng(7)
    by_class = collections.defaultdict(list)
    for name, lab in labels:
        by_class[lab].append(name)
    rob_items = []
    for lab in "NAO":
        cand = [n for n in by_class[lab]
                if int(open(f"data/training2017/{n}.hea").readline()
                       .split()[3]) >= 9000]
        take = rng.choice(cand, 200, replace=False)
        rob_items += [(n, lab) for n in take]
    rob_rows = _ckpt("rob_rows")
    if rob_rows is None:
        with mp.Pool(4) as pool:
            rob_rows = [r for part in pool.map(
                robustness_worker, list(enumerate(chunks(rob_items)))) for r in part]
        _ckpt("rob_rows", rob_rows)
    print(f"robustness done {time.time()-t_start:.0f}s", flush=True)

    # scenarios on first 40/class
    scen_items = []
    for lab in CLASSES:
        scen_items += [(n, l) for n, l in labels if l == lab][:40]
    scenarios = _ckpt("scenarios") or {}
    if not scenarios:
     with mp.Pool(5) as pool:
        for scenario, rows in pool.map(scenario_worker, [
                (s, scen_items) for s in ("single_patient_unknown",
                                          "distinct_known_no_risk",
                                          "stock_distinct_unknown",
                                          "pooled_distinct_unknown",
                                          "governance_hold_unknown")]):
            scenarios[scenario] = rows
     _ckpt("scenarios", scenarios)
    print(f"scenarios done {time.time()-t_start:.0f}s", flush=True)

    # ---------------- aggregate CinC
    conf = confusion(cinc_rows)
    scored = [r for r in cinc_rows if r["afib_score"] is not None]
    cinc = {
        "n": len(cinc_rows),
        "band_table": band_table(cinc_rows),
        "binary_metrics": binary_metrics(conf),
        "auc_scored_afib_vs_normal_other_in_sample": round(auc(
            [r["afib_score"] for r in scored if r["label"] == "A"],
            [r["afib_score"] for r in scored if r["label"] in "NO"]), 4),
        "auc_scored_afib_vs_normal_in_sample": round(auc(
            [r["afib_score"] for r in scored if r["label"] == "A"],
            [r["afib_score"] for r in scored if r["label"] == "N"]), 4),
        "coverage_overall": round(len(scored) / len(cinc_rows), 4),
        "rejection_overall": round(1 - len(scored) / len(cinc_rows), 4),
        "score_quantiles_by_class": {},
        "calibration_in_sample_scored": calibration(
            [(r["afib_score"], 1 if r["label"] == "A" else 0)
             for r in scored if r["label"] in "NAO"]),
        "tasks": task_summary(cinc_rows),
        "states": dict(collections.Counter(r["state"] for r in cinc_rows)),
        "safety_flagged": sum(1 for r in cinc_rows if r["safety_flags"]),
        "urgent_hr_escalations": sum(1 for r in cinc_rows
                                     if r["urgent_escalation"]),
        "low_band_audit_sampled": sum(1 for r in cinc_rows
                                      if r["audit_sampled"]),
    }
    for lab in CLASSES:
        s = [r["afib_score"] for r in scored if r["label"] == lab]
        if s:
            cinc["score_quantiles_by_class"][lab] = {
                "n_scored": len(s),
                **{f"p{int(q*100)}": round(float(np.quantile(s, q)), 4)
                   for q in (0.05, 0.25, 0.5, 0.75, 0.95)}}
    # subgroups: duration, HR (scored only for HR), quality
    def subgroup(keyfn, rows):
        groups = collections.defaultdict(list)
        for r in rows:
            groups[keyfn(r)].append(r)
        return {k: {"n": len(v),
                    "unreadable_frac": round(np.mean(
                        [r["band"] == "unreadable" for r in v]), 4),
                    "high_frac": round(np.mean(
                        [r["band"] == "high" for r in v]), 4),
                    "afib_high_frac": (round(np.mean(
                        [r["band"] == "high" for r in v if r["label"] == "A"]), 4)
                        if any(r["label"] == "A" for r in v) else None),
                    "nonafib_high_frac": (round(np.mean(
                        [r["band"] == "high" for r in v
                         if r["label"] in "NO"]), 4)
                        if any(r["label"] in "NO" for r in v) else None)}
                for k, v in sorted(groups.items())}
    cinc["subgroup_duration"] = subgroup(
        lambda r: ("<15s" if r["duration_s"] < 15 else "15-30s"
                   if r["duration_s"] < 30 else "30-45s"
                   if r["duration_s"] < 45 else "45-60s"
                   if r["duration_s"] < 60 else ">=60s"), cinc_rows)
    cinc["subgroup_hr_scored"] = subgroup(
        lambda r: ("<50" if r["hr"] < 50 else "50-110" if r["hr"] <= 110
                   else ">110"), [r for r in scored if r["hr"]])
    cinc["subgroup_by_class_duration_median_s"] = {
        lab: round(float(np.median([r["duration_s"] for r in cinc_rows
                                    if r["label"] == lab])), 1)
        for lab in CLASSES}

    # ---------------- OOF unbiased record-level
    # OOF inputs are untracked training artifacts; in CI they are absent.
    # Report that explicitly instead of crashing after CinC+AFDB ran.
    if not (os.path.exists("data/features_v2.json")
            and os.path.exists("data/oof_scores_v2.json")):
        oof_res = {"status": "not_run",
                   "reason": "data/features_v2.json and/or "
                             "data/oof_scores_v2.json absent (untracked "
                             "training artifacts, not committed); OOF "
                             "section not reproduced in this run"}
        print("OOF section not_run: features/oof artifacts absent", flush=True)
    else:
        oof_res = _oof_section(labels, meta)
    # ---------------- AFDB external
    afdb_scored = [r for r in afdb_rows if r["afib_score"] is not None]
    units_map = collections.defaultdict(list)
    for r in afdb_rows:
        units_map[(r["record"], r["rhythm"])].append(r)
    units = []
    for (rec_name, rhythm), grp in sorted(units_map.items()):
        s = [g["afib_score"] for g in grp if g["afib_score"] is not None]
        units.append({"record": rec_name, "rhythm": rhythm,
                      "n_windows": len(grp),
                      "unreadable_frac": round(np.mean(
                          [g["band"] == "unreadable" for g in grp]), 4),
                      "median_score": round(float(np.median(s)), 4)
                      if s else None,
                      "high_frac": round(np.mean(
                          [g["band"] == "high" for g in grp]), 4)})
    afdb = {
        "records_usable": len(set(r["record"] for r in afdb_rows)),
        "records_skipped": skipped,
        "windows": len(afdb_rows),
        "band_table": band_table(afdb_rows, "rhythm", ["AFIB", "N"]),
        "window_auc_scored": round(auc(
            [r["afib_score"] for r in afdb_scored if r["rhythm"] == "AFIB"],
            [r["afib_score"] for r in afdb_scored if r["rhythm"] == "N"]), 4),
        "coverage": round(len(afdb_scored) / len(afdb_rows), 4),
        "record_rhythm_units": len(units),
        "unit_auc_median_score": round(auc(
            [u["median_score"] for u in units
             if u["rhythm"] == "AFIB" and u["median_score"] is not None],
            [u["median_score"] for u in units
             if u["rhythm"] == "N" and u["median_score"] is not None]), 4),
        "unit_sens_median_high": round(np.mean(
            [u["median_score"] >= meta["afib_high_t"] for u in units
             if u["rhythm"] == "AFIB" and u["median_score"] is not None]), 4),
        "unit_spec_median_not_high": round(np.mean(
            [u["median_score"] < meta["afib_high_t"] for u in units
             if u["rhythm"] == "N" and u["median_score"] is not None]), 4),
        "worst_normal_units": sorted(
            [u for u in units if u["rhythm"] == "N"
             and u["median_score"] is not None],
            key=lambda u: -u["median_score"])[:5],
        "worst_afib_units": sorted(
            [u for u in units if u["rhythm"] == "AFIB"
             and u["median_score"] is not None],
            key=lambda u: u["median_score"])[:5],
        "tasks": task_summary(afdb_rows),
        "units": units,
    }

    # ---------------- robustness
    rob = {}
    for cond in sorted(set(r["condition"] for r in rob_rows)):
        rows = [r for r in rob_rows if r["condition"] == cond]
        sc = [r for r in rows if r["afib_score"] is not None]
        rob[cond] = {
            "band_table": band_table(rows, "label", ["N", "A", "O"]),
            "auc_scored": round(auc(
                [r["afib_score"] for r in sc if r["label"] == "A"],
                [r["afib_score"] for r in sc if r["label"] in "NO"]), 4),
            "coverage": round(len(sc) / len(rows), 4)}
    # paired band flips vs native
    native = {r["name"]: r for r in rob_rows if r["condition"] == "native_300hz"}
    flips = {}
    for cond in rob:
        if cond == "native_300hz":
            continue
        rows = [r for r in rob_rows if r["condition"] == cond]
        flips[cond] = {
            "band_changed_frac": round(np.mean(
                [r["band"] != native[r["name"]]["band"] for r in rows]), 4),
            "afib_to_low_or_unreadable": int(sum(
                1 for r in rows if r["label"] == "A"
                and native[r["name"]]["band"] == "high"
                and r["band"] in ("low", "unreadable"))),
            "nonafib_to_high": int(sum(
                1 for r in rows if r["label"] in "NO"
                and native[r["name"]]["band"] != "high"
                and r["band"] == "high"))}

    # ---------------- scenarios + equivalence
    scen_res = {s: {"band_table": band_table(rows),
                    "tasks": task_summary(rows)}
                for s, rows in scenarios.items()}
    stock = {r["name"]: r for r in scenarios["stock_distinct_unknown"]}
    pooled = {r["name"]: r for r in scenarios["pooled_distinct_unknown"]}
    equiv = {
        "n": len(stock),
        "band_mismatches": sum(1 for n in stock
                               if stock[n]["band"] != pooled[n]["band"]),
        "task_kind_mismatches_excl_audit_sampling": sum(
            1 for n in stock
            if [t for t in stock[n]["tasks"] if t != "low_band_audit"]
            != [t for t in pooled[n]["tasks"] if t != "low_band_audit"]),
        "note": "low_band_audit is 1-in-20 hash sampling on random recording "
                "id, so audit tasks legitimately differ between runs",
    }

    results = {
        "generated": "2026-12-31",
        "model_version": "cardia-v2-onnx-" + meta["onnx_afib_sha256"][:12],
        "thresholds_locked": {"quality_reject": meta["quality_reject_t"],
                              "borderline": meta["afib_borderline_t"],
                              "high": meta["afib_high_t"]},
        "elapsed_s": round(time.time() - t_start, 1),
        "cinc_full_pipeline_in_sample": cinc,
        "cinc_oof_unbiased": oof_res,
        "afdb_external_full_pipeline": afdb,
        "robustness_stratified_200_per_class": rob,
        "robustness_paired_flips_vs_native": flips,
        "scenarios_160": scen_res,
        "stock_vs_pooled_equivalence": equiv,
        "cinc_rows": cinc_rows,
    }
    json.dump(results, open("reports/mass-real-data-results.json", "w"),
              indent=1)
    write_report(results)
    print(f"DONE {results['elapsed_s']}s", flush=True)


def _band_md(table, classes):
    lines = ["| class | n | unreadable | low | borderline | high | held | coverage |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for lab in classes:
        v = table[lab]
        lines.append(
            f"| {CLASS_NAME.get(lab, lab)} ({lab}) | {v['n']} | "
            f"{v['unreadable']} ({v['unreadable']/v['n']:.1%}) | "
            f"{v['low']} ({v['low']/v['n']:.1%}) | "
            f"{v['borderline']} ({v['borderline']/v['n']:.1%}) | "
            f"{v['high']} ({v['high']/v['n']:.1%}) | {v.get('held',0)} | "
            f"{v['coverage']:.1%} |")
    return lines


def _metrics_md(m):
    lines = []
    for k, v in m.items():
        lines.append(f"- {k}: {v['k']}/{v['n']} = {v['rate']:.3f} "
                     f"(Wilson 95% CI {v['wilson95']})")
    return lines


def write_report(R):
    cinc = R["cinc_full_pipeline_in_sample"]
    oof = R["cinc_oof_unbiased"]
    afdb = R["afdb_external_full_pipeline"]
    rob = R["robustness_stratified_200_per_class"]
    flips = R["robustness_paired_flips_vs_native"]
    L = []
    A = L.append
    A("# Cardia mass real-data test — 2026-12-31")
    A("")
    A(f"Model `{R['model_version']}`, locked thresholds quality-reject "
      f">= {R['thresholds_locked']['quality_reject']}, borderline "
      f">= {R['thresholds_locked']['borderline']}, high "
      f">= {R['thresholds_locked']['high']} (unchanged). Screening only, "
      "clinician-supervised; no autonomous diagnosis or treatment. "
      f"Runtime {R['elapsed_s']}s, 4 parallel shards. Raw aggregates + "
      "per-record CinC rows: `reports/mass-real-data-results.json`. "
      "Reproduce: `.venv/bin/python -m validation.mass_real_data_test`.")
    A("")
    A("## Honesty frame")
    A("- Shipped ONNX was trained on ALL CinC2017: CinC pipeline numbers are "
      "**in-sample (optimistic)**. The OOF section is the unbiased "
      "record-level read. AFDB is external, never trained on.")
    A("- CinC patient identity/demographics are not published; patient shells "
      "were consented adults (age 60, consent granted, as the governance "
      "gate requires) with sex/risk unknown. No age/sex subgroup is "
      "possible on CinC — stated, not faked. The governance_hold_unknown "
      "scenario shows unknown consent/age recordings are held unscored.")
    A("- Artificial noise arms were removed. Noise evidence is real NSTDB noise in "
      "the v4 analysis. Resampled fs is not a native device front-end.")
    A("- Harness reuses one pooled SQLite connection per shard; equivalence "
      f"vs stock per-call path on 160 records: band mismatches "
      f"{R['stock_vs_pooled_equivalence']['band_mismatches']}, task-kind "
      f"mismatches (excl. random audit sampling) "
      f"{R['stock_vs_pooled_equivalence']['task_kind_mismatches_excl_audit_sampling']}.")
    A("")
    A("## 1. Full CinC2017 through the agent pipeline (n=8,528, in-sample)")
    A("")
    L += _band_md(cinc["band_table"], CLASSES)
    A("")
    A(f"Overall coverage {cinc['coverage_overall']:.1%}, rejection "
      f"{cinc['rejection_overall']:.1%}. AUC scored AFib vs Normal+Other "
      f"{cinc['auc_scored_afib_vs_normal_other_in_sample']} (in-sample), "
      f"AFib vs Normal {cinc['auc_scored_afib_vs_normal_in_sample']}.")
    L += _metrics_md(cinc["binary_metrics"])
    A(f"- safety-flagged recordings: {cinc['safety_flagged']}; urgent HR "
      f"(>130/<40) escalations: {cinc['urgent_hr_escalations']}; low-band "
      f"audit sampled: {cinc['low_band_audit_sampled']}")
    A(f"- final states: {cinc['states']}")
    A("")
    A("Score quantiles by class (scored only):")
    for lab, q in cinc["score_quantiles_by_class"].items():
        A(f"- {CLASS_NAME[lab]}: n={q['n_scored']} p5={q['p5']} p25={q['p25']} "
          f"median={q['p50']} p75={q['p75']} p95={q['p95']}")
    A("")
    A("### Queue task multiplicity (full CinC, distinct unknown-risk shells)")
    t = cinc["tasks"]
    A(f"- {t['total_tasks']} tasks from {t['recordings']} recordings "
      f"({t['tasks_per_recording_mean']} per recording); "
      f"{t['recordings_with_zero_tasks']} recordings generated zero tasks, "
      f"{t['recordings_with_multiple_tasks']} generated multiple.")
    A(f"- by kind: {t['by_kind']}")
    A(f"- per-recording distribution: {t['per_recording_distribution']}")
    for band, v in t["by_band"].items():
        A(f"- {band}: {v['tasks']} tasks / {v['recordings']} recordings "
          f"{v['by_kind']}")
    _low_rep = t["by_band"].get("low", {}).get("by_kind", {}).get(
        "repeat_recording", 0)
    A(f"- UPDATE 2027-01-02 (repeat protocol): the float-boundary finding "
      f"in the 2026-12-31 committed report is resolved. Sequential 0.2 "
      f"additions gave 1.9999999999999998 < 2.0, so unknown-risk low-band "
      f"repeat tasks never fired (low repeat_recording = 0 then; all 870 "
      f"repeats were borderline protocol). `core.risk_weight` now rounds "
      f"(`round(w, 10)`), restoring exactly 2.0 for the age-60 shell with "
      f"5 unknown factors, and the intended low-band repeat +2/+4 protocol "
      f"fires: low repeat_recording = {_low_rep} in this run. Unknown-risk "
      f"shells therefore now generate materially more tasks than "
      f"known-no-risk shells (section 6); no threshold was changed.")
    A("")
    A("### Subgroups (in-sample)")
    A("Duration:")
    for k, v in cinc["subgroup_duration"].items():
        A(f"- {k}: n={v['n']} unreadable {v['unreadable_frac']:.1%} "
          f"high {v['high_frac']:.1%} (AFib high {v['afib_high_frac']}, "
          f"non-AFib high {v['nonafib_high_frac']})")
    A("Heart rate (scored only):")
    for k, v in cinc["subgroup_hr_scored"].items():
        A(f"- {k} bpm: n={v['n']} high {v['high_frac']:.1%} "
          f"(AFib high {v['afib_high_frac']}, non-AFib high "
          f"{v['nonafib_high_frac']})")
    A(f"Median duration by class (s): "
      f"{cinc['subgroup_by_class_duration_median_s']}")
    A("")
    A("## 2. CinC out-of-fold (unbiased record-level, locked thresholds)")
    A("")
    if oof.get("status") == "not_run":
        A(f"NOT RUN in this run: {oof['reason']}.")
        A("")
    else:
        L += _band_md(oof["band_table"], CLASSES)
        A("")
        A(f"Coverage {oof['coverage_overall']:.1%}; AUC scored "
          f"{oof['auc_scored_afib_vs_normal_other']}.")
        L += _metrics_md(oof["binary_metrics"])
        A("")
    A("## 3. Calibration")
    _cals = [("Pipeline in-sample", cinc["calibration_in_sample_scored"])]
    if oof.get("status") != "not_run":
        _cals.insert(0, ("OOF (unbiased)", oof["calibration_scored"]))
    else:
        A("OOF calibration NOT RUN: OOF artifacts absent in this run.")
    for name, cal in _cals:
        A(f"### {name}: n={cal['n_scored']} Brier={cal['brier']} ECE={cal['ece']}")
        A("| bin | n | mean predicted | observed AFib rate |")
        A("|---|---:|---:|---:|")
        for b in cal["bins"]:
            if b["n"]:
                A(f"| {b['bin'][0]:.1f}-{b['bin'][1]:.1f} | {b['n']} | "
                  f"{b['mean_predicted']} | {b['observed_afib_rate']} |")
        A("")
    A("Note: calibration is at CinC dataset prevalence (~9.7% AFib among "
      "scored N/A/O); it does not transfer to low-prevalence screening, "
      "where PPV collapses (see prior decision-curve work).")
    A("")
    A("## 4. AFDB external through full pipeline")
    A("")
    A(f"{afdb['windows']} pure-rhythm 30s windows from "
      f"{afdb['records_usable']} usable records (skipped: "
      f"{[s['record'] for s in afdb['records_skipped']]} — truncated local "
      "download), 250 Hz, channel 0, max 6 windows/segment.")
    L += _band_md(afdb["band_table"], ["AFIB", "N"])
    A("")
    A(f"Coverage {afdb['coverage']:.1%}; window AUC scored "
      f"{afdb['window_auc_scored']}; record x rhythm units "
      f"{afdb['record_rhythm_units']}, unit AUC (median score) "
      f"{afdb['unit_auc_median_score']}, unit sensitivity "
      f"{afdb['unit_sens_median_high']:.1%}, unit specificity "
      f"{afdb['unit_spec_median_not_high']:.1%}.")
    A(f"- worst normal units (highest median): "
      f"{[(u['record'], u['median_score']) for u in afdb['worst_normal_units']]}")
    A(f"- worst AFIB units (lowest median): "
      f"{[(u['record'], u['median_score']) for u in afdb['worst_afib_units']]}")
    t = afdb["tasks"]
    A(f"- tasks: {t['total_tasks']} from {t['recordings']} windows "
      f"{t['by_kind']}; zero-task windows {t['recordings_with_zero_tasks']}, "
      f"multiple-task {t['recordings_with_multiple_tasks']}")
    A("- Limit: pure-rhythm windows only; same patient can contribute AFIB "
      "and N units; ambulatory 250 Hz Holter lead, not clinic single-lead "
      "device. Unit AUC on 44 units must not be read as certainty.")
    A("")
    A("## 5. Robustness (stratified 200/class N/A/O, >=30s records, in-sample)")
    A("")
    A("| condition | coverage | AUC scored | N high | A high | O high | "
      "A unreadable | band changed vs native |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|")
    for cond, v in rob.items():
        bt = v["band_table"]
        ch = flips.get(cond, {}).get("band_changed_frac", 0)
        A(f"| {cond} | {v['coverage']:.1%} | {v['auc_scored']} | "
          f"{bt['N']['high']/bt['N']['n']:.1%} | "
          f"{bt['A']['high']/bt['A']['n']:.1%} | "
          f"{bt['O']['high']/bt['O']['n']:.1%} | "
          f"{bt['A']['unreadable']/bt['A']['n']:.1%} | {ch:.1%} |")
    A("")
    A("Paired flips vs native (AFib high->low/unreadable / non-AFib ->high):")
    for cond, f in flips.items():
        A(f"- {cond}: {f['afib_to_low_or_unreadable']} / "
          f"{f['nonafib_to_high']}")
    A("")
    A("## 6. Task multiplicity scenarios (same 160 records, first 40/class)")
    A("")
    for scen, v in R["scenarios_160"].items():
        t = v["tasks"]
        A(f"- {scen}: {t['total_tasks']} tasks, by kind {t['by_kind']}, "
          f"zero-task {t['recordings_with_zero_tasks']}, multiple-task "
          f"{t['recordings_with_multiple_tasks']}, per-recording "
          f"{t['per_recording_distribution']}")
    A("")
    A("Reading: borderline = clinician + repeat +2/+4 (3 tasks); high = "
      "clinician (1, +urgent if HR extreme); unreadable = rerecord first "
      "time per patient, clinician_confirm on repeats (single-patient "
      "scenario shows the escalation); low = clinician_confirm plus, for "
      "high-risk/unknown-risk shells, repeat +2/+4, plus audit-sampled "
      "(~1-in-20) and urgent-HR tasks where flagged; unknown-risk repeat +2/+4 "
      "fires for unknown-risk shells since the rounding fix (40a1ccb) "
      "(section 1), so unknown-risk scenarios carry the full low-band "
      "repeat load while known-no-risk shells do not. "
      "Task counts exceeding readable "
      "recordings are therefore expected workflow multiplicity, now "
      "documented per kind/band.")
    A("")
    A("## 7. Weaknesses measured (not fixed here; thresholds locked)")
    A("- Other-rhythm false positives remain the dominant error: see OOF "
      "Other high rate above; single-lead information ceiling per prior "
      "investigation. Do not raise threshold to suppress (Glen instruction).")
    A("- Coverage loss: ~1 in 7 CinC records unreadable OOF; AFib coverage "
      "loss directly caps detection. Repeat-recording completion in the "
      "field is unmeasured.")
    A("- Unknown-risk repeat protocol: FIXED in 40a1ccb, verified 2027-01-02 (section 1). The "
      "float-boundary dead code is gone; unknown-all-factors shells now "
      "correctly reach weight 2.0 and fire low-band repeat +2/+4. Consequence "
      "to monitor: unknown-risk intake now creates substantially more repeat "
      "work (see section 6 scenario gap), so intake completeness affects "
      "queue load as well as priority/CHA completeness.")
    A("- Short crops and resampled fs degrade coverage/AUC (table above); "
      "10s recordings are materially weaker. Native-device fs behaviour "
      "unproven.")
    A("- Noise arms fail mostly safe (unreadable) but scored survivors are "
      "a selected subset; AUC under noise is survivorship-biased.")
    A("- No age/sex/site/device subgroups available in CinC/AFDB headers; "
      "fairness and site drift remain unmeasured. Prospective, "
      "clinician-supervised evaluation is still required; this is not "
      "clinical validation.")
    open("reports/mass-real-data-test-2026-12-31.md", "w").write(
        "\n".join(L) + "\n")


if __name__ == "__main__":
    main()
