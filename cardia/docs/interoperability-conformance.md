# Interoperability conformance — PARTIAL
WFDB: PASS on real AFDB records (metadata preserved, unsupported rejected).
FHIR R4: structural PASS, preliminary Observation+DiagnosticReport, no
Condition resource; not validated against a FHIR server.
HL7 ORU^R01: generator+ACK parser, profile-unverified, no EHR conformance test.
BP cuff flag: supplementary only. WhatsApp/SMS/IVR: templates/state machine,
no provider. Apple Watch/Kardia/DICOM: BLOCKED, no verified samples —
parsers against guessed formats would be fabrication.
