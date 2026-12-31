"""Human-response acceptance sequence tests.

The provider below is a TEST DOUBLE ONLY, labelled as such: it proves
the sequence mechanics (dispatch -> receipt -> named ack -> deadline
-> named-backup escalation -> audit). It is not a real SMS/WhatsApp
provider, and production remains queued_no_provider until one is
contracted. Real AFib trace (PhysioNet CinC2017 A00004) creates the
high-priority case; no simulated patients or scores.
"""
import time
import pytest
from scipy.io import loadmat
from agent import core, clinical, human_response, integrity, notify

AFIB = loadmat("data/training2017/A00004.mat")["val"][0].astype(float).tolist()

class ProviderTestDouble:
    """TEST DOUBLE ONLY - not a real provider, never production."""
    def __init__(self):
        self.calls = []
    def send(self, channel, destination, body):
        self.calls.append((channel, destination, body))
        return f"test-double-msg-{len(self.calls)}"

def _high_task():
    pid = core.add_patient("Sequence Patient", age=72, sex="F",
                           phone="+254700000001",
                           consent_status="granted", consent_version="v1")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    tasks = [t for t in core.queue(limit=50)
             if t["kind"] == "clinician_confirm"]
    assert tasks
    return pid, tasks[0]["id"]

def _roster2():
    human_response.add_clinician("Dr Amina First", "+254711111111",
                                 escalation_order=1, actor="admin")
    human_response.add_clinician("Dr Brian Backup", "+254722222222",
                                 escalation_order=2, actor="admin")

def test_no_roster_no_provider_sequence_unproven():
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    assert out["state"] == "no_roster" and out["assigned_to"] is None
    seq = human_response.sequence_status(tid)
    assert seq["proven"] is False
    assert "assigned_named_clinician" in seq["missing_steps"]
    actions = [a["action"] for a in seq["audit_trail"]]
    assert "alert_created" in actions and "alert_no_roster" in actions

def test_full_sequence_dispatch_receipt_named_ack_audit():
    _roster2()
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    assert out["assigned_to"] == "Dr Amina First"
    assert out["notification_state"] == "queued_no_provider"
    assert out["ack_sla"]["operational"] is False  # UNAPPROVED candidate
    nid = out["notification_id"]
    # No provider: dispatch is an honest no-op, never fake-sent.
    res = notify.dispatch_outbox()
    assert res["sent"] == []
    row = core.db().execute(
        "SELECT state FROM notifications WHERE id=?", (nid,)).fetchone()
    assert row[0] == "queued_no_provider"
    # Receipt before dispatch fails closed.
    with pytest.raises(core.InputError):
        human_response.record_delivery_receipt(nid, "rcpt-1", "delivered")
    # Test-double provider dispatches to the NAMED clinician's phone.
    provider = ProviderTestDouble()
    notify.register_provider("sms", provider)
    try:
        res = notify.dispatch_outbox()
    finally:
        notify._PROVIDERS.pop("sms", None)
    assert [s["notification_id"] for s in res["sent"]] == [nid]
    assert provider.calls[0][1] == "+254711111111"
    row = core.db().execute(
        "SELECT state,dispatched_at,receipt_id FROM notifications "
        "WHERE id=?", (nid,)).fetchone()
    # Dispatched is NOT delivered: no receipt yet.
    assert row[0] == "sent" and row[1] is not None and row[2] is None
    seq = human_response.sequence_status(tid)
    assert seq["steps"]["notification_dispatched"] is True
    assert seq["steps"]["delivery_receipt_recorded"] is False
    assert seq["proven"] is False
    # Provider receipt is the only path to delivered.
    rec = human_response.record_delivery_receipt(nid, "rcpt-1", "delivered")
    assert rec["state"] == "delivered"
    replay = human_response.record_delivery_receipt(nid, "rcpt-1", "delivered")
    assert replay["idempotent_replay"] is True
    with pytest.raises(core.InputError):
        human_response.record_delivery_receipt(nid, "rcpt-2", "failed")
    # Unnamed ack refused while a roster exists.
    with pytest.raises(core.InputError):
        clinical.acknowledge_task(tid, "some-random-actor")
    ack = clinical.acknowledge_task(tid, "Dr Amina First")
    assert ack["named_roster_ack"] is True
    seq = human_response.sequence_status(tid)
    assert seq["proven"] is True and seq["missing_steps"] == []
    actions = [a["action"] for a in seq["audit_trail"]]
    for expected in ("alert_created", "alert_assigned_named_clinician",
                     "notification_queued", "notification_dispatched",
                     "delivery_receipt_recorded", "task_acknowledged"):
        assert expected in actions, actions
    assert integrity.verify()["verdict"] == "clean"

