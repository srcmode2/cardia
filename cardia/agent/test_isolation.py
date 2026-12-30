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
