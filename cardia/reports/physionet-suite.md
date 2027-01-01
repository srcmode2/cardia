# Pre-registered v4 analysis: PhysioNet AFDB / NSRDB / NSTDB

Locked product at locked thresholds; 30 s windows at 250 Hz; seed 7. Protocol: `cardia/reports/patient-level-preregistration-v4.md`.

## Patient-level (primary P1: any high-band window flags the patient)

- AF patients (AFDB): 23; normal-sinus patients (NSRDB): 18
- sensitivity 23/23 = 1.000 (95% CI 0.857–1.000); specificity 3/18 = 0.167 (95% CI 0.058–0.392)
- Analysed hours: AF 234.09, normal-sinus 437.4
- False high-band windows per normal-sinus hour: 1.392

## Patient-level secondary (P2: at least 50% of readable windows high)

- sensitivity 12/23 = 0.522 (95% CI 0.330–0.708); specificity 18/18 = 1.000 (95% CI 0.824–1.000)

## Real-noise stress (window level, clean vs noisy, same windows)

| Noise | SNR | AF sensitivity | AF unreadable | NSR specificity | NSR unreadable |
|---|---|---|---|---|---|
| none | – | 51/60 (0.739–0.919) | 7 | 60/60 (0.940–1.000) | 9 |
| em | 24 dB | 45/60 (0.628–0.842) | 13 | 60/60 (0.940–1.000) | 9 |
| em | 18 dB | 42/60 (0.575–0.801) | 15 | 60/60 (0.940–1.000) | 9 |
| em | 12 dB | 37/60 (0.490–0.729) | 21 | 60/60 (0.940–1.000) | 9 |
| em | 6 dB | 31/60 (0.393–0.638) | 27 | 60/60 (0.940–1.000) | 13 |
| em | 0 dB | 6/60 (0.047–0.202) | 52 | 60/60 (0.940–1.000) | 20 |
| ma | 24 dB | 45/60 (0.628–0.842) | 13 | 60/60 (0.940–1.000) | 9 |
| ma | 18 dB | 46/60 (0.646–0.856) | 12 | 60/60 (0.940–1.000) | 9 |
| ma | 12 dB | 43/60 (0.592–0.815) | 14 | 60/60 (0.940–1.000) | 9 |
| ma | 6 dB | 40/60 (0.541–0.773) | 18 | 59/60 (0.911–0.997) | 9 |
| ma | 0 dB | 23/60 (0.271–0.510) | 37 | 59/60 (0.911–0.997) | 11 |
| bw | 24 dB | 46/60 (0.646–0.856) | 12 | 60/60 (0.940–1.000) | 9 |
| bw | 18 dB | 46/60 (0.646–0.856) | 12 | 60/60 (0.940–1.000) | 9 |
| bw | 12 dB | 49/60 (0.701–0.894) | 9 | 60/60 (0.940–1.000) | 9 |
| bw | 6 dB | 46/60 (0.646–0.856) | 12 | 60/60 (0.940–1.000) | 9 |
| bw | 0 dB | 37/60 (0.490–0.729) | 21 | 60/60 (0.940–1.000) | 9 |

## Exclusions and coverage

- Excluded: {'nsr_with_afib_annotation': [], 'af_without_afib_annotation': [], 'no_published_checksum_for_dat': ['afdb/00735', 'afdb/03665']}
- Noise selection: {'AF_candidates': 10952, 'NSR_candidates': 52488, 'AF_selected': 60, 'NSR_selected': 60, 'seed': 7}
- Descriptive only. No pass threshold. Not clinical validation.

