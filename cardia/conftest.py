"""Per-test DB isolation: every test gets a fresh temp SQLite DB.
core.db() reads CARDIA_DB dynamically, so monkeypatching the env var
per test fully isolates state (no shared-DB races between lanes/tests).
Also patch core.DB so any direct reference stays consistent.
Real data only; isolation changes state, never inputs."""
import os
# Session default before agent.core import: never the production DB path.
# Per-test fixture below overrides this for every test.
os.environ.setdefault("CARDIA_DB", os.path.join(
    os.path.dirname(__file__), ".pytest-session.db"))
import pytest

@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    db_path = str(tmp_path / "cardia-test.db")
    monkeypatch.setenv("CARDIA_DB", db_path)
    try:
        from agent import core
        monkeypatch.setattr(core, "DB", db_path)
    except Exception:
        pass
    yield db_path
