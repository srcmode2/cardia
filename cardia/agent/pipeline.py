"""Ingestion parsers + referral letter. Real-world formats, strict errors."""
import io, json, re
import numpy as np
from .core import InputError

def parse_csv(text):
    """Accept: one value/line; comma/semicolon/tab separated; optional header;
    optional time column (first of two numeric columns is time if monotonic)."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8", errors="strict")
        except UnicodeDecodeError as e:
            raise InputError(f"CSV is not valid UTF-8: {e}")
    if not isinstance(text, str):
        raise InputError("CSV input must be text or UTF-8 bytes")
    rows = []
    for idx, line in enumerate(text.strip().splitlines()):
        if not line.strip():
            continue
        parts = [p for p in re.split(r"[,;\t ]+", line.strip()) if p != ""]
        nums = []
        for p in parts:
            try: nums.append(float(p))
            except ValueError: nums = None; break
        if nums:
            rows.append(nums)
        elif rows or idx > 0:
            # only a single leading header line may be non-numeric;
            # silently skipping rows would corrupt the trace timeline
            raise InputError(f"CSV line {idx+1} is not numeric")
    if len(rows) < 100:
        raise InputError(f"CSV has {len(rows)} numeric rows; need a real ECG trace")
    width = max(len(r) for r in rows)
    if any(len(r) != width for r in rows):
        raise InputError("CSV rows have inconsistent column counts")
    if not np.all(np.isfinite(np.array(rows, dtype=float))):
        raise InputError("CSV contains NaN or infinite values")
    if width > 2:
        raise InputError(
            f"CSV has {width} columns; export a single lead "
            "(optionally with a time column) - extra leads are never "
            "silently dropped")
    if width == 1:
        return [r[0] for r in rows]
    col0 = np.array([r[0] for r in rows]); col1 = np.array([r[1] for r in rows])
    if np.all(np.diff(col0) > 0):  # time column first
        return col1.tolist()
    return col0.tolist()

def _clean_line(v, cap=200):
    # Referral is a clinical document: embedded newlines/control chars
    # in names/labels must not forge extra letter lines.
    return "".join(ch if 32 <= ord(ch) != 127 else " "
                   for ch in str(v or ""))[:cap]

def referral_letter(patient, recording_detail, outcome_label="afib_confirmed"):
    """Plain referral text from recorded facts only. Screening language."""
    patient = patient or {}
    recording_detail = recording_detail or {}
    outcome_label = _clean_line(outcome_label, 64)
    r = recording_detail.get("reasoning", {}) or {}
    sr = r.get("stroke_risk", {})
    lines = [
        "CARDIA SCREENING REFERRAL (screening result, not a diagnosis)",
        f"Patient: {_clean_line(patient.get('name',''))}  Age: {patient.get('age','unknown')}",
        f"Single-lead ECG: band={recording_detail.get('band')} "
        f"score={recording_detail.get('afib_score')} "
        f"HR={recording_detail.get('heart_rate_bpm')} bpm "
        f"RR-CV={recording_detail.get('rr_cv')}",
        f"Clinician confirmation: {outcome_label}",
        f"Assessment: {r.get('assessment','')}",
        (f"CHA2DS2-VA (ESC 2024, provisional): {sr.get('score')} "
         f"{'; '.join(sr.get('components', []))}"
         if sr.get('status') == 'calculated' else
         f"CHA2DS2-VA (ESC 2024): INCOMPLETE assessment, partial "
         f"{sr.get('partial_score')} from recorded factors "
         f"({'; '.join(sr.get('components', [])) or 'none'}); "
         f"do not treat as zero risk"),
    ]
    if sr.get("missing_inputs"):
        lines.append(f"Missing risk inputs to collect: {', '.join(sr['missing_inputs'])}")
    lines += ["Clinician-review considerations (approved protocol, not automatic instructions): 12-lead ECG, CBC/metabolic panel/TSH, transthoracic echo,",
              "anticoagulation and rate/rhythm decision by receiving clinician.",
              r.get("red_flags", "")]
    return "\n".join(lines)
