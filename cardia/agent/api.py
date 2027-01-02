"""Cardia agent REST API v2.2.
Auth: CARDIA_API_KEYS="key:role:actor,key2:role:actor" roles:
  ingest (patients+recordings), clinician (queue, waveform, decision, tasks),
  readonly (queue, stats), admin (all + sweep). Legacy CARDIA_API_KEY = admin.
Production fails closed without keys (each >=32 chars). Rate limit
240 req/min/key, failed-auth throttle 30/min/source, body cap 20MB.
Errors: 401 auth, 403 role, 404 unknown, 413 too large, 422 invalid, 429 rate."""
import hmac, os, time
from collections import defaultdict, deque
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field, StrictInt, BeforeValidator
from typing import Annotated
from typing import Optional
from . import core, clinical, human_response, integrity, jobs, notify
from . import tracing, guardrails, plans, coverage
from starlette.responses import Response

_docs = os.environ.get("CARDIA_ENABLE_DOCS") == "1"
app = FastAPI(title="Cardia autonomous screening agent", version="2.2.0",
              docs_url="/docs" if _docs else None,
              redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)

@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    # Default 422 echoes the submitted input (PHI samples, names),
    # ctx and docs url back to the caller. Strip to loc/msg/type.
    errors = [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""),
               "type": e.get("type", "")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})

_ROLES = {"ingest", "clinician", "readonly", "admin"}

def _keys():
    # Malformed key config must fail loudly at startup, never silently:
    # a typo'd role/tenant/actor previously vanished (user locked out
    # with no signal) or surfaced later as 422/500s, and a duplicate
    # key silently overwrote the earlier role/tenant binding - the
    # same credential quietly becoming a different clinic's admin.
    out = {}
    for part in os.environ.get("CARDIA_API_KEYS", "").split(","):
        if not part.strip():
            continue
        bits = [b.strip() for b in part.strip().split(":")]
        if len(bits) not in (3, 4) or not bits[0]:
            raise RuntimeError(
                "CARDIA_API_KEYS entry must be key:role:actor[:tenant]")
        key, role, actor = bits[0], bits[1], bits[2]
        tenant = bits[3] if len(bits) == 4 else "default"
        if role not in _ROLES:
            raise RuntimeError(f"CARDIA_API_KEYS role must be one of {sorted(_ROLES)}")
        try:
            actor = core.require_actor(actor)
            tenant = core.validate_tenant_id(tenant)
        except core.InputError as e:
            raise RuntimeError(f"CARDIA_API_KEYS entry invalid: {e}")
        if key in out:
            raise RuntimeError("CARDIA_API_KEYS contains a duplicate key")
        out[key] = (role, actor, tenant)
    legacy = os.environ.get("CARDIA_API_KEY")
    if legacy:
        if legacy in out:
            raise RuntimeError(
                "CARDIA_API_KEY duplicates a CARDIA_API_KEYS entry; "
                "refusing to silently rebind it to admin/default")
        out[legacy] = ("admin", "admin", "default")
    return out

KEYS = _keys()

