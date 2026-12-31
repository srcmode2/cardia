"""Clinical reasoning layer — structured like a doctor's read.
Deterministic evidence engine: every statement traces to a measured
feature or is explicitly labelled not-measured/unknown. Differential
with evidence for AND against, uncertainty sources, what would change
the assessment, discriminating next tests, red flags, pre-referral
contraindication questions, longitudinal trend. Display only: the
clinician decides; this layer makes no diagnosis and orders nothing.
No generative text, no invented findings."""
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
    if missing:
        interpretation = (f"INCOMPLETE: partial sum {score} is a floor, not the "
                          f"score; missing {', '.join(missing)} could raise it. "
                          "Do not use for any treatment decision until inputs "
                          "are completed and AFib is clinician-confirmed.")
    else:
        interpretation = (f"Calculated {score} from recorded factors; provisional "
                          "until AFib clinician-confirmed and bleeding/"
                          "contraindication check done.")
    return {"score": score if not missing else None,
            "partial_score": score, "status": status,
            "components": parts, "missing_inputs": missing,
            "interpretation": interpretation,
            "guideline": "CHA2DS2-VA, ESC 2024",
            "provisional": True,
            "note": "provisional until AFib clinician-confirmed; anticoagulation "
                    "recommended at score >=2, consider at 1; decision is the "
                    "clinician's, with bleeding/contraindication check"}

def _feat(rhy, k):
    v = rhy.get(k) if isinstance(rhy, dict) else None
    return float(v) if type(v) in (int, float) and math.isfinite(v) else None

