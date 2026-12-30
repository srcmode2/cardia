# STARD-AI checklist mapping (40 items, status honest)
Primary framework: retrospective diagnostic accuracy. DECIDE-AI for live
silent-mode; TRIPOD+AI if probability claims made.
| Area | Status | Evidence/gap |
|---|---|---|
| Intended use | DONE | docs/intended-use-reference-units.md |
| Ethics/approvals | GAP | no prospective ethics yet |
| Eligibility participant+data | PARTIAL | protocol draft, owner pending |
| Dataset source/annotation | DONE | CinC2017 8,528; AFDB external |
| Devices/software versions | PARTIAL | model/protocol/preprocessing stamped per recording; device provenance field exists, real device data absent |
| Preprocessing replication | DONE | engine2 + ONNX hash-verified |
| Train/val/test/external sizes | DONE | OOF all records; AFDB 44 units |
| Prespecified cutoffs | DONE | locked 0.05/0.05/0.15 |
| Reference standard | PARTIAL | retrospective labels; prospective clinician blinded required |
| Blinding | GAP | prospective silent-mode design written |
| Indeterminate/missing | DONE | unreadable never scored; coverage 84.3% |
| Variability | PARTIAL | bootstrap AUC CI 0.958–0.970; site/device absent |
| Sample size rationale | GAP | statistician for pilot |
| Error/bias/fairness | PARTIAL | other-rhythm analysis; subgroup report (labels limited) |
| Participant flow/demographics | GAP | CinC identity/demographics unpublished |
| Cross-tab + accuracy CI | DONE | confusion matrix, Wilson CIs |
| Adverse events | GAP | prospective capture designed |
| Limitations/generalisability | DONE | known-limitations doc; Kenyan transportability unproven |
Reporting guideline ≠ regulatory approval (PPB/DHA separate).
