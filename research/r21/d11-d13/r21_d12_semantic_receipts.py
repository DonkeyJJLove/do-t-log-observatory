"""D12: sound decision certificates from scope-bound joint policy receipts.

Controlled artifact transactions only; no real attack or user files. A separate
representation experiment, not the four-arm R21 qualification. Exact source
outcomes are trusted by construction; stale/missing proxy logs are not proof.
"""
from __future__ import annotations
import argparse, hashlib, itertools, json, random, statistics, tempfile, time
from functools import lru_cache
from pathlib import Path
import numpy as np
from controlled_transactions import corpus, oracle
from r21_d11 import summarize,strip,compare,SEEDS,COUNTS

SOURCE_IDS=(2,3,7) # exact generation match, effect, object continuity
COST=2
METHODS=("split_5","joint_5","joint_reference_5","split_full_6")

def h(data):return hashlib.sha256(data).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def validity(g,o):
    if g==0 or o==0:return 0
    if g==o==1:return 1
    return 2

def label(world,grouped):
    if grouped:v,e=world;return int(e==1 and v==0)
    g,e,o=world;return int(e==1 and (g==0 or o==0))

def cert(observed,grouped):
    """Missing/unknown=2 never represents absence, and never restricts worlds."""
    k=2 if grouped else 3
    possible={label(w,grouped) for w in itertools.product((0,1),repeat=k)
              if all(o==2 or o==w[j] for j,o in enumerate(observed))}
    return next(iter(possible)) if len(possible)==1 else "abstain"

def observation_vector(row,grouped,available):
    obs=[row[2][i] if available>>i&1 else 2 for i in SOURCE_IDS]
    if grouped:return (validity(obs[0],obs[2]),obs[1])
    return tuple(obs)

def allowed(row,grouped):
    avail=row[1]
    if grouped:return ((1 if avail&(1<<2|1<<7) else 0)|(2 if avail&(1<<3) else 0))
    return sum(1<<j for j,i in enumerate(SOURCE_IDS) if avail>>i&1)

def best_proof(training,profile,available,grouped,budget):
    """Optimal certificate-coverage tree on empirical training support.
    Only logic can certify a label; training chooses source order, not truth.
    Exact tie-break: maximize supported cert count, then minimize read cost.
    """
    raw_available=0
    if grouped:
        # The source record may contain one or both underlying configured
        # policy facts; training projection must match the exact raw mask.
        raw_available=available
        avail=((1 if available&(1<<2|1<<7) else 0)|(2 if available&(1<<3) else 0))
    else:
        raw_available=available
        avail=sum(1<<j for j,i in enumerate(SOURCE_IDS) if available>>i&1)
    x=np.array([observation_vector(r,grouped,raw_available) for r in training if r[0]==profile],dtype=np.int8)
    k=2 if grouped else 3
    @lru_cache(maxsize=None)
    def fallback(obs,unused,left):
        d=cert(obs,grouped)
        if d!="abstain":return ("decision",d)
        if left<COST or not unused:return ("decision","abstain")
        # No training mass can remove a logically possible certificate.
        for j in range(k):
            if unused>>j&1:
                branches=[]
                for o in (0,1,2):
                    new=list(obs);new[j]=o
                    branches.append(fallback(tuple(new),unused^(1<<j),left-COST))
                if any(t!=("decision","abstain") for t in branches):return ("probe",j,tuple(branches))
        return ("decision","abstain")
    @lru_cache(maxsize=None)
    def opt(obs,unused,left,indices):
        d=cert(obs,grouped)
        if d!="abstain":return len(indices),0,("decision",d)
        best=(0,0,("decision","abstain"))
        if left<COST or not unused:return best
        if not indices:return (0,0,fallback(obs,unused,left))
        selected=np.asarray(indices,dtype=np.intp)
        for j in range(k):
            if not unused>>j&1:continue
            correct=0;spent=COST*len(indices);branches=[]
            for o in (0,1,2):
                new=list(obs);new[j]=o
                ids=tuple(selected[x[selected,j]==o].tolist())
                c,s,t=opt(tuple(new),unused^(1<<j),left-COST,ids)
                correct+=c;spent+=s;branches.append(t)
            if (correct,-spent)>(best[0],-best[1]):best=(correct,spent,("probe",j,tuple(branches)))
        if best[2]==("decision","abstain"):
            # Preserve logically possible outcomes even if the calibration
            # sample happens not to contain them, no unsupported guess.
            return (0,0,fallback(obs,unused,left))
        return best
    return opt((2,)*k,avail,budget,tuple(range(len(x))))[2]

