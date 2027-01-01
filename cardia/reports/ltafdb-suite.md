# Pre-registered v5: LTAFDB ambulatory long-term analysis

Protocol: `cardia/reports/ltafdb-preregistration-v5.md`. Locked product at locked thresholds; 30 s windows at 250 Hz; seed 7.

## Records

- Listed 84; analysed 84; hours analysed 1960.6
- AF patients 80; negative patients 4
- Excluded: {'no_published_checksum_for_dat': []}

## Patient level

- P1 sensitivity: 80/80 = 1.000 (95% CI 0.954–1.000)
- P1 specificity: 0/4
- P2 sensitivity: 43/80
- P2 sensitivity is over AF patients with at least 10 readable windows

## Window level

- AF windows 119728; flagged high 102354; unreadable 13538
- AF window sensitivity 0.855 (Wilson 0.853–0.857; cluster bootstrap [0.8111, 0.8897])
- Sinus windows 88317; flagged high 2847; unreadable 10907
- Sinus specificity (unreadable counted as not flagged) 0.9678 (Wilson 0.9666–0.9689)
- Sinus specificity, readable only 0.9632
- Sinus high-band windows per hour of sinus rhythm: 3.868
- Descriptive only. No pass threshold. Not clinical validation.

