"""Interop lane tests on real AFDB records + format structure."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from agent import core, interop

AFDB = os.path.join(os.path.dirname(__file__), "..", "data", "afdb", "04015")
SCREEN = {"recording_id": "rec123", "band": "high", "afib_score": 0.79,
          "heart_rate_bpm": 88.0, "quality_score": 0.01}

# 31 WFDB
def test_wfdb_real_record_metadata_preserved():
    if not os.path.exists(AFDB + ".hea"):
        pytest.skip("MIT-BIH AFDB record not present in this checkout")
    r = interop.ingest_wfdb(AFDB, channel=0, max_seconds=30)
    assert r["fs"] == 250 and r["unit"] == "mV"
    assert len(r["samples"]) == 30 * 250
    m = r["metadata"]
    assert m["sig_names"] == ["ECG1", "ECG2"] and m["channel_name"] == "ECG1"
    assert m["sig_len_total"] == 9205760

def test_wfdb_rejects_missing_and_bad_channel():
    with pytest.raises(interop.InteropError):
        interop.ingest_wfdb("data/afdb/99999")
    with pytest.raises(interop.InteropError):
        interop.ingest_wfdb(AFDB, channel=5)
    with pytest.raises(interop.InteropError):
        interop.ingest_wfdb(AFDB, channel=-1)

def test_wfdb_truncated_record_rejected_or_empty():
    # 00735 .dat is truncated (153 bytes) in this dataset copy
    with pytest.raises(interop.InteropError):
        interop.ingest_wfdb(os.path.join(os.path.dirname(AFDB), "00735"),
                            max_seconds=30)

# 34 HL7
def test_hl7_oru_structure_and_no_diagnosis():
    msg = interop.hl7_oru(SCREEN, "PAT-1", control_id="CTRL1")
    segs = [s.split("|")[0] for s in msg.strip().split("\r")]
    assert segs[:3] == ["MSH", "PID", "OBR"] and "OBX" in segs and "NTE" in segs
    assert "ORU^R01" in msg and "POS" in msg and "not a diagnosis" in msg
    assert "profile unverified" in msg

def test_hl7_escapes_delimiters_and_rejects_bad_band():
    msg = interop.hl7_oru(SCREEN, "PA|T^1")
    assert "PA\\F\\T\\S\\1" in msg
    with pytest.raises(interop.InteropError):
        interop.hl7_oru({"band": "afib", "recording_id": "x"}, "P")

def test_hl7_ack_parsing():
    ack = "MSH|^~\\&|EHR|CLINIC|CARDIA|SCREENING|20261231||ACK|1|P|2.5.1\rMSA|AA|CTRL1|ok\r"
    r = interop.parse_hl7_ack(ack)
    assert r["accepted"] and r["control_id"] == "CTRL1"
    assert not interop.parse_hl7_ack("MSA|AR|C2|rejected\r")["accepted"]
    with pytest.raises(interop.InteropError):
        interop.parse_hl7_ack("hello")
    with pytest.raises(interop.InteropError):
        interop.parse_hl7_ack("MSA|ZZ|C3\r")

# 35 FHIR
def test_fhir_bundle_screening_not_diagnosis():
    b = interop.fhir_bundle(SCREEN, "PAT-1")
    types = [e["resource"]["resourceType"] for e in b["entry"]]
    assert types == ["Observation", "DiagnosticReport"]
    assert "Condition" not in types
    obs = b["entry"][0]["resource"]
    assert obs["status"] == "preliminary"
    assert "confirmation required" in obs["valueCodeableConcept"]["text"]
    assert len(obs["component"]) == 3

def test_fhir_rejects_bad_input():
    with pytest.raises(interop.InteropError):
        interop.fhir_bundle({"band": "maybe"}, "P")
    with pytest.raises(interop.InteropError):
        interop.fhir_bundle(SCREEN, "")

# 37 BP cuff
def test_bp_cuff_irregular_is_supplementary_only():
    r = interop.intake_bp_cuff({"systolic": 150, "diastolic": 90,
                                "pulse_bpm": 92, "irregular_pulse": True,
                                "device": "cuff-x"})
    assert r["supplementary_only"] and not r["is_diagnosis"]
    assert "ECG" in r["action"]
    r2 = interop.intake_bp_cuff({"systolic": 120, "diastolic": 80,
                                 "pulse_bpm": 70, "irregular_pulse": False})
    assert "does not exclude" in r2["action"]

def test_bp_cuff_rejects_bad_values():
    with pytest.raises(interop.InteropError):
        interop.intake_bp_cuff({"systolic": 80, "diastolic": 120,
                                "pulse_bpm": 70, "irregular_pulse": True})
    with pytest.raises(interop.InteropError):
        interop.intake_bp_cuff({"systolic": 120, "diastolic": 80,
                                "pulse_bpm": 70, "irregular_pulse": "yes"})

# 39 messaging
def test_message_minimum_disclosure():
    m = interop.render_message("result_ready", channel="whatsapp",
                               clinic="Kijabe Clinic", ref="R1")
    for w in ("afib", "diagnos", "stroke", "score"):
        assert w not in m["body"].lower()
    with pytest.raises(interop.InteropError):
        interop.render_message("result_ready", clinic="X")  # missing ref
    with pytest.raises(interop.InteropError):
        interop.render_message("nope", clinic="X", ref="R")
    with pytest.raises(interop.InteropError):
        interop.render_message("result_ready", locale="sw",
                               clinic="X", ref="R")

def test_delivery_state_machine():
    d = interop.DeliveryTracker("m1")
    d.transition("sent"); d.transition("delivered"); d.transition("read")
    assert d.state == "read" and len(d.history) == 3
    with pytest.raises(interop.InteropError):
        d.transition("sent")
    d2 = interop.DeliveryTracker("m2")
    with pytest.raises(interop.InteropError):
        d2.transition("delivered")  # cannot skip sent

# 40 IVR
def test_ivr_script_identity_first_no_disclosure():
    s = interop.ivr_script("result_ready", locale="en")
    keys = [n["key"] for n in s["nodes"]]
    assert keys[0] == "greeting" and keys[1] == "identity"
    assert s["telephony_integrated"] is False
    assert s["available_locales"] == ["en"]
    with pytest.raises(interop.InteropError):
        interop.ivr_script("result_ready", locale="sw")
    with pytest.raises(interop.InteropError):
        interop.ivr_script("diagnosis_flow")

def test_wfdb_bounds_validated():
    import pytest as _pytest
    from . import interop as _io
    for kw in ({"channel": True}, {"sampfrom": True}, {"sampfrom": 1.5},
               {"max_seconds": -5}, {"max_seconds": 10**9},
               {"max_seconds": float("nan")}):
        with _pytest.raises(_io.InteropError):
            _io.ingest_wfdb("data/afdb/04015", **kw)

def test_interop_input_validation_no_crashes():
    from agent import backup
    from agent.interop import InteropError
    for bad in (lambda: interop.intake_bp_cuff(
                    {"systolic": "120", "diastolic": 80, "pulse_bpm": 70,
                     "irregular_pulse": False}),
                lambda: interop.intake_bp_cuff(
                    {"systolic": 120, "diastolic": 80, "pulse_bpm": 70,
                     "irregular_pulse": True, "device": "cuff\nFORGED"}),
                lambda: interop.render_message("result_ready", clinic=123, ref="R1"),
                lambda: interop.render_message("result_ready", clinic="x" * 201, ref="R1"),
                lambda: interop.fhir_bundle("x", "P1"),
                lambda: interop.hl7_oru("x", "P1")):
        with pytest.raises(InteropError):
            bad()
    with pytest.raises(core.InputError):
        backup.backup("/tmp")
    with pytest.raises(core.InputError):
        backup.verify_restore("/tmp")

def test_interop_non_dict_inputs_clean_errors():
    # Adversarial: non-dict/non-str inputs must raise InteropError,
    # never leak TypeError to callers.
    for bad in (lambda: interop.intake_bp_cuff(None),
                lambda: interop.intake_bp_cuff([1, 2]),
                lambda: interop.intake_bp_cuff(
                    {"systolic": 120, "diastolic": 80, "pulse_bpm": 70,
                     "irregular_pulse": True, "diagnosis": "AFib"}),
                lambda: interop.parse_hl7_ack(123),
                lambda: interop.parse_hl7_ack(None),
                lambda: interop.ivr_script(["result_ready"]),
                lambda: interop.ivr_script("result_ready", locale=["en"]),
                lambda: interop.render_message(
                    "result_ready", clinic="Clinic", ref="R1",
                    extra="AFib")):
        with pytest.raises(interop.InteropError):
            bad()
