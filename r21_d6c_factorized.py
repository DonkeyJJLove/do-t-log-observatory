"""Exact decision reuse on real HDFS: lazy residual queries and A-group reuse.

All timed paths receive the same complete prepared log vectors, use the
same frozen 24-event tree and weights, and include feature construction and
classification. No claim about I/O reduction, end-to-end Collector, or R21
qualification. Grouped reference uses the same grouping as the candidate.
"""
from __future__ import annotations
import argparse, hashlib, json, random, statistics, time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
from observer import Observer, lenses, affine, histogram


class Engine:
    def __init__(self,model,token,times,grouped):
        self.model=model;self.a,self.b,self.c=lenses(token,times);self.n=len(token)
        self.grouped=grouped;self.closure={};self.work=0;self.groups=self.n
        if grouped:
            # Equal sorted encoded token vectors give precisely the same
            # action/template histogram A (including the same zero padding).
            signatures=np.ascontiguousarray(np.sort(token,axis=1))
            sig=signatures.view(np.dtype((np.void,signatures.dtype.itemsize*signatures.shape[1]))).ravel()
            _,self.first,self.inverse=np.unique(sig,return_index=True,return_inverse=True)
            self.groups=len(self.first)

    def feature(self,f,ids):
        if f<48: return self.a[ids,f].astype(np.float32)
        if f<59: return self.b[ids,f-48].astype(np.float32)
        if f<91: return self.c[ids,f-59].astype(np.float32)
        cls,which=divmod(f-91,4)
        ab,bc,ca=self.model.maps[2][cls]
        if which==3 and self.grouped:
            if cls not in self.closure:
                x=self.a[self.first];self.work+=len(x)
                self.closure[cls]=np.mean(np.abs(affine(affine(affine(x,ab),bc),ca)-x),axis=1).astype(np.float32)
            return self.closure[cls][self.inverse[ids]]
        self.work+=len(ids)
        if which==0: delta=affine(self.a[ids],ab)-self.b[ids]
        elif which==1: delta=affine(self.b[ids],bc)-self.c[ids]
        elif which==2: delta=affine(self.c[ids],ca)-self.a[ids]
        else:
            x=self.a[ids];delta=affine(affine(affine(x,ab),bc),ca)-x
        return np.mean(np.abs(delta),axis=1).astype(np.float32)


class FactorizedEngine:
    """Share exactly the token-dependent views across ordered-token groups.

    B is the only time-dependent view and is materialized on demand for the
    rows that actually reach a B-dependent tree feature. All other state is
    derived from the exact complete encoded token sequence, not a hash guess.
    """
    def __init__(self,model,token,times):
        self.model=model;self.token=token;self.times=times;self.n=len(token)
        sig=np.ascontiguousarray(token).view(np.dtype((np.void,token.dtype.itemsize*token.shape[1]))).ravel()
        _,first,self.inverse=np.unique(sig,return_index=True,return_inverse=True)
        self.a,_,self.c=lenses(token[first],times[first]);self.groups=len(first)
        self.b=np.empty((self.n,11));self.b_known=np.zeros(self.n,bool);self.work=0;self.b_rows=0
        self.cache={}

    def get_b(self,ids):
        missing=ids[~self.b_known[ids]]
        if len(missing):
            token=self.token[missing];times=self.times[missing];width=token.shape[1]
            present=token>0;observed=present.sum(axis=1);valid=present[:,1:]&present[:,:-1]
            dt=np.diff(times,axis=1);gap=np.searchsorted([0,1,10,100,1000,10000,60000,600000],dt,side="left")
            duration=times[np.arange(len(token)),np.maximum(0,observed-1)]-times[:,0]
            self.b[missing]=np.column_stack((histogram(gap,valid,9)/width,observed/width,np.log1p(np.clip(duration,0,86400000))/18))
            self.b_known[missing]=True;self.b_rows+=len(missing)
        return self.b[ids]

    def intermediate(self,cls,kind):
        key=(cls,kind)
        if key not in self.cache:
            ab,bc,ca=self.model.maps[2][cls]
            if kind=='ab': value=affine(self.a,ab)
            elif kind=='closure': value=np.mean(np.abs(affine(affine(self.intermediate(cls,'ab'),bc),ca)-self.a),axis=1).astype(np.float32)
            elif kind=='ca_residual': value=np.mean(np.abs(affine(self.c,ca)-self.a),axis=1).astype(np.float32)
            else: raise ValueError(kind)
            self.cache[key]=value
            if kind!='ab': self.work+=self.groups
        return self.cache[key]

    def feature(self,f,ids):
        ix=self.inverse[ids]
        if f<48: return self.a[ix,f].astype(np.float32)
        if f<59: return self.get_b(ids)[:,f-48].astype(np.float32)
        if f<91: return self.c[ix,f-59].astype(np.float32)
        cls,which=divmod(f-91,4)
        ab,bc,ca=self.model.maps[2][cls]
        if which==3: return self.intermediate(cls,'closure')[ix]
        if which==2: return self.intermediate(cls,'ca_residual')[ix]
        self.work+=len(ids)
        if which==0: delta=self.intermediate(cls,'ab')[ix]-self.get_b(ids)
        else: delta=affine(self.get_b(ids),bc)-self.c[ix]
        return np.mean(np.abs(delta),axis=1).astype(np.float32)


