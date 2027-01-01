# Cardia roadmap (2027): what is built, what the evidence says, and what needs approval

## 1. Built and tested
- Quality-gated single-lead AF screening with locked thresholds (quality 0.05, borderline 0.05, high 0.15).
- Deterministic clinical reasoning layer (`agent/reasoning.py`): differential with evidence for and against, uncertainty sources, what would change the assessment, red flags, and trend. No generative text, no invented findings.
- Clinician queue, audit trail, consent, referral and role-based API (load-tested: 41–51 requests per second on a 2-CPU host, rate limit 240 per key per minute).
- Test suites: agent 367 passing, resona 2 passing, full audit green on `master`.

## 2. What the evidence says (real public data, descriptive)
| Question | Data | Result |
|---|---|---|
| Does a high-band reading find AF? | LTAFDB, 80 AF patients | 80/80 patients flagged; window AF sensitivity 0.855 |
| Do non-AF patients get flagged? | LTAFDB (4), NSRDB (18) | Per-reading rule flags 4/4 and 15/18 |
| Sinus-rhythm false high readings | LTAFDB, 88,317 sinus windows | About 3.9 per sinus hour, specificity 0.968 |
| Does majority-of-windows reduce them? | NSRDB, AFDB | Specificity 18/18 but AF-patient sensitivity 12/23 |
| Noise | NSTDB, real noise | AF sensitivity drops to 6/60 at 0 dB electrode motion, mostly via unreadable windows |

The per-reading rule is the main open question. Choosing between per-reading alerts, majority-based alerts, or a confirmation step requires clinical review and approval. It is not something code can settle.

## 3. Next capabilities, ordered by gate
Each item lists what it needs before it can ship.

1. **Alert-rule decision (clinical approval).** Compare per-reading, majority and confirmation-over-time rules on the data in section 2. Pre-register the chosen rule, then test it on untouched data.
2. **Real patient data beyond PhysioNet (access and licence).** SPHDB (250 paroxysmal-AF patients, 24 h) and CACHET-CADB (24 patients, 259 days). Needs licence confirmation and network access to `data.mendeley.com` and `data.dtu.dk`.
3. **Prospective validation (clinical, ethics, enrolment).** A pre-registered prospective study in the intended population, with clinician-adjudicated reference ECGs. Nothing in this repository counts as that.
4. **Clinician-facing explanation improvements (clinical review).** Extend the deterministic reasoning layer, for example by explaining why a window was unreadable. Wording and behaviour need clinical sign-off.
5. **Longer-term monitoring features (product decision).** Trend over days, using the existing longitudinal trend code, once the alert rule is settled.

## 4. What this roadmap does not claim
- It does not claim clinical validation, regulatory clearance, or readiness for market.
- Every result is retrospective and on public research cohorts. No result here has been tested on patients in a clinical setting.
