"""Pilot entry-control release gate — fail closed, NO-GO by default.

Pilot/clinical activation requires signed evidence for ALL seven
readiness areas. Each area record carries: named approver +
qualification, evidence reference + SHA-256, approval date,
software + model + protocol version, expiry/review date, and
outstanding conditions (must be empty for GO).

Integrity model:
- Each record is Ed25519-signed by its approver over the canonical
  record (all fields above + prev_hash).
- Records are hash-chained in fixed area order; editing, deleting,
  reordering, backdating or re-dating any record breaks the chain
  and/or the signature -> NO-GO.
- Signatures verify only against approver public keys PINNED in a
  separate trust file (deployed out-of-band). A gate file that
  carries its own keys, or is signed by an unpinned key, is NO-GO:
  an agent/administrator cannot self-approve by generating a keypair.
- No environment variable grants GO. CARDIA_PILOT_GO / _BYPASS /
  _FORCE / _OVERRIDE (or any config flag) are never read here.
  Env vars only LOCATE the gate/trust files and REQUEST pilot mode;
  the signed evidence alone decides.
- Expired, future-dated, version-mismatched (software/model/
  protocol), incomplete, unsigned or conditions-open -> NO-GO.

Honest limits: whoever controls deployment can replace the trust
file or the code itself — that is a deployment-governance control
(signed releases, pinned trust anchor in the release artefact),
not something in-process code can prove. A genuine approver who
signs a false statement is an accountability problem the signature
makes attributable, not impossible. Current real state: no gate
file, no trust file, clinical owner unnamed -> NO-GO.
"""
import base64, datetime, hashlib, json, os

SOFTWARE_VERSION = "2.2.0"  # must match agent.api app version (tested)

AREAS = (
    "reproducible_model_evaluation",
    "database_tenant_isolation",
    "durable_ingestion_recovery",
    "clinician_reviewed_workflow",
    "regulatory_privacy_readiness",
    "incident_escalation_procedures",
    "high_priority_human_response",
)

_RECORD_FIELDS = {
    "area", "approver_name", "approver_qualification", "evidence_ref",
    "evidence_sha256", "approval_date", "software_version",
    "model_version", "protocol_version", "expiry_date",
    "outstanding_conditions", "prev_hash", "record_hash", "signature_b64",
}
# Names that are not a named accountable human approver.
_NON_APPROVERS = {
    "", "admin", "administrator", "agent", "ai", "anonymous", "everest",
    "muse", "none", "null", "root", "system", "tbd", "unknown",
}
_GENESIS = "0" * 64
_BASE = os.path.join(os.path.dirname(__file__), "..")


class PilotGateError(RuntimeError):
    """Pilot activation refused: gate is NO-GO. Message lists reasons."""


def pilot_requested(env=None):
    """Pilot/clinical activation requested? Requesting is not granting:
    the signed gate alone decides GO. Production clinical serving is
    pilot activation; development/research/silent-mode is not."""
    env = os.environ if env is None else env
    mode = (env.get("CARDIA_PILOT_MODE") or "").strip().lower()
    if mode and mode not in ("0", "false", "no", "off"):
        return True
    return (env.get("CARDIA_ENV") or "").strip().lower() in (
        "pilot", "production", "prod")


def _gate_path(env):
    return env.get("CARDIA_PILOT_GATE_FILE") or os.path.join(
        _BASE, "pilot-gate.json")


def _trust_path(env):
    return env.get("CARDIA_PILOT_GATE_TRUST_FILE") or os.path.join(
        _BASE, "pilot-gate-trust.json")


