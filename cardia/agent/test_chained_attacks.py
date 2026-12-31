"""Round-2 chained attacks: weaknesses combined across subsystems.

Each test chains two or more mechanisms (tenant+consent+notification,
roster+receipt+ack deadline, gate+expiry+approver, backup+restore+
deletion). Provider is a TEST DOUBLE ONLY. Real AFib trace A00004.
Locked thresholds untouched.
"""
import csv, time
import pytest
from agent import backup, clinical, core, human_response, notify

AFIB = [float(r[0]) for r in csv.reader(open("data/ecg_afib_real.csv")) if r]

class ProviderDouble:
    def __init__(self): self.calls = []
    def send(self, channel, destination, body):
        self.calls.append((channel, destination, body))
        return "test-double-1"

def _patient(tenant, phone):
    return core.add_patient("Chain Patient", age=72, sex="F", phone=phone,
                            consent_status="granted",
                            consent_version="v1", tenant_id=tenant)

def test_cross_tenant_notification_never_dispatches():
    pb = _patient("clinic-b", "+254700000001")
    nid = clinical.queue_notification(
        pb, "result_ready", "sms", tenant_id="clinic-b",
        clinic="ClinicB", ref="R1")["notification_id"]
    c = core.db()
    c.execute("UPDATE notifications SET tenant_id='clinic-a' WHERE id=?",
              (nid,)); c.commit()
    p = ProviderDouble(); notify.register_provider("sms", p)
    try:
        out = notify.dispatch_outbox("clinic-a")
    finally:
        notify._PROVIDERS.pop("sms", None)
    assert out["sent"] == [] and p.calls == []
    assert out["skipped_no_provider"][0]["reason"] == \
        "patient_identity_or_tenant_corrupt"

def test_forged_recipient_cannot_bypass_consent_withdrawal():
    pa = _patient("clinic-a", "+254700000002")
    nid = clinical.queue_notification(
        pa, "result_ready", "sms", tenant_id="clinic-a",
        clinic="ClinicA", ref="R2")["notification_id"]
    clin = human_response.add_clinician(
        "Dr Chain", "+254700000003", tenant_id="clinic-a")
    clinical.set_consent(pa, "withdrawn", "v2", "worker1")
    c = core.db()
    c.execute("UPDATE notifications SET recipient_clinician_id=?,"
              "recipient_name='Dr Chain',state='queued_no_provider' "
              "WHERE id=?", (clin["clinician_id"], nid)); c.commit()
    p = ProviderDouble(); notify.register_provider("sms", p)
    try:
        out = notify.dispatch_outbox("clinic-a")
    finally:
        notify._PROVIDERS.pop("sms", None)
    assert out["sent"] == [] and p.calls == []
    assert out["skipped_no_provider"][0]["reason"] == \
        "patient_notification_with_clinician_recipient"

def test_cross_tenant_roster_alert_never_dispatches():
    pa = _patient("clinic-a", "+254700000004")
    clinb = human_response.add_clinician(
        "Dr Other", "+254700000005", tenant_id="clinic-b")
    c = core.db(); now = time.time()
    c.execute(
        "INSERT INTO notifications(id,patient_id,tenant_id,channel,"
        "template,body,state,created,updated,task_id,"
        "recipient_clinician_id,recipient_name) VALUES("
        "'chain-n3',?,'clinic-a','sms','clinician_alert','alert',"
        "'queued_no_provider',?,?,'t1',?,'Dr Other')",
        (pa, now, now, clinb["clinician_id"])); c.commit()
    p = ProviderDouble(); notify.register_provider("sms", p)
    try:
        out = notify.dispatch_outbox("clinic-a")
    finally:
        notify._PROVIDERS.pop("sms", None)
    assert out["sent"] == [] and p.calls == []
    assert out["skipped_no_provider"][0]["reason"] == \
        "recipient_roster_tenant_mismatch"

