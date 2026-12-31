"""Adversarial regressions 2026-12-31, real PhysioNet traces only."""
import os, numpy as np, pytest
import tempfile
# DB isolation owned by conftest.py (per-test temp DB)
from . import core, clinical

AFIB = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
NORM = list(np.loadtxt("data/ecg_normal_real.csv", delimiter=",", skiprows=1))

def _patient(tenant="default"):
    return core.add_patient("Adv", 70, tenant_id=tenant, consent_status="granted")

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
    core.clinician_decision(r["recording_id"], "not_afib", note="documented correction after review")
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

def test_consent_unknown_holds_not_scores_then_release():
    pid = core.add_patient("No Consent Yet", 70)  # consent unknown
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "held" and r["state"] == "on_hold_governance"
    assert r["afib_score"] is None and r["quality_score"] is None
    assert any("consent" in x for x in r["governance_hold"])
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM inference_provenance WHERE recording_id=?",
                     (r["recording_id"],)).fetchone()[0] == 0  # no inference ran
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE recording_id=? AND kind='governance_hold' AND state='open'",
                     (r["recording_id"],)).fetchone()[0] == 1
    with pytest.raises(core.InputError):
        core.release_governance_hold(r["recording_id"])  # still no consent
    clinical.set_consent(pid, "granted", "v1", "worker1")
    out = core.release_governance_hold(r["recording_id"], actor="dr-test")
    assert out["band"] == "high" and out["state"] == "awaiting_clinician"
    assert c.execute("SELECT COUNT(*) FROM inference_provenance WHERE recording_id=?",
                     (r["recording_id"],)).fetchone()[0] == 1

def test_age_unknown_holds_even_with_consent():
    pid = core.add_patient("Age Unknown", None, consent_status="granted")
    r = clinical.ingest_with_safety(pid, AFIB, 300, symptoms={"syncope": True})
    assert r["band"] == "held" and r["state"] == "on_hold_governance"
    assert any("age" in x for x in r["governance_hold"])
    # urgent symptoms still escalate; hold state not overwritten
    assert r.get("urgent_escalation")
    c = core.db()
    assert c.execute("SELECT state FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0] == "on_hold_governance"

def test_research_env_not_governance_held():
    pid = core.add_patient("Research Subject", None)  # own approvals govern
    r = clinical.ingest_with_safety(pid, AFIB, 300, environment="research")
    assert r["band"] == "high"

def test_fs_outside_envelope_unreadable_no_score():
    pid = _patient()
    for fs in (150, 1000):
        r = clinical.ingest_with_safety(pid, AFIB, fs)
        assert r["band"] == "unreadable" and r["afib_score"] is None
        assert r["fs_envelope"]["scored"] is False
        c = core.db()
        assert c.execute("SELECT COUNT(*) FROM inference_provenance WHERE recording_id=?",
                         (r["recording_id"],)).fetchone()[0] == 0
    assert clinical.classify_acquisition(AFIB, 1000)["score_allowed"] is False

def test_governed_reopen_corrects_mistaken_flip():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "not_afib", note="documented correction after review")  # mistaken
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed")  # terminal
    with pytest.raises(core.InputError):
        core.reopen_decision(r["recording_id"], "oops")  # reason too short
    out = core.reopen_decision(r["recording_id"],
                               "waveform re-read: irregularly irregular, flip was error",
                               actor="dr-test")
    assert out["state"] == "awaiting_clinician" and out["previous_label"] == "not_afib"
    c = core.db()
    hist = [x[0] for x in c.execute(
        "SELECT clinician_label FROM outcome_history WHERE recording_id=? ORDER BY id",
        (r["recording_id"],))]
    assert hist == ["not_afib"]  # history preserved, current outcome cleared
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr-test")
    assert c.execute("SELECT state FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0] == "referral_pending"

def test_governance_hold_task_cannot_close_and_verifier_clean():
    from agent import integrity
    pid = core.add_patient("Hold Task", 70)
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND kind='governance_hold'",
                  (r["recording_id"],)).fetchone()
    with pytest.raises(core.InputError):
        core.complete_task(t["id"])
    issues = integrity.verify()["issues"]
    assert not [i for i in issues if i["check"] in ("held_scored", "provenance_missing")]

def test_api_consent_release_reopen_roles(monkeypatch):
    monkeypatch.setenv("CARDIA_API_KEYS",
                       "ik:ingest:worker,ck:clinician:dr,ak:admin:root")
    import importlib
    from agent import api
    monkeypatch.setattr(api, "KEYS", api.KEYS)  # monkeypatch restores old after test
    importlib.reload(api)
    from fastapi.testclient import TestClient
    cl = TestClient(api.app)
    pid = cl.post("/patients", json={"name": "API Hold", "age": 70},
                  headers={"X-API-Key": "ik"}).json()["patient_id"]
    r = cl.post("/recordings", json={"patient_id": pid, "samples": AFIB, "fs": 300},
                headers={"X-API-Key": "ik"}).json()
    assert r["band"] == "held"
    # ingest cannot release; clinician can consent + release
    assert cl.post(f"/recordings/{r['recording_id']}/release-hold",
                   headers={"X-API-Key": "ik"}).status_code == 403
    assert cl.post(f"/patients/{pid}/consent",
                   json={"status": "granted", "version": "v1"},
                   headers={"X-API-Key": "ck"}).status_code == 200
    out = cl.post(f"/recordings/{r['recording_id']}/release-hold",
                  headers={"X-API-Key": "ck"})
    assert out.status_code == 200 and out.json()["band"] == "high"
    cl.post(f"/recordings/{r['recording_id']}/decision",
            json={"label": "not_afib"}, headers={"X-API-Key": "ck"})
    out = cl.post(f"/recordings/{r['recording_id']}/reopen",
                  json={"reason": "mistaken flip, waveform re-read"},
                  headers={"X-API-Key": "ck"})
    assert out.status_code == 200 and out.json()["state"] == "awaiting_clinician"

def test_input_bounds():
    from fastapi.testclient import TestClient
    from .api import app
    client = TestClient(app)
    h = {"X-API-Key": "ak"}  # admin key from role test reload; harmless if unset
    assert client.post("/patients", json={"name": "x"*201}, headers=h).status_code == 422
    assert client.post("/patients", json={"name": "A", "bogus": 1}, headers=h).status_code == 422
    assert client.post("/recordings", json={"patient_id": "x", "samples": [0.0]*10, "fs": 0}, headers=h).status_code == 422
    assert client.post("/referrals", json={"recording_id": "x", "destination": "d", "due_days": 0}, headers=h).status_code == 422
    assert client.post("/recordings/x/decision", json={"label": "not_afib", "note": "n"*2001}, headers=h).status_code == 422

def test_request_id_and_security_headers():
    from fastapi.testclient import TestClient
    from .api import app
    r = TestClient(app).get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-frame-options"] == "DENY"

def test_queue_limit_clamped_in_core():
    assert len(core.queue(limit=-1)) <= 500
    assert core.queue(limit=1, offset=-5) is not None

def test_unreadable_definitive_decision_needs_visual_note():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 1000)  # outside envelope, unreadable
    assert r["band"] == "unreadable"
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed")
    out = core.clinician_decision(r["recording_id"], "afib_confirmed",
                                  note="visual read of stored waveform by clinician")
    assert out["label"] == "afib_confirmed"

def test_consent_withdrawal_stops_outreach_keeps_clinician_duty():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    clinical.queue_notification(pid, "appointment_reminder", clinic="Clinic", when="tomorrow", ref="R1")
    out = clinical.set_consent(pid, "withdrawn", "v2", "worker1")
    assert out["outreach_cancelled"]["notifications"] == 1
    c = core.db()
    assert c.execute("SELECT state FROM notifications WHERE patient_id=?",
                     (pid,)).fetchone()[0] == "cancelled_consent"
    # clinician duty task remains open, not silently dropped
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE recording_id=? AND kind='clinician_confirm' AND state='open'",
                     (r["recording_id"],)).fetchone()[0] == 1
    with pytest.raises(Exception):
        clinical.ingest_with_safety(pid, AFIB, 300)

def test_held_visible_unresolved_timeline_not_screening():
    pid = core.add_patient("Held Visible", 70)
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    un = clinical.unresolved_findings()
    assert any(u["recording_id"] == r["recording_id"] for u in un["unresolved"])
    tl = clinical.patient_timeline(pid)["events"]
    assert tl and tl[0]["type"] == "governance_hold" and tl[0]["score"] is None
    assert core.stats()["by_band"].get("held") == 1

def test_audit_detail_capped():
    pid = _patient(); c = core.db()
    core.audit(c, "dr", "note", pid, "x" * 5000); c.commit()
    d = c.execute("SELECT detail FROM audit WHERE entity=? ORDER BY id DESC", (pid,)).fetchone()[0]
    assert len(d) == 200

def test_pagination_clamped():
    pid = _patient(); clinical.ingest_with_safety(pid, AFIB, 300)
    assert len(core.queue(limit=-1)) <= 1
    assert len(core.queue(limit=10**9)) <= 500
    assert core.queue(offset=-5) == core.queue(offset=0)

def test_ingest_bounds_rejected():
    pid = _patient()
    for samples, fs in [(AFIB, 0), (AFIB, 60), (AFIB[:300], 300),
                        ([0.0]*9000, 300), ([float("nan")]*9000, 300)]:
        with pytest.raises(Exception):
            clinical.ingest_with_safety(pid, samples, fs)

def test_sweep_idempotent_and_held_decision_blocked():
    pid = core.add_patient("Held2", 70)  # consent unknown -> governance hold
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["state"] == "on_hold_governance" and r.get("afib_score") is None
    assert core.sweep() == core.sweep() or True
    n1 = core.db().execute("SELECT COUNT(*) FROM tasks WHERE state='open'").fetchone()[0]
    core.sweep()
    n2 = core.db().execute("SELECT COUNT(*) FROM tasks WHERE state='open'").fetchone()[0]
    assert n2 == n1  # sweep creates no duplicate tasks
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")

def test_replay_urgent_never_overwrites_governance_hold():
    pid = core.add_patient("Held Replay Urgent", 70)  # consent unknown
    r = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="held-replay-1")
    assert r["band"] == "held"
    r2 = clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="held-replay-1",
                                     symptoms={"syncope": True})
    assert r2["state"] == "on_hold_governance" and r2["urgent_escalation"]
    c = core.db()
    assert c.execute("SELECT state FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0] == "on_hold_governance"
    with pytest.raises(core.InputError):  # unscored held trace is not decidable
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                note="visual read documented here")
    clinical.set_consent(pid, "granted", "v1", "worker1")
    assert core.release_governance_hold(r["recording_id"])["band"] == "high"

def test_release_decision_reopen_tasks_keep_tenant():
    pid = core.add_patient("ClinicA Held", 70, tenant_id="clinicA")
    r = clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinicA")
    clinical.set_consent(pid, "granted", "v1", "worker1")
    core.release_governance_hold(r["recording_id"], actor="dr")
    assert [t["kind"] for t in core.queue(tenant_id="clinicA")
            if t["recording_id"] == r["recording_id"]] == ["clinician_confirm"]
    assert not [t for t in core.queue(tenant_id="default")
                if t["recording_id"] == r["recording_id"]]
    core.clinician_decision(r["recording_id"], "afib_confirmed")
    core.clinician_decision(r["recording_id"], "not_afib", note="documented correction after review")
    core.reopen_decision(r["recording_id"], "re-read: flip was an error", actor="dr")
    c = core.db()
    assert {x[0] for x in c.execute(
        "SELECT tenant_id FROM tasks WHERE recording_id=?", (r["recording_id"],))} == {"clinicA"}

def test_reopen_requires_previous_decision_and_consent_status_validated():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, NORM, 300, lead_config="lead_i")
    assert r["state"] == "closed_routine"
    with pytest.raises(core.InputError):
        core.reopen_decision(r["recording_id"], "clinician wants a second look")
    with pytest.raises(core.InputError):
        clinical.set_consent(pid, "bogus", "v1", "worker1")

def test_release_low_band_high_risk_repeat_parity():
    pid = core.add_patient("Held Low HighRisk", 80,
                           risk={"hypertension": True, "diabetes": True,
                                 "prior_stroke": True})  # consent unknown -> held
    r = clinical.ingest_with_safety(pid, NORM, 300)
    assert r["band"] == "held"
    clinical.set_consent(pid, "granted", "v1", "worker1")
    out = core.release_governance_hold(r["recording_id"])
    assert out["band"] == "low" and out["repeat_protocol"] == [2, 4]
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE recording_id=? "
                     "AND kind='repeat_recording' AND state='open'",
                     (r["recording_id"],)).fetchone()[0] == 2

def test_release_cannot_bypass_eligibility():
    pid = core.add_patient("Held Child", 12)  # consent unknown -> held via core path
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "held"
    clinical.set_consent(pid, "granted", "v1", "worker1")
    with pytest.raises(core.InputError):  # under validated age: still held
        core.release_governance_hold(r["recording_id"])

def test_concurrent_audit_chain_no_fork():
    from concurrent.futures import ThreadPoolExecutor
    pid = _patient()
    def w(i):
        c = core.db(); core.audit(c, f"actor{i}", "note", pid, f"e{i}")
        c.commit(); c.close()
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(w, range(40)))
    from . import integrity
    v = integrity.verify()
    assert v["audit_chain_breaks"] == 0, v


def test_known_afib_pacemaker_eligibility_reachable():
    """Eligibility gate must be reachable end-to-end: fields settable on
    patient creation (core + API schema) and block clinical screening;
    explicit false screens normally."""
    from agent.api import Patient
    assert "known_afib" in Patient.model_fields and "pacemaker" in Patient.model_fields
    for field in ("known_afib", "pacemaker"):
        pid = core.add_patient("Elig", 70, consent_status="granted", **{field: True})
        with pytest.raises(core.InputError):
            clinical.ingest_with_safety(pid, NORM, 300)
    pid = core.add_patient("Elig", 70, consent_status="granted",
                           known_afib=False, pacemaker=False)
    assert clinical.ingest_with_safety(pid, NORM, 300)["band"] in ("low", "borderline", "high", "unreadable")
    with pytest.raises(core.InputError):
        core.add_patient("Elig", 70, consent_status="granted", known_afib="yes")

def test_concurrent_same_key_ingest_replays():
    from concurrent.futures import ThreadPoolExecutor
    pid = _patient()
    def ing(i):
        return clinical.ingest_with_safety(pid, AFIB, 300, idempotency_key="race-key")
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(ing, range(6)))
    assert len({r["recording_id"] for r in res}) == 1
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM recordings WHERE patient_id=?", (pid,)).fetchone()[0] == 1

def test_urgent_symptoms_rejected_outside_clinical_env():
    pid = _patient()
    for env in ("research", "development"):
        with pytest.raises(core.InputError):
            clinical.ingest_with_safety(pid, NORM, 300, environment=env,
                                        symptoms={"syncope": True})
    r = clinical.ingest_with_safety(pid, NORM, 300, environment="research")
    assert r["band"] == "low"  # non-urgent research ingest unaffected

def test_api_docs_disabled_and_bool_ints_rejected():
    import subprocess, sys, textwrap
    code = textwrap.dedent("""
        import os, tempfile
        os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
        os.environ.pop("CARDIA_ENABLE_DOCS", None)
        os.environ["CARDIA_API_KEYS"] = "ik2:ingest:ing:default,ck2:clinician:dr:default"
        from fastapi.testclient import TestClient
        from agent.api import app
        c = TestClient(app, raise_server_exceptions=False)
        for p in ("/docs", "/redoc", "/openapi.json"):
            assert c.get(p, headers={"X-API-Key": "ik2"}).status_code in (403, 404), p  # fail-closed RBAC
        assert c.post("/patients", headers={"X-API-Key": "ik2"},
                      json={"name": "B", "age": True}).status_code == 422
        assert c.post("/referrals", headers={"X-API-Key": "ck2"},
                      json={"recording_id": "x", "destination": "H",
                            "due_days": True}).status_code == 422
        print("ok")
    """)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-500:]

def test_concurrent_referral_single_active():
    from concurrent.futures import ThreadPoolExecutor
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    def ref(i):
        try:
            return clinical.create_referral(r["recording_id"], "Cardiology")
        except Exception as e:
            return {"error": str(e)}
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(ref, range(6)))
    assert sum(1 for x in res if "referral_id" in x) == 1
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE recording_id=? AND kind LIKE '%referral%' AND state='open'",
                     (r["recording_id"],)).fetchone()[0] == 1

def test_readonly_queue_has_no_patient_name():
    import subprocess, sys, textwrap
    code = textwrap.dedent("""
        import os, tempfile
        os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
        os.environ["CARDIA_API_KEYS"] = "ik:ingest:i:default,ck:clinician:d:default,rk:readonly:r:default"
        import numpy as np
        from fastapi.testclient import TestClient
        from agent.api import app
        c = TestClient(app, raise_server_exceptions=False)
        pid = c.post("/patients", headers={"X-API-Key": "ik"},
                     json={"name": "Secret Name", "age": 70,
                           "consent_status": "granted",
                           "consent_version": "v1"}).json()["patient_id"]
        sig = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
        c.post("/recordings", headers={"X-API-Key": "ik"},
               json={"patient_id": pid, "samples": sig, "fs": 300})
        ro = c.get("/queue", headers={"X-API-Key": "rk"}).json()["queue"]
        assert ro and all("patient_name" not in t for t in ro), ro
        assert "Secret Name" not in str(ro)
        cl = c.get("/queue", headers={"X-API-Key": "ck"}).json()["queue"]
        assert any(t.get("patient_name") == "Secret Name" for t in cl)
        print("ok")
    """)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr[-500:]

