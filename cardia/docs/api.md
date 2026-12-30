# Cardia API (v2.2.0) — from actual routes in `agent/api.py`

Base: `uvicorn agent.api:app --port 8790`. Screening only; clinician confirms.

## Auth
Header `X-API-Key`. Keys configured as `CARDIA_API_KEYS="key:role:actor,..."`;
roles: `ingest`, `clinician`, `readonly`, `admin`. Legacy `CARDIA_API_KEY`
maps to admin. Production (`CARDIA_ENV=production`) fails closed without keys,
and each production key must be at least 32 characters (long random secret).
Rate limit 240 req/min/key (429); failed-auth throttle 30/min/source address
(429 + `Retry-After`, valid key included past the limit until the window
slides — behind a shared proxy/NAT, key this per client at the edge);
body cap 20 MB (413).
Errors: 401 bad/missing key, 403 role, 404 unknown id, 422 invalid input.

## Routes
| Method | Path | Roles | Body / params | Returns |
|---|---|---|---|---|
| GET | `/health` | open | — | `{status, version, model_version, model_cv{quality_auc_cv, afib_auc_cv}}` |
| POST | `/patients` | ingest, admin | `{name(1-200), age?, sex?, phone?, risk?{hypertension,diabetes,prior_stroke,heart_failure,vascular: bool}}` | 201 `{patient_id}`; 422 bad risk |
| POST | `/recordings` | ingest, admin | `{patient_id, samples[float], fs=300, source="upload", idempotency_key?<=64}` | 201 ingest result: band (`low/borderline/high/unreadable`), afib_score (null if unreadable), quality_score, heart_rate_bpm, safety_flags, reasoning, state, recording_id; 422 invalid/unknown patient/key-reuse-with-different-payload |
| GET | `/recordings/{rid}/waveform` | clinician, admin | — | `{recording_id, fs, sha256, samples[]}` for visual confirmation; 404 |
| GET | `/queue?limit=100&offset=0` | clinician, readonly, admin | limit capped 500 | `{queue:[tasks danger-ordered]}` |
| POST | `/recordings/{rid}/decision` | clinician, admin | `{label: afib_confirmed\|not_afib\|inconclusive, note?}` | decision + next_task; actor taken from API key; 422 bad label/state, 404 |
| POST | `/tasks/{tid}/complete` | clinician, admin | — | `{task_id, state:done}` (idempotent replay flagged); 404 |
| POST | `/sweep` | admin | — | `{escalated:[{task_id,kind,overdue_days,tier}]}` original due preserved |
| GET | `/stats` | clinician, readonly, admin | — | recordings, by_band, by_state, outcomes_by_band with Wilson 95% CI, open_tasks, model_cv |

## Notes
- Idempotency scoped per patient + payload hash; same key + different payload = 422.
- Low band never auto-closes when safety flags fire (HR outside 50–110,
  wide QRS, fs outside validated 200–500 Hz) — clinician task created.
- Waveform stored compressed + SHA-256; model ONNX hash-verified at startup,
  `model_version` stamped per recording.
- PHI name/phone Fernet-encrypted at rest when `CARDIA_PHI_KEY` set.

## Integrity fields (2026-12-31)
- `POST /recordings` accepts `environment`: clinical|research|development.
  Research/development recordings create no clinical tasks and are
  excluded from queue/stats.
- Every recording response stamps `model_version`, `protocol_version`,
  `preprocessing_version`, `thresholds_locked`, `environment`,
  `validation_report`.

## Continuation additions 2026-12-31
- `GET /programme/integrity` (clinician/readonly/admin, tenant-scoped):
  read-only integrity verifier verdict + issues, never repairs silently.
- Input bounds: unknown fields rejected (422) on all write models;
  samples capped 300,000; fs 1-10000; due_days 1-90; note/reason capped.
- `X-Request-ID` echoed/generated on every response for traceability.
- `POST /tasks/{tid}/acknowledge` (clinician/admin, tenant-scoped):
  acknowledgement recorded in audit; notification alone never handles
  urgent work. 404 cross-tenant/unknown.
- `POST /referrals/{id}/transition` (clinician/admin): guarded referral
  lifecycle (pending->sent->acknowledged->appointment_booked->attended/
  missed; failed/cancelled branches); illegal transition 422.
- `GET /programme/audit-export?limit<=5000` (admin only, tenant-scoped):
  export itself audited.
- `GET /programme/referrals-overdue`, `/programme/duplicates`,
  `/programme/sync-status` (clinician/readonly/admin, tenant-scoped).
- `POST /programme/notifications/dispatch` (admin): sends only through
  a registered real provider; honest no-provider result otherwise,
  nothing fake-sent.