def _assigned_task():
    human_response.add_clinician("Dr First", "+254711111111",
                                 escalation_order=1, tenant_id="clinic-a")
    human_response.add_clinician("Dr Backup", "+254722222222",
                                 escalation_order=2, tenant_id="clinic-a")
    pid = _patient("clinic-a", "+254700000006")
    r = clinical.ingest_with_safety(pid, AFIB, 300, lead_config="lead_i",
                                    tenant_id="clinic-a")
    assert r["band"] == "high"
    tid = [t for t in core.queue(tenant_id="clinic-a")
           if t["kind"] == "clinician_confirm"][0]["id"]
    human_response.start_alert(tid)
    return tid

@pytest.mark.parametrize("bad_deadline", ["garbage", None])
def test_corrupt_ack_deadline_escalates_to_named_backup(bad_deadline):
    tid = _assigned_task()
    c = core.db()
    c.execute("UPDATE tasks SET ack_deadline=? WHERE id=?",
              (bad_deadline, tid)); c.commit()
    out = human_response.monitor_ack_deadlines(
        now=time.time() + 86400, tenant_id="clinic-a")
    assert out["escalated"] and \
        out["escalated"][0]["assigned_to"] == "Dr Backup"
    assert out["escalated"][0]["reason"] == "ack_deadline_invalid"

def test_far_future_ack_deadline_escalates():
    tid = _assigned_task()
    c = core.db()
    c.execute("UPDATE tasks SET ack_deadline=? WHERE id=?",
              (time.time() + 10 * 365 * 86400, tid)); c.commit()
    out = human_response.monitor_ack_deadlines(
        now=time.time() + 86400, tenant_id="clinic-a")
    assert out["escalated"] and \
        out["escalated"][0]["assigned_to"] == "Dr Backup"

def test_backup_resurrecting_deleted_patient_not_restorable(tmp_path):
    pid = _patient("default", "+254700000007")
    r = clinical.ingest_with_safety(pid, AFIB, 300, lead_config="lead_i")
    assert r["band"] == "high"
    clinical.delete_patient_data(pid, "admin1")
    dest = str(tmp_path / "bk.db")
    backup.backup(dest)
    assert backup.verify_restore(dest)["restorable"] is True
    # Resurrect identity in the copy; audit still records deletion.
    import sqlite3
    c = sqlite3.connect(dest)
    c.execute("UPDATE patients SET name='Chain Patient' WHERE id=?",
              (pid,)); c.commit(); c.close()
    out = backup.verify_restore(dest)
    assert out["restorable"] is False
    assert out["content_mismatches"] >= 1

def test_gate_long_validity_and_single_approver_no_go(tmp_path):
    # Reuse pilot-gate fixture builder via import of its helpers.
    import importlib.util, datetime
    spec = importlib.util.spec_from_file_location(
        "tpg", "agent/test_pilot_gate.py")
    tpg = importlib.util.module_from_spec(spec); spec.loader.exec_module(tpg)
    from agent import pilot_gate
    env, *_ = tpg._build(tmp_path, expiry_date="2036-01-01")
    out = pilot_gate.evaluate(core.MODEL_VERSION,
                              core.PROTOCOL_VERSION, env=env,
                              today=tpg.TODAY)
    assert out["verdict"] == "NO-GO"
    assert any("366 days" in r for r in out["reasons"])
    # Same approver/key for every area: signatures valid, still NO-GO.
    from cryptography.hazmat.primitives.asymmetric.ed25519 import \
        Ed25519PrivateKey
    key = Ed25519PrivateKey.generate()
    env2, *_ = tpg._build(
        tmp_path, keys=[key] * 7,
        approver_name=tpg.NAMES[0])
    # trust file pins NAMES[0] with that key (last write wins in
    # fixture dict only for NAMES[0] entry? all entries share key)
    out2 = pilot_gate.evaluate(core.MODEL_VERSION,
                               core.PROTOCOL_VERSION, env=env2,
                               today=tpg.TODAY)
    assert out2["verdict"] == "NO-GO"
    assert any("distinct approver" in r for r in out2["reasons"])