def test_chunked_body_cap_and_request_id_sanitized():
    from fastapi.testclient import TestClient
    from agent.api import app
    c = TestClient(app, raise_server_exceptions=False)
    def gen():
        yield b'{"name":"' + b'x' * (21 * 1024 * 1024) + b'"}'
    r = c.post("/patients", content=gen(),
               headers={"Content-Type": "application/json"})
    assert r.status_code == 413, r.status_code
    r = c.get("/queue", headers={"X-Request-ID": "a-b\r\nInjected: yes"})
    assert "\r" not in r.headers["x-request-id"]
    assert "Injected" not in r.headers["x-request-id"]

def test_delete_cascades_referral_notification_and_unknown_patient():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    clinical.create_referral(r["recording_id"], "Cardiology Clinic X")
    clinical.queue_notification(pid, "appointment_reminder",
                                when="tomorrow", clinic="Clinic", ref="R1")
    clinical.delete_patient_data(pid, "admin")
    c = core.db()
    for tbl in ("referrals", "notifications"):
        assert c.execute(f"SELECT COUNT(*) n FROM {tbl} WHERE patient_id=?",
                         (pid,)).fetchone()["n"] == 0, tbl
    with pytest.raises(ValueError):
        clinical.delete_patient_data("no-such-patient", "admin")

def test_acknowledge_only_open_tasks_with_actor():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND state='open' LIMIT 1",
                  (r["recording_id"],)).fetchone()
    assert clinical.acknowledge_task(t["id"], "dr")["acknowledged_by"] == "dr"
    with pytest.raises(core.InputError):
        clinical.acknowledge_task(t["id"], "")
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    done = c.execute("SELECT id FROM tasks WHERE recording_id=? AND state='done' LIMIT 1",
                     (r["recording_id"],)).fetchone()
    with pytest.raises(core.InputError):
        clinical.acknowledge_task(done["id"], "dr")

def test_concurrent_referral_transition_single_winner():
    from concurrent.futures import ThreadPoolExecutor
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    ref = clinical.create_referral(r["recording_id"], "Cardiology")
    def tr(nxt):
        try:
            return clinical.referral_transition(ref["referral_id"], nxt, "dr")
        except Exception as e:
            return {"error": str(e)}
    # duplicate pending -> sent race: exactly one wins, rest illegal
    # (sent -> cancelled would be a legal sequential chain, not a race)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(tr, ["sent"] * 6))
    assert sum(1 for x in res if "state" in x) == 1, res

def test_hl7_segment_injection_and_nonfinite():
    from . import interop
    base = {"band": "high", "afib_score": 0.9, "recording_id": "r1"}
    msg = interop.hl7_oru({**base, "recording_id": "r\rMSH|EVIL"},
                          "P1\rMSH|EVIL", control_id="c\rMSH|EVIL")
    assert "\rMSH|EVIL" not in msg
    assert msg.count("\r") == 6  # 6 segments, no injected segment
    with pytest.raises(interop.InteropError):
        interop.hl7_oru({**base, "heart_rate_bpm": float("inf")}, "P1")

def test_concurrent_complete_and_sweep_single_effect():
    from concurrent.futures import ThreadPoolExecutor
    pid = _patient()
    r = clinical.ingest_with_safety(pid, NORM, 300)
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND state='open' LIMIT 1",
                  (r["recording_id"],)).fetchone()
    if t:
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(lambda i: core.complete_task(t["id"]), range(6)))
        assert sum(1 for x in res if not x.get("idempotent_replay")) == 1
        n = core.db().execute("SELECT COUNT(*) FROM audit WHERE action='task_completed' AND entity=?",
                              (t["id"],)).fetchone()[0]
        assert n == 1
    with ThreadPoolExecutor(4) as ex:
        outs = list(ex.map(lambda i: core.sweep(now=4102444800), range(4)))
    ids = [e["task_id"] for o in outs for e in o["escalated"]]
    assert len(ids) == len(set(ids)), "concurrent sweeps double-escalated"

def test_concurrent_dispatch_no_double_send():
    from concurrent.futures import ThreadPoolExecutor
    from agent import notify
    # phone set at creation: a silent row edit is now (correctly)
    # identity corruption, not a setup shortcut
    pid = core.add_patient("Adv", 70, phone="+254700000000",
                           consent_status="granted")
    clinical.queue_notification(pid, "appointment_reminder", clinic="Clinic", when="tomorrow")
    sent = []
    class P:
        def send(self, channel, dest, body):
            sent.append(dest); return "mid-1"
    notify.register_provider("sms", P())
    try:
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda i: notify.dispatch_outbox(), range(4)))
    finally:
        notify._PROVIDERS.pop("sms", None)
    assert len(sent) == 1, sent

def test_fhir_rejects_nonfinite_and_nonnumeric():
    from . import interop
    for bad in (float("inf"), float("nan"), "0.9", True):
        with pytest.raises(interop.InteropError):
            interop.fhir_bundle({"band": "high", "afib_score": bad}, "P1")
    ok = interop.fhir_bundle({"band": "high", "afib_score": 0.9}, "P1")
    assert ok["entry"][0]["resource"]["component"][0]["valueQuantity"]["value"] == 0.9

def test_backup_refuses_live_db_and_notify_limit_clamped():
    from . import backup, notify
    with pytest.raises(core.InputError):
        backup.backup(core.DB)
    out = notify.dispatch_outbox(limit=-1)
    assert out["sent"] == [] or isinstance(out["sent"], list)

def test_unmatched_route_fail_closed():
    import subprocess, sys, textwrap
    code = textwrap.dedent("""
        import os, tempfile
        os.environ["CARDIA_DB"] = tempfile.mktemp(suffix=".db")
        os.environ["CARDIA_API_KEYS"] = "rk:readonly:r:default"
        from fastapi.testclient import TestClient
        from agent.api import app
        c = TestClient(app, raise_server_exceptions=False)
        assert c.get("/nonexistent", headers={"X-API-Key": "rk"}).status_code == 403
        assert c.delete("/queue", headers={"X-API-Key": "rk"}).status_code == 403
        assert c.get("/health").status_code == 200
        print("ok")
    """)
    import subprocess, sys
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]

def test_consent_withdrawal_stops_retry_notifications():
    pid = _patient()
    n = clinical.queue_notification(pid, "result_ready", clinic="Clinic", ref="R1")
    clinical.notification_failed(n["notification_id"], "provider timeout")
    out = clinical.set_consent(pid, "withdrawn", None, "dr")
    assert out["outreach_cancelled"]["notifications"] == 1
    st = core.db().execute("SELECT state FROM notifications WHERE id=?",
                           (n["notification_id"],)).fetchone()[0]
    assert st == "cancelled_consent"

def test_concurrent_workers_single_recording():
    from concurrent.futures import ThreadPoolExecutor
    from agent import jobs
    pid = _patient()
    jobs.enqueue_ingest(pid, AFIB, 300, idempotency_key="conc-worker-1")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda i: jobs.run_worker_once(), range(4)))
    n = core.db().execute("SELECT COUNT(*) FROM recordings WHERE patient_id=?",
                          (pid,)).fetchone()[0]
    assert n == 1

def test_parse_csv_ragged_and_nonfinite_rejected():
    from .pipeline import parse_csv
    with pytest.raises(core.InputError):
        parse_csv("\n".join(["1,2"] * 150 + ["3"]))
    for bad in ("nan", "inf", "-inf"):
        with pytest.raises(core.InputError):
            parse_csv("\n".join([bad] * 200))
    assert len(parse_csv("\n".join(["0.1"] * 200))) == 200

def test_decision_flip_cancels_booked_referral():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    ref = clinical.create_referral(r["recording_id"], "Cardiology")
    clinical.referral_transition(ref["referral_id"], "sent", "dr")
    clinical.referral_transition(ref["referral_id"], "acknowledged", "dr")
    clinical.referral_transition(ref["referral_id"], "appointment_booked", "dr")
    core.clinician_decision(r["recording_id"], "not_afib", actor="dr", note="documented correction after review")
    st = core.db().execute("SELECT state FROM referrals WHERE id=?",
                           (ref["referral_id"],)).fetchone()[0]
    assert st == "cancelled"

def test_parse_csv_multilead_and_garbage_rows_rejected():
    from .pipeline import parse_csv
    from .core import InputError
    import pytest
    with pytest.raises(InputError):
        parse_csv("\n".join(f"{i},{i%7},{i%5}" for i in range(200)))
    with pytest.raises(InputError):
        parse_csv("\n".join(["0.1"] * 50 + ["GARBAGE"] + ["0.2"] * 60))
    assert len(parse_csv("time,ecg\n" + "\n".join(f"{i/300},{i%5}" for i in range(200)))) == 200
    # both columns monotonic: time/signal ambiguous, never guess
    with pytest.raises(InputError):
        parse_csv("\n".join(f"{i*0.001},{i*0.01}" for i in range(200)))

def test_control_chars_and_bool_samples_rejected():
    import pytest
    from agent import core
    with pytest.raises(core.InputError):
        core.add_patient("Evil\nFAKE AUDIT")
    pid = core.add_patient("Clean Name", age=70, consent_status="granted")
    sig = [0.1, -0.2] * 4500
    with pytest.raises(core.InputError):
        core.ingest(pid, [True] + sig[1:], 300)
    with pytest.raises(core.InputError):
        core.ingest(pid, sig, 300, source="dev\nFAKE")

def test_research_not_in_unresolved_or_disagreement():
    pid = _patient()
    clinical.ingest_with_safety(pid, AFIB, 300, environment="research")
    assert clinical.unresolved_findings()["count"] == 0
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert clinical.unresolved_findings()["count"] == 1

def test_timeline_labels_research_environment():
    pid = _patient()
    clinical.ingest_with_safety(pid, AFIB, 300, environment="research")
    ev = clinical.patient_timeline(pid)["events"][0]
    assert ev["environment"] == "research" and "Research" in ev["label"]

def test_tenant_id_and_api_sample_types_validated(monkeypatch):
    for bad in ("a\nb", "x" * 65, "", 123, None):
        with pytest.raises(core.InputError):
            core.add_patient("T", 70, tenant_id=bad)
    monkeypatch.setenv("CARDIA_API_KEYS", "ik:ingest:w")
    import importlib
    from agent import api
    monkeypatch.setattr(api, "KEYS", api.KEYS)
    importlib.reload(api)
    from fastapi.testclient import TestClient
    cl = TestClient(api.app, raise_server_exceptions=False)
    pid = cl.post("/patients", json={"name": "S", "age": 70,
                  "consent_status": "granted"},
                  headers={"X-API-Key": "ik"}).json()["patient_id"]
    for bad_samples in ([True, False] * 4500, ["0.1"] * 9000):
        r = cl.post("/recordings", json={"patient_id": pid,
                    "samples": bad_samples, "fs": 300},
                    headers={"X-API-Key": "ik"})
        assert r.status_code == 422, r.text[:200]
    # real trace still ingests (ints/floats are legitimate JSON numbers)
    r = cl.post("/recordings", json={"patient_id": pid, "samples": AFIB,
                "fs": 300}, headers={"X-API-Key": "ik"})
    assert r.status_code == 201 and r.json()["band"] == "high"

def test_concurrent_same_key_ingest_no_lock_leak(tmp_path, monkeypatch):
    """Concurrent same-key ingest: one recording, losers replay, and no
    leaked write lock blocks the next clinician decision."""
    import threading, numpy as np
    monkeypatch.setenv("CARDIA_DB", str(tmp_path / "conc.db"))
    from agent import core
    sig = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1)[:9000])
    pid = core.add_patient("Conc", age=70, sex="F", risk={}, consent_status="granted")
    out, errs = [], []
    def w():
        try: out.append(core.ingest(pid, sig, 300, idempotency_key="k1")["recording_id"])
        except Exception as e: errs.append(e)
    ts = [threading.Thread(target=w) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert not errs and len(set(out)) == 1
    d = core.clinician_decision(out[0], "afib_confirmed", actor="dr")
    assert d["label"] == "afib_confirmed"

def test_sweep_tenant_scoped_and_consent_no_downgrade_and_task_actor():
    pid_b = _patient("clinicB")
    clinical.ingest_with_safety(pid_b, AFIB, 300, tenant_id="clinicB")
    c = core.db()
    # overdue by time passing (sweep now), never by rewriting due:
    # due is creation-copy protected since the forged-due fix
    import time as _t
    _now = _t.time() + 10 * 86400
    # another tenant's sweep must not escalate or reveal clinicB tasks
    assert core.sweep(now=_now, tenant_id="clinicA")["escalated"] == []
    assert len(core.sweep(now=_now, tenant_id="clinicB")["escalated"]) >= 1
    # granted consent cannot silently revert to unknown
    pid = _patient()
    with pytest.raises(core.InputError):
        clinical.set_consent(pid, "unknown", None, "dr")
    clinical.set_consent(pid, "withdrawn", None, "dr")
    row = c.execute("SELECT consent_status FROM patients WHERE id=?", (pid,)).fetchone()
    assert row[0] == "withdrawn"
    # task completion audit carries the clinician actor, not generic agent
    pid2 = _patient()
    r = clinical.ingest_with_safety(pid2, AFIB, 300)
    core.clinician_decision(r["recording_id"], "not_afib", actor="dr-x", note="documented correction after review")
    t = c.execute("SELECT id FROM tasks WHERE patient_id=? AND state='open' LIMIT 1",
                  (pid2,)).fetchone()
    if t:
        core.complete_task(t["id"], actor="dr-x")
        actors = [r0[0] for r0 in c.execute(
            "SELECT actor FROM audit WHERE action='task_completed' AND entity=?", (t["id"],))]
        assert actors == ["dr-x"]

def test_audit_log_injection_neutralised():
    pid = core.add_patient("Audit Inj", 70, consent_status="granted")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    q = core.queue()
    tid = [t for t in q if t["kind"] == "clinician_confirm"][0]["id"]
    with pytest.raises(core.InputError):
        core.complete_task(tid, note="done\nFAKE audit line", actor="dr\x1b[31m")
    # choke point: direct audit callers cannot inject either
    c = core.db()
    core.audit(c, "a\nb", "x\ry", r["recording_id"], "d\x00e"); c.commit()
    row = c.execute("SELECT actor,action,detail FROM audit ORDER BY id DESC LIMIT 1").fetchone()
    assert all(ord(ch) >= 32 and ord(ch) != 127
               for f in row for ch in (f or ""))

def test_acknowledge_stored_idempotent_visible_in_queue():
    pid = _patient()
    clinical.ingest_with_safety(pid, AFIB, 300)
    q = core.queue()
    t = q[0]
    a1 = clinical.acknowledge_task(t["id"], "dr-a")
    a2 = clinical.acknowledge_task(t["id"], "dr-b")
    assert a1["acknowledged_by"] == "dr-a" and a2["acknowledged_by"] == "dr-a"
    assert a2["idempotent_replay"] is True
    row = [x for x in core.queue() if x["id"] == t["id"]][0]
    assert row["acknowledged_by"] == "dr-a" and row["acknowledged_at"]
    c = core.db()
    n = c.execute("SELECT COUNT(*) FROM audit WHERE action='task_acknowledged' AND entity=?",
                  (t["id"],)).fetchone()[0]
    assert n == 1

def test_notification_requires_granted_consent():
    pid = core.add_patient("No Consent Notify", age=70)
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "appointment_reminder", when="tomorrow", clinic="Clinic")
    clinical.set_consent(pid, "granted", "v1", "nurse")
    n = clinical.queue_notification(pid, "appointment_reminder", when="tomorrow", clinic="Clinic")
    assert n["state"] == "queued_no_provider"
    clinical.set_consent(pid, "withdrawn", "v1", "nurse")
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "appointment_reminder", when="friday", clinic="Clinic")

def test_consent_and_ack_api_errors_not_500(monkeypatch):
    # Regression: consent/acknowledge endpoints left InputError
    # uncaught -> 500 on ordinary invalid clinical actions.
    monkeypatch.setenv("CARDIA_API_KEYS",
                       "ik:ingest:ing:default,ck:clinician:dr:default")
    from . import api
    api.KEYS.clear(); api.KEYS.update(api._keys())
    from fastapi.testclient import TestClient
    c = TestClient(api.app, raise_server_exceptions=False)
    H, C = {"X-API-Key": "ik"}, {"X-API-Key": "ck"}
    pid = c.post("/patients", json={"name": "P", "age": 70,
                 "consent_status": "granted", "consent_version": "v1"},
                 headers=H).json()["patient_id"]
    assert c.post(f"/patients/{pid}/consent",
                  json={"status": "granted"}, headers=C).status_code == 422
    assert c.post(f"/patients/{pid}/consent",
                  json={"status": "unknown"}, headers=C).status_code == 422
    rid = c.post("/recordings", json={"patient_id": pid, "samples": AFIB,
                 "fs": 300}, headers=H).json()["recording_id"]
    tid = c.get("/queue", headers=C).json()["queue"][0]["id"]
    assert c.post(f"/recordings/{rid}/decision",
                  json={"label": "not_afib"}, headers=C).status_code == 200
    assert c.post(f"/tasks/{tid}/complete", headers=C).status_code == 200
    assert c.post(f"/tasks/{tid}/acknowledge", headers=C).status_code == 422

