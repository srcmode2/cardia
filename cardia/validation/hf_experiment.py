"""Experiment: can a second rhythm model reduce missed AF and flutter?
Data: Hugging Face only, real recordings, lead I, 500 Hz, nothing generated.
  Chapman-Ningbo: record-name hash split 60% train / 20% validation / 20% test.
  PTB-XL: official folds 1-8 train / 9 validation / 10 test.
Note: PTB-XL fold 10 was looked at by an earlier candidate; Chapman test was not used by this design.

PASS RULE, fixed before running. On EACH test set, against the locked model:
AF caught and flutter caught are both higher, and false alarms rise <= 0.5 points.
Nothing here changes the product. No handheld data is available on Hugging Face.
"""
import ast, collections, csv, hashlib, io, json, math, os, sys, tempfile, warnings, zipfile
from multiprocessing import Pool
import numpy as np
from scipy.io import loadmat
from scipy.signal import welch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from huggingface_hub import hf_hub_download
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, BASE)
from ecg import r_peaks
from engine2 import rhythm_features, sqi_features
warnings.filterwarnings("ignore")

def atrial_features(x, fs):
    peaks, y = r_peaks(x, fs)
    a, b = int(0.08 * fs), int(0.40 * fs)
    keep = [p for p in peaks if p - a >= 0 and p + b < len(y)]
    if len(keep) < 4:
        return [np.nan] * 10
    T = np.median([y[p-a:p+b] for p in keep], axis=0)
    res = y.copy()
    for p in peaks:  # subtract the median QRS-T, least-squares scaled
        lo, hi = max(0, p - a), min(len(y), p + b)
        t = T[lo-(p-a):hi-(p-a)]
        res[lo:hi] -= t * (np.dot(y[lo:hi], t) / (np.dot(t, t) + 1e-12))
    f, P = welch(res, fs=fs, nperseg=min(2048, len(res)), nfft=4096)
    band = (f >= 3) & (f <= 12)
    fb, pb = f[band], P[band] / (P[band].sum() + 1e-12)
    i = int(np.argmax(pb))
    pw = [y[p-int(.25*fs):p-int(.06*fs)] for p in peaks if p - int(.25*fs) >= 0]
    pm = np.median(pw, axis=0)
    pc = float(np.nanmedian([np.corrcoef(w, pm)[0, 1] for w in pw]))
    qrs = np.ptp(T) + 1e-9
    return [float(fb[i]), float(pb[np.abs(fb - fb[i]) <= 0.5].sum()),
            float(-(pb * np.log(pb + 1e-12)).sum()), float(np.std(res) / qrs),
            float(P[band].sum() / (P.sum() + 1e-12)), pc, float(np.ptp(pm) / qrs),
            float(np.mean([np.std(w) for w in pw]) / qrs),
            float(len(peaks) / (len(x) / fs) * 60), float(np.std(np.diff(peaks)) / fs)]

def features(x, fs):
    x = np.asarray(x, float)
    rhy = rhythm_features(x, fs)
    v = (rhy["_vec"] if rhy else [np.nan] * 17) + atrial_features(x, fs)
    v = np.array(v, float)
    v[~np.isfinite(v)] = np.nan
    return v

ZIPS = {"ptbxl": ("longisland3/ptb-xl", "ptb-xl-data.zip"),
        "chapman": ("huseyincavus/physionet-ecg-arrhythmia-1.0.0", "physionet.org.zip")}
_Z = {}

def member(ds, name):
    if ds not in _Z:
        z = zipfile.ZipFile(PATHS[ds])
        _Z[ds] = (z, {n: n for n in z.namelist()})
    return _Z[ds][0].read(name)

