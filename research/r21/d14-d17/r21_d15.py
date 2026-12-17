"""D15: allocation of the authenticated evidence budget across cases.

All policies use the same live D14 acquisition, same Collector, grouping,
receipt authentication, exhaustive certificates, and hard application-payload
budget. The byte cap includes both OTLP legs and acquisition envelopes; not
TCP/IP framing or HTTP headers, and no hard CPU cap. Development only.
"""
from __future__ import annotations
import argparse, itertools, json, math, os, random, secrets, socket, statistics, subprocess, tempfile, threading, time
from pathlib import Path
import numpy as np
import r21_d14 as d

SEEDS={"train":202612171501,"test":202612171502,"drift":202612171503}
COUNTS={"train":800,"test":700,"drift":700}
BUDGETS=(22,32,42,52) # total application payload bytes per case
LAMBDAS=np.linspace(0,1,51)
METHODS=("mincost","greedy","index","dual")
FORWARD_RESERVE=256 # conservative per OTLP request allowance above ingress
MARGINAL_BYTES=26 # 4 request + 6 receipt + 8 base64 for each OTLP leg
PAYLOAD_OVERHEAD=[len(d.payload([b""]*k)) for k in range(5)]
def build_model(observations,profiles):
    L=len(LAMBDAS);N=len(d.STATES)
    V=np.zeros((L,3,N));R=np.zeros_like(V);C=np.zeros_like(V)
    A=np.full((L,3,N),-1,np.int8);immediate=np.zeros((3,N,4));idx=np.zeros((3,N))
    for p in range(3):
        data=observations[profiles==p]
        for i in reversed(range(N)):
            state=d.STATES[i]
            if d.CERT[i] in (0,1):V[:,p,i]=R[:,p,i]=1;continue
            if d.CERT[i]==-2 or all(state):continue
            keep=np.ones(len(data),bool)
            for s,v in enumerate(state):
                if v:keep&=data[:,s]==v
            for s,v in enumerate(state):
                if v:continue
                codes=np.arange(1,d.RADICES[s]);children=i+codes*d.STRIDES[s]
                counts=np.bincount(data[keep,s] if keep.any() else data[:,s],minlength=d.RADICES[s])[1:].astype(float)
                # If an unseen calibration state is visited, back off to
                # source marginal, excluding known contradictions only.
                if not keep.any():counts[d.CERT[children]==-2]=0
                if counts.sum()==0:counts=np.ones(len(codes))
                prob=counts/counts.sum()
                immediate[p,i,s]=float(((d.CERT[children]==0)|(d.CERT[children]==1))@prob)
                vv=V[:,p,children]@prob-LAMBDAS
                rr=R[:,p,children]@prob;cc=C[:,p,children]@prob+1
                better=(vv>V[:,p,i]+1e-12)|((np.abs(vv-V[:,p,i])<=1e-12)&(vv>1e-12)&
                      ((rr>R[:,p,i]+1e-12)|((np.abs(rr-R[:,p,i])<=1e-12)&(cc<C[:,p,i]))))
                V[better,p,i]=vv[better];R[better,p,i]=rr[better];C[better,p,i]=cc[better];A[better,p,i]=s
            good=np.flatnonzero(A[:,p,i]>=0)
            if len(good):idx[p,i]=LAMBDAS[good[-1]]+0.01
    index_action=np.full((3,N),-1,np.int8)
    for p in range(3):
        for i in range(N):
            good=np.flatnonzero(A[:,p,i]>=0)
            if len(good):index_action[p,i]=A[good[-1],p,i]
    return {"V":V,"R":R,"C":C,"A":A,"immediate":immediate,"index":idx,"index_action":index_action,
            "mincost":d.compile_policy(observations,profiles)}