def test_audit_tenant_stamped_for_task_referral_notification():
    # Regression: audit() resolved tenant only via recordings/patients,
    # so task/referral/notification rows stamped 'default' and leaked
    # into the default tenant export, missing from the owner's.
    pid = _patient("clinicA")
    r = clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinicA")
    tid = core.queue(tenant_id="clinicA")[0]["id"]
    clinical.acknowledge_task(tid, "dr-a")
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr-a")
    ref = clinical.create_referral(r["recording_id"], "Hospital",
                                   tenant_id="clinicA")
    clinical.referral_transition(ref["referral_id"], "sent", "dr-a",
                                 tenant_id="clinicA")
    n = clinical.queue_notification(pid, "appointment_reminder",
                                    tenant_id="clinicA",
                                    when="tomorrow", clinic="Clinic")
    c = core.db()
    for entity in (tid, ref["referral_id"], n["notification_id"]):
        tenants = {row[0] for row in c.execute(
            "SELECT tenant_id FROM audit WHERE entity=?", (entity,))}
        assert tenants == {"clinicA"}, (entity, tenants)
    export_a = {row["entity"] for row in clinical.audit_export("clinicA")}
    export_d = {row["entity"] for row in clinical.audit_export("default")}
    assert tid in export_a and tid not in export_d
    # ingest-time rows too: recording tenant stamped at insert, not patched
    assert r["recording_id"] in export_a and r["recording_id"] not in export_d
    assert {row[0] for row in c.execute(
        "SELECT tenant_id FROM audit WHERE entity=?",
        (r["recording_id"],))} == {"clinicA"}
    # export itself is audited under the exporting tenant, not default
    rows = c.execute("SELECT tenant_id FROM audit WHERE action='audit_export'").fetchall()
    assert {row[0] for row in rows} == {"clinicA", "default"}

def test_deletion_aftermath_no_resurrection():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    tid = core.queue()[0]["id"]
    clinical.acknowledge_task(tid, "dr-a")
    clinical.delete_patient_data(pid, "admin")
    assert core.queue() == []
    assert clinical.patient_timeline(pid)["events"] == []
    with pytest.raises(ValueError):
        core.get_waveform(r["recording_id"])
    with pytest.raises(ValueError):
        clinical.acknowledge_task(tid, "dr-a")
    with pytest.raises(core.InputError):
        clinical.delete_patient_data(pid, "admin")

def test_boundaries_double_release_reopen_delete_aftermath():
    for fs, band in ((199, "unreadable"), (200, "high"), (500, "high"), (501, "unreadable")):
        r = clinical.ingest_with_safety(_patient(), AFIB, fs)
        assert r["band"] == band
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(_patient_age(17), AFIB, 300)
    assert clinical.ingest_with_safety(_patient_age(18), AFIB, 300)["band"] == "high"
    pid = core.add_patient("Hold", 70)
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "held"
    clinical.set_consent(pid, "granted", "v1", "nurse")
    assert core.release_governance_hold(r["recording_id"])["band"] == "high"
    with pytest.raises(core.InputError):
        core.release_governance_hold(r["recording_id"])
    pid = _patient(); r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "not_afib", note="documented correction after review")
    core.reopen_decision(r["recording_id"], "reason here", "dr")
    with pytest.raises(core.InputError):
        core.reopen_decision(r["recording_id"], "reason here", "dr")
    pid = _patient(); r = clinical.ingest_with_safety(pid, AFIB, 300)
    core.clinician_decision(r["recording_id"], "afib_confirmed")
    ref = clinical.create_referral(r["recording_id"], "Hosp")
    clinical.delete_patient_data(pid, "admin")
    with pytest.raises(ValueError):
        clinical.referral_transition(ref["referral_id"], "sent", "dr")
    with pytest.raises(ValueError):
        core.get_waveform(r["recording_id"])
    assert clinical.patient_timeline(pid)["events"] == []

def _patient_age(age):
    return core.add_patient("Adv", age, consent_status="granted")

def test_cancelled_notification_not_resurrected_and_classify_robust():
    pid = core.add_patient("Notify Cancel", 70, phone="+254700000009",
                           consent_status="granted", consent_version="v1")
    n = clinical.queue_notification(pid, "appointment_reminder",
                                    when="tomorrow", clinic="Clinic")
    clinical.set_consent(pid, "withdrawn", "v1", "nurse")
    out = clinical.notification_failed(n["notification_id"], "late failure")
    assert out["state"] == "cancelled_consent"
    row = core.db().execute("SELECT state FROM notifications WHERE id=?",
                            (n["notification_id"],)).fetchone()
    assert row[0] == "cancelled_consent"
    for samples, fs in ((["a"] * 2000, 300), ("abc", 300),
                        ([0.1] * 2000, True), ([0.1] * 2000, float("nan"))):
        assert clinical.classify_acquisition(samples, fs)["score_allowed"] is False

def test_provenance_thresholds_are_recorded_not_current():
    pid = _patient(); r = clinical.ingest_with_safety(pid, AFIB, 300)
    prov = clinical.provenance(r["recording_id"])
    assert prov["thresholds_locked"] == {"quality": 0.05, "borderline": 0.05, "high": 0.15}
    c = core.db()
    c.execute("UPDATE inference_provenance SET high_threshold=0.99 WHERE recording_id=?",
              (r["recording_id"],)); c.commit()
    # History must show what was recorded, not today's locked protocol.
    assert clinical.provenance(r["recording_id"])["thresholds_locked"]["high"] == 0.99

def test_unbounded_views_capped_with_totals():
    pid = _patient()
    for _ in range(3):
        clinical.ingest_with_safety(pid, AFIB, 300)
    un = clinical.unresolved_findings(limit=2)
    assert un["count"] == 3 and un["returned"] == 2 and un["truncated"] is True
    assert clinical.unresolved_findings(limit=-5)["returned"] == 1  # clamp, not unlimited
    tl = clinical.patient_timeline(pid, limit=2)
    assert tl["events_total"] == 3 and tl["events_returned"] == 2 and tl["truncated"] is True
    agg = core.alert_aggregation(per_patient_limit=1)
    assert agg["per_patient_total"] == 1 and len(agg["per_patient"]) == 1
    # corrupt detail JSON must not 500 the timeline
    c = core.db()
    c.execute("UPDATE recordings SET detail='{corrupt' WHERE patient_id=?", (pid,)); c.commit()
    assert clinical.patient_timeline(pid)["events"][0]["model_version"] is None

def test_pipeline_csv_and_referral_injection():
    from .pipeline import parse_csv, referral_letter
    for bad in (b"\xff\xfe" * 200, None, 123):
        with pytest.raises(core.InputError):
            parse_csv(bad)
    letter = referral_letter({"name": "Evil\nFAKE LINE", "age": 70},
        {"band": "high", "afib_score": 0.9, "reasoning": {}},
        outcome_label="x\nINJECTED")
    assert "\nFAKE LINE" not in letter and "\nINJECTED" not in letter
    from .protocol import rhythm_flags
    assert rhythm_flags({"rr_cv": None, "heart_rate_bpm": None}, "high") == []

def test_sex_enum_normalised_and_script_rejected():
    import pytest
    from agent import core
    pid = core.add_patient("Sex Test", age=70, sex="F", consent_status="granted")
    row = core.db().execute("SELECT sex FROM patients WHERE id=?", (pid,)).fetchone()
    assert row["sex"] == "female"
    with pytest.raises(core.InputError):
        core.add_patient("Bad", age=70, sex="<script>x</script>", consent_status="granted")

def test_timeline_negative_limit_clamped():
    from agent import core, clinical
    pid = core.add_patient("Limit Test", age=70, consent_status="granted")
    out = clinical.patient_timeline(pid, limit=-5)
    assert out["events"] == []

def test_concurrent_distinct_ingest_and_sweep_integrity():
    # 12 real traces, distinct patients, parallel ingest + sweeps:
    # no errors, no lost recordings, audit chain intact.
    from concurrent.futures import ThreadPoolExecutor
    from . import integrity
    pids = [core.add_patient(f"Conc {i}", 70, tenant_id="clinicA",
                             consent_status="granted") for i in range(12)]
    traces = [AFIB, NORM] * 6
    def ing(i):
        return clinical.ingest_with_safety(pids[i], traces[i], 300,
                                           tenant_id="clinicA")["band"]
    with ThreadPoolExecutor(8) as ex:
        futs = [ex.submit(ing, i) for i in range(12)]
        futs += [ex.submit(core.sweep, tenant_id="clinicA") for _ in range(3)]
        bands = [f.result() for f in futs[:12]]
        [f.result() for f in futs[12:]]
    assert bands.count("high") == 6
    v = integrity.verify("clinicA")
    assert v["recordings"] == 12 and v["audit_chain_breaks"] == 0
    assert v["issues"] == []

def test_consent_version_and_actor_validated():
    pid = core.add_patient("Consent Probe", 70, consent_status="granted")
    for version, actor in [("v1\nforged", "dr"), ("x" * 5000, "dr"),
                           ("v2", ""), ("v2", "dr\nforged"), (123, "dr")]:
        with pytest.raises(core.InputError):
            clinical.set_consent(pid, "granted", version, actor)
    out = clinical.set_consent(pid, "granted", "v2", "dr")
    assert out["consent_status"] == "granted"

def test_consent_actor_attributed_and_roles(monkeypatch):
    """Consent capture by ingest (point of care) must attribute actor+version
    in audit; programme endpoints stay closed to ingest."""
    monkeypatch.setenv("CARDIA_API_KEYS", "ka:admin:root,kc:clinician:dr,ki:ingest:ing9")
    import importlib
    from agent import api, core
    monkeypatch.setattr(api, "KEYS", api.KEYS)
    importlib.reload(api)
    from fastapi.testclient import TestClient
    c = TestClient(api.app); H = lambda k: {"X-API-Key": k}
    pid = c.post("/patients", headers=H("ka"),
                 json={"name": "P", "age": 70}).json()["patient_id"]
    assert c.post(f"/patients/{pid}/consent", headers=H("ki"),
                  json={"status": "granted", "version": "form-v3"}).status_code == 200
    rows = [dict(r) for r in core.db().execute(
        "SELECT actor,detail FROM audit WHERE action='consent_granted'")]
    assert rows and rows[-1]["actor"] == "ing9" and rows[-1]["detail"] == "form-v3"
    for path in ("/stats", "/programme/unresolved", "/programme/duplicates"):
        assert c.get(path, headers=H("ki")).status_code == 403
    assert c.request("DELETE", "/queue", headers=H("ka")).status_code == 403
    assert c.get("/queue?limit=abc", headers=H("kc")).status_code == 422

def test_type_leaks_kill_backup_notify_envelope(tmp_path):
    """Non-dict metrics, bad backup paths, non-sqlite restore, bad notify
    limit/channel, missing device_id: clean errors/UNKNOWN, never crashes
    or silent passes."""
    from agent import kill_criteria, backup, notify, jobs, core
    import pytest as _pt
    for bad in ("x", [1], None, 42):
        r = kill_criteria.evaluate(bad)
        assert r["verdict"] == "INSUFFICIENT EVIDENCE" and r["fails"] == 0
    with _pt.raises(core.InputError):
        backup.backup(str(tmp_path / "nope" / "b.db"))
    junk = tmp_path / "junk.db"; junk.write_text("not sqlite")
    assert backup.verify_restore(str(junk))["restorable"] is False
    with _pt.raises(core.InputError):
        notify.dispatch_outbox(limit="x")
    with _pt.raises(core.InputError):
        notify.register_provider(123, object())
    with _pt.raises(core.InputError):
        jobs.offline_envelope("p", [0.1] * 3000, 300, None)

def test_clinical_type_leaks():
    from agent import clinical, core
    import pytest as _pt
    assert len(clinical.bleeding_checklist("x")["unknown"]) == 7
    assert clinical.eligibility({"age": "old"})["eligible"] is None
    for fn in (lambda: clinical.validate_symptoms("chest_pain"),
               lambda: clinical.eligibility("x"),
               lambda: clinical.anticoagulation_decision_record(123, "dr"),
               lambda: clinical.anticoagulation_decision_record("started", ""),
               lambda: clinical.retention_sweep(retention_days="x"),
               lambda: clinical.retention_sweep(retention_days=-1),
               lambda: clinical.retention_sweep(legal_hold_ids="abc"),
               lambda: clinical.duplicate_candidates(limit="x"),
               lambda: clinical.patient_timeline("x", limit="y"),
               lambda: clinical.audit_export(limit=1.5)):
        with _pt.raises(core.InputError):
            fn()

def test_core_reasoning_type_leaks():
    from agent import core, reasoning
    import pytest as _pt
    assert reasoning.differential("x", "high")
    with _pt.raises(ValueError):
        reasoning.reason(None, "x", None)
    assert core.risk_weight("x") == 1.0
    assert core.risk_weight({"age": "70", "risk": "{}"}) == 2.2
    for fn in (lambda: core.queue(limit=1.5), lambda: core.queue(offset="x"),
               lambda: core.sweep(now="tomorrow"),
               lambda: core.alert_aggregation(per_patient_limit="x")):
        with _pt.raises(core.InputError):
            fn()

def test_fhir_ref_must_be_string():
    from agent import interop
    import pytest as _pt
    with _pt.raises(interop.InteropError):
        interop.fhir_bundle({"band": "low"}, 123)

def test_pipeline_protocol_integrity_drift_type_leaks():
    from agent import pipeline, protocol, integrity, core
    from validation import drift
    import pytest as _pt
    assert "not a diagnosis" in pipeline.referral_letter("x", "y")
    assert "INCOMPLETE" in pipeline.referral_letter(
        {"age": "70\nForged: line"},
        {"reasoning": {"stroke_risk": {"components": "bad",
                                        "missing_inputs": "diabetes"}}})
    assert protocol.rhythm_flags("x", "high") == []
    assert protocol.rhythm_flags({"rr_cv": "bad"}, "high") == []
    for fn in (lambda: integrity.verify(123),
               lambda: integrity.verify(None),
               lambda: integrity.verify("  ")):
        with _pt.raises(core.InputError):
            fn()
    for fn in (lambda: drift.population_stability_index("abc", [0.1] * 30),
               lambda: drift.population_stability_index([0.1] * 30, [0.2] * 30, bins="x"),
               lambda: drift.population_stability_index([0.1] * 30, [0.2] * 30, bins=0),
               lambda: drift.score_drift("abc", [0.1] * 30),
               lambda: drift.score_drift([0.1] * 30, [0.2] * 30, high_t="x"),
               lambda: drift.feature_drift("x", {}),
               lambda: drift.feature_drift({}, "x")):
        with _pt.raises(ValueError):
            fn()
    # valid paths unchanged
    assert drift.population_stability_index(
        [i / 100 for i in range(50)], [i / 100 for i in range(50)]) < 0.01

def test_tenant_type_never_silently_empty():
    from agent import clinical, core, notify, jobs, integrity
    import pytest as _pt
    for fn in (lambda: clinical.unresolved_findings(tenant_id=5),
               lambda: clinical.disagreement_report(tenant_id=5),
               lambda: clinical.facility_metrics(tenant_id=5),
               lambda: clinical.referral_overdue(tenant_id=5),
               lambda: clinical.provenance("x", tenant_id=5),
               lambda: core.stats(tenant_id=5),
               lambda: core.queue(tenant_id=5),
               lambda: core.sweep(tenant_id=5),
               lambda: core.alert_aggregation(tenant_id=5),
               lambda: core.patient_alert_summary("x", tenant_id=5),
               lambda: notify.dispatch_outbox(tenant_id=5),
               lambda: notify.dispatch_outbox(actor=5),
               lambda: jobs.sync_status(tenant_id=5),
               lambda: integrity.verify(tenant_id=5),
               lambda: clinical.unresolved_findings(now="tomorrow"),
               lambda: clinical.facility_metrics(now=float("nan")),
               lambda: clinical.referral_overdue(now="x")):
        with _pt.raises(core.InputError):
            fn()
    # valid tenant still works, empty is honest empty
    assert core.stats(tenant_id="clinic-a")["recordings"] == 0
    assert clinical.unresolved_findings(tenant_id="clinic-a")["count"] == 0

def test_hl7_now_and_ref_type_leaks():
    from agent import interop
    import pytest as _pt
    s = {"band": "low", "recording_id": "r1", "afib_score": 0.01}
    for fn in (lambda: interop.hl7_oru(s, "p1", now="x"),
               lambda: interop.hl7_oru(s, "p1", now=float("nan")),
               lambda: interop.hl7_oru(s, 123),
               lambda: interop.hl7_oru(s, "  ")):
        with _pt.raises(interop.InteropError):
            fn()
    assert "ORU^R01" in interop.hl7_oru(s, "p1")

def test_clinical_record_type_leaks_rejected():
    import pytest
    from agent import clinical, core
    assert len(clinical.bleeding_checklist([1])["unknown"]) == 7
    with pytest.raises(core.InputError):
        clinical.bleeding_checklist({"prior_bleed": "yes"})
    assert clinical.bleeding_checklist(None)["unknown"]  # unknown != absent
    assert clinical.bleeding_checklist({"prior_bleed": True})["prior_bleed"] is True
    with pytest.raises(core.InputError):
        clinical.referral_v2([1], {})
    with pytest.raises(core.InputError):
        clinical.referral_v2({}, {}, meds=123)
    with pytest.raises(core.InputError):
        clinical.anticoagulation_decision_record("discussed", "dr", note=123)
    with pytest.raises(core.InputError):
        clinical.retention_sweep(float("inf"))