def run(model,token,times,method):
    if method=='original': return model.probability(2,token,times),None
    grouped=method.endswith('grouped') and not method.endswith('ungrouped')
    engine=FactorizedEngine(model,token,times) if method.endswith("factorized") else Engine(model,token,times,grouped)
    t=model.trees[2];n=len(token);root=np.arange(n);result=np.empty(n,float)
    # Strong eager reference computes only features actually used by the
    # frozen tree, including exact A-group reuse if enabled.
    cols={}
    if method.startswith('eager'):
        for f in sorted(set(int(f) for f in t['feature'] if f>=0)):
            cols[f]=engine.feature(f,root)
    def visit(node,ids):
        if not len(ids): return
        left=t['left'][node]
        if left==-1:
            result[ids]=t['prob'][node];return
        f=int(t['feature'][node]);value=cols[f][ids] if f in cols else engine.feature(f,ids)
        branch=value<=t['cut'][node]
        visit(left,ids[branch]);visit(t['right'][node],ids[~branch])
    visit(0,root)
    return result,{'unique_groups':engine.groups,'residual_row_evaluations':engine.work,'time_view_rows':getattr(engine,'b_rows',engine.n)}


def benchmark(model,token,times,repeats,seed):
    methods=['original','eager_grouped','lazy_grouped','eager_factorized','lazy_factorized']
    rows={m:[] for m in methods};work={}
    # One untimed warmup per arm and equality to unchanged reference.
    ref=model.probability(2,token,times)
    for m in methods:
        result,w=run(model,token,times,m)
        if not np.array_equal(ref,result): raise ValueError(f'{m}: probability differs on warmup')
        work[m]=w
    rng=random.Random(seed)
    for i in range(repeats):
        order=methods.copy();rng.shuffle(order)
        for m in order:
            cpu=time.process_time_ns();wall=time.perf_counter_ns()
            result,w=run(model,token,times,m)
            wall=time.perf_counter_ns()-wall;cpu=time.process_time_ns()-cpu
            if not np.array_equal(ref,result): raise ValueError(f'{m}: probability differs on repeat {i}')
            rows[m].append({'cpu_ns':cpu,'wall_ns':wall})
    # Within-repetition comparisons, all arms included, no cherry picking.
    med={m:statistics.median(r['cpu_ns'] for r in rows[m]) for m in methods}
    paired={m:[1-c['cpu_ns']/b['cpu_ns'] for c,b in zip(rows['lazy_factorized'],rows[m])] for m in methods if m!='lazy_factorized'}
    return dict(units=len(token),events=int((token>0).sum()),probability_mismatches=0,
                probability_sha256=hashlib.sha256(ref.astype('<f8').tobytes()).hexdigest(),
                work=work,cpu_median_ns=med,paired_savings_median={m:statistics.median(v) for m,v in paired.items()},
                paired_savings_min={m:min(v) for m,v in paired.items()},repeats=repeats,seed=seed,measurements=rows)


def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=Path,required=True);p.add_argument('--models',type=Path,required=True);p.add_argument('--role',choices=('tune','test'),required=True);p.add_argument('--repeats',type=int,default=16);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    freeze=json.loads((a.models/'hdfs-freeze.json').read_text());model_path=a.models/freeze['model'];model_hash=hashlib.sha256(model_path.read_bytes()).hexdigest()
    if model_hash!=freeze['sha256']: raise ValueError('model integrity')
    m=Observer(json.loads(model_path.read_text()))
    with np.load(a.data/'hdfs-key.npz') as key: ids=np.flatnonzero(key['role']=={'tune':1,'test':2}[a.role]);y=key['y'][ids]
    with np.load(a.data/'hdfs.npz') as f: token,times=f['token'][ids],f['time'][ids]
    with threadpool_limits(limits=1): row=benchmark(m,token,times,a.repeats,20261217)
    # Accuracy of the unchanged full decoder, separate from CPU equality.
    pred=m.vote(2,token,times);y=np.asarray(y,bool);row['fp']=int(np.sum(pred&~y));row['fn']=int(np.sum(~pred&y));row['positives']=int(y.sum());row['negatives']=int((~y).sum())
    result={'study':'R21-D6C','status':'DEVELOPMENT_REPLAY_NOT_FINAL_HOLDOUT','role':a.role,'model_sha256':model_hash,'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'result':row}
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps({**result,'result':{k:v for k,v in row.items() if k!='measurements'}},sort_keys=True),flush=True)

if __name__=='__main__': main()
