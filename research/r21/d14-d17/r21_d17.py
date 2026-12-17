"""D17: preserve resources for multi-step positive certificates.
Same D14 live sources and D15 authenticated Collector byte-budget ledger.
Controlled development study, no final holdout or CPU deadline.
"""
from __future__ import annotations
import argparse, json, os, random, secrets, socket, statistics, subprocess, tempfile, threading, time
from pathlib import Path
import numpy as np
import r21_d14 as d
import r21_d15 as b

SEEDS={"train":202612171701,"test":202612171702,"drift":202612171703}
COUNTS={"train":1000,"test":700,"drift":700}
BUDGETS=(22,32,42,52)
METHODS=("round_index","neutral_cohort","risk_cohort","weighted_cohort")
WEIGHT=4.0
LAMBDAS=np.linspace(0,WEIGHT,81)
RESERVE=3*512
MAX_ROUNDS=16

def risk_model(obs,profiles,labels):
    base=b.build_model(obs,profiles);N=len(d.STATES);L=len(LAMBDAS)
    V=np.zeros((L,3,N));P=np.zeros_like(V);Q=np.zeros_like(V);C=np.zeros_like(V)
    A=np.full((L,3,N),-1,np.int8);risk=np.zeros((3,N))
    for p in range(3):
        data=obs[profiles==p];y=labels[profiles==p]
        prior=float(y.mean())
        for i in reversed(range(N)):
            state=d.STATES[i]
            if d.CERT[i] in (0,1):
                pos=float(d.CERT[i]==1);neg=1-pos
                V[:,p,i]=WEIGHT*pos+neg;P[:,p,i]=pos;Q[:,p,i]=neg;risk[p,i]=pos;continue
            if d.CERT[i]==-2:continue
            keep=np.ones(len(data),bool)
            for s,v in enumerate(state):
                if v:keep&=data[:,s]==v
            risk[p,i]=(float(y[keep].sum())+2*prior)/(int(keep.sum())+2)
            if all(state):continue
            for s,v in enumerate(state):
                if v:continue
                codes=np.arange(1,d.RADICES[s]);children=i+codes*d.STRIDES[s]
                counts=np.bincount(data[keep,s] if keep.any() else data[:,s],minlength=d.RADICES[s])[1:].astype(float)
                if not keep.any():counts[d.CERT[children]==-2]=0
                if counts.sum()==0:counts=np.ones(len(codes))
                prob=counts/counts.sum()
                value=V[:,p,children]@prob-LAMBDAS
                pos=P[:,p,children]@prob;neg=Q[:,p,children]@prob;cost=C[:,p,children]@prob+1
                better=(value>V[:,p,i]+1e-12)|((np.abs(value-V[:,p,i])<=1e-12)&(value>1e-12)&
                    ((pos>P[:,p,i]+1e-12)|((np.abs(pos-P[:,p,i])<=1e-12)&(cost<C[:,p,i]))))
                V[better,p,i]=value[better];P[better,p,i]=pos[better];Q[better,p,i]=neg[better];C[better,p,i]=cost[better];A[better,p,i]=s
    windex=np.zeros((3,N));wa=np.full((3,N),-1,np.int8)
    for p in range(3):
        for i in range(N):
            good=np.flatnonzero(A[:,p,i]>=0)
            if len(good):windex[p,i]=LAMBDAS[good[-1]]+0.025;wa[p,i]=A[good[-1],p,i]
    base.update({"risk":risk,"windex":windex,"wa":wa,"weighted_cost":C[0],
                 "weighted_value":WEIGHT*P[0]+Q[0]})
    return base