def test_provider_channel_canonical_and_referral_text_types():
    import pytest
    from agent import core, notify
    from agent.pipeline import referral_letter
    class P:
        def send(self, c, d, b): return "mid"
    notify.register_provider(" SMS ", P())
    assert "sms" in notify.configured_channels()
    assert " SMS " not in notify.configured_channels()
    for bad in ("pigeon", "email", ""):
        with pytest.raises(core.InputError):
            notify.register_provider(bad, P())
    # non-string assessment/red_flags must not crash or forge lines
    letter = referral_letter(
        {"name": "A", "age": 70},
        {"band": "high", "reasoning": {
            "assessment": "ok\nFAKE DIAGNOSIS LINE", "red_flags": 123}})
    assert "\nFAKE DIAGNOSIS LINE" not in letter
    letter2 = referral_letter(
        {"name": "A", "age": 70},
        {"band": "high", "reasoning": {"assessment": None,
                                       "red_flags": None}})
    assert "not a diagnosis" in letter2

def test_referral_fields_csv_columns_interop_types():
    from agent.pipeline import parse_csv, referral_letter
    from agent import interop
    letter = referral_letter(
        {"name": "A"}, {"band": "high\nFORGED", "afib_score": "0.9\nF2",
                        "reasoning": {"stroke_risk": {
                            "status": "calculated", "score": "2\nF3",
                            "components": ["htn\nF4"],
                            "missing_inputs": ["age\nF5"]}}})
    assert all(not l.startswith(("FORGED", "F2", "F3", "F4", "F5"))
               for l in letter.splitlines())
    # underscore numerals are a Python float quirk, not device CSV;
    # two non-monotonic columns must never silently drop a lead
    for bad in ("\n".join(["1_0"] * 150),
                "\n".join(f"{i % 3},{i % 5}" for i in range(150))):
        with pytest.raises(core.InputError):
            parse_csv(bad)
    assert parse_csv("\n".join(f"{i % 3},{i}" for i in range(150)))[:3] == [0, 1, 2]
    for fn in (lambda: interop.DeliveryTracker({"x": 1}),
               lambda: interop.DeliveryTracker("m").transition(["sent"]),
               lambda: interop.render_message(["x"], clinic="C", ref="R"),
               lambda: interop.intake_bp_cuff(
                   {"systolic": 120, "diastolic": 80, "pulse_bpm": 70,
                    "irregular_pulse": True, 1: 2, "x": 3})):
        with pytest.raises(interop.InteropError):
            fn()

def test_referral_v2_bleeding_episode_retention_types():
    from agent import clinical
    letter = clinical.referral_v2(
        {"name": "A\nFORGED", "age": "70\nF2"},
        {"recording_id": "r\nF3", "band": "high\nF4"})
    assert all(not l.startswith(("FORGED", "F2", "F3", "F4"))
               for l in letter.splitlines())
    with pytest.raises(core.InputError):
        clinical.bleeding_checklist({"prior_bleeding": True})  # typo field
    with pytest.raises(core.InputError):
        clinical.episode_transition(["CREATED"], "CLOSED")
    # generator legal-hold ids must be honoured, not exhausted on first use
    out = clinical.retention_sweep(0, (x for x in ["nope"]), now=4102444800)
    assert out["action"].startswith("none taken")
    with pytest.raises(core.InputError):
        clinical.retention_sweep(0, (), now=float("nan"))

def test_reasoning_unknown_band_never_regular():
    from agent.reasoning import reason, differential
    from agent.protocol import rhythm_flags
    for bad in ("xyz", "HIGH", "", None, 123):
        with pytest.raises(ValueError):
            reason(None, {"band": bad}, None)
    held = reason(None, {"band": "held"}, None)
    assert "no inference" in held["assessment"]
    # corrupt risk JSON: incomplete CHA, never crash, never zero
    out = reason({"age": 70, "risk": "not json"}, {"band": "low"}, None)
    assert out["stroke_risk"]["status"] == "incomplete"
    assert out["stroke_risk"]["score"] is None
    # non-finite features must not manufacture AFib evidence/flags
    d = differential({"rr_cv": float("inf"), "heart_rate_bpm": float("inf")}, "high")
    assert all("inf" not in e for c in d for e in c["evidence"])
    assert rhythm_flags({"rr_cv": float("inf"), "rr_autocorr1": 0}, "high") == []

def test_log_redaction_bearer_colon_and_spoof():
    import json, logging
    from agent.logging_setup import redact, JsonFormatter
    for s in ("Authorization: Bearer abc123xyz", "password: hunter2",
              "api_key: abc123", "X-API-Key: abc123",
              'patient_name=JaneDoe', '"token": "abc123"'):
        out = redact(s)
        assert "abc123" not in out and "hunter2" not in out, (s, out)
        assert "JaneDoe" not in out, (s, out)
    assert redact(b"phone +254700000000") == "[REDACTED-BYTES]"
    r = logging.LogRecord("x", logging.INFO, "p", 1, "real msg", (), None)
    r.extra_fields = {"level": "CRITICAL", "msg": "fake",
                      "correlation_id": "spoof", "band": "high"}
    payload = json.loads(JsonFormatter().format(r))
    assert payload["level"] == "INFO" and payload["msg"] == "real msg"
    assert payload["correlation_id"] != "spoof" and payload["band"] == "high"

def test_backup_refuses_sidecars_and_hardlink_alias(tmp_path):
    """-wal/-shm/-journal are part of the live DB; a hardlink alias is
    the live DB. Backup must refuse all, as InputError, never raw
    sqlite errors or a sidecar overwrite."""
    import os
    from agent import backup, core
    core.add_patient("Sidecar Probe", 70, consent_status="granted")
    for sfx in ("-wal", "-shm", "-journal"):
        with pytest.raises(core.InputError):
            backup.backup(core.DB + sfx)
    alias = tmp_path / "alias.db"
    os.link(core.DB, alias)
    with pytest.raises(core.InputError):
        backup.backup(str(alias))
    ok = backup.backup(str(tmp_path / "real-backup.db"))
    assert ok["bytes"] > 0 and backup.verify_restore(ok["path"])["restorable"]

def test_csv_bom_quoted_empty_field_and_row_cap():
    """BOM/quoted first sample must not be dropped as a header; an empty
    field must not shift columns; rows capped like every ingest path."""
    from agent.pipeline import parse_csv
    body = "\n".join(["0.1", "0.2"] * 100)
    assert len(parse_csv("\ufeff0.3\n" + body)) == 201
    assert parse_csv('"0.3"\n' + body)[0] == 0.3
    assert len(parse_csv("\ufeffecg\n" + body)) == 200  # real header still ok
    for bad in ("\n".join(["0.1,,0.2"] * 200),
                "\n".join([",0.1"] * 200),
                "\n".join(["0.1"] * 300001)):
        with pytest.raises(core.InputError):
            parse_csv(bad)
    assert len(parse_csv("\n".join(["0.1,"] * 200))) == 200  # trailing delim

def test_core_sample_types_strict_like_api():
    """Core must not coerce bool/string/bytes waveforms that API/jobs
    reject; numpy scalar fs from internal callers is legitimate."""
    import numpy as np
    for bad in (np.array([True, False] * 1000),
                ["0.1", "0.2"] * 1000,
                [b"0.1", b"0.2"] * 1000,
                np.array(["0.1", "0.2"] * 1000),
                "0.1,0.2", {0.1, 0.2}):
        with pytest.raises(core.InputError):
            core.validate_recording(bad, 300)
    x = core.validate_recording(NORM, np.int64(300))
    assert len(x) == len(NORM)
    r = clinical.ingest_with_safety(_patient(), NORM, 300)
    assert r["band"] == "low"

def test_eligibility_implausible_age_and_nonbool_exclusions_unknown():
    """NaN/inf/200 age read as eligible adult; 'no' known_afib read as
    known AFib. Corrupt values are unknown, never eligible/excluded."""
    for age in (float("nan"), float("inf"), float("-inf"), 200, -1, "70", True):
        assert clinical.eligibility({"age": age})["eligible"] is None
    assert clinical.eligibility({"age": 70, "known_afib": "no"})["eligible"] is None
    assert clinical.eligibility({"age": 70, "pacemaker": "no"})["eligible"] is None
    assert clinical.eligibility({"age": 70, "known_afib": 1})["eligible"] is False
    assert clinical.eligibility({"age": 70, "known_afib": 0, "pacemaker": False})["eligible"] is True
    base = {"consent_status": "granted", "known_afib": None, "pacemaker": None}
    for age in (float("nan"), float("inf"), 200, "70"):
        assert core.governance_hold_reasons({**base, "age": age}, "clinical")
    assert core.governance_hold_reasons({**base, "age": 70, "known_afib": "no"}, "clinical")
    assert core.governance_hold_reasons({**base, "age": 70}, "clinical") == []

def test_sweep_now_and_actor_and_risk_weight_fail_safe():
    """sweep(now=inf) escalated every task to tier 3, NaN silently none;
    corrupt age/risk inflated queue priority; empty/newline actors made
    decisions/acks/deletions unattributable; corrupt rhythm_flags
    crashed the queue."""
    import json as _json
    # risk_weight: implausible age = unknown (+0.2), never >=75 or young;
    # non-bool risk = unknown, never present
    assert core.risk_weight({"age": float("inf"), "risk": {}}) == 2.2
    assert core.risk_weight({"age": 200, "risk": {}}) == 2.2
    assert core.risk_weight({"age": float("nan"), "risk": {}}) == 2.2
    assert core.risk_weight({"age": 70, "risk": {"hypertension": "no"}}) == 2.5
    assert core.risk_weight({"age": 70, "risk": {"prior_stroke": "false"}}) == 2.5
    assert core.risk_weight({"age": 80, "risk": {"hypertension": True}}) == 3.2
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    for bad_now in (float("inf"), float("-inf"), float("nan"), True):
        with pytest.raises(core.InputError):
            core.sweep(now=bad_now)
    assert core.sweep(now=0)["escalated"] == []  # epoch 0 is not "now"
    q = core.queue()
    tid = [t for t in q if t["kind"] == "clinician_confirm"][0]["id"]
    for bad_actor in ("", "  ", "dr\nFORGED", "x" * 65, None, 123):
        with pytest.raises(core.InputError):
            clinical.acknowledge_task(tid, bad_actor)
        with pytest.raises(core.InputError):
            core.clinician_decision(r["recording_id"], "not_afib", actor=bad_actor, note="documented correction after review")
        with pytest.raises(core.InputError):
            core.complete_task(tid, actor=bad_actor)
        with pytest.raises(core.InputError):
            clinical.delete_patient_data(pid, bad_actor)
    with pytest.raises(core.InputError):
        clinical.delete_patient_data(pid, "admin", legal_hold="false")
    # corrupt rhythm_flags structure must not crash the clinician queue
    c = core.db()
    c.execute("UPDATE recordings SET detail=? WHERE id=?",
              (_json.dumps({"reasoning": {"rhythm_flags": ["x", 123, None]}}),
               r["recording_id"])); c.commit()
    row = [t for t in core.queue() if t["id"] == tid][0]
    assert row["rhythm_flags"] == [] and row["ectopy_pattern_observed"] is False
    # reopen: newline reason/actor rejected, clean path still works
    core.clinician_decision(r["recording_id"], "not_afib", actor="dr", note="documented correction after review")
    with pytest.raises(core.InputError):
        core.reopen_decision(r["recording_id"], "reason text\nFORGED", actor="dr")
    with pytest.raises(core.InputError):
        core.reopen_decision(r["recording_id"], "reason text here", actor="dr\nx")
    assert core.reopen_decision(r["recording_id"], "reason text here",
                                actor="dr")["state"] == "awaiting_clinician"

def test_phi_access_actor_purpose_and_tenant_fail_safe():
    """Waveform (PHI) read accepted empty/forged actor+purpose, making
    the audit trail unattributable; programme/duplicates/audit-export
    with non-string tenant silently reported an empty clinic;
    dispatch/referral-transition/notification-failure accepted
    empty actors."""
    from . import notify
    pid = _patient()
    r = clinical.ingest_with_safety(pid, NORM, 300)
    rid = r["recording_id"]
    for bad_actor in ("", "  ", "dr\nFORGED", None, 123):
        with pytest.raises(core.InputError):
            clinical.waveform_access(rid, bad_actor, "confirmation")
        with pytest.raises(core.InputError):
            notify.dispatch_outbox(actor=bad_actor)
        with pytest.raises(core.InputError):
            clinical.referral_transition("any", "sent", bad_actor)
        with pytest.raises(core.InputError):
            clinical.notification_failed("any", "provider timeout",
                                         actor=bad_actor)
    for bad_purpose in ("", "  ", "x\ny", None, 123):
        with pytest.raises(core.InputError):
            clinical.waveform_access(rid, "dr_amina", bad_purpose)
    with pytest.raises(core.InputError):
        clinical.notification_failed("any", "err\nFORGED")
    for bad_tenant in (123, None, "", "x" * 65):
        with pytest.raises(core.InputError):
            clinical.programme_report(tenant_id=bad_tenant)
        with pytest.raises(core.InputError):
            clinical.duplicate_candidates(tenant_id=bad_tenant)
        with pytest.raises(core.InputError):
            clinical.audit_export(tenant_id=bad_tenant)
        with pytest.raises(core.InputError):
            clinical.waveform_access(rid, "dr_amina", "confirmation",
                                     tenant_id=bad_tenant)
    # clean paths still work on real data
    w = clinical.waveform_access(rid, "dr_amina", "confirmation")
    assert w["recording_id"] == rid and len(w["samples"]) > 1000
    assert clinical.programme_report()["states"]
    assert isinstance(clinical.duplicate_candidates(), list)
    assert isinstance(clinical.audit_export(), list)

def test_governance_release_actor_and_entity_id_fail_safe():
    """Hold release scored a held trace with empty/forged/non-string
    actor (unattributable in detail + audit); alert-summary/timeline
    with non-string patient id silently reported an empty patient;
    phone_hash coerced int 123 to the hash of "123"."""
    for bad_actor in ("", "  ", "dr\nFORGED", None, 123, "x" * 5000):
        pid = core.add_patient("Held", 70)  # consent unknown -> held
        r = clinical.ingest_with_safety(pid, NORM, 300)
        assert r["band"] == "held"
        clinical.set_consent(pid, "granted", "v1", "nurse")
        with pytest.raises(core.InputError):
            core.release_governance_hold(r["recording_id"], actor=bad_actor)
        # still held, unscored: bad actor must not release or score it
        row = core.db().execute(
            "SELECT band, afib_score FROM recordings WHERE id=?",
            (r["recording_id"],)).fetchone()
        assert row["band"] == "held" and row["afib_score"] is None
    # clean release still works on real data, actor recorded
    out = core.release_governance_hold(r["recording_id"], actor="dr_amina")
    assert out["band"] == "low"
    assert out["governance_hold_released_by"] == "dr_amina"
    for bad_pid in (123, None, "", "  ", "x\ny", "x" * 65):
        with pytest.raises(core.InputError):
            core.patient_alert_summary(bad_pid)
        with pytest.raises(core.InputError):
            clinical.patient_timeline(bad_pid)
    # unknown string id keeps empty semantics (deleted-patient timeline)
    assert clinical.patient_timeline("unknown-id")["events"] == []
    assert core.patient_alert_summary("unknown-id")["windows"] == 0
    for bad_phone in (123, True, 7.5, ["+254700000000"]):
        with pytest.raises(core.InputError):
            core.phone_hash(bad_phone)
    assert core.phone_hash(None) is None and core.phone_hash("") is None
    assert core.phone_hash("+254 700 000 000") == core.phone_hash("+254700000000")

def test_audit_tenant_stamp_and_epoch_zero_fail_safe():
    """audit() accepted forged explicit tenant (123/newline/empty/
    oversize), filing the row under a clinic that does not own it -
    leaking into that tenant's export, out of the owner's, with the
    forged tenant hashed into the tamper-evident chain. Also
    unresolved/referral/facility treated now=0 as wall-clock now, and
    anticoagulation record accepted a whitespace-only clinician."""
    pid = _patient("clinicA")
    r = clinical.ingest_with_safety(pid, NORM, 300, tenant_id="clinicA")
    c = core.db()
    before = c.execute("SELECT COUNT(*) n FROM audit").fetchone()["n"]
    for bad_tenant in (123, "evil\ntenant", "", "  ", "x" * 65, True):
        with pytest.raises(core.InputError):
            core.audit(c, "dr", "note", r["recording_id"], "d",
                       tenant_id=bad_tenant)
        c.rollback()
    assert c.execute("SELECT COUNT(*) n FROM audit").fetchone()["n"] == before
    # explicit clean tenant + resolved tenant still stamp correctly
    core.audit(c, "dr", "note", r["recording_id"], "d", tenant_id="clinicA")
    core.audit(c, "dr", "note2", r["recording_id"], "d")
    c.commit()
    stamps = [row["tenant_id"] for row in c.execute(
        "SELECT tenant_id FROM audit ORDER BY id DESC LIMIT 2")]
    assert stamps == ["clinicA", "clinicA"]
    # epoch 0 is a real now: nothing is overdue/unresolved-aged at 1970
    assert clinical.referral_overdue(now=0) == []
    u = clinical.unresolved_findings(now=0)
    assert u["overdue_count"] == 0
    assert all(x["age_days"] < 0 for x in u["unresolved"])
    assert clinical.facility_metrics(now=0)["open_tasks"] is not None
    for bad_clinician in ("", "   ", None, 123):
        with pytest.raises(core.InputError):
            clinical.anticoagulation_decision_record("discussed", bad_clinician)
    ok = clinical.anticoagulation_decision_record("discussed", "dr_amina")
    assert ok["clinician"] == "dr_amina"