def test_missed_ack_deadline_escalates_to_named_backup_then_nobody():
    _roster2()
    _, tid = _high_task()
    t0 = time.time()
    out = human_response.start_alert(tid, now=t0)
    assert out["assigned_to"] == "Dr Amina First"
    # Before deadline: awaiting, no escalation.
    mon = human_response.monitor_ack_deadlines(now=t0 + 60)
    assert mon["escalated"] == [] and len(mon["awaiting_ack"]) == 1
    # Past candidate deadline (high = 240 min): escalate to named backup.
    mon = human_response.monitor_ack_deadlines(now=t0 + 241 * 60)
    assert len(mon["escalated"]) == 1
    esc = mon["escalated"][0]
    assert esc["state"] == "escalated_to_named_backup"
    assert esc["assigned_to"] == "Dr Brian Backup"
    # Integrity surfaces the missed deadline until ack/escalation lands;
    # after escalation the new deadline is in the future.
    seq = human_response.sequence_status(tid)
    assert seq["assigned_to"] == "Dr Brian Backup"
    assert seq["escalation_level"] == 1
    # Backup also misses: roster exhausted = escalation to NOBODY,
    # recorded and flagged, never silent.
    mon = human_response.monitor_ack_deadlines(now=t0 + 482 * 60)
    assert mon["escalated"][0]["state"] == "escalation_no_backup"
    assert mon["escalated"][0]["escalated_to"] is None
    checks = {i["check"] for i in integrity.verify(now=t0 + 482 * 60)["issues"]}
    assert "ack_escalation_to_nobody" in checks
    # Acknowledged tasks never escalate further.
    clinical.acknowledge_task(tid, "Dr Brian Backup")
    mon = human_response.monitor_ack_deadlines(now=t0 + 999 * 60)
    assert mon["escalated"] == []

def test_delivery_failed_receipt_escalates_via_monitor():
    _roster2()
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    notify.register_provider("sms", ProviderTestDouble())
    try:
        notify.dispatch_outbox()
    finally:
        notify._PROVIDERS.pop("sms", None)
    rec = human_response.record_delivery_receipt(
        out["notification_id"], "rcpt-fail-1", "failed")
    assert rec["state"] == "delivery_failed" and rec["needs_escalation"]
    mon = human_response.monitor_ack_deadlines()
    assert mon["escalated"][0]["assigned_to"] == "Dr Brian Backup"
    assert mon["escalated"][0]["reason"] == "delivery_failed"

def test_integrity_flags_broken_sequence_steps():
    _roster2()
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    notify.register_provider("sms", ProviderTestDouble())
    try:
        notify.dispatch_outbox()
    finally:
        notify._PROVIDERS.pop("sms", None)
    # Dispatched long ago, no receipt: broken sequence.
    later = time.time() + human_response.RECEIPT_WINDOW_S + 60
    checks = {i["check"] for i in integrity.verify(now=later)["issues"]}
    assert "dispatched_no_delivery_receipt" in checks
    # Forged delivered state without receipt evidence.
    c = core.db()
    c.execute("UPDATE notifications SET state='delivered' WHERE id=?",
              (out["notification_id"],)); c.commit()
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "delivery_state_without_receipt_evidence" in checks
    # Forged acknowledgement by an unnamed actor.
    c.execute("UPDATE tasks SET acknowledged_by='ghost', "
              "acknowledged_at=? WHERE id=?", (time.time(), tid))
    c.commit()
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "acknowledged_by_unnamed_clinician" in checks

