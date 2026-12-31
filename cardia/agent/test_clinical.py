import os, tempfile
# DB isolation owned by conftest.py (per-test temp DB)
import pytest
from scipy.io import loadmat
from agent import core, clinical

def load(n): return loadmat(f"data/training2017/{n}.mat")["val"][0].astype(float).tolist()

@pytest.fixture()  # per-test: DB is isolated per test
def pid(): return core.add_patient("Safety Test", age=78, sex="F",
                                  risk={"hypertension": True, "prior_stroke": True}, consent_status="granted")

def test_urgent_symptom_not_suppressed_by_low_score(pid):
    r = clinical.ingest_with_safety(pid, load("A00001"), 300,
                                    symptoms={"chest_pain": True})
    assert r["band"] == "low" and r["urgent_escalation"] == ["chest_pain"]
    kinds = [t["kind"] for t in core.queue(limit=50)]
    assert "urgent_symptom_review" in kinds

def test_cross_tenant_denied(pid):
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(pid, load("A00001"), 300, tenant_id="other-clinic")

def test_consent_declined_blocks(pid):
    p2 = core.add_patient("Declined", age=70)
    clinical.set_consent(p2, "declined", "v1", "worker1")
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(p2, load("A00001"), 300)

def test_eligibility_unknowns():
    assert clinical.eligibility({"age": None})["eligible"] is None
    assert clinical.eligibility({"age": 70, "known_afib": 1})["eligible"] is False
    e = clinical.eligibility({"age": 70})
    assert e["eligible"] and "known_afib" in e["unknowns"]

def test_waveform_access_logged_and_tenant_checked(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    w = clinical.waveform_access(r["recording_id"], "dr_amina", "confirmation")
    assert len(w["samples"]) > 1000
    with pytest.raises(ValueError, match="unknown recording"):
        clinical.waveform_access(r["recording_id"], "dr_x", "x", tenant_id="other")

def test_programme_report_and_audit_export(pid):
    clinical.ingest_with_safety(pid, load("A00004"), 300, site="Clinic A")
    rep = clinical.programme_report()
    assert "unreadable_by_site" in rep and rep["states"]
    assert isinstance(clinical.audit_export(), list)

def test_bleeding_checklist_unknowns():
    out = clinical.bleeding_checklist({"prior_bleed": True})
    assert "renal_impairment" in out["unknown"]

def test_provenance_registry(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    p = clinical.provenance(r["recording_id"])
    assert p["model_version"] == core.MODEL_VERSION
    assert p["hashes_match_current_models"] is True
    assert (p["quality_threshold"], p["borderline_threshold"], p["high_threshold"]) == (0.05, 0.05, 0.15)
    assert len(p["input_sha256"]) == 64 and p["band"] == "high"
    with pytest.raises(ValueError, match="unknown recording"):
        clinical.provenance(r["recording_id"], tenant_id="other")

def test_unresolved_and_disagreement(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    u = clinical.unresolved_findings()
    assert any(x["recording_id"] == r["recording_id"] for x in u["unresolved"])
    core.clinician_decision(r["recording_id"], "not_afib", actor="dr_test", note="documented correction after review")
    d = clinical.disagreement_report()
    assert d["high_band_rejected_by_clinician"]["not_afib"] >= 1
    assert d["matrix"]["high"]["not_afib"] >= 1

def test_referral_lifecycle(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    with pytest.raises(core.InputError):
        clinical.create_referral(r["recording_id"], "County hospital cardiology")
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr_test")
    ref = clinical.create_referral(r["recording_id"], "County hospital cardiology")
    with pytest.raises(core.InputError):
        clinical.referral_transition(ref["referral_id"], "completed", "dr_test")
    for s in ("sent", "acknowledged", "appointment_booked", "attended", "completed"):
        out = clinical.referral_transition(ref["referral_id"], s, "dr_test")
    assert out["state"] == "completed" and len(out["history"]) == 6

def test_facility_metrics(pid):
    clinical.ingest_with_safety(pid, load("A00004"), 300, site="Clinic A")
    m = clinical.facility_metrics()
    assert m["by_site"] and all("coverage" in s for s in m["by_site"])
    assert "unresolved" in m

def test_audit_tenant_stamped(pid):
    r = clinical.ingest_with_safety(pid, load("A00001"), 300)
    c = core.db()
    rows = c.execute("SELECT tenant_id FROM audit WHERE entity=?", (r["recording_id"],)).fetchall()
    assert rows and all((x["tenant_id"] or "default") == "default" for x in rows)

def test_notification_outbox_honest(pid):
    n = clinical.queue_notification(pid, "result_ready", clinic="Clinic", ref="R1")
    assert n["state"] == "queued_no_provider"
    assert "afib" not in n["body"].lower()

def test_acquisition_taxonomy():
    assert clinical.classify_acquisition([0.1]*100, 300)["class"] == "incomplete"
    assert clinical.classify_acquisition([[0.1, 0.2]]*3000, 300)["class"] == "unsupported_format"
    assert clinical.classify_acquisition([0.0]*9000, 300)["class"] == "unreadable"
    assert clinical.classify_acquisition(load("A00001"), 300, "borderline")["class"] == "ambiguous"
    assert clinical.classify_acquisition(load("A00001"), 300, "low")["score_allowed"] is True

def test_integrity_verifier(pid):
    from agent import integrity
    clinical.ingest_with_safety(pid, load("A00001"), 300)
    v = integrity.verify()
    assert v["recordings"] >= 1 and v["provenance_coverage"] is not None
    assert not any(i["check"] == "unreadable_scored" for i in v["issues"])
    assert not any(i["check"] == "waveform_hash_mismatch" for i in v["issues"])

def test_acquisition_unknown_band_and_bool_samples_fail_safe():
    sig = load("A00001")
    for bad in (123, True, ["high"], {"x": 1}, b"high", "HIGH", "bogus", ""):
        r = clinical.classify_acquisition(sig, 300, bad)
        assert r["score_allowed"] is False and r["class"] == "ambiguous", bad
    held = clinical.classify_acquisition(sig, 300, "held")
    assert held["score_allowed"] is False and "governance hold" in held["action"]
    for band in (None, "low", "high"):
        assert clinical.classify_acquisition(sig, 300, band)["score_allowed"] is True
    bool_sig = clinical.classify_acquisition([True, False] * 2000, 300)
    assert bool_sig["class"] == "unsupported_format"
    assert bool_sig["score_allowed"] is False
