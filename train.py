"""Fit on TRAIN, select on TUNE, persist the exact portable parameters before scoring."""
import argparse
from pathlib import Path
import numpy as np
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from observer import STOPS, Observer, lenses, maps_for, design, pack_tree
from prepare import save, sha, ROOT


def train(data,out,site):
    with np.load(data/(site+".npz")) as raw, np.load(data/(site+"-key.npz")) as key:
        role=key["role"]
        tr=np.flatnonzero(role==0)
        ref,fit=np.array_split(tr,2)
        tune=np.flatnonzero(role==1)
        ix=np.concatenate([ref,fit,tune])
        token,time=raw["token"][ix],raw["time"][ix]
        y=key["y"][ix]
    view_sets=[lenses(token[:,:k],time[:,:k]) for k in STOPS]
    s,t=len(ref),len(tr)
    target=y[t:]
    candidates=[]
    models={}
    for family in ("direct","cycle"):
        heads=[]
        probs=[]
        for j,views in enumerate(view_sets):
            maps=maps_for(tuple(v[:s] for v in views),y[:s]) if family=="cycle" else []
            x=design(views,maps)
            tree=DecisionTreeClassifier(max_depth=8,min_samples_leaf=12,random_state=1701)
            tree.fit(x[s:t],y[s:t])
            probs.append(tree.predict_proba(x[t:])[:,1])
            heads.append(dict(tree=pack_tree(tree),maps=[[w.tolist() for w in cls] for cls in maps]))
        models[family]=heads
        for threshold in (.1,.25,.5,.75,.9):
            chosen=(np.sum(np.array(probs)>=threshold,axis=0)>=2)
            fpr=float(chosen[target==0].mean())
            fnr=float((~chosen[target==1]).mean())
            candidates.append(dict(family=family,threshold=threshold,ber=(fpr+fnr)/2,fpr=fpr,fnr=fnr))
    selected=min(candidates,key=lambda x:(x["ber"],x["fpr"],x["family"]!="direct",x["threshold"]))
    name=selected["family"]
    for family in models:
        own=min((c for c in candidates if c["family"]==family),key=lambda c:(c["ber"],c["fpr"],c["threshold"]))
        path=out/(site+"-"+family+".json")
        state=dict(site=site,family=family,threshold=own["threshold"],heads=models[family],schema=1)
        save(path,state)
    out_path=out/(site+"-"+name+".json")
    save(out/(site+"-freeze.json"),dict(selected=selected,model=out_path.name,sha256=sha(out_path),
         candidates=candidates,ref=len(ref),fit=len(fit),tune=len(tune),
         observers={f:sha(out/(site+"-"+f+".json")) for f in models},
         source_sha={f:sha(ROOT/f) for f in ("events.py","observer.py","prepare.py","train.py","PROTOKOL.md","sources.json")}))
    print(site,selected,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    with threadpool_limits(limits=1):
        for site in ("hdfs","bgl"):
            train(a.data,a.out,site)
