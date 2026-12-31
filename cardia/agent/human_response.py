"""Human-response acceptance sequence (Layer 3 coordination).

Mandatory sequence for a high-priority case:
  case created -> notification dispatched -> provider delivery receipt
  recorded -> NAMED clinician acknowledges -> acknowledgement deadline
  monitored -> missed acknowledgement escalates to another NAMED
  person on the roster -> entire sequence retained in the audit trail.

Honesty rules, enforced in code:
- `sent` means the provider ACCEPTED the message. It is never
  reported as delivered. Only a recorded provider receipt
  (record_delivery_receipt) moves a notification to `delivered`.
- Production has NO provider and NO roster until a site configures
  them: alerts then sit in `queued_no_provider` / `no_roster`, visibly
  unproven. A task in a database is not proof a clinician was alerted.
- The acknowledgement SLA values are CANDIDATES from the draft
  protocol, UNAPPROVED pending a named clinical owner. They drive
  silent-mode measurement/escalation mechanics only; they are not
  operational clinical rules until signed (see
  docs/clinical-owner-approval-pack.md Rule 8).
- Test doubles may stand in for a provider in tests only, labelled
  test-only; nothing here fabricates a receipt.
"""
import time, uuid
from . import core
from .protocol import DEFAULT_PROTOCOL

HIGH_PRIORITY_KINDS = ("clinician_confirm", "urgent_symptom_review")
# Candidate receipt window: dispatched with no receipt after this is a
# broken sequence for integrity purposes. Engineering candidate, like
# the ack SLA itself UNAPPROVED pending the clinical owner.
RECEIPT_WINDOW_S = 15 * 60
# Provider clocks may skew slightly; a receipt timestamped well
# before dispatch or well in the future is not delivery evidence.
RECEIPT_CLOCK_SKEW_S = 300

def ack_sla_config():
    cfg = DEFAULT_PROTOCOL.get("ack_sla") or {}
    return {"status": cfg.get("status", "UNAPPROVED"),
            "approved_by": cfg.get("approved_by"),
            "candidate_minutes": dict(cfg.get("candidate_minutes") or {}),
            "silent_mode_evidence_days":
                cfg.get("silent_mode_evidence_days", 30),
            "operational": bool(cfg.get("approved_by"))}

def _sla_minutes(kind):
    cand = ack_sla_config()["candidate_minutes"]
    key = "urgent" if kind == "urgent_symptom_review" else "high"
    v = cand.get(key)
    return float(v) if type(v) in (int, float) and v > 0 else 240.0

def _ensure(c):
    from . import notify
    notify._ensure(c)
    c.execute("""CREATE TABLE IF NOT EXISTS clinician_roster(
        id TEXT PRIMARY KEY, tenant_id TEXT, name TEXT, role TEXT,
        channel TEXT, phone TEXT, escalation_order INT,
        active INT DEFAULT 1, created REAL, created_by TEXT)""")
    cols = {r[1] for r in c.execute("PRAGMA table_info(tasks)")}
    for col, typ in (("assigned_clinician_id", "TEXT"),
                     ("assigned_name", "TEXT"),
                     ("ack_deadline", "REAL"),
                     ("ack_escalation_level", "INT DEFAULT 0")):
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE tasks ADD COLUMN {col} {typ}")
            except Exception as e:
                if "duplicate column" not in str(e): raise
    c.commit()