def scope_for(root):return h(str(root.resolve()).encode())
def write_record(path,scope,fields):
    rec={"scope":scope,"fields":fields}
    rec["sha256"]=h(canonical(rec))
    raw=canonical(rec)
    path.write_bytes(raw)
    return len(raw)
def receive(path,scope,fields):
    """Invalid/missing receipt is explicitly unknown; hash is identity/integrity,
    not an authentication signature or defense against a malicious producer."""
    try:
        raw=path.read_bytes();doc=json.loads(raw);digest=doc.pop("sha256")
        if doc["scope"]!=scope or digest!=h(canonical(doc)) or set(doc["fields"])!=set(fields):raise ValueError()
        result=tuple(doc["fields"][f] for f in fields)
        if not all(type(v)==int and v in (0,1,2) for v in result):raise ValueError()
        return result,len(raw)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return (2,)*len(fields),0

def capture(rows):
    costs={"shared_effect_ns":0,"split_policy_ns":0,"joint_policy_ns":0,
           "shared_effect_bytes":0,"split_policy_bytes":0,"joint_policy_bytes":0}
    for r in rows:
        root=r[4];scope=scope_for(root)
        # Derived from the same existing exact source outcomes, no label read.
        gen,effect,obj=observation_vector(r,False,r[1])
        t=time.process_time_ns();b=write_record(root/"effect-receipt",scope,{"effect":effect})
        costs["shared_effect_ns"]+=time.process_time_ns()-t;costs["shared_effect_bytes"]+=b
        t=time.process_time_ns()
        b=write_record(root/"generation-receipt",scope,{"gen":gen})+write_record(root/"object-receipt",scope,{"obj":obj})
        costs["split_policy_ns"]+=time.process_time_ns()-t;costs["split_policy_bytes"]+=b
        t=time.process_time_ns();b=write_record(root/"joint-receipt",scope,{"gen":gen,"obj":obj})
        costs["joint_policy_ns"]+=time.process_time_ns()-t;costs["joint_policy_bytes"]+=b
    return costs

def run_policy(plan,row,grouped,budget):
    root=row[4];scope=scope_for(root);seen=set();spent=reads=bytes_read=0
    while plan[0]=="probe":
        j=plan[1]
        if j in seen or not (allowed(row,grouped)>>j&1) or spent+COST>budget:
            return "abstain",reads,spent,bytes_read
        seen.add(j);spent+=COST;reads+=1
        if grouped and j==0:
            (g,o),n=receive(root/"joint-receipt",scope,("gen","obj"));v=validity(g,o)
        else:
            file,field=(("effect-receipt","effect") if j==1 else ("generation-receipt","gen") if j==0 else ("object-receipt","obj"))
            (v,),n=receive(root/file,scope,(field,))
        bytes_read+=n
        plan=plan[2][v]
    return plan[1],reads,spent,bytes_read

