# Platform + Resona lane (tasks 41–49) — 2026-12-31

Constraints honoured: `cardia/agent/core.py` and `api.py` not edited.
Docker not installed in this environment, so image build is PARTIAL
(files written + YAML validated, build unrun).

## 41 Docker Compose + Dockerfile — PARTIAL
- `cardia/Dockerfile`: python:3.12-slim, non-root uid 10001, only
  agent/ + engine2.py + ecg.py + ONNX models/meta copied, HEALTHCHECK
  /health, `CARDIA_ENV=production` (fails closed without keys), no secrets.
- `cardia/docker-compose.yml`: api service, env-injected
  `CARDIA_API_KEYS` (required, `${...:?}`) + optional `CARDIA_PHI_KEY`,
  named volume /data, read_only + tmpfs + no-new-privileges.
- `cardia/.dockerignore` excludes .venv, datasets, *.db, .env.
- Evidence: both YAML files parse (`YAML_OK`); secret scan clean.
  NOT evidence: `docker build`/`compose up` never ran (no docker binary).

## 42 CI workflow — PARTIAL
- `cardia/.github/workflows/ci.yml`: checkout, Python 3.12, pip cache,
  install requirements+pytest+httpx, import check (ONNX hash verify),
  docker build. Test step fails loudly if PhysioNet records absent
  (licence-restricted, not in git) instead of silently skipping.
- Evidence: YAML parses. Not run on GitHub (no push/auth in this lane).

## 43 Structured logging — PASS (module + smoke test; not wired into api.py)
- `cardia/agent/logging_setup.py`: JSON formatter, correlation-id
  ContextVar + Starlette middleware (honours/echoes X-Correlation-ID),
  redaction of sensitive keys (name/phone/email/api_key/token/password/
  secret/authorization), email/phone/long-digit/`key=value` patterns.
- Smoke evidence: `python -m agent.logging_setup` →
  `{"level":"INFO","msg":"patient Jane Doe phone [REDACTED-PHONE] key=[REDACTED]","correlation_id":"smoke-123","patient_name":"[REDACTED]","band":"high","api_key":"[REDACTED]"}`
- Honest limit: free-text names are NOT redacted — never log patient names.
  Wiring snippet is in the module docstring for the api.py owner.

## 44 Readiness endpoint — PARTIAL (patch notes, per instruction)
- `cardia/docs/readiness-patch.md`: `/ready` snippet (DB select +
  temp-table writability probe + model version, 503 when not ready),
  warning that auth middleware must exempt `/ready`, metrics next step.
  Not applied to api.py, therefore not live-tested.

## 45 API docs — PASS
- `cardia/docs/api.md` written from actual routes in api.py: 9 routes
  (/health, POST /patients, POST /recordings, GET waveform, GET /queue,
  POST decision, POST task complete, POST /sweep, GET /stats), roles,
  error codes 401/403/404/413/422/429, idempotency + safety-gate notes.

## 46 Load test — PASS (small, local, synthetic traffic labelled)
- `cardia/tools/load_test.py`: TestClient, threaded, real PhysioNet
  A00001 payload; traffic pattern explicitly SYNTHETIC, not clinic data.
- Run 60 rounds × 4 endpoints, concurrency 6, wall 13.20s, 0 errors:
  health mean 163ms p95 385ms; queue mean 236ms p95 611ms;
  stats mean 199ms p95 404ms; ingest mean 621ms p95 996ms max 1071ms.
- Caveat: shared/throttled CPU + in-process TestClient; ingest includes
  feature extraction + ONNX. Directional only, not a capacity claim.

## 47 Resona ratio status threshold — PASS with trade-off
Changed `resona/features.py` + `resona/static/engine.js` (node --check OK):
status from ratio (distance/LOO-median): ≤1.3 consistent, ≤1.75 deviating,
>1.75 anomalous. Old rule: consistent iff distance ≤ LOO p95.
Retest `resona/retest_status.py`, real DCASE cached features, 120 normal +
120 anomaly, physics engine:
- baseline10: OLD normal-flagged 0.083 / anomaly-flagged 0.108 (balanced
  0.513) → NEW 0.133 / 0.317 (balanced 0.592)
- baseline40: OLD 0.067 / 0.300 (0.617) → NEW 0.225 / 0.433 (0.604)
  — honest: at 40 clips balanced accuracy slightly worse physics-only;
  fused physics+CLAP product verdict measured earlier: ratio>1.3 flags
  0.158/0.358 (baseline10) and 0.317/0.633 (baseline40) vs old p95
  0.083/0.117 and 0.133/0.392.
- Live case fixed: pump_00 baseline10 anomaly dist 1.473 ratio 1.47:
  OLD consistent_with_baseline → NEW deviating; normal ratio 0.68 stays
  consistent. Cost: more false "deviating" on normal clips.

## 48 Resona wrong-machine guard — PASS as warning, not proof
`wrong_machine_guard()` in features.py + engine.js: CLAP max-cosine to
baseline vs threshold = baseline self-similarity p10 − 0.05.
Measured baseline10, real DCASE+CLAP: wrong-machine normals caught
186/360 = 0.517; same-machine scans falsely flagged 30/240 = 0.125.
Physics distance alone does not separate (wrong-machine AUC 0.48–0.80
across machines; CLAP max-cosine 0.74–0.85), so without CLAP the guard
returns available=false with manual-confirmation note. Warning only.

## 49 Resona baseline quality score — PASS
`baseline_quality()` in features.py + engine.js, attached to scan result:
0–100 from clip count (40 max), LOO dispersion p95/median, outlier-clip
fraction (LOO ratio >2); grade good/fair/poor + actionable guidance.
Measured: pump_00 n=10 score 30 poor (dispersion 2.33) → n=40 score 81
good (1.82); fan_00 31 poor → 77 good; pump_02 13 poor (n=5) → 81 good
(n=40); fan_02 n=10 score 70 good (dispersion 1.28). Score is a
heuristic enrollment aid, not a validated performance predictor.

## Files
cardia: Dockerfile, docker-compose.yml, .dockerignore,
.github/workflows/ci.yml, agent/logging_setup.py, docs/api.md,
docs/readiness-patch.md, tools/load_test.py, reports/platform-resona-lane.md
resona: features.py, static/engine.js, retest_status.py
