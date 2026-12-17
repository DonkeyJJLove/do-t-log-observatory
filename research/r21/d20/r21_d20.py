"""D20: hard per-session additional readback byte caps, coalesced receipts.
Controlled exclusive-write boundary. Not full resource-matched R21 evidence.
"""
from __future__ import annotations
import argparse, json, os, random, secrets, socket, statistics, subprocess, tempfile, threading, time
from pathlib import Path
import numpy as np
import r21_d14 as d
import r21_d19 as p

SEEDS={"nominal":202612172001,"drift":202612172002}
CAPS=(32768,131072)
ARMS=("readback_direct","readback_collector","inline_serial_collector","inline_coalesced_collector","inline_grouped_reference","inline_coalesced_direct")
def capped_readback(root,i,cap):
    # fstat uses the opened descriptors, not a path lookup. No concurrency in
    # fixture. Equal size does not establish equality. Read every byte or
    # obtain an exact difference, otherwise abstain.
    used=ops=0
    with (root/f"before-{i}").open("rb",buffering=0) as a,(root/f"live-{i}").open("rb",buffering=0) as b:
        na,nb=os.fstat(a.fileno()).st_size,os.fstat(b.fileno()).st_size
        if na!=nb:return 1,used,ops,2
        left=na
        while left:
            n=min(p.CHUNK,left,(cap-used)//2)
            if n==0:return 2,used,ops,2
            x,y=a.read(n),b.read(n);used+=len(x)+len(y);ops+=2
            if len(x)!=n or len(y)!=n:raise OSError("unexpected EOF")
            if x!=y:return 1,used,ops,2
            left-=n
        return 0,used,ops,2
def exchange(conn,sink,queries,keys):
    active=[(s,ids,vals,secrets.token_bytes(16)) for s,ids,vals in queries if ids]
    if not active:return {},0,0
    rs=[d.make_receipt(s,nonce,ids,[(int(x),2) for x in vals],keys[s]) for s,ids,vals,nonce in active]
    body=d.payload(rs);old=len(sink.records);before=sink.bytes
    d.transmit(conn,body);received=sink.records[old:]
    if len(received)!=len(active) or sink.errors:raise ValueError("receipt count/error")
    by={r[0]:r for r in received}
    if set(by)!={s for s,*_ in active}:raise ValueError("sources")
    values={}
    for s,ids,vals,nonce in active:
        v=d.validate_receipt(by[s],s,nonce,np.asarray(ids),keys[s])-1
        values[s]=dict(zip(ids,v))
    return values,len(body),sink.bytes-before

def run(root,cases,cap,arm,sink,rx,tx,proc):
    p.reset(root,cases);sink.reset();n=len(cases)
    inline=arm.startswith("inline");serial=arm=="inline_serial_collector";grouped=arm=="inline_grouped_reference"
    collector=arm.endswith("collector") or grouped;transport=collector or arm=="inline_coalesced_direct"
    keys={1:secrets.token_bytes(32),3:secrets.token_bytes(32)}
    c=d.proc_cpu(proc.pid);t=time.process_time_ns();w=time.perf_counter_ns()
    totals={k:0 for k in ("actor_reads","actor_writes","actor_read_ops","actor_write_ops","actor_meta_ops","authority_bytes","authority_reads",
                            "effect_bytes","effect_read_ops","fstat_ops","inline_proofs","fallbacks","ingress","forward","transmissions")}
    per_case_bytes=np.zeros(n,np.int64);dec=np.zeros(n,np.int8);lat=[]
    conn=d.http.client.HTTPConnection("127.0.0.1",rx if collector else tx,timeout=30) if transport else None
    def rb(i):
        e,b,o,f=capped_readback(root,i,cap);totals["effect_bytes"]+=b;totals["effect_read_ops"]+=o;totals["fstat_ops"]+=f;per_case_bytes[i]+=b;return e
    def deliver(q):
        v,a,b=exchange(conn,sink,q,keys);totals["ingress"]+=a;totals["forward"]+=b if collector else 0;totals["transmissions"]+=int(bool(a));return v
    try:
        for start in range(0,n,p.BATCH):
            mark=time.perf_counter_ns();ids=list(range(start,min(start+p.BATCH,n)));wrong=[]
            for i in ids:
                mismatch,b=p.authority(root,i);totals["authority_bytes"]+=b;totals["authority_reads"]+=2
                if mismatch:wrong.append(i)
            needed=set(wrong);origin={}
            for i in ids:
                action,offset,loss=cases[i];obs=inline and i in needed
                e,counts=p.operate(root,i,action,offset,obs)
                for k,v in zip(("actor_reads","actor_writes","actor_read_ops","actor_write_ops","actor_meta_ops"),counts):totals[k]+=v
                if obs:origin[i]=2 if loss else e
            if not wrong:continue
            if not inline:
                effect=[rb(i) for i in wrong]
                if transport:
                    v=deliver([(3,wrong,effect)])[3];effect=[v[i] for i in wrong]
                for i,e in zip(wrong,effect):dec[i]=e if e<2 else -1
            else:
                if serial:
                    a=deliver([(1,wrong,[origin[i] for i in wrong])])[1]
                    pending=[i for i in wrong if a[i]==2]
                    b=deliver([(3,pending,[rb(i) for i in pending])]).get(3,{})
                else:
                    # Missing evidence is a known source-side omission in this
                    # model. Request independent readback before transmission.
                    pending=[i for i in wrong if origin[i]==2]
                    v=deliver([(1,wrong,[origin[i] for i in wrong]),(3,pending,[rb(i) for i in pending])])
                    a,b=v[1],v.get(3,{})
                totals["inline_proofs"]+=len(wrong)-len(pending);totals["fallbacks"]+=len(pending)
                if grouped:
                    known=np.asarray([i for i in wrong if i not in b],dtype=np.intp)
                    if len(known):dec[known]=[a[int(i)] for i in known]
                    for i,e in b.items():dec[i]=e if e<2 else -1
                else:
                    for i in wrong:
                        e=a[i] if a[i]!=2 else b[i];dec[i]=e if e<2 else -1
            lat.append(time.perf_counter_ns()-mark)
    finally:
        if conn:conn.close()
    wall=time.perf_counter_ns()-w;parent=time.process_time_ns()-t;collector_cpu=d.proc_cpu(proc.pid)-c if collector else 0
    truth=p.oracle(root,n)
    if np.any((dec>=0)&(dec!=truth)) or (per_case_bytes>cap).any():raise RuntimeError("incorrect issued evidence or cap violation")
    totals.update({"combined_cpu_ns":parent+collector_cpu,"parent_cpu_ns":parent,"collector_cpu_ns":collector_cpu,"wall_ns":wall,
                   "max_per_session_effect_bytes":int(per_case_bytes.max()),"actor_and_observer_read_bytes":totals["actor_reads"]+totals["authority_bytes"]+totals["effect_bytes"],
                   "cohort_p99_ns":float(np.quantile(lat,.99)) if lat else 0})
    return dec,truth,totals

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--collector",type=Path,required=True);parser.add_argument("--out",type=Path,required=True);parser.add_argument("--n",type=int,default=800);parser.add_argument("--repeats",type=int,default=8);a=parser.parse_args()
    binary=a.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    result={"study":"R21-D20","status":"CONTROLLED_BYTE_CAP_NOT_FULL_R21_BUDGET","seeds":SEEDS,"n":a.n,"repeats":a.repeats,"caps":CAPS,"collector_sha256":d.BINARY_SHA,"source_sha256":d.digest(Path(__file__).read_bytes()),"d19_sha256":d.digest(Path(p.__file__).read_bytes()),"allocations":{}}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1];rng=random.Random(202612172003)
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d20-",dir="/dev/shm") as tmp:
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
                    for role in SEEDS:
                        sub=root/role;cases=p.fixture(sub,a.n,SEEDS[role],role=="drift")
                        result["allocations"][role]={}
                        for cap in CAPS:
                            expected={};blocks=[];truth=None
                            for arm in ARMS:expected[arm],truth,_=run(sub,cases,cap,arm,sink,rx,tx,proc)
                            for repeat in range(a.repeats):
                                order=list(ARMS);rng.shuffle(order);rows={}
                                for arm in order:
                                    dec,y,rows[arm]=run(sub,cases,cap,arm,sink,rx,tx,proc)
                                    if not np.array_equal(dec,expected[arm]) or not np.array_equal(y,truth):raise RuntimeError("unstable")
                                blocks.append({"order":order,"arms":rows})
                                print(role,cap,repeat,{arm:round(v["combined_cpu_ns"]/1e6,2) for arm,v in rows.items()},flush=True)
                            cand="inline_coalesced_collector";pairs={}
                            for ref in ARMS:
                                if ref==cand:continue
                                x=expected[cand]==truth;y=expected[ref]==truth
                                pairs[ref]={"candidate_only_correct":int((x&~y).sum()),"reference_only_correct":int((y&~x).sum()),"gain_pp":100*float(x.mean()-y.mean())}
                                for metric in ("combined_cpu_ns","wall_ns","actor_and_observer_read_bytes","ingress"):
                                    v=[1-b["arms"][cand][metric]/b["arms"][ref][metric] for b in blocks if b["arms"][ref][metric]]
                                    pairs[ref][metric]={"median":statistics.median(v),"minimum":min(v),"wins":sum(x>0 for x in v),"n":len(v)} if v else None
                            result["allocations"][role][str(cap)]={"scores":{arm:d.score(dec,truth) for arm,dec in expected.items()},
                                "medians":{arm:{k:statistics.median(b["arms"][arm][k] for b in blocks) for k in blocks[0]["arms"][arm]} for arm in ARMS},"paired":pairs,"blocks":blocks}
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:{cap:{"scores":v["scores"],"pairs":v["paired"]} for cap,v in x.items()} for k,x in result["allocations"].items()}))
if __name__=="__main__":main()