def _canonical(record):
    body = {k: record[k] for k in sorted(record)
            if k not in ("record_hash", "signature_b64")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def _record_hash(record):
    return hashlib.sha256(
        _canonical(record) + b"|" +
        str(record.get("signature_b64", "")).encode()).hexdigest()


def sign_record(record, private_key):
    """Approver-side helper: sign + hash one record. Used by the
    (future) signing ceremony and by clearly-labelled test fixtures;
    the running service never holds approver private keys."""
    record = dict(record)
    record.pop("record_hash", None)
    record.pop("signature_b64", None)
    record["signature_b64"] = base64.b64encode(
        private_key.sign(_canonical(record))).decode()
    record["record_hash"] = _record_hash(record)
    return record


def _load_json(path, label, reasons):
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        reasons.append(f"{label} file missing: {path}")
        return None
    if len(raw) > 1_000_000:
        reasons.append(f"{label} file oversized")
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        reasons.append(f"{label} file is not valid JSON")
        return None
    if not isinstance(data, dict):
        reasons.append(f"{label} file must be a JSON object")
        return None
    return data


def _parse_date(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def evaluate(model_version, protocol_version, env=None, today=None):
    """Return {verdict: GO|NO-GO, reasons: [...], areas: {...}}.
    Never raises on bad gate content — bad content is NO-GO."""
    env = os.environ if env is None else env
    today = today or datetime.date.today()
    reasons, areas = [], {}

    gate = _load_json(_gate_path(env), "pilot gate", reasons)
    trust = _load_json(_trust_path(env), "pilot gate trust", reasons)
    pinned = {}
    if trust is not None:
        approvers = trust.get("approvers")
        if not isinstance(approvers, dict) or not approvers:
            reasons.append("trust file pins no approvers")
        else:
            pinned = approvers
    if gate is None:
        return {"verdict": "NO-GO", "reasons": reasons, "areas": areas,
                "software_version": SOFTWARE_VERSION,
                "model_version": model_version,
                "protocol_version": protocol_version}

    records = gate.get("records")
    if not isinstance(records, list):
        reasons.append("gate file has no records list")
        records = []
    seen = [r.get("area") if isinstance(r, dict) else None for r in records]
    if seen != list(AREAS):
        reasons.append(
            f"gate must contain exactly the 7 readiness areas in order; "
            f"got {seen!r}")

    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PublicKey)
    from cryptography.exceptions import InvalidSignature

    prev = _GENESIS
    for i, area in enumerate(AREAS):
        rec = records[i] if i < len(records) else None
        if not isinstance(rec, dict):
            reasons.append(f"{area}: record missing")
            continue
        areas[area] = {k: rec.get(k) for k in
                       ("approver_name", "approval_date", "expiry_date")}
        def bad(msg):
            reasons.append(f"{area}: {msg}")
        if set(rec) != _RECORD_FIELDS:
            bad(f"fields must be exactly {sorted(_RECORD_FIELDS)}; "
                f"got {sorted(rec)}")
            continue
        if rec["area"] != area:
            bad(f"area mismatch {rec['area']!r}")
        name = rec["approver_name"]
        if (not isinstance(name, str)
                or name.strip().lower() in _NON_APPROVERS
                or len(name.strip()) < 3):
            bad("approver is not a named accountable human")
            name = None
        qual = rec["approver_qualification"]
        if not isinstance(qual, str) or len(qual.strip()) < 3:
            bad("approver qualification missing")
        if not isinstance(rec["evidence_ref"], str) \
                or not rec["evidence_ref"].strip():
            bad("evidence reference missing")
        sha = rec["evidence_sha256"]
        if not (isinstance(sha, str) and len(sha) == 64
                and all(c in "0123456789abcdef" for c in sha)):
            bad("evidence_sha256 missing/not a SHA-256 hex digest")
        approved, expiry = _parse_date(rec["approval_date"]), \
            _parse_date(rec["expiry_date"])
        if approved is None:
            bad("approval_date missing/invalid")
        elif approved > today:
            bad(f"approval_date {approved} is in the future")
        if expiry is None:
            bad("expiry/review date missing/invalid")
        elif expiry < today:
            bad(f"approval expired {expiry} (today {today})")
        if approved and expiry and expiry <= approved:
            bad("expiry must be after approval_date")
        if approved and expiry and (expiry - approved).days > 366:
            # Chained attack (round 2): a genuine signature with a
            # decades-long expiry would keep pilot mode GO long
            # after evidence, model and workflow have moved on.
            # Approvals are reviewable evidence, capped at ~1 year.
            bad("approval validity exceeds 366 days; re-review "
                "and re-sign instead of a long-lived GO")
        if rec["software_version"] != SOFTWARE_VERSION:
            bad(f"software_version {rec['software_version']!r} != "
                f"running {SOFTWARE_VERSION!r}")
        if rec["model_version"] != model_version:
            bad(f"model_version {rec['model_version']!r} != "
                f"running {model_version!r}")
        if rec["protocol_version"] != protocol_version:
            bad(f"protocol_version {rec['protocol_version']!r} != "
                f"running {protocol_version!r}")
        cond = rec["outstanding_conditions"]
        if not isinstance(cond, list) \
                or not all(isinstance(c, str) and c.strip() for c in cond):
            bad("outstanding_conditions must be a list of strings")
        elif cond:
            bad(f"outstanding conditions open: {cond!r}")
        if rec["prev_hash"] != prev:
            bad("hash chain broken (prev_hash mismatch: record "
                "deleted/reordered/edited)")
        if rec["record_hash"] != _record_hash(rec):
            bad("record_hash mismatch (record edited after signing)")
        prev = rec["record_hash"] if isinstance(
            rec["record_hash"], str) else _GENESIS
        # Signature against the PINNED key for this exact approver.
        pin = pinned.get(name) if name else None
        if pin is None:
            bad("approver not pinned in trust file (self-signed/"
                "unpinned approval is not evidence)")
            continue
        if not isinstance(pin, dict) \
                or pin.get("qualification") != qual:
            bad("qualification does not match pinned approver record")
            continue
        try:
            pub = Ed25519PublicKey.from_public_bytes(
                base64.b64decode(pin["public_key_b64"], validate=True))
            pub.verify(base64.b64decode(rec["signature_b64"],
                                         validate=True),
                       _canonical(rec))
        except (InvalidSignature, Exception):
            bad("signature invalid (forged/edited/backdated record)")

    # Separation of duties: one pinned approver signing all seven
    # areas is a single point of compromise/coercion, however valid
    # each signature is. GO requires at least three distinct named
    # approvers across the seven readiness areas.
    distinct = {r["approver_name"].strip().casefold() for r in records
                if isinstance(r, dict)
                and isinstance(r.get("approver_name"), str)
                and r["approver_name"].strip()}
    if records and len(distinct) < 3:
        reasons.append(
            f"only {len(distinct)} distinct approver(s) across the "
            "7 readiness areas; at least 3 required (separation "
            "of duties)")
    # Round-4 chained probe: distinct NAMES alone are aliasable --
    # one private key pinned under seven alias names signed all
    # seven areas and evaluated GO. Separation of duties requires
    # at least three distinct pinned KEYS actually used, so a
    # single compromised/coerced key cannot approve every area
    # however many names the trust file gives it.
    distinct_keys = {
        pinned[r["approver_name"]].get("public_key_b64")
        for r in records if isinstance(r, dict)
        and isinstance(r.get("approver_name"), str)
        and isinstance(pinned.get(r["approver_name"]), dict)}
    distinct_keys.discard(None)
    if records and len(distinct_keys) < 3:
        reasons.append(
            f"only {len(distinct_keys)} distinct approver key(s) "
            "across the 7 readiness areas; at least 3 required "
            "(one key under alias names is one approver)")
    return {"verdict": "GO" if not reasons else "NO-GO",
            "reasons": reasons, "areas": areas,
            "software_version": SOFTWARE_VERSION,
            "model_version": model_version,
            "protocol_version": protocol_version}


def require_go(model_version, protocol_version, env=None, today=None):
    """Raise PilotGateError unless the gate is GO. Call at startup
    and on every pilot/clinical ingest (expiry can pass mid-run)."""
    result = evaluate(model_version, protocol_version, env=env, today=today)
    if result["verdict"] != "GO":
        raise PilotGateError(
            "pilot entry gate NO-GO: " + "; ".join(result["reasons"]))
    return result
