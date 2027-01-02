# Open decisions and limits: where the system is weak, and who must act

Status date: 2027-01-02. This register answers an external review. For each
weakness it says what the code now does, what the repo's own measurements show,
and what can only be closed by a person or a study. Nothing here is a clinical
validation or market-readiness claim.

"Code fixed" means the code now makes the gap visible or safe. It does not
mean the clinical question is answered.

## Summary

| # | Weakness | Fixable in code? | Status | Who must act |
|---|---|---|---|---|
| 1 | Screening prototype, not a shippable product | No | Open | Regulatory and clinical lead |
| 2 | No prospective validation | No | Open | Ethics, clinical sites |
| 3 | No own-device or handheld data | No | Open | Data-sharing agreement, device partner |
| 4 | No named clinical owner | No | Open | Owner (governance) |
| 5 | Protocol still draft (`0.1-draft`, no approver) | No | Open | Named clinician to approve |
| 6 | Quality gate makes many recordings unreadable | Partly | Code fixed: gap now visible; threshold change needs clinical approval | Clinician |
| 7 | Flutter and other rhythms drive false alarms | No (without approval) | Open; candidate not promoted | Clinician, with a new pre-registered study |
| 8 | Alert rule: sensitivity versus false highs | No | Decision needed | Clinician |
| 9 | Resona is a weak, pilot-stage signal | No | Stated as pilot-stage; no detection claim | Owner; more data |
| 10 | Harness pooled mode broken against current core | Yes | Code fixed and verified on real records | None |

## 1–5: Clinical and governance blockers

These cannot be closed in code. The repo already has the gates that stop the
product from being used before they are closed:

- `agent/pilot_gate.py` requires the seven readiness areas, each with a named
  approver, and at least three distinct approvers.
  The system refuses to start in production without a signed GO. It was not
  bypassed for any test in this repo.
- `docs/prospective-pilot-protocol.md` and `docs/silent-mode-study-design.md`
  describe the prospective work. Neither has been run.
- `agent/protocol.py` marks the protocol `0.1-draft` with `approved_by: None`
  (verified in source).
  The agent applies protocol rules but does not invent them.

Required before any pilot: a named clinical lead, an approved protocol, ethics
approval, and a data-sharing route for own-device recordings. Until then the
system stays in silent-mode or development.

## 6. Quality gate: unreadable is not a screening

Measured on real data:
- Mass run on all 8,528 CinC 2017 recordings: 1,310 unreadable (15.4%, from
  `reports/programme-coverage.json`). These are 1,310 patients with no
  successful AF decision on record. See `reports/programme-coverage.{json,md}`.
- `reports/external-data-test-2026-12-31.md` records a 15.7% rejection rate
  on CinC and 4.0% unreadable on its external set. It says the gate was tuned
  on CinC noise, so it transfers poorly.

Code fixed in this pass:
- `agent/coverage.py` and `GET /programme/coverage` (clinician, admin). They
  report the readable share, the patients who were never successfully
  screened, and the open re-record tasks, per tenant. Governance holds are
  excluded from the readable share.
- A real-data test, `test_coverage_counts_unreadable_as_not_screened_on_real_records`,
  checks this on a real AF recording and a real rejected CinC recording.

Not fixed, and not to be fixed without a clinician: the thresholds (quality
0.05, borderline 0.05, high 0.15 in `data/model_v2_meta.json`). Lowering the
rejection rate means changing what gets scored, and that is a clinical
decision with its own study.

The share of CPSC 2021 AF windows that were rejected, quoted in the external
review as 32%, was not found in the repo, so it is not relied on here.

## 7. Flutter and other rhythms

Measured in the repo:
- `reports/audit-2027-02-real-data.md`: on MIT-BIH AFDB via the Hugging Face
  mirror, the locked model flags 30.4% of flutter windows as high, and the
  candidate flags 78.8%, while other false alarms go from 6.2% to 4.0%.
  The candidate therefore increases flutter alarms. It is not promoted, and
  its failed results are preserved as the mission requires.

Not located in the repo: the "15.7% high on PTB-XL" figure. The 15.7% in the
repo is the CinC rejection rate (section 6), so it is not reused here.

Why there is no safe code close: any change to the model or to its bands
changes clinical output. It needs a pre-registered study on held-out rhythm
classes, with transfer on false alarms tested before any promotion, and
clinician approval. The candidate stays unpromoted until then.

## 8. Alert rule: sensitivity versus false highs

Measured on real data, `reports/ltafdb-suite.md`:
- Patient level, P1: 80/80 AF patients flagged (sensitivity 1.000, 95% CI
  0.954–1.000). Specificity on the 4 negative patients: 0/4.
- Patient level, P2: 43/80 AF patients flagged. P2 counts only AF patients
  with at least 10 readable windows.
- Window level: 102,354 of 119,728 AF windows flagged high; 13,538 unreadable.
- Sinus-rhythm high-band windows: 3.868 per hour of sinus rhythm.

This is a trade-off between missing AF and false alerts, and it has no correct
code answer. The decision belongs to a named clinician, who should weigh the
numbers above against the care pathway that follows an alert. Until a decision
is recorded, the alert rule stays as it is, and no change has been made.

## 9. Resona: weak, pilot-stage signal

Not located in the repo: a "fused AUC 0.729" for Resona. The 0.729 values in
the repo are confidence-interval bounds from `reports/physionet-suite.md`, and
they belong to a different model.

What the repo does measure for Resona, `reports/platform-resona-lane.md`:
- Balanced accuracy on real DCASE clips: 0.513 for the old baseline and
  0.592 for the new one, on 40 clips (same report, baseline10). The report
  says the physics-only score was slightly worse at that size.
- The wrong-machine guard caught 186 of 360 wrong-machine normals (0.517) and
  falsely flagged 30 of 240 same-machine scans (0.125). It is a warning, not
  proof.
- The baseline quality score is a heuristic and is documented as not a validated
  predictor.

Position: a pilot-stage acoustic baseline, not a detector. It should not be
sold or described as detecting faults until a prospective evaluation exists.

## 10. Harness reproducibility (fixed)

`validation/mass_real_data_test.py` pooled mode failed against current core:
core closes the connection that `db()` returns, and the shared connection was
then used again. The harness now wraps the shared connection so `close()` is a
no-op, and the change is commented in place.

Verified by `validation/pooled_equivalence_check.py` on 160 real CinC records
(40 per class), comparing stock and pooled in separate processes:
0 band mismatches, 0 task-kind mismatches, 0 AFib score mismatches.
Report: `reports/pooled-equivalence-check.{json,md}`.

The full harness also fetches MIT-BIH AFDB from PhysioNet. PhysioNet is blocked
from this session by network policy, so the full run was not completed here.
It runs in CI, where the AFDB fetch succeeds. Before a rerun, delete
`reports/.mass-checkpoint` so cached results are not reused.

## What this register does not claim

- No clinical validation, prospective or otherwise.
- No market readiness and no regulatory clearance.
- No claim that the quality gate, the alert rule, the flutter behaviour or the
  Resona signal is acceptable for patients.
