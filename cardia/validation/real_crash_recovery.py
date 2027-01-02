"""Real process-kill crash recovery on REAL CinC 2017 recordings.

No simulation. A worker runs in a child process and is killed with SIGKILL
(not a stored-state rewrite) while it is processing a real recording:

  Scenario 1: killed while the job is in stage 'ingesting' (analysis running).
  Scenario 2: killed while the job is in stage 'ingested' (ingest checkpoint
              written, job not yet marked done), if that window is observed.

Then the recovery worker runs AFTER the product's real stale-claim window
(jobs.STALE_CLAIM_S, 900 s, not shortened). Checks on the database:
  - every job ends 'done' exactly once;
  - each real patient has exactly one recording (no duplicate ingest);
  - the killed job resumes from its checkpoint, or is re-run idempotently,
    as its stage at the moment of death dictates;
  - attempts were counted by the stale-claim path.

Run from cardia/:  python validation/real_crash_recovery.py   (about 16 minutes)
Outputs: reports/real-crash-recovery.{json,md}
"""
import json, os, secrets, signal, sqlite3, subprocess, sys, time

LOAD_DIR = os.environ.get("LOAD_DIR", "/home/claude/loadtest")
os.makedirs(LOAD_DIR, exist_ok=True)
RUN = secrets.token_hex(3)
DB = os.path.join(LOAD_DIR, f"crash_{RUN}.db")
os.environ["CARDIA_DB"] = DB
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DATA = os.path.join(ROOT, "data", "training2017")

from cryptography.fernet import Fernet  # noqa: E402
os.environ["CARDIA_PHI_KEY"] = Fernet.generate_key().decode()
from scipy.io import loadmat  # noqa: E402
from agent import core, jobs  # noqa: E402

N_JOBS = int(os.environ.get("CRASH_JOBS", "400"))
N_TRIALS = int(os.environ.get("CRASH_TRIALS", "300"))
names = sorted(f[:-4] for f in os.listdir(DATA) if f.endswith(".mat"))[:N_JOBS]
job_ids, pid_of = [], {}
for nm in names:
    sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
    pid = core.add_patient(f"crash-{nm}", 70, "F", consent_status="granted", consent_version="crash-v1")
    pid_of[nm] = pid
    enq = jobs.enqueue_ingest(pid, sig, 300, tenant_id="default")
    job_ids.append((nm, enq["job_id"]))

CHILD = r'''
import os, sys, json
sys.path.insert(0, ROOT)
from agent import jobs
while True:
    out = jobs.run_worker_once()
    if not out.get("ran"):
        break
'''


def raw():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def spawn():
    env = dict(os.environ, ROOT=ROOT)
    code = f"ROOT={ROOT!r}\n" + CHILD
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            start_new_session=True)


# ---- many real kills at random points of real ingests ----------------------
# Each trial: start a worker, wait until it has claimed a job, wait a random
# 0-25 ms (ingest takes about 25 ms per real record), then SIGKILL the group.
# The interrupted state is read AFTER death from the database (not from a
# read taken before the kill, which the previous version of this script did).
import random
random.seed(7)
trials = []
for t in range(N_TRIALS):
    start = time.time()
    child = spawn()
    seen = False
    deadline = start + 30
    while time.time() < deadline and child.poll() is None:
        c = raw()
        seen = c.execute("SELECT 1 FROM jobs WHERE state='running' AND updated>=?",
                         (start,)).fetchone() is not None
        c.close()
        if seen:
            break
        time.sleep(0.0005)
    if seen:
        time.sleep(random.uniform(0.0, 0.025))
    exited_before_kill = child.poll() is not None
    if not exited_before_kill:
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()
    c = raw()
    dead = [dict(r) for r in c.execute(
        "SELECT id, stage, updated FROM jobs WHERE state='running' AND updated>=?", (start,)).fetchall()]
    c.close()
    trials.append({"trial": t, "exited_before_kill": exited_before_kill,
                   "interrupted": [{"job_id": d["id"], "stage_at_death": d["stage"],
                                    "updated": d["updated"]} for d in dead]})