def one(job):
    ds, split, name, sums, label = job
    from agent import core
    try:
        hea, sig = member(ds, name + ".hea"), member(ds, name + (".dat" if ds == "ptbxl" else ".mat"))
        if sums and (hashlib.sha256(hea).hexdigest(), hashlib.sha256(sig).hexdigest()) != sums:
            return {"ds": ds, "skip": "hash_mismatch"}
        lines = hea.decode().split("\n")
        first, lead = lines[0].split(), lines[1].split()
        if lead[-1] != "I" or int(first[2]) != 500:
            return {"ds": ds, "skip": "unexpected_header"}
        if ds == "ptbxl":
            d = np.frombuffer(sig, dtype="<i2").reshape(-1, int(first[1]))[:, 0]
        else:
            d = loadmat(io.BytesIO(sig))["val"][0]
            codes = [l.split(":", 1)[1] for l in lines if l.lstrip("#").strip().startswith("Dx")]
            codes = codes[0].strip().split(",") if codes else []
            label = 2 if "164890007" in codes else 1 if "164889003" in codes else 0
        x = (d.astype(float) - float(lead[4])) / float(lead[2].split("(")[0].split("/")[0])
        if not np.isfinite(x).all():
            return {"ds": ds, "skip": "non_finite"}
        r = core.analyze(x, 500)
        feats = features(x, 500)
        raw = r.get("afib_score")
        if raw is None:  # gate rejected: what would the locked rhythm model have said?
            rhy = rhythm_features(x, 500)
            if rhy and np.isfinite(rhy["_vec"]).all():
                raw = float(core.MODELS["afib"].predict_proba([rhy["_vec"]])[0, 1])
        return {"ds": ds, "split": split, "y": label, "f": feats, "s": r.get("afib_score"),
                "raw": raw, "q": r.get("quality_score"), "verified": bool(sums)}
    except Exception as e:
        return {"ds": ds, "skip": type(e).__name__}

def jobs():
    out = []
    meta = csv.DictReader(open(hf_hub_download("longisland3/ptb-xl", "ptbxl_database.csv", repo_type="dataset"), encoding="utf-8"))
    names = zipfile.ZipFile(PATHS["ptbxl"]).namelist()
    hea = {n[n.index("records500/"):-4]: n[:-4] for n in names if "records500/" in n and n.endswith(".hea")}
    sums = {l.split()[1]: l.split()[0] for l in open(hf_hub_download("longisland3/ptb-xl", "SHA256SUMS.txt", repo_type="dataset")) if len(l.split()) == 2}
    for r in meta:
        c, k, fold = ast.literal_eval(r["scp_codes"]), r["filename_hr"], int(r["strat_fold"])
        out.append(("ptbxl", "train" if fold <= 8 else "val" if fold == 9 else "test", hea[k],
                    (sums.get(k + ".hea"), sums.get(k + ".dat")), 2 if "AFLT" in c else 1 if "AFIB" in c else 0))
    z = zipfile.ZipFile(PATHS["chapman"])
    names = [n for n in z.namelist() if "__MACOSX" not in n and not os.path.basename(n).startswith("._")]  # macOS metadata, not records
    csums = {}
    for n in names:
        if n.endswith("SHA256SUMS.txt"):
            for l in z.read(n).decode(errors="replace").splitlines():
                if len(l.split()) == 2:
                    csums[l.split()[1]] = l.split()[0]
    have = set(names)
    seen = set()
    for n in sorted(names):
        if n.endswith(".hea") and n[:-4] + ".mat" in have:
            key = os.path.basename(n)[:-4]
            if key in seen:
                continue
            seen.add(key)
            rel = n[n.index("WFDBRecords/"):-4] if "WFDBRecords/" in n else None
            s = (csums.get(f"{rel}.hea"), csums.get(f"{rel}.mat")) if rel else (None, None)
            h = int(hashlib.sha256(key.encode()).hexdigest(), 16) % 10
            out.append(("chapman", "train" if h < 6 else "val" if h < 8 else "test", n[:-4],
                        s if all(s) else None, None))
    return out

def predict_candidate(model, v):
    """Walks the exported trees exactly as sklearn does (<= threshold goes left; NaN per missing flag)."""
    raw = model["baseline"]
    for tree in model["trees"]:
        i = 0
        while True:
            n = tree[i]
            if n[0]:
                raw += n[1]
                break
            val = v[n[2]]
            left = bool(n[4]) if np.isnan(val) else val <= n[3]
            i = n[5] if left else n[6]
    return 1.0 / (1.0 + np.exp(-raw))

def rate(mask, hit):
    n, k = int(mask.sum()), int((mask & hit).sum())
    return [k, n, round(100 * k / n, 2) if n else None]

