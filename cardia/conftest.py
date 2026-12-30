"""Per-test isolation: fresh temp DB + no leaked global state.

Every test gets its own SQLite file (core.db() reads CARDIA_DB
dynamically). Additionally snapshot/restore everything tests have
historically mutated directly, so order cannot matter:
  - all CARDIA_* environment variables (tests assign os.environ
    directly for API keys / docs flag / DB path)
  - agent.api.KEYS and the rate-limiter buckets (_hits)
  - agent.notify._PROVIDERS registry
  - agent.core.DB / _PHI_KEY import-time globals
Session default DB is unique per process (tempfile), never the
production path and never a shared file parallel lanes can race on.
Real data only; isolation changes state, never inputs.
"""
import os, tempfile
# Session default before agent.core import: never the production DB.
_fd, _session_db = tempfile.mkstemp(prefix="cardia-session-", suffix=".db")
os.close(_fd)
os.environ["CARDIA_DB"] = _session_db
import pytest

@pytest.fixture(autouse=True)
def _isolated_state(tmp_path, monkeypatch):
    env_snapshot = {k: v for k, v in os.environ.items()
                    if k.startswith("CARDIA_")}
    db_path = str(tmp_path / "cardia-test.db")
    monkeypatch.setenv("CARDIA_DB", db_path)
    saved = {}
    core = notify = api = None
    try:
        from agent import core as _core, notify as _notify
        core, notify = _core, _notify
        saved["core_DB"] = core.DB
        saved["core_PHI"] = core._PHI_KEY
        saved["providers"] = dict(notify._PROVIDERS)
        monkeypatch.setattr(core, "DB", db_path)
    except Exception:
        core = notify = None
    try:
        from agent import api as _api
        api = _api
        saved["api_KEYS"] = dict(api.KEYS)
        api._hits.clear()
        api._auth_failures.clear()
    except Exception:
        api = None
    yield db_path
    # Restore env exactly (drop CARDIA_* added/mutated by the test).
    for k in [k for k in os.environ if k.startswith("CARDIA_")]:
        del os.environ[k]
    os.environ.update(env_snapshot)
    if core is not None:
        core.DB = saved["core_DB"]
        core._PHI_KEY = saved["core_PHI"]
        notify._PROVIDERS.clear()
        notify._PROVIDERS.update(saved["providers"])
    if api is not None:
        api.KEYS.clear()
        api.KEYS.update(saved["api_KEYS"])
        api._hits.clear()
        api._auth_failures.clear()