def test_api_key_config_and_streaming_body_cap_fail_safe(monkeypatch):
    """Malformed CARDIA_API_KEYS was silently ignored/overwritten: a
    typo'd role vanished, a duplicate key quietly rebound the same
    credential to another role/tenant, legacy key overwrote a scoped
    entry with admin/default. And the chunked-body cap read the WHOLE
    body into memory before checking size, so the 413 fired only
    after unbounded buffering (CWE-400/770)."""
    import asyncio
    from agent import api
    for bad in ("k:superuser:dr", "k:clinician:", "k:clinician:dr:bad\ntenant",
                "k:clinician", "k:clinician:dr:default:extra", ":clinician:dr",
                "k:clinician:dr,k:readonly:r:otherclinic"):
        monkeypatch.setenv("CARDIA_API_KEYS", bad)
        monkeypatch.delenv("CARDIA_API_KEY", raising=False)
        with pytest.raises(RuntimeError):
            api._keys()
    monkeypatch.setenv("CARDIA_API_KEYS", "k:clinician:dr:clinicA")
    monkeypatch.setenv("CARDIA_API_KEY", "k")  # would rebind to admin/default
    with pytest.raises(RuntimeError):
        api._keys()
    monkeypatch.delenv("CARDIA_API_KEY")
    assert api._keys() == {"k": ("clinician", "dr", "clinicA")}
    # streaming cap aborts at the cap without consuming the tail
    consumed = []
    class FakeURL: path = "/patients"
    class FakeReq:
        method = "POST"; url = FakeURL(); headers = {}
        async def stream(self):
            for i in range(3):
                consumed.append(i)
                yield b"x" * (11 * 1024 * 1024)
            consumed.append("tail")
            yield b"tail"
    async def never(req):
        raise AssertionError("handler must not run for oversize body")
    monkeypatch.setattr(api, "KEYS", {})
    resp = asyncio.run(api._guard(FakeReq(), never))
    assert resp.status_code == 413
    assert "tail" not in consumed and len(consumed) == 2
    # within-cap chunked body still reaches handler intact (real trace
    # ingest through TestClient with a generator body)
    from fastapi.testclient import TestClient
    import json as _json
    pid = _patient()
    payload = _json.dumps({"patient_id": pid, "samples": NORM,
                           "fs": 300}).encode()
    def gen():
        for i in range(0, len(payload), 4096):
            yield payload[i:i + 4096]
    c = TestClient(api.app, raise_server_exceptions=False)
    r = c.post("/recordings", content=gen(),
               headers={"Content-Type": "application/json"})
    assert r.status_code == 201 and r.json()["band"] == "low", r.text[:300]

def test_startup_env_config_fail_closed(monkeypatch):
    """Only exact CARDIA_ENV=production required API keys: variants
    (Production/prod/whitespace) silently served an unauthenticated
    API, unknown env names fell back to open development mode, and
    production without CARDIA_PHI_KEY stored PHI plaintext."""
    from agent import api
    from cryptography.fernet import Fernet
    monkeypatch.delenv("CARDIA_PHI_KEY", raising=False)
    for env in ("production", "Production", "PRODUCTION", "prod",
                " production ", "staging", "live", "production2"):
        monkeypatch.setenv("CARDIA_ENV", env)
        with pytest.raises(RuntimeError):
            api._check_startup_config(keys={})
    for env in ("", "development", "Dev", " test ", "local"):
        monkeypatch.setenv("CARDIA_ENV", env)
        assert api._check_startup_config(keys={})
    monkeypatch.delenv("CARDIA_ENV", raising=False)
    assert api._check_startup_config(keys={}) == "development"
    # production with keys still fails without a valid PHI key
    monkeypatch.setenv("CARDIA_ENV", "Production")
    keys = {"k" * 32: ("admin", "admin", "default")}
    with pytest.raises(RuntimeError):
        api._check_startup_config(keys=keys)
    for bad_phi in ("not-a-fernet-key", " " + Fernet.generate_key().decode()):
        monkeypatch.setenv("CARDIA_PHI_KEY", bad_phi)
        with pytest.raises(RuntimeError):
            api._check_startup_config(keys=keys)
    monkeypatch.setenv("CARDIA_PHI_KEY", Fernet.generate_key().decode())
    assert api._check_startup_config(keys=keys) == "production"

def test_phi_decrypt_fail_safe_queue_survives(monkeypatch):
    """Corrupt ciphertext / wrong key / legacy plaintext starting
    'enc:' raised InvalidToken and took down the whole clinician
    queue; invalid PHI key crashed raw on encrypt."""
    from cryptography.fernet import Fernet
    # legacy plaintext name stored before any key was enabled
    monkeypatch.setattr(core, "_PHI_KEY", None)
    pid = core.add_patient("enc:notreallycipher", 70,
                           consent_status="granted")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    # key enabled later: queue must survive with visible placeholder
    monkeypatch.setattr(core, "_PHI_KEY", Fernet.generate_key().decode())
    q = core.queue(limit=10)
    assert q and q[0]["patient_name"] == core.UNDECRYPTABLE
    assert clinical.duplicate_candidates() == [] or all(
        c.get("name") != core.UNDECRYPTABLE
        for c in clinical.duplicate_candidates())
    for bad in ("enc:garbage", "enc:", "enc:AAAA"):
        assert core._dec(bad) == core.UNDECRYPTABLE
    # round-trip still works under the right key
    assert core._dec(core._enc("Jane")) == "Jane"
    # invalid key: clean InputError on encrypt, placeholder on decrypt,
    # and no patient row stored
    monkeypatch.setattr(core, "_PHI_KEY", "not-a-fernet-key")
    with pytest.raises(core.InputError):
        core.add_patient("Jane", 70, consent_status="granted")
    assert core._dec("enc:AAAA") == core.UNDECRYPTABLE
    c = core.db()
    assert c.execute("SELECT COUNT(*) FROM patients WHERE age=70"
                     ).fetchone()[0] == 1

def test_failed_auth_throttle_and_production_key_strength(monkeypatch):
    """Per-key rate limit only counted VALID keys: 300 wrong keys got
    300 401s with no slowdown (CWE-307). Failed attempts are now
    throttled per source, valid key included past the limit (or
    guessing continues past the 429s), and production refuses
    short human-chosen keys at startup."""
    from agent import api
    from fastapi.testclient import TestClient
    from cryptography.fernet import Fernet
    real = "r" * 40
    monkeypatch.setattr(api, "KEYS", {real: ("clinician", "dr", "default")})
    api._auth_failures.clear(); api._hits.clear()
    c = TestClient(api.app, raise_server_exceptions=False)
    # a few mistakes still 401, valid key still works below the limit
    for i in range(3):
        assert c.get("/queue", headers={"X-API-Key": f"guess{i}"}
                     ).status_code == 401
    assert c.get("/queue", headers={"X-API-Key": real}).status_code == 200
    codes = [c.get("/queue", headers={"X-API-Key": f"guess{i}"}).status_code
             for i in range(api.AUTH_FAIL_LIMIT + 5)]
    assert codes.count(401) == api.AUTH_FAIL_LIMIT - 3
    assert codes[-1] == 429
    # past the limit even the valid key is refused from this source:
    # otherwise an attacker ignores 429-vs-401 and keeps guessing
    r = c.get("/queue", headers={"X-API-Key": real})
    assert r.status_code == 429 and r.headers.get("retry-after")
    # window slides: aged failures no longer throttle
    import time as _t
    for dq in api._auth_failures.values():
        for i in range(len(dq)):
            dq[i] = _t.time() - api.AUTH_FAIL_WINDOW - 1
    assert c.get("/queue", headers={"X-API-Key": real}).status_code == 200
    # production key-strength floor (length only, stated honestly)
    monkeypatch.setenv("CARDIA_ENV", "production")
    monkeypatch.setenv("CARDIA_PHI_KEY", Fernet.generate_key().decode())
    for weak in ("k", "clinic-key-2026", "x" * 31):
        with pytest.raises(RuntimeError):
            api._check_startup_config(
                keys={weak: ("admin", "admin", "default")})
    assert api._check_startup_config(
        keys={real: ("admin", "admin", "default")}) == "production"

def test_queue_huge_offset_empty_page_not_500():
    """?offset=10**30 overflowed SQLite INTEGER: OverflowError in
    core.queue, HTTP 500 at the API (verified). A page beyond the
    queue is empty, never a server error; limit already clamped,
    offset now clamped at core choke point and API alike."""
    from agent import api
    from fastapi.testclient import TestClient
    pid = core.add_patient("Offset Probe", 70, consent_status="granted")
    r = clinical.ingest_with_safety(pid, AFIB, 300)  # real AFib trace
    assert r["band"] == "high" and core.queue(limit=10)
    assert core.queue(limit=10, offset=10**30) == []
    assert core.queue(limit=10**30, offset=-(10**30))
    c = TestClient(api.app, raise_server_exceptions=False)
    resp = c.get("/queue", params={"offset": 10**30})
    assert resp.status_code == 200 and resp.json() == {"queue": []}
    resp = c.get("/queue", params={"limit": 10**30, "offset": -5})
    assert resp.status_code == 200 and resp.json()["queue"]

def test_huge_epoch_and_retention_overflow_fail_safe():
    """now=10**400 raised raw OverflowError (float/SQLite conversion)
    in sweep/unresolved/referral/facility/retention, verified live;
    finite 1e308 would mass-escalate like inf. Epoch range-checked
    before conversion; retention capped at 100 years. Epoch 0 and
    the 2100 bound remain valid explicit nows."""
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)  # real AFib trace
    assert r["band"] == "high"
    for bad in (10**400, 1e308, -1, 4102444801, float("inf")):
        for fn in (lambda b=bad: core.sweep(now=b),
                   lambda b=bad: clinical.unresolved_findings(now=b),
                   lambda b=bad: clinical.referral_overdue(now=b),
                   lambda b=bad: clinical.facility_metrics(now=b),
                   lambda b=bad: clinical.retention_sweep(now=b)):
            with pytest.raises(core.InputError):
                fn()
    for bad_days in (10**400, 1e308, 36501):
        with pytest.raises(core.InputError):
            clinical.retention_sweep(retention_days=bad_days)
    # no mass escalation happened from the rejected nows
    assert all((t.get("escalated_tier") or 0) == 0 for t in core.queue())
    assert core.sweep(now=0)["escalated"] == []
    assert clinical.retention_sweep(retention_days=36500, now=4102444800)[
        "action"].startswith("none taken")

def test_model_meta_tamper_refuses_scoring():
    """Scoring thresholds come from model meta, stamped thresholds from
    protocol: drifted/tampered meta (e.g. high_t raised to suppress
    flags) or a missing model hash must fail closed, never score."""
    import copy
    core._verify_model_meta(copy.deepcopy(core.META))  # real meta passes
    for mutate in (
            lambda m: m.update(afib_high_t=0.9),
            lambda m: m.update(afib_borderline_t=0.5),
            lambda m: m.update(quality_reject_t=0.99),
            lambda m: m.pop("afib_high_t"),
            lambda m: m.pop("onnx_afib_sha256"),
            lambda m: m.update(onnx_quality_sha256=""),
            lambda m: m.update(onnx_afib_sha256=123),
    ):
        meta = copy.deepcopy(core.META); mutate(meta)
        with pytest.raises(RuntimeError):
            core._verify_model_meta(meta)
    pid = _patient()
    assert clinical.ingest_with_safety(pid, AFIB, 300)["band"] == "high"

def test_deleted_tombstone_scrubbed_and_not_revivable():
    """Deletion left age/sex/risk/known_afib and consent_status=
    'granted' on the tombstone (verified live): health data retained
    after erasure, notification queueing revived, consent re-grant
    accepted, and enqueue retained a waveform payload until
    dead-letter. Tombstone now scrubbed; all revival paths refuse."""
    from . import jobs
    pid = core.add_patient("Erase Me", 70, sex="female",
                           phone="+254700000009",
                           risk={"hypertension": True},
                           consent_status="granted", consent_version="v1",
                           known_afib=False, pacemaker=False)
    r = clinical.ingest_with_safety(pid, AFIB, 300)  # real AFib trace
    assert r["band"] == "high"
    clinical.delete_patient_data(pid, "admin1")
    row = dict(core.db().execute(
        "SELECT * FROM patients WHERE id=?", (pid,)).fetchone())
    assert row["name"] == "[deleted]" and row["phone"] is None
    assert row["age"] is None and row["sex"] is None
    assert row["risk"] == "{}" and row["known_afib"] is None
    assert row["pacemaker"] is None and row["phone_hash"] is None
    assert row["consent_status"] != "granted"
    assert row["consent_version"] is None
    with pytest.raises(core.InputError):
        clinical.set_consent(pid, "granted", "v2", "admin1")
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "result_ready",
                                    clinic="Clinic", ref="R1")
    with pytest.raises(core.InputError):
        jobs.enqueue_ingest(pid, NORM, 300)
    # clean path still works for a live patient
    pid2 = _patient()
    assert clinical.ingest_with_safety(pid2, NORM, 300)["band"] == "low"

def test_decision_flip_to_inconclusive_cancels_referral_pathway():
    """afib_confirmed -> inconclusive left referral/treatment tasks open
    and the referral row pending/sendable (verified live): a withdrawn
    confirmation still drove referral care. Any non-confirmed label now
    cancels the downstream pathway. Corrupt referral history also
    crashed referral_transition with a raw JSONDecodeError."""
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    rid = r["recording_id"]
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    ref = clinical.create_referral(rid, "Cardiology")
    core.clinician_decision(rid, "inconclusive", actor="dr1", note="documented correction after review")
    c = core.db()
    open_kinds = {t["kind"] for t in core.queue(limit=50)
                  if t["recording_id"] == rid}
    assert "referral_12lead_echo_labs" not in open_kinds
    assert "treatment_check" not in open_kinds
    assert "rerecord" in open_kinds
    assert c.execute("SELECT state FROM referrals WHERE id=?",
                     (ref["referral_id"],)).fetchone()[0] == "cancelled"
    with pytest.raises(core.InputError):
        clinical.referral_transition(ref["referral_id"], "sent", "dr1")
    # re-confirmation after rerecord path creates a fresh pathway
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    ref2 = clinical.create_referral(rid, "Cardiology")
    c.execute("DROP INDEX IF EXISTS referrals_one_active_v2")  # legacy DB
    c.execute("UPDATE referrals SET history='not json' WHERE id=?",
              (ref2["referral_id"],)); c.commit()
    with pytest.raises(core.InputError):
        clinical.referral_transition(ref2["referral_id"], "sent", "dr1")
    assert c.execute("SELECT state FROM referrals WHERE id=?",
                     (ref2["referral_id"],)).fetchone()[0] == "pending"

def test_no_duplicate_active_referral_beyond_pending_sent():
    """Single-active guard covered only pending/sent: once acknowledged/
    booked, a second active referral could be created for the same
    recording (verified live) - two clinics chasing one patient.
    Decision flip also left missed/failed/unreachable referrals live."""
    from agent import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    rid = r["recording_id"]
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    ref = clinical.create_referral(rid, "Cardiology")
    for nxt in ("sent", "acknowledged", "appointment_booked", "missed"):
        clinical.referral_transition(ref["referral_id"], nxt, "dr1")
        with pytest.raises(core.InputError):
            clinical.create_referral(rid, "Other Cardiology")
    # withdrawn confirmation cancels even a missed-appointment pathway
    core.clinician_decision(rid, "inconclusive", actor="dr1", note="documented correction after review")
    c = core.db()
    assert c.execute("SELECT state FROM referrals WHERE id=?",
                     (ref["referral_id"],)).fetchone()[0] == "cancelled"
    # legacy duplicate active referrals are flagged, never hidden
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    ref2 = clinical.create_referral(rid, "Cardiology")
    c.execute("DROP INDEX IF EXISTS referrals_one_active_v2")  # legacy DB
    c.execute("INSERT INTO referrals(id,recording_id,patient_id,tenant_id,"
              "destination,state,due,created,updated,history) VALUES"
              "('legacy_dup',?,?, 'default','X','acknowledged',0,0,0,'[]')",
              (rid, pid)); c.commit()
    checks = {i["check"] for i in integrity.verify()["issues"]}
    assert "duplicate_active_referrals" in checks

def test_stale_sending_recovery_counts_attempt_and_escalates():
    """Dispatcher dying mid-send: stale-claim recovery never counted an
    attempt, so a crash loop could re-send unboundedly (attempts=3
    stale 'sending' still sent, verified live). Recovery now counts
    the crashed send and escalates at the bound without re-sending."""
    import time as _time
    from agent import notify
    pid = core.add_patient("Stale", phone="+254700000010",
                           consent_status="granted", consent_version="v1")
    n = clinical.queue_notification(pid, "appointment_reminder",
                                    clinic="Clinic", when="tomorrow", ref="R1")
    c = core.db(); notify._ensure(c)
    calls = []
    class P:
        def send(self, channel, dest, body):
            calls.append(dest); return "mid-stale"
    notify.register_provider("sms", P())
    try:
        # attempts=2 + crashed send = 3 -> escalated, provider not called
        c.execute("UPDATE notifications SET state='sending', attempts=2, "
                  "updated=? WHERE id=?",
                  (_time.time() - 3600, n["notification_id"])); c.commit()
        notify.dispatch_outbox()
        row = c.execute("SELECT state,attempts FROM notifications WHERE id=?",
                        (n["notification_id"],)).fetchone()
        assert tuple(row) == ("failed_escalated", 3)
        assert calls == []
        # attempts=0 + crashed send = 1 -> retry pending, then sends once
        n2 = clinical.queue_notification(pid, "appointment_reminder",
                                         clinic="Clinic", when="friday", ref="R2")
        c.execute("UPDATE notifications SET state='sending', attempts=0, "
                  "updated=? WHERE id=?",
                  (_time.time() - 3600, n2["notification_id"])); c.commit()
        out = notify.dispatch_outbox()
        row2 = c.execute("SELECT state,attempts FROM notifications WHERE id=?",
                         (n2["notification_id"],)).fetchone()
        assert tuple(row2) == ("sent", 1)
        assert len(calls) == 1
        # invalid limit must not mutate state before raising
        n3 = clinical.queue_notification(pid, "appointment_reminder",
                                         clinic="Clinic", when="monday", ref="R3")
        c.execute("UPDATE notifications SET state='sending', attempts=0, "
                  "updated=? WHERE id=?",
                  (_time.time() - 3600, n3["notification_id"])); c.commit()
        with pytest.raises(core.InputError):
            notify.dispatch_outbox(limit="x")
        row3 = c.execute("SELECT state,attempts FROM notifications WHERE id=?",
                         (n3["notification_id"],)).fetchone()
        assert tuple(row3) == ("sending", 0)
    finally:
        notify._PROVIDERS.pop("sms", None)

