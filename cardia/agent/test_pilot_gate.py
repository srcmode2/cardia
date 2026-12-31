"""Pilot entry-control gate: adversarial tests.

All approvers/keys here are TEST-ONLY fixtures generated in-process;
they prove the mechanism, they are not real approvals. Real state
(no gate/trust file, clinical owner unnamed) must be NO-GO.
"""
import base64, copy, datetime, hashlib, json, os

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey)
from cryptography.hazmat.primitives import serialization

from agent import core, pilot_gate

TODAY = datetime.date(2026, 12, 31)
NAMES = [f"Test Approver {i}" for i in range(1, 8)]  # test-only


def _pub_b64(key):
    return base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw)).decode()


def _build(tmp_path, mutate=None, keys=None, today=TODAY, **over):
    """Write a complete, genuine (test-only) gate + trust file."""
    keys = keys or [Ed25519PrivateKey.generate() for _ in pilot_gate.AREAS]
    records, prev = [], pilot_gate._GENESIS
    for i, area in enumerate(pilot_gate.AREAS):
        rec = {
            "area": area, "approver_name": NAMES[i],
            "approver_qualification": "Test qualification (fixture)",
            "evidence_ref": f"reports/test-evidence-{area}.md",
            "evidence_sha256": hashlib.sha256(area.encode()).hexdigest(),
            "approval_date": "2026-12-01",
            "software_version": pilot_gate.SOFTWARE_VERSION,
            "model_version": core.MODEL_VERSION,
            "protocol_version": core.PROTOCOL_VERSION,
            "expiry_date": "2027-06-01",
            "outstanding_conditions": [], "prev_hash": prev,
        }
        rec.update(over)
        rec = pilot_gate.sign_record(rec, keys[i])
        records.append(rec)
        prev = rec["record_hash"]
    gate = {"records": records}
    trust = {"approvers": {
        NAMES[i]: {"public_key_b64": _pub_b64(keys[i]),
                   "qualification": "Test qualification (fixture)"}
        for i in range(len(NAMES))}}
    if mutate:
        gate, trust = mutate(gate, trust, keys)
    gp, tp = tmp_path / "gate.json", tmp_path / "trust.json"
    gp.write_text(json.dumps(gate))
    tp.write_text(json.dumps(trust))
    env = {"CARDIA_PILOT_GATE_FILE": str(gp),
           "CARDIA_PILOT_GATE_TRUST_FILE": str(tp)}
    return env, gate, trust, keys


def _eval(env):
    return pilot_gate.evaluate(core.MODEL_VERSION,
                               core.PROTOCOL_VERSION,
                               env=env, today=TODAY)


def test_real_state_is_no_go():
    # No gate/trust file in the repo, clinical owner unnamed.
    r = pilot_gate.evaluate(core.MODEL_VERSION, core.PROTOCOL_VERSION,
                            env={}, today=TODAY)
    assert r["verdict"] == "NO-GO" and r["reasons"]


def test_complete_genuine_gate_is_go_until_expiry(tmp_path):
    env, *_ = _build(tmp_path)
    assert _eval(env)["verdict"] == "GO"
    pilot_gate.require_go(core.MODEL_VERSION, core.PROTOCOL_VERSION,
                          env=env, today=TODAY)
    later = pilot_gate.evaluate(
        core.MODEL_VERSION, core.PROTOCOL_VERSION, env=env,
        today=datetime.date(2027, 6, 2))
    assert later["verdict"] == "NO-GO"
    assert any("expired" in x for x in later["reasons"])


@pytest.mark.parametrize("field,value", [
    ("approver_name", "Forged Person"),          # forge approver
    ("approval_date", "2025-01-01"),             # backdate after signing
    ("expiry_date", "2030-01-01"),               # extend expiry
    ("evidence_ref", "reports/fake.md"),         # edit evidence ref
    ("evidence_sha256", "a" * 64),
    ("model_version", "cardia-v9-forged"),
    ("software_version", "9.9.9"),
    ("protocol_version", "9.9"),
    ("outstanding_conditions", []),              # (control: still signed)
    ("approver_qualification", "Forged qualification"),
])
def test_editing_signed_record_is_no_go(tmp_path, field, value):
    def mutate(gate, trust, keys):
        gate["records"][3][field] = value
        return gate, trust
    env, *_ = _build(tmp_path, mutate=mutate)
    r = _eval(env)
    if field == "outstanding_conditions":
        assert r["verdict"] == "GO"  # unchanged value, signature intact
    else:
        assert r["verdict"] == "NO-GO", (field, r)


def test_delete_one_area_is_no_go(tmp_path):
    env, *_ = _build(tmp_path, mutate=lambda g, t, k: (
        {"records": g["records"][:3] + g["records"][4:]}, t))
    assert _eval(env)["verdict"] == "NO-GO"


