"""Existence-oracle + minimum-necessary regressions (2026-12-31):
cross-tenant IDs indistinguishable from unknown IDs, consent never
echoed, validation errors carry no input, readonly queue stripped,
/ready throttled. Real AFib trace only."""
import subprocess, sys, textwrap
import numpy as np
import pytest
from . import core, clinical

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))

def _err(fn):
    try:
        fn()
    except Exception as e:
        return type(e), str(e)
    raise AssertionError("expected exception")

def test_cross_tenant_indistinguishable_from_unknown():
    pid = core.add_patient("Oracle", 70, tenant_id="clinic-a",
                           consent_status="granted", consent_version="v1")
    r = clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinic-a")
    rid = r["recording_id"]
    core.clinician_decision(rid, "afib_confirmed", actor="dr_a")
    ref = clinical.create_referral(rid, "Cardiology", tenant_id="clinic-a")
    B = "clinic-b"
    cases = [
        (lambda: clinical.waveform_access(rid, "dr_b", "x", tenant_id=B),
         lambda: clinical.waveform_access("nope", "dr_b", "x", tenant_id=B)),
        (lambda: clinical.provenance(rid, tenant_id=B),
         lambda: clinical.provenance("nope", tenant_id=B)),
        (lambda: clinical.create_referral(rid, "Cardiology", tenant_id=B),
         lambda: clinical.create_referral("nope", "Cardiology", tenant_id=B)),
        (lambda: clinical.referral_transition(
            ref["referral_id"], "sent", "dr_b", tenant_id=B),
         lambda: clinical.referral_transition("nope", "sent", "dr_b",
                                              tenant_id=B)),
        (lambda: clinical.ingest_with_safety(pid, AFIB, 300, tenant_id=B),
         lambda: clinical.ingest_with_safety("nope", AFIB, 300, tenant_id=B)),
        (lambda: clinical.queue_notification(pid, "result_ready",
                                             tenant_id=B, clinic="C", ref="R"),
         lambda: clinical.queue_notification("nope", "result_ready",
                                             tenant_id=B, clinic="C", ref="R")),
    ]
    for cross, unknown in cases:
        assert _err(cross) == _err(unknown)
    # Attempts audited server-side under the owning tenant only.
    c = core.db()
    actions = {row[0] for row in c.execute(
        "SELECT action FROM audit WHERE tenant_id='clinic-a'")}
    assert {"waveform_access_denied", "provenance_access_denied",
            "referral_cross_tenant_denied",
            "referral_transition_cross_tenant_denied",
            "ingest_cross_tenant_denied",
            "notification_cross_tenant_denied"} <= actions
    leaked = c.execute(
        "SELECT COUNT(*) FROM audit WHERE tenant_id='clinic-b' "
        "AND action LIKE '%denied%'").fetchone()[0]
    assert leaked == 0

def test_queue_notification_tenant_before_consent_no_echo():
    pid = core.add_patient("Withdrawn", 70, tenant_id="clinic-a",
                           consent_status="granted", consent_version="v1")
    clinical.set_consent(pid, "withdrawn", None, "dr_a")
    # Cross-tenant: unknown patient, consent state never revealed.
    assert _err(lambda: clinical.queue_notification(
        pid, "result_ready", tenant_id="clinic-b", clinic="C", ref="R")) == \
        (ValueError, "unknown patient")
    # Same tenant: refused, but status value not echoed.
    t, msg = _err(lambda: clinical.queue_notification(
        pid, "result_ready", tenant_id="clinic-a", clinic="C", ref="R"))
    assert t is core.InputError and "withdrawn" not in msg \
        and "consent_status" not in msg

def test_api_oracle_validation_readonly_ready_throttle():
    code = textwrap.dedent("""
        import os, tempfile, json
        os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
        os.environ["CARDIA_API_KEYS"] = (
            "ia:ingest:wa:clinic-a,ib:ingest:wb:clinic-b,"
            "ca:clinician:dra:clinic-a,cb:clinician:drb:clinic-b,"
            "ra:readonly:ro:clinic-a")
        import numpy as np
        from fastapi.testclient import TestClient
        from agent.api import app
        c = TestClient(app, raise_server_exceptions=False)
        H = lambda k: {"X-API-Key": k}
        pid = c.post("/patients", headers=H("ia"), json={
            "name": "Secret Name", "age": 70, "consent_status": "granted",
            "consent_version": "v1"}).json()["patient_id"]
        sig = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",",
                              skiprows=1))
        rid = c.post("/recordings", headers=H("ia"), json={
            "patient_id": pid, "samples": sig, "fs": 300}
            ).json()["recording_id"]
        def same(a, b):
            assert (a.status_code, a.json()) == (b.status_code, b.json()), \\
                (a.status_code, a.text, b.status_code, b.text)
        same(c.get(f"/recordings/{rid}/waveform", headers=H("cb")),
             c.get("/recordings/nope/waveform", headers=H("cb")))
        same(c.get(f"/recordings/{rid}/provenance", headers=H("cb")),
             c.get("/recordings/nope/provenance", headers=H("cb")))
        same(c.post("/referrals", headers=H("cb"), json={
                 "recording_id": rid, "destination": "Cardiology"}),
             c.post("/referrals", headers=H("cb"), json={
                 "recording_id": "nope", "destination": "Cardiology"}))
        same(c.post("/recordings", headers=H("ib"), json={
                 "patient_id": pid, "samples": sig, "fs": 300}),
             c.post("/recordings", headers=H("ib"), json={
                 "patient_id": "nope", "samples": sig, "fs": 300}))
        # Validation errors: no input/ctx/url, secret not echoed
        r = c.post("/patients", headers=H("ia"), json={
            "name": "SECRETNAME" + "x" * 250, "age": "notanint"})
        assert r.status_code == 422, r.text
        assert "SECRETNAME" not in r.text and '"input"' not in r.text
        assert '"ctx"' not in r.text and '"url"' not in r.text
        for e in r.json()["detail"]:
            assert set(e) == {"loc", "msg", "type"}, e
        # Readonly queue: stripped; clinician queue: intact
        ro = c.get("/queue", headers=H("ra")).json()["queue"]
        assert ro
        for t in ro:
            for k in ("patient_name", "patient_id", "recording_id",
                      "detail", "acknowledged_by", "assigned_name",
                      "assigned_clinician_id"):
                assert k not in t, (k, t)
        assert "Secret Name" not in json.dumps(ro)
        cl = c.get("/queue", headers=H("ca")).json()["queue"]
        assert any(t.get("patient_id") == pid for t in cl)
        # /ready throttled per source
        codes = [c.get("/ready").status_code for _ in range(65)]
        assert codes[0] in (200, 503) and 429 in codes, codes
        print("ok")
    """)
    r = subprocess.run([sys.executable, "-c", code],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-1500:]
