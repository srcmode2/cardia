"""Trace IDs across requests, jobs and audit rows (closes agentic gap 1).

One trace ID follows a piece of work end to end: the HTTP request that
accepted it, the background job it became, and every audit row written
while it ran. A clinician or auditor can then reconstruct one recording's
path from upload to human decision.

Rules:
- A caller may supply X-Request-ID; it is used only if it matches
  [A-Za-z0-9-]{1,64}. Anything else gets a fresh server-generated ID, so
  a caller cannot inject text into the audit trail.
- The ID is stored in the audit row's own `trace` column and is covered by
  the tamper-evident hash chain (core.audit_entry_hash). Altering it breaks
  the chain. It is never written into `detail`, which core reads structurally.
- Work with no request (scheduler, worker) gets a new ID per run.
"""
import re, uuid
from contextvars import ContextVar

_TRACE = ContextVar("cardia_trace", default=None)
_VALID = re.compile(r"[A-Za-z0-9-]{1,64}")


def new_trace_id():
    return uuid.uuid4().hex[:16]


def accept(candidate):
    """Return a safe trace ID: the caller's if valid, otherwise a new one."""
    if isinstance(candidate, str) and _VALID.fullmatch(candidate):
        return candidate
    return new_trace_id()


def set_trace(trace_id):
    _TRACE.set(accept(trace_id))
    return _TRACE.get()


def current():
    return _TRACE.get()

