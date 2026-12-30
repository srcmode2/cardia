# Architecture & agent permissions
Autonomy in operations; humans own diagnosis/treatment.
| Agent | May | Must not |
|---|---|---|
| Intake/quality | validate, abstain, re-record | score unreadable as normal |
| Inference | run hash-verified ONNX, persist provenance | diagnose, change thresholds |
| Queue orchestrator | rank, remind, escalate | suppress urgent, auto-close unresolved |
| Referral/follow-up | draft, track, escalate | claim sent/attended without evidence |
| Reasoning | descriptive differential, provisional CHA2DS2-VA | treatment recommendation |
| Evaluators | attack, report | approve own findings |
LLM policy: deterministic code for safety/access/state; no PHI to external
models without approved processor; prompt injection treated as untrusted input.