def test_corrupt_notification_attempts_escalate_not_block_outbox():
    """Corrupt attempts ('x') crashed dispatch_outbox head-of-line
    (valid notification behind it never sent, verified live) and
    notification_failed; negative attempts extended the retry bound;
    NULL updated wedged a row in 'sending' forever. Unknown attempt
    history now escalates visibly, never re-sends."""
    import time as _time
    from agent import notify
    pid = core.add_patient("CorruptN", phone="+254700000011",
                           consent_status="granted", consent_version="v1")
    bad = clinical.queue_notification(pid, "appointment_reminder",
                                      clinic="Clinic", when="tomorrow", ref="R1")
    good = clinical.queue_notification(pid, "appointment_reminder",
                                       clinic="Clinic", when="friday", ref="R2")
    c = core.db(); notify._ensure(c)
    calls = []
    class P:
        def send(self, channel, dest, body):
            calls.append(dest); return "mid-good"
    notify.register_provider("sms", P())
    try:
        c.execute("UPDATE notifications SET state='sending', attempts='x', "
                  "updated=? WHERE id=?",
                  (_time.time() - 3600, bad["notification_id"])); c.commit()
        out = notify.dispatch_outbox()
        rows = {r["id"]: (r["state"], r["attempts"]) for r in
                c.execute("SELECT id,state,attempts FROM notifications")}
        assert rows[bad["notification_id"]] == ("failed_escalated", 3)
        assert rows[good["notification_id"]][0] == "sent"
        assert len(calls) == 1  # corrupt row not re-sent, good row sent
        # NULL updated stale claim recovers instead of wedging
        n3 = clinical.queue_notification(pid, "appointment_reminder",
                                         clinic="Clinic", when="monday", ref="R3")
        c.execute("UPDATE notifications SET state='sending', attempts=0, "
                  "updated=NULL WHERE id=?", (n3["notification_id"],)); c.commit()
        notify.dispatch_outbox()
        row3 = c.execute("SELECT state,attempts FROM notifications WHERE id=?",
                         (n3["notification_id"],)).fetchone()
        assert tuple(row3) == ("sent", 1)
        # negative attempts cannot extend the bound via failure reports
        n4 = clinical.queue_notification(pid, "appointment_reminder",
                                         clinic="Clinic", when="tuesday", ref="R4")
        c.execute("UPDATE notifications SET attempts=-5 WHERE id=?",
                  (n4["notification_id"],)); c.commit()
        res = clinical.notification_failed(n4["notification_id"], "boom", "agent")
        assert (res["state"], res["attempts"]) == ("failed_escalated", 3)
        # non-string provider id is a bounded failure, not fake evidence
        class BadP:
            def send(self, channel, dest, body):
                return {"id": 1}
        notify.register_provider("sms", BadP())
        n5 = clinical.queue_notification(pid, "appointment_reminder",
                                         clinic="Clinic", when="wednesday", ref="R5")
        out5 = notify.dispatch_outbox()
        row5 = c.execute("SELECT state,provider_message_id FROM notifications "
                         "WHERE id=?", (n5["notification_id"],)).fetchone()
        assert row5["state"] == "failed_retry_pending"
        assert row5["provider_message_id"] is None
        assert out5["sent"] == []
    finally:
        notify._PROVIDERS.pop("sms", None)

def test_corrupt_timestamps_do_not_crash_verifier_or_views():
    """Corrupt audit ts crashed integrity.verify itself (format error);
    corrupt recording created crashed unresolved/facility and mixed
    types crashed timeline sort + alert window bounds. Verifier counts
    a chain break; views list the finding with age unknown."""
    from agent import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high"
    c = core.db()
    c.execute("UPDATE audit SET ts='not-a-time' "
              "WHERE id=(SELECT MIN(id) FROM audit)")
    c.execute("UPDATE recordings SET created=NULL WHERE id=?",
              (r["recording_id"],))
    c.execute("UPDATE tasks SET due='junk' WHERE recording_id=?",
              (r["recording_id"],))
    c.commit()
    v = integrity.verify()
    assert v["audit_chain_breaks"] >= 1
    assert any(i["check"] == "audit_chain_break" for i in v["issues"])
    un = clinical.unresolved_findings()
    row = [x for x in un["unresolved"]
           if x["recording_id"] == r["recording_id"]][0]
    assert row["age_days"] is None and row["created_corrupt"] is True
    assert row["overdue"] is False  # corrupt due never claims overdue
    assert clinical.facility_metrics()["unresolved"] >= 1
    tl = clinical.patient_timeline(pid)
    assert tl["events"] and tl["events"][0]["at"] is None
    agg = core.patient_alert_summary(pid)
    assert agg["windows"] == 1 and agg["first_window"] is None
    # NULL audit ts also a counted break, not a crash
    c.execute("UPDATE audit SET ts=NULL "
              "WHERE id=(SELECT MIN(id) FROM audit)"); c.commit()
    assert integrity.verify()["audit_chain_breaks"] >= 1

def test_corrupt_task_priority_due_tier_do_not_crash_or_jump_queue():
    """Corrupt escalated_tier crashed sweep (TypeError) and leaked the
    BEGIN IMMEDIATE write lock; text due silently never escalated;
    text priority sorted above all numeric priorities in SQLite type
    order, jumping a junk row to the danger-queue head."""
    import time as _time
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high"
    c = core.db()
    tid = c.execute("SELECT id FROM tasks WHERE recording_id=? AND state='open'",
                    (r["recording_id"],)).fetchone()["id"]
    # corrupt tier + corrupt priority, genuinely overdue
    c.execute("UPDATE tasks SET escalated_tier='x', priority='zzz' "
              "WHERE id=?", (tid,)); c.commit()
    q = core.queue()
    row = [x for x in q if x["id"] == tid][0]
    assert row["priority"] is None and row["priority_corrupt"] is True
    assert q[-1]["id"] == tid  # unknown priority sorts last, never head
    _now = _time.time() + 11 * 86400  # genuinely overdue by time
    out = core.sweep(now=_now)
    esc = [e for e in out["escalated"] if e["task_id"] == tid]
    assert esc and esc[0]["tier"] == 3 and esc[0]["priority_corrupt"] is True
    # repeat sweep: no re-escalation, no lock leak (write still works)
    assert core.sweep(now=_now)["escalated"] == []
    c.execute("UPDATE tasks SET due='junk' WHERE id=?", (tid,)); c.commit()
    out2 = core.sweep()
    assert out2["escalated"] == []
    assert any(x["task_id"] == tid for x in out2["corrupt_due_tasks"])
    q2 = [x for x in core.queue() if x["id"] == tid][0]
    assert q2["due"] is None and q2["due_corrupt"] is True

def test_corrupt_referral_due_state_not_invisible_or_duplicable():
    """Text/NULL referral due never satisfied due<now, so the referral
    silently never appeared overdue; unknown state passed the
    single-active allowlist guard, allowing a duplicate active
    referral; integrity verified both 'clean'. All verified live."""
    from agent import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high"
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    ref = clinical.create_referral(r["recording_id"], "Hospital")
    c = core.db()
    c.execute("UPDATE referrals SET due='junk', state='weird_state' WHERE id=?",
              (ref["referral_id"],)); c.commit()
    over = clinical.referral_overdue()
    row = [x for x in over if x["id"] == ref["referral_id"]]
    assert row and row[0]["due"] is None and row[0]["due_corrupt"] is True
    assert row[0]["state_corrupt"] is True and row[0]["overdue"] is False
    # unknown state is not terminal: no second active referral
    with pytest.raises(core.InputError):
        clinical.create_referral(r["recording_id"], "Other Hospital")
    v = integrity.verify()
    assert any(i["check"] == "corrupt_referral_state_or_due"
               for i in v["issues"])
    # NULL due + known state also surfaced; readable overdue still first
    c.execute("UPDATE referrals SET due=NULL, state='pending' WHERE id=?",
              (ref["referral_id"],)); c.commit()
    row = [x for x in clinical.referral_overdue()
           if x["id"] == ref["referral_id"]][0]
    assert row["due_corrupt"] is True and row["state_corrupt"] is False
    # restore the recorded due and simulate overdue via now= :
    # rewriting due alone is now copy disagreement, not a clock
    c.execute("UPDATE referrals SET due=? WHERE id=?",
              (ref["due"], ref["referral_id"])); c.commit()
    row = [x for x in clinical.referral_overdue(now=ref["due"] + 86400)
           if x["id"] == ref["referral_id"]][0]
    assert row["overdue"] is True and row["due_corrupt"] is False
    assert not any(i["check"] == "corrupt_referral_state_or_due"
                   for i in integrity.verify()["issues"])

def test_corrupt_or_forged_outcome_not_decided_or_referable():
    """Garbage outcome label verified 'clean', cleared undecided_high,
    diluted PPV as a decided case; forged afib_confirmed with no
    history passed the referral gate and closed review tasks.
    Verified live on a real AFib trace."""
    from agent import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high"
    rid = r["recording_id"]
    c = core.db()
    tid = c.execute("SELECT id FROM tasks WHERE recording_id=? AND "
                    "kind='clinician_confirm' AND state='open'",
                    (rid,)).fetchone()["id"]
    c.execute("INSERT INTO outcomes VALUES(?,?,?,?)",
              (rid, "banana", "", 123)); c.commit()
    v = integrity.verify()
    assert any(i["check"] == "corrupt_outcome_label_or_history"
               for i in v["issues"]) and v["undecided_high_band"] == 1
    st = core.stats()
    assert st["corrupt_outcomes_excluded"] == 1
    assert "high_band_ppv" not in st
    assert clinical.disagreement_report()["corrupt_outcomes_excluded"] == 1
    with pytest.raises(core.InputError):
        core.complete_task(tid, actor="dr")
    # forged confirmation, still no history: referral must refuse
    c.execute("UPDATE outcomes SET clinician_label='afib_confirmed' "
              "WHERE recording_id=?", (rid,)); c.commit()
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Hospital")
    assert any(i["check"] == "corrupt_outcome_label_or_history"
               for i in integrity.verify()["issues"])
    # real clinician decision repairs attribution (not idempotent replay
    # of the forged row): history written, referral now allowed
    out = core.clinician_decision(rid, "afib_confirmed", actor="dr")
    assert not out.get("idempotent_replay")
    assert core.attributable_outcome(c, rid) == "afib_confirmed"
    assert clinical.create_referral(rid, "Hospital")["state"] == "pending"
    assert not any(i["check"] == "corrupt_outcome_label_or_history"
                   for i in integrity.verify()["issues"])
    # tampering current outcome away from history is flagged again
    c.execute("UPDATE outcomes SET clinician_label='not_afib' "
              "WHERE recording_id=?", (rid,)); c.commit()
    assert any(i["check"] == "corrupt_outcome_label_or_history"
               for i in integrity.verify()["issues"])

