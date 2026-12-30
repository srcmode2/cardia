# Intended use, reference standard, analysis units (locked definitions)

## Intended use
Clinician-supervised targeted AF case-finding in adults ≥65 at healthcare
contact, or ≥65 with CHA₂DS₂-VA risk factors / ≥75 for prolonged/repeat
screening (ESC 2024-aligned, protocol v0.1-draft pending clinical owner).
Single-lead ECG ≥30s preferred, 200–500Hz validated envelope. Output is a
screening band (low/borderline/high/unreadable) + descriptive rhythm flags.
NOT diagnosis, NOT treatment/anticoagulation decision, NOT mass screening,
NOT consumer self-diagnosis. Physician ECG review establishes diagnosis.

## Reference standard
Retrospective: CinC2017 expert labels (record-level; patient identity
unpublished — never claim patient-level there). External: AFDB rhythm
annotations, patient-rhythm units, zero training overlap.
Prospective (required): independent clinician interpretation of ECG
(≥30s single/multi/12-lead), blinded to Cardia output in silent mode.

## Analysis units — never mixed
- Recording: one uploaded trace. Coverage/rejection denominator.
- Patient-rhythm unit: AFDB record×rhythm, median window score.
- Episode: one screening pathway instance (consent→closure).
- Patient: longitudinal timeline; AI entries ≠ clinician decisions.
Intention-to-diagnose denominators include unreadable/inconclusive;
per-protocol (readable-only) metrics always labelled as such.

## Locked thresholds
Quality 0.05, borderline 0.05, high 0.15. Changes require separate
experimental version + validation + clinical approval.
