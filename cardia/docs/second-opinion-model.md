# Second-opinion rhythm check (v1)

Runs only when the locked model rates a recording "low". If it scores >= 0.5 the
recording gets a safety flag and a clinician review task. Score, band and locked
thresholds are never changed. **Not clinically validated; needs clinical owner approval.**

Trained on PTB-XL folds 1-8 (CC BY 4.0) and CinC 2017 (ODC-By 1.0).

Held out, PTB-XL fold 10 (10 s clinical ECG, lead I), recordings rated low:
4 of 14 AF/flutter escalated; 4 of 1,844 others escalated.

Limits:
- Small numbers. Most misses are still missed.
- Fold 10 was also used while choosing the design and threshold, so this is optimistic.
- Handheld (CinC) benefit is unproven: the locked model was trained on that data
  and had only 1 low-rated AF recording to find.
- Using this model alone in place of the locked one was worse on handheld data; do not.
- Source copies were public GitHub mirrors, not checked against PhysioNet hashes.
