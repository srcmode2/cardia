# Device study protocol (DRAFT, not approved)

Status: draft for review. Nothing here has been approved by an ethics committee or clinician.
Approvals needed before any recording: [ethics committee reference: TBD] [data protection sign-off: TBD] [clinical lead: TBD].

## Aim
Measure how well the Cardia device recordings agree with a cardiologist's label, for AF, atrial flutter, other rhythms, and unreadable recordings. Compare the live model and any candidate against the same labels, under a rule written before the data are opened.

## Design
- Prospective, observational, single site unless the protocol is amended.
- Each participant: one device recording taken as the device is used in the clinic, plus a simultaneous 12-lead ECG where possible.
- Cardiologist labels from the 12-lead (and device trace where useful), blinded to model output.
- Model outputs are generated after labels are locked and are not shown to the labeller.

## Sample size (planning only, to be checked by a statistician)
- About 140 AF participants, plus several times as many non-AF participants, to estimate detection rate to within about 5 points.
- Flutter will be rare; the study may not be able to estimate flutter sensitivity precisely. Report the count, not a claim.
- A pilot of a few dozen participants first, to test recording quality and the labelling process.

## Eligibility
Adults able to consent, attending clinic, for whom a single-lead device recording is clinically appropriate. Exclusions to be set by the clinical lead.

## Noise and quality recordings (required)
Record deliberately poor signals (movement, loose electrodes, muscle artefact, mains interference, the device lifted off the skin) from volunteers, labelled as noise. Without these, the quality gate cannot be tested for false acceptance of bad signal, which is the main reason it cannot be loosened.

## Data handling
- Remove names, dates of birth, and record identifiers before any upload. Use study IDs.
- Store the key linking study IDs to patients locally, with restricted access.
- Upload only de-identified recordings and labels to a private dataset.
- No patient data in the public repository.

## Analysis rule (fix before unblinding)
Primary: on the device study set, candidate vs live model, AF and flutter caught and other-rhythm false alarms, with 95% intervals. Pass only if the candidate catches more AF and flutter and its false alarms rise by no more than 0.5 points, as in the earlier tests. Unreadable recordings are reported separately, and the candidate's behaviour on noise recordings must also be reported.

## What this study cannot show
It does not establish clinical benefit, outcomes, or safety in populations other than the one sampled.
