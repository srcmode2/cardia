import os, tempfile, time
# DB isolation owned by conftest.py (per-test temp DB)
import pytest
from scipy.io import loadmat
from agent import core, clinical
from agent.protocol import PROTOCOL_VERSION, PREPROCESSING_VERSION

def load(n): return loadmat(f"data/training2017/{n}.mat")["val"][0].astype(float).tolist()

@pytest.fixture()  # per-test: DB is isolated per test
def pid(): return core.add_patient("Integrity Test", age=72, sex="M", risk={}, consent_status="granted")

def test_every_recording_stamps_model_protocol_environment(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    assert r["model_version"].startswith("cardia-v2-onnx-")
    assert r["protocol_version"] == PROTOCOL_VERSION
    assert r["preprocessing_version"] == PREPROCESSING_VERSION
    assert r["thresholds_locked"] == {"quality": 0.05, "borderline": 0.05, "high": 0.15}
    assert r["environment"] == "clinical"
    row = core.db().execute("SELECT environment,model_version,protocol_version FROM recordings WHERE id=?",
                            (r["recording_id"],)).fetchone()
    assert tuple(row) == ("clinical", r["model_version"], PROTOCOL_VERSION)

def test_research_recording_never_enters_clinical_queue(pid):
    before = {t["recording_id"] for t in core.queue(limit=500)}
    # urgent symptoms in research env: rejected, never silently dropped
    with pytest.raises(core.InputError):
        clinical.ingest_with_safety(pid, load("A00004"), 300, environment="research",
                                    symptoms={"chest_pain": True})
    r = clinical.ingest_with_safety(pid, load("A00004"), 300, environment="research")
    assert r["environment"] == "research"
    after = {t["recording_id"] for t in core.queue(limit=500)}
    assert r["recording_id"] not in after
    assert after <= before | after  # no new clinical task for research record

def test_bad_environment_rejected(pid):
    with pytest.raises(core.InputError):
        core.ingest(pid, load("A00001"), 300, environment="production-ish")

def test_borderline_repeat_schedule_reconciled(pid):
    from agent.protocol import DEFAULT_PROTOCOL
    assert DEFAULT_PROTOCOL["repeat_days_borderline"] == [2, 4]
    # real borderline record (OOF-selected, verified live band below)
    found = None
    for name in ["A00066","A00070","A00109","A00115","A00121","A00186"]:
        r = clinical.ingest_with_safety(pid, load(name), 300, environment="research")
        if r["band"] == "borderline":
            found = name; break
    assert found, "no borderline among OOF candidates - investigate, do not fake"
    t0 = time.time()
    r = clinical.ingest_with_safety(pid, load(found), 300)
    assert r["band"] == "borderline"
    tasks = [t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]]
    repeats = [t for t in tasks if t["kind"] == "repeat_recording"]
    assert len(repeats) == 2
    dues = sorted(round((t["due"] - t0) / 86400) for t in repeats)
    assert dues == [2, 4], dues
    assert all(f"day +{d}" in t["detail"] for t, d in zip(
        sorted(repeats, key=lambda x: x["due"]), [2, 4]))

def test_urgent_symptom_overrides_low_score_priority(pid):
    r = clinical.ingest_with_safety(pid, load("A00001"), 300, symptoms={"syncope": True})
    tasks = [t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]]
    urgent = [t for t in tasks if t["kind"] == "urgent_symptom_review"]
    assert urgent and urgent[0]["priority"] >= 10.0
    assert r["band"] == "low"  # score did not suppress escalation

def test_incomplete_cha_never_zero_and_unknown_risk_raises_priority():
    from agent.reasoning import cha2ds2_vasc
    out = cha2ds2_vasc(None, None, {})
    assert out["status"] == "incomplete" and out["score"] is None and out["missing_inputs"]
    p_unknown = core.add_patient("Unknown Risk", age=None, risk={})
    p_known_low = core.add_patient("Known Low", age=50, risk={
        "hypertension": False, "diabetes": False, "prior_stroke": False,
        "heart_failure": False, "vascular": False})
    c = core.db()
    wu = core.risk_weight(c.execute("SELECT * FROM patients WHERE id=?", (p_unknown,)).fetchone())
    wk = core.risk_weight(c.execute("SELECT * FROM patients WHERE id=?", (p_known_low,)).fetchone())
    assert wu > wk, (wu, wk)

