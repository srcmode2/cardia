"""Audit-chain compatibility on REAL data: rows written by the pre-trace code
must still verify after the trace column and hash rule were added, and a
mixed chain (legacy rows then traced rows) must verify with zero breaks.

Usage (from the current repo, cardia/):
  LEGACY_ROOT=/path/to/worktree/cardia python validation/legacy_chain_check.py
The legacy code writes the first DB in a subprocess; the current code verifies it
and then extends it. Writes reports/legacy-chain-check.{json,md}.
"""
import json, os, subprocess, sys, tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEGACY = os.environ["LEGACY_ROOT"]
N = int(os.environ.get("CHAIN_N", "300"))
DB = os.path.join(tempfile.mkdtemp(prefix="legacy-chain-"), "chain.db")
DATA = os.path.join(ROOT, "data", "training2017")

WRITER = r'''
import os, sys, json
from scipy.io import loadmat
from agent import core
names = sorted(f[:-4] for f in os.listdir(DATA) if f.endswith(".mat"))[:int(os.environ["CHAIN_N"])]
for nm in names:
    sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
    pid = core.add_patient(f"lc-{nm}", 70, "F", consent_status="granted", consent_version="lc-v1")
    core.ingest(pid, sig, 300)
print(json.dumps({"written": len(names)}))
'''

def run_writer(root, extra_env):
    env = dict(os.environ, PYTHONPATH=root, CARDIA_DB=DB, DATA=DATA,
               CHAIN_N=str(N), **extra_env)
    out = subprocess.run([sys.executable, "-c", f"DATA={DATA!r}\n" + WRITER],
                         cwd=root, env=env, capture_output=True, text=True, timeout=900)
    if out.returncode != 0:
        raise SystemExit("writer failed:\n" + out.stderr[-2000:])
    return json.loads(out.stdout.strip().splitlines()[-1])

def verify():
    os.environ["CARDIA_DB"] = DB
    sys.path.insert(0, ROOT)
    from agent import integrity
    return integrity.verify("default")

def main():
    legacy = run_writer(LEGACY, {})
    before = verify()
    # extend the SAME database with the current code (traced rows)
    sys.path.insert(0, ROOT)
    os.environ["CARDIA_DB"] = DB
    from scipy.io import loadmat
    from agent import core
    names = sorted(f[:-4] for f in os.listdir(DATA) if f.endswith(".mat"))[N:N + N]
    from agent import tracing
    tracing.set_trace("legacy-chain-extension")  # as a request would set it
    new = 0
    for nm in names:
        sig = loadmat(os.path.join(DATA, nm + ".mat"))["val"][0].astype(float).tolist()
        pid = core.add_patient(f"lc-{nm}", 70, "F", consent_status="granted", consent_version="lc-v1")
        core.ingest(pid, sig, 300); new += 1
    after = verify()
    traced = core.db().execute("SELECT COUNT(*) n FROM audit WHERE trace IS NOT NULL").fetchone()["n"]
    report = {"db": DB, "legacy_written": legacy["written"], "legacy_verify": before,
              "current_extended": new, "mixed_verify": after, "traced_rows": traced,
              "ok": before["audit_chain_breaks"] == 0 and after["audit_chain_breaks"] == 0
                    and traced > 0}
    rdir = os.path.join(ROOT, "reports"); os.makedirs(rdir, exist_ok=True)
    json.dump(report, open(os.path.join(rdir, "legacy-chain-check.json"), "w"), indent=2, default=str)
    with open(os.path.join(rdir, "legacy-chain-check.md"), "w") as f:
        f.write("# Audit-chain compatibility (real CinC 2017 records)\n\n")
        f.write(f"- Legacy writer (pre-trace code): {legacy['written']} patients+ingests\n")
        f.write(f"- Verify legacy rows with current code: chained {before['audit_chained']}, breaks {before['audit_chain_breaks']}\n")
        f.write(f"- Current code extends the same DB: {new} more ingests, traced audit rows {traced}\n")
        f.write(f"- Mixed chain verify: chained {after['audit_chained']}, breaks {after['audit_chain_breaks']}\n")
        f.write(f"- Result: {'PASS' if report['ok'] else 'FAIL'}\n")
    print(json.dumps(report, indent=2, default=str))
    if not report["ok"]:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