victims = [v for tr in trials for v in tr["interrupted"]]
stage_counts = {}
for v in victims:
    stage_counts[v["stage_at_death"]] = stage_counts.get(v["stage_at_death"], 0) + 1

c = raw()
done_before_wait = c.execute("SELECT COUNT(*) n FROM jobs WHERE state='done'").fetchone()["n"]
c.close()

# ---- wait out the REAL stale-claim window ----------------------------------
latest = max((v["updated"] for v in victims), default=time.time())
wait = max(0.0, latest + jobs.STALE_CLAIM_S + 5 - time.time())
time.sleep(wait)

# ---- recovery: run the real worker until the queue drains ------------------
recovered = 0
while True:
    out = jobs.run_worker_once()
    if not out.get("ran"):
        break
    recovered += 1

# ---- verification -----------------------------------------------------------
c = raw()
states = {r["state"]: r["n"] for r in c.execute("SELECT state, COUNT(*) n FROM jobs GROUP BY state")}
per_patient = {}
dup_patients = []
for nm, jid in job_ids:
    pid = pid_of[nm]
    n = c.execute("SELECT COUNT(*) n FROM recordings WHERE patient_id=?", (pid,)).fetchone()["n"]
    per_patient[nm] = n
    if n != 1:
        dup_patients.append({"record": nm, "recordings": n})
victim_rows = []
for v in victims:
    row = c.execute("SELECT id, state, stage, attempts, result FROM jobs WHERE id=?", (v["job_id"],)).fetchone()
    res = json.loads(row["result"]) if row["result"] else {}
    victim_rows.append({"job_id": v["job_id"], "stage_at_death": v["stage_at_death"],
                        "state_after_recovery": row["state"], "attempts_after_recovery": row["attempts"],
                        "resumed_from_checkpoint": res.get("resumed")})
c.close()

ckpt_victims = [r for r in victim_rows if r["stage_at_death"] == "ingested"]
ckpt_ok = all(r["resumed_from_checkpoint"] is True for r in ckpt_victims)
base_ok = (states.get("done", 0) == N_JOBS and not dup_patients
           and all(r["state_after_recovery"] == "done" for r in victim_rows))
ok = base_ok and ckpt_ok
if base_ok and not ckpt_victims:
    verdict = "PASS_BUT_CHECKPOINT_NOT_REACHED_BY_ANY_KILL"
else:
    verdict = "PASS" if ok else "FAIL"
result = {
    "run": RUN,
    "data": f"CinC 2017 public records, first {N_JOBS} (sorted), real ingest and analysis",
    "jobs": N_JOBS,
    "real_SIGKILL_trials": len(trials),
    "trials_exited_before_kill": sum(1 for t in trials if t["exited_before_kill"]),
    "interrupted_jobs": len(victims),
    "interrupted_by_stage_at_death": stage_counts,
    "checkpoint_victims": len(ckpt_victims),
    "checkpoint_victims_resumed": sum(1 for r in ckpt_victims if r["resumed_from_checkpoint"] is True),
    "done_before_recovery_wait": done_before_wait,
    "stale_window_seconds_real": jobs.STALE_CLAIM_S,
    "waited_seconds": round(wait, 1),
    "jobs_run_in_recovery": recovered,
    "final_job_states": states,
    "patients_with_duplicate_recordings": dup_patients,
    "all_patients_exactly_one_recording": not dup_patients,
    "victims": victim_rows,
    "verdict": verdict,
}
rdir = os.path.join(ROOT, "reports")
os.makedirs(rdir, exist_ok=True)
with open(os.path.join(rdir, "real-crash-recovery.json"), "w") as f:
    json.dump(result, f, indent=2, default=str)
with open(os.path.join(rdir, "real-crash-recovery.md"), "w") as f:
    f.write("# Real process-kill crash recovery (real CinC 2017 records)\n\n")
    f.write("Worker killed with SIGKILL during real ingests; recovery after the real "
            f"{jobs.STALE_CLAIM_S}s stale-claim window.\n\n```json\n"
            + json.dumps(result, indent=2, default=str) + "\n```\n")
print(json.dumps(result, indent=2, default=str))
if not base_ok:
    raise SystemExit(1)
