"""Exact feature-level lazy time views for the frozen HDFS tree (development)."""
from __future__ import annotations
import argparse, hashlib, json, random, statistics, time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from observer import Observer
from r21_d6c_factorized import FactorizedEngine, run as d6run

BOUNDS=np.array([0,1,10,100,1000,10000,60000,600000])

class TimeLazyEngine(FactorizedEngine):
    """A direct query of one gap bin doesn't require the other time statistics."""
    def __init__(self,model,token,times):
        super().__init__(model,token,times)
        self.scalar_rows=0
        self.scalar_cache={}
    def feature(self,f,ids):
        if not 48<=f<59:return super().feature(f,ids)
        col=f-48
        if col not in self.scalar_cache:
            self.scalar_cache[col]=(np.empty(self.n,np.float32),np.zeros(self.n,bool))
        values,known=self.scalar_cache[col]
        # Full B computations for residual queries may have populated these rows.
        full=ids[~known[ids]&self.b_known[ids]]
        values[full]=self.b[full,col].astype(np.float32);known[full]=True
        missing=ids[~known[ids]]
        if len(missing):
            token=self.token[missing];times=self.times[missing];present=token>0;width=token.shape[1]
            if col<9:
                delta=np.diff(times,axis=1)
                valid=present[:,1:]&present[:,:-1]
                if col>0:valid &= delta>BOUNDS[col-1]
                if col<8:valid &= delta<=BOUNDS[col]
                out=valid.sum(axis=1)/width
            elif col==9:
                out=present.sum(axis=1)/width
            else:
                count=present.sum(axis=1)
                duration=times[np.arange(len(token)),np.maximum(0,count-1)]-times[:,0]
                out=np.log1p(np.clip(duration,0,86400000))/18
            values[missing]=out.astype(np.float32);known[missing]=True
            self.scalar_rows+=len(missing)
        return values[ids]

def run(model,token,times,method):
    if method!="lazy_time":return d6run(model,token,times,method)
    engine=TimeLazyEngine(model,token,times);t=model.trees[2];n=len(token);result=np.empty(n,float)
    def visit(node,ids):
        if not len(ids):return
        left=t["left"][node]
        if left==-1:
            result[ids]=t["prob"][node];return
        f=int(t["feature"][node]);value=engine.feature(f,ids)
        branch=value<=t["cut"][node]
        visit(left,ids[branch]);visit(t["right"][node],ids[~branch])
    visit(0,np.arange(n))
    return result,{"full_time_view_rows":engine.b_rows,"scalar_time_feature_rows":engine.scalar_rows,
                   "residual_row_evaluations":engine.work,"unique_groups":engine.groups}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True);p.add_argument("--models",type=Path,required=True)
    p.add_argument("--role",choices=("tune","test"),required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=32);p.add_argument("--loops",type=int,default=8);a=p.parse_args()
    digest=lambda b:hashlib.sha256(b).hexdigest()
    freeze=json.loads((a.models/"hdfs-freeze.json").read_text());m=a.models/freeze["model"]
    assert digest(m.read_bytes())==freeze["sha256"]
    model=Observer(json.loads(m.read_text()))
    with np.load(a.data/"hdfs-key.npz") as f:ids=np.flatnonzero(f["role"]=={"tune":1,"test":2}[a.role]);y=f["y"][ids].astype(bool)
    with np.load(a.data/"hdfs.npz") as f:token,times=f["token"][ids],f["time"][ids]
    methods=("eager_factorized","lazy_factorized","lazy_time")
    rows=[];rng=random.Random(20261217);work={}
    with threadpool_limits(limits=1):
        ref=model.probability(2,token,times);pred=model.vote(2,token,times)
        for method in methods:
            out,metrics=run(model,token,times,method);assert np.array_equal(ref,out);work[method]=metrics
        for i in range(a.repeats):
            order=list(methods);rng.shuffle(order);trial={}
            for method in order:
                start=time.process_time_ns()
                for _ in range(a.loops):
                    out,metrics=run(model,token,times,method)
                cpu=(time.process_time_ns()-start)/a.loops
                assert np.array_equal(ref,out)
                trial[method]=cpu
            rows.append(trial)
    median={m:statistics.median(r[m] for r in rows) for m in methods}
    paired={}
    for m in methods[:-1]:
        savings=[1-r["lazy_time"]/r[m] for r in rows]
        paired[m]={"median":statistics.median(savings),"min":min(savings),"max":max(savings),"positive_count":sum(v>0 for v in savings)}
    result={"study":"R21-D9","status":"DEVELOPMENT_REPLAY_NOT_FINAL_HOLDOUT","role":a.role,"model_sha256":freeze["sha256"],
            "runner_sha256":digest(Path(__file__).read_bytes()),"d6c_sha256":digest(Path(__import__("r21_d6c_factorized").__file__).read_bytes()),
            "units":len(ids),"events":int((token>0).sum()),"probability_mismatches":0,"probability_sha256":digest(ref.astype("<f8").tobytes()),
            "fp":int((pred&~y).sum()),"fn":int((~pred&y).sum()),"positives":int(y.sum()),"negatives":int((~y).sum()),
            "repeats":a.repeats,"loops":a.loops,"work":work,"median_cpu_ns":median,"paired_savings":paired,"measurements":rows}
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="measurements"},sort_keys=True))
if __name__=="__main__":main()