def differential(rhy, band):
    """Rank competing explanations from measured rhythm pattern.
    Each candidate carries evidence for, evidence against, what would
    change the ranking, and the test that discriminates. Atrial
    activity (P waves / flutter waves) is NOT measured by the RR
    feature set, so flutter/MAT can be neither confirmed nor excluded
    here — stated, never papered over."""
    if not isinstance(rhy, dict):
        rhy = {}
    # Missing features are missing, never zero: defaulting them invented
    # a 0 bpm bradycardia differential from an empty feature dict
    # (round-3 hostile probe). No core features = no ranking.
    core_feats = {k: _feat(rhy, k) for k in
                  ("rr_cv", "short_long_frac", "rr_autocorr1",
                   "rr_entropy", "heart_rate_bpm")}
    missing = [k for k, v in core_feats.items() if v is None]
    if missing:
        return [{"condition": "insufficient measured features",
                 "evidence_strength": 0,
                 "evidence": [f"not measured: {', '.join(missing)}"],
                 "evidence_for": [],
                 "evidence_against": [f"not measured: {', '.join(missing)}; "
                                      "no differential ranking is possible "
                                      "from absent features"],
                 "what_would_change_mind": "A readable trace with measured "
                 "RR features, or clinician visual read of the waveform.",
                 "discriminating_test": "clinician visual read / repeat "
                 "recording"}]
    cv, sl = core_feats["rr_cv"], core_feats["short_long_frac"]
    ac1, ent, hr = (core_feats["rr_autocorr1"], core_feats["rr_entropy"],
                    core_feats["heart_rate_bpm"])
    qrs = _feat(rhy, "qrs_width_s")
    beats = _feat(rhy, "beats")
    cands = []

    # --- AFib: irregularly irregular, high entropy, patternless
    af, af_for, af_against = 0, [], []
    if cv > 0.12: af += 2; af_for.append(f"RR CV {cv:.3f} > 0.12 (marked irregularity)")
    elif cv > 0.08: af += 1; af_for.append(f"RR CV {cv:.3f} (moderate irregularity)")
    else: af_against.append(f"RR CV {cv:.3f} <= 0.08 (near-regular; AFib usually irregular)")
    if ent > 1.8: af += 2; af_for.append(f"RR entropy {ent:.2f} > 1.8 (patternless intervals)")
    else: af_against.append(f"RR entropy {ent:.2f} <= 1.8 (intervals not fully patternless)")
    if abs(ac1) < 0.25 and cv > 0.08:
        af += 1; af_for.append(f"lag-1 autocorrelation {ac1:.2f} (no repeating pattern)")
    elif ac1 >= 0.35:
        af_against.append(f"lag-1 autocorrelation {ac1:.2f} (smooth structured variation favours sinus mechanism)")
    elif ac1 <= -0.15:
        af_against.append(f"lag-1 autocorrelation {ac1:.2f} (alternating short-long structure favours ectopy)")
    if sl < 0.08 and cv > 0.08:
        af += 1; af_for.append(f"short-long couplet fraction {sl:.3f} low (irregularity not couplet-structured)")
    elif sl >= 0.08:
        af_against.append(f"short-long couplet fraction {sl:.3f} (ectopy explains part of the irregularity)")
    cands.append(("atrial fibrillation", af, af_for, af_against,
                  "A regular repeat trace, visible P wave before each QRS on "
                  "12-lead, or irregularity fully explained by ectopic couplets "
                  "would move this down; irregularly irregular rhythm with no "
                  "discrete atrial activity on 12-lead would confirm it.",
                  "clinician visual read of this trace, then 12-lead ECG"))

    # --- Atrial flutter: RR features cannot see flutter waves
    fl, fl_for, fl_against = 0, [], []
    if 120 <= hr <= 170 and cv < 0.08:
        fl += 2; fl_for.append(f"heart rate {hr:.0f} bpm regular (compatible with 2:1 flutter conduction, also sinus/SVT tachycardia)")
    elif cv > 0.08:
        fl += 1; fl_for.append("irregular conduction could mimic AFib on RR features; flutter waves not measured, so not excludable here")
    if cv <= 0.08 and not (120 <= hr <= 170):
        fl_against.append(f"regular rhythm at {hr:.0f} bpm gives no RR-pattern reason to suspect flutter")
    if ent > 1.8 and abs(ac1) < 0.25:
        fl_against.append("patternless high-entropy irregularity is more typical of AFib than flutter with variable conduction")
    cands.append(("atrial flutter", fl, fl_for, fl_against,
                  "Sawtooth flutter waves (best II/III/aVF/V1) or atrial rate "
                  "~300/min on 12-lead would move this to top; discrete P waves "
                  "or confirmed AFib pattern would remove it.",
                  "12-lead ECG (atrial activity is not in the RR feature set)"))

    # --- Ectopy: structured short-long couplets
    ec, ec_for, ec_against = 0, [], []
    if sl > 0.10: ec += 3; ec_for.append(f"short-long couplet fraction {sl:.3f} > 0.10 (premature beat + pause pattern)")
    elif sl > 0.05: ec += 1; ec_for.append(f"short-long couplet fraction {sl:.3f} (some couplet structure)")
    else: ec_against.append(f"short-long couplet fraction {sl:.3f} low (little couplet structure)")
    if ac1 <= -0.15:
        ec += 1; ec_for.append(f"lag-1 autocorrelation {ac1:.2f} (alternating intervals)")
    if ent > 1.8 and sl < 0.08:
        ec_against.append("high patternless entropy without couplets is not explained by ectopy alone")
    cands.append(("ectopy (premature beats)", ec, ec_for, ec_against,
                  "Premature wide/narrow complexes with compensatory pauses on "
                  "the trace/12-lead would confirm; irregularity persisting "
                  "between ectopics would push back toward AFib (both can coexist).",
                  "clinician visual read; 12-lead/Holter to quantify ectopy burden"))

    # --- Sinus tachycardia: fast, regular, structured
    st, st_for, st_against = 0, [], []
    if hr > 100 and cv < 0.08:
        st += 3; st_for.append(f"heart rate {hr:.0f} bpm with RR CV {cv:.3f} (fast and regular)")
    elif hr > 100 and cv < 0.12:
        st += 1; st_for.append(f"heart rate {hr:.0f} bpm, mild irregularity")
    if hr <= 100:
        st_against.append(f"heart rate {hr:.0f} bpm is not tachycardic")
    if cv >= 0.12:
        st_against.append(f"RR CV {cv:.3f} too irregular for uncomplicated sinus tachycardia")
    cands.append(("sinus tachycardia", st, st_for, st_against,
                  "P wave before each QRS with gradual rate change favours sinus; "
                  "absent/abnormal atrial activity or abrupt onset favours SVT/flutter. "
                  "Cause (fever, pain, anaemia, thyrotoxicosis, hypovolaemia) is "
                  "clinical, not in this trace.",
                  "12-lead ECG + clinical cause review"))

    # --- Sinus arrhythmia: smooth variation, positive autocorrelation
    sa, sa_for, sa_against = 0, [], []
    # Chapman SR-only evaluation: smooth autocorrelation alone labelled
    # 46/78 normal sinus traces "sinus arrhythmia". Require actual
    # interval variation, not just structure, before naming it.
    if ac1 > 0.35 and cv >= 0.05: sa += 3; sa_for.append(f"lag-1 autocorrelation {ac1:.2f} with RR CV {cv:.3f} (smooth phasic variation)")
    if 0.05 <= cv <= 0.12 and ac1 > 0.2: sa += 1; sa_for.append(f"RR CV {cv:.3f} modest with structured variation")
    if cv < 0.05: sa_against.append(f"RR CV {cv:.3f} minimal variation; normal sinus rhythm, not arrhythmia")
    if cv > 0.12: sa_against.append(f"RR CV {cv:.3f} larger than typical sinus arrhythmia")
    if ac1 < 0.2: sa_against.append(f"lag-1 autocorrelation {ac1:.2f} lacks smooth phasic pattern")
    if hr > 100:
        sa = min(sa, 1)
        sa_against.append(f"heart rate {hr:.0f} bpm tachycardic: sinus arrhythmia does not explain the rate")
    cands.append(("sinus arrhythmia", sa, sa_for, sa_against,
                  "Phasic variation with respiration and normal P waves would "
                  "confirm; patternless irregularity on longer recording would not.",
                  "longer rhythm strip / repeat recording"))

    # --- Regular rate abnormality (brady/tachy, regular)
    rt, rt_for, rt_against = 0, [], []
    if hr > 110 and cv < 0.08: rt += 3; rt_for.append(f"heart rate {hr:.0f} bpm regular")
    if hr < 50 and cv < 0.08: rt += 3; rt_for.append(f"heart rate {hr:.0f} bpm regular (bradycardic)")
    if 50 <= hr <= 110: rt_against.append(f"heart rate {hr:.0f} bpm within 50-110")
    if cv >= 0.08: rt_against.append("rhythm is irregular, not a pure rate problem")
    if qrs is not None and qrs > DEFAULT_PROTOCOL["wide_qrs_s"]:
        rt_for.append(f"QRS width proxy {qrs*1000:.0f} ms > 120 ms (wide complex; morphology not measured)")
    cands.append(("regular rate abnormality", rt, rt_for, rt_against,
                  "12-lead morphology and atrial activity separate sinus, SVT, "
                  "flutter, AV block and ventricular/paced rhythms — none "
                  "distinguishable from RR features alone.",
                  "12-lead ECG"))

    # Wide complex stands alone: previously it only decorated the
    # rate candidate and vanished entirely at a normal rate.
    if qrs is not None and qrs > DEFAULT_PROTOCOL["wide_qrs_s"]:
        cands.append(("wide-complex rhythm (morphology not measured)", 2,
                      [f"QRS width proxy {qrs*1000:.0f} ms > 120 ms"],
                      ["width proxy only; bundle branch block, ventricular, "
                       "paced and aberrancy patterns are not separable here"],
                      "12-lead morphology separates bundle branch block, "
                      "ventricular/paced rhythms and aberrancy.",
                      "12-lead ECG"))

    cands.sort(key=lambda c: -c[1])
    out = [{"condition": n, "evidence_strength": s,
            "evidence": f or a, "evidence_for": f, "evidence_against": a,
            "what_would_change_mind": w, "discriminating_test": t,
            "evidence_strength_note": "unvalidated heuristic count, "
            "not a probability and not calibrated"}
           for n, s, f, a, w, t in cands if s > 0]
    # AF vs flutter with variable conduction is indistinguishable on RR
    # features: Chapman flutter traces ranked AF first in 77/88 scored.
    # The ranking must say so instead of presenting AF as the answer.
    names = [d["condition"] for d in out]
    if "atrial fibrillation" in names and "atrial flutter" in names:
        for d in out:
            if d["condition"] in ("atrial fibrillation", "atrial flutter"):
                other = ("atrial flutter" if d["condition"] ==
                         "atrial fibrillation" else "atrial fibrillation")
                d["indistinguishable_from"] = [other]
                d["ranking_note"] = (
                    "AF and flutter with variable conduction cannot be "
                    "separated by RR features (atrial activity not "
                    "measured); order is heuristic, not a diagnosis. "
                    "In Chapman external data flutter ranked AF-first "
                    "in 77/88 scored traces.")
    if beats is not None and beats < 10:
        for d in out:
            d["low_beat_count"] = beats
            d["evidence_against"] = d["evidence_against"] + [
                f"only {beats:.0f} beats measured; RR statistics from "
                "so few intervals are unreliable"]
    return out or [{"condition": "no rhythm abnormality pattern",
                    "evidence_strength": 0,
                    "evidence": [f"RR CV {cv:.3f}", f"heart rate {hr:.0f} bpm"],
                    "evidence_for": [f"RR CV {cv:.3f}", f"heart rate {hr:.0f} bpm"],
                    "evidence_against": [],
                    "what_would_change_mind": "Symptoms (palpitations, syncope) or "
                    "an irregular repeat trace would reopen the differential; a "
                    "single regular trace does not exclude paroxysmal AFib.",
                    "discriminating_test": "repeat recording if symptoms; longer "
                    "monitoring only on clinician judgement"}]

