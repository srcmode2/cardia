# Cardia consistency audit — 2026-12-31

Scope: every number/threshold/protocol statement in agent code, docs,
standalone + clinician UI, referral templates, tests. Real data only.
Locked thresholds unchanged (quality 0.05 / borderline 0.05 / high 0.15).

## Contradictions found and fixed
1. **CHA naming + incomplete handling (high).** Referral letter said
   "CHA2DS2-VASc: None" for incomplete assessments. Now CHA2DS2-VA
   (ESC 2024), INCOMPLETE + partial score, "do not treat as zero risk".
   Unknown sex no longer makes VA incomplete (sex is not a VA component).
   Function renamed `cha2ds2_va` (legacy alias kept).
2. **Repeat schedule (high).** Standalone UI said borderline "repeat
   within 7 days"; protocol/backend are day +2/+4. UI fixed. All
   hardcoded `(2,4)` repeats now read `DEFAULT_PROTOCOL`.
3. **AFDB metrics disagreement (high).** README/ARCHITECTURE quoted an
   older 864-window run (AFIB 90.0% high, Normal 6.6% high); lane report
   + model card quote 1,861 windows (89.9% / 8.1%, n=889/972). README
   and ARCHITECTURE updated to lane numbers with denominators; model
   card "gated" label corrected (% of all windows incl. unreadable).
4. **Other-rhythm denominator.** "~12%" vs "14.9%" both appeared
   unlabelled. CORRECTION (report audit): 14.9% is of rhythm-present
   Other incl. gate-rejected (338/2,272), NOT gate-passed. Gate-passed+
   rhythm-present rate is 14.0% (300/2,145); 12.2% of all Other.
5. **Single-source protocol.** HR urgent 40–130, low-band safety gate
   50–110 (distinct, narrower — now named in protocol), wide QRS 0.12s,
   fs envelope 200–500, SLAs 24/72/4h, referral 7d, treatment check 30d,
   inconclusive re-record 3d, repeated-unreadable ≥2, low-band audit
   1-in-20 due 14d, min age 18, locked thresholds — all in
   `agent/protocol.py`, consumed by core/clinical/reasoning. No stale
   HR>150 anywhere (test-enforced).
6. **Stale ARCHITECTURE.md.** 5s–60min → 5s–10min cap; optional API key
   → RBAC fail-closed; pickle → ONNX hash-verified; 15 tests → suite;
   CI 0.958–0.970 → 0.9576–0.9702; roadmap items already implemented
   removed from "remaining".

## Verified consistent (no change)
- Locked bands 0.05/0.15 in meta JSON, protocol, provenance, docs, tests.
- Standalone v1 (0.20/0.50, AUC 0.968/0.935) vs backend v2 (0.964/0.954)
  labelled active vs historical on page and model card.
- Borderline clinician SLA 72h = 3d task due; high 24h; urgent 4h.
- Referral 7d + treatment check 30d in code, ARCHITECTURE, README.
- Quality gate: unreadable = no AFib score, everywhere.

## Remaining honest gaps
- Protocol v0.1-draft: HR thresholds, SLAs, schedules are candidate
  values awaiting named clinical owner approval — consistent, not approved.
- fs outside validated 200–500 Hz is now unreadable/unscored (closed
  after this audit); duration envelope remains clinical-owner decision.
- REPORT-2026-12-30.md is a dated historical report (v1-era numbers,
  t=0.5 analyses); left as-is, must not be quoted as current metrics.
- Parallel lanes share one test DB; full-suite runs during concurrent
  edits showed race failures that pass in isolation.

## Tests
`agent/test_consistency.py` (7 tests) scans all surfaces for stale HR
thresholds, hardcoded repeats, CHA2DS2-VASc naming, metric mixing,
AFDB denominator drift. Suite result in commit message / handover.

## Verdict
Consistent now, traceable to one protocol source, with denominators
stated. Consistency is not clinical approval: protocol remains draft,
no prospective validation, clinician-supervised only.