def _check_startup_config(keys=None):
    # Fail closed on environment config: previously only the exact
    # string "production" required API keys, so CARDIA_ENV=Production
    # (or prod, or with stray whitespace) silently served an
    # unauthenticated API, and production without CARDIA_PHI_KEY
    # silently stored PHI plaintext (core._enc no-key fallback).
    # Unknown environment names are a config typo, never a licence
    # to fall back to open development mode.
    env = (os.environ.get("CARDIA_ENV") or "").strip().lower()
    if env in ("", "development", "dev", "test", "testing", "local"):
        # Round-4 chained probe: CARDIA_PILOT_MODE=1 with a
        # development environment passed the pilot gate check yet
        # served the clinical API with NO api keys and plaintext
        # PHI fallback -- gate GO chained to open auth. Pilot
        # activation is production serving: it requires the
        # production config (keys + PHI key) below, fail closed.
        from . import pilot_gate
        if pilot_gate.pilot_requested():
            raise RuntimeError(
                "pilot mode requires CARDIA_ENV=production "
                "(api keys + PHI key); refusing to serve clinical "
                "pilot traffic under development config")
        return env or "development"
    if env not in ("production", "prod"):
        raise RuntimeError(
            f"unknown CARDIA_ENV {env!r}; refusing to guess "
            "(use production or development)")
    effective = KEYS if keys is None else keys
    if not effective:
        raise RuntimeError("API keys required in production (fail closed)")
    if any(len(k) < 32 for k in effective):
        # A short human-chosen key is guessable no matter how the
        # throttle is tuned; production keys must be long random
        # secrets (length is a floor, not proof of entropy).
        raise RuntimeError(
            "production API keys must be at least 32 characters "
            "(use long random secrets, not human-chosen words)")
    # CARDIA_PHI_KEYS="new,old" during rotation; CARDIA_PHI_KEY single.
    phi = os.environ.get("CARDIA_PHI_KEYS") or os.environ.get("CARDIA_PHI_KEY") or ""
    keys = [k.strip() for k in phi.split(",") if k.strip()]
    if not keys or phi != phi.strip():
        raise RuntimeError(
            "CARDIA_PHI_KEY(S) required in production (fail closed; "
            "PHI must not fall back to plaintext)")
    try:
        from cryptography.fernet import Fernet
        for k in keys: Fernet(k.encode())
    except Exception:
        raise RuntimeError("CARDIA_PHI_KEY(S) is not a valid Fernet key list")
    return "production"

ENVIRONMENT = _check_startup_config()

def _check_pilot_gate_startup():
    # Pilot/production activation refuses to start on NO-GO: signed
    # evidence for all 7 readiness areas, pinned approvers, current
    # software/model/protocol versions, unexpired, no open
    # conditions. No env/config flag grants GO (agent/pilot_gate.py).
    from . import pilot_gate
    if pilot_gate.pilot_requested():
        pilot_gate.require_go(core.MODEL_VERSION, core.PROTOCOL_VERSION)
    return pilot_gate.pilot_requested()

PILOT_REQUESTED = _check_pilot_gate_startup()

ROUTE_ROLES = [  # specific suffixes first: generic prefixes must not shadow them
    ("POST", "/release-hold", {"clinician", "admin"}),
    ("POST", "/reopen", {"clinician", "admin"}),
    ("POST", "/consent", {"ingest", "clinician", "admin"}),
    ("POST", "/patients", {"ingest", "admin"}),
    ("POST", "/recordings", {"ingest", "admin"}),
    ("GET", "/recordings/", {"clinician", "admin"}),
    ("GET", "/clinician", {"clinician", "admin"}),
    ("GET", "/queue", {"clinician", "readonly", "admin"}),
    ("POST", "/decision", {"clinician", "admin"}),
    ("POST", "/tasks/", {"clinician", "admin"}),
    ("POST", "/sweep", {"admin"}),
    ("POST", "/plans", {"admin"}),  # propose + approve (two-person rule)
    ("GET", "/stats", {"clinician", "readonly", "admin"}),
    ("GET", "/patients/", {"clinician", "admin"}),
    ("GET", "/audit-export", {"admin"}),
    # patient-level programme views: minimum necessary, not readonly
    ("GET", "/programme/unresolved", {"clinician", "admin"}),
    ("GET", "/programme/duplicates", {"clinician", "admin"}),
    ("GET", "/programme/referrals-overdue", {"clinician", "admin"}),
    ("GET", "/programme/alert-aggregation", {"clinician", "admin"}),
    ("GET", "/programme/integrity", {"clinician", "admin"}),
    ("POST", "/notifications/dispatch", {"admin"}),
    ("POST", "/receipt", {"admin"}),
    ("POST", "/human-response/monitor", {"admin"}),
    ("POST", "/roster", {"admin"}),
    ("GET", "/roster", {"clinician", "admin"}),
    ("GET", "/sequence", {"clinician", "admin"}),
    ("GET", "/programme/coverage", {"clinician", "admin"}),
    ("GET", "/programme/", {"clinician", "readonly", "admin"}),
    ("POST", "/referrals", {"clinician", "admin"}),
]
_hits = defaultdict(deque)
# Failed-auth throttle: the per-key rate limit only ever counted
# VALID keys, so key guessing was unlimited (300 wrong keys -> 300
# 401s, no slowdown; CWE-307 / OWASP API2). Count failures per
# source address; past the limit every attempt from that source -
# valid key included, or guessing simply continues past the 429s -
# is refused until the window slides. Tradeoff stated honestly:
# behind a shared proxy/NAT the source is the proxy, so deployment
# needs the edge/trusted-forwarded handling to key this per client.
_auth_failures = defaultdict(deque)
AUTH_FAIL_LIMIT = 30
AUTH_FAIL_WINDOW = 60
# /ready is unauthenticated and does DB + pilot-gate file work per
# hit: throttle per source so it cannot be used as a free
# DB/filesystem hammer. Generous vs any real health-checker.
_ready_hits = defaultdict(deque)
READY_LIMIT = 60
READY_WINDOW = 60

