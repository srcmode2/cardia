"""Cardia interoperability lane (overnight tasks 31, 34, 35, 37, 39, 40).

Real formats only. Screening is never diagnosis: every export separates the
screening flag from any clinician-confirmed diagnosis, and no module here
creates a diagnosis. HL7 output is structurally standard but
PROFILE-UNVERIFIED (no receiving-system conformance test has been run).
"""
import os, re, uuid
from datetime import datetime, timezone

class InteropError(ValueError):
    """Caller-supplied interop input is invalid/unsupported; safe to show."""

# ---------------------------------------------------------------- 31: WFDB
def ingest_wfdb(path, channel=0, sampfrom=0, max_seconds=600):
    """Read a real WFDB record (e.g. PhysioNet AFDB in data/afdb/).

    Preserves header metadata. Rejects: missing files, bad channel,
    unsupported units, empty/non-finite signal, over-long window request.
    Returns samples in mV ready for core.ingest(samples, fs)."""
    base = re.sub(r"\.(hea|dat|atr)$", "", str(path))
    if not os.path.exists(base + ".hea"):
        raise InteropError(f"WFDB header not found: {base}.hea")
    if not os.path.exists(base + ".dat"):
        raise InteropError(f"WFDB signal file not found: {base}.dat")
    if type(channel) is not int or channel < 0:
        raise InteropError("channel must be a non-negative integer")
    if type(sampfrom) is not int or sampfrom < 0:
        raise InteropError("sampfrom must be a non-negative integer")
    if type(max_seconds) not in (int, float) or not (0 < max_seconds <= 600):
        raise InteropError("max_seconds must be within (0, 600]")
    try:
        import wfdb
    except ImportError as e:  # pragma: no cover
        raise InteropError("wfdb library not installed") from e
    try:
        header = wfdb.rdheader(base)
    except Exception as e:
        raise InteropError(f"unreadable WFDB header: {e}") from e
    if channel >= header.n_sig:
        raise InteropError(
            f"channel {channel} out of range: record has {header.n_sig} signal(s)")
    unit = (header.units[channel] or "").strip()
    if unit not in ("mV", "uV", "µV"):
        raise InteropError(f"unsupported signal unit {unit!r}: expected mV or uV")
    fs = int(header.fs)
    sampto = sampfrom + int(max_seconds * fs)
    if header.sig_len:
        sampto = min(sampto, int(header.sig_len))
    if sampto <= sampfrom:
        raise InteropError("empty sample window")
    try:
        rec = wfdb.rdrecord(base, sampfrom=sampfrom, sampto=sampto,
                            channels=[channel])
    except Exception as e:
        raise InteropError(f"unreadable WFDB signal: {e}") from e
    samples = rec.p_signal[:, 0].astype(float)
    if unit in ("uV", "µV"):
        samples = samples / 1000.0
    if len(samples) == 0 or not all(_finite(v) for v in samples[:1000]):
        raise InteropError("signal empty or non-finite")
    # Lead from header channel name (e.g. MLII, V5): pass to
    # core.ingest(lead_config=...) so it is recorded + validated there.
    from .protocol import normalize_lead_config
    try:
        lead_config = normalize_lead_config(header.sig_name[channel])[0]
    except ValueError:
        lead_config = "unknown"
    return {
        "samples": samples.tolist(), "fs": fs, "unit": "mV",
        "source": "wfdb", "lead_config": lead_config,
        "metadata": {
            "record_name": header.record_name, "n_sig": header.n_sig,
            "sig_names": list(header.sig_name), "units": list(header.units),
            "channel": channel, "channel_name": header.sig_name[channel],
            "sig_len_total": header.sig_len, "sampfrom": sampfrom,
            "n_samples_read": int(len(samples)),
            "comments": list(header.comments or []),
            "base_datetime": str(header.base_datetime) if header.base_datetime else None,
        },
    }

def _finite(v):
    return v == v and abs(v) != float("inf")

# ---------------------------------------------------------------- 34: HL7
def _hl7_escape(s):
    return (str(s).replace("\\", "\\E\\").replace("|", "\\F\\")
            .replace("^", "\\S\\").replace("~", "\\R\\").replace("&", "\\T\\")
            .replace("\r", "\\.br\\").replace("\n", "\\.br\\"))