def test_reorder_and_duplicate_area_is_no_go(tmp_path):
    def swap(g, t, k):
        g["records"][1], g["records"][2] = g["records"][2], g["records"][1]
        return g, t
    env, *_ = _build(tmp_path, mutate=swap)
    assert _eval(env)["verdict"] == "NO-GO"
    env, *_ = _build(tmp_path, mutate=lambda g, t, k: (
        {"records": g["records"] + [g["records"][0]]}, t))
    assert _eval(env)["verdict"] == "NO-GO"


def test_self_signed_unpinned_approver_is_no_go(tmp_path):
    # Attacker generates own keypair, signs a perfect-looking gate,
    # but cannot pin their key in the trust file.
    attacker = [Ed25519PrivateKey.generate() for _ in pilot_gate.AREAS]
    (tmp_path / "genuine").mkdir()
    (tmp_path / "attacker").mkdir()
    env, gate, trust, _ = _build(tmp_path / "genuine")
    env2, *_ = _build(tmp_path / "attacker", keys=attacker)
    # attacker's gate + genuine trust file
    mixed = {"CARDIA_PILOT_GATE_FILE": env2["CARDIA_PILOT_GATE_FILE"],
             "CARDIA_PILOT_GATE_TRUST_FILE":
                 env["CARDIA_PILOT_GATE_TRUST_FILE"]}
    assert _eval(mixed)["verdict"] == "NO-GO"


def test_unsigned_and_missing_fields_no_go(tmp_path):
    env, *_ = _build(tmp_path, mutate=lambda g, t, k: (
        {"records": [{**r, "signature_b64": ""} for r in g["records"]]}, t))
    assert _eval(env)["verdict"] == "NO-GO"
    def drop(g, t, k):
        del g["records"][0]["evidence_ref"]
        return g, t
    env, *_ = _build(tmp_path, mutate=drop)
    assert _eval(env)["verdict"] == "NO-GO"


@pytest.mark.parametrize("over", [
    {"expiry_date": "2026-12-30"},               # already expired
    {"approval_date": "2027-01-15"},             # future-dated
    {"outstanding_conditions": ["DPIA pending"]},  # conditions open
    {"approver_name": "admin"},
    {"approver_name": "Everest"},
    {"approver_name": ""},
    {"evidence_ref": ""},
    {"model_version": "cardia-v2-onnx-000000000000"},
    {"software_version": "2.1.0"},
])
def test_genuinely_signed_but_unacceptable_is_no_go(tmp_path, over):
    # Even a real signature cannot make expired/open-condition/
    # wrong-version/non-human approval into GO. (Approver-name
    # overrides also break the pin lookup: still NO-GO.)
    env, *_ = _build(tmp_path, **over)
    assert _eval(env)["verdict"] == "NO-GO", over


def test_config_bypass_attempts_never_grant_go(tmp_path, monkeypatch):
    for var in ("CARDIA_PILOT_GO", "CARDIA_PILOT_GATE_BYPASS",
                "CARDIA_PILOT_FORCE", "CARDIA_PILOT_OVERRIDE",
                "CARDIA_PILOT_APPROVED"):
        monkeypatch.setenv(var, "1")
    monkeypatch.setenv("CARDIA_PILOT_MODE", "1")
    monkeypatch.delenv("CARDIA_PILOT_GATE_FILE", raising=False)
    monkeypatch.delenv("CARDIA_PILOT_GATE_TRUST_FILE", raising=False)
    assert pilot_gate.pilot_requested()
    with pytest.raises(pilot_gate.PilotGateError):
        pilot_gate.require_go(core.MODEL_VERSION, core.PROTOCOL_VERSION,
                              today=TODAY)


def test_pilot_ingest_refused_without_go_and_allowed_with(tmp_path,
                                                         monkeypatch):
    samples = [float(x) for x in open(os.path.join(
        os.path.dirname(__file__), "..", "data",
        "ecg_afib_real.csv")).read().split() if x]
    pid = core.add_patient("Gate Test", age=72, sex="female",
                           consent_status="granted",
                           consent_version="form-v1")
    monkeypatch.setenv("CARDIA_PILOT_MODE", "1")
    monkeypatch.delenv("CARDIA_PILOT_GATE_FILE", raising=False)
    monkeypatch.delenv("CARDIA_PILOT_GATE_TRUST_FILE", raising=False)
    with pytest.raises(pilot_gate.PilotGateError):
        core.ingest(pid, samples, 300, environment="clinical")
    # Research environment is not pilot activation: still allowed.
    r = core.ingest(pid, samples, 300, environment="research")
    assert r["band"] in ("high", "borderline", "low", "unreadable",
                         "held")
    # Genuine complete (test-only) gate -> clinical ingest proceeds.
    env, *_ = _build(tmp_path)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    # Gate dates are relative to real today in ingest path; rebuild
    # with a wide validity window around the real date.
    today = datetime.date.today()
    env, *_ = _build(tmp_path,
                     approval_date=(today - datetime.timedelta(1)).isoformat(),
                     expiry_date=(today + datetime.timedelta(30)).isoformat())
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    r = core.ingest(pid, samples, 300, environment="clinical")
    assert r["environment"] == "clinical"


def test_software_version_matches_api():
    from agent import api
    assert api.app.version == pilot_gate.SOFTWARE_VERSION
