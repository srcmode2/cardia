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
    # Excel/device exports often carry a UTF-8 BOM; without stripping it
    # the first sample was silently dropped as a "header" line.
    text = text.lstrip("\ufeff")
    if len(text) > 20_000_000:  # same 20MB body cap as the API
        raise InputError("CSV over 20MB cap")
    rows = []
    for idx, line in enumerate(text.strip().splitlines()):
        if not line.strip():
            continue
        if len(line) > 4096:
            raise InputError(f"CSV line {idx+1} is implausibly long")
        stripped = line.strip()
        # An empty field (,, / leading delimiter) is a missing value:
        # filtering it out would silently shift columns. A single
        # trailing delimiter is a common export artefact and is allowed.
        if re.search(r"[,;\t]\s*[,;\t]", stripped) or stripped[0] in ",;\t":
            raise InputError(f"CSV line {idx+1} has an empty field")
        parts = [p for p in re.split(r"[,;\t ]+", stripped) if p != ""]
        nums = []
        for p in parts:
            if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
                p = p[1:-1]  # quoted numeric field, not a header
            if "_" in p: nums = None; break
            try: nums.append(float(p))
            except ValueError: nums = None; break
        if nums:
            rows.append(nums)
            if len(rows) > 300000:  # same 10 min @ 500 Hz cap as ingest
                raise InputError("CSV over 300000-row cap")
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
    mono0, mono1 = np.all(np.diff(col0) > 0), np.all(np.diff(col1) > 0)
    if mono0 and mono1:
        # Both monotonic: cannot tell time from signal, and a real ECG
        # trace is never monotonic over 100+ samples. Guessing would
        # score the time column as the waveform.
        raise InputError(
            "CSV has two monotonic columns; cannot tell time from signal - "
            "export a single lead (optionally with time)")
    if mono0:  # time column first
        return col1.tolist()
    if mono1:  # time column second
        return col0.tolist()
    raise InputError(
        "CSV has two non-monotonic columns; cannot tell signal from a "
        "second lead - export a single lead (optionally with time), "
        "extra leads are never silently dropped")

def _clean_line(v, cap=200):
    # Referral is a clinical document: embedded newlines/control chars
    # in names/labels must not forge extra letter lines.
    return "".join(ch if 32 <= ord(ch) != 127 else " "
                   for ch in str(v or ""))[:cap]

def referral_letter(patient, recording_detail, outcome_label="afib_confirmed"):
    """Plain referral text from recorded facts only. Screening language."""
    patient = patient if isinstance(patient, dict) else {}
    recording_detail = recording_detail if isinstance(recording_detail, dict) else {}
    outcome_label = _clean_line(outcome_label, 64)
    r = recording_detail.get("reasoning", {})
    r = r if isinstance(r, dict) else {}
    sr = r.get("stroke_risk", {})
    sr = sr if isinstance(sr, dict) else {}
    _comps = sr.get("components", [])
    _comps = [_clean_line(c, 80) for c in _comps] if isinstance(_comps, (list, tuple)) else []
    _missing = sr.get("missing_inputs")
    _missing = [_clean_line(m, 80) for m in _missing] if isinstance(_missing, (list, tuple)) else []
    lines = [
        "CARDIA SCREENING REFERRAL (screening result, not a diagnosis)",
        f"Patient: {_clean_line(patient.get('name',''))}  Age: {_clean_line(patient.get('age','unknown'), 16)}",
        f"Single-lead ECG: band={_clean_line(recording_detail.get('band'), 32)} "
        f"score={_clean_line(recording_detail.get('afib_score'), 32)} "
        f"HR={_clean_line(recording_detail.get('heart_rate_bpm'), 32)} bpm "
        f"RR-CV={_clean_line(recording_detail.get('rr_cv'), 32)}",
        f"Clinician confirmation: {outcome_label}",
        f"Assessment: {_clean_line(r.get('assessment',''), 500)}",
        (f"CHA2DS2-VA (ESC 2024, provisional): {_clean_line(sr.get('score'), 16)} "
         f"{'; '.join(_comps)}"
         if sr.get('status') == 'calculated' else
         f"CHA2DS2-VA (ESC 2024): INCOMPLETE assessment, partial "
         f"{_clean_line(sr.get('partial_score'), 16)} from recorded factors "
         f"({'; '.join(_comps) or 'none'}); "
         f"do not treat as zero risk"),
    ]
    if _missing:
        lines.append(f"Missing risk inputs to collect: {', '.join(_missing)}")
    lines += ["Clinician-review considerations (approved protocol, not automatic instructions): 12-lead ECG, CBC/metabolic panel/TSH, transthoracic echo,",
              "anticoagulation and rate/rhythm decision by receiving clinician.",
              _clean_line(r.get("red_flags", ""), 500)]
    return "\n".join(lines)
