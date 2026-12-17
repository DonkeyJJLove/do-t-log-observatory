"""D13 two-route receipt reinvestment, controlled split-v-joint representation.
Both representations have the same direct witness fields, delivery failures,
scope, logical maximum receipt reads. Grouped reference has identical inputs.
"""
from __future__ import annotations
import argparse,itertools,json,random,statistics,tempfile,time
from pathlib import Path
from functools import lru_cache
import numpy as np
from controlled_redundant_transactions import corpus
from r21_d11 import summarize,strip,compare,SEEDS,COUNTS
from r21_d12_semantic_receipts import cert,scope_for,write_record,receive,h

PRIMARY=(2,3,7);BACKUP=(9,10,11)
FACTS=("gen","effect","obj")
SOURCE_FIELDS={f"p{j}":(j,) for j in range(3)}|{f"b{j}":(j,) for j in range(3)}|{"pair":(0,2)}
MODES={
    "split_primary_3":(("p0","p1","p2"),3),
    "split_reinvest_3":(("p0","p1","p2","b0","b1","b2"),3),
    "joint_primary_3":(("pair","p1"),3),
    "joint_reinvest_3":(("pair","p1","b0","b1","b2"),3),
    "joint_reference_3":(("pair","p1","b0","b1","b2"),3),
    "full_all_6":(("p0","p1","p2","b0","b1","b2"),6)
}
U=(2,2,2)
MASK=sum(1<<j for j in PRIMARY+BACKUP)

def merge(known,observed):
    if any(a!=2 and b!=2 and a!=b for a,b in zip(known,observed)):return None
    return tuple(b if a==2 else a for a,b in zip(known,observed))
