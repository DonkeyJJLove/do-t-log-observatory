"""R21-D11 controlled transaction evidence and joint planner (development only)."""
from __future__ import annotations
import argparse, hashlib, json, random, statistics, tempfile, time
from pathlib import Path
import numpy as np
from joint_planner import JointModel,PlanningTimeout,ReusablePlanner,QuotientPlanner
from controlled_transactions import corpus,execute,K,COSTS,NAMES

ENGINES=("grouped_numpy","bitplane")
CAPS_MS=(0.25,0.5,1.,2.,5.)
READ_CAP=5
ABSTAIN_LOSS=10
SEEDS={"train":2026121701,"tune":2026121702,"test":2026121703,"drift":2026121704}
COUNTS={"train":1800,"tune":400,"test":600,"drift":600}

def digest(s):return hashlib.sha256(s).hexdigest()

def compile_models(rows,engine):
    t=time.process_time_ns()
    models={}
    for profile in range(3):
        data=[row for row in rows if row[0]==profile]
        models[profile]=JointModel([r[2] for r in data],[r[3] for r in data],engine)
    return models,time.process_time_ns()-t

def key(row,budget):return (row[0],row[1],budget)
def reusable(models,quotient=False):
    cls=QuotientPlanner if quotient else ReusablePlanner
    return {p:cls(m,costs=COSTS,allowed_error_pct=ABSTAIN_LOSS,probe_price=1,loss_scale=int(m.weights.sum())*READ_CAP+1) for p,m in models.items()}
def solve(models,k,deadline=None):
    p,available,budget=k
    m=models[p]
    if isinstance(m,ReusablePlanner):return m.solve(available,budget,deadline_ns=deadline)
    return m.solve(available=available,budget=budget,costs=list(COSTS),
                   allowed_error_pct=ABSTAIN_LOSS,probe_price=1,loss_scale=int(m.weights.sum())*READ_CAP+1,deadline_ns=deadline)

def summarize(rows,decisions,elapsed,reads,spent,overruns=0,cache_hits=0,planning_timeouts=0):
    y=np.array([r[3] for r in rows])
    x=np.array([-1 if v=="abstain" else v for v in decisions])
    p=int(y.sum());n=len(y)-p
    tp=int(((x==1)&(y==1)).sum());tn=int(((x==0)&(y==0)).sum())
    fp=int(((x==1)&(y==0)).sum());fn=int(((x==0)&(y==1)).sum())
    ap=int(((x==-1)&(y==1)).sum());an=int(((x==-1)&(y==0)).sum())
    return {"n":len(y),"tp":tp,"tn":tn,"fp":fp,"fn":fn,"abstain_positive":ap,"abstain_negative":an,
            "correct_resolution_share":(tp+tn)/len(y),"fpr":fp/n,"fnr":fn/p,
            "sensitivity_including_abstention":tp/p,"unresolved_positive_share":(fn+ap)/p,
            "cpu_total_ns":sum(elapsed),"cpu_median_ns":statistics.median(elapsed),
            "cpu_p99_ns":float(np.quantile(elapsed,.99)),"mean_source_reads":statistics.mean(reads),
            "mean_source_cost":statistics.mean(spent),"overruns":overruns,"cache_hits":cache_hits,
            "planning_timeouts":planning_timeouts,"decisions":x.tolist()}