def allocation(method,model,profiles,states,tie,remaining):
    p=profiles;s=states
    if method=="round_index":
        return b.choose_queries(model["index_action"][p,s],model["index"][p,s],tie,remaining)
    if method=="weighted_cohort":
        actions=model["wa"][p,s].copy();score=model["windex"][p,s].copy()
        cost=np.maximum(1,model["weighted_cost"][p,s])
        # Preserve logical fallback when unseen calibration patterns leave
        # no empirical value, rather than forbid a possible certificate.
        actions=np.where(actions>=0,actions,model["mincost"][p,s])
    elif method=="neutral_cohort":
        actions=model["mincost"][p,s].copy();score=model["index"][p,s].copy()
        cost=np.maximum(1,model["C"][0,p,s])
    else:
        actions=model["mincost"][p,s].copy();score=model["risk"][p,s].copy()
        cost=np.maximum(1,model["C"][0,p,s])
    active=(s!=0)&(actions>=0)
    if active.any():
        actions=np.where(active,actions,-1)
        return b.choose_queries(actions,score,tie,remaining)
    # Reserve expected cost for completing a cohort instead of allocating
    # every case's first probe. Full cost is conditional on visible states
    # and frozen TRAIN, not on revealed evaluation labels or outcomes.
    eligible=np.flatnonzero((s==0)&(actions>=0))
    if not len(eligible):return []
    priority=score[eligible]/cost[eligible] if method=="risk_cohort" else score[eligible]
    ordered=eligible[np.lexsort((tie[eligible],-priority))]
    available=max(0,remaining-RESERVE)
    cumulative=np.cumsum(cost[ordered]*b.MARGINAL_BYTES)
    count=int(np.searchsorted(cumulative,available,side="right"))
    if count==0:
        # A final small remainder can still buy a complete one-step proof.
        count=1
    selected=ordered[:count];admit=np.full(len(s),-1,np.int8);admit[selected]=actions[selected]
    return b.choose_queries(admit,score,tie,remaining)

def attempt(sources,profiles,model,method,cap,sink,rx,proc,tie):
    n=len(profiles);states=np.zeros(n,np.int16);spent=reads=rounds=0
    sink.reset();worker_start=sources.cpu();collector_start=d.proc_cpu(proc.pid);t=time.process_time_ns();w=time.perf_counter_ns()
    conn=d.http.client.HTTPConnection("127.0.0.1",rx,timeout=30)
    try:
        for _ in range(MAX_ROUNDS):
            q=allocation(method,model,profiles,states,tie,cap-spent)
            if not q:break
            rounds+=1;counts=[0]*4
            for src,nonce,ids in q:counts[src]=len(ids)
            promised=b.projected_payload(counts)
            receipts,requested=sources.acquire(q)
            body=d.payload(receipts);before=sink.bytes;old=len(sink.records);d.transmit(conn,body);received=sink.records[old:]
            if len(received)!=len(q) or sink.errors:raise ValueError("transport count/error")
            actual=requested+sum(map(len,receipts))+len(body)+sink.bytes-before
            spent+=actual;reads+=sum(counts)
            if actual>promised or spent>cap:raise RuntimeError("payload upper bound")
            by_src={r[0]:r for r in received}
            if len(by_src)!=len(q):raise ValueError("duplicate source")
            for src,nonce,ids in q:d.state_change(states,ids,src,d.validate_receipt(by_src[src],src,nonce,ids,sources.keys[src]))
    finally:conn.close()
    decisions=np.where(d.CERT[states]<0,-1,d.CERT[states])
    source=sources.cpu()-worker_start;parent=time.process_time_ns()-t;collector=d.proc_cpu(proc.pid)-collector_start
    return decisions,{"read_count":reads,"rounds":rounds,"budget_bytes":cap,"payload_bytes":spent,"source_cpu_ns":source,
                      "parent_cpu_ns":parent,"collector_cpu_ns":collector,"combined_cpu_ns":source+parent+collector,"wall_ns":time.perf_counter_ns()-w}

