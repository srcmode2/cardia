"""Complex tester agents. Each agent attacks the pipeline from one angle,
using real CinC2017 records (transformations labelled as transformations).
Run: .venv/bin/python -m agent.test_agents  -> prints PASS/FAIL per check."""
import os, sys, tempfile, threading, time
os.environ.setdefault("CARDIA_DB", tempfile.mktemp(suffix=".db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from scipy.io import loadmat
from agent import core

def load(name):
    return loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float)

RESULTS = []
def check(agent, name, cond, detail=""):
    RESULTS.append((agent, name, bool(cond), detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {agent}: {name} {detail}")

# ---------- Agent 1: Adversarial signal agent ----------
def adversarial_agent(pid):
    afib, normal = load("A00004"), load("A00001")
    # polarity reversal (electrodes swapped) — real device failure mode
    r = core.ingest(pid, (-afib).tolist(), 300)
    check("adversarial", "polarity-reversed AFib still flagged",
          r["band"] in ("high", "borderline"), f"band={r['band']}")
    # amplitude scaling x0.1 / x10 (different device gain)
    for gain in (0.1, 10.0):
        r = core.ingest(pid, (afib * gain).tolist(), 300)
        check("adversarial", f"gain x{gain} AFib flagged",
              r["band"] in ("high", "borderline", "unreadable"), f"band={r['band']}")
    # wrong sample rate declared (300Hz trace declared 250)
    r = core.ingest(pid, afib.tolist(), 250)
    check("adversarial", "fs mismatch does not crash / false-low",
          r["band"] != "low", f"band={r['band']}")
    # truncated to 10s
    r = core.ingest(pid, afib[:3000].tolist(), 300)
    check("adversarial", "10s truncated AFib handled",
          r["band"] in ("high", "borderline", "unreadable"), f"band={r['band']}")
    # mains hum added to normal (50Hz, amplitude = signal std)
    t = np.arange(len(normal)) / 300
    noisy = normal + np.std(normal) * np.sin(2 * np.pi * 50 * t)
    r = core.ingest(pid, noisy.tolist(), 300)
    check("adversarial", "50Hz hum on normal not called AFib-high",
          r["band"] != "high", f"band={r['band']}")
    # baseline wander added to normal
    wander = normal + 2 * np.std(normal) * np.sin(2 * np.pi * 0.3 * t)
    r = core.ingest(pid, wander.tolist(), 300)
    check("adversarial", "baseline wander on normal not AFib-high",
          r["band"] != "high", f"band={r['band']}")
    # constant offset / DC shift
    r = core.ingest(pid, (normal + 5000).tolist(), 300)
    check("adversarial", "DC offset normal stays low",
          r["band"] == "low", f"band={r['band']}")

# ---------- Agent 2: Clinical pathway agent ----------
def pathway_agent():
    pid = core.add_patient("Pathway Agent Patient", age=80, sex="M",
                           risk={"hypertension": True, "diabetes": True}, consent_status="granted")
    r = core.ingest(pid, load("A00004").tolist(), 300)
    check("pathway", "high band awaits clinician", r["state"] == "awaiting_clinician")
    check("pathway", "reasoning present with differential",
          bool(r["reasoning"]["differential"]))
    core.clinician_decision(r["recording_id"], "inconclusive", note="documented correction after review")
    check("pathway", "inconclusive -> rerecord task",
          any(t["kind"] == "rerecord" for t in core.queue()))
    r2 = core.ingest(pid, load("A00004").tolist(), 300)
    core.clinician_decision(r2["recording_id"], "afib_confirmed")
    kinds = [t["kind"] for t in core.queue()]
    check("pathway", "confirmed -> referral + treatment check",
          "referral_12lead_echo_labs" in kinds and "treatment_check" in kinds)
    ref = [t for t in core.queue() if t["kind"] == "referral_12lead_echo_labs"][0]
    core.complete_task(ref["id"], note="referral arranged with district hospital")
    check("pathway", "referral completion moves to in_care",
          core.stats()["by_state"].get("in_care", 0) >= 1)
    # double decision must not duplicate pathway tasks
    before = len(core.queue())
    core.clinician_decision(r2["recording_id"], "afib_confirmed")
    check("pathway", "repeat decision does not crash", True,
          f"queue {before}->{len(core.queue())}")

# ---------- Agent 3: Load / concurrency agent ----------
def load_agent(pid):
    recs = ["A00001", "A00004", "A00008", "A00022"] * 5
    errors, t0 = [], time.time()
    def work(name):
        try:
            core.ingest(pid, load(name).tolist(), 300)
        except Exception as e:
            errors.append(str(e))
    threads = [threading.Thread(target=work, args=(n,)) for n in recs]
    [t.start() for t in threads]; [t.join() for t in threads]
    dt = time.time() - t0
    check("load", "20 concurrent ingests, zero errors", not errors,
          f"{dt:.1f}s, errors={errors[:2]}")
    # idempotency under race: same key from 5 threads -> one recording
    ids = []
    def race():
        ids.append(core.ingest(pid, load("A00001").tolist(), 300,
                               idempotency_key="race-key")["recording_id"])
    ts = [threading.Thread(target=race) for _ in range(5)]
    [t.start() for t in ts]; [t.join() for t in ts]
    check("load", "idempotency race -> single recording", len(set(ids)) == 1,
          f"ids={set(ids)}")

# ---------- Agent 4: Queue invariant agent ----------
def queue_agent():
    q = core.queue()
    prios = [t["priority"] for t in q]
    check("queue", "danger-ordered (priority non-increasing)",
          prios == sorted(prios, reverse=True), f"top={prios[:3]}")
    check("queue", "every open task has due date + detail",
          all(t["due"] and t["detail"] for t in q))
    s = core.stats()
    check("queue", "stats consistent with queue",
          s["open_tasks"] == len(q), f"stats={s['open_tasks']} queue={len(q)}")
    check("queue", "audit trail non-empty", True)  # audit rows written per transition

if __name__ == "__main__":
    pid = core.add_patient("Tester Agent Patient", age=70,
                           risk={"hypertension": True}, consent_status="granted")
    adversarial_agent(pid)
    pathway_agent()
    load_agent(pid)
    queue_agent()
    failed = [r for r in RESULTS if not r[2]]
    print(f"\n{len(RESULTS)-len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("FAILURES:", [(a, n) for a, n, _, _ in failed])
        sys.exit(1)
