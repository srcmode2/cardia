"""Shared guardrail layer (closes agentic gap 2).

One module, called by the API middleware for every request, so no route
can skip a check by omission.

Input guardrails (enforced): writes must be JSON, so form or multipart
bodies never reach the parsers.

Output guardrails (enforced, fail closed): a response is withheld (500,
no content) if it asserts an automated diagnosis or treatment, or if a
reasoning block says a clinician decision is NOT required. These are the
rules the product already promises; the guardrail makes them a check on
the wire rather than a convention in each function. It never edits a
response: it either passes the response unchanged or withholds it.
Each violation is written to the audit trail under the request's trace ID.
"""
import json

FORBIDDEN_TRUE_KEYS = ("diagnosis_made", "treatment_ordered")
MAX_INSPECT_BYTES = 8 * 1024 * 1024


def check_request(method, content_type, content_length):
    """Return None if allowed, or a (status, detail) refusal."""
    if method not in ("POST", "PUT", "PATCH"):
        return None
    try:
        has_body = int(content_length or 0) > 0
    except (TypeError, ValueError):
        has_body = True
    if not has_body:
        return None
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct != "application/json":
        return (415, "request body must be application/json")
    return None


def check_output(obj):
    """Return a list of violation labels found in a decoded JSON response."""
    found = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k in FORBIDDEN_TRUE_KEYS:
                if cur.get(k) is True:
                    found.append(f"{k}=true")
            if "clinician_decision_required" in cur and \
                    cur["clinician_decision_required"] is False:
                found.append("clinician_decision_required=false")
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return sorted(set(found))


def inspect_body(content_type, body):
    """Parse a JSON response body for checking. Returns (obj, reason).
    reason is set when the body cannot be inspected; the caller then
    withholds it, because an uninspected clinical response is not passed."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct != "application/json":
        return None, None  # non-JSON responses carry no clinical fields
    if len(body) > MAX_INSPECT_BYTES:
        return None, "response too large to inspect"
    try:
        return json.loads(body or b"null"), None
    except ValueError:
        return None, "response is not valid JSON"
