"""Fresh real-data batch invariants: records offset beyond earlier batches,
through full clinical pipeline. Locked thresholds. No simulation."""
import csv, json, os, sys
os.environ["CARDIA_DB"] = f"/tmp/cardia_fresh_{os.environ.get('FRESH_OFFSET','300')}_{os.getpid()}.db"
for _sfx in ("", "-wal", "-shm"):
    if os.path.exists(os.environ["CARDIA_DB"] + _sfx):
        os.remove(os.environ["CARDIA_DB"] + _sfx)
sys.path.insert(0, ".")
import scipy.io
from agent import core, clinical, integrity

labels = {r[0]: r[1] for r in csv.reader(open("data/training2017/REFERENCE.csv"))}
by = {}
for n, lab in sorted(labels.items()):
    by.setdefault(lab, []).append(n)
picked = []
for lab in "NAO~":
    off=int(os.environ.get("FRESH_OFFSET","300"))
    picked += [(n, lab) for n in by[lab][off:off+50]]  # fresh offset
pid = core.add_patient("Fresh Batch", 70, consent_status="granted")
results = {}
for name, lab in picked:
    sig = scipy.io.loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)
    r = clinical.ingest_with_safety(pid, list(sig), 300)
    results.setdefault(lab, []).append(r["band"])
    if r["band"] == "unreadable":
        assert r.get("afib_score") is None, (name, r)
    if r["band"] in ("high", "borderline"):
        q = [t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]]
        assert q, (name, "no clinician task for flagged band")
from collections import Counter
summary = {lab: dict(Counter(b)) for lab, b in results.items()}
v = integrity.verify()
print(json.dumps({"n": len(picked), "by_label": summary,
                  "integrity_issues": len(v["issues"]),
                  "audit_chain_breaks": v["audit_chain_breaks"]}, indent=1))
assert v["audit_chain_breaks"] == 0
crit = [i for i in v["issues"] if i.get("severity") == "critical"]
assert not crit, crit
json.dump({"offset": int(os.environ.get("FRESH_OFFSET","300")), "by_label": summary}, open("reports/fresh-batch-invariants.json", "w"), indent=1)
