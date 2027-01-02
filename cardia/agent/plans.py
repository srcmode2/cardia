"""Plan review for patient-facing dispatch (agentic gap 3, corrected).

Scope is deliberately narrow: only notification DISPATCH is gated. Dispatch
sends messages to patients and clinicians, so a human reviews it first.
The overdue sweep is NOT gated: the runbook runs it unattended on a cron
schedule, it only escalates and audits, and it changes no band or result.

Flow for dispatch, in production:
  1. propose  - an admin asks for a plan. The system snapshots the exact
                notification IDs that are pending for the tenant (up to 500,
                oldest first) and the total pending count.
  2. approve  - a DIFFERENT admin approves within one hour.
  3. execute  - POST dispatch with X-Plan-Id. The plan is consumed once
                (approved -> executed) and ONLY the snapshotted IDs are eligible.
                Anything that arrived after the snapshot waits for the next plan.

Limits stated plainly:
- If more than 500 are pending, one plan covers the first 500; the rest need
  another plan. The response reports both numbers.
- If a plan-bound run fails after consumption, the plan stays consumed.
"""
import json, time, uuid
from . import core, notify

PLAN_WINDOW_S = 3600
MAX_SCOPE = 500
KINDS = ("dispatch",)


def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS plans(
        id TEXT PRIMARY KEY, tenant_id TEXT, kind TEXT, scope_count INT,
        pending_total INT, scope_ids TEXT, status TEXT, proposed_by TEXT,
        proposed_at REAL, approved_by TEXT, approved_at REAL, expires_at REAL,
        executed_by TEXT, executed_at REAL)""")


def propose(kind, tenant_id, actor, now=None):
    if kind not in KINDS:
        raise core.InputError(f"plan kind must be one of {KINDS}")
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c); notify._ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        ph = ",".join("?" * len(notify.PENDING_STATES))
        total = c.execute(f"SELECT COUNT(*) n FROM notifications WHERE tenant_id=? "
                          f"AND state IN ({ph})",
                          (tenant_id, *notify.PENDING_STATES)).fetchone()["n"]
        ids = [r["id"] for r in c.execute(
            f"SELECT id FROM notifications WHERE tenant_id=? AND state IN ({ph}) "
            f"ORDER BY created LIMIT ?",
            (tenant_id, *notify.PENDING_STATES, MAX_SCOPE)).fetchall()]
        pid = uuid.uuid4().hex[:12]
        c.execute("INSERT INTO plans(id,tenant_id,kind,scope_count,pending_total,scope_ids,"
                  "status,proposed_by,proposed_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (pid, tenant_id, kind, len(ids), total, json.dumps(ids),
                   "proposed", actor, now, now + PLAN_WINDOW_S))
        core.audit(c, actor, "plan.proposed", pid,
                   f"kind={kind} scope={len(ids)} pending={total}", tenant_id=tenant_id)
        c.commit()
    except Exception:
        c.rollback(); raise
    return {"plan_id": pid, "kind": kind, "scope_count": len(ids),
            "pending_total": total, "status": "proposed",
            "expires_at": now + PLAN_WINDOW_S}


def _load(c, pid, tenant_id):
    row = c.execute("SELECT * FROM plans WHERE id=? AND tenant_id=?",
                    (pid, tenant_id)).fetchone()
    if not row:
        raise ValueError("plan not found")  # same answer for cross-tenant ids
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
    """Consume an approved plan for one run. Returns the snapshotted IDs."""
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
        ids = json.loads(row["scope_ids"] or "[]")
        core.audit(c, actor, "plan.executed", pid,
                   f"kind={kind} bound={len(ids)}", tenant_id=tenant_id)
        c.commit()
    except Exception:
        c.rollback(); raise
    return ids