def priorities(method,model,profiles,states,remaining):
    p=profiles;s=states;N=len(s)
    if method=="mincost":return model["mincost"][p,s],np.zeros(N)
    if method=="greedy":
        immediate=model["immediate"][p,s,:]
        action=immediate.argmax(axis=1).astype(np.int8);score=immediate.max(axis=1)
        action=np.where(score>0,action,model["mincost"][p,s])
        return action,score
    if method=="index":
        action=model["index_action"][p,s];score=model["index"][p,s]
        return action,score
    # Adaptive shadow price: choose the feasible policy with highest expected
    # remaining cert count. This reoptimizes after each actual acquisition
    # round using the *visible* states; no test outcomes/labels are accessed.
    target=max(0,(remaining-512)/MARGINAL_BYTES)
    costs=model["C"][:,p,s].sum(axis=1)
    rewards=model["R"][:,p,s].sum(axis=1)
    feasible=np.flatnonzero(costs<=target+1e-9)
    j=int(max(feasible,key=lambda i:(rewards[i],-costs[i]),default=len(LAMBDAS)-1))
    action=model["A"][j,p,s].copy()
    index=model["index"][p,s]
    score=np.where(action>=0,1+index,0.0)
    # A finite global budget can leave unused bytes under a fixed price.
    # Reinvest remaining bytes in the next admissible index-ranked action.
    fallback=model["index_action"][p,s]
    action=np.where(action>=0,action,fallback)
    score=np.where(score>0,score,index)
    return action,score

