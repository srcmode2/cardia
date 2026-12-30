import zipfile, io, json, numpy as np, torch
from scipy.io import loadmat
from scipy.signal import resample_poly
from transformers import AutoModel
import hubert_ecg  # registers
model = AutoModel.from_pretrained("Edoardo-Coppola/hubert-ecg-base", trust_remote_code=True)
model.eval()
print("params", sum(p.numel() for p in model.parameters())/1e6, "M")
z=zipfile.ZipFile('data/training2017.zip')
rows=[r.split(',') for r in z.read('training2017/REFERENCE.csv').decode().strip().splitlines()]
# balanced subset: all AF up to 400, 400 N, 400 O
sel=[]
for lab in ('A','N','O'):
    sel += [r for r in rows if r[1]==lab][:400]
print("selected",len(sel))
def prep(name):
    m=loadmat(io.BytesIO(z.read(f'training2017/{name}.mat')))
    x=m['val'][0].astype(np.float64)
    x=resample_poly(x,1,3)  # 300->100 Hz
    x=x[:1000]
    if len(x)<1000: x=np.pad(x,(0,1000-len(x)))
    x=(x-x.mean())/(x.std()+1e-8)
    return x.astype(np.float32)
embs=[];labels=[];names=[]
with torch.no_grad():
    for i in range(0,len(sel),32):
        batch=sel[i:i+32]
        X=torch.tensor(np.stack([prep(n) for n,l in batch]))
        out=model(X).last_hidden_state.mean(dim=1).numpy()
        embs.append(out); labels += [l for n,l in batch]; names += [n for n,l in batch]
        print(i+len(batch), out.shape)
E=np.concatenate(embs)
np.savez('data/hubert_embeddings.npz',E=E,labels=np.array(labels),names=np.array(names))
print("saved",E.shape)