def test_duplicate_ingest_no_duplicate_tasks(pid):
    key = "dup-test-" + str(time.time())
    r1 = clinical.ingest_with_safety(pid, load("A00004"), 300, idempotency_key=key,
                                     symptoms={"chest_pain": True})
    n1 = len([t for t in core.queue(limit=500) if t["recording_id"] == r1["recording_id"]])
    r2 = clinical.ingest_with_safety(pid, load("A00004"), 300, idempotency_key=key,
                                     symptoms={"chest_pain": True})
    assert r2.get("idempotent_replay") and r2["recording_id"] == r1["recording_id"]
    n2 = len([t for t in core.queue(limit=500) if t["recording_id"] == r1["recording_id"]])
    assert n1 == n2 and n1 >= 1

def test_failed_notification_never_closes_tasks(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300, symptoms={"chest_pain": True})
    before = len([t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]])
    n = clinical.queue_notification(pid, "result_ready", clinic="Clinic", ref="R9")
    out = None
    for _ in range(3):
        out = clinical.notification_failed(n["notification_id"], "provider timeout")
    assert out["state"] == "failed_escalated" and out["attempts"] == 3
    after = len([t for t in core.queue(limit=500) if t["recording_id"] == r["recording_id"]])
    assert after == before >= 1

def test_integrity_verifier_clean_and_environment_aware(pid):
    from agent import integrity
    clinical.ingest_with_safety(pid, load("A00001"), 300, environment="research")
    v = integrity.verify()
    checks = {i["check"] for i in v["issues"]}
    assert "research_in_clinical_queue" not in checks
    assert "unreadable_scored" not in checks

def test_stats_exclude_research_and_scope_tenant(pid):
    before = core.stats()["recordings"]
    clinical.ingest_with_safety(pid, load("A00001"), 300, environment="research")
    assert core.stats()["recordings"] == before
    assert core.stats(tenant_id="no-such-tenant")["recordings"] == 0

def test_backup_restore_drill(pid, tmp_path):
    from agent import backup
    clinical.ingest_with_safety(pid, load("A00001"), 300)
    dest = str(tmp_path / "backup.db")
    b = backup.backup(dest)
    assert b["bytes"] > 0 and len(b["sha256"]) == 64
    v = backup.verify_restore(dest)
    assert v["restorable"] and v["counts"]["recordings"] >= 1

def test_stats_programme_facility_clinical_tenant_scope(pid):
    before = core.stats(tenant_id="default")["recordings"]
    clinical.ingest_with_safety(pid, load("A00004"), 300, environment="research")
    after = core.stats(tenant_id="default")
    assert after["recordings"] == before  # research never inflates clinical stats
    assert after["environment"] == "clinical"
    other = core.stats(tenant_id="no-such-tenant")
    assert other["recordings"] == 0 and other["open_tasks"] == 0
    pr = clinical.programme_report("default")
    assert pr["environment"] == "clinical"
    assert sum(s["n"] for s in pr["states"]) == after["recordings"]
    fm = clinical.facility_metrics("default")
    assert fm["environment"] == "clinical"
    assert sum(s["recordings"] for s in fm["by_site"]) == after["recordings"]
    assert clinical.facility_metrics("no-such-tenant")["by_site"] == []

