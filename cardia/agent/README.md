# Cardia autonomous screening agent — backend

Autonomy in operations, humans own diagnosis. No demo data: database starts
empty; every number below is measured on real recordings.

## Run
```
cd ~/workspace/startup/cardia
.venv/bin/uvicorn agent.api:app --port 8790
.venv/bin/python agent/test_real.py   # end-to-end on real CinC2017 records
```

## Pipeline (agent/core.py)
1. **Ingest** — recording arrives (device/CHP app/clinic upload), any fs.
2. **Quality gate** — SQI model (spectral ratios, kurtosis, template
   correlation, clipping/flatline). Unreadable -> auto re-record task with
   plain-language instruction. Noise never reaches the AFib classifier.
3. **Triage** — AFib score + band (low/borderline/high), queue priority =
   band x stroke-risk context (age, hypertension, diabetes, prior stroke...).
   Danger-ordered queue, not arrival order.
4. **Clinician confirmation** — human label only: afib_confirmed / not_afib /
   inconclusive. Agent then creates referral (12-lead/echo/labs) and
   30-day treatment-check tasks autonomously.
5. **Sweep** — overdue tasks escalate automatically (run on cron in deployment).
6. **Stats** — trust ledger: bands, states, high-band PPV from clinician
   outcomes, open tasks, model CV metrics. Full audit trail in SQLite.

## Measured performance
CinC2017, all 8,528 real records, 5-fold CV:
- Quality gate (noisy vs usable): AUC 0.954. At operating threshold:
  81% of noisy rejected, 8.5% of usable sent for re-record.
- AFib vs Normal+Other: AUC 0.964 (v1: 0.935). High band (t=0.15):
  sensitivity 0.859, specificity 0.937 (quality-gate-passed basis). Other-rhythm false-high 14.9% of gate-passed Other (12.2% of all Other)
  (v1: 28% in-sample). PPV at 5% prevalence 0.42, at 10% 0.60.
External MIT-BIH AFDB (never trained on, 23 records, 1,861 pure-rhythm
30s windows; % of all windows incl. unreadable):
- AFIB (n=889): 89.9% high, 1.7% borderline, 0.9% low (miss), 7.5% unreadable.
- Normal (n=972): 84.1% low, 5.3% borderline, 8.1% high, 2.5% unreadable.

## API
POST /patients · POST /recordings · GET /queue ·
POST /recordings/{id}/decision · POST /tasks/{id}/complete ·
POST /sweep · GET /stats · GET /health

## Honest limits
Screening, not diagnosis. Every high/borderline needs clinician visual
confirmation before treatment language. Target high-risk populations only;
PPV collapses at low prevalence. Regulatory clearance required before
selling AFib-detection claims (see REPORT-2026-12-30.md).