def projected_payload(counts):
    sizes=[53+6*k for k in counts if k]
    if not sizes:return 0
    req=sum(21+4*k for k in counts if k)
    # Exact content-length from schema, no dependence on secret/hidden facts.
    body_len=PAYLOAD_OVERHEAD[len(sizes)]+sum(4*((size+2)//3) for size in sizes)
    return req+sum(sizes)+2*body_len+FORWARD_RESERVE

def choose_queries(actions,score,tie,remaining):
    candidates=np.flatnonzero(actions>=0)
    if not len(candidates):return []
    order=candidates[np.lexsort((tie[candidates],-score[candidates]))]
    # Monotone upper-bound cost for prefixes; binary search exact feasible prefix.
    low=0;high=len(order)
    while low<high:
        mid=(low+high+1)//2
        counts=np.bincount(actions[order[:mid]],minlength=4)
        if projected_payload(counts)<=remaining:low=mid
        else:high=mid-1
    chosen=order[:low]
    return [(s,secrets.token_bytes(16),np.sort(chosen[actions[chosen]==s]))
            for s in range(4) if (actions[chosen]==s).any()]

def attempt(sources,profiles,model,method,cap,sink,rx,proc,tie):
    n=len(profiles);states=np.zeros(n,np.int16);spent=reads=rounds=0
    sink.reset();worker_start=sources.cpu();collector_start=d.proc_cpu(proc.pid);t=time.process_time_ns();w=time.perf_counter_ns()
    conn=d.http.client.HTTPConnection("127.0.0.1",rx,timeout=30)
    upper_violations=0
    try:
        # Fixed 4 sequential opportunities plus at most 4 budget-repacking
        # rounds. All policies share the same constraint and exact ledger.
        for _ in range(8):
            actions,score=priorities(method,model,profiles,states,cap-spent)
            q=choose_queries(actions,score,tie,cap-spent)
            if not q:break
            rounds+=1
            counts=[0]*4
            for s,nonce,ids in q:counts[s]=len(ids)
            promised=projected_payload(counts)
            receipts,requested=sources.acquire(q)
            body=d.payload(receipts);before=sink.bytes;old=len(sink.records)
            d.transmit(conn,body);received=sink.records[old:]
            if len(received)!=len(q) or sink.errors:raise ValueError("transport count/error")
            actual=requested+sum(map(len,receipts))+len(body)+sink.bytes-before
            spent+=actual;reads+=sum(counts)
            if actual>promised or spent>cap:
                upper_violations+=1;raise RuntimeError("payload upper bound violated")
            by_src={r[0]:r for r in received}
            if len(by_src)!=len(q):raise ValueError("duplicate source")
            for s,nonce,ids in q:d.state_change(states,ids,s,d.validate_receipt(by_src[s],s,nonce,ids,sources.keys[s]))
    finally:conn.close()
    decisions=np.where(d.CERT[states]<0,-1,d.CERT[states])
    source_cpu=sources.cpu()-worker_start;parent_cpu=time.process_time_ns()-t
    collector_cpu=d.proc_cpu(proc.pid)-collector_start
    return decisions,{"read_count":reads,"rounds":rounds,"budget_bytes":cap,"payload_bytes":spent,"budget_upper_bound_violations":upper_violations,
        "source_cpu_ns":source_cpu,"parent_cpu_ns":parent_cpu,"collector_cpu_ns":collector_cpu,
        "combined_cpu_ns":source_cpu+parent_cpu+collector_cpu,"wall_ns":time.perf_counter_ns()-w}

def calibrate(sources,profiles):
    t=time.process_time_ns();w=sources.cpu();ids=np.arange(len(profiles),dtype=np.intp)
    q=[(s,secrets.token_bytes(16),ids) for s in range(4)]
    receipts,req=sources.acquire(q)
    values=np.column_stack([d.validate_receipt(r,s,nonce,i,sources.keys[s]) for r,(s,nonce,i) in zip(receipts,q)])
    model=build_model(values,profiles)
    return model,{"parent_cpu_ns":time.process_time_ns()-t,"source_cpu_ns":sources.cpu()-w,
                  "request_bytes":req,"receipt_bytes":sum(map(len,receipts)),"input_sha256":d.digest(values.tobytes())}
def main():
    p=argparse.ArgumentParser();p.add_argument("--collector",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=8);p.add_argument("--small",action="store_true");a=p.parse_args()
    binary=a.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    counts=COUNTS if not a.small else {"train":100,"test":120,"drift":120}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1]
    result={"study":"R21-D15","status":"CONTROLLED_BUDGET_ALLOCATION_NOT_R21_QUALIFICATION","seeds":SEEDS,"counts":counts,
            "collector_binary_sha256":d.BINARY_SHA,"code_sha256":d.digest(Path(__file__).read_bytes()),
            "d14_sha256":d.digest(Path(d.__file__).read_bytes()),"repeats":a.repeats,"budgets_bytes_per_case":BUDGETS,"allocations":{}}
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d15-") as tmp:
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
                    try:model,result["calibration"]=calibrate(sources,data["train"][0])
                    finally:sources.close()
                    rng=random.Random(202612171504)
                    for role in ("test","drift"):
                        profiles,oracle,faults=data[role];sources=d.Sources(root/role,faults)
                        tie=np.random.default_rng(SEEDS[role]^0xCD15).permutation(len(oracle))
                        result["allocations"][role]={}
                        try:
                            for budget in BUDGETS:
                                cap=budget*len(oracle);runs=[];vectors={}
                                for repeat in range(a.repeats):
                                    order=list(METHODS);rng.shuffle(order);rows={}
                                    for method in order:
                                        dec,m=attempt(sources,profiles,model,method,cap,sink,rx,proc,tie)
                                        sc=d.score(dec,oracle)
                                        if sc["fp"] or sc["fn"]:raise RuntimeError("false certificate")
                                        if method in vectors and not np.array_equal(dec,vectors[method]):raise RuntimeError("unstable decisions")
                                        vectors[method]=dec
                                        rows[method]=m
                                    runs.append({"order":order,"arms":rows})
                                scores={m:d.score(v,oracle) for m,v in vectors.items()}
                                med={m:{k:statistics.median(r["arms"][m][k] for r in runs) for k in runs[0]["arms"][m]} for m in METHODS}
                                paired={}
                                for m in METHODS:
                                    if m=="dual":continue
                                    x=vectors["dual"]==oracle;y=vectors[m]==oracle
                                    paired[m]={"dual_only_correct":int((x&~y).sum()),"reference_only_correct":int((y&~x).sum()),
                                               "gain_pp":100*(float(x.mean())-float(y.mean()))}
                                result["allocations"][role][str(budget)]={"scores":scores,"median":med,"paired":paired,"blocks":runs}
                                print(role,budget,{m:(round(sc["correct_fraction"]*100,2),med[m]["payload_bytes"],round(med[m]["combined_cpu_ns"]/1e6,2)) for m,sc in scores.items()},flush=True)
                        finally:sources.close()
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
