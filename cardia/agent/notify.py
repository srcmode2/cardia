"""Notification provider abstraction (Layer 3 coordination).

No provider is bundled or faked. A provider is an object with
send(channel, destination, body) -> provider_message_id (str), raising
on failure. Production wires a real SMS/WhatsApp provider via
register_provider(); until then dispatch is an honest no-op reporting
queued_no_provider. Delivery success never closes clinical tasks.
"""
import os, time
from . import core

_PROVIDERS = {}

def register_provider(channel, provider):
    core.clean_text(channel, "channel", 32)
    if not isinstance(channel, str) or not channel:
        raise core.InputError("channel must be a non-empty string")
    # Canonicalise + whitelist: queue_notification only ever stores
    # sms/whatsapp, so registering "SMS"/"pigeon" would claim a
    # configured channel dispatch can never match (silent never-send).
    channel = channel.strip().lower()
    if channel not in ("sms", "whatsapp"):
        raise core.InputError("channel must be 'sms' or 'whatsapp'")
    if not callable(getattr(provider, "send", None)):
        raise core.InputError("provider must expose send(channel, destination, body)")
    _PROVIDERS[channel] = provider

def configured_channels():
    return sorted(_PROVIDERS)

def _ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY,
        patient_id TEXT, tenant_id TEXT, channel TEXT, template TEXT,
        body TEXT, state TEXT, created REAL, updated REAL)""")
    cols = {r[1] for r in c.execute("PRAGMA table_info(notifications)")}
    for col, typ in (("attempts", "INT DEFAULT 0"), ("provider_message_id", "TEXT"),
                     ("last_error", "TEXT"),
                     # human-response sequence linkage + receipt evidence
                     ("task_id", "TEXT"), ("recipient_clinician_id", "TEXT"),
                     ("recipient_name", "TEXT"), ("dispatched_at", "REAL"),
                     ("receipt_id", "TEXT"), ("receipt_at", "REAL")):
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE notifications ADD COLUMN {col} {typ}")
            except Exception as e:
                if "duplicate column" not in str(e): raise

PENDING_STATES = ("queued_no_provider", "failed_retry_pending")

def dispatch_outbox(tenant_id="default", limit=50, actor="agent", only_ids=None):
    """Send queued notifications through registered providers only.
    Destination is the patient's decrypted phone, passed to the provider
    and never written to audit/logs. Failures retry-bounded via
    clinical.notification_failed semantics (3 attempts, then escalated).
    only_ids, when given, restricts the batch to those notification IDs
    (used by plan-bound runs, so exactly the reviewed items are eligible)."""
    from .clinical import notification_failed
    tenant_id = core.validate_tenant_id(tenant_id)
    actor = core.require_actor(actor)
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise core.InputError("limit must be an integer")
    limit = max(1, min(limit, 500))
    if only_ids is not None:
        if (not isinstance(only_ids, list) or not only_ids or len(only_ids) > 500
                or any(not isinstance(i, str) or not i or len(i) > 64 for i in only_ids)):
            raise core.InputError("only_ids must be a non-empty list of up to 500 ids")
    c = core.db(); _ensure(c)
    # Recover stale claims (dispatcher died mid-send) after 10 min.
    # The crashed send may already have been accepted by the provider,
    # so recovery must count as an attempt: previously attempts never
    # incremented on this path, so a crash-looping dispatcher could
    # re-send the same notification without bound (verified live with
    # attempts=3 still sending). At the 3-attempt bound it escalates
    # visibly instead of sending again. Delivery is at-least-once;
    # no provider idempotency key exists yet (stated, not hidden).
    # NULL/non-numeric updated is also a stale claim: updated<? is
    # never true for NULL, so such a row wedged in 'sending' forever,
    # neither re-sent nor escalated (same class as the jobs fix).
    stale_where = ("state='sending' AND (updated IS NULL OR "
                   "typeof(updated) NOT IN ('integer','real') OR updated<?)")
    stale = c.execute(
        f"""SELECT id, attempts FROM notifications
           WHERE tenant_id=? AND {stale_where}""",
        (tenant_id, time.time()-600)).fetchall()
    for s in stale:
        base = core.sane_attempts(s["attempts"])
        # Unknown attempt history escalates visibly; it must not crash
        # dispatch (text + 1) or grant fresh retries (negative count).
        attempts = 3 if base is None else base + 1
        state = ("failed_escalated" if attempts >= 3
                 else "failed_retry_pending")
        cur = c.execute(
            f"""UPDATE notifications SET state=?, attempts=?, updated=?
               WHERE id=? AND {stale_where}""",
            (state, attempts, time.time(), s["id"], time.time()-600))
        if cur.rowcount == 1:  # concurrent recoverer already counted it
            core.audit(c, actor, "notification_stale_claim_recovered",
                       s["id"], f"{state} attempts={attempts}")
    c.commit()
    # consent rechecked at dispatch: withdrawal after queueing must
    # never send, even if cancellation raced the dispatcher
    # Unknown state is not terminal: consent withdrawal must cancel
    # it too, or a later failure report could resurrect outreach.
    c.execute("""UPDATE notifications SET state='cancelled_consent'
                 WHERE tenant_id=? AND recipient_clinician_id IS NULL
                   AND (state IS NULL OR state NOT IN
                   ('sent','delivered','delivery_failed',
                    'failed_escalated','cancelled_consent','sending'))
                   AND patient_id IN (SELECT id FROM patients
                     WHERE COALESCE(consent_status,'unknown')!='granted')""",
              (tenant_id,))
    c.commit()
    # Corrupt state/channel rows are never dispatched and never
    # silently dropped: surface them for integrity review.
    corrupt = [{"notification_id": r["id"], "state": r["state"],
                "channel": r["channel"]}
               for r in c.execute(
                   "SELECT id,state,channel FROM notifications "
                   "WHERE tenant_id=?", (tenant_id,))
               if r["state"] not in core.NOTIFICATION_STATES
               or r["channel"] not in core.NOTIFICATION_CHANNELS]
    # clinician_roster may not exist on a DB that never configured
    # one; create-if-absent keeps the JOIN honest (no roster = no
    # clinician alert rows can exist either).
    c.execute("""CREATE TABLE IF NOT EXISTS clinician_roster(
        id TEXT PRIMARY KEY, tenant_id TEXT, name TEXT, role TEXT,
        channel TEXT, phone TEXT, escalation_order INT,
        active INT DEFAULT 1, created REAL, created_by TEXT)""")
    state_ph = ",".join("?" * len(PENDING_STATES))
    id_clause, id_args = "", []
    if only_ids is not None:
        id_clause = " AND n.id IN (" + ",".join("?" * len(only_ids)) + ")"
        id_args = list(only_ids)
    rows = c.execute(
        f"""SELECT n.*, p.phone, p.tenant_id patient_tenant,
                  r.phone roster_phone, r.active roster_active,
                  r.tenant_id roster_tenant, r.name roster_name
           FROM notifications n
           LEFT JOIN patients p ON p.id=n.patient_id
           LEFT JOIN clinician_roster r
             ON r.id=n.recipient_clinician_id
           WHERE n.tenant_id=? AND n.state IN ({state_ph}){id_clause}
           ORDER BY n.created LIMIT ?""",
        (tenant_id, *PENDING_STATES, *id_args, limit)).fetchall()
    # Pilot gate chained to dispatch (round 4, verified live):
    # gate expiry/NO-GO blocked ingest but queued PATIENT outreach
    # still dispatched -- operating the pilot without GO.
    # Patient notifications fail closed on NO-GO; clinician alerts
    # for already-ingested high-priority cases still dispatch,
    # because suppressing the safety escalation would leave an
    # unacknowledged case with nobody alerted.
    from . import pilot_gate
    pilot_no_go = pilot_gate.pilot_requested() and \
        pilot_gate.evaluate(core.MODEL_VERSION,
                            core.PROTOCOL_VERSION)["verdict"] != "GO"
    sent, failed, skipped = [], [], []
    for n in rows:
        provider = _PROVIDERS.get(n["channel"])
        if provider is None:
            skipped.append({"notification_id": n["id"], "reason": "no_provider_configured"})
            continue
        # atomic claim: concurrent dispatchers must not double-send
        cur = c.execute("""UPDATE notifications SET state='sending', updated=?
                           WHERE id=? AND state IN
                             ('queued_no_provider','failed_retry_pending')""",
                        (time.time(), n["id"]))
        c.commit()
        if cur.rowcount != 1:
            skipped.append({"notification_id": n["id"], "reason": "claimed_by_other_dispatcher"})
            continue
        # Re-read after claim (round 4, verified live): checks and
        # destination used the pre-claim snapshot, so a roster
        # deactivation/phone change (or recipient/template/body
        # edit) landing while an earlier notification was sending
        # still dispatched to the stale destination. Every check
        # below must run on the row as claimed, not as listed.
        fresh = c.execute(
            """SELECT n.*, p.phone, p.tenant_id patient_tenant,
                      r.phone roster_phone, r.active roster_active,
                      r.tenant_id roster_tenant, r.name roster_name
               FROM notifications n
               LEFT JOIN patients p ON p.id=n.patient_id
               LEFT JOIN clinician_roster r
                 ON r.id=n.recipient_clinician_id
               WHERE n.id=?""", (n["id"],)).fetchone()
        if fresh is None or fresh["state"] != "sending" \
                or (fresh["tenant_id"] or "default") != tenant_id:
            if fresh is not None and fresh["state"] == "sending":
                c.execute("""UPDATE notifications SET state=
                             'failed_retry_pending', updated=?
                             WHERE id=? AND state='sending'""",
                          (time.time(), n["id"])); c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": "notification_changed_after_claim"})
            continue
        n = fresh
        # Chained-attack guard (round 2, verified live): the JOINs
        # above carried no tenant predicates, so a notification
        # relabelled to clinic-a dispatched to clinic-b's patient
        # phone, and a clinician alert dispatched to another
        # tenant's roster phone. Forging recipient_clinician_id onto
        # a patient notification also flipped it to "clinician
        # alert", bypassing the consent recheck and sending the
        # patient body to a roster phone after consent withdrawal.
        # Tenant, template and recipient copies must all agree
        # before anything sends; disagreement stays visible.
        clinician_alert = n["template"] == "clinician_alert"
        chain_bad = None
        if clinician_alert:
            if not n["recipient_clinician_id"] or not n["task_id"]:
                chain_bad = "clinician_alert_without_named_recipient_or_task"
            elif (n["roster_tenant"] or "default") != tenant_id:
                chain_bad = "recipient_roster_tenant_mismatch"
            elif n["recipient_name"] != n["roster_name"]:
                chain_bad = "recipient_name_roster_mismatch"
        elif n["recipient_clinician_id"]:
            chain_bad = "patient_notification_with_clinician_recipient"
        if chain_bad is None and n["patient_id"] is not None and \
                (n["patient_tenant"] or "default") != tenant_id:
            chain_bad = "patient_identity_or_tenant_corrupt"
        if chain_bad is None and clinician_alert:
            task = c.execute(
                "SELECT tenant_id, patient_id FROM tasks WHERE id=?",
                (n["task_id"],)).fetchone()
            if task is None or \
                    (task["tenant_id"] or "default") != tenant_id or \
                    task["patient_id"] != n["patient_id"]:
                chain_bad = "alert_task_tenant_or_patient_mismatch"
        if chain_bad is not None:
            c.execute("""UPDATE notifications SET state=
                         'failed_retry_pending', updated=? WHERE id=?
                         AND state='sending'""", (time.time(), n["id"]))
            core.audit(c, actor, "notification_chain_mismatch",
                       n["id"], chain_bad, tenant_id=tenant_id)
            c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": chain_bad})
            continue
        if pilot_no_go and not clinician_alert:
            c.execute("""UPDATE notifications SET state=
                         'failed_retry_pending', updated=? WHERE id=?
                         AND state='sending'""", (time.time(), n["id"]))
            core.audit(c, actor, "notification_pilot_gate_no_go",
                       n["id"], "patient outreach held: pilot gate "
                       "NO-GO", tenant_id=tenant_id)
            c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": "pilot_gate_no_go"})
            continue
        # Consent rechecked after claim, immediately before send:
        # withdrawal racing the dispatcher must not send patient
        # outreach. Clinician alerts are not patient outreach.
        consent = None if clinician_alert else c.execute(
            "SELECT consent_status, consent_version FROM patients WHERE id=?",
            (n["patient_id"],)).fetchone()
        if not clinician_alert and (
                not consent
                or (consent["consent_status"] or "unknown") != "granted"
                or core.consent_corrupt(c, n["patient_id"],
                                        consent["consent_status"],
                                        consent["consent_version"])):
            c.execute("""UPDATE notifications SET state='cancelled_consent',
                         updated=? WHERE id=? AND state='sending'""",
                      (time.time(), n["id"]))
            c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": "consent_not_granted_at_dispatch"})
            continue
        if not clinician_alert and (
                core.patient_identity_corrupt(c, n["patient_id"])
                or core.patient_tenant_corrupt(c, n["patient_id"])):
            # Destination forged after queueing: never send, leave
            # queued and visible pending integrity review.
            c.execute("""UPDATE notifications SET state=
                         'failed_retry_pending', updated=? WHERE id=?
                         AND state='sending'""", (time.time(), n["id"]))
            c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": "patient_identity_or_tenant_corrupt"})
            continue
        if clinician_alert and not n["roster_active"]:
            # Alert addressed to a clinician no longer on the roster:
            # never send, leave visible for escalation/integrity.
            c.execute("""UPDATE notifications SET state=
                         'failed_retry_pending', updated=? WHERE id=?
                         AND state='sending'""", (time.time(), n["id"]))
            c.commit()
            skipped.append({"notification_id": n["id"],
                            "reason": "recipient_not_on_active_roster"})
            continue
        dest = core._dec(n["roster_phone"] if clinician_alert
                         else n["phone"])
        if not dest or dest == core.UNDECRYPTABLE:
            # Never send to the undecryptable placeholder: corrupt/
            # wrong-key phone is a visible failure, not a destination.
            failed.append(notification_failed(
                n["id"], "destination undecryptable (PHI key) or missing", actor))
            continue
        try:
            mid = provider.send(n["channel"], dest, n["body"])
            if not isinstance(mid, str) or not mid.strip():
                # Contract is a string id; str(dict/bytes) stored as a
                # fake provider id would corrupt delivery evidence.
                raise RuntimeError("provider returned no message id")
        except Exception as e:  # provider failure: retry-bounded, visible
            failed.append(notification_failed(n["id"], f"{type(e).__name__}", actor))
            continue
        mid = core._audit_clean(str(mid), 128)
        dispatched_at = time.time()
        cur = c.execute("""UPDATE notifications SET state='sent', provider_message_id=?,
                     dispatched_at=?, updated=? WHERE id=? AND state='sending'""",
                  (mid, dispatched_at, dispatched_at, n["id"]))
        if cur.rowcount != 1:
            # State changed during provider send (round 4, verified
            # live: consent withdrawn mid-send left the row
            # cancelled_consent with no provider id while dispatch
            # reported plain "sent"). The provider DID accept it --
            # record that evidence without resurrecting the
            # cancelled/deleted state, and flag it in the result.
            c.execute("""UPDATE notifications SET provider_message_id=?,
                         dispatched_at=?, updated=? WHERE id=?""",
                      (mid, dispatched_at, dispatched_at, n["id"]))
            core.audit(c, actor,
                       "notification_sent_state_changed_during_dispatch",
                       n["id"], f"{n['channel']} provider_accepted "
                       "but state changed during send (consent/"
                       "deletion race); terminal state preserved")
            c.commit()
            sent.append({"notification_id": n["id"],
                         "provider_message_id": mid,
                         "state_changed_during_dispatch": True})
            continue
        # Dispatched != delivered: receipt is a separate recorded step.
        core.audit(c, actor, "notification_dispatched", n["id"],
                   f"{n['channel']} provider_accepted "
                   f"to={n['recipient_name'] or 'patient'} "
                   f"task={n['task_id'] or '-'} awaiting_receipt")
        core.audit(c, actor, "notification_sent", n["id"], n["channel"])
        c.commit()
        sent.append({"notification_id": n["id"], "provider_message_id": mid})
    return {"sent": sent, "failed": failed, "skipped_no_provider": skipped,
            "corrupt_notifications": corrupt,
            "configured_channels": configured_channels(),
            "note": "sent = provider accepted (dispatched); NOT "
                    "delivered until a provider receipt is recorded; "
                    "clinical closure never implied"}
