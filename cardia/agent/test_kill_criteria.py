from agent.kill_criteria import evaluate
def test_unknown_never_passes():
    assert evaluate({})["verdict"] == "INSUFFICIENT EVIDENCE"
def test_fail_triggers_review():
    assert evaluate({"itd_sensitivity": 0.5})["verdict"] == "KILL/PIVOT REVIEW"
def test_all_pass_continues():
    m = {"itd_sensitivity":.9,"itd_specificity":.95,"inconclusive_after_repeat":.05,
         "ppv_real_prevalence":.6,"confirmed_yield":.01,"confirmation_completion":.8,
         "treatment_initiation":.6,"cost_per_confirmed_usd":30}
    assert evaluate(m)["verdict"] == "CONTINUE"

def test_kill_criteria_invalid_metrics_never_pass():
    from agent.kill_criteria import evaluate
    out = evaluate({"itd_sensitivity": True, "itd_specificity": 1.5,
                    "cost_per_confirmed_usd": -5,
                    "ppv_real_prevalence": float("nan")})
    by = {c["criterion"]: c["status"] for c in out["checks"]}
    assert by["itd_sensitivity"] == "FAIL"
    assert by["itd_specificity"] == "FAIL"
    assert by["cost_per_confirmed_usd"] == "FAIL"
    assert by["ppv_real_prevalence"] == "FAIL"
    assert out["verdict"] == "KILL/PIVOT REVIEW"
