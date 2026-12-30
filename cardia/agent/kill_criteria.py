"""Pre-registered kill-criteria dashboard metrics (deep research 2026-12-31).
Computed from programme data; missing inputs report UNKNOWN, never pass."""
CRITERIA = {
    "itd_sensitivity_min": 0.85, "itd_specificity_min": 0.90,
    "inconclusive_after_repeat_max": 0.10, "ppv_real_prevalence_min": 0.50,
    "confirmed_yield_targeted_min": 0.005, "confirmation_completion_min": 0.70,
    "treatment_initiation_eligible_min": 0.50,
    "cost_per_confirmed_benchmark_usd": 32,
}
def evaluate(metrics):
    """metrics: dict of measured values or None. Returns per-criterion
    PASS/FAIL/UNKNOWN + overall. UNKNOWN never counts as pass."""
    if not isinstance(metrics, dict):
        metrics = {}  # invalid evidence container: all UNKNOWN, never pass
    checks = []
    def chk(name, val, ok, hi=1.0):
        # Out-of-range / non-finite / bool metrics are invalid evidence:
        # FAIL, never PASS (True>=0.85 and negative cost used to pass).
        valid = type(val) in (int, float) and val == val and 0 <= val <= hi
        checks.append({"criterion": name, "value": val,
                       "status": "UNKNOWN" if val is None else
                                 "PASS" if valid and ok(val) else "FAIL"})
    chk("itd_sensitivity", metrics.get("itd_sensitivity"), lambda v: v >= 0.85)
    chk("itd_specificity", metrics.get("itd_specificity"), lambda v: v >= 0.90)
    chk("inconclusive_after_repeat", metrics.get("inconclusive_after_repeat"), lambda v: v <= 0.10)
    chk("ppv_real_prevalence", metrics.get("ppv_real_prevalence"), lambda v: v >= 0.50)
    chk("confirmed_yield_targeted", metrics.get("confirmed_yield"), lambda v: v >= 0.005)
    chk("confirmation_completion", metrics.get("confirmation_completion"), lambda v: v >= 0.70)
    chk("treatment_initiation", metrics.get("treatment_initiation"), lambda v: v >= 0.50)
    chk("cost_per_confirmed_usd", metrics.get("cost_per_confirmed_usd"),
        lambda v: v <= 32, hi=float("inf"))
    fails = [c for c in checks if c["status"] == "FAIL"]
    unknown = [c for c in checks if c["status"] == "UNKNOWN"]
    return {"checks": checks, "fails": len(fails), "unknown": len(unknown),
            "verdict": "KILL/PIVOT REVIEW" if fails else
                       "INSUFFICIENT EVIDENCE" if unknown else "CONTINUE"}
