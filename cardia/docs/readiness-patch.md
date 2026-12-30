# Task 44 — readiness endpoint patch notes (api.py NOT edited by this lane)

Current `/health` is liveness only: it answers even if the DB is unwritable.
Add readiness (DB reachable + writable + model loaded) alongside it.
Note: the auth middleware currently exempts only `/health`; exempt
`/ready` too or probes will 401 when keys are configured.

```python
# in agent/api.py, after health()
@app.get("/ready")
def ready():
    checks = {}
    try:
        c = core.db()
        c.execute("SELECT 1 FROM recordings LIMIT 1")
        c.execute("CREATE TEMP TABLE IF NOT EXISTS _ready(x)")  # writability probe
        checks["db"] = "ok"
    except Exception as e:
        checks["db"] = f"error: {type(e).__name__}"
    checks["model"] = core.MODEL_VERSION  # set only after ONNX hash verify at import
    ok = checks["db"] == "ok"
    return JSONResponse(status_code=200 if ok else 503,
                        content={"ready": ok, "checks": checks})
# and in guard(): if request.url.path in ("/health", "/ready"): pass through
```

Metrics (next step, not in snippet): expose `/metrics` (admin/readonly)
with open_tasks by kind, recordings by band, sweep overdue count from
`core.stats()` + queue query; or adopt prometheus-fastapi-instrumentator.
Do not expose patient-level data on either endpoint.
