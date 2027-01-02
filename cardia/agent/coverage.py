"""Screening coverage: how much of the programme actually got a screening.

An unreadable recording is not a negative screen. It means the quality gate
rejected the trace, so no AF decision was made. This module makes that gap
visible per tenant, so "unreadable" can never be read as "screened fine".

Read-only. No band, threshold, score or alert changes. Governance-held
recordings are excluded from the readable-share denominator, because a hold
is an administrative state, not a signal-quality result.
"""
from . import core

READABLE = ("low", "borderline", "high")


def coverage(tenant_id="default"):
    tenant_id = core.validate_tenant_id(tenant_id)
    c = core.db()
    rows = c.execute(
        "SELECT patient_id, band FROM recordings WHERE tenant_id=? "
        "AND COALESCE(environment,'clinical')='clinical'", (tenant_id,)).fetchall()
    by_band = {}
    per_patient = {}
    for r in rows:
        b = r["band"] or "unknown"
        by_band[b] = by_band.get(b, 0) + 1
        p = per_patient.setdefault(r["patient_id"], {"readable": 0, "scored_or_attempted": 0})
        if b != "held":
            p["scored_or_attempted"] += 1
        if b in READABLE:
            p["readable"] += 1
    scored_total = sum(v for k, v in by_band.items() if k != "held")
    readable_total = sum(by_band.get(b, 0) for b in READABLE)
    with_readable = sum(1 for p in per_patient.values() if p["readable"] > 0)
    never = sum(1 for p in per_patient.values()
                if p["scored_or_attempted"] > 0 and p["readable"] == 0)
    open_rerecord = c.execute(
        "SELECT COUNT(*) n FROM tasks WHERE COALESCE(tenant_id,'default')=? "
        "AND kind='rerecord' AND state='open'", (tenant_id,)).fetchone()["n"]
    return {
        "tenant": tenant_id,
        "recordings": len(rows),
        "by_band": by_band,
        "readable_share": round(readable_total / scored_total, 4) if scored_total else None,
        "patients_total": len(per_patient),
        "patients_with_readable_screening": with_readable,
        "patients_never_successfully_screened": never,
        "open_rerecord_tasks": open_rerecord,
        "statement": ("Unreadable recordings are not screenings. Patients listed as never "
                      "successfully screened have no readable AF decision on record; "
                      "each needs a successful recording or a clinician decision."),
    }
