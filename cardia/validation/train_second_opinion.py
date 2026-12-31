"""Train and export the escalate-only second-opinion model.
Data: PTB-XL folds 1-8 (CC BY 4.0) + CinC 2017 non-noisy (ODC-By 1.0).
Usage: python validation/train_second_opinion.py PTBXL_DIR CINC_TRAINING2017_DIR
"""
import ast, csv, hashlib, json, os, sys, warnings
from multiprocessing import Pool
import numpy as np
from scipy.io import loadmat
from sklearn.ensemble import HistGradientBoostingClassifier
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, BASE)
from agent import second_opinion as so
from agent.core import analyze
warnings.filterwarnings("ignore")

def ptb(args):
    root, r = args
    base = os.path.join(root, r["filename_hr"])
    head = open(base + ".hea").read().split("\n")
    lead = head[1].split()
    assert lead[-1] == "I"
    x = np.fromfile(base + ".dat", dtype="<i2").reshape(-1, int(head[0].split()[1]))[:, 0]
    x = (x - int(lead[4])) / float(lead[2].split("(")[0])
    codes = ast.literal_eval(r["scp_codes"])
    return int(r["strat_fold"]), int("AFIB" in codes or "AFLT" in codes), so.features(x, 500), analyze(x, 500).get("afib_score")

def cinc(args):
    root, (name, label) = args
    x = loadmat(os.path.join(root, name + ".mat"))["val"][0] / 1000.0
    return label, so.features(x, 300)

def main(ptb_dir, cinc_dir):
    with Pool(os.cpu_count()) as p:
        P = p.map(ptb, [(ptb_dir, r) for r in csv.DictReader(open(os.path.join(ptb_dir, "ptbxl_database.csv")))], chunksize=50)
        C = p.map(cinc, [(cinc_dir, r) for r in csv.reader(open(os.path.join(cinc_dir, "REFERENCE.csv")))], chunksize=50)
    X = [r[2] for r in P if r[0] <= 8] + [f for l, f in C if l != "~"]
    y = [r[1] for r in P if r[0] <= 8] + [int(l == "A") for l, f in C if l != "~"]
    m = HistGradientBoostingClassifier(max_iter=400, learning_rate=.04, max_leaf_nodes=31,
                                       l2_regularization=1.0, early_stopping=False, random_state=7)
    m.fit(np.array(X), np.array(y))
    trees = [[[int(n["is_leaf"]), float(n["value"]), int(n["feature_idx"]),
               float(n["num_threshold"]), int(n["missing_go_to_left"]), int(n["left"]), int(n["right"])]
              for n in it[0].nodes] for it in m._predictors]
    so._MODEL = {"baseline": float(np.ravel(m._baseline_prediction)[0]), "trees": trees}
    blob = json.dumps(so._MODEL, separators=(",", ":")).encode()
    open(os.path.join(BASE, "data", "second_opinion_v1.json"), "wb").write(blob)
    check = np.array([r[2] for r in P[::40]])
    drift = max(abs(so.predict(v) - q) for v, q in zip(check, m.predict_proba(check)[:, 1]))
    assert drift < 1e-9, drift
    test = [r for r in P if r[0] == 10 and r[3] is not None and r[3] < 0.05]
    out = {"sha256": hashlib.sha256(blob).hexdigest(), "threshold": so.THRESHOLD,
           "export_max_error": drift,
           "ptbxl_fold10_low_band": {
               name: [sum(so.predict(r[2]) >= so.THRESHOLD for r in test if r[1] == k), sum(r[1] == k for r in test)]
               for k, name in ((1, "afib_flutter_escalated"), (0, "other_escalated"))}}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(BASE, "reports", "second-opinion-v1.json"), "w"), indent=1)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
