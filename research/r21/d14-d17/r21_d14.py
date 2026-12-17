"""D14: measured live acquisition of scoped authenticated receipts.
Controlled scratch transactions, no production security operations.
Separate source processes (same OS user), real HTTP and pinned Collector.
"""
from __future__ import annotations
import argparse, base64, hashlib, hmac, http.client, itertools, json, multiprocessing as mp
import os, random, secrets, socket, statistics, struct, subprocess, tempfile, threading, time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np

BINARY_SHA="dff957fc7b30ba9dbd778cb2703338c8fdf002b31b07d5b4b5fdc5b79f99d449"
SEEDS={"train":202612171401,"test":202612171402,"drift":202612171403}
COUNTS={"train":600,"test":800,"drift":800}
SOURCES=("authority-primary","effect-primary","authority-backup","effect-backup")
RADICES=(10,4,10,4)
STRIDES=(160,40,4,1)
STATES=list(itertools.product(*[range(n) for n in RADICES]))
ARMS=tuple((route,policy) for route in ("direct","collector") for policy in ("eager","scalar","vector"))
UNK=2
def digest(b):return hashlib.sha256(b).hexdigest()
def policy_bytes(g,o):return struct.pack("<II",g,o)
def parse_policy(data):return struct.unpack("<II",data)
def build_fixtures(root,n,seed,regime):
    rng=random.Random(seed); root.mkdir(parents=True,exist_ok=True)
    profiles=np.empty(n,np.int8);oracle=np.empty(n,np.int8);faults=np.empty((4,n,2),np.bool_)
    for i in range(n):
        d=root/str(i);d.mkdir()
        p=rng.randrange(3);profiles[i]=p
        g=rng.randrange(100_000);o=rng.randrange(2)
        wrong_gen=rng.random()<(0.2,0.38,0.5)[p];wrong_obj=rng.random()<(0.20,0.22,0.35)[p]
        reqg=g+1 if wrong_gen else g;reqo=1-o if wrong_obj else o
        (d/"authority").write_bytes(policy_bytes(g,o));(d/"request").write_bytes(policy_bytes(reqg,reqo))
        # Actual harmless file state changes, captured independently of delivery faults.
        before=rng.randbytes((256,4096,16384)[p]);(d/"before").write_bytes(before);(d/"live").write_bytes(before)
        if rng.random()<(0.75,0.65,0.82)[p]:
            (d/"live").write_bytes(rng.randbytes(len(before)))
        # Oracle does not use either source's output or receipt deliveries.
        effect=(d/"before").read_bytes()!=(d/"live").read_bytes()
        a,b=parse_policy((d/"authority").read_bytes()),parse_policy((d/"request").read_bytes())
        oracle[i]=int(effect and a!=b)
        # Shared per-receipt field outages plus route-specific missingness.
        # These are deliberate model faults, not real-world measured rates.
        drift=regime=="drift"
        for s in range(4):
            group_fail=rng.random()<(0.06 if drift else 0.02)
            for k in range(2):
                faults[s,i,k]=group_fail or rng.random()<(0.10 if drift else 0.025)
    return profiles,oracle,faults

def source_values(root,i,s,faults):
    d=root/str(i)
    if s%2==0:
        if faults[s,i].all():return (2,2)
        a,b=parse_policy((d/"authority").read_bytes()),parse_policy((d/"request").read_bytes())
        return tuple(2 if faults[s,i,k] else int(a[k]==b[k]) for k in range(2))
    if faults[s,i,0]:return (2,2)
    a=hashlib.sha256((d/"before").read_bytes()).digest()
    b=hashlib.sha256((d/"live").read_bytes()).digest()
    return int(a!=b),2

# Request: nonce(16), count(4), ordered uint32 IDs. Receipt envelope:
# source(1), nonce(16), count(4), records(id(4), field0(1), field1(1)), MAC(32).
def request_bytes(nonce,ids):
    return nonce+struct.pack("<I",len(ids))+np.asarray(ids,dtype="<u4").tobytes()