def main():
    global PATHS
    PATHS = {k: hf_hub_download(r, f, repo_type="dataset") for k, (r, f) in ZIPS.items()}
    J = jobs()
    print("records", len(J), flush=True)
    with Pool(os.cpu_count(), initializer=_init, initargs=(PATHS,)) as p:
        R = p.map(one, J, chunksize=100)
    skipped = collections.Counter((r["ds"], r["skip"]) for r in R if "skip" in r)
    R = [r for r in R if "skip" not in r]
    ds = np.array([r["ds"] for r in R]); sp = np.array([r["split"] for r in R])
    y = np.array([r["y"] for r in R]); X = np.array([r["f"] for r in R], float)
    s = np.array([np.nan if r["s"] is None else r["s"] for r in R], float)
    raw = np.array([np.nan if r["raw"] is None else r["raw"] for r in R], float)
    q = np.array([np.nan if r["q"] is None else r["q"] for r in R], float)
    m = HistGradientBoostingClassifier(max_iter=400, learning_rate=.04, max_leaf_nodes=31,
                                       l2_regularization=1.0, early_stopping=False, random_state=7)
    m.fit(X[sp == "train"], y[sp == "train"] > 0)
    c = m.predict_proba(X)[:, 1]
    ok = ~np.isnan(s)
    neg = (sp == "val") & ok & (y == 0)
    t_rep = float(np.quantile(c[neg], np.mean(s[neg] < 0.15)))
    low = (sp == "val") & (s < 0.05) & (y == 0)
    t_esc = float(np.quantile(c[low], 0.995))
    out = {"skipped": {f"{a}:{b}": n for (a, b), n in skipped.items()}, "used": len(R), "checksum_verified": sum(r["verified"] for r in R),
           "thresholds_from_validation": {"replacement": t_rep, "escalate_only": t_esc}, "test": {}}
    for d in ("chapman", "ptbxl"):
        T = (ds == d) & (sp == "test") & ok
        res = {}
        for name, hit in (("locked_high", s >= 0.15), ("candidate_replacement", c >= t_rep),
                          ("locked_flagged", s >= 0.05), ("locked_plus_escalation", (s >= 0.05) | (c >= t_esc))):
            res[name] = {"afib": rate(T & (y == 1), hit), "flutter": rate(T & (y == 2), hit),
                         "false_alarm": rate(T & (y == 0), hit)}
        res["auc"] = {"locked": round(float(roc_auc_score(y[T] > 0, s[T])), 4),
                      "candidate": round(float(roc_auc_score(y[T] > 0, c[T])), 4)}
        for a, b in (("locked_high", "candidate_replacement"), ("locked_flagged", "locked_plus_escalation")):
            A, B = res[a], res[b]
            res["pass_" + b] = bool(B["afib"][2] > A["afib"][2] and B["flutter"][2] > A["flutter"][2]
                                    and B["false_alarm"][2] - A["false_alarm"][2] <= 0.5)
        V = (ds == d) & (sp == "val")
        res["quality_gate_sweep_validation"] = {
            str(t): {"coverage_of_af_flutter": rate(V & (y > 0), q < t),
                     "af_flutter_high": rate(V & (y > 0), (q < t) & (raw >= 0.15)),
                     "other_high": rate(V & (y == 0), (q < t) & (raw >= 0.15))}
            for t in (0.05, 0.1, 0.2, 0.5, 1.01)}
        out["test"][d] = res
    # Transfer test: train on one source only, test on the other, which it never saw.
    # Thresholds come from the training source's own validation split.
    def transfer(train_ds, test_ds):
        tr = (ds == train_ds) & (sp == "train")
        m2 = HistGradientBoostingClassifier(max_iter=400, learning_rate=.04, max_leaf_nodes=31,
                                            l2_regularization=1.0, early_stopping=False, random_state=7)
        m2.fit(X[tr], y[tr] > 0)
        c2 = m2.predict_proba(X)[:, 1]
        neg = (ds == train_ds) & (sp == "val") & ok & (y == 0)
        t2 = float(np.quantile(c2[neg], np.mean(s[neg] < 0.15)))
        T = (ds == test_ds) & ok
        res = {}
        for name, hit in (("locked_high", s >= 0.15), ("candidate_replacement", c2 >= t2)):
            res[name] = {"afib": rate(T & (y == 1), hit), "flutter": rate(T & (y == 2), hit),
                         "false_alarm": rate(T & (y == 0), hit)}
        A, B = res["locked_high"], res["candidate_replacement"]
        res["pass"] = bool(B["afib"][2] > A["afib"][2] and B["flutter"][2] > A["flutter"][2]
                           and B["false_alarm"][2] - A["false_alarm"][2] <= 0.5)
        res["threshold"] = t2
        res["auc"] = {"locked": round(float(roc_auc_score(y[T] > 0, s[T])), 4),
                      "candidate": round(float(roc_auc_score(y[T] > 0, c2[T])), 4)}
        return res
    out["transfer"] = {"train_chapman_test_ptbxl": transfer("chapman", "ptbxl"),
                       "train_ptbxl_test_chapman": transfer("ptbxl", "chapman")}
    # PRE-REGISTERED (written before this run): escalation-only check on transfer data.
    # Only recordings the locked model rates low (score < 0.05) can be escalated.
    # Escalation threshold = 99.5th percentile of other-rhythm low-band scores in the
    # training source's validation split. PASS: on each test set, AF and flutter caught
    # (locked flagged + escalations) must exceed locked flagged alone, and false alarms
    # may rise by at most 0.5 points. All results are reported, pass or fail.
    def transfer_escalation(train_ds, test_ds):
        tr = (ds == train_ds) & (sp == "train")
        m2 = HistGradientBoostingClassifier(max_iter=400, learning_rate=.04, max_leaf_nodes=31,
                                            l2_regularization=1.0, early_stopping=False, random_state=7)
        m2.fit(X[tr], y[tr] > 0)
        c2 = m2.predict_proba(X)[:, 1]
        low_val = (ds == train_ds) & (sp == "val") & ok & (s < 0.05) & (y == 0)
        t_esc = float(np.quantile(c2[low_val], 0.995))
        T = (ds == test_ds) & ok
        flagged = s >= 0.05
        esc = (s < 0.05) & (c2 >= t_esc)
        res = {"threshold": t_esc, "escalations": {"afib": rate(T & (y == 1) & esc, esc),
               "flutter": rate(T & (y == 2) & esc, esc)}}
        for name, hit in (("locked_flagged", flagged), ("locked_plus_escalation", flagged | esc)):
            res[name] = {"afib": rate(T & (y == 1), hit), "flutter": rate(T & (y == 2), hit),
                         "false_alarm": rate(T & (y == 0), hit)}
        A, B = res["locked_flagged"], res["locked_plus_escalation"]
        res["pass"] = bool(B["afib"][1] and B["afib"][2] > A["afib"][2] and B["flutter"][2] > A["flutter"][2]
                           and B["false_alarm"][2] - A["false_alarm"][2] <= 0.5)
        return res
    out["transfer_escalation"] = {"train_chapman_test_ptbxl": transfer_escalation("chapman", "ptbxl"),
                                  "train_ptbxl_test_chapman": transfer_escalation("ptbxl", "chapman")}
    rep = os.path.join(BASE, "reports")
    trees = [[[int(n["is_leaf"]), float(n["value"]), int(n["feature_idx"]), float(n["num_threshold"]),
               int(n["missing_go_to_left"]), int(n["left"]), int(n["right"])] for n in it[0].nodes] for it in m._predictors]
    blob = json.dumps({"baseline": float(np.ravel(m._baseline_prediction)[0]), "trees": trees}, separators=(",", ":")).encode()
    open(os.path.join(rep, "hf-experiment-candidate-model.json"), "wb").write(blob)
    out["candidate_model_sha256"] = hashlib.sha256(blob).hexdigest()
    mdl = json.loads(blob)
    ref = m.predict_proba(X[:2000])[:, 1]
    mine = np.array([predict_candidate(mdl, X[i]) for i in range(2000)])
    out["export_check_max_error"] = float(np.max(np.abs(ref - mine)))
    assert out["export_check_max_error"] < 1e-9, out["export_check_max_error"]
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(rep, "hf-experiment.json"), "w"), indent=1)

def _init(paths):
    global PATHS
    PATHS = paths

if __name__ == "__main__":
    main()