def add_clinician(name, phone, channel="sms", escalation_order=1,
                  role="clinician", tenant_id="default", actor="admin"):
    """Add a NAMED clinician to a site roster. Phone is PHI-adjacent
    contact data: encrypted at rest like patient phone, never audited."""
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    core.clean_text(name, "name", 100)
    if not isinstance(name, str) or not name.strip():
        raise core.InputError("roster clinician requires a name")
    core.clean_text(role, "role", 64)
    if channel not in core.NOTIFICATION_CHANNELS:
        raise core.InputError("channel must be 'sms' or 'whatsapp'")
    if not isinstance(phone, str) or not phone.strip() or len(phone) > 32:
        raise core.InputError("roster clinician requires a contact phone")
    core.clean_text(phone, "phone", 32)
    if isinstance(escalation_order, bool) \
            or not isinstance(escalation_order, int) \
            or not 1 <= escalation_order <= 50:
        raise core.InputError("escalation_order must be an integer 1..50")
    c = core.db(); _ensure(c)
    dup = c.execute(
        "SELECT id FROM clinician_roster WHERE tenant_id=? AND name=? "
        "AND COALESCE(active,1)=1", (tenant_id, name.strip())).fetchone()
    if dup:
        raise core.InputError(
            f"{name.strip()!r} is already on the {tenant_id} roster")
    # Same contact under a second name is the same human: escalation
    # to that "backup" would reach nobody new. Refuse duplicate
    # active contact phone in the tenant (decrypt-compare; an
    # undecryptable roster contact fails closed, never ignored).
    for r in c.execute(
            "SELECT phone FROM clinician_roster WHERE tenant_id=? "
            "AND COALESCE(active,1)=1", (tenant_id,)):
        existing = core._dec(r["phone"])
        if existing == core.UNDECRYPTABLE:
            raise core.InputError(
                "existing roster contact is undecryptable; roster "
                "integrity review required before adding clinicians")
        if isinstance(existing, str) and \
                existing.strip() == phone.strip():
            raise core.InputError(
                "that contact phone is already on the roster under "
                "another name; escalation backup must be a "
                "different reachable human")
    cid = uuid.uuid4().hex[:12]
    c.execute("INSERT INTO clinician_roster(id,tenant_id,name,role,channel,"
              "phone,escalation_order,active,created,created_by) "
              "VALUES(?,?,?,?,?,?,?,?,?,?)",
              (cid, tenant_id, name.strip(), role, channel,
               core._enc(phone.strip()), escalation_order, 1,
               time.time(), actor))
    core.audit(c, actor, "clinician_roster_added", cid,
               f"{name.strip()} order={escalation_order} channel={channel}",
               tenant_id=tenant_id)
    c.commit()
    return {"clinician_id": cid, "name": name.strip(),
            "escalation_order": escalation_order, "channel": channel,
            "tenant_id": tenant_id}

def roster(tenant_id="default", include_phone=False):
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db(); _ensure(c)
    out = []
    for r in c.execute(
            "SELECT * FROM clinician_roster WHERE tenant_id=? "
            "AND COALESCE(active,1)=1 "
            "ORDER BY escalation_order, created", (tenant_id,)):
        d = {"clinician_id": r["id"], "name": r["name"],
             "role": r["role"], "channel": r["channel"],
             "escalation_order": r["escalation_order"],
             "tenant_id": r["tenant_id"]}
        if include_phone:
            d["phone"] = core._dec(r["phone"])
        out.append(d)
    return out

def _queue_alert(c, task, clinician, now, actor):
    """Queue the clinician alert notification. State is honestly
    queued_no_provider until dispatch through a real provider."""
    nid = uuid.uuid4().hex[:12]
    body = (f"Cardia: high-priority screening case awaiting "
            f"acknowledgement. Task ref {task['id']}. "
            f"Please open the clinician queue.")
    c.execute(
        "INSERT INTO notifications(id,patient_id,tenant_id,channel,"
        "template,body,state,created,updated,task_id,"
        "recipient_clinician_id,recipient_name) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (nid, task["patient_id"], task["tenant_id"] or "default",
         clinician["channel"], "clinician_alert", body,
         "queued_no_provider", now, now, task["id"],
         clinician["clinician_id"], clinician["name"]))
    core.audit(c, actor, "notification_queued", nid,
               f"clinician_alert to={clinician['name']} task={task['id']}",
               tenant_id=task["tenant_id"] or "default")
    return nid

def _assign(c, task, clinician, level, now, actor, reason):
    deadline = now + _sla_minutes(task["kind"]) * 60
    c.execute("UPDATE tasks SET assigned_clinician_id=?, assigned_name=?, "
              "ack_deadline=?, ack_escalation_level=? WHERE id=?",
              (clinician["clinician_id"], clinician["name"], deadline,
               level, task["id"]))
    nid = _queue_alert(c, task, clinician, now, actor)
    core.audit(c, actor, "alert_assigned_named_clinician", task["id"],
               f"{reason} to={clinician['name']} level={level} "
               f"ack_deadline={deadline:.0f} "
               f"sla=UNAPPROVED_candidate_{_sla_minutes(task['kind']):.0f}min",
               tenant_id=task["tenant_id"] or "default")
    return {"task_id": task["id"], "assigned_to": clinician["name"],
            "clinician_id": clinician["clinician_id"], "level": level,
            "ack_deadline": deadline, "notification_id": nid,
            "notification_state": "queued_no_provider",
            "ack_sla": ack_sla_config(),
            "note": "queued is not dispatched, dispatched is not "
                    "delivered, delivered is not acknowledged"}