def online(rows,models,read_cap,cap_ms=None,cache=None,progressive=True):
    """Same cache contract, same hard logical read cap, measured CPU deadline."""
    if cache is None:cache={}
    decisions=[];elapsed=[];reads=[];spent=[];over=hits=timeouts=0
    for row in rows:
        t=time.process_time_ns()
        deadline=None if cap_ms is None else t+int(cap_ms*1e6)
        k=key(row,read_cap);plan=("decision","abstain")
        if k in cache:
            plan=cache[k]["plan"];hits+=1
        elif cap_ms is None or not progressive:
            try:
                sol=solve(models,k,deadline);cache[k]=sol;plan=sol["plan"]
            except PlanningTimeout:timeouts+=1
        else:
            # Both engines use identical anytime strategy. Retain the last
            # complete policy and stop planning 100 us before measured CPU cap.
            # No partial decision tree is ever returned.
            # Start with largest cached completed depth, if any.
            depths=[b for b in range(1,read_cap+1) if key(row,b) in cache]
            start=max(depths,default=0)
            if start:plan=cache[key(row,start)]["plan"]
            for b in range(start+1,read_cap+1):
                try:
                    if time.process_time_ns()>=deadline-100000:raise PlanningTimeout()
                    sol=solve(models,key(row,b),deadline-100000)
                    cache[key(row,b)]=sol;plan=sol["plan"]
                except PlanningTimeout:timeouts+=1;break
        d,r,s=execute(plan,row[4],row[1],read_cap,deadline_ns=deadline)
        cpu=time.process_time_ns()-t
        if deadline is not None and cpu>int(cap_ms*1e6):
            over+=1;d="abstain"
        decisions.append(d);elapsed.append(cpu);reads.append(r);spent.append(s)
    result=summarize(rows,decisions,elapsed,reads,spent,over,hits,timeouts)
    result["cached_policies"]=len(cache)
    return result

def policy_benchmark(models,keys,repeats):
    keys=sorted(set(keys));rng=random.Random(20261217);timings=[]
    expected={}
    for k in keys:
        a,b=[solve(models[e],k) for e in ENGINES]
        if a!=b:raise RuntimeError("joint decision-policy mismatch")
        expected[k]={f:a[f] for f in ("value","plan")}
    methods=("grouped_numpy_cold","bitplane_cold","grouped_numpy_reuse","bitplane_reuse","grouped_numpy_quotient","bitplane_quotient")
    def run(m):
        e,mode=m.rsplit("_",1);source=models[e] if mode=="cold" else reusable(models[e],mode=="quotient")
        return [{f:r[f] for f in ("value","plan")} for r in [solve(source,k) for k in keys]]
    for repeat in range(repeats):
        order=list(methods);rng.shuffle(order);row={}
        for m in order:
            t=time.process_time_ns();results=run(m);row[m]=time.process_time_ns()-t
            if any(r!=expected[k] for r,k in zip(results,keys)):raise RuntimeError("repeat mismatch")
        timings.append(row)
    paired={}
    for m in methods[:-1]:
        savings=[1-r["bitplane_quotient"]/r[m] for r in timings]
        paired[m]={"median":statistics.median(savings),"min":min(savings),"positive_blocks":sum(v>0 for v in savings)}
    return {"unique_policy_keys":len(keys),"exact_policy_mismatches":0,
            "median_cpu_ns":{m:statistics.median(r[m] for r in timings) for m in methods},
            "paired_savings":paired,"repeats":repeats,"timings":timings}

def compare(rows,a,b):
    ca=np.array(a["decisions"])==np.array([r[3] for r in rows])
    cb=np.array(b["decisions"])==np.array([r[3] for r in rows])
    return {"gain_pp":100*(float(cb.mean())-float(ca.mean())),"candidate_only_correct":int((cb&~ca).sum()),
            "baseline_only_correct":int((ca&~cb).sum())}

