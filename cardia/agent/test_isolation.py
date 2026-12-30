"""Shared-DB race regression: state must not leak between tests."""
import os
from agent import core

def test_isolation_a_creates_patient():
    pid = core.add_patient("Isolation A", age=70, consent_status="granted")
    assert core.db().execute(
        "SELECT COUNT(*) n FROM patients WHERE id=?", (pid,)).fetchone()["n"] == 1
    assert os.environ["CARDIA_DB"].endswith("cardia-test.db")

def test_isolation_b_sees_empty_db():
    # Runs after A in file order; with shared DB this would see A's patient.
    assert core.db().execute(
        "SELECT COUNT(*) n FROM patients").fetchone()["n"] == 0
    assert core.stats()["recordings"] == 0

def test_isolation_c_pollutes_globals():
    """Deliberately leak everything tests historically leaked."""
    from agent import api, notify
    os.environ["CARDIA_API_KEYS"] = "leaked:admin:root"
    os.environ["CARDIA_ENABLE_DOCS"] = "1"
    os.environ["CARDIA_DB"] = "/tmp/leaked-should-not-persist.db"
    api.KEYS["leaked"] = ("admin", "root", "default")
    api._hits["leaked"].append(0)
    notify.register_provider("sms", type("P", (), {"send": lambda s, *a: None})())
    core._PHI_KEY = "leaked"

def test_isolation_d_globals_restored():
    from agent import api, notify
    assert "leaked" not in api.KEYS
    assert not api._hits.get("leaked")
    assert "sms" not in notify._PROVIDERS
    assert os.environ.get("CARDIA_API_KEYS") != "leaked:admin:root"
    assert os.environ["CARDIA_DB"].endswith("cardia-test.db")
    assert core._PHI_KEY != "leaked"
    assert core.db().execute(
        "SELECT COUNT(*) n FROM patients").fetchone()["n"] == 0
