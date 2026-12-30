# Interoperability lane — overnight report (tasks 31, 34, 35, 37, 39, 40)

Code: `agent/interop.py`. Tests: `agent/test_interop.py` — **13 passed**
(real AFDB record 04015 + format structure). `agent/core.py`/`api.py` untouched.

| Task | Verdict | What exists |
|---|---|---|
| 31 WFDB ingest | PASS | `ingest_wfdb()` via wfdb 7.2 on real `data/afdb/` records; metadata preserved (sig names, units, sig_len, comments, channel); uV→mV; rejects missing files, bad channel, unsupported units, empty/non-finite, truncated record 00735 |
| 34 HL7 ORU | PARTIAL | ORU^R01 generator (MSH/PID/OBR/OBX/NTE, HL7 escaping, screening flag + score/HR/quality) + ACK parser (AA/AE/AR…). **Profile-unverified**: no receiving EHR has conformance-tested it; labelled in-message |
| 35 FHIR export | PASS (structural) | R4 Bundle: Observation (screening flag, preliminary) + DiagnosticReport (preliminary), components for score/HR/quality. **No Condition resource** — screening flag is never exported as diagnosis. Not validated against a FHIR server/profile |
| 37 BP cuff flag | PASS | `intake_bp_cuff()` strict validation; irregular pulse → "record ECG", normal → "does not exclude AFib"; `supplementary_only=True`, `is_diagnosis=False` always |
| 39 WhatsApp/SMS | PARTIAL | Minimum-disclosure templates (no diagnosis/score/condition in body, enforced), delivery state machine queued→sent→delivered→read, failed→retry ≤3, invalid transitions raise. **No provider integrated** (no WhatsApp Business/SMS gateway credentials); English only, other locales raise rather than machine-translate |
| 40 Voice/IVR | PARTIAL | Structured script architecture: greeting → identity code → content → human transfer (DTMF 0); no diagnosis/score spoken; localisation-ready string table, English only, untranslated locales raise. **No telephony provider integrated** |

## Blocked (honest)
- **32 Apple Watch ECG parser: BLOCKED.** No verified real Apple Watch ECG
  export sample available in this workspace; writing a parser against
  guessed format would be fabrication. Needs a real exported file (PDF/XML
  from Health app) to build + test against.
- **33 KardiaMobile parser: BLOCKED.** Same: no verified real KardiaMobile
  export sample available. Needs a real AliveCor export file.
- **36 DICOM waveform reader: BLOCKED.** No real DICOM ECG sample available
  and pydicom not installed; needs a verified DICOM waveform file to test
  against rather than synthetic construction.

## Limitations
- HL7/FHIR are structurally standard but not conformance-tested against any
  receiving system; treat as integration-ready drafts, not certified interfaces.
- Messaging/IVR are architecture + templates + state machine only; delivery
  requires provider accounts, sender registration, and reviewed translations.
- WFDB ingest reads a bounded window (default ≤600s) for core.ingest; long
  Holter records need chunked screening policy, not silent truncation.
