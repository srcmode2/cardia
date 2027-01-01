"""Cross-implementation consistency: browser engine and Python backend
must apply identical status thresholds, or the same recording gets
different verdicts depending on where it is scored."""
import os, re

HERE = os.path.dirname(os.path.abspath(__file__))

def _read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as fh:
        return fh.read()

def test_ratio_thresholds_match():
    py = _read("features.py")
    m = re.search(r"RATIO_DEVIATING, RATIO_ANOMALOUS = ([\d.]+), ([\d.]+)", py)
    assert m, "threshold constants missing in features.py"
    dev, ano = m.groups()
    js = _read("static/engine.js")
    assert f"ratio<={dev}" in js and f"ratio<={ano}" in js
    assert f"distance_ratio_vs_typical<={dev}" in js
    assert f"distance_ratio_vs_typical<={ano}" in js

def test_no_seeded_assets():
    """No top-level (module-scope) INSERT into assets in backend code:
    assets may only be created by a user-driven function."""
    for f in ("server.py", "agent.py"):
        for line in _read(f).lower().splitlines():
            if line.startswith("insert into assets"):
                raise AssertionError(f"module-scope asset seed in {f}: {line[:80]}")