def test_duplicate_candidates_use_phone_hash():
    a = core.add_patient("Dup Hash", age=60, sex="F", phone="+254 700 111 222")
    b = core.add_patient("Dup Hash", age=60, sex="F", phone="00254700111222")
    row = core.db().execute("SELECT phone_hash FROM patients WHERE id=?", (a,)).fetchone()
    assert row["phone_hash"] and "700" not in row["phone_hash"]
    pairs = {(x["a"], x["b"]) for x in clinical.duplicate_candidates()}
    assert (a, b) in pairs or (b, a) in pairs
    assert core.phone_hash(None) is None and core.phone_hash("") is None

def test_fk_triggers_reject_orphans():
    import sqlite3
    c = core.db()
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO tasks(id,recording_id,patient_id,kind,priority,due,state,detail,created) "
                  "VALUES('orphan1','no-rec','no-pat','clinician_confirm',1,0,'open','',0)")
    c.rollback()
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO waveforms VALUES('no-rec',300,'x',x'00')")
    c.rollback()

def test_delete_patient_data_leaves_no_orphans():
    p = core.add_patient("Delete Me", age=50)
    r = clinical.ingest_with_safety(p, load("A00004"), 300)
    clinical.delete_patient_data(p, "test-actor")
    c = core.db()
    for tbl in ("recordings",):
        assert c.execute(f"SELECT COUNT(*) n FROM {tbl} WHERE patient_id=?", (p,)).fetchone()["n"] == 0
    for tbl in ("waveforms", "tasks", "outcomes", "outcome_history", "inference_provenance"):
        assert c.execute(f"SELECT COUNT(*) n FROM {tbl} WHERE recording_id=?",
                         (r["recording_id"],)).fetchone()["n"] == 0, tbl

def test_notification_dispatch_no_provider_is_honest_noop():
    from agent import notify
    p = core.add_patient("Notify Test", phone="+254700000001", consent_status="granted", consent_version="v1")
    n = clinical.queue_notification(p, "appointment_reminder", when="tomorrow", clinic="Clinic", ref="R1")
    out = notify.dispatch_outbox()
    assert n["notification_id"] in {s["notification_id"] for s in out["skipped_no_provider"]}
    row = core.db().execute("SELECT state FROM notifications WHERE id=?",
                            (n["notification_id"],)).fetchone()
    assert row["state"] == "queued_no_provider"  # never fake-sent

def test_notification_dispatch_provider_success_and_failure():
    from agent import notify
    class StubProvider:  # test double for the provider interface only
        def __init__(self, fail=False): self.fail = fail; self.calls = []
        def send(self, channel, destination, body):
            self.calls.append((channel, destination))
            if self.fail: raise RuntimeError("provider down")
            return "msg-123"
    p = core.add_patient("Notify Two", phone="+254700000002", consent_status="granted", consent_version="v1")
    n = clinical.queue_notification(p, "appointment_reminder", when="tomorrow", clinic="Clinic", ref="R1")
    notify.register_provider("sms", StubProvider())
    try:
        out = notify.dispatch_outbox()
        assert any(s["notification_id"] == n["notification_id"] for s in out["sent"])
        row = core.db().execute("SELECT state,provider_message_id FROM notifications WHERE id=?",
                                (n["notification_id"],)).fetchone()
        assert tuple(row) == ("sent", "msg-123")
        n2 = clinical.queue_notification(p, "appointment_reminder", when="friday", clinic="Clinic", ref="R2")
        notify.register_provider("sms", StubProvider(fail=True))
        out2 = notify.dispatch_outbox()
        assert any(f["notification_id"] == n2["notification_id"] for f in out2["failed"])
        row2 = core.db().execute("SELECT state,attempts FROM notifications WHERE id=?",
                                 (n2["notification_id"],)).fetchone()
        assert row2["state"] == "failed_retry_pending" and row2["attempts"] == 1
    finally:
        notify._PROVIDERS.pop("sms", None)

def test_waveform_viewer_peak_preserving_and_honest_units():
    html = open("static/clinician.html").read()
    assert "peak-preserving" in html and "uncalibrated" in html
    assert "sha256" in html and "Waveform unavailable" in html
    assert "Math.min(...s)" not in html  # spread on long traces can crash

