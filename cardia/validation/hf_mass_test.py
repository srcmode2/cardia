"""Mass test of the full ingest path on PTB-XL downloaded from Hugging Face.
Real recordings only; nothing resampled, filled in or generated.
Every file used is checked against the dataset's SHA256SUMS.txt."""
import ast, collections, csv, hashlib, json, math, os, sys, tempfile, zipfile
import numpy as np
from huggingface_hub import hf_hub_download, snapshot_download

REPO = "longisland3/ptb-xl"
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, BASE)
os.environ["CARDIA_DB"] = os.path.join(tempfile.mkdtemp(), "hf.db")

def get(name):
    return hf_hub_download(REPO, name, repo_type="dataset")

def fetch():
    out = tempfile.mkdtemp()
    for z in ("dataset.zip", "ptb-xl-data.zip"):
        with zipfile.ZipFile(get(z)) as f:
            names = [n for n in f.namelist() if "records500/" in n and n.endswith((".dat", ".hea"))]
            print(z, "records500 files:", len(names), flush=True)
            if len(names) >= 40000:
                for n in names:
                    rel = n[n.index("records500/"):]
                    os.makedirs(os.path.join(out, os.path.dirname(rel)), exist_ok=True)
                    with open(os.path.join(out, rel), "wb") as g:
                        g.write(f.read(n))
                return out
    return snapshot_download(REPO, repo_type="dataset", allow_patterns=["records500/*"])

def wilson(k, n):
    if not n:
        return "0/0"
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c, h = (p + z * z / 2 / n) / d, z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d
    return f"{k}/{n} = {100*p:.1f}% (95% CI {100*(c-h):.1f}-{100*(c+h):.1f})"

def main():
    from agent import core, integrity
    meta = list(csv.DictReader(open(get("ptbxl_database.csv"), encoding="utf-8")))
    sums = {l.split()[1]: l.split()[0] for l in open(get("SHA256SUMS.txt")) if len(l.split()) == 2}
    root = fetch()
    rows = []
    for i, r in enumerate(meta):
        rel = r["filename_hr"]
        blobs = {e: open(os.path.join(root, rel + e), "rb").read() for e in (".hea", ".dat")}
        row = {"id": r["ecg_id"], "codes": ast.literal_eval(r["scp_codes"])}
        if any(hashlib.sha256(b).hexdigest() != sums.get(rel + e) for e, b in blobs.items()):
            rows.append(dict(row, band="hash_mismatch"))
            continue
        head = blobs[".hea"].decode().split("\n")
        lead = head[1].split()
        assert lead[-1] == "I"
        d = np.frombuffer(blobs[".dat"], dtype="<i2").reshape(-1, int(head[0].split()[1]))[:, 0]
        x = (d - int(lead[4])) / float(lead[2].split("(")[0])
        try:
            pid = core.add_patient("ptbxl-" + r["ecg_id"])
            pid = pid["id"] if isinstance(pid, dict) else pid
            res = core.ingest(pid, x.tolist(), 500, source="hf:" + REPO,
                              environment="research", lead_config="lead_i")
            rows.append(dict(row, band=res["band"], score=res.get("afib_score"), state=res["state"]))
        except Exception as e:
            rows.append(dict(row, band="error", error=f"{type(e).__name__}: {e}"))
        if i % 1000 == 0:
            print("processed", i, flush=True)

    def group(c):
        if "AFIB" in c: return "AFIB"
        if "AFLT" in c: return "FLUTTER"
        if "PACE" in c: return "PACED"
        if "NORM" in c and set(c) <= {"NORM", "SR"}: return "NORMAL"
        return "OTHER"

    summary = {"source": "hf:" + REPO, "records": len(rows), "model_version": core.MODEL_VERSION,
               "bands": dict(collections.Counter(r["band"] for r in rows)),
               "errors": collections.Counter(r["error"] for r in rows if "error" in r).most_common(5),
               "groups": {}}
    for g in ("AFIB", "FLUTTER", "NORMAL", "PACED", "OTHER"):
        rs = [r for r in rows if group(r["codes"]) == g]
        sc = [r for r in rs if r["band"] in ("low", "borderline", "high")]
        summary["groups"][g] = {
            "n": len(rs), "bands": dict(collections.Counter(r["band"] for r in rs)),
            "high_of_scored": wilson(sum(r["band"] == "high" for r in sc), len(sc)),
            "high_or_borderline_of_scored": wilson(sum(r["band"] != "low" for r in sc), len(sc))}
    summary["integrity"] = integrity.verify()
    rep = os.path.join(BASE, "reports")
    json.dump(summary, open(os.path.join(rep, "hf-mass-test.json"), "w"), indent=1)
    json.dump(rows, open(os.path.join(rep, "hf-mass-test-rows.json"), "w"))
    print(json.dumps(summary, indent=1))

if __name__ == "__main__":
    main()