def start_alert(task_id, actor="agent", now=None):
    """Step 1-2 of the sequence: assign a high-priority open task to
    the first named roster clinician and queue their alert.
    No roster = visible no_roster state, never a silent queue."""
    actor = core.require_actor(actor)
    now = core.validate_now(now)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        t = c.execute("SELECT * FROM tasks WHERE id=?",
                      (task_id,)).fetchone()
        if not t:
            c.rollback(); raise ValueError("unknown task")
        if t["kind"] not in HIGH_PRIORITY_KINDS:
            c.rollback()
            raise core.InputError(
                f"task kind {t['kind']!r} is not high-priority; "
                "human-response sequence applies to "
                + "/".join(HIGH_PRIORITY_KINDS))
        if t["state"] != "open":
            c.rollback()
            raise core.InputError(f"task is {t['state']}; only open "
                                  "tasks enter the alert sequence")
        if t["acknowledged_by"]:
            c.rollback()
            return {"task_id": task_id, "state": "already_acknowledged",
                    "acknowledged_by": t["acknowledged_by"]}
        if t["assigned_clinician_id"]:
            c.rollback()
            return {"task_id": task_id, "state": "already_assigned",
                    "assigned_to": t["assigned_name"],
                    "ack_deadline": t["ack_deadline"],
                    "level": t["ack_escalation_level"]}
        people = roster(t["tenant_id"] or "default",
                            include_phone=True)
        core.audit(c, actor, "alert_created", task_id,
                   f"{t['kind']} high-priority case entered "
                   "human-response sequence",
                   tenant_id=t["tenant_id"] or "default")
        if not people:
            core.audit(c, actor, "alert_no_roster", task_id,
                       "no named clinician roster for tenant; alert "
                       "cannot reach an accountable human",
                       tenant_id=t["tenant_id"] or "default")
            c.commit()
            return {"task_id": task_id, "state": "no_roster",
                    "assigned_to": None,
                    "note": "NOT PROVEN: no named clinician exists to "
                            "receive this alert"}
        out = _assign(c, dict(t), people[0], 0, now, actor, "initial")
        out["state"] = "assigned_alert_queued"
        c.commit()
        return out
    except Exception:
        try: c.rollback()
        except Exception: pass
        raise