def test_audit_export_tenant_isolated():
    c = core.db()
    core.audit(c, "tester", "tenant_probe", "entity-x", "probe", tenant_id="clinicB")
    c.commit()
    assert any(r["action"] == "tenant_probe" for r in clinical.audit_export("clinicB"))
    assert not any(r["action"] == "tenant_probe" for r in clinical.audit_export("default"))

def test_audit_hash_chain_detects_tampering():
    from agent import integrity
    c = core.db()
    core.audit(c, "tester", "chain_probe", "entity-chain", "original", tenant_id="default")
    c.commit()
    v = integrity.verify()
    assert v["audit_chain_breaks"] == 0 and v["audit_chained"] >= 1
    row = c.execute("SELECT id,detail FROM audit WHERE action='chain_probe' ORDER BY id DESC LIMIT 1").fetchone()
    c.execute("UPDATE audit SET detail='tampered' WHERE id=?", (row["id"],)); c.commit()
    assert integrity.verify()["audit_chain_breaks"] >= 1
    c.execute("UPDATE audit SET detail=? WHERE id=?", (row["detail"], row["id"])); c.commit()
    assert integrity.verify()["audit_chain_breaks"] == 0

def test_sweep_escalates_once_per_tier(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    c = core.db()
    t = c.execute("SELECT id,priority FROM tasks WHERE recording_id=? AND state='open' "
                  "ORDER BY priority DESC LIMIT 1", (r["recording_id"],)).fetchone()
    # overdue by time passing, never by rewriting due (creation-
    # copy protected): due is +24h, so +4d is ~3d overdue, tier 2
    _now = time.time() + 4*86400
    first = [e for e in core.sweep(now=_now)["escalated"] if e["task_id"] == t["id"]]
    second = [e for e in core.sweep(now=_now)["escalated"] if e["task_id"] == t["id"]]
    assert len(first) == 1 and first[0]["tier"] == 2 and second == []
    row = c.execute("SELECT priority,escalated_tier FROM tasks WHERE id=?", (t["id"],)).fetchone()
    assert row["escalated_tier"] == 2 and row["priority"] == t["priority"] + 2

def test_cancelled_task_cannot_be_completed_and_bad_label_rejected(pid):
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    c = core.db()
    t = c.execute("SELECT id FROM tasks WHERE recording_id=? AND state='open' LIMIT 1",
                  (r["recording_id"],)).fetchone()
    c.execute("UPDATE tasks SET state='cancelled' WHERE id=?", (t["id"],)); c.commit()
    with pytest.raises(core.InputError):
        core.complete_task(t["id"])
    with pytest.raises(core.InputError):
        core.clinician_decision(r["recording_id"], "probably_afib")

def test_patient_and_recording_input_validation():
    for bad in (lambda: core.add_patient(""),
                lambda: core.add_patient("X", age=True),
                lambda: core.add_patient("X", age=200),
                lambda: core.add_patient("X", risk={"hypertension": "yes"}),
                lambda: core.validate_recording(["a"] * 2000, 300),
                lambda: core.validate_recording([0.1, -0.1] * 1000, float("nan")),
                lambda: core.validate_recording([0.1, -0.1] * 1000, True)):
        with pytest.raises(core.InputError):
            bad()
    assert core.add_patient("Valid Unknowns", age=None, sex=None, risk={})

def test_api_security_headers_and_bad_content_length():
    from fastapi.testclient import TestClient
    from agent.api import app
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/health")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    r2 = c.post("/patients", content=b"{}", headers={
        "content-type": "application/json", "content-length": "not-a-number"})
    assert r2.status_code in (400, 422)  # never 500

def test_integrity_endpoint_shape():
    from fastapi.testclient import TestClient
    from .api import app
    r = TestClient(app).get("/programme/integrity", headers={"X-API-Key": "ak"})
    assert r.status_code == 200
    body = r.json()
    assert "issues" in body and isinstance(body["issues"], list)