def train(sources,profiles,labels):
    t=time.process_time_ns();w=sources.cpu();ids=np.arange(len(profiles),dtype=np.intp)
    q=[(s,secrets.token_bytes(16),ids) for s in range(4)]
    receipt,req=sources.acquire(q)
    obs=np.column_stack([d.validate_receipt(r,s,nonce,i,sources.keys[s]) for r,(s,nonce,i) in zip(receipt,q)])
    model=risk_model(obs,profiles,labels)
    return model,{"parent_cpu_ns":time.process_time_ns()-t,"source_cpu_ns":sources.cpu()-w,"request_bytes":req,"receipt_bytes":sum(map(len,receipt))}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--collector",type=Path,required=True);parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--repeats",type=int,default=8);parser.add_argument("--small",action="store_true");args=parser.parse_args()
    binary=args.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    counts=COUNTS if not args.small else {"train":100,"test":120,"drift":120}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1]
    result={"study":"R21-D17","status":"CONTROLLED_RISK_BUDGET_NOT_R21_QUALIFICATION","seeds":SEEDS,"counts":counts,
            "collector_binary_sha256":d.BINARY_SHA,"code_sha256":d.digest(Path(__file__).read_bytes()),"d14_sha256":d.digest(Path(d.__file__).read_bytes()),
            "d15_sha256":d.digest(Path(b.__file__).read_bytes()),"repeats":args.repeats,"budgets_bytes_per_case":BUDGETS,"weight":WEIGHT,"allocations":{}}
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d17-",dir="/dev/shm") as tmp:
            root=Path(tmp);conf=root/"config.yaml";conf.write_text(d.config(rx,tx))
            with (root/"collector.log").open("w+") as log:
                proc=subprocess.Popen([str(binary),"--config",str(conf)],stdout=log,stderr=log,env={**os.environ,"GOMAXPROCS":"1"})
                try:
                    for _ in range(200):
                        if proc.poll() is not None:log.seek(0);raise RuntimeError(log.read())
                        try:
                            with socket.create_connection(("127.0.0.1",rx),timeout=.1):break
                        except OSError:time.sleep(.05)
                    else:raise RuntimeError("Collector startup")
                    data={k:d.build_fixtures(root/k,n,SEEDS[k],k) for k,n in counts.items()}
                    sources=d.Sources(root/"train",data["train"][2])
                    try:model,result["calibration"]=train(sources,data["train"][0],data["train"][1])
                    finally:sources.close()
                    rng=random.Random(202612171704)
                    for role in ("test","drift"):
                        profiles,oracle,faults=data[role];sources=d.Sources(root/role,faults)
                        tie=np.random.default_rng(SEEDS[role]^0xCD17).permutation(len(oracle));result["allocations"][role]={}
                        try:
                            for budget in BUDGETS:
                                cap=budget*len(oracle);runs=[];vectors={}
                                for repeat in range(args.repeats):
                                    order=list(METHODS);rng.shuffle(order);rows={}
                                    for method in order:
                                        dec,m=attempt(sources,profiles,model,method,cap,sink,rx,proc,tie)
                                        sc=d.score(dec,oracle)
                                        if sc["fp"] or sc["fn"]:raise RuntimeError("false certificate")
                                        if method in vectors and not np.array_equal(dec,vectors[method]):raise RuntimeError("unstable decisions")
                                        vectors[method]=dec;rows[method]=m
                                    runs.append({"order":order,"arms":rows})
                                scores={m:d.score(v,oracle) for m,v in vectors.items()}
                                med={m:{k:statistics.median(r["arms"][m][k] for r in runs) for k in runs[0]["arms"][m]} for m in METHODS}
                                paired={}
                                for m in METHODS:
                                    if m=="weighted_cohort":continue
                                    x=vectors["weighted_cohort"]==oracle;y=vectors[m]==oracle
                                    paired[m]={"candidate_only_correct":int((x&~y).sum()),"reference_only_correct":int((y&~x).sum()),
                                               "gain_pp":100*(float(x.mean())-float(y.mean())),
                                               "sensitivity_gain_pp":100*(scores["weighted_cohort"]["sensitivity_including_abstention"]-scores[m]["sensitivity_including_abstention"])}
                                result["allocations"][role][str(budget)]={"scores":scores,"median":med,"paired":paired,"blocks":runs}
                                print(role,budget,{m:(round(sc["correct_fraction"]*100,2),round(sc["sensitivity_including_abstention"]*100,2),med[m]["payload_bytes"],round(med[m]["combined_cpu_ns"]/1e6,2)) for m,sc in scores.items()},flush=True)
                        finally:sources.close()
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    args.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
