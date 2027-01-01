"""API concurrency / throughput test on REAL recordings.

Starts the agent API with uvicorn as a separate process (real HTTP, real
sockets), creates one test patient, then sends POST /recordings with real
CinC 2017 recordings at several concurrency levels. Reports throughput,
latency percentiles, status codes and error types per level.

Test data only: public CinC 2017 files. The SQLite DB and logs are written
to a directory OUTSIDE the repo (LOAD_DIR) and are never committed.

Run from cardia/:  python validation/api_load_test.py
Outputs: reports/api-load-test.json and reports/api-load-test.md
"""
import json, os, platform, subprocess, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import requests
from scipy.io import loadmat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # cardia/
CINC = os.path.join(ROOT, "data", "training2017")
REPORTS = os.path.join(ROOT, "reports")
LOAD_DIR = os.environ.get("LOAD_DIR", "/home/claude/loadtest")
PORT = int(os.environ.get("LOAD_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
ADMIN = {"X-API-Key": "load-admin-key"}  # setup only: creates the test patient
LEVELS = [int(x) for x in os.environ.get("LOAD_LEVELS", "1,4,8,16").split(",")]
PER_LEVEL = int(os.environ.get("LOAD_PER_LEVEL", "600"))
N_SOURCE = 200  # distinct real recordings cycled through

# One ingest key per simulated client, as each device or site would have.
# The API limits each key to 240 requests per minute, so a shared key would
# measure the rate limiter instead of the server.
def _keys_for_level(level):
    # at least 4 keys so each key stays well under 240 requests per minute
    return [f"load-{level}-{i}" for i in range(max(level, 4))]
ALL_LEVEL_KEYS = {L: _keys_for_level(L) for L in LEVELS}
RL_KEY = "load-ratelimit-probe"


def load_recordings():
    names = sorted(f[:-4] for f in os.listdir(CINC) if f.endswith(".mat"))[:N_SOURCE]
    out = []
    for nm in names:
        sig = loadmat(os.path.join(CINC, nm + ".mat"))["val"][0].astype(float)
        out.append((nm, [round(float(x), 2) for x in sig]))
    return out


def _phi_key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def start_server():
    os.makedirs(LOAD_DIR, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "CARDIA_DB": os.path.join(LOAD_DIR, "cardia_load.db"),
        "CARDIA_API_KEYS": ",".join(
            [f"{k}:ingest:loadtest-{k}:default" for L in LEVELS for k in ALL_LEVEL_KEYS[L]]
            + [f"{RL_KEY}:ingest:loadtest-ratelimit:default",
               "load-admin-key:admin:loadadmin:default"]),
        "CARDIA_ENV": "development",
        "CARDIA_PHI_KEY": _phi_key(),  # random per run, never written to disk or the repo
    })
    log = open(os.path.join(LOAD_DIR, "uvicorn.log"), "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "agent.api:app", "--host", "127.0.0.1",
         "--port", str(PORT), "--workers", "1", "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            if requests.get(BASE + "/health", timeout=2).status_code == 200:
                return proc
        except requests.RequestException:
            pass
        time.sleep(0.2)
    proc.kill()
    raise RuntimeError("server did not become healthy; see " + os.path.join(LOAD_DIR, "uvicorn.log"))


def create_patient():
    body = {"name": "Load Test Patient", "age": 60, "sex": "F", "phone": "+10000000000",
            "risk": {}, "consent_status": "granted", "consent_version": "load-test-v1"}
    r = requests.post(BASE + "/patients", json=body, headers=ADMIN, timeout=30)
    if r.status_code != 201:
        raise RuntimeError(f"patient create failed: {r.status_code} {r.text[:200]}")
    return r.json()["patient_id"]


def one_request(pid, nm, samples, key, api_key):
    body = {"patient_id": pid, "samples": samples, "fs": 300, "source": "load-test",
            "idempotency_key": key}
    t0 = time.perf_counter()
    try:
        r = requests.post(BASE + "/recordings", json=body, headers={"X-API-Key": api_key}, timeout=60)
        code = r.status_code
        err = None if code < 400 else (r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text[:80])
        if code >= 400 and not isinstance(err, str):
            err = str(err)[:120]
    except requests.RequestException as e:
        code, err = 0, type(e).__name__
    return code, (time.perf_counter() - t0) * 1000, err


def run_level(pid, recs, level, tag):
    keys = ALL_LEVEL_KEYS[level]
    jobs = [(pid, *recs[i % len(recs)], f"{tag}-{level}-{i}", keys[i % len(keys)]) for i in range(PER_LEVEL)]
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=level) as ex:
        results = list(ex.map(lambda j: one_request(j[0], j[1], j[2], j[3], j[4]), jobs))
    wall = time.perf_counter() - t0
    lat = np.array([r[1] for r in results])
    codes = Counter(r[0] for r in results)
    errs = Counter(str(r[2]) for r in results if r[2] is not None)
    ok = codes.get(201, 0)
    return {
        "concurrency": level, "requests": PER_LEVEL, "wall_s": round(wall, 2),
        "throughput_rps": round(PER_LEVEL / wall, 2), "ok_201": ok,
        "success_rate": round(ok / PER_LEVEL, 4),
        "status_codes": {str(k): v for k, v in codes.items()},
        "error_types": dict(errs.most_common(5)),
        "latency_ms_p50": round(float(np.percentile(lat, 50)), 1),
        "latency_ms_p95": round(float(np.percentile(lat, 95)), 1),
        "latency_ms_p99": round(float(np.percentile(lat, 99)), 1),
        "latency_ms_max": round(float(lat.max()), 1),
    }


def main():
    recs = load_recordings()
    proc = start_server()
    try:
        pid = create_patient()
        tag = time.strftime("%H%M%S")
        # Warm-up so model loading does not distort the first level
        for i in range(3):
            one_request(pid, *recs[i], f"warm-{tag}-{i}", ALL_LEVEL_KEYS[LEVELS[0]][0])
        # Rate-limit check: one key, 260 sequential requests. Expect 240 accepted, then 429.
        rl = Counter(one_request(pid, *recs[i % len(recs)], f"rl-{tag}-{i}", RL_KEY)[0] for i in range(260))
        rate_limit_check = {"key_requests": 260, "status_codes": {str(k): v for k, v in rl.items()},
                            "limit_per_min": 240}
        levels = [run_level(pid, recs, c, tag) for c in LEVELS]
        try:
            stats = requests.get(BASE + "/stats", headers=ADMIN, timeout=10).json()
        except Exception as e:
            stats = {"error": type(e).__name__}
    finally:
        proc.terminate()
        proc.wait(timeout=20)
    out = {
        "server": {"app": "agent.api:app", "workers": 1, "server": "uvicorn",
                   "db": "SQLite (CARDIA_DB outside repo)", "platform": platform.platform(),
                   "cpus": os.cpu_count(), "python": platform.python_version()},
        "data": {"source": f"first {N_SOURCE} CinC 2017 recordings (real), fs=300", "keys": "at least four ingest keys per level, spread across clients",
                 "requests_per_level": PER_LEVEL, "levels": LEVELS},
        "levels": levels,
        "rate_limit_check": rate_limit_check,
        "server_stats_after": stats,
        "note": "Single-process server on a 2-CPU host. Client and server share the host, so client overhead is included.",
    }
    with open(os.path.join(REPORTS, "api-load-test.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(REPORTS, "api-load-test.md"), "w") as f:
        f.write(to_md(out))
    print(to_md(out))


def to_md(o):
    L = ["# API concurrency test (real CinC recordings)\n",
         f"Server: {o['server']['app']}, {o['server']['workers']} worker, uvicorn, {o['server']['db']}. "
         f"Host: {o['server']['cpus']} CPUs. {o['data']['source']}. "
         f"{o['data']['requests_per_level']} POST /recordings per level.\n",
         "| Concurrency | Throughput (req/s) | Success | p50 ms | p95 ms | p99 ms | Status codes | Errors |",
         "|---|---|---|---|---|---|---|---|"]
    for l in o["levels"]:
        L.append(f"| {l['concurrency']} | {l['throughput_rps']} | {l['success_rate']:.2%} | {l['latency_ms_p50']} | "
                 f"{l['latency_ms_p95']} | {l['latency_ms_p99']} | {l['status_codes']} | {l['error_types'] or '-'} |")
    rl = o["rate_limit_check"]
    L.append(f"\nRate-limit check: one key, {rl['key_requests']} sequential requests, status codes {rl['status_codes']} (limit {rl['limit_per_min']}/min per key).\n")
    L.append("Each concurrency level spreads its requests over at least four ingest keys (the API limits each key to 240 requests per minute), so the per-key limit does not cap the measurement.\n")
    L.append(o["note"])
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
