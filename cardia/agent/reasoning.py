"""Clinical reasoning layer — structured like a cardiologist's read.
Deterministic evidence engine: every statement traces to a measured feature.
Differential diagnosis, evidence for/against, uncertainty, next best action,
guideline pathway. No generative text, no invented findings."""
import json, math
from .protocol import DEFAULT_PROTOCOL, rhythm_flags

def cha2ds2_va(age, sex, risk):
    """Stroke-risk score from recorded factors only. Unknown = not counted,
    and reported as missing so nobody mistakes absence for absence of risk."""
    risk = risk if isinstance(risk, dict) else {}
    score, parts, missing = 0, [], []
    if type(age) is not int or not (0 <= age <= 130):
        age = None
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
        if risk.get(key) is True:
            score += pts; parts.append(f"{label} (+{pts})")
        elif risk.get(key) is not False:
            # unknown / non-boolean: missing, never counted either way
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
    if not isinstance(rhy, dict):
        rhy = {}
    def _f(k):
        v = rhy.get(k, 0)
        return float(v) if type(v) in (int, float) and math.isfinite(v) else 0.0
    cv, sl = _f("rr_cv"), _f("short_long_frac")
    ac1, ent, hr = _f("rr_autocorr1"), _f("rr_entropy"), _f("heart_rate_bpm")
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

def reason(patient, analysis, rhy):
    """Full case reasoning: what, why, how sure, what next, what could fool us."""
    if not isinstance(analysis, dict) or "band" not in analysis:
        raise ValueError("analysis must be an object with a band")
    band = analysis["band"]
    if band not in ("low", "borderline", "high", "unreadable", "held"):
        # unknown band must never fall through to the low/regular text
        raise ValueError(f"unknown band {band!r}")
    risk = {}
    age = sex = None
    if patient:
        try:
            age, sex = patient.get("age"), patient.get("sex")
            r = patient.get("risk")
        except AttributeError:
            age = sex = r = None
        if isinstance(r, str):
            try: risk = json.loads(r)
            except ValueError: risk = {}  # corrupt risk = all unknown, incomplete
        else:
            risk = r or {}
    out = {"band": band, "differential": differential(rhy, band) if rhy else [],
           "rhythm_flags": rhythm_flags(rhy, band) if rhy else [],
           "differential_note": ("unvalidated heuristic ranking from measured pattern; "
               "also consider atrial flutter with variable conduction, multifocal atrial "
               "tachycardia, SVT with aberrancy, ventricular/paced rhythms, AV block, "
               "artifact; conditions can coexist"),
           "stroke_risk": cha2ds2_va(age, sex, risk)}
    if band == "held":
        out["assessment"] = "Governance hold: no inference was run on this trace."
        out["uncertainty"] = "total — consent/eligibility gate not yet satisfied"
        out["next_action"] = "Resolve governance hold, then clinician release re-scores stored waveform"
    elif band == "unreadable":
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
        _d = DEFAULT_PROTOCOL["repeat_days_borderline"]
        out["next_action"] = (f"Clinician review plus repeat recordings day +{_d[0]} and "
                              f"day +{_d[1]} (paroxysmal AFib hides)")
    elif band == "low":
        out["assessment"] = "Regular rhythm pattern; no AFib signal in this trace."
        out["uncertainty"] = "a single short trace cannot exclude paroxysmal AFib"
        out["next_action"] = "Routine re-screen per program schedule; sooner if palpitations/syncope/stroke symptoms"
    _lo, _hi = DEFAULT_PROTOCOL["urgent_hr_bpm"]
    out["red_flags"] = ("Escalate same day regardless of band if: chest pain, severe breathlessness, "
                        f"syncope, focal weakness/speech change, HR>{_hi} or <{_lo} with symptoms "
                        f"(protocol {DEFAULT_PROTOCOL['version']})")
    return out

cha2ds2_vasc = cha2ds2_va  # legacy name; score is CHA2DS2-VA