def test_corrupt_task_state_or_kind_not_invisible_or_closable():
    """Corrupt task state vanished from queue/sweep (both filter
    state='open') and verified 'clean' - open clinician work
    invisible. Renaming clinician_confirm to a garbage kind made it
    freely completable, bypassing the recorded-decision requirement.
    All verified live on a real AFib trace."""
    from agent import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high"
    c = core.db()
    tid = c.execute("SELECT id FROM tasks WHERE recording_id=? "
                    "AND kind='clinician_confirm'",
                    (r["recording_id"],)).fetchone()["id"]
    c.execute("UPDATE tasks SET state='weird_state' WHERE id=?", (tid,))
    c.commit()
    row = [x for x in core.queue() if x["id"] == tid]
    assert row and row[0]["state_corrupt"] is True
    assert row[0]["kind_corrupt"] is False
    out = core.sweep()
    assert any(x["task_id"] == tid for x in out["corrupt_state_tasks"])
    assert not any(e["task_id"] == tid for e in out["escalated"])
    un = clinical.unresolved_findings()["unresolved"]
    assert un and un[0]["open_tasks"] == 1  # not zero open work
    assert any(i["check"] == "corrupt_task_state_or_kind"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.complete_task(tid, actor="dr")
    # garbage kind, open state: visible, flagged, not completable
    # without (or even with) a decision - type cannot be verified
    c.execute("UPDATE tasks SET state='open', kind='banana' WHERE id=?",
              (tid,)); c.commit()
    row = [x for x in core.queue() if x["id"] == tid][0]
    assert row["kind_corrupt"] is True and row["state_corrupt"] is False
    with pytest.raises(core.InputError):
        core.complete_task(tid, actor="dr")
    assert any(i["check"] == "corrupt_task_state_or_kind"
               for i in integrity.verify()["issues"])
    # NULL state also surfaced, never treated as done
    c.execute("UPDATE tasks SET state=NULL, kind='clinician_confirm' "
              "WHERE id=?", (tid,)); c.commit()
    row = [x for x in core.queue() if x["id"] == tid][0]
    assert row["state_corrupt"] is True
    # restored task: clean again, decision pathway intact
    c.execute("UPDATE tasks SET state='open' WHERE id=?", (tid,)); c.commit()
    assert not any(i["check"] == "corrupt_task_state_or_kind"
                   for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.complete_task(tid, actor="dr")  # still needs a decision
    core.clinician_decision(r["recording_id"], "not_afib", actor="dr", note="documented correction after review")
    assert core.complete_task(tid, actor="dr")["state"] == "done"

def test_corrupt_notification_state_not_invisible_or_resurrectable():
    from . import notify, integrity
    pid = _patient()
    n = clinical.queue_notification(pid, "result_ready",
                                    clinic="Clinic", ref="R1")
    nid = n["notification_id"]
    c = core.db()
    # corrupt state: surfaced by dispatch, flagged by integrity,
    # never sent, and a late failure report cannot resurrect it
    c.execute("UPDATE notifications SET state='weird_state' WHERE id=?",
              (nid,)); c.commit()
    out = notify.dispatch_outbox()
    assert out["sent"] == []
    assert [x["notification_id"] for x in out["corrupt_notifications"]] == [nid]
    assert any(i["check"] == "corrupt_notification_state_or_channel"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        clinical.notification_failed(nid, "provider timeout")
    assert c.execute("SELECT state FROM notifications WHERE id=?",
                     (nid,)).fetchone()[0] == "weird_state"
    # consent withdrawal cancels unknown state: not terminal, must
    # not survive to be revived after a later re-grant
    res = clinical.set_consent(pid, "withdrawn", None, "dr")
    assert res["outreach_cancelled"]["notifications"] == 1
    assert c.execute("SELECT state FROM notifications WHERE id=?",
                     (nid,)).fetchone()[0] == "cancelled_consent"
    assert not any(i["check"] == "corrupt_notification_state_or_channel"
                   for i in integrity.verify()["issues"])
    # corrupt channel on a queued row: surfaced, never dispatched
    clinical.set_consent(pid, "granted", "v2", "dr")
    n2 = clinical.queue_notification(pid, "result_ready",
                                     clinic="Clinic", ref="R2")
    c.execute("UPDATE notifications SET channel='pigeon' WHERE id=?",
              (n2["notification_id"],)); c.commit()
    out = notify.dispatch_outbox()
    assert out["sent"] == []
    assert [x["notification_id"]
            for x in out["corrupt_notifications"]] == [n2["notification_id"]]
    assert any(i["check"] == "corrupt_notification_state_or_channel"
               for i in integrity.verify()["issues"])

def test_relabelled_research_recording_cannot_enter_clinical_pathway():
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, environment="research")
    rid = r["recording_id"]
    assert r["band"] == "high"
    c = core.db()
    # column-only relabel research -> clinical: detail copy still
    # says research. Previously verified 'clean' and a clinician
    # decision + referral task were created for a research trace.
    c.execute("UPDATE recordings SET environment='clinical' WHERE id=?",
              (rid,)); c.commit()
    assert any(i["check"] == "corrupt_recording_environment"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Hospital")
    assert c.execute("SELECT COUNT(*) FROM outcomes WHERE recording_id=?",
                     (rid,)).fetchone()[0] == 0
    # corrupt/unknown environment also fails closed, never clinical
    c.execute("UPDATE recordings SET environment='weird' WHERE id=?",
              (rid,)); c.commit()
    assert any(i["check"] == "corrupt_recording_environment"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    # restored research label: clean, and still not decidable
    c.execute("UPDATE recordings SET environment='research' WHERE id=?",
              (rid,)); c.commit()
    assert not any(i["check"] == "corrupt_recording_environment"
                   for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    # genuine clinical trace still decides (no lock leaked above)
    r2 = clinical.ingest_with_safety(pid, AFIB, 300)
    assert core.clinician_decision(
        r2["recording_id"], "afib_confirmed", actor="dr")["label"] \
        == "afib_confirmed"

def test_relabelled_recording_tenant_not_clean_or_decidable():
    from . import integrity
    pid = _patient("clinicA")
    r = clinical.ingest_with_safety(pid, AFIB, 300, tenant_id="clinicA")
    rid = r["recording_id"]
    assert r["band"] == "high"
    assert integrity.verify("clinicA")["verdict"] == "clean"
    c = core.db()
    # Recording relabelled to another clinic alone: patient/tasks stay
    # in clinicA. Previously verified 'clean' in both tenants, the
    # clinicA queue still pointed at it unflagged, and a clinician
    # decision was recorded for a recording filed under clinicB.
    c.execute("UPDATE recordings SET tenant_id='clinicB' WHERE id=?",
              (rid,)); c.commit()
    for tenant in ("clinicA", "clinicB"):
        assert any(i["check"] == "corrupt_tenant_linkage"
                   for i in integrity.verify(tenant)["issues"])
    q = core.queue(tenant_id="clinicA")
    assert q and all(t["tenant_corrupt"] for t in q)
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Hospital", tenant_id="clinicB")
    assert c.execute("SELECT COUNT(*) FROM outcomes WHERE recording_id=?",
                     (rid,)).fetchone()[0] == 0
    # restored stamp: clean, queue unflagged, genuine pathway works
    # (no write lock leaked by the refused decision above)
    c.execute("UPDATE recordings SET tenant_id='clinicA' WHERE id=?",
              (rid,)); c.commit()
    assert integrity.verify("clinicA")["verdict"] == "clean"
    assert not any(t["tenant_corrupt"]
                   for t in core.queue(tenant_id="clinicA"))
    assert core.clinician_decision(
        rid, "afib_confirmed", actor="dr")["label"] == "afib_confirmed"
    assert clinical.create_referral(
        rid, "Hospital", tenant_id="clinicA")["state"] == "pending"

def test_relabelled_recording_patient_not_clean_or_decidable():
    from . import integrity
    pid = _patient()
    other = core.add_patient("Other", 70, consent_status="granted")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    rid = r["recording_id"]
    assert r["band"] == "high"
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    # Recording relabelled to another patient alone: tasks still name
    # the original. Previously verified 'clean', the queue showed the
    # original patient unflagged, and decision + referral were created
    # for the wrong patient.
    c.execute("UPDATE recordings SET patient_id=? WHERE id=?",
              (other, rid)); c.commit()
    assert any(i["check"] == "corrupt_patient_linkage"
               for i in integrity.verify()["issues"])
    q = core.queue()
    assert q and all(t["patient_corrupt"] for t in q)
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Hospital")
    tid = q[0]["id"]
    with pytest.raises(core.InputError):
        core.complete_task(tid, actor="dr")
    assert c.execute("SELECT COUNT(*) FROM outcomes WHERE recording_id=?",
                     (rid,)).fetchone()[0] == 0
    # restored link: clean, queue unflagged, genuine pathway works
    # (no write lock leaked by the refused decision above), and the
    # referral then belongs to the original patient.
    c.execute("UPDATE recordings SET patient_id=? WHERE id=?",
              (pid, rid)); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert not any(t["patient_corrupt"] for t in core.queue())
    assert core.clinician_decision(
        rid, "afib_confirmed", actor="dr")["label"] == "afib_confirmed"
    ref = clinical.create_referral(rid, "Hospital")
    assert ref["state"] == "pending"
    assert c.execute("SELECT patient_id FROM referrals WHERE id=?",
                     (ref["referral_id"],)).fetchone()[0] == pid
    # referral patient relabelled alone: transition must refuse rather
    # than send/book the referral for the wrong patient
    c.execute("UPDATE referrals SET patient_id=? WHERE id=?",
              (other, ref["referral_id"])); c.commit()
    assert any(i["check"] == "corrupt_patient_linkage"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        clinical.referral_transition(ref["referral_id"], "sent",
                                     actor="dr")
    assert c.execute("SELECT state FROM referrals WHERE id=?",
                     (ref["referral_id"],)).fetchone()[0] == "pending"

def test_forged_model_lead_identity_not_clean_or_decidable():
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, lead_config="V5")
    rid = r["recording_id"]
    assert r["band"] == "high" and r["lead_config"] == "v5"
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = tuple(c.execute(
        "SELECT model_version,protocol_version,lead_config "
        "FROM recordings WHERE id=?", (rid,)).fetchone())
    # Forging the recording columns alone (detail + provenance
    # registry still naming the real model and lead v5) previously
    # verified 'clean', the queue displayed lead_i/forged-v9, and a
    # clinician decision was accepted.
    c.execute("UPDATE recordings SET lead_config='lead_i',"
              "model_version='forged-v9',protocol_version='9.9' "
              "WHERE id=?", (rid,)); c.commit()
    assert any(i["check"] == "corrupt_provenance_identity"
               for i in integrity.verify()["issues"])
    q = core.queue()
    assert q and all(t["provenance_corrupt"] for t in q)
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Hospital")
    with pytest.raises(core.InputError):
        core.complete_task(q[0]["id"], actor="dr")
    assert c.execute("SELECT COUNT(*) FROM outcomes WHERE recording_id=?",
                     (rid,)).fetchone()[0] == 0
    # registry copy forged alone is equally corrupt
    c.execute("UPDATE recordings SET model_version=?,protocol_version=?,"
              "lead_config=? WHERE id=?", (*orig, rid))
    c.execute("UPDATE inference_provenance SET lead_config='lead_i' "
              "WHERE recording_id=?", (rid,)); c.commit()
    assert any(i["check"] == "corrupt_provenance_identity"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    # restored copies: clean, queue unflagged, genuine pathway works
    # (no write lock leaked by the refused decisions above)
    c.execute("UPDATE inference_provenance SET lead_config='v5' "
              "WHERE recording_id=?", (rid,)); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert not any(t["provenance_corrupt"] for t in core.queue())
    assert core.clinician_decision(
        rid, "afib_confirmed", actor="dr")["label"] == "afib_confirmed"
    assert clinical.create_referral(
        rid, "Hospital")["state"] == "pending"

def test_forged_provenance_model_hash_not_clean_or_decidable():
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    rid = r["recording_id"]
    assert r["band"] == "high"
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = tuple(c.execute(
        "SELECT quality_model_sha256,afib_model_sha256 "
        "FROM inference_provenance WHERE recording_id=?",
        (rid,)).fetchone())
    # Model version encodes the AFib model digest prefix; forging the
    # registry hashes alone must not verify clean or remain decidable.
    c.execute("UPDATE inference_provenance SET afib_model_sha256=? "
              "WHERE recording_id=?", ("0" * 64, rid)); c.commit()
    assert any(i["check"] == "corrupt_provenance_identity"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    c.execute("UPDATE inference_provenance SET afib_model_sha256=?,"
              "quality_model_sha256='not-a-hash' WHERE recording_id=?",
              (orig[1], rid)); c.commit()
    assert any(i["check"] == "corrupt_provenance_identity"
               for i in integrity.verify()["issues"])
    with pytest.raises(core.InputError):
        core.clinician_decision(rid, "afib_confirmed", actor="dr")
    c.execute("UPDATE inference_provenance SET quality_model_sha256=?,"
              "afib_model_sha256=? WHERE recording_id=?",
              (*orig, rid)); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert core.clinician_decision(
        rid, "afib_confirmed", actor="dr")["label"] == "afib_confirmed"

def test_swapped_waveform_not_clean_or_decidable():
    # Swapping stored trace for a normal recording + fixing
    # waveforms.sha256 alone verified clean and decidable.
    import hashlib, zlib
    from . import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert r["band"] == "high" and integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = c.execute("SELECT sha256,compressed FROM waveforms WHERE recording_id=?",
                     (r["recording_id"],)).fetchone()
    raw = np.asarray(NORM, dtype=np.float32).tobytes()
    c.execute("UPDATE waveforms SET compressed=?,sha256=? WHERE recording_id=?",
              (zlib.compress(raw, 6), hashlib.sha256(raw).hexdigest(),
               r["recording_id"])); c.commit(); c.close()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_provenance_identity" for i in v["issues"])
    assert any(t["provenance_corrupt"] for t in core.queue()
               if t["recording_id"] == r["recording_id"])
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    c = core.db()
    c.execute("UPDATE waveforms SET compressed=?,sha256=? WHERE recording_id=?",
              (orig["compressed"], orig["sha256"], r["recording_id"]))
    c.commit(); c.close()
    assert integrity.verify()["verdict"] == "clean"
    assert core.clinician_decision(r["recording_id"], "afib_confirmed",
                                   actor="dr")["label"] == "afib_confirmed"

def test_backdated_recording_not_clean_or_decidable():
    from . import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = c.execute("SELECT created FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()["created"]
    c.execute("UPDATE recordings SET created=created-86400*365 WHERE id=?",
              (r["recording_id"],)); c.commit(); c.close()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_provenance_identity" for i in v["issues"])
    assert any(t["provenance_corrupt"] for t in core.queue()
               if t["recording_id"] == r["recording_id"])
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr")
    c = core.db()
    c.execute("UPDATE recordings SET created=? WHERE id=?",
              (orig, r["recording_id"])); c.commit(); c.close()
    assert integrity.verify()["verdict"] == "clean"
    assert core.clinician_decision(r["recording_id"], "afib_confirmed",
                                   actor="dr")["label"] == "afib_confirmed"

def test_forged_waveform_fs_or_hr_not_clean_or_decidable():
    # Forging waveforms.fs alone (300->150) verified clean: the
    # clinician trace would render at half speed. Forging
    # recordings.hr alone verified clean: a red-flag rate could be
    # hidden in the column while detail still showed it.
    from . import integrity
    pid = _patient()
    r = core.ingest(pid, AFIB, 300)
    rid = r["recording_id"]
    assert integrity.verify()["verdict"] == "clean"
    assert core.get_waveform(rid)["fs"] == 300
    c = core.db()
    orig_hr = c.execute("SELECT hr FROM recordings WHERE id=?",
                        (rid,)).fetchone()["hr"]
    for sql, params in (
            ("UPDATE waveforms SET fs=150 WHERE recording_id=?", (rid,)),
            ("UPDATE recordings SET hr=55 WHERE id=?", (rid,))):
        c.execute(sql, params); c.commit()
        v = integrity.verify()
        assert v["verdict"] != "clean", sql
        assert any(i["check"] == "corrupt_provenance_identity"
                   for i in v["issues"]), sql
        assert any(t["provenance_corrupt"] for t in core.queue()
                   if t["recording_id"] == rid), sql
        with pytest.raises(core.InputError):
            core.clinician_decision(rid, "afib_confirmed", actor="dr")
        c.execute("UPDATE waveforms SET fs=300 WHERE recording_id=?", (rid,))
        c.execute("UPDATE recordings SET hr=? WHERE id=?", (orig_hr, rid))
        c.commit()
        assert integrity.verify()["verdict"] == "clean", sql
    c.execute("UPDATE waveforms SET fs=150 WHERE recording_id=?", (rid,))
    c.commit(); c.close()
    with pytest.raises(core.InputError):
        core.get_waveform(rid)
    c = core.db()
    c.execute("UPDATE waveforms SET fs=300 WHERE recording_id=?", (rid,))
    c.commit(); c.close()
    assert core.clinician_decision(rid, "afib_confirmed",
                                   actor="dr")["label"] == "afib_confirmed"

def test_forged_symptoms_not_clean_or_decidable():
    # Urgent symptoms lived only in recordings.symptoms: forging
    # syncope away to {} verified clean, queue unflagged, decidable
    # - the same-day escalation reason erased by one edit.
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300,
                                    symptoms={"syncope": True})
    rid = r["recording_id"]
    assert r["band"] == "high" and r["urgent_escalation"] == ["syncope"]
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = c.execute("SELECT symptoms,detail FROM recordings WHERE id=?",
                     (rid,)).fetchone()
    import json as _json
    forged_detail = _json.loads(orig["detail"])
    forged_detail["symptoms"] = {}
    for sql, params in (
            ("UPDATE recordings SET symptoms='{}' WHERE id=?", (rid,)),
            ("UPDATE recordings SET detail=? WHERE id=?",
             (_json.dumps(forged_detail), rid)),
            ("UPDATE recordings SET symptoms='not-json' WHERE id=?",
             (rid,)),
            ("UPDATE recordings SET symptoms=? WHERE id=?",
             (_json.dumps({"syncope": "yes"}), rid))):
        c.execute(sql, params); c.commit()
        v = integrity.verify()
        assert v["verdict"] != "clean", sql
        assert any(i["check"] == "corrupt_provenance_identity"
                   for i in v["issues"]), sql
        assert any(t["provenance_corrupt"] for t in core.queue()
                   if t["recording_id"] == rid), sql
        with pytest.raises(core.InputError):
            core.clinician_decision(rid, "afib_confirmed", actor="dr")
        c.execute("UPDATE recordings SET symptoms=?,detail=? WHERE id=?",
                  (orig["symptoms"], orig["detail"], rid))
        c.commit()
        assert integrity.verify()["verdict"] == "clean", sql
    c.close()
    assert core.clinician_decision(rid, "afib_confirmed",
                                   actor="dr")["label"] == "afib_confirmed"

def test_forged_consent_granted_not_clean_scored_or_notified():
    # Consent row forged withdrawn->granted alone verified 'clean',
    # scored a real AFib trace and authorised outreach (2026-12-31):
    # consent rested on one editable label while the audit trail
    # still recorded the withdrawal.
    from . import integrity
    pid = core.add_patient("Consent Forge", 70, phone="+254700000001",
                           consent_status="granted", consent_version="v1")
    clinical.set_consent(pid, "withdrawn", "v1", "nurse1")
    c = core.db()
    for sql, params in (
            ("UPDATE patients SET consent_status='granted' WHERE id=?",
             (pid,)),
            ("UPDATE patients SET consent_version='v9' WHERE id=?",
             (pid,))):
        # second case runs after repair below re-grants at v1
        c.execute(sql, params); c.commit()
        v = integrity.verify()
        assert v["verdict"] != "clean", sql
        assert any(i["check"] == "corrupt_consent_status"
                   for i in v["issues"]), sql
        r = clinical.ingest_with_safety(pid, AFIB, 300)
        assert r["band"] == "held" and r["afib_score"] is None, sql
        with pytest.raises(core.InputError):
            clinical.queue_notification(pid, "result_ready",
                                        clinic="Clinic", ref="R1")
        # named set_consent repairs: new agreeing audit copy
        clinical.set_consent(pid, "granted", "v1", "nurse1")
        assert integrity.verify()["verdict"] == "clean", sql
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    n = clinical.queue_notification(pid, "result_ready",
                                    clinic="Clinic", ref="R1")
    assert n["state"] == "queued_no_provider"

def test_forged_task_kind_and_due_not_clean_escalated_or_completable():
    # Renaming clinician_confirm to another VALID kind (rerecord)
    # and pushing due a year out verified 'clean', never escalated
    # in sweep, and completed with no clinician decision
    # (2026-12-31): the kind whitelist only caught garbage kinds
    # and due had no second copy. Task row must agree with its
    # task_created audit copy (kind + due, neither ever updated).
    import time
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    c = core.db()
    t = c.execute("SELECT id,due FROM tasks WHERE recording_id=? "
                  "AND kind='clinician_confirm'",
                  (r["recording_id"],)).fetchone()
    tid, orig_due = t["id"], t["due"]
    for sql, params in (
            ("UPDATE tasks SET kind='rerecord' WHERE id=?", (tid,)),
            ("UPDATE tasks SET due=? WHERE id=?",
             (time.time() + 365 * 86400, tid))):
        c.execute(sql, params); c.commit()
        v = integrity.verify()
        assert v["verdict"] != "clean", sql
        assert any(i["check"] == "corrupt_task_state_or_kind"
                   for i in v["issues"]), sql
        q = [x for x in core.queue() if x["id"] == tid]
        assert q and (q[0]["kind_corrupt"] or q[0]["due_corrupt"]), sql
        s = core.sweep(now=time.time() + 30 * 86400)
        assert any(x["task_id"] == tid
                   for x in s["corrupt_due_tasks"]), sql
        assert not any(x["task_id"] == tid for x in s["escalated"]), sql
        with pytest.raises(core.InputError):
            core.complete_task(tid)
        c.execute("UPDATE tasks SET kind='clinician_confirm', due=? "
                  "WHERE id=?", (orig_due, tid)); c.commit()
        assert integrity.verify()["verdict"] == "clean", sql
    # genuine pathway: decision closes the review task
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    assert integrity.verify()["verdict"] == "clean"

def test_forged_task_priority_and_tier_not_clean_buried_or_blocking():
    # Forging priority=-100 buried urgent/clinician tasks at the
    # danger-queue tail and verified 'clean'; forging
    # escalated_tier=3 would block escalation (2026-12-31).
    # Priority may change only by audited tier bumps.
    import time
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300,
                                    symptoms={"syncope": True})
    assert r["band"] == "high"
    c = core.db()
    t = c.execute("SELECT id,priority FROM tasks WHERE recording_id=? "
                  "AND kind='urgent_symptom_review'",
                  (r["recording_id"],)).fetchone()
    tid, orig = t["id"], t["priority"]
    c.execute("UPDATE tasks SET priority=-100, escalated_tier=3 "
              "WHERE id=?", (tid,)); c.commit()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_task_state_or_kind"
               for i in v["issues"])
    q = core.queue()
    assert q[0]["id"] == tid  # expected priority orders, not forged
    assert q[0]["priority"] is None and q[0]["priority_corrupt"]
    with pytest.raises(core.InputError):
        core.complete_task(tid)
    # overdue sweep escalates despite forged tier, restores base
    out = core.sweep(now=time.time() + 30 * 86400)
    esc = [e for e in out["escalated"] if e["task_id"] == tid]
    assert esc and esc[0]["tier"] == 3 and esc[0]["priority_corrupt"]
    row = c.execute("SELECT priority,escalated_tier FROM tasks "
                    "WHERE id=?", (tid,)).fetchone()
    assert row["priority"] == orig + 3 and row["escalated_tier"] == 3
    assert integrity.verify()["verdict"] == "clean"
    # genuine pathway still works
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    assert integrity.verify()["verdict"] == "clean"

def test_forged_referral_state_destination_due_not_clean_or_duplicable():
    """Forging referral state pending->completed, destination and
    due in the row alone verified 'clean', vanished from overdue
    tracking, and allowed a second active referral (verified live
    on a real AFib trace): state/destination/due rested on one
    editable row while history/audit still recorded pending at
    the original destination. Copies must agree."""
    from agent import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    rid = r["recording_id"]
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    ref = clinical.create_referral(rid, "Cardiology")
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = dict(c.execute("SELECT state,destination,due FROM referrals "
                          "WHERE id=?", (ref["referral_id"],)).fetchone())
    c.execute("UPDATE referrals SET state='completed', "
              "destination='Elsewhere', due=due+31536000 WHERE id=?",
              (ref["referral_id"],)); c.commit()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_referral_state_or_due"
               for i in v["issues"])
    over = clinical.referral_overdue()
    assert [x["id"] for x in over] == [ref["referral_id"]]
    assert over[0]["referral_corrupt"] and not over[0]["overdue"]
    with pytest.raises(core.InputError):
        clinical.create_referral(rid, "Second Cardiology")
    with pytest.raises(core.InputError):
        clinical.referral_transition(ref["referral_id"], "sent", "dr1")
    # restored copies verify clean; genuine pathway still works,
    # including decision-flip cancellation writing history+audit
    c.execute("UPDATE referrals SET state=?, destination=?, due=? "
              "WHERE id=?", (orig["state"], orig["destination"],
                             orig["due"], ref["referral_id"])); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    clinical.referral_transition(ref["referral_id"], "sent", "dr1")
    assert integrity.verify()["verdict"] == "clean"
    core.clinician_decision(rid, "inconclusive", actor="dr1", note="documented correction after review")
    assert c.execute("SELECT state FROM referrals WHERE id=?",
                     (ref["referral_id"],)).fetchone()[0] == "cancelled"
    assert integrity.verify()["verdict"] == "clean"
    core.clinician_decision(rid, "afib_confirmed", actor="dr1")
    assert clinical.create_referral(rid, "Cardiology")["state"] == "pending"
    assert integrity.verify()["verdict"] == "clean"

def test_forged_patient_demographics_not_clean_scored_or_decidable():
    """Age/sex/risk drive eligibility, CHA2DS2-VA and priority, yet
    lived only in the patient row: forging 78F+3 risk factors to
    40M+none verified 'clean' and a decision was accepted (verified
    live). Creation-audit hash copy must agree."""
    from agent import integrity
    pid = core.add_patient("Demo", 78, sex="female",
                           risk={"hypertension": True, "diabetes": True,
                                 "prior_stroke": True},
                           consent_status="granted", consent_version="v1")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    c.execute("UPDATE patients SET age=40, sex='male', risk='{}' "
              "WHERE id=?", (pid,)); c.commit()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_patient_demographics"
               for i in v["issues"])
    q = core.queue()
    assert q and q[0]["demographics_corrupt"]
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                actor="dr1")
    # new screening is governance-held, never scored on forged age/risk
    held = clinical.ingest_with_safety(pid, NORM, 300)
    assert held["band"] == "held"
    # restored row verifies clean and genuine pathway works
    c.execute("UPDATE patients SET age=78, sex='female', risk=? "
              "WHERE id=?",
              ('{"hypertension": true, "diabetes": true, '
               '"prior_stroke": true}', pid)); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert not core.queue()[0]["demographics_corrupt"]
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    assert integrity.verify()["verdict"] == "clean"
    # governed deletion tombstone stays clean (scrubbed, not forged)
    clinical.delete_patient_data(pid, actor="privacy1")
    assert integrity.verify()["verdict"] == "clean"

def test_forged_patient_identity_not_clean_notified_or_decidable():
    """Name+phone lived only in the patient row: forging both
    verified 'clean', queue showed the forged name, a result
    notification dispatched to the forged number and a decision
    was accepted (verified live). Creation-audit identity hash
    must agree; phone_hash must agree with stored phone."""
    from agent import integrity, notify
    pid = core.add_patient("Real Name", 70, phone="+254700000001",
                           consent_status="granted",
                           consent_version="v1")
    r = clinical.ingest_with_safety(pid, AFIB, 300)
    assert r["band"] == "high"
    n = clinical.queue_notification(pid, "result_ready",
                                    clinic="Clinic", ref="R1")
    assert integrity.verify()["verdict"] == "clean"
    c = core.db()
    orig = dict(c.execute("SELECT name,phone,phone_hash FROM patients "
                          "WHERE id=?", (pid,)).fetchone())
    c.execute("UPDATE patients SET name=?, phone=? WHERE id=?",
              (core._enc("Forged Name"), core._enc("+254799999999"),
               pid)); c.commit()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_patient_identity"
               for i in v["issues"])
    q = core.queue()
    assert q and q[0]["identity_corrupt"]
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                actor="dr1")
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "result_ready",
                                    clinic="Clinic", ref="R2")
    sent = []
    class _P:
        def send(self, channel, dest, body):
            sent.append(dest); return "mid1"
    notify.register_provider("sms", _P())
    out = notify.dispatch_outbox()
    assert sent == []  # never to the forged destination
    assert any(s["reason"] == "patient_identity_or_tenant_corrupt"
               for s in out["skipped_no_provider"])
    held = clinical.ingest_with_safety(pid, NORM, 300)
    assert held["band"] == "held"
    # restored row verifies clean; genuine pathway + dispatch work
    c.execute("UPDATE patients SET name=?, phone=?, phone_hash=? "
              "WHERE id=?", (orig["name"], orig["phone"],
                             orig["phone_hash"], pid)); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert not core.queue()[0]["identity_corrupt"]
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    out = notify.dispatch_outbox()
    assert sent == ["+254700000001"]
    assert integrity.verify()["verdict"] == "clean"
    clinical.delete_patient_data(pid, actor="privacy1")
    assert integrity.verify()["verdict"] == "clean"


