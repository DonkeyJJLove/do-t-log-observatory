"""D19: exact net-effect receipts at a closed write boundary.
Actual local scratch I/O, no attack or production instrumentation. Development.
The transaction actor is trusted/exclusive in this experiment, not an independent
security observer. An authenticated receipt cannot establish that assumption.
"""
from __future__ import annotations
import argparse, hashlib, json, os, random, secrets, socket, statistics, subprocess, tempfile, threading, time
from pathlib import Path
import numpy as np
import r21_d14 as d

SEEDS={"nominal":202612171901,"drift":202612171902}
ARMS=("hash_direct","exact_direct","chunk_direct","chunk_collector","inline_direct","inline_all_collector","inline_selective_collector","inline_grouped_reference")
BATCH=100
SIZES=(4096,65536,262144)
CHUNK=16384
def fixture(root,n,seed,drift):
    rng=random.Random(seed); root.mkdir(); cases=[]
    for i in range(n):
        size=rng.choice(SIZES)
        before=rng.randbytes(size)
        (root/f"before-{i}").write_bytes(before);(root/f"live-{i}").write_bytes(before)
        g=rng.randrange(10000);o=rng.randrange(2)
        mismatch=rng.random()<(.54 if drift else .42)
        (root/f"authority-{i}").write_bytes(d.policy_bytes(g,o))
        (root/f"request-{i}").write_bytes(d.policy_bytes(g+int(mismatch),o))
        action=rng.choices(["noop","metadata","rewrite","write","replace","restore","resize"],weights=([12,5,8,25,20,20,10] if drift else [20,10,15,20,15,15,5]))[0]
        offset=rng.randrange(size)
        loss=rng.random()<(.20 if drift else .04)
        cases.append((action,offset,loss))
    return cases
def reset(root,cases):
    for i in range(len(cases)):
        (root/f"live-{i}").write_bytes((root/f"before-{i}").read_bytes())
        (root/f"live-{i}").chmod(0o600)
def authority(root,i):
    a=(root/f"authority-{i}").read_bytes();b=(root/f"request-{i}").read_bytes()
    return a!=b,len(a)+len(b)
def write_exact(path,raw):
    with path.open("wb") as f:
        n=f.write(raw)
        if n!=len(raw):raise OSError("short write")
def operate(root,i,action,offset,observe):
    """The actor already reads the original bytes to make a local edit.
    Observe compares actual supplied write bytes only after a successful operation.
    Exclusive writer, settled boundary, normal successful filesystem operation
    required; no claimed guarantee for bypass, concurrent write or partial failure.
    """
    live=root/f"live-{i}"; reads=writes=rops=wops=meta=0
    effect=None
    if action=="noop":
        if observe:effect=0
    elif action=="metadata":
        live.chmod(0o640);meta=1
        if observe:effect=0
    else:
        original=live.read_bytes();reads=len(original);rops=1
        new=original[:offset]+bytes([original[offset]^1])+original[offset+1:]
        if action=="rewrite":new=original
        elif action=="resize":new=original+b"x"
        if action=="replace":
            path=root/f"replace-{i}";write_exact(path,new);os.replace(path,live);meta=1
        else:write_exact(live,new)
        writes=len(new);wops=1
        if action=="restore":
            write_exact(live,original);writes+=len(original);wops+=1;new=original
        if observe:effect=int(original!=new)
    return effect,(reads,writes,rops,wops,meta)
def readback(root,i,method):
    a=root/f"before-{i}";b=root/f"live-{i}"
    if method=="chunk":
        reads=ops=0
        with a.open("rb",buffering=0) as fa,b.open("rb",buffering=0) as fb:
            while True:
                x,y=fa.read(CHUNK),fb.read(CHUNK);reads+=len(x)+len(y);ops+=2
                if x!=y:return 1,reads,ops
                if not x:return 0,reads,ops
    x,y=a.read_bytes(),b.read_bytes()
    if method=="hash":effect=hashlib.sha256(x).digest()!=hashlib.sha256(y).digest()
    elif method=="exact":effect=x!=y
    else:raise ValueError(method)
    return int(effect),len(x)+len(y),2