def test_risk_weight_float_boundary_unknown_factors():
    # Regression: 1.0 + 0.2*5 sequentially = 1.9999999999999998 < 2.0,
    # so all-unknown risk never triggered low-band repeat protocol.
    p = core.add_patient("Boundary Test", age=50, sex="F", risk={},
                         consent_status="granted")
    c = core.db()
    w = core.risk_weight(c.execute("SELECT * FROM patients WHERE id=?", (p,)).fetchone())
    assert w == 2.0 and w >= 2.0
    # Real low-band record A00001 must now schedule day +2/+4 repeats.
    r = clinical.ingest_with_safety(p, load("A00001"), 300)
    assert r["band"] == "low", r
    assert r.get("repeat_protocol") == [2, 4], r
    kinds = [t["kind"] for t in core.queue(limit=500)
             if t["recording_id"] == r["recording_id"]]
    assert kinds.count("repeat_recording") == 2, kinds

def test_audit_export_limit_clamped_and_duplicates_grouped():
    pid = core.add_patient("Dup A", 70, phone="+254700000001",
                           tenant_id="clinicA", consent_status="granted")
    core.add_patient("Dup A", 70, phone="+254700000001",
                     tenant_id="clinicA", consent_status="granted")
    core.add_patient("Other", 40, phone="+254700000002",
                     tenant_id="clinicA", consent_status="granted")
    pairs = clinical.duplicate_candidates("clinicA")
    assert len(pairs) == 1 and pairs[0]["match_score"] == 5
    assert len(clinical.duplicate_candidates("clinicA", limit=1)) == 1
    # LIMIT -1 must not mean unlimited in core
    assert len(clinical.audit_export("clinicA", -1)) == 1
    assert len(clinical.audit_export("clinicA", 10**9)) <= 5000

def test_integrity_waveform_check_tenant_scoped():
    import numpy as np
    from . import integrity
    afib = list(np.loadtxt("data/ecg_afib_real.csv", delimiter=",", skiprows=1))
    pid = core.add_patient("Tenant B", 70, tenant_id="clinicB",
                           consent_status="granted")
    r = clinical.ingest_with_safety(pid, afib, 300, tenant_id="clinicB")
    c = core.db()
    c.execute("UPDATE waveforms SET sha256='tampered' WHERE recording_id=?",
              (r["recording_id"],))
    c.commit()
    a_checks = {i["check"] for i in integrity.verify("clinicA")["issues"]}
    b_checks = {i["check"] for i in integrity.verify("clinicB")["issues"]}
    assert "waveform_hash_mismatch" not in a_checks
    assert "waveform_hash_mismatch" in b_checks

def test_backup_symlink_to_live_db_refused(tmp_path):
    import os as _os
    from agent import backup
    link = str(tmp_path / "link.db")
    _os.symlink(_os.path.abspath(core.DB), link)
    with pytest.raises(core.InputError):
        backup.backup(link)
    with pytest.raises(core.InputError):
        backup.verify_restore(str(tmp_path / "missing.db"))

def test_corrupt_recording_band_score_state_not_verified_clean(pid):
    from . import integrity
    r = clinical.ingest_with_safety(pid, load("A00004"), 300)
    assert r["band"] == "high"
    checks = lambda: {i["check"] for i in integrity.verify()["issues"]}
    assert "corrupt_recording_band_score_state" not in checks()
    c = core.db()
    for sql in ("UPDATE recordings SET band='low'",  # score stays ~0.79
                "UPDATE recordings SET band='weird'",
                "UPDATE recordings SET band='high', afib_score='x'",
                "UPDATE recordings SET band='high', afib_score=5.0",
                "UPDATE recordings SET band='high', afib_score=0.79, state='closed_routine'",
                "UPDATE recordings SET state='weird_state'"):
        c.execute(sql); c.commit()
        assert "corrupt_recording_band_score_state" in checks(), sql
        # restore exact score: detail/provenance copies must agree
        c.execute("UPDATE recordings SET band='high', afib_score=?, "
                  "state='awaiting_clinician'", (r["afib_score"],)); c.commit()
    assert "corrupt_recording_band_score_state" not in checks()