def record_delivery_receipt(notification_id, receipt_id, status,
                            provider_ts=None, actor="provider-webhook"):
    """Step 3: provider delivery receipt. The ONLY path to
    `delivered`. A receipt for a notification that was never
    dispatched, or a second conflicting receipt, fails closed."""
    actor = core.require_actor(actor)
    if status not in ("delivered", "failed"):
        raise core.InputError("receipt status must be 'delivered' or 'failed'")
    core.clean_text(receipt_id, "receipt_id", 128)
    if not isinstance(receipt_id, str) or not receipt_id.strip():
        raise core.InputError("receipt_id required: delivery is never "
                              "claimed without a provider receipt")
    provider_ts = core.validate_now(provider_ts)
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        n = c.execute("SELECT * FROM notifications WHERE id=?",
                      (notification_id,)).fetchone()
        if not n:
            c.rollback(); raise ValueError("unknown notification")
        if n["state"] in ("delivered", "delivery_failed"):
            same = (n["receipt_id"] == receipt_id.strip()
                    and ((status == "delivered") == (n["state"] == "delivered")))
            c.rollback()
            if same:
                return {"notification_id": notification_id,
                        "state": n["state"], "receipt_id": n["receipt_id"],
                        "receipt_at": n["receipt_at"],
                        "idempotent_replay": True}
            raise core.InputError(
                "conflicting delivery receipt for terminal notification; "
                "integrity review required")
        if n["state"] != "sent":
            c.rollback()
            raise core.InputError(
                f"notification is {n['state']}; a delivery receipt "
                "cannot precede dispatch (sent = provider accepted)")
        # Round-4 chained probe: one genuine receipt_id replayed
        # onto a second notification (different case/assignee)
        # marked both delivered -- delivery proof for a message
        # the provider never confirmed. A receipt identifies ONE
        # provider delivery; reuse on another notification is
        # conflicting evidence, refused (same-notification replay
        # above stays idempotent).
        reuse = c.execute(
            "SELECT id FROM notifications WHERE receipt_id=? "
            "AND id!=?", (receipt_id.strip(), notification_id)).fetchone()
        if reuse:
            c.rollback()
            raise core.InputError(
                "receipt_id already recorded for another "
                "notification; a provider receipt cannot prove "
                "delivery of two messages, integrity review required")
        now = time.time()
        if provider_ts is not None:
            dispatched = core.finite_number(n["dispatched_at"])
            if dispatched is None:
                c.rollback()
                raise core.InputError(
                    "dispatch timestamp missing/corrupt; receipt "
                    "chronology cannot be proven, delivery refused")
            if provider_ts < dispatched - RECEIPT_CLOCK_SKEW_S:
                c.rollback()
                raise core.InputError(
                    "delivery receipt timestamped before dispatch; "
                    "not delivery evidence, refused")
            if provider_ts > now + RECEIPT_CLOCK_SKEW_S:
                c.rollback()
                raise core.InputError(
                    "delivery receipt timestamped in the future; "
                    "not delivery evidence, refused")
        state = "delivered" if status == "delivered" else "delivery_failed"
        c.execute("UPDATE notifications SET state=?, receipt_id=?, "
                  "receipt_at=?, updated=? WHERE id=? AND state='sent'",
                  (state, receipt_id.strip(),
                   provider_ts if provider_ts is not None else now,
                   now, notification_id))
        core.audit(c, actor, "delivery_receipt_recorded", notification_id,
                   f"{state} receipt={receipt_id.strip()} "
                   f"task={n['task_id'] or '-'} "
                   f"to={n['recipient_name'] or 'patient'}",
                   tenant_id=n["tenant_id"] or "default")
        c.commit()
        return {"notification_id": notification_id, "state": state,
                "receipt_id": receipt_id.strip(),
                "task_id": n["task_id"],
                "needs_escalation": state == "delivery_failed"
                and bool(n["task_id"])}
    except Exception:
        try: c.rollback()
        except Exception: pass
        raise

def _escalate(c, task, people, now, actor, reason):
    """Escalate to the NEXT named person, or record escalation to
    nobody as a visible broken sequence (never silent)."""
    # Round-4 chained probe: escalation indexed the CURRENT roster
    # by the stored level, so deactivating the assignee shifted
    # every index and escalation skipped the named backup straight
    # to the third clinician (or to nobody). Choose by roster
    # POSITION relative to the assignee, not by stored level: the
    # next active person after the assignee, or -- assignee no
    # longer active/on roster -- the first active person who is
    # not the assignee. Escalation must reach a DIFFERENT human:
    # skip rows sharing the assignee's id, name or contact phone
    # (rows created before the duplicate-contact refusal, forged,
    # or the deactivated assignee's own contact).
    current = next((p for p in people
                    if p["clinician_id"] == task["assigned_clinician_id"]),
                   None)
    cur_phone = current.get("phone") if current else None
    if current is None and task["assigned_clinician_id"]:
        row = c.execute(
            "SELECT phone FROM clinician_roster WHERE id=?",
            (task["assigned_clinician_id"],)).fetchone()
        if row:
            cur_phone = core._dec(row["phone"])
    start = people.index(current) + 1 if current is not None else 0
    level = next(
        (i for i in range(start, len(people))
         if people[i]["clinician_id"] != task["assigned_clinician_id"]
         and people[i]["name"] != task["assigned_name"]
         and not (cur_phone and people[i].get("phone") == cur_phone)),
        len(people))
    if level >= len(people):
        # Nobody left: keep a fresh deadline so the monitor re-raises
        # it each candidate-SLA period instead of going quiet.
        deadline = now + _sla_minutes(task["kind"]) * 60
        c.execute("UPDATE tasks SET ack_deadline=?, "
                  "ack_escalation_level=? WHERE id=?",
                  (deadline, level, task["id"]))
        core.audit(c, actor, "ack_escalation_no_backup", task["id"],
                   f"{reason}: roster exhausted ({len(people)} named); "
                   "escalation to NOBODY - broken sequence, "
                   "accountable human not reached",
                   tenant_id=task["tenant_id"] or "default")
        return {"task_id": task["id"], "escalated_to": None,
                "state": "escalation_no_backup", "level": level}
    out = _assign(c, task, people[level], level, now, actor,
                  f"escalation:{reason}")
    core.audit(c, actor, "ack_missed_escalated_named", task["id"],
               f"{reason}: {task['assigned_name'] or 'unassigned'} -> "
               f"{people[level]['name']}",
               tenant_id=task["tenant_id"] or "default")
    out["state"] = "escalated_to_named_backup"
    out["reason"] = reason
    return out

