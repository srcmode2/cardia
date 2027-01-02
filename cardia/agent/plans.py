"""Plan review for bulk operational runs (closes agentic gap 3).

A bulk run (a notification dispatch that messages patients, or a sweep that
escalates tasks) does not run straight away in production. Instead:

  1. propose  - an admin asks for a plan; the system counts what the run
                would touch and stores that count.
  2. approve  - a DIFFERENT admin approves the plan within its window.
  3. execute  - the gated endpoint accepts X-Plan-Id. The plan is consumed
                once (status approved -> executed) and the run is bounded to
                the approved count, so it cannot exceed what was reviewed.

Fail closed: in production the gated endpoints refuse to run without an
approved, unexpired, unconsumed plan of the same kind for the same tenant.
Development and test environments are unchanged, so tests can exercise the
endpoints directly. Every step is written to the audit trail with the
request's trace ID.

Limits stated plainly:
- A plan's count is a snapshot. The batch is bounded to it, but new items
  that arrive after approval wait for the next plan.
- Consumption happens before the run. If the run then fails, the plan stays
  consumed and a new plan is needed. Nothing is retried silently.
"""
import time, uuid
from . import core

KINDS = ("dispatch", "sweep")
PLAN_WINDOW_S = 3600  # approval and execution must happen within an hour
_PENDING_NOTIFICATION_STATE = "queued_no_provider"


def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS plans(
        id TEXT PRIMARY KEY, tenant_id TEXT, kind TEXT, scope_count INT,
        status TEXT, proposed_by TEXT, proposed_at REAL,
        approved_by TEXT, approved_at REAL, expires_at REAL,
        executed_by TEXT, executed_at REAL)""")


def _count(c, kind, tenant_id, now):
    if kind == "dispatch":
        from . import notify
        notify._ensure(c)  # the notifications table is created lazily
        row = c.execute("SELECT COUNT(*) n FROM notifications WHERE tenant_id=? AND state=?",
                        (tenant_id, _PENDING_NOTIFICATION_STATE)).fetchone()
    else:
        row = c.execute("SELECT COUNT(*) n FROM tasks WHERE COALESCE(tenant_id,'default')=? "
                        "AND state='open' AND CAST(due AS REAL) < ?",
                        (tenant_id, now)).fetchone()
    return int(row["n"])


def propose(kind, tenant_id, actor, now=None):
    if kind not in KINDS:
        raise core.InputError(f"plan kind must be one of {KINDS}")
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        n = _count(c, kind, tenant_id, now)
        pid = uuid.uuid4().hex[:12]
        c.execute("INSERT INTO plans(id,tenant_id,kind,scope_count,status,proposed_by,"
                  "proposed_at,expires_at) VALUES(?,?,?,?,?,?,?,?)",
                  (pid, tenant_id, kind, n, "proposed", actor, now, now + PLAN_WINDOW_S))
        core.audit(c, actor, "plan.proposed", pid,
                   f"kind={kind} scope={n}", tenant_id=tenant_id)
        c.commit()
    except Exception:
        c.rollback(); raise
    return {"plan_id": pid, "kind": kind, "scope_count": n,
            "status": "proposed", "expires_at": now + PLAN_WINDOW_S}


def _load(c, pid, tenant_id):
    row = c.execute("SELECT * FROM plans WHERE id=? AND tenant_id=?",
                    (pid, tenant_id)).fetchone()
    if not row:
        raise ValueError("plan not found")  # 404 at the API, no cross-tenant hint
    return row


def approve(pid, tenant_id, actor, now=None):
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        row = _load(c, pid, tenant_id)
        if row["status"] != "proposed":
            raise core.InputError(f"plan is {row['status']}, not proposed")
        if now > row["expires_at"]:
            raise core.InputError("plan expired; propose a new one")
        if actor == row["proposed_by"]:
            # Two-person rule: the proposer cannot approve their own run.
            raise core.InputError("approver must differ from proposer")
        c.execute("UPDATE plans SET status='approved', approved_by=?, approved_at=? "
                  "WHERE id=? AND status='proposed'", (actor, now, pid))
        core.audit(c, actor, "plan.approved", pid,
                   f"kind={row['kind']} scope={row['scope_count']}", tenant_id=tenant_id)
        c.commit()
    except Exception:
        c.rollback(); raise
    return {"plan_id": pid, "status": "approved", "scope_count": row["scope_count"]}


def consume(pid, kind, tenant_id, actor, now=None):
    """Consume an approved plan for one run. Returns the bounded scope count."""
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        row = _load(c, pid, tenant_id)
        if row["kind"] != kind:
            raise core.InputError(f"plan is for {row['kind']}, not {kind}")
        if row["status"] != "approved":
            raise core.InputError(f"plan is {row['status']}, not approved")
        if now > row["expires_at"]:
            raise core.InputError("plan expired; propose a new one")
        cur = c.execute("UPDATE plans SET status='executed', executed_by=?, executed_at=? "
                        "WHERE id=? AND status='approved'", (actor, now, pid))
        if cur.rowcount != 1:
            raise core.InputError("plan already executed")
        core.audit(c, actor, "plan.executed", pid,
                   f"kind={kind} bound={row['scope_count']}", tenant_id=tenant_id)
        c.commit()
    except Exception:
        c.rollback(); raise
    return int(row["scope_count"])