def test_roster_validation_and_phone_not_exposed():
    with pytest.raises(core.InputError):
        human_response.add_clinician("", "+254700000000")
    with pytest.raises(core.InputError):
        human_response.add_clinician("Dr X", "")
    human_response.add_clinician("Dr Amina First", "+254711111111")
    with pytest.raises(core.InputError):
        human_response.add_clinician("Dr Amina First", "+254733333333")
    listed = human_response.roster()
    assert listed[0]["name"] == "Dr Amina First"
    assert "phone" not in listed[0]

def test_ack_sla_candidate_unapproved_not_operational():
    cfg = human_response.ack_sla_config()
    assert cfg["approved_by"] is None and cfg["operational"] is False
    assert "UNAPPROVED" in cfg["status"]
    assert cfg["silent_mode_evidence_days"] == 30
    assert cfg["candidate_minutes"] == {"urgent": 30, "high": 240}

def test_backdated_or_future_receipt_refused_and_flagged():
    _roster2()
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    nid = out["notification_id"]
    provider = ProviderTestDouble()
    notify.register_provider("sms", provider)
    try:
        notify.dispatch_outbox()
    finally:
        notify._PROVIDERS.pop("sms", None)
    row = core.db().execute(
        "SELECT state,dispatched_at FROM notifications WHERE id=?",
        (nid,)).fetchone()
    assert row["state"] == "sent"
    # Receipt a day BEFORE dispatch is not delivery evidence.
    with pytest.raises(core.InputError):
        human_response.record_delivery_receipt(
            nid, "rcpt-back", "delivered",
            provider_ts=row["dispatched_at"] - 86400)
    # Receipt far in the future likewise.
    with pytest.raises(core.InputError):
        human_response.record_delivery_receipt(
            nid, "rcpt-future", "delivered",
            provider_ts=time.time() + 86400)
    dispatched_at = row["dispatched_at"]
    row = core.db().execute(
        "SELECT state FROM notifications WHERE id=?", (nid,)).fetchone()
    assert row["state"] == "sent"  # still unproven, never delivered
    # Forged chronology in the row is flagged by integrity.
    c = core.db()
    c.execute("UPDATE notifications SET state='delivered',"
              "receipt_id='forged',receipt_at=? WHERE id=?",
              (dispatched_at - 86400, nid))
    c.commit()
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "delivery_receipt_chronology_invalid" in checks

def test_same_phone_backup_is_not_a_backup():
    human_response.add_clinician("Dr Amina First", "+254711111111",
                                 escalation_order=1, actor="admin")
    # Same reachable human under a second name: refused at add.
    with pytest.raises(core.InputError):
        human_response.add_clinician("Dr Amina Alias", "+254711111111",
                                     escalation_order=2, actor="admin")
    human_response.add_clinician("Dr Brian Backup", "+254722222222",
                                 escalation_order=2, actor="admin")
    _, tid = _high_task()
    out = human_response.start_alert(tid)
    assert out["assigned_to"] == "Dr Amina First"
    # Pre-existing/forged duplicate-contact row (direct insert,
    # bypassing add): integrity flags it and escalation skips it,
    # reaching the genuinely different backup.
    c = core.db()
    c.execute("INSERT INTO clinician_roster(id,tenant_id,name,role,"
              "channel,phone,escalation_order,active,created,"
              "created_by) VALUES('aliasrow','default',"
              "'Dr Amina Alias','clinician','sms',?,2,1,?,'forged')",
              (core._enc("+254711111111"), time.time()))
    c.execute("UPDATE clinician_roster SET escalation_order=3 "
              "WHERE name='Dr Brian Backup'")
    c.commit()
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "duplicate_or_undecryptable_roster_contact" in checks
    res = human_response.monitor_ack_deadlines(
        now=time.time() + 10 * 3600)
    esc = [e for e in res["escalated"] if e["task_id"] == tid]
    assert esc and esc[0]["assigned_to"] == "Dr Brian Backup"