def monitor_ack_deadlines(now=None, tenant_id=None, actor="agent"):
    """Steps 5-6: deadline monitoring. Open, unacknowledged,
    high-priority tasks past their (UNAPPROVED candidate) ack
    deadline, or whose alert delivery failed, escalate to the next
    named roster clinician. Acknowledged/done tasks never escalate."""
    actor = core.require_actor(actor)
    tenant_id = core.validate_tenant_optional(tenant_id)
    now = core.validate_now(now)
    now = time.time() if now is None else now
    c = core.db(); _ensure(c)
    c.execute("BEGIN IMMEDIATE")
    try:
        q = ("SELECT * FROM tasks WHERE state='open' "
             "AND acknowledged_by IS NULL AND kind IN (?,?)")
        args = list(HIGH_PRIORITY_KINDS)
        if tenant_id is not None:
            q += " AND COALESCE(tenant_id,'default')=?"
            args.append(tenant_id)
        escalated, awaiting, no_roster = [], [], []
        for t in c.execute(q, args).fetchall():
            t = dict(t)
            people = roster(t["tenant_id"] or "default",
                            include_phone=True)
            failed = c.execute(
                "SELECT COUNT(*) n FROM notifications WHERE task_id=? "
                "AND state='delivery_failed'", (t["id"],)).fetchone()["n"]
            # A delivery failure already escalated past is history:
            # only the CURRENT assignee's failed alert forces action.
            current_failed = c.execute(
                "SELECT COUNT(*) n FROM notifications WHERE task_id=? "
                "AND state='delivery_failed' "
                "AND recipient_clinician_id IS ?",
                (t["id"], t["assigned_clinician_id"])).fetchone()["n"] \
                if t["assigned_clinician_id"] else failed
            deadline = core.finite_number(t["ack_deadline"])
            overdue = deadline is not None and deadline < now
            # Chained attack (round 2, verified live): corrupting
            # ack_deadline to text, or forging it years into the
            # future, left an assigned unacknowledged high-priority
            # task "awaiting_ack" forever -- deadline monitoring
            # silently never escalated. An assigned task whose
            # deadline is missing/corrupt, or implausibly beyond
            # now + candidate SLA (+1h clock allowance), is a
            # broken sequence and escalates like a missed deadline.
            deadline_invalid = bool(t["assigned_clinician_id"]) and (
                deadline is None
                or deadline > now + _sla_minutes(t["kind"]) * 60 + 3600)
            if not t["assigned_clinician_id"]:
                # In sequence scope but never assigned: start it, or
                # surface no-roster. Never leave it silently queued.
                if people:
                    escalated.append(_assign(c, t, people[0], 0, now,
                                             actor, "monitor_initial"))
                else:
                    no_roster.append(t["id"])
                continue
            # Assignee deactivated/removed (or name copy forged)
            # after assignment: they can neither be alerted nor
            # acknowledge (ack binds to the active roster), so
            # waiting out the deadline leaves the case with nobody
            # accountable. Escalate now, not at deadline.
            assignee_gone = bool(people) and not any(
                p["clinician_id"] == t["assigned_clinician_id"]
                and p["name"] == t["assigned_name"] for p in people)
            if assignee_gone:
                escalated.append(_escalate(
                    c, t, people, now, actor,
                    "assignee_not_on_active_roster"))
            elif current_failed:
                escalated.append(_escalate(c, t, people, now, actor,
                                           "delivery_failed"))
            elif deadline_invalid:
                escalated.append(_escalate(c, t, people, now, actor,
                                           "ack_deadline_invalid"))
            elif overdue:
                escalated.append(_escalate(c, t, people, now, actor,
                                           "ack_deadline_missed"))
            else:
                awaiting.append({"task_id": t["id"],
                                 "assigned_to": t["assigned_name"],
                                 "ack_deadline": deadline})
        c.commit()
        return {"escalated": escalated, "awaiting_ack": awaiting,
                "no_roster_task_ids": no_roster,
                "ack_sla": ack_sla_config(),
                "note": "candidate SLA UNAPPROVED pending clinical "
                        "owner; escalation mechanics measured in "
                        "silent mode, not an operational rule yet"}
    except Exception:
        try: c.rollback()
        except Exception: pass
        raise