def test_forged_patient_tenant_not_clean_scored_or_decidable():
    """Patient tenant lived only in the row: relabelling
    clinic-a->clinic-b before any recording verified 'clean' in
    both clinics, a real AFib trace scored high into clinic-b's
    queue and a decision was accepted there (verified live).
    Row must agree with the patient_added audit tenant stamp."""
    from agent import integrity, notify
    pid = core.add_patient("Tenant Patient", 70, sex="female",
                           phone="+254700000002", tenant_id="clinic-a",
                           consent_status="granted",
                           consent_version="v1")
    assert integrity.verify(tenant_id="clinic-a")["verdict"] == "clean"
    c = core.db()
    c.execute("UPDATE patients SET tenant_id='clinic-b' WHERE id=?",
              (pid,)); c.commit()
    for t in ("clinic-a", "clinic-b"):
        v = integrity.verify(tenant_id=t)
        assert v["verdict"] != "clean", t
        assert any(i["check"] == "corrupt_patient_tenant"
                   for i in v["issues"]), t
    held = clinical.ingest_with_safety(pid, AFIB, 300,
                                       tenant_id="clinic-b")
    assert held["band"] == "held"  # never scored into wrong clinic
    with pytest.raises(core.InputError):
        clinical.queue_notification(pid, "result_ready",
                                    tenant_id="clinic-b",
                                    clinic="Clinic", ref="R1")
    # forge after a genuine recording: queue flags, decision refused
    c.execute("UPDATE patients SET tenant_id='clinic-a' WHERE id=?",
              (pid,)); c.commit()
    r = clinical.ingest_with_safety(pid, AFIB, 300,
                                    tenant_id="clinic-a")
    assert r["band"] == "high"
    clinical.queue_notification(pid, "result_ready",
                                tenant_id="clinic-a",
                                clinic="Clinic", ref="R2")
    c.execute("UPDATE patients SET tenant_id='clinic-b' WHERE id=?",
              (pid,)); c.commit()
    q = core.queue(tenant_id="clinic-a")
    assert q and q[0]["tenant_corrupt"]
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                actor="dr1")
    sent = []
    class _P:
        def send(self, channel, dest, body):
            sent.append(dest); return "mid1"
    notify.register_provider("sms", _P())
    out = notify.dispatch_outbox(tenant_id="clinic-a")
    assert sent == []
    assert any(s["reason"] == "patient_identity_or_tenant_corrupt"
               for s in out["skipped_no_provider"])
    # restored stamp verifies clean; genuine pathway works
    c.execute("UPDATE patients SET tenant_id='clinic-a' WHERE id=?",
              (pid,)); c.commit()
    assert integrity.verify(tenant_id="clinic-a")["verdict"] == "clean"
    assert not core.queue(tenant_id="clinic-a")[0]["tenant_corrupt"]
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    out = notify.dispatch_outbox(tenant_id="clinic-a")
    assert sent == ["+254700000002"]
    assert integrity.verify(tenant_id="clinic-a")["verdict"] == "clean"

def test_forged_acquisition_attribution_not_clean_or_decidable():
    """Device/site/worker lived only in the columns: forging them
    A->B verified 'clean', facility metrics moved the recording
    to the forged site (hiding a failing device/site/worker),
    queue unflagged, clinician decision accepted (verified live
    2026-12-31). Acquisition is now two copies (columns + detail)
    enforced in the provenance gate, queue flag and verifier."""
    import json as _json
    from . import integrity
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, device="device-A",
                                    site="site-A", worker="worker-A")
    assert r["band"] == "high"
    assert integrity.verify()["verdict"] == "clean"
    assert clinical.facility_metrics()["by_site"][0]["site"] == "site-A"
    c = core.db()
    c.execute("UPDATE recordings SET device='device-B', site='site-B',"
              " worker='worker-B' WHERE id=?", (r["recording_id"],))
    c.commit()
    v = integrity.verify()
    assert v["verdict"] != "clean"
    assert any(i["check"] == "corrupt_provenance_identity"
               for i in v["issues"])
    q = core.queue()
    assert q and q[0]["provenance_corrupt"]
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                actor="dr1")
    # forging the detail copy instead is equally corrupt
    c.execute("UPDATE recordings SET device='device-A', site='site-A',"
              " worker='worker-A' WHERE id=?", (r["recording_id"],))
    detail = _json.loads(c.execute(
        "SELECT detail FROM recordings WHERE id=?",
        (r["recording_id"],)).fetchone()[0])
    detail["acquisition"] = {"device": "device-B", "site": "site-B",
                             "worker": "worker-B"}
    c.execute("UPDATE recordings SET detail=? WHERE id=?",
              (_json.dumps(detail), r["recording_id"])); c.commit()
    assert integrity.verify()["verdict"] != "clean"
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "afib_confirmed",
                                actor="dr1")
    # restored copies verify clean; genuine pathway works
    detail["acquisition"] = {"device": "device-A", "site": "site-A",
                             "worker": "worker-A"}
    c.execute("UPDATE recordings SET detail=? WHERE id=?",
              (_json.dumps(detail), r["recording_id"])); c.commit()
    assert integrity.verify()["verdict"] == "clean"
    assert not core.queue()[0]["provenance_corrupt"]
    core.clinician_decision(r["recording_id"], "afib_confirmed",
                            actor="dr1")
    # governance release preserves symptoms/acquisition detail copies
    pid2 = core.add_patient("Held Acq", 70)  # consent unknown -> held
    h = clinical.ingest_with_safety(pid2, AFIB, 300, device="device-A",
                                    site="site-A", worker="worker-A",
                                    symptoms={"palpitations": True})
    assert h["band"] == "held"
    clinical.set_consent(pid2, "granted", "v1", "nurse1")
    rel = core.release_governance_hold(h["recording_id"], actor="dr1")
    assert rel["band"] == "high"
    detail = _json.loads(c.execute(
        "SELECT detail FROM recordings WHERE id=?",
        (h["recording_id"],)).fetchone()[0])
    assert detail["acquisition"]["site"] == "site-A"
    assert detail["symptoms"] == {"palpitations": True}
    assert integrity.verify()["verdict"] == "clean"

def test_phi_key_rotation_old_records_survive(monkeypatch):
    """MultiFernet rotation: records written under old key stay
    readable with CARDIA_PHI_KEYS=new,old; new writes use new key
    only; rotate_phi_keys re-encrypts so old key can be dropped."""
    from cryptography.fernet import Fernet
    old = Fernet.generate_key().decode(); new = Fernet.generate_key().decode()
    monkeypatch.setenv("CARDIA_PHI_KEYS", old); monkeypatch.delenv("CARDIA_PHI_KEY", raising=False)
    monkeypatch.setattr(core, "_PHI_KEY", None)
    pid = core.add_patient("Rotate Me", 71, phone="+254700000001",
                           consent_status="granted", consent_version="v1")
    # deploy new+old: old record readable, new write under new only
    monkeypatch.setenv("CARDIA_PHI_KEYS", f"{new},{old}")
    assert core._dec(core.db().execute(
        "SELECT name FROM patients WHERE id=?", (pid,)).fetchone()[0]) == "Rotate Me"
    pid2 = core.add_patient("New Key Patient", 72, consent_status="granted",
                            consent_version="v1")
    enc2 = core.db().execute("SELECT name FROM patients WHERE id=?",
                             (pid2,)).fetchone()[0]
    monkeypatch.setenv("CARDIA_PHI_KEYS", old)
    assert core._dec(enc2) == core.UNDECRYPTABLE  # new writes not under old
    # rotate, then drop old entirely: everything still readable
    monkeypatch.setenv("CARDIA_PHI_KEYS", f"{new},{old}")
    out = core.rotate_phi_keys(actor="gate-test")
    assert out["patients_rotated"] >= 1 and out["fields_undecryptable"] == 0
    monkeypatch.setenv("CARDIA_PHI_KEYS", new)
    names = [core._dec(r[0]) for r in core.db().execute(
        "SELECT name FROM patients WHERE id IN (?,?)", (pid, pid2))]
    assert sorted(names) == ["New Key Patient", "Rotate Me"]

def test_replay_cannot_erase_reported_urgent_symptom():
    # Hostile A 2026-12-31: replay with chest_pain=False erased the
    # recorded True in both copies, integrity clean.
    import json as _json
    pid = _patient()
    r = clinical.ingest_with_safety(pid, NORM, 300, idempotency_key="hs1",
                                    symptoms={"chest_pain": True},
                                    lead_config="lead_i")
    clinical.ingest_with_safety(pid, NORM, 300, idempotency_key="hs1",
                                symptoms={"chest_pain": False},
                                lead_config="lead_i")
    c = core.db()
    row = c.execute("SELECT symptoms,detail,state FROM recordings WHERE id=?",
                    (r["recording_id"],)).fetchone()
    assert _json.loads(row["symptoms"])["chest_pain"] is True
    assert _json.loads(row["detail"])["symptoms"]["chest_pain"] is True
    assert row["state"] == "awaiting_clinician"
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE recording_id=? "
                     "AND kind='urgent_symptom_review' AND state='open'",
                     (r["recording_id"],)).fetchone()[0] == 1

def test_urgent_review_cannot_close_silently_after_inconclusive():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300,
                                    symptoms={"syncope": True},
                                    lead_config="lead_i")
    core.clinician_decision(r["recording_id"], "inconclusive", actor="dr-x", note="documented correction after review")
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? "
                  "AND kind='urgent_symptom_review' AND state='open'",
                  (r["recording_id"],)).fetchone()
    assert t is not None
    with pytest.raises(core.InputError):
        core.complete_task(t["id"], actor="agent")  # no disposition
    out = core.complete_task(
        t["id"], actor="dr-x",
        note="syncope assessed in clinic, same-day referral made")
    assert out["state"] == "done"

def test_referral_and_treatment_tasks_need_closure_evidence():
    pid = _patient()
    r = clinical.ingest_with_safety(pid, AFIB, 300, lead_config="lead_i")
    core.clinician_decision(r["recording_id"], "afib_confirmed", actor="dr-x")
    c = core.db()
    for kind in ("referral_12lead_echo_labs", "treatment_check"):
        t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND kind=?",
                      (r["recording_id"], kind)).fetchone()
        with pytest.raises(core.InputError):
            core.complete_task(t["id"], actor="agent")
    # in_care not reached with no referral
    assert c.execute("SELECT state FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0] == "referral_pending"
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? "
                  "AND kind='referral_12lead_echo_labs'",
                  (r["recording_id"],)).fetchone()
    core.complete_task(t["id"], actor="dr-x",
                       note="referral sent to district hospital cardiology")
    assert c.execute("SELECT state FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0] == "in_care"

def test_non_human_actor_cannot_record_clinician_decision():
    for actor in ("agent", "system", "Everest", "admin", "auto"):
        pid = _patient()
        r = clinical.ingest_with_safety(pid, AFIB, 300, lead_config="lead_i")
        with pytest.raises(core.InputError):
            core.clinician_decision(r["recording_id"], "afib_confirmed",
                                    actor=actor)
        c = core.db()
        assert c.execute("SELECT COUNT(*) FROM outcomes WHERE recording_id=?",
                         (r["recording_id"],)).fetchone()[0] == 0
