"""MIT-BIH findings implementation tests. Real CinC records only.
Lead recorded+validated, per-patient alert aggregation, ectopy in queue.
Locked thresholds untouched."""
import os, sys, tempfile
os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from scipy.io import loadmat
from agent import core
from agent.protocol import normalize_lead_config

def load(name):
    return loadmat(f"data/training2017/{name}.mat")["val"][0].astype(float).tolist()

@pytest.fixture()
def pid():
    return core.add_patient("Lead Patient", age=70, risk={}, consent_status="granted")

def test_lead_normalisation_and_rejection():
    assert normalize_lead_config("MLII")[0] == "mlii"
    assert normalize_lead_config("Lead I")[1] == "validated_training"
    assert normalize_lead_config("V5")[1] == "external_evaluated_coverage_warning"
    assert normalize_lead_config(None) == (
        "unknown", "not_recorded",
        "lead not supplied at ingest; recorded as unknown, never assumed lead_i")
    with pytest.raises(ValueError):
        normalize_lead_config("banana-lead")

def test_lead_recorded_on_ingest_and_queue(pid):
    r = core.ingest(pid, load("A00004"), 300, lead_config="MLII")
    assert r["lead_config"] == "mlii"
    assert r["lead_validation"]["status"] == "external_evaluated"
    row = core.db().execute("SELECT lead_config FROM recordings WHERE id=?",
                            (r["recording_id"],)).fetchone()
    assert row["lead_config"] == "mlii"
    prov = core.db().execute(
        "SELECT lead_config FROM inference_provenance WHERE recording_id=?",
        (r["recording_id"],)).fetchone()
    assert prov["lead_config"] == "mlii"
    q = [t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]]
    assert q and q[0]["lead_config"] == "mlii" and "rhythm_flags" in q[0]

def test_bogus_lead_rejected_at_ingest(pid):
    with pytest.raises(core.InputError):
        core.ingest(pid, load("A00001"), 300, lead_config="banana")

def test_unvalidated_lead_low_band_never_auto_closes(pid):
    # A00001 is low/closed_routine on lead_i; on V5 (coverage warning)
    # the same real trace must route to clinician review, band unchanged.
    ok = core.ingest(pid, load("A00001"), 300, lead_config="lead_i")
    assert ok["band"] == "low" and ok["state"] == "closed_routine"
    v5 = core.ingest(pid, load("A00001"), 300, lead_config="V5")
    assert v5["band"] == "low" and v5["state"] == "awaiting_clinician"
    assert any("lead v5" in f for f in v5["safety_flags"])

def test_unknown_lead_recorded_not_assumed(pid):
    r = core.ingest(pid, load("A00001"), 300)
    assert r["lead_config"] == "unknown"
    assert r["lead_validation"]["status"] == "not_recorded"

def test_lead_in_idempotency_payload(pid):
    a = core.ingest(pid, load("A00001"), 300, idempotency_key="lead-key",
                    lead_config="lead_i")
    with pytest.raises(core.InputError):
        core.ingest(pid, load("A00001"), 300, idempotency_key="lead-key",
                    lead_config="V5")
    b = core.ingest(pid, load("A00001"), 300, idempotency_key="lead-key",
                    lead_config="lead_i")
    assert b["recording_id"] == a["recording_id"] and b["idempotent_replay"]

def test_ectopy_flag_surfaced_in_queue(pid):
    # A00008 real other-rhythm: ectopy pattern observed. V5 lead routes
    # its low band to clinician review so the flag must be in the queue.
    r = core.ingest(pid, load("A00008"), 300, lead_config="V5")
    q = [t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]]
    assert q, "ectopy recording must reach clinician queue"
    assert any(t["ectopy_pattern_observed"] for t in q)
    assert any("Ectopy pattern observed" in t["detail"] for t in q)
    assert any(f["flag"] == "ectopy_pattern_observed"
               for t in q for f in t["rhythm_flags"])

def test_patient_alert_aggregation_and_concentration(pid):
    other = core.add_patient("Quiet Patient", age=65, risk={},
                             consent_status="granted")
    for _ in range(3):
        core.ingest(pid, load("A00004"), 300, lead_config="lead_i")   # high
    core.ingest(pid, load("A00008"), 300, lead_config="lead_i")       # ectopy, low
    core.ingest(other, load("A00001"), 300, lead_config="lead_i")     # low
    s = core.patient_alert_summary(pid)
    assert s["windows"] == 4 and s["alerts_high"] == 3
    assert s["by_band"]["high"] == 3 and s["coverage"] == 1.0
    assert s["ectopy_flagged_windows"] >= 1
    assert s["leads"] == {"lead_i": 4}
    agg = core.alert_aggregation()
    mine = [p for p in agg["per_patient"] if p["patient_id"] == pid][0]
    assert mine["alerts_high"] == 3
    assert agg["patients_with_alert"] >= 1
    assert agg["max_alerts_one_patient"] >= 3
    assert agg["top_patient_alert_share"] is not None
    assert 0 < agg["top_patient_alert_share"] <= 1
    # research recordings never enter clinical aggregation
    before = core.patient_alert_summary(pid)["windows"]
    core.ingest(pid, load("A00004"), 300, environment="research",
                lead_config="lead_i")
    assert core.patient_alert_summary(pid)["windows"] == before
