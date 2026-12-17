"""D25: multi-relation certificate planning with actual SQLite source queries.
Shared controlled snapshot; missingness injected, no independent R21 arbiter.
"""
from __future__ import annotations
import argparse,hashlib,hmac,itertools,json,multiprocessing as mp,os,random,secrets,socket,sqlite3,statistics,struct,subprocess,tempfile,threading,time
from pathlib import Path
import numpy as np
import r21_d14 as d
PAIRS=((0,1),(2,3),(4,5),(0,3),(1,5))
S=len(PAIRS);STRIDES=10**np.arange(S-1,-1,-1,dtype=np.int64);N=10**S
STATES=np.arange(N,dtype=np.int64);CODES=(STATES[:,None]//STRIDES)%10;DEPTH=(CODES!=0).sum(axis=1)
SEEDS={"train_a":202612172501,"train_b":202612172502,"nominal":202612172503,"drift":202612172504,"mixed":202612172505}
ARMS=("greedy","static_best","pooled_horizon","robust_horizon")
BUDGETS=(2,3,4)
# Facts: A=authority match, G=generation match, O=object match,
# E=actual changed bytes, P=published, C=consumer version matches.
# Policy violation: E and (not A or not G or not O) OR (P and not C).
def violation(w):return int((w[3] and not all(w[:3])) or (w[4] and not w[5]))
WORLDS=list(itertools.product((0,1),repeat=6));FULL=(1<<64)-1
POS=sum(1<<i for i,w in enumerate(WORLDS) if violation(w));NEG=FULL^POS
MASKS=np.full((S,10),np.uint64(FULL),dtype=np.uint64)
for s,(a,b) in enumerate(PAIRS):
    for code in range(1,10):
        x,y=divmod(code-1,3)
        MASKS[s,code]=sum(1<<i for i,w in enumerate(WORLDS) if (x==2 or w[a]==x) and (y==2 or w[b]==y))
POSSIBLE=np.full(N,np.uint64(FULL),dtype=np.uint64)
for s in range(S):POSSIBLE&=MASKS[s,CODES[:,s]]
CERT=np.full(N,-1,np.int8);CERT[(POSSIBLE&np.uint64(POS))==0]=0;CERT[(POSSIBLE&np.uint64(NEG))==0]=1;CERT[POSSIBLE==0]=-2
CARD=np.array([int(x).bit_count() for x in POSSIBLE],np.int16)
# Actual relational observations, not synthetic truth bits returned by generator.
QUERY=(
"SELECT r.principal=p.principal,r.epoch=p.epoch FROM request r JOIN policy p USING(id) WHERE r.id=?",
"SELECT r.object_id=p.object_id,s.before<>s.after FROM request r JOIN policy p USING(id) JOIN state s USING(id) WHERE r.id=?",
"SELECT j.id IS NOT NULL,CASE WHEN j.id IS NULL THEN 1 ELSE c.version=j.version END FROM request r LEFT JOIN publication j USING(id) JOIN consumer c USING(id) WHERE r.id=?",
"SELECT EXISTS(SELECT 1 FROM policy p WHERE p.id=r.id AND p.principal=r.principal),NOT(s.before=s.after) FROM request r JOIN state s USING(id) WHERE r.id=?",
"SELECT EXISTS(SELECT 1 FROM policy p WHERE p.id=r.id AND p.epoch=r.epoch),CASE WHEN j.id IS NULL THEN 1 ELSE c.version=j.version END FROM request r LEFT JOIN publication j USING(id) JOIN consumer c USING(id) WHERE r.id=?")
ORACLE="""SELECT r.id,CASE WHEN ((s.before<>s.after) AND (r.principal<>p.principal OR r.epoch<>p.epoch OR r.object_id<>p.object_id))
OR (j.id IS NOT NULL AND c.version<>j.version) THEN 1 ELSE 0 END FROM request r JOIN policy p USING(id) JOIN state s USING(id)
LEFT JOIN publication j USING(id) JOIN consumer c USING(id) ORDER BY r.id"""
def fixture(root,n,seed,regime):
    rng=random.Random(seed);root.mkdir();path=root/"transactions.sqlite";db=sqlite3.connect(path)
    db.executescript("""CREATE TABLE policy(id INTEGER PRIMARY KEY,principal INTEGER,epoch INTEGER,object_id INTEGER);
    CREATE TABLE request(id INTEGER PRIMARY KEY,principal INTEGER,epoch INTEGER,object_id INTEGER);
    CREATE TABLE state(id INTEGER PRIMARY KEY,before BLOB,after BLOB);
    CREATE TABLE publication(id INTEGER PRIMARY KEY,version INTEGER);
    CREATE TABLE consumer(id INTEGER PRIMARY KEY,version INTEGER);""")
    profiles=np.empty(n,np.int8);faults=np.zeros((S,n,2),np.bool_)
    for i in range(n):
        group=rng.randrange(3);profiles[i]=group
        shifted=regime in ("train_b","drift") or (regime=="mixed" and rng.random()<.58)
        p0=(.15,.35,.55)[group];p1=(.40,.65,.25)[group]
        # Correlated request mismatch and effect, with changed profile ordering.
        bad=rng.random()<(p1 if shifted else p0)
        a=1000+i;g=rng.randrange(100000);o=200000+i
        ar=a+int(bad and rng.random()<.68);gr=g+int(bad and rng.random()<.60);orr=o+int(bad and rng.random()<.48)
        before=rng.randbytes(64);changed=rng.random()<((.66 if bad else .24) if shifted else (.50 if bad else .35))
        after=(rng.randbytes(64) if changed else before)
        published=rng.random()<(.72 if shifted else .60);version=2*i+1
        stale=rng.random()<((.33 if bad else .12) if shifted else (.27 if bad else .07))
        db.execute("INSERT INTO policy VALUES(?,?,?,?)",(i,a,g,o));db.execute("INSERT INTO request VALUES(?,?,?,?)",(i,ar,gr,orr))
        db.execute("INSERT INTO state VALUES(?,?,?)",(i,before,before))
        db.execute("UPDATE state SET after=? WHERE id=?",(after,i))
        if published:db.execute("INSERT INTO publication VALUES(?,?)",(i,version))
        db.execute("INSERT INTO consumer VALUES(?,?)",(i,version-int(stale)))
        # Shared latent missingness: alternate regional outage patterns. Partial
        # channel loss truthfully reports unknown, no fabricated evidence.
        outage=rng.random()<(.24 if shifted else .18)
        bad_routes=({0,2} if group==0 else {1,3} if group==1 else {0,4}) if shifted else ({3,4} if group==0 else {0,2} if group==1 else {1,3})
        if regime=="mixed" and outage and rng.random()<.25:bad_routes={0,1,2}
        for s in range(S):
            group_fail=(outage and s in bad_routes) or rng.random()<(.12 if shifted else .045)
            for k in range(2):faults[s,i,k]=group_fail or rng.random()<(.12 if shifted else .04)
    db.commit();oracle=np.array([x[1] for x in db.execute(ORACLE)],np.int8);db.close()
    return path,profiles,oracle,faults
def validate(raw,source,nonce,ids,key):
    if len(raw)!=21+6*len(ids)+32:raise ValueError("receipt length")
    body,mac=raw[:-32],raw[-32:]
    if not hmac.compare_digest(mac,hmac.digest(key,body,"sha256")):raise ValueError("authentication")
    if struct.unpack_from("<B16sI",body)!=(source,nonce,len(ids)):raise ValueError("binding")
    records=np.frombuffer(body,dtype=np.dtype([("id","<u4"),("v","u1"),("w","u1")]),offset=21)
    if not np.array_equal(records["id"],ids) or np.any(records["v"]>2) or np.any(records["w"]>2):raise ValueError("records")
    return (3*records["v"]+records["w"]+1).astype(np.int16)
def worker(conn,path,s,faults,key):
    db=sqlite3.connect("file:"+str(path)+"?mode=ro",uri=True)
    try:
        while True:
            msg=conn.recv_bytes()
            if msg==b"X":return
            if msg==b"C":conn.send_bytes(struct.pack("<Q",time.process_time_ns()));continue
            if not msg.startswith(b"Q"):raise ValueError("command")
            nonce,ids=d.parse_request(msg[1:],faults.shape[1]);vals=[]
            for i in ids:
                i=int(i)
                if faults[s,i].all():v=(2,2)
                else:
                    raw=db.execute(QUERY[s],(i,)).fetchone()
                    if raw is None:raise ValueError("missing row")
                    v=tuple(2 if faults[s,i,j] else int(raw[j]) for j in range(2))
                vals.append(v)
            conn.send_bytes(d.make_receipt(s,nonce,ids,vals,key))
    finally:db.close();conn.close()
class Sources(d.Sources):
    def __init__(self,path,faults):
        self.ctx=mp.get_context("spawn");self.procs=[];self.pipes=[];self.keys=[secrets.token_bytes(32) for _ in range(S)]
        for s in range(S):
            a,b=self.ctx.Pipe();p=self.ctx.Process(target=worker,args=(b,path,s,faults,self.keys[s]),daemon=True);p.start();b.close();self.procs.append(p);self.pipes.append(a)
        self.cpu()
def acquire(sources,q,sink,rx,conn):
    raw,requested=sources.acquire(q);body=d.payload(raw);before=sink.bytes;old=len(sink.records);d.transmit(conn,body);received=sink.records[old:]
    if len(received)!=len(q) or sink.errors:raise ValueError("transport")
    by={r[0]:r for r in received}
    if set(by)!={s for s,*_ in q}:raise ValueError("source IDs")
    obs=[validate(by[s],s,nonce,ids,sources.keys[s]) for s,nonce,ids in q]
    return obs,requested+sum(map(len,raw))+len(body)+sink.bytes-before
def calibration(item,sink,rx):
    path,profiles,oracle,faults=item;src=Sources(path,faults);sink.reset();conn=d.http.client.HTTPConnection("127.0.0.1",rx,timeout=30)
    try:
        ids=np.arange(len(oracle),dtype=np.intp);q=[(s,secrets.token_bytes(16),ids) for s in range(S)]
        obs,wire=acquire(src,q,sink,rx,conn);a=np.column_stack(obs)
        # Truth audit independent of source mask; only receipts/context enter training.
        code=a@STRIDES;pred=CERT[code]
        if np.any((pred>=0)&(pred!=oracle)) or np.any(pred==-2):raise RuntimeError("incorrect receipt")
        return a,profiles,wire
    finally:conn.close();src.close()
def histogram(obs):
    x=np.bincount(obs@STRIDES,minlength=N).reshape((10,)*S).astype(np.float64)
    for axis in range(S):
        sl=[slice(None)]*S;sl[axis]=0;ri=[slice(None)]*S;ri[axis]=slice(1,10)
        x[tuple(sl)]=x[tuple(ri)].sum(axis=axis)
    return x.ravel()
def probs(hist,idx,s,alpha=8.):
    children=idx[:,None]+STRIDES[s]*np.arange(1,10)
    pooled=hist.sum(axis=0)
    # Back off to group marginal after an unseen exact history; remove
    # impossible completions. Unknown outcome remains possible.
    allowed=POSSIBLE[children]!=0
    pm=pooled[children];prior=pooled[STRIDES[s]*np.arange(1,10)]*allowed
    prior=np.where(prior.sum(axis=1,keepdims=True)>0,prior,allowed.astype(float))
    den=pm.sum(axis=1,keepdims=True)
    mix=np.divide(pm,den,out=np.zeros_like(pm),where=den>0)
    prior=np.divide(prior,prior.sum(axis=1,keepdims=True),out=np.zeros_like(prior),where=prior.sum(axis=1,keepdims=True)>0)
    mix=np.where(den>0,mix,prior)
    counts=hist[:,children]
    env=(counts+alpha*mix[None,:,:])/(counts.sum(axis=2,keepdims=True)+alpha)
    return children,mix,env
def compile_models(calibs):
    # All algorithms get the same pooled two-domain calibration data and same
    # source costs. Robust uses rectangular min of smoothed domain conditionals.
    tables={m:np.full((3,6,N),-1,np.int8) for m in ("greedy","pooled_horizon","robust_horizon")}
    static=np.full((3,6,S),-1,np.int8)
    for group in range(3):
        h=np.stack([histogram(a[p==group]) for a,p,_ in calibs])
        data=np.vstack([a[p==group] for a,p,_ in calibs])
        for budget in BUDGETS:
            def subset_score(sub):
                code=sum(data[:,i]*STRIDES[i] for i in sub)
                return float((CERT[code]>=0).mean())
            best=max(itertools.combinations(range(S),budget),key=lambda sub:(subset_score(sub),tuple(-i for i in sub)))
            ordered=sorted(best,key=lambda s:(-subset_score((s,)),s));static[group,budget,:budget]=ordered
        base=(CERT>=0).astype(float);V={m:base.copy() for m in ("pooled_horizon","robust_horizon")}
        for remaining in range(1,S+1):
            values={m:base.copy() for m in V};best={m:np.full(N,-1.,np.float64) for m in V}
            greedy=np.full(N,-1.,np.float64)
            for s in range(S):
                idx=np.flatnonzero((CERT==-1)&(DEPTH<=S-remaining)&(CODES[:,s]==0))
                if not len(idx):continue
                children,mix,env=probs(h,idx,s)
                for m in V:
                    future=V[m][children]
                    v=(mix*future).sum(axis=1) if m=="pooled_horizon" else (env*future[None,:,:]).sum(axis=2).min(axis=0)
                    improved=v>best[m][idx]+1e-12
                    j=idx[improved];best[m][j]=v[improved];values[m][j]=v[improved];tables[m][group,remaining,j]=s
                # One-step certification, tie-break by residual uncertainty.
                score=(mix*(CERT[children]>=0)).sum(axis=1)+1e-5*(1-(mix*CARD[children]).sum(axis=1)/np.maximum(1,CARD[idx]))
                improve=score>greedy[idx]+1e-12;j=idx[improve];greedy[j]=score[improve];tables["greedy"][group,remaining,j]=s
            V=values
    return tables,static
def attempt(src,profiles,tables,static,arm,cap,sink,rx,proc):
    n=len(profiles);states=np.zeros(n,np.int64);reads=np.zeros(n,np.int8);spent=0;sink.reset()
    c0=d.proc_cpu(proc.pid);s0=src.cpu();t=time.process_time_ns();w=time.perf_counter_ns()
    conn=d.http.client.HTTPConnection("127.0.0.1",rx,timeout=30)
    try:
        for i in range(cap):
            unresolved=CERT[states]==-1
            if arm=="static_best":act=static[profiles,cap,i].copy()
            else:act=tables[arm][profiles,cap-i,states].copy()
            act[~unresolved]=-1
            q=[(s,secrets.token_bytes(16),np.flatnonzero(act==s)) for s in range(S) if np.any(act==s)]
            if not q:break
            vals,wire=acquire(src,q,sink,rx,conn);spent+=wire
            for (s,nonce,ids),v in zip(q,vals):
                if np.any((states[ids]//STRIDES[s])%10):raise RuntimeError("source reread")
                states[ids]+=STRIDES[s]*v;reads[ids]+=1
    finally:conn.close()
    wall=time.perf_counter_ns()-w;parent=time.process_time_ns()-t;workers=src.cpu()-s0;collector=d.proc_cpu(proc.pid)-c0
    if reads.max()>cap:raise RuntimeError("hard cap")
    pred=CERT[states].copy()
    if np.any(pred==-2):raise RuntimeError("truthful sources inconsistent")
    return pred,{"parent_cpu_ns":parent,"source_cpu_ns":workers,"collector_cpu_ns":collector,"combined_cpu_ns":parent+workers+collector,"wall_ns":wall,"payload_bytes":spent,"source_requests":int(reads.sum()),"max_requests_per_case":int(reads.max())}
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--collector",type=Path,required=True);parser.add_argument("--out",type=Path,required=True);parser.add_argument("--n",type=int,default=800);parser.add_argument("--train",type=int,default=1800);parser.add_argument("--repeats",type=int,default=8);a=parser.parse_args()
    binary=a.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    result={"study":"R21-D25","status":"CONTROLLED_RELATIONAL_SQLITE_SOURCE_CAP_NOT_QUALIFICATION","seeds":SEEDS,"n":a.n,"train_per_domain":a.train,"caps":BUDGETS,"repeats":a.repeats,"source_sha256":d.digest(Path(__file__).read_bytes()),"collector_sha256":d.BINARY_SHA,"allocations":{}}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1];rng=random.Random(202612172506)
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d25-",dir="/dev/shm") as tmp:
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
                    data={k:fixture(root/k,a.train if k.startswith("train") else a.n,seed,k) for k,seed in SEEDS.items()}
                    train=[calibration(data[k],sink,rx) for k in ("train_a","train_b")]
                    t=time.process_time_ns();w=time.perf_counter_ns();tables,static=compile_models(train)
                    result["calibration"]={"compile_cpu_ns":time.process_time_ns()-t,"compile_wall_ns":time.perf_counter_ns()-w,"payload_bytes":sum(x[2] for x in train),"table_bytes":sum(v.nbytes for v in tables.values())+static.nbytes,"table_sha256":{m:d.digest(v.tobytes()) for m,v in tables.items()}}
                    for role in ("nominal","drift","mixed"):
                        path,profiles,oracle,faults=data[role];src=Sources(path,faults);result["allocations"][role]={}
                        try:
                            for cap in BUDGETS:
                                vectors={};blocks=[]
                                for rep in range(a.repeats):
                                    order=list(ARMS);rng.shuffle(order);rows={}
                                    for arm in order:
                                        pred,rows[arm]=attempt(src,profiles,tables,static,arm,cap,sink,rx,proc)
                                        if np.any((pred>=0)&(pred!=oracle)):raise RuntimeError("false certificate")
                                        if arm in vectors and not np.array_equal(pred,vectors[arm]):raise RuntimeError("unstable")
                                        vectors[arm]=pred
                                    blocks.append({"order":order,"arms":rows})
                                scores={arm:d.score(v,oracle) for arm,v in vectors.items()};cand=vectors["robust_horizon"]==oracle;pairs={}
                                for ref in ARMS:
                                    if ref=="robust_horizon":continue
                                    x=vectors[ref]==oracle
                                    pairs[ref]={"candidate_only_correct":int((cand&~x).sum()),"reference_only_correct":int((x&~cand).sum()),"gain_pp":100*float(cand.mean()-x.mean())}
                                    for m in ("combined_cpu_ns","wall_ns","payload_bytes","source_requests"):
                                        v=[1-r["arms"]["robust_horizon"][m]/r["arms"][ref][m] for r in blocks]
                                        pairs[ref][m]={"median":statistics.median(v),"minimum":min(v),"wins":sum(z>0 for z in v)}
                                result["allocations"][role][str(cap)]={"scores":scores,"paired":pairs,"medians":{arm:{m:statistics.median(r["arms"][arm][m] for r in blocks) for m in blocks[0]["arms"][arm]} for arm in ARMS},"blocks":blocks}
                                print(role,cap,{arm:(s["tp"]+s["tn"],s["tp"],s["abstain"]) for arm,s in scores.items()},flush=True)
                        finally:src.close()
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({role:{cap:{m:p["gain_pp"] for m,p in x["paired"].items()} for cap,x in data.items()} for role,data in result["allocations"].items()}))
if __name__=="__main__":main()
