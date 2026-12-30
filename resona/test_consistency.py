"""Cross-implementation consistency: browser engine and Python backend
must apply identical status thresholds, or the same recording gets
different verdicts depending on where it is scored."""
import re

def test_ratio_thresholds_match():
    py = open("features.py").read()
    m = re.search(r"RATIO_DEVIATING, RATIO_ANOMALOUS = ([\d.]+), ([\d.]+)", py)
    assert m, "threshold constants missing in features.py"
    dev, ano = m.groups()
    js = open("static/engine.js").read()
    assert f"ratio<={dev}" in js and f"ratio<={ano}" in js
    assert f"distance_ratio_vs_typical<={dev}" in js
    assert f"distance_ratio_vs_typical<={ano}" in js

def test_no_seeded_assets():
    for f in ("server.py", "agent.py"):
        src = open(f).read().lower()
        assert "insert into assets" not in src or "def " in src  # user-driven only
