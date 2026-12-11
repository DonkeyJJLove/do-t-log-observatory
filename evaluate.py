"""Issue bounded reads, seal decisions, then join with a separate scoring key."""
import argparse
import csv
import gzip
import io
import json
from pathlib import Path
import shutil
import time as clock
import numpy as np
from threadpoolctl import threadpool_limits

from observer import Observer, STOPS
from prepare import sha, save, ROOT


def write_csv(path,fields,rows):
    with path.open("wb") as out, gzip.GzipFile(fileobj=out,filename="",mode="wb",mtime=0) as gz:
        with io.TextIOWrapper(gz,encoding="utf-8",newline="") as stream:
            writer=csv.writer(stream,lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)


def confusion(y,p):
    y=np.asarray(y,dtype=bool)
    p=np.asarray(p,dtype=bool)
    tp,tn,fp,fn=map(int,[(y&p).sum(),(~y&~p).sum(),(~y&p).sum(),(y&~p).sum()])
    fpr=fp/(tn+fp) if tn+fp else None
    fnr=fn/(tp+fn) if tp+fn else None
    return dict(n=len(y),tp=tp,tn=tn,fp=fp,fn=fn,fpr=fpr,fnr=fnr,
                sensitivity=1-fnr if fnr is not None else None,
                ber=(fpr+fnr)/2 if None not in (fpr,fnr) else None)


class Replay:
    """Supply only requested cells; counting excludes padding and EOF responses."""
    def __init__(self,codes,times):
        self.codes=codes
        self.times=times
        self.read=np.zeros(len(codes),int)
        self.token=np.zeros_like(codes)
        self.time=np.zeros_like(times)

    def acquire(self,ids,start,limit):
        cells=self.codes[ids,start:limit]
        self.read[ids]+=(cells!=0).sum(axis=1)
        self.token[ids,start:limit]=cells
        self.time[ids,start:limit]=self.times[ids,start:limit]
        return self.token[ids,:limit],self.time[ids,:limit]


def run_policy(model,codes,times):
    replay=Replay(codes,times)
    ids=np.arange(len(codes))
    v4=model.vote(0,*replay.acquire(ids,0,4))
    v8=model.vote(1,*replay.acquire(ids,4,8))
    need=np.flatnonzero(v4!=v8)
    result=v4.copy()
    if len(need):
        result[need]=model.vote(2,*replay.acquire(need,8,24))
    # Separate full-information comparator receives all three prefixes.
    votes=[model.vote(j,codes[:,:k],times[:,:k]) for j,k in enumerate(STOPS)]
    full=np.sum(votes,axis=0)>=2
    if not np.array_equal(full,result):
        raise ValueError("Mismatch with full committee")
    return result,full,votes,replay.read


def load_model(models,site,family):
    freeze=json.loads((models/(site+"-freeze.json")).read_text())
    path=models/(site+"-"+family+".json")
    if sha(path)!=freeze["observers"][family]:
        raise ValueError(f"{path}: model digest")
    return Observer(json.loads(path.read_text()))


def test(site,data,models,out):
    base="hdfs" if site=="hadoop" else site
    freeze=json.loads((models/(base+"-freeze.json")).read_text())
    family=freeze["selected"]["family"]
    model=load_model(models,base,family)
    with np.load(data/(site+"-key.npz")) as key:
        ix=np.flatnonzero(key["role"]==2)
    with np.load(data/(site+".npz")) as f:
        token=f["token"][ix]
        t=f["time"][ix]
    pred, full, votes, read=run_policy(model,token,t)
    available=(token!=0).sum(axis=1)
    alternative=load_model(models,base,"direct" if family=="cycle" else "cycle")
    alt=run_policy(alternative,token,t)[0]
    keep=(np.arange(24)+1)%5!=0
    damaged=np.zeros_like(token)
    delayed=np.zeros_like(t)
    damaged[:,:keep.sum()]=token[:,keep]
    delayed[:,:keep.sum()]=t[:,keep]
    stress=run_policy(model,damaged,delayed)[0]
    # Run the actual iterator entry on every TEST unit, counting delivered observations.
    ms=[]
    for i in range(len(ix)):
        def feed():
            for ts,code in zip(t[i],token[i]):
                if not code:
                    break
                yield int(ts),int(code)
        start=clock.perf_counter_ns()
        answer=model.stream(feed())
        ms.append((clock.perf_counter_ns()-start)/1e6)
        if (answer["decision"],answer["read"])!=(int(pred[i]),int(read[i])):
            raise ValueError(f"Single-stream mismatch for {site} unit {i}")
    columns=[pred,full,*votes,alt,stress,read,available]
    fields=["decision","full","v4","v8","v24","alternative","drop_fifth","read","available"]
    decisions=out/(site+"-predictions.csv.gz")
    write_csv(decisions,["unit",*fields],((int(i),*map(int,r)) for i,r in zip(ix,zip(*columns))))
    sealed=sha(decisions)
    with np.load(data/(site+"-key.npz")) as key:
        y,group,rev=key["y"][ix],key["group"][ix],key["revised"][ix]
    truth=out/(site+"-key.csv.gz")
    write_csv(truth,["unit","label","cohort","label_issue56"],zip(ix,y,group,rev))
    group_scores={k:confusion(y[group==k],pred[group==k]) for k in sorted(set(group))}
    scores={name:confusion(y,v) for name,v in zip(fields[:7],columns[:7])}
    for label in (0,1):
        m=y==label
        scores["preservation_class_"+str(label)]={"disagree":int((pred[m]!=full[m]).sum()),"n":int(m.sum())}
    summary=dict(site=site,base=base,selected=family,seal=sealed,key=sha(truth),scores=scores,cohorts=group_scores,
                 majority_normal_baseline=confusion(y,np.zeros(len(y))),supplier_reads=int(read.sum()),
                 full_reads=int(available.sum()),reads_saved=int((available-read).sum()),early_routes=int((votes[0]==votes[1]).sum()),
                 units_with_savings=int((read<available).sum()),coverage=float(len(pred)/len(y)),
                 revised_labels=confusion(rev,pred),relabelled_test_units=int((y!=rev).sum()))
    save(out/(site+"-scores.json"),summary)
    save(out/(site+"-timing.json"),dict(n=len(ms),unit="ms",p50=float(np.quantile(ms,.5)),
         p99=float(np.quantile(ms,.99)),method="ordered single processed trace; iterator, feature extraction and inference; excludes raw archive decoding and producer latency"))
    shutil.copyfile(data/(site+"-inputs.json"),out/(site+"-inputs.json"))
    print(site,scores["decision"],"saved",summary["reads_saved"],"/",summary["full_reads"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--models",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    for name,digest in json.loads((ROOT/"model-freeze.json").read_text()).items():
        if sha(a.models/name)!=digest:
            raise ValueError(f"Model freeze mismatch: {name}")
    with threadpool_limits(limits=1):
        for site in ("hdfs","bgl","hadoop"):
            test(site,a.data,a.models,a.out)
