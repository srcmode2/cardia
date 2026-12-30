"""Clinical integrity verifier: checks the record can prove what happened.
Read-only. Reports gaps honestly; never repairs silently."""
import hashlib, json, zlib
import numpy as np
from . import core

def verify(tenant_id="default"):
    c = core.db(); issues = []
    recs = c.execute("SELECT id,band,state FROM recordings WHERE tenant_id=?",
                     (tenant_id,)).fetchall()
    prov = {r["recording_id"] for r in c.execute(
        "SELECT recording_id FROM inference_provenance")}
    missing_prov = [r["id"] for r in recs if r["id"] not in prov]
    if missing_prov:
        issues.append({"check": "provenance_missing", "count": len(missing_prov),
                       "note": "pre-registry recordings; not reconstructed"})
    bad_hash = []
    for r in c.execute("SELECT recording_id,sha256,compressed FROM waveforms"):
        try:
            raw = zlib.decompress(r["compressed"])
            if hashlib.sha256(raw).hexdigest() != r["sha256"]:
                bad_hash.append(r["recording_id"])
        except Exception:
            bad_hash.append(r["recording_id"])
    if bad_hash:
        issues.append({"check": "waveform_hash_mismatch", "count": len(bad_hash)})
    orphans = c.execute("""SELECT COUNT(*) n FROM tasks t LEFT JOIN recordings r
        ON r.id=t.recording_id WHERE t.tenant_id=? AND r.id IS NULL""",
        (tenant_id,)).fetchone()["n"]
    if orphans:
        issues.append({"check": "orphan_tasks", "count": orphans})
    scored_unreadable = c.execute("""SELECT COUNT(*) n FROM recordings
        WHERE tenant_id=? AND band='unreadable' AND afib_score IS NOT NULL""",
        (tenant_id,)).fetchone()["n"]
    if scored_unreadable:
        issues.append({"check": "unreadable_scored", "count": scored_unreadable,
                       "severity": "critical: quality gate bypass"})
    undecided_high = c.execute("""SELECT COUNT(*) n FROM recordings r
        LEFT JOIN outcomes o ON o.recording_id=r.id WHERE r.tenant_id=?
        AND r.band='high' AND o.recording_id IS NULL""", (tenant_id,)).fetchone()["n"]
    return {"tenant": tenant_id, "recordings": len(recs),
            "provenance_coverage": (round(1-len(missing_prov)/len(recs), 3)
                                    if recs else None),
            "undecided_high_band": undecided_high,
            "issues": issues,
            "verdict": "clean" if not issues else "gaps_found_see_issues"}
