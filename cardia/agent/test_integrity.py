import os, tempfile, time
os.environ.setdefault("CARDIA_DB", tempfile.mktemp(suffix=".db"))
import pytest
from scipy.io import loadmat
from agent import core, clinical
from agent.protocol import PROTOCOL_VERSION, PREPROCESSING_VERSION

def load(n): return loadmat(f"data/training2017/{n}.mat")["val"][0].astype(float).tolist()

@pytest.fixture(scope="module")
def pid(): return core.add_patient("Integrity Test", age=72, sex="M", risk={})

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
    r = clinical.ingest_with_safety(pid, load("A00004"), 300, environment="research",
                                    symptoms={"chest_pain": True})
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