def oracle(root,n):
    # independent computation on settled actual bytes, outside measured arm.
    return np.array([int((root/f"before-{i}").read_bytes()!=(root/f"live-{i}").read_bytes()
                         and (root/f"authority-{i}").read_bytes()!=(root/f"request-{i}").read_bytes()) for i in range(n)],dtype=np.int8)
def exchange(conn,sink,ids,values,key):
    if not ids:return np.array([],np.int8),0,0
    nonce=secrets.token_bytes(16);raw=d.make_receipt(1,nonce,ids,[(int(x),2) for x in values],key)
    payload=d.payload([raw]);before=sink.bytes;old=len(sink.records)
    d.transmit(conn,payload)
    received=sink.records[old:]
    if len(received)!=1 or sink.errors:raise ValueError("receipt transport")
    values=d.validate_receipt(received[0],1,nonce,np.asarray(ids),key)-1
    return values.astype(np.int8),len(payload),sink.bytes-before
def run(root,cases,arm,sink,rx,tx,proc):
    reset(root,cases);sink.reset();n=len(cases)
    inline=arm.startswith("inline");grouped=arm=="inline_grouped_reference"
    collector=arm.endswith("collector") or grouped
    transport=collector or arm=="inline_direct"
    method="hash" if arm=="hash_direct" else "exact" if arm=="exact_direct" else "chunk"
    key=secrets.token_bytes(32)
    cstart=d.proc_cpu(proc.pid);t=time.process_time_ns();w=time.perf_counter_ns()
    totals={k:0 for k in ("actor_reads","actor_writes","actor_read_ops","actor_write_ops","actor_meta_ops",
                            "authority_bytes","authority_reads","effect_bytes","effect_reads","inline_comparisons","valid_inline_proofs",
                            "fallbacks","otlp_ingress_bytes","otlp_forward_bytes","payloads","actor_cpu_ns")}
    dec=np.zeros(n,np.int8);lat=[]
    conn=d.http.client.HTTPConnection("127.0.0.1",rx if collector else tx,timeout=30) if transport else None
    def rb(i):
        e,b,o=readback(root,i,method);totals["effect_bytes"]+=b;totals["effect_reads"]+=o;return e
    def deliver(ids,values):
        if not ids:return []
        v,ing,eg=exchange(conn,sink,ids,values,key)
        totals["otlp_ingress_bytes"]+=ing;totals["otlp_forward_bytes"]+=eg if collector else 0;totals["payloads"]+=1
        return v
    try:
        for start in range(0,n,BATCH):
            mark=time.perf_counter_ns();ids=list(range(start,min(start+BATCH,n)));wrong=[]
            for i in ids:
                mismatch,b=authority(root,i);totals["authority_bytes"]+=b;totals["authority_reads"]+=2
                if mismatch:wrong.append(i)
            needed=set(wrong)
            vals={}
            for i in ids:
                action,offset,loss=cases[i];observe=inline and (arm=="inline_all_collector" or i in needed)
                tt=time.process_time_ns();e,counts=operate(root,i,action,offset,observe);totals["actor_cpu_ns"]+=time.process_time_ns()-tt
                for field,v in zip(("actor_reads","actor_writes","actor_read_ops","actor_write_ops","actor_meta_ops"),counts):totals[field]+=v
                if observe:
                    totals["inline_comparisons"]+=1
                    # Deliberate omission of producer receipt, not a measured network outage.
                    vals[i]=2 if loss else e
            if inline:
                chosen=ids if arm=="inline_all_collector" else wrong
                received=deliver(chosen,[vals[i] for i in chosen])
                available=dict(zip(chosen,received))
                # Both implementations use same trusted proof and fallback.
                if grouped:
                    known=[i for i in wrong if available[i]!=2];pending=[i for i in wrong if available[i]==2]
                    for i in known:dec[i]=available[i]
                    totals["valid_inline_proofs"]+=len(known)
                    for i in pending:dec[i]=rb(i)
                    totals["fallbacks"]+=len(pending)
                else:
                    for i in wrong:
                        if available[i]==2:totals["fallbacks"]+=1;dec[i]=rb(i)
                        else:totals["valid_inline_proofs"]+=1;dec[i]=available[i]
                # Fallback is local readback in both inline arms. In Collector
                # arm it receives the same authenticated final readback evidence.
                fallback=[i for i in wrong if available[i]==2]
                if fallback:
                    checked=deliver(fallback,[dec[i] for i in fallback])
                    for i,e in zip(fallback,checked):dec[i]=e
            else:
                effects=[rb(i) for i in wrong]
                if transport:effects=deliver(wrong,effects)
                for i,e in zip(wrong,effects):dec[i]=e
            lat.append(time.perf_counter_ns()-mark)
    finally:
        if conn:conn.close()
    wall=time.perf_counter_ns()-w;parent=time.process_time_ns()-t
    coll=d.proc_cpu(proc.pid)-cstart if collector else 0
    truth=oracle(root,n)
    # No comparison may silently pass with an untested false receipt.
    if not np.array_equal(dec,truth):raise RuntimeError("incorrect decision")
    totals.update({"parent_cpu_ns":parent,"collector_cpu_ns":coll,"combined_cpu_ns":parent+coll,"observer_cpu_ns":parent+coll-totals["actor_cpu_ns"],
                   "wall_ns":wall,"file_read_bytes":totals["actor_reads"]+totals["authority_bytes"]+totals["effect_bytes"],
                   "cohort_p99_ns":float(np.quantile(lat,.99))})
    return dec,truth,totals

