"""Small local load test via FastAPI TestClient.

SYNTHETIC TRAFFIC: request pattern/concurrency is synthetic load, not clinic
traffic and not clinical evidence. ECG payload is the real PhysioNet CinC2017
A00001 record when present, else a labelled synthetic sine (timing only).
Run: .venv/bin/python tools/load_test.py [n_requests] [concurrency]
"""
import os, statistics, sys, tempfile, threading, time
os.environ.setdefault("CARDIA_DB", tempfile.mktemp(suffix=".db"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from agent.api import app

def pct(xs, q):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(q * len(xs)))]

def main(n=60, conc=6):
    client = TestClient(app)
    try:
        from scipy.io import loadmat
        samples = loadmat("data/training2017/A00001.mat")["val"][0].astype(float).tolist()
        payload_src = "real PhysioNet A00001"
    except Exception:
        import math
        samples = [math.sin(i / 10) for i in range(9000)]
        payload_src = "SYNTHETIC sine (timing only)"
    pid = client.post("/patients", json={"name": "Load Test", "age": 70}).json()["patient_id"]
    results = {"health": [], "queue": [], "stats": [], "ingest": []}
    errors = []
    def worker(wid):
        c = TestClient(app)
        for i in range(n // conc):
            for name, fn in [("health", lambda: c.get("/health")),
                             ("queue", lambda: c.get("/queue")),
                             ("stats", lambda: c.get("/stats")),
                             ("ingest", lambda: c.post("/recordings", json={
                                 "patient_id": pid, "samples": samples, "fs": 300,
                                 "idempotency_key": f"load-{wid}-{i}"}))]:
                t0 = time.perf_counter()
                r = fn()
                results[name].append((time.perf_counter() - t0) * 1000)
                if r.status_code >= 400:
                    errors.append((name, r.status_code))
    t0 = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(w,)) for w in range(conc)]
    [t.start() for t in threads]; [t.join() for t in threads]
    wall = time.perf_counter() - t0
    print(f"SYNTHETIC TRAFFIC load test: {n} rounds x4 endpoints, concurrency={conc}, payload={payload_src}")
    print(f"wall={wall:.2f}s errors={errors[:5]} n_errors={len(errors)}")
    for name, xs in results.items():
        print(f"{name:7s} n={len(xs)} mean={statistics.mean(xs):.1f}ms "
              f"p50={pct(xs,0.5):.1f}ms p95={pct(xs,0.95):.1f}ms max={max(xs):.1f}ms")

if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 60,
         int(sys.argv[2]) if len(sys.argv) > 2 else 6)
