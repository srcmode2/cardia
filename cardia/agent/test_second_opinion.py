"""Second opinion may only add clinician review, never change the result."""
import os
from agent import core, second_opinion
from agent.pipeline import parse_csv

def _trace():
    path = os.path.join(os.path.dirname(__file__), "..", "data", "ecg_normal_real.csv")
    return parse_csv(open(path, encoding="utf-8-sig").read())

def _ingest(tmp_path, monkeypatch, p2):
    monkeypatch.setenv("CARDIA_DB", str(tmp_path / f"{p2}.db"))
    monkeypatch.setattr(second_opinion, "score", lambda s, fs: p2)
    pid = core.add_patient("Unit Test", 40)
    pid = pid["id"] if isinstance(pid, dict) else pid
    return core.ingest(pid, _trace(), 300, environment="research")

def test_only_escalates(tmp_path, monkeypatch):
    base = core.analyze(_trace(), 300)
    assert base["band"] == "low"
    quiet = _ingest(tmp_path, monkeypatch, 0.1)
    loud = _ingest(tmp_path, monkeypatch, 0.9)
    for k in ("band", "afib_score", "quality_score"):
        assert quiet[k] == loud[k] == base[k]
    assert loud["state"] == "awaiting_clinician"
    assert any("second rhythm check" in f for f in loud["safety_flags"])
    assert not any("second rhythm check" in f for f in quiet["safety_flags"])

def test_export_runs_on_real_shape():
    assert 0.0 <= second_opinion.score(_trace(), 300) <= 1.0