def encode(x):return x[0]*9+x[1]*3+x[2]
def decoding(n):return (n//9,(n//3)%3,n%3)
def source_config(src,config):
    if src=="pair":return bool(config&(1<<PRIMARY[0]|1<<PRIMARY[2]))
    i=int(src[1]);return bool(config&(1<<(PRIMARY if src[0]=="p" else BACKUP)[i]))
def vector(row,src,config):
    x=[2,2,2]
    for j in SOURCE_FIELDS[src]:
        i=(BACKUP if src.startswith("b") else PRIMARY)[j]
        if config>>i&1:x[j]=row[2][i]
    return tuple(x)

def best_plan(training,profile,config,sources,budget):
    """Optimal certificate coverage on calibration support; no label model.
    Ties minimize expected receipt reads. Logical fallback preserves possible
    proof on outcomes unseen during calibration. Contradictions fail closed.
    """
    sources=tuple(s for s in sources if source_config(s,config))
    x=np.array([[encode(vector(r,s,config)) for s in sources] for r in training if r[0]==profile],dtype=np.int8)
    # Exact empirical mass, including correlations. Partition by possible
    # observed field tuples. Source outcome cannot directly give the label.
    possible={s:tuple(encode(tuple(v[SOURCE_FIELDS[s].index(j)] if j in SOURCE_FIELDS[s] else 2 for j in range(3)))
                      for v in itertools.product((0,1,2),repeat=len(SOURCE_FIELDS[s]))) for s in sources}
    @lru_cache(maxsize=None)
    def fallback(known,unused,left):
        d=cert(known,False)
        if d!="abstain":return ("decision",d)
        if not unused or left<=0:return ("decision","abstain")
        for j,s in enumerate(sources):
            if not unused>>j&1:continue
            children={}
            for o in possible[s]:
                merged=merge(known,decoding(o))
                children[o]=("decision","abstain") if merged is None else fallback(merged,unused^(1<<j),left-1)
            if any(t!=("decision","abstain") for t in children.values()):return ("probe",s,children)
        return ("decision","abstain")
    @lru_cache(maxsize=None)
    def opt(known,unused,left,ids):
        d=cert(known,False)
        if d!="abstain":return len(ids),0,("decision",d)
        if not unused or left<=0:return 0,0,("decision","abstain")
        if not ids:return 0,0,fallback(known,unused,left)
        best=(0,0,("decision","abstain"));selected=np.asarray(ids,dtype=np.intp)
        for j,s in enumerate(sources):
            if not unused>>j&1:continue
            total=0;spent=len(ids);children={}
            for o in possible[s]:
                merged=merge(known,decoding(o));subset=tuple(selected[x[selected,j]==o].tolist())
                if merged is None:c,n,t=0,0,("decision","abstain")
                else:c,n,t=opt(merged,unused^(1<<j),left-1,subset)
                total+=c;spent+=n;children[o]=t
            if (total,-spent)>(best[0],-best[1]):best=(total,spent,("probe",s,children))
        if best[2]==("decision","abstain"):return 0,0,fallback(known,unused,left)
        return best
    return opt(U,(1<<len(sources))-1,budget,tuple(range(len(x))))[2]

def capture(rows):
    tally={"common_bytes":0,"common_cpu_ns":0,"joint_bytes":0,"joint_cpu_ns":0}
    for r in rows:
        root=r[4];scope=scope_for(root);config=r[1]&MASK
        t=time.process_time_ns()
        for src in ("p0","p1","p2","b0","b1","b2"):
            v=vector(r,src,config)
            tally["common_bytes"]+=write_record(root/f"{src}-receipt",scope,{FACTS[j]:v[j] for j in SOURCE_FIELDS[src]})
        tally["common_cpu_ns"]+=time.process_time_ns()-t
        t=time.process_time_ns();v=vector(r,"pair",config)
        tally["joint_bytes"]+=write_record(root/"pair-receipt",scope,{"gen":v[0],"obj":v[2]})
        tally["joint_cpu_ns"]+=time.process_time_ns()-t
    return tally

def execute(plan,r,sources,budget):
    root=r[4];config=r[1]&MASK;scope=scope_for(root);seen=set();reads=bytes_read=0;known=U
    while plan[0]=="probe":
        src=plan[1]
        if src in seen or src not in sources or not source_config(src,config) or reads>=budget:return "abstain",reads,bytes_read
        seen.add(src);reads+=1
        fields=SOURCE_FIELDS[src]
        values,n=receive(root/f"{src}-receipt",scope,tuple(FACTS[j] for j in fields))
        bytes_read+=n
        outcome=[2,2,2]
        for j,v in zip(fields,values):outcome[j]=v
        known=merge(known,outcome)
        if known is None:return "abstain",reads,bytes_read
        plan=plan[2].get(encode(outcome),("decision","abstain"))
    d=plan[1]
    if d!="abstain" and d!=cert(known,False):raise RuntimeError("unjustified resolution")
    return d,reads,bytes_read

def compile_policies(training,mode):
    sources,budget=MODES[mode];cache={}
    # Precompile every possible raw source configuration independently of
    # evaluation outcomes (64 configurations, three profiles).
    t=time.process_time_ns()
    full=PRIMARY+BACKUP
    for p in range(3):
        for bits in range(64):
            config=sum(1<<j for i,j in enumerate(full) if bits>>i&1)
            cache[p,config]=best_plan(training,p,config,sources,budget)
    return cache,time.process_time_ns()-t

def evaluate(rows,mode,cache):
    sources,budget=MODES[mode]
    dec=[];elapsed=[];reads=[];total_bytes=0
    for r in rows:
        t=time.process_time_ns();d,n,b=execute(cache[r[0],r[1]&MASK],r,sources,budget)
        elapsed.append(time.process_time_ns()-t);dec.append(d);reads.append(n);total_bytes+=b
    result=summarize(rows,dec,elapsed,reads,reads)
    if result["fp"] or result["fn"]:raise RuntimeError("certificate contradicts controlled state")
    result.update({"source_total_reads":sum(reads),"source_bytes_read":total_bytes})
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True)
    p.add_argument("--small",action="store_true");a=p.parse_args()
    counts=COUNTS if not a.small else {"train":600,"tune":80,"test":120,"drift":120}
    with tempfile.TemporaryDirectory(prefix="r21-d13-") as work:
        root=Path(work)
        data={role:corpus(root/role,n,SEEDS[role],"stress" if role=="drift" else "nominal") for role,n in counts.items()}
        result={"study":"R21-D13","status":"CONTROLLED_REINVESTMENT_REPRESENTATION_NOT_R21_QUALIFICATION",
                "seeds":SEEDS,"counts":counts,"corpus_sha256":{role:h(json.dumps([r[:4] for r in rows],separators=(",",":")).encode()) for role,rows in data.items()},
                "modes":MODES,"capture":{},"allocations":{},"compile_cpu_ns":{}}
        policies={}
        for m in MODES:
            policies[m],result["compile_cpu_ns"][m]=compile_policies(data["train"],m)
        for role in ("tune","test","drift"):
            rows=data[role];result["capture"][role]=capture(rows)
            out={m:evaluate(rows,m,policies[m]) for m in MODES}
            if out["joint_reinvest_3"]["decisions"]!=out["joint_reference_3"]["decisions"]:raise RuntimeError("same input differs")
            upper=out["full_all_6"]["decisions"]
            for m,r in out.items():
                if any(v!=u for v,u in zip(r["decisions"],upper) if v!=-1):raise RuntimeError("full certificate not conserved")
            paired={m:compare(rows,r,out["joint_reinvest_3"]) for m,r in out.items() if m!="joint_reinvest_3"}
            result["allocations"][role]={"arms":{m:strip(r) for m,r in out.items()},"paired":paired}
            print(role,json.dumps(result["allocations"][role]),flush=True)
    result["code_sha256"]={f:h((Path(__file__).parent/f).read_bytes()) for f in ("r21_d13_reinvestment.py","controlled_redundant_transactions.py","r21_d12_semantic_receipts.py","r21_d11.py","joint_planner.py")}
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
