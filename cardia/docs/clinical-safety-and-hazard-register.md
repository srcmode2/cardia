# Hazard register (ISO 14971 style, living)
| Hazard | Control | Evidence |
|---|---|---|
| Wrong patient/ECG | tenant+patient check, scoped idempotency | test_clinical cross-tenant |
| Unreadable as normal | hard quality gate, no score | test_agent noisy |
| Urgent symptoms suppressed | independent symptom escalation | test_urgent_symptom_not_suppressed_by_low_score |
| Delayed review | danger queue, sweep breach tiers | test_agent sweep |
| Referral marked complete unverified | separate task states | pathway tests |
| Cross-clinic disclosure | tenant_id + checks | test_clinical |
| Model substitution | ONNX SHA-256 verified startup | core.py |
| Low-band dangerous trace | safety gate HR/QRS/fs | test_low_band_safety_gate |
Residual: prospective field validation, clinical owner sign-off, PPB/DHA pathway.