def _failure_bucket(source, now):
    if source not in _auth_failures and len(_auth_failures) >= 10000:
        # Rotating source addresses must not grow this dict without
        # bound (memory DoS via the anti-brute-force control itself).
        for src in [s for s, dq in _auth_failures.items()
                    if not dq or dq[-1] < now - AUTH_FAIL_WINDOW]:
            del _auth_failures[src]
        if len(_auth_failures) >= 10000:
            source = "overflow"
    dq = _auth_failures[source]
    while dq and dq[0] < now - AUTH_FAIL_WINDOW:
        dq.popleft()
    return dq

def _lookup_key(presented):
    # Constant-time compare against each configured key; dict
    # membership timing is not the main risk, but this is free.
    found = None
    for key, binding in KEYS.items():
        if hmac.compare_digest(presented.encode("utf-8", "surrogatepass"),
                               key.encode("utf-8", "surrogatepass")):
            found = binding
    return found

@app.middleware("http")
async def guard(request: Request, call_next):
    # One trace ID per request (agentic gap 1): accepted from a valid
    # X-Request-ID or generated. Set before call_next so the handler and
    # any worker it starts inherit it.
    trace = tracing.set_trace(request.headers.get("x-request-id", ""))
    request.state.trace = trace
    # Input guardrail (gap 2): writes must be JSON.
    refusal = guardrails.check_request(request.method,
                                       request.headers.get("content-type"),
                                       request.headers.get("content-length"))
    if refusal is not None:
        response = JSONResponse(status_code=refusal[0], content={"detail": refusal[1]})
    else:
        response = await _guard(request, call_next)
        response = await _inspect_output(request, response)
    # PHI-bearing API: no caching, no sniffing, no framing.
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Request-ID"] = trace
    return response

async def _inspect_output(request: Request, response):
    """Output guardrail (gap 2): withhold, never edit, a JSON response that
    asserts an automated diagnosis or treatment, or that waives the
    clinician decision. The violation is audited under the trace ID."""
    ct = response.headers.get("content-type", "")
    if not ct.startswith("application/json"):
        return response
    if hasattr(response, "body_iterator"):
        body = b""
        async for chunk in response.body_iterator:
            body += chunk
    else:  # responses built directly (e.g. JSONResponse) carry their body
        body = response.body
    obj, reason = guardrails.inspect_body(ct, body)
    violations = guardrails.check_output(obj) if obj is not None else []
    if reason or violations:
        label = reason or ",".join(violations)
        c = core.db()
        core.audit(c, getattr(request.state, "actor", None) or "system",
                   "guardrail.output_withheld", request.url.path[:100],
                   label[:150], tenant_id=getattr(request.state, "tenant", None))
        c.commit()
        return JSONResponse(status_code=500,
                            content={"detail": "response withheld by output guardrail"})
    return Response(content=body, status_code=response.status_code,
                    headers={k: v for k, v in response.headers.items()
                             if k.lower() != "content-length"},
                    media_type=response.media_type)

