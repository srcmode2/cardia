"""Per-test DB isolation: every test gets a fresh temp SQLite DB.
core.db() reads CARDIA_DB dynamically, so monkeypatching the env var
per test fully isolates state (no shared-DB races between lanes/tests).
Real data only; isolation changes state, never inputs."""
import os, tempfile
os.environ.setdefault("CARDIA_DB", tempfile.mktemp(suffix="-session.db"))
import pytest

@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CARDIA_DB", str(tmp_path / "cardia-test.db"))
    yield
