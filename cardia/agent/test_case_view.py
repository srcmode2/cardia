"""Clinician case view: read-only, flag-gated, role and tenant checked, on real ECG records."""
import importlib
import numpy as np
from . import core

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
NORMAL = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",", skiprows=1))


def _client(monkeypatch, flag):
    monkeypatch.setenv("CARDIA_API_KEYS",
                       "ik:ingest:worker,ck:clinician:dr,ak:admin:root,"
                       "rk:readonly:ro,ck2:clinician:dr2:other")
    if flag:
        monkeypatch.setenv("CARDIA_CASE_VIEW", "1")
    else:
        monkeypatch.delenv("CARDIA_CASE_VIEW", raising=False)
    from agent import api
    importlib.reload(api)
    from fastapi.testclient import TestClient
    return TestClient(api.app)


def _ingest(cl, samples):
    pid = cl.post("/patients", json={"name": "CV", "age": 72, "sex": "F",
                                     "consent_status": "granted", "consent_version": "v1"},
                  headers={"X-API-Key": "ik"}).json()["patient_id"]
    r = cl.post("/recordings", json={"patient_id": pid, "samples": samples, "fs": 300},
                headers={"X-API-Key": "ik"}).json()
    return pid, r


def test_flag_off_is_not_found(monkeypatch):
    cl = _client(monkeypatch, flag=False)
    _, r = _ingest(cl, AFIB)
    assert cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck"}).status_code == 404


def test_afib_case_is_deterministic_display_only_and_verified(monkeypatch):
    cl = _client(monkeypatch, flag=True)
    _, r = _ingest(cl, AFIB)
    assert r["band"] == "high"
    before = core.db().execute("SELECT band, afib_score, hr, detail FROM recordings WHERE id=?",
                               (r["recording_id"],)).fetchone()
    out = cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck"})
    assert out.status_code == 200
    body = out.json()
    assert body["display_only"] is True and body["withheld"] is None
    assert body["recompute_check"]["performed"] and body["recompute_check"]["match"]
    reasoning = body["reasoning"]
    assert reasoning["band"] == "high"
    assert reasoning["diagnosis_made"] is False
    assert reasoning["treatment_ordered"] is False
    assert reasoning["clinician_decision_required"] is True
    for key in ("differential", "measured_features", "not_measured", "rhythm_flags"):
        assert key in reasoning
    # Deterministic: the same request gives the same answer.
    again = cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck"}).json()
    assert again == body
    # Read-only: band, score, heart rate and detail are unchanged.
    after = core.db().execute("SELECT band, afib_score, hr, detail FROM recordings WHERE id=?",
                              (r["recording_id"],)).fetchone()
    assert tuple(before) == tuple(after)


def test_normal_case_verifies_recomputed_heart_rate(monkeypatch):
    cl = _client(monkeypatch, flag=True)
    _, r = _ingest(cl, NORMAL)
    body = cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck"}).json()
    assert body["recompute_check"]["match"] is True
    assert body["reasoning"] is not None


def test_roles_and_tenant_are_enforced(monkeypatch):
    cl = _client(monkeypatch, flag=True)
    _, r = _ingest(cl, AFIB)
    assert cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ik"}).status_code == 403
    assert cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck2"}).status_code == 404
    assert cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ak"}).status_code == 200


def test_tampered_heart_rate_withholds_reasoning(monkeypatch):
    cl = _client(monkeypatch, flag=True)
    _, r = _ingest(cl, AFIB)
    c = core.db()
    c.execute("UPDATE recordings SET hr=? WHERE id=?", (r["heart_rate_bpm"] + 40.0, r["recording_id"]))
    c.commit()
    body = cl.get(f"/recordings/{r['recording_id']}/case", headers={"X-API-Key": "ck"}).json()
    assert body["reasoning"] is None
    assert body["recompute_check"]["match"] is False
    assert "integrity review" in body["withheld"]