async def _guard(request: Request, call_next):
    if request.url.path == "/ready":
        source = request.client.host if request.client else "unknown"
        now = time.time()
        if source not in _ready_hits and len(_ready_hits) >= 10000:
            for src in [x for x, dq in _ready_hits.items()
                        if not dq or dq[-1] < now - READY_WINDOW]:
                del _ready_hits[src]
            if len(_ready_hits) >= 10000:
                source = "overflow"
        dq = _ready_hits[source]
        while dq and dq[0] < now - READY_WINDOW:
            dq.popleft()
        if len(dq) >= READY_LIMIT:
            return JSONResponse(status_code=429,
                                content={"detail": "ready check rate limit"},
                                headers={"Retry-After": str(READY_WINDOW)})
        dq.append(now)
        return await call_next(request)
    if request.url.path == "/health":
        return await call_next(request)
    cl = request.headers.get("content-length")
    if cl:
        try:
            cl_int = int(cl)
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "invalid content-length"})
        if cl_int < 0 or cl_int > 20 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"detail": "body over 20MB cap"})
    if KEYS:
        key = request.headers.get("x-api-key", "")
        source = request.client.host if request.client else "unknown"
        failures = _failure_bucket(source, time.time())
        if len(failures) >= AUTH_FAIL_LIMIT:
            return JSONResponse(
                status_code=429,
                content={"detail": "too many failed authentication attempts"},
                headers={"Retry-After": str(AUTH_FAIL_WINDOW)})
        binding = _lookup_key(key)
        if binding is None:
            failures.append(time.time())
            return JSONResponse(status_code=401, content={"detail": "missing or invalid X-API-Key"})
        role, actor, tenant = binding
        request.state.role, request.state.actor, request.state.tenant = role, actor, tenant
        now = time.time(); dq = _hits[key]
        while dq and dq[0] < now - 60:
            dq.popleft()
        if len(dq) >= 240:
            return JSONResponse(status_code=429, content={"detail": "rate limit 240/min"})
        dq.append(now)
        matched = False
        for method, prefix, roles in ROUTE_ROLES:
            match = (request.url.path.endswith("/decision") if prefix == "/decision"
                     else prefix in request.url.path and not request.url.path.endswith("/decision"))
            if request.method == method and match:
                matched = True
                if role not in roles:
                    return JSONResponse(status_code=403,
                        content={"detail": f"role {role} cannot {method} {request.url.path}"})
                break
        if not matched:
            # fail closed: a route with no declared roles is not open
            # to every authenticated key by default
            return JSONResponse(status_code=403,
                content={"detail": "route has no declared roles"})
    if request.method in ("POST", "PUT", "PATCH"):
        # Auth/role/rate already passed above.
        # Cap actual bytes AS THEY ARRIVE, whatever content-length
        # claims: reading the whole body first and checking after
        # (previous code) lets a chunked sender grow memory without
        # bound before the 413 ever fires (CWE-400/770). Abort as
        # soon as the cap is crossed; buffer only within-cap bodies
        # and replay them to the handler via the body cache.
        chunks, total = [], 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > 20 * 1024 * 1024:
                return JSONResponse(status_code=413,
                                    content={"detail": "body over 20MB cap"})
            chunks.append(chunk)
        request._body = b"".join(chunks)
    return await call_next(request)

class Patient(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=1, max_length=200)
    age: Optional[StrictInt] = Field(default=None, ge=0, le=130)
    sex: Optional[str] = Field(default=None, max_length=20)
    phone: Optional[str] = Field(default=None, max_length=32)
    risk: Optional[dict] = None
    consent_status: str = Field(default="unknown", max_length=20)
    consent_version: Optional[str] = Field(default=None, max_length=64)
    known_afib: Optional[bool] = None
    pacemaker: Optional[bool] = None

def _numeric_samples(v):
    # Pydantic would coerce True->1.0 and "1.0"->1.0 before core's
    # bool check ever sees them; reject non-numeric JSON types here.
    if isinstance(v, list) and any(isinstance(x, (bool, str)) for x in v):
        raise ValueError("samples must be JSON numbers, not bool/string")
    return v