def evaluate(rows,training,method):
    grouped=method.startswith("joint");budget=6 if method=="split_full_6" else 5
    cache={};compile_ns=0
    # Strong comparator receives the same representation for joint_reference.
    # Compile identical optimal certificate policy independently on TRAIN.
    start=time.process_time_ns()
    for profile in range(3):
        for config in {sum((1<<SOURCE_IDS[j]) for j in range(3) if bit>>j&1) for bit in range(8)}:
            cache[(profile,config)]=best_proof(training,profile,config,grouped,budget)
    compile_ns=time.process_time_ns()-start
    dec=[];elapsed=[];reads=[];spent=[];size=0
    for row in rows:
        config=row[1]&sum(1<<i for i in SOURCE_IDS);t=time.process_time_ns()
        d,r,s,b=run_policy(cache[row[0],config],row,grouped,budget)
        elapsed.append(time.process_time_ns()-t);dec.append(d);reads.append(r);spent.append(s);size+=b
    out=summarize(rows,dec,elapsed,reads,spent)
    if out["fp"] or out["fn"]:raise RuntimeError("sound certificate contradicted controlled ground truth")
    out.update({"policy_compile_cpu_ns":compile_ns,"source_bytes_read":size,
                "source_total_reads":sum(reads),"source_total_cost":sum(spent)})
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--small",action="store_true");p.add_argument("--repeats",type=int,default=12);a=p.parse_args()
    counts=COUNTS if not a.small else {"train":600,"tune":80,"test":120,"drift":120}
    with tempfile.TemporaryDirectory(prefix="r21-d12-") as work:
        root=Path(work)
        data={role:corpus(root/role,n,SEEDS[role],"stress" if role=="drift" else "nominal") for role,n in counts.items()}
        result={"study":"R21-D12","status":"CONTROLLED_REPRESENTATION_EVIDENCE_NOT_R21_QUALIFICATION",
                "seeds":SEEDS,"counts":counts,"corpus_sha256":{role:h(json.dumps([r[:4] for r in rows],separators=(",",":")).encode()) for role,rows in data.items()},"capture":{},"allocations":{},"repeats":a.repeats,
                "assumption":"exact configured direct sources are true or unavailable; shared scope is checked; no malicious producer"}
        for role in ("tune","test","drift"):
            rows=data[role];result["capture"][role]=capture(rows)
            rng=random.Random(2026121712)
            blocks=[];out=None
            for _ in range(a.repeats):
                order=list(METHODS);rng.shuffle(order)
                trial={m:evaluate(rows,data["train"],m) for m in order}
                if out is None:out=trial
                if any(trial[m]["decisions"]!=out[m]["decisions"] for m in METHODS):raise RuntimeError("repeated decision differs")
                blocks.append({"order":order,"cpu_ns":{m:trial[m]["cpu_total_ns"] for m in METHODS},
                               "compile_ns":{m:trial[m]["policy_compile_cpu_ns"] for m in METHODS}})
            timing_pairs={}
            for m in METHODS:
                if m=="joint_5":continue
                vals=[1-b["cpu_ns"]["joint_5"]/b["cpu_ns"][m] for b in blocks]
                timing_pairs[m]={"median":statistics.median(vals),"min":min(vals),"positive_count":sum(v>0 for v in vals)}
            if out["joint_5"]["decisions"]!=out["joint_reference_5"]["decisions"]:raise RuntimeError("same input reference mismatch")
            if out["joint_5"]["decisions"]!=out["split_full_6"]["decisions"]:raise RuntimeError("full-information certificate mismatch")
            comparisons={m:compare(rows,out[m],out["joint_5"]) for m in METHODS if m!="joint_5"}
            result["allocations"][role]={"arms":{m:strip(r) for m,r in out.items()},"paired":comparisons,
                                             "cpu_paired_savings":timing_pairs,"timing_blocks":blocks}
            print(role,json.dumps({k:v for k,v in result["allocations"][role].items() if k!="timing_blocks"}),flush=True)
    result["code_sha256"]={f:h((Path(__file__).parent/f).read_bytes()) for f in ("r21_d12_semantic_receipts.py","controlled_transactions.py","r21_d11.py","joint_planner.py")}
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
