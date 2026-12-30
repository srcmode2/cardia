# Silent-mode prospective evaluation design (DECIDE-AI + STARD-AI)
Phase 0 prerequisites: named clinical owner, protocol approval, ethics,
PPB classification determination, DHA gap analysis, DPIA/ODPC path.
Design: consecutive eligible adults (≥65 contact / ≥65+risk) at intended
clinics; Cardia processes recordings, output hidden, care unchanged.
Reference: independent clinician ECG interpretation blinded to Cardia.
Record: unreadable/excluded with reasons, missed/false/inconclusive,
adverse events, workflow time, by clinic/device/subgroup.
Endpoints: ITD sensitivity/specificity/PPV at real prevalence, coverage,
repeat completion, confirmation completion, time-to-confirm, clinician
disagreement, cost per completed screen + per confirmed case.
Kill criteria (pre-registered, see agent/kill_criteria.py): ITD sens<85%
or spec<90%, inconclusive>10% after repeat, PPV<50% real prevalence,
confirmed yield<0.5% targeted, confirmation<70%, treatment initiation
<50% eligible, cost/confirmed >>$32 benchmark without offset, no buyer.
Sample size: statistician-owned, not invented here.
Stop rules: any safety signal → clinical owner review before unblinding.
Only after silent-mode + approvals: supervised live phase.