class Recording(BaseModel):
    model_config = {"extra": "forbid"}
    patient_id: str = Field(max_length=64)
    samples: Annotated[list[float], BeforeValidator(_numeric_samples)] = Field(max_length=300000)  # 10 min at 500 Hz cap
    fs: StrictInt = Field(default=300, ge=1, le=10000)
    source: str = Field(default="upload", max_length=64)
    idempotency_key: Optional[str] = Field(default=None, max_length=64)
    symptoms: Optional[dict] = None
    device: Optional[str] = Field(default=None, max_length=128)
    site: Optional[str] = Field(default=None, max_length=128)
    worker: Optional[str] = Field(default=None, max_length=128)
    environment: str = Field(default="clinical", max_length=32)
    lead_config: Optional[str] = Field(default=None, max_length=32)

class Decision(BaseModel):
    model_config = {"extra": "forbid"}
    label: str = Field(max_length=32)
    note: str = Field(default="", max_length=2000)

@app.post("/patients", status_code=201)
def create_patient(p: Patient, request: Request):
    try:
        return {"patient_id": core.add_patient(p.name, p.age, p.sex, p.phone, p.risk, tenant_id=getattr(request.state, "tenant", "default"), consent_status=p.consent_status, consent_version=p.consent_version, known_afib=p.known_afib, pacemaker=p.pacemaker)}
    except core.InputError as e:
        raise HTTPException(422, str(e))

@app.post("/recordings", status_code=201)
def ingest(r: Recording, request: Request):
    try:
        return clinical.ingest_with_safety(
            r.patient_id, r.samples, r.fs, r.source, r.idempotency_key,
            symptoms=r.symptoms, tenant_id=getattr(request.state, "tenant", "default"),
            device=r.device, site=r.site, worker=r.worker, environment=r.environment,
            lead_config=r.lead_config)
    except core.InputError as e:
        raise HTTPException(422, str(e))

@app.get("/recordings/{rid}/waveform")
def waveform(rid: str, request: Request):
    try:
        return clinical.waveform_access(
            rid, getattr(request.state, "actor", "clinician"), "api_review",
            tenant_id=getattr(request.state, "tenant", "default"))
    except ValueError as e:
        raise HTTPException(404, str(e))

@app.get("/queue")
def get_queue(request: Request, limit: int = 100, offset: int = 0):
    tenant = getattr(request.state, "tenant", "default")
    rows = core.queue(limit=min(max(limit,1), 500), offset=min(max(offset,0), 10**12), tenant_id=tenant)
    if getattr(request.state, "role", None) == "readonly":
        for r in rows:  # minimum necessary: no direct identifiers,
            # no patient/recording IDs to probe other endpoints with,
            # no free-text detail, no staff names/IDs
            for _k in ("patient_name", "patient_id", "recording_id",
                       "detail", "acknowledged_by", "assigned_name",
                       "assigned_clinician_id"):
                r.pop(_k, None)
    return {"queue": rows}