# Questions a doctor asks before referral/anticoagulation decisions.
# Unknown is unknown: none of these are recorded in Cardia, so every
# one is a question, never an assumed answer.
PRE_REFERRAL_QUESTIONS = [
    "bleeding history: prior major bleed, intracranial haemorrhage, GI bleed, recent surgery/trauma?",
    "current anticoagulant or antiplatelet therapy, NSAIDs, interacting medicines?",
    "blood pressure control (uncontrolled hypertension raises bleeding risk)?",
    "renal and liver function known (affects drug choice/dose if clinician confirms AFib)?",
    "anaemia / platelet problems known?",
    "alcohol use, falls/frailty, adherence and follow-up access?",
    "drug allergy, pregnancy where relevant, patient preference and consent to referral?",
    "thyroid disease, heart failure, valvular disease, prior stroke/TIA — recorded or missing?",
    "symptoms now: palpitations, breathlessness, chest pain, syncope, focal neurology?",
]

def longitudinal_trend(events):
    """Trend over prior recordings. AI bands and clinician decisions are
    counted separately and never merged; corrupt values are ignored and
    counted, never invented. Display only."""
    if not isinstance(events, list):
        events = []
    bands, scores, hrs, decisions, ignored = {}, [], [], 0, 0
    for e in events:
        if not isinstance(e, dict):
            ignored += 1; continue
        if e.get("type") == "clinician_decision":
            decisions += 1; continue
        b = e.get("band")
        if b in ("low", "borderline", "high", "unreadable", "held"):
            bands[b] = bands.get(b, 0) + 1
        elif b is not None:
            ignored += 1
        s = e.get("score", e.get("afib_score"))
        if type(s) in (int, float) and math.isfinite(s) and 0 <= s <= 1:
            scores.append(float(s))
        elif s is not None:
            ignored += 1  # out-of-range score is corrupt, not a trend
        h = e.get("heart_rate_bpm", e.get("hr"))
        if type(h) in (int, float) and math.isfinite(h) and 20 <= h <= 300:
            hrs.append(float(h))
        elif h is not None:
            ignored += 1
    n = sum(bands.values())
    out = {"recordings": n, "by_band": bands,
           "clinician_decisions": decisions,
           "ignored_corrupt_values": ignored,
           "note": "AI screening bands over time; not diagnoses. Clinician "
                   "decisions counted separately."}
    if len(scores) >= 2:
        out["score_first"], out["score_latest"] = scores[0], scores[-1]
        out["score_delta"] = round(scores[-1] - scores[0], 4)
    if len(hrs) >= 2:
        out["hr_first_bpm"], out["hr_latest_bpm"] = hrs[0], hrs[-1]
        out["hr_delta_bpm"] = round(hrs[-1] - hrs[0], 1)
    if n:
        out["unreadable_fraction"] = round(bands.get("unreadable", 0) / n, 3)
    patterns = []
    if bands.get("high") and bands.get("low"):
        patterns.append("mixed high and low bands over time: compatible with "
                        "paroxysmal rhythm, ectopy burden change, or false "
                        "flags — clinician review of traces, not score alone")
    if bands.get("high", 0) >= 2:
        patterns.append("repeated high bands: persistence strengthens the case "
                        "for clinician confirmation, still not a diagnosis")
    if bands.get("unreadable", 0) >= 2:
        patterns.append("repeated unreadable traces: acquisition problem or "
                        "hard-to-record patient; alternative ECG route to consider")
    if n == 1:
        patterns.append("single recording: no trend; paroxysmal AFib neither "
                        "shown nor excluded")
    out["patterns"] = patterns
    return out