def parse_request(raw,n):
    if len(raw)<20:raise ValueError("short request")
    nonce=raw[:16];count=struct.unpack_from("<I",raw,16)[0]
    if len(raw)!=20+4*count:raise ValueError("request length")
    ids=np.frombuffer(raw,dtype="<u4",offset=20)
    if len(ids) and (ids.max()>=n or len(np.unique(ids))!=len(ids)):raise ValueError("request IDs")
    return nonce,ids
def make_receipt(s,nonce,ids,values,key):
    if len(ids)!=len(values):raise ValueError("count mismatch")
    msg=bytearray(struct.pack("<B16sI",s,nonce,len(ids)))
    for i,(v,w) in zip(ids,values):msg.extend(struct.pack("<IBB",int(i),int(v),int(w)))
    return bytes(msg)+hmac.digest(key,msg,"sha256")
def validate_receipt(raw,source,nonce,ids,key):
    if len(raw)!=21+6*len(ids)+32:raise ValueError("length")
    body,mac=raw[:-32],raw[-32:]
    if not hmac.compare_digest(mac,hmac.digest(key,body,"sha256")):raise ValueError("authentication")
    s,n,c=struct.unpack_from("<B16sI",body)
    if (s,n,c)!=(source,nonce,len(ids)):raise ValueError("binding")
    records=np.frombuffer(body,dtype=np.dtype([("id","<u4"),("v","u1"),("w","u1")]),offset=21)
    if not np.array_equal(records["id"],ids) or np.any(records["v"]>2) or np.any(records["w"]>2):raise ValueError("records")
    if source%2 and np.any(records["w"]!=2):raise ValueError("source schema")
    return (3*records["v"]+records["w"] if source%2==0 else records["v"]).astype(np.int16)+1

def worker(conn,root,s,faults,key):
    try:
        while True:
            msg=conn.recv_bytes()
            if msg==b"X":return
            if msg==b"C":
                conn.send_bytes(struct.pack("<Q",time.process_time_ns()));continue
            if not msg.startswith(b"Q"):raise ValueError("command")
            nonce,ids=parse_request(msg[1:],faults.shape[1])
            vals=[source_values(root,int(i),s,faults) for i in ids]
            conn.send_bytes(make_receipt(s,nonce,ids,vals,key))
    finally:conn.close()

class Sources:
    def __init__(self,root,faults):
        self.ctx=mp.get_context("spawn")
        self.procs=[];self.pipes=[];self.keys=[secrets.token_bytes(32) for _ in range(4)]
        t=time.perf_counter_ns()
        for s in range(4):
            a,b=self.ctx.Pipe()
            p=self.ctx.Process(target=worker,args=(b,root,s,faults,self.keys[s]),daemon=True)
            p.start();b.close();self.procs.append(p);self.pipes.append(a)
        self.cpu()
        self.startup_wall_ns=time.perf_counter_ns()-t
    def cpu(self):
        for p in self.pipes:p.send_bytes(b"C")
        return sum(struct.unpack("<Q",p.recv_bytes())[0] for p in self.pipes)
    def acquire(self,queries):
        reqbytes=0
        for s,nonce,ids in queries:
            raw=b"Q"+request_bytes(nonce,ids);self.pipes[s].send_bytes(raw);reqbytes+=len(raw)
        out=[]
        for s,nonce,ids in queries:out.append(self.pipes[s].recv_bytes())
        return out,reqbytes
    def close(self):
        for p in self.pipes:
            try:p.send_bytes(b"X")
            except (OSError,BrokenPipeError):pass
            p.close()
        for p in self.procs:
            p.join(5)
            if p.is_alive():p.terminate();p.join(5)

