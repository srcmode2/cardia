"""Before/after status-threshold + guard + baseline-quality retest.
Real DCASE/MIMII cached features + CLAP embeddings (evaluation only)."""
import sys, json, numpy as np
sys.path.insert(0, '.')
from features import Baseline, score_against_baseline, baseline_quality, wrong_machine_guard, status_from_ratio, auc
z = np.load('data/feature_cache.npz')
clap = json.load(open('data/clap_embeddings.json'))
G = {"spectral_shape":(0,64,1.0),"spectral_dynamics":(64,128,0.7),
     "modulation":(128,192,0.7),"physics":(192,206,1.0)}
def old_status(r):
    if r['distance'] <= r['baseline_loo_p95']: return 'consistent_with_baseline'
    return 'deviating' if r['distance_ratio_vs_typical'] <= 2 else 'anomalous'
for nbase in (10, 40):
    N, A = [], []
    for m in ['fan_00','fan_02','pump_00','pump_02']:
        base = Baseline(z[f'{m}_train'][:nbase])
        N += [score_against_baseline(v, G, base) for v in z[f'{m}_normal']]
        A += [score_against_baseline(v, G, base) for v in z[f'{m}_anomaly']]
    for name, fn in [('OLD p95', old_status), ('NEW ratio1.3/1.75', lambda r: r['status'])]:
        nf = np.mean([fn(r) != 'consistent_with_baseline' for r in N])
        af = np.mean([fn(r) != 'consistent_with_baseline' for r in A])
        print(f"baseline{nbase} {name}: normal flagged {nf:.3f} anomaly flagged {af:.3f} "
              f"balanced {(af+1-nf)/2:.3f}")
base = Baseline(z['pump_00_train'][:10])
for label, idx in [('normal',5),('anomaly',0)]:
    r = score_against_baseline(z[f'pump_00_{label}'][idx], G, base)
    print(f"live pump00 {label}: dist={r['distance']} ratio={r['distance_ratio_vs_typical']} "
          f"old={old_status(r)} new={r['status']}")
same_flag = wrong_catch = same_n = wrong_n = 0
for m in clap:
    for lab in ('normal','anomaly'):
        for e in clap[m][lab]:
            same_flag += wrong_machine_guard(e, clap[m]['train'][:10])['possible_wrong_machine']; same_n += 1
    for om in clap:
        if om != m:
            for e in clap[om]['normal']:
                wrong_catch += wrong_machine_guard(e, clap[m]['train'][:10])['possible_wrong_machine']; wrong_n += 1
print(f"guard baseline10: same-machine flagged {same_flag}/{same_n}={same_flag/same_n:.3f} "
      f"wrong-machine caught {wrong_catch}/{wrong_n}={wrong_catch/wrong_n:.3f}")
for m in ['fan_00','fan_02','pump_00','pump_02']:
    for nbase in (5,10,40):
        q = baseline_quality(Baseline(z[f'{m}_train'][:nbase]), G)
        print(f"quality {m} n={nbase}: score={q['score']} grade={q['grade']} "
              f"dispersion={q['dispersion_p95_over_median']} outliers={q['outlier_clip_fraction']}")
