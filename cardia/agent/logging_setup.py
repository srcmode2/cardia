"""Structured JSON logging with PHI/secret redaction + correlation IDs.

Usage (patch notes in reports/platform-resona-lane.md; api.py not edited here):
    from .logging_setup import configure_logging, correlation_middleware, get_logger
    configure_logging()
    app.middleware("http")(correlation_middleware)
    log = get_logger(__name__); log.info("ingest", extra={"recording_id": rid})

Redaction is defence-in-depth: keys matching name/phone/email/api_key/token/
password/secret/phi are masked, as are email/phone-shaped values and long
digit runs in free text. Never log waveform samples or patient names.
"""
import json, logging, re, sys, uuid
from contextvars import ContextVar

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="-")
_SENSITIVE_KEY = re.compile(r"(name|phone|email|api[_-]?key|token|password|secret|phi|authorization)", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+?\d[\d\s-]{7,}\d")
_LONG_DIGITS = re.compile(r"\b\d{9,}\b")

def redact(value, key=""):
    if key and _SENSITIVE_KEY.search(str(key)):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, (bytes, bytearray)):
        return "[REDACTED-BYTES]"  # never log raw payloads/waveforms
    if isinstance(value, str):
        # key=value, key: value, "key": "value", Authorization: Bearer x
        value = re.sub(r"(?i)\b(bearer)\s+\S+", r"\1 [REDACTED]", value)
        value = re.sub(
            r"(?i)\b(api[_-]?key|x-api-key|key|token|password|secret|"
            r"authorization|patient[_ ]?name|phone|email)"
            r"(\s*[\"']?\s*[:=]\s*[\"']?)\S+",
            r"\1\2[REDACTED]", value)
        value = _EMAIL.sub("[REDACTED-EMAIL]", value)
        value = _PHONE.sub("[REDACTED-PHONE]", value)
        value = _LONG_DIGITS.sub("[REDACTED-ID]", value)
        return value
    return value

class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
            "correlation_id": correlation_id.get(),
        }
        for k, v in getattr(record, "extra_fields", {}).items():
            if k in payload or k == "exc":
                continue  # extra fields must not spoof level/msg/correlation
            payload[k] = redact(v, k)
        if record.exc_info:
            payload["exc"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)

def configure_logging(level="INFO"):
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    return root

def get_logger(name):
    return logging.getLogger(name)

async def correlation_middleware(request, call_next):
    """FastAPI/Starlette middleware: honour inbound X-Correlation-ID or mint one."""
    cid = request.headers.get("x-correlation-id") or ""
    if not re.fullmatch(r"[A-Za-z0-9-]{1,64}", cid):
        cid = uuid.uuid4().hex[:16]  # never echo unsanitised header (CRLF)
    token = correlation_id.set(cid)
    try:
        response = await call_next(request)
    finally:
        correlation_id.reset(token)
    response.headers["X-Correlation-ID"] = cid
    return response

if __name__ == "__main__":  # smoke test: python -m agent.logging_setup
    configure_logging()
    correlation_id.set("smoke-123")
    get_logger("cardia.smoke").info(
        "patient Jane Doe phone +254700000000 key=abc",
        extra={"extra_fields": {"patient_name": "Jane Doe", "band": "high",
                                "api_key": "should-not-appear"}})