def main():
    p=argparse.ArgumentParser();p.add_argument("--collector",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--repeats",type=int,default=10);p.add_argument("--n",type=int,default=800);a=p.parse_args()
    binary=a.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    result={"study":"R21-D19","status":"CONTROLLED_BOUNDARY_DEVELOPMENT_NOT_QUALIFICATION","seeds":SEEDS,"n_per_allocation":a.n,"repeats":a.repeats,
            "source_sha256":d.digest(Path(__file__).read_bytes()),"d14_sha256":d.digest(Path(d.__file__).read_bytes()),"collector_sha256":d.BINARY_SHA,"allocations":{}}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1];rng=random.Random(202612171903)
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d19-",dir="/dev/shm") as tmp:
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
                        sub=root/role;cases=fixture(sub,a.n,SEEDS[role],role=="drift")
                        for arm in ARMS:dec,truth,_=run(sub,cases,arm,sink,rx,tx,proc)
                        blocks=[]
                        for repeat in range(a.repeats):
                            order=list(ARMS);rng.shuffle(order);rows={}
                            for arm in order:
                                dec,truth,rows[arm]=run(sub,cases,arm,sink,rx,tx,proc)
                            blocks.append({"order":order,"arms":rows})
                            print(role,repeat,{arm:round(v["combined_cpu_ns"]/1e6,2) for arm,v in rows.items()},flush=True)
                        med={arm:{key:statistics.median(b["arms"][arm][key] for b in blocks) for key in blocks[0]["arms"][arm]} for arm in ARMS}
                        pairs={}
                        for target in ("inline_selective_collector","inline_direct"):
                            pairs[target]={}
                            for ref in ARMS:
                                if ref==target:continue
                                pairs[target][ref]={}
                                for metric in ("combined_cpu_ns","wall_ns","observer_cpu_ns","effect_bytes","file_read_bytes"):
                                    v=[1-b["arms"][target][metric]/b["arms"][ref][metric] for b in blocks if b["arms"][ref][metric]]
                                    pairs[target][ref][metric]={"median":statistics.median(v),"minimum":min(v),"wins":sum(x>0 for x in v),"n":len(v)} if v else None
                        result["allocations"][role]={"score":d.score(dec,truth),"medians":med,"paired":pairs,"blocks":blocks}
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:{"score":v["score"],"pairs":v["paired"]} for k,v in result["allocations"].items()}))
if __name__=="__main__":main()
