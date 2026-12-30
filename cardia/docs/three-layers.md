# Cardia three layers
## Layer 1 Intelligence
engine2.py (signal/quality/rhythm features), core.analyze (ONNX quality+AFib),
protocol.rhythm_flags (descriptive), uncertainty = band + quality + missing inputs.
No clinical decisions here.
## Layer 2 Clinical governance
protocol.py (versioned, draft until clinical owner), clinical.py (eligibility,
consent, symptoms, episode states, timeline, disagreement), reasoning.py
(differential, CHA2DS2-VA incomplete-aware), clinician_decision append-only.
Agent cannot bypass: referral gated on clinician-confirmed, urgent override,
low-band safety gate.
## Layer 3 Autonomous coordination
core tasks/queue/sweep, jobs.py (durable, dead-letter), interop.py (WFDB/HL7/FHIR),
notification outbox (minimum disclosure), facility metrics, audit export.
Interfaces versioned: API v2.2.0, protocol v0.1-draft, model cardia-v2-onnx-3583d4962b34.