@app.post("/recordings/{rid}/decision")
def decide(rid: str, d: Decision, request: Request):
    actor = getattr(request.state, "actor", "clinician")
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    rec = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (rid,)).fetchone()
    if rec and (rec["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown recording")
    try:
        return core.clinician_decision(rid, d.label, d.note, actor=actor)
    except AssertionError:
        raise HTTPException(422, "label must be afib_confirmed, not_afib or inconclusive")
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

class TaskComplete(BaseModel):
    model_config = {"extra": "forbid"}
    note: str = Field(default="", max_length=2000)

@app.post("/tasks/{tid}/complete")
def complete(tid: str, request: Request, body: Optional[TaskComplete] = None):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    t = c.execute("SELECT tenant_id FROM tasks WHERE id=?", (tid,)).fetchone()
    if t and (t["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown task")
    try:
        return core.complete_task(tid, note=(body.note if body else ""),
                                  actor=getattr(request.state, "actor", "clinician"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

def _plan_gate(request: Request, kind: str):
    """Plan review (gap 3). Production: patient-facing dispatch needs an
    approved, unexpired, unconsumed plan of the same kind and tenant
    (X-Plan-Id). Development and test are unchanged. Returns the snapshotted
    notification IDs the run is bound to, or None when the gate is inactive."""
    if ENVIRONMENT != "production":
        return None
    pid = request.headers.get("x-plan-id", "")[:64]
    if not pid:
        raise HTTPException(409, "dispatch needs an approved plan (X-Plan-Id)")
    tenant = getattr(request.state, "tenant", "default")
    actor = getattr(request.state, "actor", "admin")
    try:
        return plans.consume(pid, kind, tenant, actor)
    except core.InputError as e:
        raise HTTPException(409, str(e))
    except ValueError:
        raise HTTPException(404, "plan not found")

@app.post("/sweep")
def sweep(request: Request):
    # Not plan-gated: the runbook runs this unattended on a cron schedule.
    # It only escalates and audits; it changes no band, result or message.
    return core.sweep(tenant_id=getattr(request.state, "tenant", "default"))

class PlanBody(BaseModel):
    model_config = {"extra": "forbid"}
    kind: str = Field(max_length=16)

@app.post("/plans", status_code=201)
def create_plan(body: PlanBody, request: Request):
    try:
        return plans.propose(body.kind, getattr(request.state, "tenant", "default"),
                             getattr(request.state, "actor", "admin"))
    except core.InputError as e:
        raise HTTPException(422, str(e))

@app.post("/plans/{pid}/approve")
def approve_plan(pid: str, request: Request):
    try:
        return plans.approve(pid, getattr(request.state, "tenant", "default"),
                             getattr(request.state, "actor", "admin"))
    except core.InputError as e:
        raise HTTPException(409, str(e))
    except ValueError:
        raise HTTPException(404, "plan not found")

@app.get("/stats")
def stats(request: Request):
    tenant = getattr(request.state, "tenant", "default")
    out = core.stats(tenant_id=tenant)
    c = core.db()
    out["tenant_recordings"] = c.execute(
        "SELECT COUNT(*) n FROM recordings WHERE tenant_id=? AND COALESCE(environment,'clinical')='clinical'", (tenant,)).fetchone()["n"]
    out["tenant"] = tenant
    return out

@app.get("/health")
def health():
    return {"status": "ok", "version": "2.2.0", "model_version": core.MODEL_VERSION,
            "model_cv": {k: core.META[k] for k in ("quality_auc_cv", "afib_auc_cv")}}

@app.get("/ready")
def ready():
    checks = {}
    try:
        c = core.db()
        c.execute("SELECT 1 FROM recordings LIMIT 1")
        c.execute("CREATE TEMP TABLE IF NOT EXISTS _ready(x)")
        checks["db"] = "ok"
    except Exception as e:
        checks["db"] = f"error: {type(e).__name__}"
    checks["model"] = core.MODEL_VERSION
    from . import pilot_gate
    gate = pilot_gate.evaluate(core.MODEL_VERSION,
                               core.PROTOCOL_VERSION)
    checks["pilot_gate"] = gate["verdict"]
    checks["pilot_requested"] = pilot_gate.pilot_requested()
    ok = checks["db"] == "ok" and (
        gate["verdict"] == "GO" or not checks["pilot_requested"])
    return JSONResponse(status_code=200 if ok else 503,
                        content={"ready": ok, "checks": checks})

@app.get("/clinician")
def clinician_workspace():
    import os as _os
    return FileResponse(_os.path.join(_os.path.dirname(__file__), "..", "static", "clinician.html"))


@app.get("/patients/{pid}/timeline")
def timeline(pid: str, request: Request, limit: int = 1000):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    p = c.execute("SELECT tenant_id FROM patients WHERE id=?", (pid,)).fetchone()
    if not p or (p["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown patient")
    return clinical.patient_timeline(pid, limit=limit)

@app.get("/recordings/{rid}/case")
def case_view_endpoint(rid: str, request: Request):
    """Read-only clinician case view. Off unless CARDIA_CASE_VIEW=1."""
    from . import case_view
    if not case_view.enabled():
        raise HTTPException(404, "not found")
    try:
        return case_view.build_case(rid, getattr(request.state, "tenant", "default"))
    except ValueError as e:
        raise HTTPException(404, str(e))
    except core.InputError as e:
        raise HTTPException(422, str(e))

@app.get("/recordings/{rid}/provenance")
def provenance(rid: str, request: Request):
    try:
        return clinical.provenance(rid, getattr(request.state, "tenant", "default"))
    except ValueError as e:
        raise HTTPException(404, str(e))

@app.get("/programme/unresolved")
def unresolved(request: Request, limit: int = 500):
    return clinical.unresolved_findings(getattr(request.state, "tenant", "default"), limit=limit)

@app.get("/programme/disagreement")
def disagreement(request: Request):
    return clinical.disagreement_report(getattr(request.state, "tenant", "default"))

@app.get("/patients/{pid}/alert-summary")
def alert_summary(pid: str, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    p = c.execute("SELECT tenant_id FROM patients WHERE id=?", (pid,)).fetchone()
    if not p or (p["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown patient")
    return core.patient_alert_summary(pid, tenant_id=tenant)

@app.get("/programme/alert-aggregation")
def alert_aggregation(request: Request):
    return core.alert_aggregation(getattr(request.state, "tenant", "default"))

@app.get("/programme/facility")
def facility(request: Request):
    return clinical.facility_metrics(getattr(request.state, "tenant", "default"))

class Referral(BaseModel):
    model_config = {"extra": "forbid"}
    recording_id: str = Field(max_length=64)
    destination: str = Field(min_length=1, max_length=200)
    due_days: StrictInt = Field(default=7, ge=1, le=90)

@app.post("/referrals", status_code=201)
def create_referral(r: Referral, request: Request):
    try:
        return clinical.create_referral(r.recording_id, r.destination, r.due_days,
                                        getattr(request.state, "tenant", "default"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/recordings/{rid}/release-hold")
def release_hold(rid: str, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    rec = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (rid,)).fetchone()
    if not rec or (rec["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown recording")
    try:
        return core.release_governance_hold(rid, actor=getattr(request.state, "actor", "clinician"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


class Reopen(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str = Field(min_length=1, max_length=2000)

@app.post("/recordings/{rid}/reopen")
def reopen(rid: str, r: Reopen, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    rec = c.execute("SELECT tenant_id FROM recordings WHERE id=?", (rid,)).fetchone()
    if not rec or (rec["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown recording")
    try:
        return core.reopen_decision(rid, r.reason,
                                    actor=getattr(request.state, "actor", "clinician"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))


class Consent(BaseModel):
    model_config = {"extra": "forbid"}
    status: str = Field(max_length=20)
    version: Optional[str] = Field(default=None, max_length=64)

@app.post("/patients/{pid}/consent")
def set_consent(pid: str, cbody: Consent, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    p = c.execute("SELECT tenant_id FROM patients WHERE id=?", (pid,)).fetchone()
    if not p or (p["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown patient")
    if cbody.status not in ("granted", "declined", "withdrawn", "unknown"):
        raise HTTPException(422, "status must be granted/declined/withdrawn/unknown")
    try:
        return clinical.set_consent(pid, cbody.status, cbody.version,
                                    getattr(request.state, "actor", "clinician"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

@app.get("/programme/coverage")
def programme_coverage(request: Request):
    """Screening coverage: readable share, patients never successfully
    screened, open re-record tasks. Read-only; unreadable is not a screening."""
    return coverage.coverage(getattr(request.state, "tenant", "default"))

@app.get("/programme/integrity")
def programme_integrity(request: Request):
    return integrity.verify(getattr(request.state, "tenant", "default"))


@app.post("/tasks/{tid}/acknowledge")
def acknowledge(tid: str, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    t = c.execute("SELECT t.*, p.tenant_id AS pt FROM tasks t "
                  "LEFT JOIN patients p ON p.id=t.patient_id WHERE t.id=?", (tid,)).fetchone()
    # Task tenant is authoritative (same as complete); patient tenant
    # only as legacy fallback when the task row is unstamped.
    if not t or (t["tenant_id"] or t["pt"] or "default") != tenant:
        raise HTTPException(404, "unknown task")
    try:
        return clinical.acknowledge_task(tid, getattr(request.state, "actor", "clinician"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

class ReferralTransition(BaseModel):
    model_config = {"extra": "forbid"}
    state: str = Field(max_length=32)

@app.post("/referrals/{ref_id}/transition")
def referral_transition(ref_id: str, body: ReferralTransition, request: Request):
    try:
        return clinical.referral_transition(
            ref_id, body.state, getattr(request.state, "actor", "clinician"),
            getattr(request.state, "tenant", "default"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

@app.get("/programme/audit-export")
def audit_export(request: Request, limit: int = 1000):
    limit = max(1, min(limit, 5000))
    return {"rows": clinical.audit_export(getattr(request.state, "tenant", "default"), limit)}


@app.get("/programme/referrals-overdue")
def referrals_overdue(request: Request):
    return {"overdue": clinical.referral_overdue(getattr(request.state, "tenant", "default"))}

@app.get("/programme/duplicates")
def duplicates(request: Request):
    return {"candidates": clinical.duplicate_candidates(getattr(request.state, "tenant", "default"))}

@app.get("/programme/sync-status")
def sync_status(request: Request):
    return jobs.sync_status(getattr(request.state, "tenant", "default"))

@app.post("/programme/notifications/dispatch")
def dispatch_notifications(request: Request):
    ids = _plan_gate(request, "dispatch")
    tenant = getattr(request.state, "tenant", "default")
    actor = getattr(request.state, "actor", "admin")
    if ids is None:
        return notify.dispatch_outbox(tenant, actor=actor)
    if not ids:
        # The reviewed scope was empty: send nothing. (dispatch_outbox
        # requires a non-empty id list, so it is not called here.)
        return {"sent": 0, "scope": 0, "reason": "approved scope was empty"}
    return notify.dispatch_outbox(tenant, limit=len(ids), actor=actor, only_ids=ids)


class RosterClinician(BaseModel):
    model_config = {"extra": "forbid"}
    name: str = Field(max_length=100)
    phone: str = Field(max_length=32)
    channel: str = Field(default="sms", max_length=16)
    escalation_order: StrictInt = 1
    role: str = Field(default="clinician", max_length=64)

@app.post("/programme/roster")
def roster_add(body: RosterClinician, request: Request):
    try:
        return human_response.add_clinician(
            body.name, body.phone, body.channel, body.escalation_order,
            body.role, getattr(request.state, "tenant", "default"),
            getattr(request.state, "actor", "admin"))
    except core.InputError as e:
        raise HTTPException(422, str(e))

@app.get("/programme/roster")
def roster_list(request: Request):
    # Names/order only: contact phones never leave via the API.
    return {"roster": human_response.roster(
        getattr(request.state, "tenant", "default")),
        "ack_sla": human_response.ack_sla_config()}

@app.post("/tasks/{tid}/alert")
def task_alert(tid: str, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    t = c.execute("SELECT tenant_id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not t or (t["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown task")
    try:
        return human_response.start_alert(
            tid, getattr(request.state, "actor", "agent"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

class DeliveryReceipt(BaseModel):
    model_config = {"extra": "forbid"}
    receipt_id: str = Field(max_length=128)
    status: str = Field(max_length=16)

@app.post("/notifications/{nid}/receipt")
def notification_receipt(nid: str, body: DeliveryReceipt, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    from . import notify as _n
    c = core.db(); _n._ensure(c)
    n = c.execute("SELECT tenant_id FROM notifications WHERE id=?",
                  (nid,)).fetchone()
    if not n or (n["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown notification")
    try:
        return human_response.record_delivery_receipt(
            nid, body.receipt_id, body.status,
            actor=getattr(request.state, "actor", "provider-webhook"))
    except core.InputError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(404, str(e))

@app.post("/programme/human-response/monitor")
def human_response_monitor(request: Request):
    return human_response.monitor_ack_deadlines(
        tenant_id=getattr(request.state, "tenant", "default"),
        actor=getattr(request.state, "actor", "agent"))

@app.get("/tasks/{tid}/sequence")
def task_sequence(tid: str, request: Request):
    tenant = getattr(request.state, "tenant", "default")
    c = core.db()
    t = c.execute("SELECT tenant_id FROM tasks WHERE id=?", (tid,)).fetchone()
    if not t or (t["tenant_id"] or "default") != tenant:
        raise HTTPException(404, "unknown task")
    return human_response.sequence_status(tid)
