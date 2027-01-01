import json, numpy as np, os
import pytest
from scipy.io import wavfile
from features import feature_vector, Baseline, fused_score, auc
if not os.path.exists('data/clap_embeddings.json'):
    pytest.skip('real-world data not present in this checkout', allow_module_level=True)
emb=json.load(open('data/clap_embeddings.json'))
CACHE='data/feature_cache.npz'
def load(machine,split,label,mid,i):
    sr,d=wavfile.read(f"data/dcase/{machine}/{split}/{label}_id_{mid}_{i:08d}.wav")
    return feature_vector(d.astype(np.float64)/32768)[0]
if os.path.exists(CACHE):
    z=np.load(CACHE); cache={k:z[k] for k in z.files}
    _,groups,_=feature_vector(np.zeros(16000))
else:
    cache={}
    for machine in ("fan","pump"):
      for mid in ("00","02"):
        cache[f"{machine}_{mid}_train"]=np.array([load(machine,"train","normal",mid,i) for i in range(40)])
        for label in ("normal","anomaly"):
            cache[f"{machine}_{mid}_{label}"]=np.array([load(machine,"test",label,mid,i) for i in range(30)])
    np.savez(CACHE,**cache)
    _,groups,_=feature_vector(np.zeros(16000))
def clap_knn(e,base_es):
    e=np.array(e,float);e/=np.linalg.norm(e)
    B=np.array(base_es,float);B=B/np.linalg.norm(B,axis=1,keepdims=True)
    return float(np.mean(np.sort(1-B@e)[:3]))
for nbase in (5,10,40):
    print(f"\n=== baseline clips: {nbase} (240 real test clips) ===")
    aucs=[]
    for machine in ("fan","pump"):
        for mid in ("00","02"):
            name=f"{machine}_{mid}"
            base=Baseline(cache[f"{name}_train"][:nbase])
            base_es=emb[name]["train"][:nbase]
            loo=[clap_knn(base_es[i],[base_es[j] for j in range(nbase) if j!=i]) for i in range(nbase)]
            med=float(np.median(loo)); scores=[];labels=[]
            for label in ("normal","anomaly"):
                for i in range(30):
                    phys=fused_score(cache[f"{name}_{label}"][i],groups,base)[0]
                    scores.append(0.5*phys+0.5*clap_knn(emb[name][label][i],base_es)/med)
                    labels.append(1 if label=="anomaly" else 0)
            a=auc(scores,labels);aucs.append(a)
            print(f"{machine} id_{mid}: AUC {a:.3f}")
    print(f"MEAN AUC {np.mean(aucs):.3f}")
print("\n=== wrong-machine check (pump id_00 baseline, 10 clips) ===")
base=Baseline(cache["pump_00_train"][:10])
for desc,vec in [("same pump, normal",cache["pump_00_normal"][5]),
                 ("same pump, anomaly",cache["pump_00_anomaly"][5]),
                 ("different machine (fan)",cache["fan_00_normal"][5])]:
    print(desc,"physics distance",round(fused_score(vec,groups,base)[0],3))
