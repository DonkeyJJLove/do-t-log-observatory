"""Interval certificate for the unmodified final 24-event decision tree."""
import argparse
from itertools import islice
import json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits

from observer import lenses
from evaluate import confusion, load_model, write_csv
from prepare import sha, save

CHECKS=(4,8,12,16,20,23,24)


def wide(lo,hi):
    # All inputs are bounded counts or features. Allow slack at each numerical operation.
    pad=1e-8*(1+np.maximum(np.abs(lo),np.abs(hi)))
    return lo-pad,hi+pad


def transform(interval,weights):
    lo,hi=interval
    plus=np.maximum(weights[:-1],0)
    minus=np.minimum(weights[:-1],0)
    return wide(lo@plus + hi@minus + weights[-1],hi@plus + lo@minus + weights[-1])


def discrepancy(x,y):
    low,high=wide(x[0]-y[1],x[1]-y[0])
    amin=np.maximum(0,np.maximum(low,-high))
    amax=np.maximum(abs(low),abs(high))
    return wide(amin.mean(axis=1,keepdims=True),amax.mean(axis=1,keepdims=True))


def bounds(codes,times,maps):
    count=codes.shape[1]
    a,b,c=lenses(codes,times)
    remaining=(24-count)/24
    a0=a*(count/24)
    c0=c*(count/24)
    b0=b.copy()
    b0[:,:-1]*=count/24
    b0[:,-1]=0.
    b1=b0+remaining
    b1[:,-1]=np.log1p(86400000)/18
    aa=wide(a0,a0+remaining)
    bb=wide(b0,b1)
    cc=wide(c0,c0+remaining)
    parts=[aa,bb,cc]
    for ab,bc,ca in maps:
        predicted_b=transform(aa,ab)
        parts.extend((discrepancy(predicted_b,bb),discrepancy(transform(bb,bc),cc),
                      discrepancy(transform(cc,ca),aa),
                      discrepancy(transform(transform(predicted_b,bc),ca),aa)))
    low=np.column_stack([p[0] for p in parts]).astype(np.float32)
    high=np.column_stack([p[1] for p in parts]).astype(np.float32)
    return np.nextafter(low,-np.inf),np.nextafter(high,np.inf)


def definite(model,codes,times):
    lo,hi=bounds(codes,times,model.maps[2])
    tree=model.trees[2]
    possible=np.zeros(len(codes),np.uint8)
    def visit(node,ids):
        if not len(ids):
            return
        left=tree["left"][node]
        if left==-1:
            possible[ids]|=(2 if tree["prob"][node]>=model.state["threshold"] else 1)
            return
        feature=tree["feature"][node]
        cut=tree["cut"][node]
        visit(left,ids[lo[ids,feature].astype(float)<=cut])
        visit(tree["right"][node],ids[hi[ids,feature].astype(float)>cut])
    visit(0,np.arange(len(codes)))
    if np.any(possible==0):
        raise ValueError("Empty interval tree")
    return np.where(possible==1,0,np.where(possible==2,1,-1))


def bounded(model,streams):
    """Stop asking individual iterators immediately on certificate or EOF."""
    n=len(streams)
    token=np.zeros((n,24),dtype=np.int16)
    time=np.zeros((n,24),dtype=np.int64)
    reads=np.zeros(n,int)
    decisions=np.full(n,-1,int)
    certified=np.zeros(n,bool)
    for stop in CHECKS:
        active=np.flatnonzero(decisions<0)
        if not len(active):
            break
        for i in active:
            start=reads[i]
            rows=list(islice(streams[i],stop-start))
            if rows:
                t,v=zip(*rows)
                reads[i]+=len(rows)
                token[i,start:reads[i]]=v
                time[i,start:reads[i]]=t
        ended=active[(reads[active]<stop)|(stop==24)]
        if len(ended):
            if np.any(reads[ended]==0):
                raise ValueError("Empty logging unit")
            decisions[ended]=model.vote(2,token[ended],time[ended])
        live=active[decisions[active]<0]
        if len(live):
            verdict=definite(model,token[live,:stop],time[live,:stop])
            yes=verdict>=0
            decisions[live[yes]]=verdict[yes]
            certified[live[yes]]=True
    return decisions,reads,certified


def evaluate(site,data,models,out):
    base="hdfs" if site=="hadoop" else site
    family=json.loads((models/(base+"-freeze.json")).read_text())["selected"]["family"]
    model=load_model(models,base,family)
    with np.load(data/(site+"-key.npz")) as key:
        ix=np.flatnonzero(key["role"]==2)
    with np.load(data/(site+".npz")) as f:
        token,times=f["token"][ix],f["time"][ix]
    def supply(codes,ts):
        for v,t in zip(codes,ts):
            if not v:
                return
            yield t,v
    chunks=[]
    for start in range(0,len(ix),256):
        sl=slice(start,start+256)
        streams=[supply(c,t) for c,t in zip(token[sl],times[sl])]
        chunks.append(bounded(model,streams))
    pred,read,cert=(np.concatenate(values) for values in zip(*chunks))
    full=model.vote(2,token,times)
    avail=(token>0).sum(axis=1)
    write_csv(out/(site+".csv.gz"),["unit","decision","full24","read","available","certified"],
              zip(ix,pred,full.astype(int),read,avail,cert.astype(int)))
    sealed=sha(out/(site+".csv.gz"))
    with np.load(data/(site+"-key.npz")) as key:
        y=key["y"][ix]
    d=dict(reference="frozen head at 24 or EOF",sealed=sealed,score=confusion(y,pred),
           disagreed=[int(((pred!=full)&(y==k)).sum()) for k in (0,1)],
           class_n=[int((y==k).sum()) for k in (0,1)],reads=int(read.sum()),available=int(avail.sum()),
           saved=int((avail-read).sum()),certificates=int(cert.sum()),units_saving=int((avail>read).sum()))
    save(out/(site+".json"),d)
    if pred.min()<0 or np.any(pred!=full) or np.any(read>avail):
        raise ValueError(f"{site}: certificate failed")
    print(site,d,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--models",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    with threadpool_limits(limits=1):
        for name in ("hdfs","bgl","hadoop"):
            evaluate(name,a.data,a.models,a.out)