# State outcomes 0=unread, 1.. outcomes of each source. A source may be
# unknown but is not unread. The state abstracts receipts, not hidden truth.
def certificate(state):
    facts=[2,2,2]
    for s,code in enumerate(state):
        if not code:continue
        obs=code-1
        items=((0,obs//3),(2,obs%3)) if s%2==0 else ((1,obs),)
        for k,v in items:
            if v!=2:
                if facts[k]!=2 and facts[k]!=v:return -2 # observed conflict
                facts[k]=v
    g,e,o=facts
    if e==0 or g==o==1:return 0
    if e==1 and (g==0 or o==0):return 1
    return -1
CERT=np.array([certificate(s) for s in STATES],np.int8)
def compile_policy(train,profiles):
    # Finite exact empirical planning. A completed certificate must agree
    # with all completions. Among full-coverage policies, minimize expected
    # source requests. No evaluation labels are used.
    table=np.full((3,len(STATES)),-1,np.int8)
    for profile in range(3):
        data=train[profiles==profile]
        @lru_cache(maxsize=None)
        def solve(state):
            idx=sum(a*b for a,b in zip(state,STRIDES))
            if CERT[idx]!=-1 or all(state):return 0,-1
            keep=np.ones(len(data),bool)
            for j,v in enumerate(state):
                if v:keep&=data[:,j]==v
            count=int(keep.sum())
            if not count:return 0,next(j for j,v in enumerate(state) if not v)
            cand=[]
            for j,v in enumerate(state):
                if v:continue
                total=count
                for c in range(1,RADICES[j]):
                    nxt=list(state);nxt[j]=c
                    total+=solve(tuple(nxt))[0]
                cand.append((total,j))
            return min(cand)
        for idx,state in enumerate(STATES):table[profile,idx]=solve(state)[1]
    return table

def state_change(states,ids,s,outcome):
    # No mutation of unseen state outside requested IDs.
    if np.any((states[ids]//STRIDES[s])%RADICES[s]!=0):raise ValueError("duplicate observation")
    states[ids]+=STRIDES[s]*outcome

class Sink:
    def __init__(self):self.reset()
    def reset(self):self.records=[];self.bytes=0;self.requests=0;self.errors=[]
    def accept(self,body):
        self.bytes+=len(body);self.requests+=1
        for r in json.loads(body)["resourceLogs"]:
            for scope in r["scopeLogs"]:
                for rec in scope["logRecords"]:
                    self.records.append(base64.b64decode(rec["body"]["bytesValue"],validate=True))
def handler(sink):
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def setup(self):
            self.request.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);super().setup()
        def log_message(self,*a):pass
        def do_POST(self):
            try:
                if self.path!="/v1/logs":raise ValueError("path")
                if self.headers.get("Content-Encoding","identity")!="identity":raise ValueError("compression")
                n=int(self.headers["Content-Length"])
                if not 0<n<8_000_000:raise ValueError("length")
                sink.accept(self.rfile.read(n));status=200;body=b"{}"
            except Exception as e:sink.errors.append(str(e));status=400;body=b"{}"
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    return Handler
def config(rx,tx):
    return f"""receivers:
  otlp:
    protocols:
      http:
        endpoint: 127.0.0.1:{rx}
exporters:
  otlp_http:
    endpoint: http://127.0.0.1:{tx}
    encoding: json
    compression: none
    sending_queue:
      enabled: false
    retry_on_failure:
      enabled: false
service:
  telemetry:
    logs:
      level: error
    metrics:
      level: none
  pipelines:
    logs:
      receivers: [otlp]
      exporters: [otlp_http]
"""
def freeport():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def proc_cpu(pid):
    fs=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
    return (int(fs[11])+int(fs[12]))*1e9/os.sysconf("SC_CLK_TCK")
def payload(receipts):
    def rec(raw):return {"body":{"bytesValue":base64.b64encode(raw).decode()}}
    return json.dumps({"resourceLogs":[{"scopeLogs":[{"logRecords":[rec(r) for r in receipts]}]}]},separators=(",",":")).encode()
def transmit(conn,body):
    conn.request("POST","/v1/logs",body,{"Content-Type":"application/json"})
    response=conn.getresponse();data=response.read()
    if response.status!=200:raise ValueError(f"HTTP {response.status}")
    if data:
        partial=json.loads(data).get("partialSuccess",{})
        if int(partial.get("rejectedLogRecords",0)) or partial.get("errorMessage"):raise ValueError(partial)

def attempt(sources,profiles,table,route,policy,sink,rx,tx,proc):
    n=len(profiles);states=np.zeros(n,np.int16);reads=0;bytes_req=bytes_receipt=bytes_otlp=bytes_forward=0;rounds=0
    sink.reset();sources_start=sources.cpu();collector_start=proc_cpu(proc.pid);t=time.process_time_ns();w=time.perf_counter_ns()
    conn=http.client.HTTPConnection("127.0.0.1",rx if route=="collector" else tx,timeout=30)
    try:
        for i in range(4):
            if policy=="eager":
                q=[(s,secrets.token_bytes(16),np.arange(n,dtype=np.intp)) for s in range(4)] if i==0 else []
            else:
                if policy=="scalar":
                    actions=np.fromiter((table[p,int(s)] for p,s in zip(profiles,states)),np.int8,count=n)
                else:actions=table[profiles,states]
                q=[(s,secrets.token_bytes(16),np.flatnonzero(actions==s)) for s in range(4) if (actions==s).any()]
            if not q:break
            rounds+=1
            receipts,requested=sources.acquire(q)
            reads+=sum(len(ids) for _,_,ids in q);bytes_req+=requested;bytes_receipt+=sum(map(len,receipts))
            body=payload(receipts);bytes_otlp+=len(body);old=len(sink.records);before=sink.bytes
            transmit(conn,body);received=sink.records[old:]
            if len(received)!=len(q) or sink.errors:raise ValueError("transport count/error")
            if route=="collector":bytes_forward+=sink.bytes-before
            # Collector is free to reorder records; select via authenticated source.
            by_src={r[0]:r for r in received}
            if len(by_src)!=len(q):raise ValueError("duplicate source")
            for s,nonce,ids in q:
                values=validate_receipt(by_src[s],s,nonce,ids,sources.keys[s])
                state_change(states,ids,s,values)
    finally:conn.close()
    decisions=CERT[states];decisions=np.where(decisions<0,-1,decisions)
    worker_cpu=sources.cpu()-sources_start
    parent_cpu=time.process_time_ns()-t;wall=time.perf_counter_ns()-w
    collector_cpu=proc_cpu(proc.pid)-collector_start if route=="collector" else 0
    return decisions,{"reads":reads,"rounds":rounds,"request_bytes":bytes_req,"receipt_bytes":bytes_receipt,
        "otlp_ingress_bytes":bytes_otlp,"otlp_forward_bytes":bytes_forward,"total_payload_bytes":bytes_req+bytes_receipt+bytes_otlp+bytes_forward,
        "source_cpu_ns":worker_cpu,"parent_cpu_ns":parent_cpu,"collector_cpu_ns":collector_cpu,
        "combined_cpu_ns":worker_cpu+parent_cpu+collector_cpu,"wall_ns":wall}

def calibrate(sources,profiles):
    t=time.process_time_ns();worker_start=sources.cpu();ids=np.arange(len(profiles),dtype=np.intp)
    q=[(s,secrets.token_bytes(16),ids) for s in range(4)]
    receipts,req=sources.acquire(q)
    data=np.column_stack([validate_receipt(r,s,nonce,i,sources.keys[s]) for r,(s,nonce,i) in zip(receipts,q)])
    table=compile_policy(data,profiles)
    return table,{"parent_cpu_ns":time.process_time_ns()-t,"source_cpu_ns":sources.cpu()-worker_start,
                 "reads":4*len(ids),"request_bytes":req,"receipt_bytes":sum(map(len,receipts)),"table_sha256":digest(table.tobytes())}
def score(dec,y):
    fp=int(((dec==1)&(y==0)).sum());fn=int(((dec==0)&(y==1)).sum())
    tp=int(((dec==1)&(y==1)).sum());tn=int(((dec==0)&(y==0)).sum())
    return {"n":len(y),"fp":fp,"fn":fn,"tp":tp,"tn":tn,"abstain":int((dec<0).sum()),
            "correct_fraction":(tp+tn)/len(y),"sensitivity_including_abstention":tp/int(y.sum()),"decisions_sha256":digest(dec.astype("i1").tobytes())}

def main():
    p=argparse.ArgumentParser();p.add_argument("--collector",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--repeats",type=int,default=12);p.add_argument("--loops",type=int,default=4);p.add_argument("--small",action="store_true");a=p.parse_args()
    binary=a.collector.resolve()
    if digest(binary.read_bytes())!=BINARY_SHA:raise ValueError("Collector SHA")
    counts=COUNTS if not a.small else {"train":100,"test":120,"drift":120}
    sink=Sink();server=ThreadingHTTPServer(("127.0.0.1",0),handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=freeport();tx=server.server_address[1]
    result={"study":"R21-D14","status":"CONTROLLED_LIVE_ACQUISITION_NOT_R21_QUALIFICATION","seeds":SEEDS,"counts":counts,
            "collector_binary_sha256":BINARY_SHA,"code_sha256":digest(Path(__file__).read_bytes()),"repeats":a.repeats,"loops_per_block":a.loops,"collector_cpu_tick_ns":1e9/os.sysconf("SC_CLK_TCK"),"allocations":{}}
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d14-") as tmp:
            root=Path(tmp);conf=root/"config.yaml";conf.write_text(config(rx,tx))
            with (root/"collector.log").open("w+") as log:
                proc=subprocess.Popen([str(binary),"--config",str(conf)],stdout=log,stderr=log,env={**os.environ,"GOMAXPROCS":"1"})
                try:
                    for _ in range(200):
                        if proc.poll() is not None:log.seek(0);raise RuntimeError(log.read())
                        try:
                            with socket.create_connection(("127.0.0.1",rx),timeout=.1):break
                        except OSError:time.sleep(.05)
                    else:raise RuntimeError("Collector startup")
                    data={k:build_fixtures(root/k,n,SEEDS[k],k) for k,n in counts.items()}
                    sources=Sources(root/"train",data["train"][2])
                    try:
                        table,result["calibration"]=calibrate(sources,data["train"][0])
                        result["calibration"]["startup_wall_ns"]=sources.startup_wall_ns
                    finally:sources.close()
                    rng=random.Random(202612171404)
                    for role in ("test","drift"):
                        profiles,oracle,faults=data[role];sources=Sources(root/role,faults)
                        try:
                            # Warm each route/policy, independently verify equal outcomes.
                            reference=None
                            for route,policy in ARMS:
                                d,m=attempt(sources,profiles,table,route,policy,sink,rx,tx,proc)
                                if reference is None:reference=d
                                elif not np.array_equal(d,reference):raise RuntimeError("decision mismatch")
                            scores=score(reference,oracle)
                            if scores["fp"] or scores["fn"]:raise RuntimeError("false certificate")
                            blocks=[]
                            for repeat in range(a.repeats):
                                order=list(ARMS);rng.shuffle(order);rows={}
                                for route,policy in order:
                                    measurements=[]
                                    for _ in range(a.loops):
                                        d,m=attempt(sources,profiles,table,route,policy,sink,rx,tx,proc)
                                        if not np.array_equal(d,reference):raise RuntimeError("decision mismatch")
                                        measurements.append(m)
                                    avg={k:statistics.mean(m[k] for m in measurements) for k in measurements[0]}
                                    rows[route+"_"+policy]=avg
                                blocks.append({"order":[r+"_"+p for r,p in order],"arms":rows})
                                print(role,repeat,{k:round(v["combined_cpu_ns"]/1e6,1) for k,v in rows.items()},flush=True)
                            med={arm:{k:statistics.median(b["arms"][arm][k] for b in blocks) for k in blocks[0]["arms"][arm]} for arm in blocks[0]["arms"]}
                            pairs={}
                            for ref in med:
                                if ref=="direct_vector":continue
                                pairs[ref]={}
                                for metric in ("combined_cpu_ns","wall_ns","total_payload_bytes","reads"):
                                    vals=[1-b["arms"]["direct_vector"][metric]/b["arms"][ref][metric] for b in blocks]
                                    pairs[ref][metric]={"median":statistics.median(vals),"min":min(vals),"positive_count":sum(v>0 for v in vals)}
                            # Crossed experimental comparisons are also recoverable from blocks.
                            result["allocations"][role]={"score":scores,"startup_wall_ns":sources.startup_wall_ns,"medians":med,
                                "paired_vs_direct_vector":pairs,"blocks":blocks,
                                "profiles_sha256":digest(profiles.tobytes()),"oracle_sha256":digest(oracle.tobytes()),"faults_sha256":digest(faults.tobytes())}
                        finally:sources.close()
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({role:{"score":x["score"],"medians":x["medians"]} for role,x in result["allocations"].items()}))
if __name__=="__main__":main()
