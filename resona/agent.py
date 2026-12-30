"""Resona agent layer.

Transparent tool-using agents over the fleet record — no black box:
every step cites the measurement it used, so a maintenance lead can
audit or overrule the agent. Three jobs:

1. Triage agent — on every scan, investigates context (trend velocity,
   baseline quality, sibling assets, outcome history) and decides
   urgency, next action and re-scan interval.
2. Route agent — plans today's inspection route across the fleet,
   ranked by risk, with a reason per stop.
3. Learning loop — technician outcomes (confirmed fault / false alarm /
   benign change) are recorded per asset and change future triage.
"""
import time

CRIT_W = {"critical": 3.0, "high": 2.0, "medium": 1.0, "low": 0.5}

def triage(asset, scan, history, siblings, outcomes):
    """history: prior scans for asset (oldest first, dicts with distance/status/ts).
    siblings: other assets' latest {name,status,distance}. outcomes: list of str."""
    steps = []
    status = scan.get("status")
    dist = scan.get("distance")
    ratio = scan.get("distance_ratio_vs_typical")

    # 1. baseline quality
    nb = scan.get("baseline_clips", 0)
    if nb < 3:
        steps.append({"check": "baseline quality",
                      "finding": f"Only {nb} baseline clip(s) enrolled — calibration is weak.",
                      "action": "Enroll at least 3 known-good recordings before trusting verdicts."})
    elif nb < 8:
        steps.append({"check": "baseline quality",
                      "finding": f"{nb} baseline clips — usable, more would tighten calibration.",
                      "action": "Add baseline clips across normal loads when convenient."})
    else:
        steps.append({"check": "baseline quality",
                      "finding": f"{nb} baseline clips — calibration is solid.", "action": None})

    # 2. trend velocity
    prior = [h["distance"] for h in history if h.get("distance") is not None]
    velocity = None
    if dist is not None and len(prior) >= 2:
        velocity = dist - prior[-1]
        steps.append({"check": "trend velocity",
                      "finding": f"Distance moved {velocity:+.2f} since last scan "
                                 f"({prior[-1]:.2f} → {dist:.2f}) over {len(prior)} prior scans.",
                      "action": "A rising trend matters more than one high reading." if velocity > 0.3 else None})
    elif dist is not None:
        steps.append({"check": "trend velocity",
                      "finding": "First scored scan for this asset — no trend yet.",
                      "action": "Re-scan on the next route to start the trend."})

    # 3. engine agreement
    emb = scan.get("embedding") or {}
    if emb.get("cosine_distance_to_nearest_baseline") is not None and emb.get("baseline_loo_p95"):
        clap_ratio = emb["cosine_distance_to_nearest_baseline"] / emb["baseline_loo_p95"]
        agree = (clap_ratio > 1) == (status in ("deviating", "anomalous"))
        steps.append({"check": "engine agreement",
                      "finding": f"CLAP embedding distance is {clap_ratio:.2f}× its baseline p95; "
                                 f"physics verdict is {status}. Engines {'agree' if agree else 'DISAGREE'}.",
                      "action": None if agree else
                                "Disagreement lowers confidence — re-record from the enrolled position before acting."})

    # 4. sibling context (common-cause check)
    sick_siblings = [s for s in siblings if s.get("status") in ("deviating", "anomalous")]
    if sick_siblings:
        steps.append({"check": "common cause",
                      "finding": f"{len(sick_siblings)} other asset(s) also deviating: "
                                 + ", ".join(s["name"] for s in sick_siblings[:4]) + ".",
                      "action": "Check shared causes first: power quality, ambient noise change, "
                                "process change, recording position drift."})

    # 5. outcome history (learning loop)
    confirmed = outcomes.count("confirmed_fault")
    false_alarms = outcomes.count("false_alarm")
    if outcomes:
        steps.append({"check": "outcome history",
                      "finding": f"Technicians confirmed {confirmed} fault(s), "
                                 f"{false_alarms} false alarm(s) on this asset.",
                      "action": "Repeated false alarms suggest re-enrolling the baseline." if false_alarms >= 2 else None})

    # decision
    crit = CRIT_W.get(str(asset.get("criticality", "medium")).lower(), 1.0)
    urgency_score = 0.0
    if ratio:
        urgency_score = ratio * crit
        if velocity and velocity > 0:
            urgency_score *= 1 + min(velocity, 1.0)
    if status == "anomalous" or urgency_score >= 4:
        urgency, rescan = "urgent", "Inspect now; re-scan after intervention"
        action = ("Raise a work order today. Inspect coupling, bearings, lubrication, "
                  "mounting and load; record findings as the outcome.")
    elif status == "deviating" or urgency_score >= 2:
        urgency, rescan = "plan", "Re-scan within 7 days"
        action = ("Schedule inspection at the next planned stop. Re-scan sooner if "
                  "operators report new noise, heat or vibration.")
    elif status == "consistent_with_baseline":
        urgency, rescan = "routine", "Next scheduled route"
        action = "No action. Keep the route cadence; the trend is the early warning."
    else:
        urgency, rescan = "unknown", "Enroll baseline first"
        action = "No verdict is possible yet. Enroll known-good baseline recordings."
    work_order = None
    if urgency in ("urgent", "plan"):
        bands = ", ".join(f"~{b['centre_hz']} Hz" for b in scan.get("most_deviant_bands", [])[:3])
        work_order = (f"{asset['name']} ({asset.get('kind') or 'machine'}, {asset.get('site') or 'site n/a'}): "
                      f"acoustic deviation {dist} ({ratio}× typical normal), status {status}. "
                      f"Most deviant bands: {bands or 'n/a'}. {action} "
                      f"Record outcome in Resona after inspection.")
    return {"urgency": urgency, "urgency_score": round(urgency_score, 2),
            "recommended_action": action, "rescan": rescan,
            "work_order": work_order, "steps": steps}

def route_plan(assets, now=None):
    """assets: fleet dicts with baseline_clips, last_status, last_distance, last_ts, criticality."""
    now = now or time.time()
    stops = []
    for a in assets:
        reasons = []; score = 0.0
        crit = CRIT_W.get(str(a.get("criticality", "medium")).lower(), 1.0)
        if a["baseline_clips"] < 3:
            score += 2.0 * crit
            reasons.append(f"baseline incomplete ({a['baseline_clips']}/3 clips) — enroll known-good recordings")
        st = a.get("last_status")
        if st == "anomalous":
            score += 5.0 * crit; reasons.append("last scan anomalous vs baseline")
        elif st == "deviating":
            score += 3.0 * crit; reasons.append("last scan deviating from baseline")
        if a.get("last_ts"):
            days = (now - a["last_ts"]) / 86400
            if days > 14:
                score += min(days / 14, 2.0)
                reasons.append(f"not scanned for {days:.0f} days")
        else:
            score += 1.5; reasons.append("never scanned")
        if not reasons:
            reasons.append("routine route scan")
            score += 0.2 * crit
        stops.append({"asset_id": a["id"], "name": a["name"], "site": a.get("site"),
                      "priority": round(score, 2), "reasons": reasons})
    stops.sort(key=lambda s: -s["priority"])
    return {"generated_at": now, "stops": stops,
            "note": "Ranked by measured deviation, baseline completeness, scan recency and criticality."}