def test_detail_and_provenance_tamper_not_verified_clean(pid):
    # Detail JSON and provenance are second/third copies of
    # band/score/thresholds; detail is what idempotent replay reads.
    # Tampering either alone verified 'clean' and replay returned the
    # forged low result (verified live on real A00004).
    import json as _json
    from . import integrity
    r = clinical.ingest_with_safety(pid, load("A00004"), 300,
                                    idempotency_key="detail-k")
    assert r["band"] == "high"
    checks = lambda: {i["check"] for i in integrity.verify()["issues"]}
    assert "corrupt_recording_band_score_state" not in checks()
    assert "corrupt_provenance_band_score_thresholds" not in checks()
    c = core.db()
    orig_detail = c.execute("SELECT detail FROM recordings WHERE id=?",
                            (r["recording_id"],)).fetchone()[0]
    d = _json.loads(orig_detail)
    for mutate in (
            lambda d: d.update(band="low"),
            lambda d: d.update(afib_score=0.01),
            lambda d: d.update(quality_score=0.99),
            lambda d: d["thresholds_locked"].update(high=0.99)):
        dd = _json.loads(orig_detail); mutate(dd)
        c.execute("UPDATE recordings SET detail=? WHERE id=?",
                  (_json.dumps(dd), r["recording_id"])); c.commit()
        assert "corrupt_recording_band_score_state" in checks(), dd
    c.execute("UPDATE recordings SET detail='not json' WHERE id=?",
              (r["recording_id"],)); c.commit()
    assert "corrupt_recording_band_score_state" in checks()
    c.execute("UPDATE recordings SET detail=? WHERE id=?",
              (orig_detail, r["recording_id"])); c.commit()
    assert "corrupt_recording_band_score_state" not in checks()
    for sql in ("UPDATE inference_provenance SET band='low'",
                "UPDATE inference_provenance SET afib_score=0.01",
                "UPDATE inference_provenance SET high_threshold=0.99"):
        c.execute(sql); c.commit()
        assert "corrupt_provenance_band_score_thresholds" in checks(), sql
        c.execute("UPDATE inference_provenance SET band='high', "
                  "afib_score=?, high_threshold=0.15", (r["afib_score"],))
        c.commit()
    assert "corrupt_provenance_band_score_thresholds" not in checks()

def test_idempotent_replay_refuses_tampered_detail(pid):
    # Verifier flagged tampered detail, but replay still returned the
    # forged low result and crashed on corrupt JSON. Replay must fail
    # closed; the stored high columns are authoritative.
    import json as _json
    r = clinical.ingest_with_safety(pid, load("A00004"), 300,
                                    idempotency_key="replay-tamper-k")
    assert r["band"] == "high"
    replay = clinical.ingest_with_safety(pid, load("A00004"), 300,
                                         idempotency_key="replay-tamper-k")
    assert replay["band"] == "high" and replay["idempotent_replay"]
    c = core.db()
    orig = c.execute("SELECT detail FROM recordings WHERE id=?",
                     (r["recording_id"],)).fetchone()[0]
    for bad in (_json.dumps({**_json.loads(orig), "band": "low",
                             "afib_score": 0.01}),
                "not json", "[]"):
        c.execute("UPDATE recordings SET detail=? WHERE id=?",
                  (bad, r["recording_id"])); c.commit()
        with pytest.raises(core.InputError):
            clinical.ingest_with_safety(pid, load("A00004"), 300,
                                        idempotency_key="replay-tamper-k")
    c.execute("UPDATE recordings SET detail=? WHERE id=?",
              (orig, r["recording_id"])); c.commit()
    assert clinical.ingest_with_safety(
        pid, load("A00004"), 300,
        idempotency_key="replay-tamper-k")["band"] == "high"
