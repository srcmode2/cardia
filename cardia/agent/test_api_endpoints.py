"""Acknowledge / referral-transition / audit-export endpoints, real trace."""
import numpy as np
from . import core

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))

def _client(monkeypatch):
    monkeypatch.setenv("CARDIA_API_KEYS",
                       "ik:ingest:worker,ck:clinician:dr,ak:admin:root,rk:readonly:ro")
    import importlib
    from agent import api
    monkeypatch.setattr(api, "KEYS", api.KEYS)
    importlib.reload(api)
    from fastapi.testclient import TestClient
    return TestClient(api.app)

def test_ack_referral_transition_audit_export_roles(monkeypatch):
    cl = _client(monkeypatch)
    pid = cl.post("/patients", json={"name": "EP", "age": 70,
                                     "consent_status": "granted"},
                  headers={"X-API-Key": "ik"}).json()["patient_id"]
    r = cl.post("/recordings", json={"patient_id": pid, "samples": AFIB, "fs": 300},
                headers={"X-API-Key": "ik"}).json()
    assert r["band"] == "high"
    q = cl.get("/queue", headers={"X-API-Key": "ck"}).json()
    tasks = q["queue"] if isinstance(q, dict) else q
    tid = tasks[0]["id"]
    assert cl.post(f"/tasks/{tid}/acknowledge",
                   headers={"X-API-Key": "ik"}).status_code == 403
    out = cl.post(f"/tasks/{tid}/acknowledge", headers={"X-API-Key": "ck"})
    assert out.status_code == 200 and out.json()["acknowledged_by"] == "dr"
    assert cl.post("/tasks/nope/acknowledge",
                   headers={"X-API-Key": "ck"}).status_code == 404
    # referral lifecycle through API
    cl.post(f"/recordings/{r['recording_id']}/decision",
            json={"label": "afib_confirmed"}, headers={"X-API-Key": "ck"})
    ref = cl.post("/referrals", json={"recording_id": r["recording_id"],
                                      "destination": "County cardiology"},
                  headers={"X-API-Key": "ck"})
    assert ref.status_code == 201, ref.text
    ref_id = ref.json().get("referral_id") or ref.json().get("id")
    bad = cl.post(f"/referrals/{ref_id}/transition", json={"state": "completed"},
                  headers={"X-API-Key": "ck"})
    assert bad.status_code == 422  # pending -> completed illegal
    ok = cl.post(f"/referrals/{ref_id}/transition", json={"state": "sent"},
                 headers={"X-API-Key": "ck"})
    assert ok.status_code == 200 and ok.json()["state"] == "sent"
    assert cl.post(f"/referrals/{ref_id}/transition", json={"state": "sent"},
                   headers={"X-API-Key": "ik"}).status_code == 403
    # audit export admin only
    assert cl.get("/programme/audit-export",
                  headers={"X-API-Key": "ck"}).status_code == 403
    assert cl.get("/programme/audit-export",
                  headers={"X-API-Key": "rk"}).status_code == 403
    out = cl.get("/programme/audit-export?limit=5", headers={"X-API-Key": "ak"})
    assert out.status_code == 200 and len(out.json()["rows"]) <= 5

def test_programme_ops_endpoints_roles(monkeypatch):
    cl = _client(monkeypatch)
    for path in ("/programme/referrals-overdue", "/programme/duplicates",
                 "/programme/sync-status"):
        assert cl.get(path, headers={"X-API-Key": "ck"}).status_code == 200, path
        assert cl.get(path, headers={"X-API-Key": "ik"}).status_code == 403, path
    out = cl.post("/programme/notifications/dispatch", headers={"X-API-Key": "ak"})
    assert out.status_code == 200  # honest no-provider result, nothing fake-sent
    assert cl.post("/programme/notifications/dispatch",
                   headers={"X-API-Key": "ck"}).status_code == 403

def test_readonly_programme_minimum_necessary(monkeypatch):
    cl = _client(monkeypatch)
    for path in ("/programme/unresolved", "/programme/duplicates",
                 "/programme/referrals-overdue",
                 "/programme/alert-aggregation", "/programme/integrity"):
        assert cl.get(path, headers={"X-API-Key": "rk"}).status_code == 403, path
        assert cl.get(path, headers={"X-API-Key": "ck"}).status_code == 200, path
    for path in ("/programme/facility", "/programme/disagreement",
                 "/programme/sync-status", "/stats"):
        assert cl.get(path, headers={"X-API-Key": "rk"}).status_code == 200, path
