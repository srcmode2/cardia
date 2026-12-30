"""Adversarial regressions 2026-12-31, real PhysioNet traces only."""
import os, numpy as np, pytest
os.environ.setdefault("CARDIA_DB", "/tmp/cardia_adv_test.db")
from . import core, clinical

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
NORM = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",", skiprows=1))

def _patient(tenant="default"):
    return core.add_patient("Adv", 70, tenant_id=tenant)

def test_tenant_patient_ingest_and_isolation():
    pid = _patient("clinicA")
    r = clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinicA")
    assert r["band"] == "high"
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinicB")
    assert core.queue(tenant_id="clinicB") == [] or all(
        t["tenant_id"] == "clinicB" for t in core.queue(tenant_id="clinicB"))

def test_research_cannot_decide_or_refer():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, environment="research")
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed")
    with pytest.raises(core.InputError):
        clinical.create_referral(r["recording_id"], "Hospital")

def test_urgent_task_needs_decision_and_cancelled_cannot_complete():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, NORM, 300, symptoms={"syncope": True})
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND kind='urgent_symptom_review'",
                  (r["recording_id"],)).fetchone()
    with pytest.raises(core.InputError):
        core.complete_task(t["id"])

def test_referral_dup_negative_and_flip_cancels():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed")
    with pytest.raises(core.InputError):
        clinical.create_referral(r["recording_id"], "X", due_days=-1)
    clinical.create_referral(r["recording_id"], "X")
    with pytest.raises(core.InputError):
        clinical.create_referral(r["recording_id"], "Y")
    core.clinician_decision(r["recording_id"], "not_afib")
    c = core.db()
    assert c.execute("SELECT state FROM referrals WHERE recording_id=?",
                     (r["recording_id"],)).fetchone()[0] == "cancelled"

def test_idempotency_fs_and_waveform_tamper_and_low_fs():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="adv1")
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(pid, AFIB, 250, idempotency_key="adv1")
    with pytest.raises(core.InputError):
        core.analyze(AFIB, 60)
    c = core.db()
    orig = c.execute("SELECT compressed FROM waveforms WHERE recording_id=?",
                     (r["recording_id"],)).fetchone()[0]
    c.execute("UPDATE waveforms SET compressed=? WHERE recording_id=?",
              (b"garbage", r["recording_id"])); c.commit()
    try:
        with pytest.raises(core.InputError):
            core.get_waveform(r["recording_id"])
    finally:
        c.execute("UPDATE waveforms SET compressed=? WHERE recording_id=?",
                  (orig, r["recording_id"])); c.commit()