def reason(patient, analysis, rhy, history=None):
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
    # measured features only: absent/non-finite stays absent, not zero
    measured = {}
    for k, unit in [("heart_rate_bpm", "bpm"), ("beats", "beats"),
                    ("rr_cv", "ratio"), ("rmssd_ms", "ms"),
                    ("rr_entropy", "bits"), ("short_long_frac", "fraction"),
                    ("rr_autocorr1", "correlation"), ("qrs_width_s", "s")]:
        v = _feat(rhy, k) if isinstance(rhy, dict) else None
        if v is not None:
            measured[k] = {"value": v, "unit": unit}
    thr = DEFAULT_PROTOCOL["thresholds_locked"]
    score = analysis.get("afib_score")
    score = float(score) if type(score) in (int, float) and math.isfinite(score) else None
    quality = analysis.get("quality_score")
    quality = float(quality) if type(quality) in (int, float) and math.isfinite(quality) else None
    score_context = None
    if score is not None:
        nearest = min((thr["borderline"], thr["high"]), key=lambda t: abs(score - t))
        score_context = {
            "afib_score": score, "locked_thresholds": dict(thr),
            "nearest_threshold": nearest,
            "margin_to_nearest_threshold": round(abs(score - nearest), 4),
            "near_threshold": abs(score - nearest) < 0.05,
            "quality_score": quality,
            "interpretation": "screening score against locked thresholds; "
                              "not a diagnosis and not the probability this "
                              "patient has AFib (that depends on prevalence "
                              "and clinician trace confirmation)"}
    elif quality is not None:
        score_context = {"afib_score": None, "quality_score": quality,
                         "locked_thresholds": dict(thr),
                         "interpretation": "no AFib score issued (quality gate / "
                                           "governance); absence of score is not "
                                           "a normal result"}
    stroke = cha2ds2_va(age, sex, risk)
    # Held = no inference run; unreadable = quality gate rejected.
    # Running the differential on either contradicts the assessment
    # and leaks an AF ranking from noise/governance-held traces
    # (round-3 probe: both returned AF evidence_strength 6).
    _no_inference = band in ("held", "unreadable")
    # Score/band/quality must agree with locked thresholds; a tampered
    # or corrupt combination must not read as a coherent result.
    inconsistencies = []
    if score is not None and not (0 <= score <= 1):
        inconsistencies.append(f"afib_score {score} outside [0,1]")
    if quality is not None and not (0 <= quality <= 1):
        inconsistencies.append(f"quality_score {quality} outside [0,1]")
    if band in ("low", "borderline", "high"):
        if score is None:
            inconsistencies.append(f"band {band} with no afib_score")
        elif 0 <= score <= 1:
            _expect = ("high" if score >= thr["high"] else
                       "borderline" if score >= thr["borderline"]
                       else "low")
            if _expect != band:
                inconsistencies.append(
                    f"band {band} contradicts afib_score {score} under "
                    f"locked thresholds (expected {_expect})")
        if quality is not None and quality >= thr["quality"]:
            inconsistencies.append(
                f"quality_score {quality} at/above locked reject "
                f"threshold {thr['quality']} but band {band} was scored")
    if band == "unreadable" and score is not None:
        inconsistencies.append("unreadable band carrying an afib_score")
    out = {"band": band,
           "differential": ([] if _no_inference or not rhy
                            else differential(rhy, band)),
           "differential_note_no_inference": (
               "no differential: governance hold / quality gate means "
               "no rhythm inference was run on this trace"
               if _no_inference else None),
           "result_inconsistencies": inconsistencies,
           "rhythm_flags": ([] if _no_inference or not rhy
                            else rhythm_flags(rhy, band)),
           "measured_features": measured,
           "not_measured": ["atrial activity (P waves / flutter waves)",
                            "QRS morphology beyond width proxy",
                            "ST/T changes", "axis/intervals beyond RR pattern"],
           "score_context": score_context,
           "differential_note": ("unvalidated heuristic ranking from measured pattern; "
               "also consider atrial flutter with variable conduction, multifocal atrial "
               "tachycardia, SVT with aberrancy, ventricular/paced rhythms, AV block, "
               "artifact; conditions can coexist"),
           "stroke_risk": stroke,
           "clinician_decision_required": True,
           "diagnosis_made": False, "treatment_ordered": False,
           "longitudinal": (longitudinal_trend(history) if history is not None
                            else {"status": "not_supplied_to_reasoning_layer",
                                  "note": "see patient timeline longitudinal_trend; "
                                          "absence here is not absence of history"})}
    # uncertainty: named sources, not a vibe
    sources = ["single-lead trace; atrial activity not measured",
               "protocol 0.1-draft, no named clinical owner approval"]
    if band == "borderline":
        sources.append("borderline band: ectopy and paroxysmal AFib overlap here")
    if score_context and score_context.get("near_threshold"):
        sources.append(f"score {score} within 0.05 of locked threshold "
                       f"{score_context['nearest_threshold']}: small signal "
                       "changes could move the band")
    if any(f.get("flag") == "ectopy_pattern_observed" for f in out["rhythm_flags"]):
        sources.append("ectopy pattern observed: frequent ectopy is the dominant "
                       "false-flag mechanism in external MIT-BIH evaluation")
    if stroke["missing_inputs"]:
        sources.append("stroke-risk inputs missing: "
                       + ", ".join(stroke["missing_inputs"]))
    if not rhy:
        sources.append("no rhythm features available for this recording")
    _sym = analysis.get("symptoms")
    if _sym is not None and not isinstance(_sym, dict):
        sources.append("symptoms field malformed (not an object); "
                       "symptom status unknown, ask the patient")
    level = {"held": "total", "unreadable": "total", "borderline": "high",
             "high": "moderate", "low": "moderate"}[band]
    out["uncertainty_detail"] = {"level": level, "sources": sources}

    if band == "held":
        out["assessment"] = "Governance hold: no inference was run on this trace."
        out["uncertainty"] = "total — consent/eligibility gate not yet satisfied"
        out["next_action"] = "Resolve governance hold, then clinician release re-scores stored waveform"
        out["what_would_change_mind"] = ["Consent/eligibility resolved and "
                                         "clinician releases the hold: only then "
                                         "is there a result to reason about."]
        out["next_tests"] = []
    elif band == "unreadable":
        out["assessment"] = "No assessment possible: signal quality gate rejected this trace."
        out["uncertainty"] = "total — noise mimics AFib in RR features, so no score was issued"
        out["next_action"] = "Re-record: dry skin, firm electrode contact, sit still, away from mains chargers"
        out["what_would_change_mind"] = ["A readable repeat trace. Repeated "
                                         "unreadable traces change the question "
                                         "from rhythm to acquisition route "
                                         "(operator review / 12-lead)."]
        out["next_tests"] = [
            {"test": "repeat single-lead recording", "why": "quality gate rejected this trace; no score exists",
             "trigger": "now, with acquisition coaching"},
            {"test": "12-lead ECG", "why": "alternative route if repeats stay unreadable",
             "trigger": "second unreadable or clinician concern"}]
    elif band == "high":
        out["assessment"] = "Rhythm pattern consistent with AFib screening-positive. Not a diagnosis."
        out["uncertainty"] = ("other rhythms and irregular-normal patients false-flag; "
                              "clinician must visually confirm the trace")
        out["next_action"] = ("Clinician confirmation now. If confirmed, clinician-review "
                              "considerations under approved protocol (not automatic "
                              "instructions): 12-lead ECG, labs, echo, stroke-risk "
                              "assessment, anticoagulation decision, rate/rhythm plan")
        out["what_would_change_mind"] = [
            "Clinician visual read showing discrete P waves / regular rhythm: downgrade.",
            "Irregularity fully explained by ectopic couplets or flutter with variable conduction on 12-lead: reclassify, still clinician-managed.",
            "Irregularly irregular rhythm, no discrete atrial activity on 12-lead: confirms AFib (clinician diagnosis).",
            "Symptoms or extreme rate would escalate urgency regardless of band."]
        out["next_tests"] = [
            {"test": "clinician visual read of this trace", "why": "screening-positive is not a diagnosis",
             "trigger": "now"},
            {"test": "12-lead ECG", "why": "atrial activity, morphology, rate, intervals the single lead cannot show",
             "trigger": "clinician confirmation pathway"},
            {"test": "repeat / longer monitoring (e.g. Holter)", "why": "burden and paroxysmal pattern if confirmation is equivocal",
             "trigger": "clinician judgement after 12-lead"},
            {"test": "labs/echo considerations", "why": "only if clinician confirms AFib, under approved protocol",
             "trigger": "post-confirmation, not automatic"}]
    elif band == "borderline":
        out["assessment"] = "Indeterminate: pattern neither clearly regular nor AFib-like."
        out["uncertainty"] = "high — borderline band is where ectopy and early/paroxysmal AFib overlap"
        _d = DEFAULT_PROTOCOL["repeat_days_borderline"]
        out["next_action"] = (f"Clinician review plus repeat recordings day +{_d[0]} and "
                              f"day +{_d[1]} (paroxysmal AFib hides)")
        out["what_would_change_mind"] = [
            "Repeat trace clearly irregularly irregular: escalate as high.",
            "Repeats regular with ectopy explaining the pattern: de-escalate, quantify ectopy.",
            "Symptoms during repeats (palpitations/syncope) raise urgency independent of score."]
        out["next_tests"] = [
            {"test": "clinician visual read of this trace", "why": "borderline is an overlap zone, not a result",
             "trigger": "now"},
            {"test": f"repeat recordings day +{_d[0]} and +{_d[1]}", "why": "paroxysmal AFib hides between traces",
             "trigger": "protocol schedule (draft, unapproved)"},
            {"test": "12-lead ECG / longer monitoring", "why": "if repeats stay borderline or symptoms occur",
             "trigger": "clinician judgement"}]
    elif band == "low":
        out["assessment"] = "Regular rhythm pattern; no AFib signal in this trace."
        out["uncertainty"] = "a single short trace cannot exclude paroxysmal AFib"
        out["next_action"] = "Routine re-screen per program schedule; sooner if palpitations/syncope/stroke symptoms"
        out["what_would_change_mind"] = [
            "Palpitations, syncope, stroke symptoms, or an irregular repeat trace reopen the differential.",
            "Frequent ectopy on review would change follow-up even with a low AFib band."]
        out["next_tests"] = [
            {"test": "routine re-screen", "why": "single trace cannot exclude paroxysmal AFib",
             "trigger": "programme schedule"},
            {"test": "repeat / longer monitoring", "why": "only if symptoms or clinician concern",
             "trigger": "symptom-driven, clinician judgement"}]
    _lo, _hi = DEFAULT_PROTOCOL["urgent_hr_bpm"]
    hr = _feat(rhy, "heart_rate_bpm") if isinstance(rhy, dict) else None
    present = []
    if hr is not None and (hr > _hi or hr < _lo):
        present.append(f"measured heart rate {hr:.0f} bpm outside urgent "
                       f"range {_lo}-{_hi} (candidate threshold, protocol "
                       f"{DEFAULT_PROTOCOL['version']} draft)")
    symptoms = analysis.get("symptoms")
    if isinstance(symptoms, dict):
        for s in ("chest_pain", "syncope", "severe_breathlessness"):
            if symptoms.get(s) is True:
                present.append(f"reported symptom: {s.replace('_', ' ')}")
    out["red_flags_present"] = present
    if present and band in ("low", "borderline"):
        # A low band must never read "routine re-screen" beside a
        # measured HR of 180 or reported chest pain (round-3 probe).
        out["next_action"] = ("Same-day clinician escalation for red "
                              "flag(s) present, regardless of band: "
                              + "; ".join(present))
        out["uncertainty_detail"]["sources"].append(
            "red flag present overrides band-based routine pathway")
    if inconsistencies:
        out["assessment"] = ("INCONSISTENT RESULT — do not act on the "
                             "band: " + "; ".join(inconsistencies) +
                             ". Clinician/integrity review required.")
        out["next_action"] = ("Integrity review of this recording "
                              "before any clinical pathway step; "
                              "repeat recording if clinician advises.")
        out["uncertainty_detail"]["level"] = "high"
        out["uncertainty_detail"]["sources"].append(
            "score/band/quality disagree under locked thresholds")
    out["red_flag_questions"] = [
        "chest pain, severe breathlessness, syncope, focal weakness or speech change now?",
        "palpitations with dizziness, or heart rate very fast/slow with symptoms?",
        "any bleeding, recent fall/head injury, or new neurology since last contact?"]
    out["red_flags"] = ("Escalate same day regardless of band if: chest pain, severe breathlessness, "
                        f"syncope, focal weakness/speech change, HR>{_hi} or <{_lo} with symptoms "
                        f"(protocol {DEFAULT_PROTOCOL['version']})")
    out["pre_referral_questions"] = (
        PRE_REFERRAL_QUESTIONS if band in ("high", "borderline") else [])
    out["pre_referral_note"] = (
        "Ask and record before referral/anticoagulation decisions; unknown "
        "answers are unknown, never assumed safe. Questions only — no "
        "treatment is ordered here."
        if band in ("high", "borderline") else
        "Not applicable to this band unless clinician review escalates.")
    return out

cha2ds2_vasc = cha2ds2_va  # legacy name; score is CHA2DS2-VA
