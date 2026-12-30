"""End-to-end test on REAL CinC2017 records only. No demo data."""
import os, sys, tempfile
os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scipy.io import loadmat
from agent import core

def load(name):
    return loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float).tolist()

pid = core.add_patient("Test Patient (real-record test)", age=72,
                       risk={"hypertension": True}, consent_status="granted")
for name, truth in [("A00001", "Normal"), ("A00004", "AFib"),
                    ("A00008", "Other"), ("A00022", "Noisy")]:
    r = core.ingest(pid, load(name), 300, source=f"CinC2017/{name}")
    print(name, truth, "-> band:", r["band"],
          "quality:", round(r["quality_score"], 3),
          "afib:", None if r.get("afib_score") is None else round(r["afib_score"], 3),
          "state:", r["state"])
    if name == "A00004":
        rid = r["recording_id"]

print("\nQueue (danger-ordered):")
for t in core.queue():
    print(" ", t["kind"], "prio", t["priority"], "band", t["band"])

print("\nClinician confirms AFib -> agent drives pathway:")
print(core.clinician_decision(rid, "afib_confirmed"))
for t in core.queue():
    print(" ", t["kind"], "prio", t["priority"])

print("\nSweep (simulate overdue by sweeping far future):")
print(core.sweep(now=4102444800))
print("\nStats:", core.stats())
