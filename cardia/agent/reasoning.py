"""Clinical reasoning layer — structured like a cardiologist's read.
Deterministic evidence engine: every statement traces to a measured feature.
Differential diagnosis, evidence for/against, uncertainty, next best action,
guideline pathway. No generative text, no invented findings."""
import json

def cha2ds2_va(age, sex, risk):
    """Stroke-risk score from recorded factors only. Unknown = not counted,
    and reported as missing so nobody mistakes absence for absence of risk."""
    risk = risk or {}
    score, parts, missing = 0, [], []
    if age is None:
        missing.append("age")
    elif age >= 75:
        score += 2; parts.append("age>=75 (+2)")
    elif age >= 65:
        score += 1; parts.append("age 65-74 (+1)")
    for key, pts, label in [("heart_failure", 1, "heart failure"),
                            ("hypertension", 1, "hypertension"),
                            ("diabetes", 1, "diabetes"),
                            ("prior_stroke", 2, "prior stroke/TIA"),
                            ("vascular", 1, "vascular disease")]:
        if risk.get(key):
            score += pts; parts.append(f"{label} (+{pts})")
        elif key not in risk:
            missing.append(key)
    # CHA2DS2-VA (ESC 2024): sex is not a scoring component, so unknown
    # sex does not make the assessment incomplete
    status = "incomplete" if missing else "calculated"
    return {"score": score if not missing else None,
            "partial_score": score, "status": status,
            "components": parts, "missing_inputs": missing,
            "guideline": "CHA2DS2-VA, ESC 2024",
            "provisional": True,
            "note": "provisional until AFib clinician-confirmed; anticoagulation "
                    "recommended at score >=2, consider at 1; decision is the "
                    "clinician's, with bleeding/contraindication check"}

def differential(rhy, band):
    """Rank competing explanations from measured rhythm pattern."""
    cv = rhy.get("rr_cv", 0); sl = rhy.get("short_long_frac", 0)
    ac1 = rhy.get("rr_autocorr1", 0); ent = rhy.get("rr_entropy", 0)
    hr = rhy.get("heart_rate_bpm", 0)
    cands = []
    # AFib: irregularly irregular, high entropy, no pattern, no autocorrelation
    af = 0
    if cv > 0.12: af += 2
    if ent > 1.8: af += 2
    if abs(ac1) < 0.25 and cv > 0.08: af += 1
    if sl < 0.08: af += 1
    cands.append(("atrial fibrillation", af,
                  [f"RR CV {cv:.3f}", f"RR entropy {ent:.2f}",
                   f"lag-1 autocorrelation {ac1:.2f} (patternless)" if abs(ac1) < 0.25
                   else f"lag-1 autocorrelation {ac1:.2f}"]))
    # Ectopy: structured short-long couplets
    ec = 0
    if sl > 0.10: ec += 3
    if sl > 0.05: ec += 1
    cands.append(("ectopy (premature beats)", ec,
                  [f"short-long couplet fraction {sl:.3f}"]))
    # Sinus arrhythmia: smooth variation, positive autocorrelation
    sa = 0
    if ac1 > 0.35: sa += 3
    if cv <= 0.12 and ac1 > 0.2: sa += 1
    cands.append(("sinus arrhythmia", sa,
                  [f"lag-1 autocorrelation {ac1:.2f} (smooth variation)"]))
    # Regular tachy/brady: rate problem, not irregularity
    rt = 0
    if hr > 110 and cv < 0.08: rt += 3
    if hr < 50 and cv < 0.08: rt += 3
    cands.append(("regular rate abnormality", rt, [f"heart rate {hr:.0f} bpm, RR CV {cv:.3f}"]))
    cands.sort(key=lambda c: -c[1])
    return [{"condition": n, "evidence_strength": s, "evidence": e}
            for n, s, e in cands if s > 0] or \
           [{"condition": "no rhythm abnormality pattern", "evidence_strength": 0,
             "evidence": [f"RR CV {cv:.3f}", f"heart rate {hr:.0f} bpm"]}]

from .protocol import rhythm_flags

def reason(patient, analysis, rhy):
    """Full case reasoning: what, why, how sure, what next, what could fool us."""
    band = analysis["band"]
    risk = {}
    age = sex = None
    if patient:
        age, sex = patient.get("age"), patient.get("sex")
        r = patient.get("risk")
        risk = json.loads(r) if isinstance(r, str) else (r or {})
    out = {"band": band, "differential": differential(rhy, band) if rhy else [],
           "rhythm_flags": rhythm_flags(rhy, band) if rhy else [],
           "differential_note": ("unvalidated heuristic ranking from measured pattern; "
               "also consider atrial flutter with variable conduction, multifocal atrial "
               "tachycardia, SVT with aberrancy, ventricular/paced rhythms, AV block, "
               "artifact; conditions can coexist"),
           "stroke_risk": cha2ds2_va(age, sex, risk)}
    if band == "unreadable":
        out["assessment"] = "No assessment possible: signal quality gate rejected this trace."
        out["uncertainty"] = "total — noise mimics AFib in RR features, so no score was issued"
        out["next_action"] = "Re-record: dry skin, firm electrode contact, sit still, away from mains chargers"
    elif band == "high":
        out["assessment"] = "Rhythm pattern consistent with AFib screening-positive. Not a diagnosis."
        out["uncertainty"] = ("other rhythms and irregular-normal patients false-flag; "
                              "clinician must visually confirm the trace")
        out["next_action"] = ("Clinician confirmation now. If confirmed, clinician-review "
                              "considerations under approved protocol (not automatic "
                              "instructions): 12-lead ECG, labs, echo, stroke-risk "
                              "assessment, anticoagulation decision, rate/rhythm plan")
    elif band == "borderline":
        out["assessment"] = "Indeterminate: pattern neither clearly regular nor AFib-like."
        out["uncertainty"] = "high — borderline band is where ectopy and early/paroxysmal AFib overlap"
        out["next_action"] = "Clinician review plus repeat recordings on separate days (paroxysmal AFib hides)"
    else:
        out["assessment"] = "Regular rhythm pattern; no AFib signal in this trace."
        out["uncertainty"] = "a single short trace cannot exclude paroxysmal AFib"
        out["next_action"] = "Routine re-screen per program schedule; sooner if palpitations/syncope/stroke symptoms"
    out["red_flags"] = ("Escalate same day regardless of band if: chest pain, severe breathlessness, "
                        "syncope, focal weakness/speech change, HR>130 or <40 with symptoms (protocol v0.1-draft)")
    return out

cha2ds2_vasc = cha2ds2_va  # legacy name; score is CHA2DS2-VA
