# API concurrency test (real CinC recordings)

Server: agent.api:app, 1 worker, uvicorn, SQLite (CARDIA_DB outside repo). Host: 2 CPUs. first 200 CinC 2017 recordings (real), fs=300. 600 POST /recordings per level.

| Concurrency | Throughput (req/s) | Success | p50 ms | p95 ms | p99 ms | Status codes | Errors |
|---|---|---|---|---|---|---|---|
| 1 | 41.01 | 100.00% | 23.2 | 35.6 | 37.6 | {'201': 600} | - |
| 4 | 48.68 | 100.00% | 53.1 | 224.5 | 410.1 | {'201': 600} | - |
| 8 | 47.32 | 100.00% | 60.6 | 791.5 | 1581.7 | {'201': 600} | - |
| 16 | 45.29 | 100.00% | 104.9 | 1487.2 | 3275.0 | {'201': 600} | - |

Rate-limit check: one key, 260 sequential requests, status codes {'201': 240, '429': 20} (limit 240/min per key).

Each concurrency level spreads its requests over at least four ingest keys (the API limits each key to 240 requests per minute), so the per-key limit does not cap the measurement.

Single-process server on a 2-CPU host. Client and server share the host, so client overhead is included.
