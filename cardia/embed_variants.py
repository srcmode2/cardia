import zipfile, io, numpy as np, torch
from scipy.io import loadmat
from scipy.signal import resample_poly
from transformers import AutoModel
import hubert_ecg
model=AutoModel.from_pretrained("Edoardo-Coppola/hubert-ecg-base",trust_remote_code=True);model.eval()
z=zipfile.ZipFile('data/training2017.zip')
rows=[r.split(',') for r in z.read('training2017/REFERENCE.csv').decode().strip().splitlines()]
sel=[]
for lab in ('A','N'): sel+=[r for r in rows if r[1]==lab][:150]
def raw(name):
    return loadmat(io.BytesIO(z.read(f'training2017/{name}.mat')))['val'][0].astype(np.float64)
variants={
 "100hz_zscore": lambda x: (lambda y:(y-y.mean())/(y.std()+1e-8))(np.pad(resample_poly(x,1,3)[:1000],(0,max(0,1000-len(resample_poly(x,1,3)[:1000]))))),
 "500hz_mv": lambda x: np.pad(resample_poly(x,5,3)[:5000]/1000,(0,max(0,5000-len(resample_poly(x,5,3)[:5000])))),
 "100hz_mv": lambda x: np.pad(resample_poly(x,1,3)[:1000]/1000,(0,max(0,1000-len(resample_poly(x,1,3)[:1000])))),
 "300hz_zscore": lambda x: (lambda y:(y-y.mean())/(y.std()+1e-8))(np.pad(x[:3000],(0,max(0,3000-len(x[:3000]))))),
}
def auc(s,l):
    s=np.array(s);l=np.array(l);pos=s[l==1];neg=s[l==0]
    return float((pos[:,None]>neg[None,:]).mean())
def cv(X,y):
    rng=np.random.RandomState(0);idx=rng.permutation(len(y));scores=np.zeros(len(y))
    for f in range(5):
        te=idx[f::5];tr=np.setdiff1d(idx,te)
        mu,sd=X[tr].mean(0),X[tr].std(0)+1e-9
        Xtr=np.c_[np.ones(len(tr)),(X[tr]-mu)/sd];Xte=np.c_[np.ones(len(te)),(X[te]-mu)/sd]
        A=Xtr.T@Xtr+10*np.eye(Xtr.shape[1]);A[0,0]-=10
        w=np.linalg.solve(A,Xtr.T@(y[tr]*2-1));scores[te]=Xte@w
    return auc(scores,y)
y=np.array([1 if l=='A' else 0 for n,l in sel],float)
for vname,fn in variants.items():
    embs=[]
    with torch.no_grad():
        for i in range(0,len(sel),16):
            X=torch.tensor(np.stack([fn(raw(n)) for n,l in sel[i:i+16]]).astype(np.float32))
            embs.append(model(X).last_hidden_state.mean(1).numpy())
    E=np.concatenate(embs)
    print(vname,"AF vs N AUC",round(cv(E,y),4))