def hl7_oru(screening, patient_ref, control_id=None, now=None):
    """HL7 v2 ORU^R01 screening-result message. PROFILE-UNVERIFIED:
    segment structure follows HL7 v2.5.1, but no receiving system has
    conformance-tested this profile. Screening flag only, no diagnosis."""
    if not isinstance(screening, dict):
        raise InteropError("screening must be a dict")
    for k in ("band", "recording_id"):
        if k not in screening:
            raise InteropError(f"screening missing {k}")
    if screening["band"] not in ("high", "borderline", "low", "unreadable"):
        raise InteropError(f"unknown band {screening['band']!r}")
    if now is not None and not isinstance(now, datetime):
        raise InteropError("now must be a datetime")
    if not isinstance(patient_ref, str) or not patient_ref.strip():
        raise InteropError("patient_ref must be a non-empty string")
    now = now or datetime.now(timezone.utc)
    ts = now.strftime("%Y%m%d%H%M%S")
    cid = control_id or uuid.uuid4().hex[:16]
    flag = {"high": "POS", "borderline": "IND", "low": "NEG",
            "unreadable": "UNR"}[screening["band"]]
    segs = [
        f"MSH|^~\\&|CARDIA|SCREENING|EHR|CLINIC|{ts}||ORU^R01|{_hl7_escape(cid)}|P|2.5.1",
        f"PID|1||{_hl7_escape(patient_ref)}^^^CARDIA^MR",
        f"OBR|1|{_hl7_escape(screening['recording_id'])}||CARDIA-AFIB-SCREEN^"
        "AFib screening (not diagnosis)^L",
        f"OBX|1|CE|AFIB-SCREEN-FLAG^AFib screening flag^L||{flag}||||||F",
    ]
    n = 2
    for code, label, key, unit in (
            ("AFIB-SCORE", "AFib screening score", "afib_score", ""),
            ("HR", "Heart rate", "heart_rate_bpm", "bpm"),
            ("QUALITY", "Signal quality score", "quality_score", "")):
        if screening.get(key) is not None:
            v = screening[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite(v):
                raise InteropError(f"{key} must be finite numeric")
            segs.append(f"OBX|{n}|NM|{code}^{label}^L||{v:.6g}|{unit}|||||F")
            n += 1
    segs.append("NTE|1||Screening result only - not a diagnosis. Clinician "
                "confirmation on the ECG trace required. HL7 profile unverified.")
    return "\r".join(segs) + "\r"

def parse_hl7_ack(text):
    """Parse an HL7 ACK: returns acknowledgement code/control id/text."""
    if not isinstance(text, str) or not text or "MSA|" not in text:
        raise InteropError("not an HL7 ACK: no MSA segment")
    for seg in re.split(r"[\r\n]+", text):
        if seg.startswith("MSA|"):
            f = seg.split("|")
            code = f[1] if len(f) > 1 else ""
            if code not in ("AA", "AE", "AR", "CA", "CE", "CR"):
                raise InteropError(f"unknown ACK code {code!r}")
            return {"ack_code": code,
                    "accepted": code in ("AA", "CA"),
                    "control_id": f[2] if len(f) > 2 else None,
                    "text": f[3] if len(f) > 3 else ""}
    raise InteropError("not an HL7 ACK: no MSA segment")

# ---------------------------------------------------------------- 35: FHIR
def _check_ref(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", ref):
        raise InteropError("patient_ref must be a simple identifier")
    return ref

def fhir_bundle(screening, patient_ref):
    """FHIR R4 Bundle: Observation (screening flag) + DiagnosticReport
    (preliminary). Deliberately NO Condition resource: a screening flag
    is not a diagnosis and must not be exported as one."""
    if not isinstance(screening, dict):
        raise InteropError("screening must be a dict")
    if screening.get("band") not in ("high", "borderline", "low", "unreadable"):
        raise InteropError("screening band required")
    if not patient_ref:
        raise InteropError("patient_ref required")
    _check_ref(patient_ref)
    flag_text = {"high": "Screening positive - clinician confirmation required",
                 "borderline": "Screening borderline - repeat/clinician review",
                 "low": "Screening negative - does not exclude paroxysmal AFib",
                 "unreadable": "Unreadable - re-record required"}[screening["band"]]
    components = []
    for code, key, unit in (("afib-score", "afib_score", "1"),
                            ("heart-rate", "heart_rate_bpm", "/min"),
                            ("signal-quality", "quality_score", "1")):
        if screening.get(key) is not None:
            v = screening[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite(v):
                raise InteropError(f"{key} must be finite numeric")
            components.append({
                "code": {"coding": [{"system": "urn:cardia:screening",
                                     "code": code}]},
                "valueQuantity": {"value": screening[key], "unit": unit}})
    obs = {
        "resourceType": "Observation", "id": "cardia-screening-obs",
        "meta": {"profile": ["https://fhir.dha.go.ke/StructureDefinition/observation"],
                 "tag": [{"system": "urn:cardia:conformance",
                          "code": "kenya-core-profile-unverified",
                          "display": "Kenya Core FHIR IG alignment pending conformance test"}]},
        "status": "preliminary",
        "code": {"coding": [{"system": "urn:cardia:screening",
                             "code": "afib-screening-flag",
                             "display": "AFib screening flag (not diagnosis)"}]},
        "subject": {"reference": f"Patient/{patient_ref}"},
        "valueCodeableConcept": {"text": flag_text},
        "component": components,
        "note": [{"text": "Screening only. No diagnosis is asserted; "
                          "clinician confirmation on the ECG trace required."}],
    }
    report = {
        "resourceType": "DiagnosticReport", "id": "cardia-screening-report",
        "status": "preliminary",
        "code": {"coding": [{"system": "urn:cardia:screening",
                             "code": "afib-screening-report"}]},
        "subject": {"reference": f"Patient/{patient_ref}"},
        "result": [{"reference": "Observation/cardia-screening-obs"}],
        "conclusion": flag_text,
    }
    return {"resourceType": "Bundle", "type": "collection",
            "entry": [{"resource": obs}, {"resource": report}]}

# ------------------------------------------------------- 37: BP cuff flag
def intake_bp_cuff(reading):
    """BP-cuff irregular-pulse flag intake. SUPPLEMENTARY ONLY: a cuff flag
    is a reason to record an ECG, never an AFib diagnosis, and a normal
    cuff reading never clears a patient."""
    if not isinstance(reading, dict):
        raise InteropError("cuff reading must be a dict")
    _extra = set(reading) - {"systolic", "diastolic", "pulse_bpm",
                             "irregular_pulse", "device"}
    if _extra:
        raise InteropError(f"cuff reading unknown fields: {sorted(_extra, key=str)}")
    for k in ("systolic", "diastolic", "pulse_bpm", "irregular_pulse"):
        if k not in reading:
            raise InteropError(f"cuff reading missing {k}")
    if not isinstance(reading["irregular_pulse"], bool):
        raise InteropError("irregular_pulse must be boolean")
    s, d, p = reading["systolic"], reading["diastolic"], reading["pulse_bpm"]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not _finite(v)
           for v in (s, d, p)):
        raise InteropError("cuff values must be finite numbers")
    _dev = reading.get("device", "unknown")
    if not isinstance(_dev, str) or len(_dev) > 128 or any(
            ord(ch) < 32 or ord(ch) == 127 for ch in _dev):
        raise InteropError("device must be clean text up to 128 chars")
    if not (60 <= s <= 260 and 30 <= d <= 160 and d < s and 25 <= p <= 220):
        raise InteropError("cuff values outside plausible range")
    irr = reading["irregular_pulse"]
    return {
        "supplementary_only": True, "is_diagnosis": False,
        "irregular_pulse": irr, "systolic": s, "diastolic": d, "pulse_bpm": p,
        "device": reading.get("device", "unknown"),
        "action": ("record single-lead ECG for clinician-confirmed screening"
                   if irr else "no cuff flag; does not exclude AFib - "
                   "screen per program schedule"),
        "priority_hint": "elevated" if irr else "routine",
    }

# ------------------------------------------- 39: WhatsApp/SMS templates
# Minimum disclosure: no diagnosis, no score, no condition name in message
# bodies. Patient is told to contact the clinic; detail stays in clinic.
_TEMPLATES = {
    "result_ready": "Hello. Your heart screening result is ready at the "
                    "clinic. Please visit or call {clinic} to discuss it. "
                    "Ref: {ref}",
    "rerecord_request": "Hello. We need one more heart recording to finish "
                        "your screening. Please visit {clinic}. Ref: {ref}",
    "appointment_reminder": "Hello. Reminder: your clinic appointment is "
                            "{when} at {clinic}.",
    "repeat_recording": "Hello. Your screening plan includes another heart "
                        "recording on {when}. Please visit {clinic}. Ref: {ref}",
}
_FORBIDDEN = ("afib", "atrial", "fibrillation", "diagnos", "stroke", "score")

def render_message(template_key, channel="sms", locale="en", **vars):
    if channel not in ("sms", "whatsapp"):
        raise InteropError(f"unsupported channel {channel!r}")
    if locale != "en":
        raise InteropError(f"locale {locale!r} not yet translated - do not "
                           "machine-translate clinical messages")
    if not isinstance(template_key, str) or template_key not in _TEMPLATES:
        raise InteropError(f"unknown template {template_key!r}")
    # Notify layer passes ref/clinic/when for every template; only
    # variables outside that known set are rejected.
    _extra = set(vars) - {"clinic", "ref", "when"}
    if _extra:
        raise InteropError(f"unknown template variables: {sorted(_extra)}")
    for _k, _v in vars.items():
        if not isinstance(_v, str) or len(_v) > 200 or any(
                ord(ch) < 32 or ord(ch) == 127 for ch in _v):
            raise InteropError(f"template variable {_k} must be clean text up to 200 chars")
    try:
        body = _TEMPLATES[template_key].format(**vars)
    except KeyError as e:
        raise InteropError(f"missing template variable {e}") from e
    low = body.lower()
    for w in _FORBIDDEN:
        if w in low:
            raise InteropError(f"minimum-disclosure violation: {w!r} in body")
    return {"channel": channel, "template": template_key, "locale": locale,
            "body": body, "segments": max(1, (len(body) + 159) // 160)}

class DeliveryTracker:
    """Delivery state machine: queued->sent->delivered->read; failed can
    retry to queued (max 3). Invalid transitions raise, never silently pass."""
    _NEXT = {"queued": {"sent", "failed"}, "sent": {"delivered", "failed"},
             "delivered": {"read"}, "read": set(),
             "failed": {"queued"}}
    def __init__(self, message_id):
        if not isinstance(message_id, str) or not message_id or len(message_id) > 128:
            raise InteropError("message_id must be non-empty text up to 128 chars")
        self.message_id = message_id
        self.state = "queued"; self.retries = 0; self.history = []
    def transition(self, to, at=None):
        if not isinstance(to, str) or to not in self._NEXT[self.state]:
            raise InteropError(f"invalid delivery transition {self.state}->{to}")
        if self.state == "failed" and to == "queued":
            self.retries += 1
            if self.retries > 3:
                raise InteropError("delivery retry limit (3) exceeded")
        self.history.append({"from": self.state, "to": to,
                             "at": at or datetime.now(timezone.utc).isoformat()})
        self.state = to
        return self.state

# ------------------------------------------------------ 40: voice / IVR
# Localisation-ready: all strings keyed by locale; only 'en' is translated.
# Untranslated locales raise rather than fall back silently, so no patient
# hears a language nobody reviewed. Identity check precedes any content;
# no diagnosis/score is ever spoken.
_IVR_STRINGS = {
    "en": {
        "greeting": "Hello, this is the clinic screening service.",
        "identity": "Please enter the 4-digit code from your clinic card.",
        "result_ready": "Your screening result is ready. Please visit the "
                        "clinic to discuss it with the clinician.",
        "rerecord": "We need one more heart recording. Please visit the clinic.",
        "appointment": "You have a clinic appointment. Please attend on time.",
        "human": "Press 0 to speak to clinic staff.",
        "goodbye": "Thank you. Goodbye.",
        "invalid": "That code was not recognised. Please visit the clinic.",
    },
}
_IVR_FLOWS = {
    "result_ready": ["greeting", "identity", "result_ready", "human", "goodbye"],
    "rerecord": ["greeting", "identity", "rerecord", "human", "goodbye"],
    "appointment": ["greeting", "identity", "appointment", "human", "goodbye"],
}

def ivr_script(flow, locale="en"):
    """Structured IVR script: ordered prompt nodes with DTMF options.
    Architecture only - no telephony provider is integrated."""
    if not isinstance(flow, str) or flow not in _IVR_FLOWS:
        raise InteropError(f"unknown IVR flow {flow!r}")
    if not isinstance(locale, str) or locale not in _IVR_STRINGS:
        raise InteropError(f"locale {locale!r} not translated/reviewed yet")
    strings = _IVR_STRINGS[locale]
    nodes = []
    for i, key in enumerate(_IVR_FLOWS[flow]):
        node = {"node": i, "key": key, "prompt": strings[key],
                "locale": locale}
        if key == "identity":
            node["dtmf"] = {"digits": 4, "on_invalid": strings["invalid"],
                            "max_attempts": 2}
        if key == "human":
            node["dtmf"] = {"0": "transfer_to_clinic_staff"}
        nodes.append(node)
    body = " ".join(n["prompt"] for n in nodes).lower()
    for w in _FORBIDDEN:
        assert w not in body, f"IVR disclosure violation: {w}"
    return {"flow": flow, "locale": locale, "nodes": nodes,
            "available_locales": sorted(_IVR_STRINGS),
            "telephony_integrated": False}
