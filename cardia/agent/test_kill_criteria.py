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