def sequence_status(task_id):
    """Reconstruct the full sequence for one case from rows + audit.
    `proven` requires every step; anything missing is named."""
    c = core.db(); _ensure(c)
    t = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not t:
        raise ValueError("unknown task")
    notifs = [dict(r) for r in c.execute(
        "SELECT id,state,channel,recipient_name,dispatched_at,"
        "provider_message_id,receipt_id,receipt_at,created "
        "FROM notifications WHERE task_id=? ORDER BY created",
        (task_id,))]
    audits = [dict(r) for r in c.execute(
        "SELECT ts,actor,action,detail FROM audit WHERE entity IN (?,?) "
        "ORDER BY id", (task_id, task_id))]
    # notification audits are filed under the notification id
    for n in notifs:
        audits += [dict(r) for r in c.execute(
            "SELECT ts,actor,action,detail FROM audit WHERE entity=? "
            "ORDER BY id", (n["id"],))]
    audits.sort(key=lambda a: a["ts"] or 0)
    # Proven means the SAME named person was assigned, delivered to,
    # and acknowledged, after the receipt, with audit agreement.
    # Round-3 chained probe: backup ack + assignee delivery, and
    # purely forged rows, both read proven under row-only checks.
    _actions = {a["action"] for a in audits}
    _delivered = [n for n in notifs
                  if n["state"] == "delivered" and n["receipt_id"]]
    _ack_by = t["acknowledged_by"]
    _same_person = bool(_ack_by) and _ack_by == t["assigned_name"] \
        and any(n["recipient_name"] == _ack_by for n in _delivered)
    _ack_after_receipt = bool(
        _same_person and t["acknowledged_at"] is not None and any(
            n["receipt_at"] is not None
            and t["acknowledged_at"] >= n["receipt_at"]
            for n in _delivered if n["recipient_name"] == _ack_by))
    steps = {
        "case_created": True,
        "assigned_named_clinician": bool(t["assigned_name"])
            and "alert_assigned_named_clinician" in _actions,
        "notification_dispatched": any(
            n["state"] in ("sent", "delivered", "delivery_failed")
            for n in notifs)
            and "notification_dispatched" in _actions,
        "delivery_receipt_recorded": bool(_delivered)
            and "delivery_receipt_recorded" in _actions,
        "named_clinician_acknowledged": bool(_ack_by)
            and "task_acknowledged" in _actions,
        "ack_by_assignee_delivered_to": _same_person,
        "ack_after_delivery_receipt": _ack_after_receipt,
        "ack_deadline_set": t["ack_deadline"] is not None,
    }
    missing = [k for k, v in steps.items() if not v]
    return {"task_id": task_id, "kind": t["kind"], "state": t["state"],
            "assigned_to": t["assigned_name"],
            "acknowledged_by": t["acknowledged_by"],
            "acknowledged_at": t["acknowledged_at"],
            "ack_deadline": t["ack_deadline"],
            "escalation_level": t["ack_escalation_level"],
            "steps": steps, "missing_steps": missing,
            "proven": not missing,
            "notifications": notifs, "audit_trail": audits,
            "ack_sla": ack_sla_config()}