def strip(r):return {k:v for k,v in r.items() if k!="decisions"}

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=12);p.add_argument("--small",action="store_true");a=p.parse_args()
    counts=COUNTS if not a.small else {"train":600,"tune":80,"test":120,"drift":120}
    with tempfile.TemporaryDirectory(prefix="r21-d11-") as work:
        root=Path(work)
        data={role:corpus(root/role,n,SEEDS[role],"stress" if role=="drift" else "nominal") for role,n in counts.items()}
        corpus_digests={role:digest(json.dumps([r[:4] for r in rows],separators=(",",":")).encode()) for role,rows in data.items()}
        compiled={};compile_ns={}
        for e in ENGINES:compiled[e],compile_ns[e]=compile_models(data["train"],e)
        # TUNE keys already observed. No test availability keys used to warm a cache.
        benchmark=policy_benchmark(compiled,[key(r,READ_CAP) for r in data["tune"]],a.repeats)
        print("BENCHMARK",json.dumps({k:v for k,v in benchmark.items() if k!="timings"}),flush=True)
        # Precompute all possible availability masks from TRAIN; strong upper
        # comparator in stationary deployment. No test outcomes/keys required.
        precompute_ns={};precomp={}
        for e in ENGINES:
            start=time.process_time_ns();m=reusable(compiled[e],True);plans={}
            for profile in range(3):
                for mask in range(1<<K):
                    k=(profile,mask,READ_CAP);plans[k]=solve(m,k)
            precompute_ns[e]=time.process_time_ns()-start;precomp[e]=plans
        if precomp[ENGINES[0]]!=precomp[ENGINES[1]]:raise RuntimeError("precompiled policies differ")
        precomputed=precomp["bitplane"]
        result={"study":"R21-D11","status":"CONTROLLED_DEVELOPMENT_NOT_R21_QUALIFICATION",
                "seeds":SEEDS,"counts":counts,"corpus_sha256":corpus_digests,"source_names":NAMES,
                "costs":COSTS,"read_cap":READ_CAP,"abstention_loss_pct":ABSTAIN_LOSS,"objective":"lexicographic empirical classification/abstention loss then expected source cost","caps_ms":CAPS_MS,
                "calibration_patterns":{str(k):v.n for k,v in compiled["bitplane"].items()},
                "compile_cpu_ns":compile_ns,"benchmark":benchmark,"precomputed_policies":len(precomputed),
                "precompute_cpu_ns":precompute_ns,"allocations":{}}
        for role in ("tune","test","drift"):
            rows=data[role];out={}
            # Same full-budget optimum, with no deadline, for both exact engines.
            full={e:online(rows,reusable(compiled[e],True),READ_CAP) for e in ENGINES}
            if full[ENGINES[0]]["decisions"]!=full[ENGINES[1]]["decisions"]:raise RuntimeError("outcome mismatch")
            cached=online(rows,compiled["bitplane"],READ_CAP,cache=precomputed.copy())
            if cached["decisions"]!=full["bitplane"]["decisions"]:raise RuntimeError("precompute mismatch")
            out["full"]={e:strip(r) for e,r in full.items()};out["precomputed_exact"]=strip(cached)
            frontier=[]
            for cap in CAPS_MS:
                # Fresh cache per arm and cap, same ability to retain complete
                # policies across sessions. Randomized arm order, fixed seed.
                order=list(ENGINES);random.Random(391+int(cap*1000)).shuffle(order)
                online_results={e:online(rows,reusable(compiled[e],True),READ_CAP,cap_ms=cap) for e in order}
                # Strong stationary comparator uses cached exact full horizon
                # from TRAIN only. Includes real per-case source/read deadline.
                pref=online(rows,compiled["bitplane"],READ_CAP,cap_ms=cap,cache=precomputed.copy())
                cand=online_results["bitplane"];base=online_results["grouped_numpy"]
                frontier.append({"cap_ms":cap,"arms":{e:strip(v) for e,v in online_results.items()},
                                 "precomputed_exact":strip(pref),"vs_online_grouped":compare(rows,base,cand),
                                 "vs_precomputed":compare(rows,pref,cand)})
            out["frontier"]=frontier;result["allocations"][role]=out
            print(role,json.dumps({"full":out["full"],"frontier":[{"cap_ms":f["cap_ms"],"online_gain":f["vs_online_grouped"],"cached_gain":f["vs_precomputed"],"correct":{e:r["correct_resolution_share"] for e,r in f["arms"].items()},"overruns":{e:r["overruns"] for e,r in f["arms"].items()}} for f in frontier]}),flush=True)
    result["code_sha256"]={f:digest((Path(__file__).parent/f).read_bytes()) for f in ("r21_d11.py","joint_planner.py","controlled_transactions.py")}
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
