"""D18: persistent, fenced Linux directory observation, actual Collector.
Controlled file operations in tmpfs. Development, not an R21 holdout.
All arms use an identical flat fixture and scope encoding. No production I/O.
"""
from __future__ import annotations
import argparse, ctypes, hashlib, json, multiprocessing as mp, os, random, secrets, select
import socket, statistics, struct, subprocess, tempfile, threading, time
from pathlib import Path
import numpy as np
import r21_d14 as d
import r21_d16 as k

SEEDS={"train":202612171801,"test":202612171802,"drift":202612171803}
COUNTS={"train":300,"test":600,"drift":600}
BATCH=50
ARMS=("authority_first","hash_first","epoch_collector","persistent_collector","persistent_reference","persistent_direct")
SIZES=(1024,32768,262144)

def parse_id(name,prefix):
    try:
        suffix=name[len(prefix):]
        if not name.startswith(prefix) or not suffix or not suffix.isdigit():return None
        return int(suffix)
    except (ValueError,TypeError):return None
def consume(raw,wd,nonce,indices,complete,mut,invalid):
    bad=False
    for watch,mask,name in k.decode_events(raw):
        if mask&(k.IN_Q_OVERFLOW|k.INVALID) or watch!=wd:
            bad=True;continue
        i=parse_id(name,b"live-")
        if i is not None and mask&k.RELEVANT:
            if i not in indices:bad=True;continue
            pos=indices[i]
            if complete[pos]:invalid[pos]=True
            mut[pos]=True
            continue
        if name.startswith(b"done-") and mask&k.IN_CLOSE_WRITE:
            prefix=b"done-"+nonce.hex().encode()+b"-"
            i=parse_id(name,prefix)
            if i is None or i not in indices:bad=True;continue
            pos=indices[i]
            if complete[pos]:invalid[pos]=True
            complete[pos]=True
    return bad

def openwatch(root):
    libc=ctypes.CDLL(None,use_errno=True)
    libc.inotify_init1.argtypes=[ctypes.c_int];libc.inotify_init1.restype=ctypes.c_int
    libc.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32];libc.inotify_add_watch.restype=ctypes.c_int
    fd=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
    if fd<0:raise OSError(ctypes.get_errno(),"inotify_init1")
    try:
        wd=libc.inotify_add_watch(fd,os.fsencode(root),k.MASK)
        if wd<0:raise OSError(ctypes.get_errno(),"inotify_add_watch")
        st=os.stat(root)
        return fd,wd,(st.st_dev,st.st_ino)
    except BaseException:os.close(fd);raise
def drain_idle(fd,wd):
    # Any unexpected live mutation, marker, overflow, or invalidated watch
    # outside a declared interval poisons the persistent stream. Reset must
    # close the watch before touching the observed artifact namespace.
    n=0;bad=False
    while True:
        try:raw=os.read(fd,65536)
        except BlockingIOError:return n,bad
        if not raw:return n,True
        n+=len(raw)
        for watch,mask,name in k.decode_events(raw):
            if watch!=wd or mask&(k.IN_Q_OVERFLOW|k.INVALID):bad=True
            if (name.startswith(b"live-") or name.startswith(b"done-")) and mask&k.RELEVANT:bad=True

def epoch(conn,fd,wd,root,identity,ids,nonce,key,poisoned):
    n=len(ids);index={int(i):j for j,i in enumerate(ids)}
    if len(index)!=n:raise ValueError("duplicate IDs")
    complete=np.zeros(n,bool);mut=np.zeros(n,bool);invalid=np.zeros(n,bool)
    idle_n,idle_bad=drain_idle(fd,wd);bad=poisoned or idle_bad
    st=os.stat(root)
    if (st.st_dev,st.st_ino)!=identity:bad=True
    count=idle_n
    conn.send(("READY",))
    poll=select.poll();poll.register(fd,select.POLLIN);poll.register(conn.fileno(),select.POLLIN)
    def drain():
        nonlocal count,bad
        while True:
            try:raw=os.read(fd,65536)
            except BlockingIOError:return
            if not raw:bad=True;return
            count+=len(raw);bad|=consume(raw,wd,nonce,index,complete,mut,invalid)
    while True:
        events=poll.poll(15000)
        if not events:raise TimeoutError("epoch")
        if any(f==fd for f,m in events):drain()
        if any(f==conn.fileno() for f,m in events):
            if conn.recv()!=("END",):raise ValueError("unexpected control")
            drain();break
    st=os.stat(root)
    if (st.st_dev,st.st_ino)!=identity:bad=True
    valid=complete&~invalid if not bad else np.zeros(n,bool)
    receipt=d.make_receipt(0,nonce,ids,[(int(c),int(m)) for c,m in zip(valid,mut)],key)
    conn.send(("PROOF",receipt,count,bool(bad)))
    return bad

def monitor(conn,key):
    fd=wd=None;root=None;identity=None;poisoned=False
    try:
        while True:
            msg=conn.recv();op=msg[0]
            if op=="EXIT":break
            if op=="CPU":
                conn.send(("CPU",time.process_time_ns()));continue
            if op=="OPEN":
                if fd is not None:raise ValueError("already open")
                root=Path(msg[1]);fd,wd,identity=openwatch(root);poisoned=False;conn.send(("OPEN",));continue
            if op=="CLOSE":
                if fd is None:raise ValueError("not open")
                n,bad=drain_idle(fd,wd);os.close(fd);fd=wd=None;conn.send(("CLOSE",n,bad));continue
            if op=="BEGIN":
                if fd is None:raise ValueError("not open")
                ids=np.asarray(msg[1],dtype=np.intp);nonce=msg[2]
                poisoned=epoch(conn,fd,wd,root,identity,ids,nonce,key,poisoned)
                continue
            raise ValueError("command")
    except Exception as e:
        try:conn.send(("ERROR",repr(e)))
        except Exception:pass
    finally:
        if fd is not None:os.close(fd)
        conn.close()
class Watcher:
    def __init__(self):
        context=mp.get_context("spawn");self.key=secrets.token_bytes(32);self.conn,child=context.Pipe()
        self.process=context.Process(target=monitor,args=(child,self.key),daemon=True);self.process.start();child.close()
        self.cpu()
    def ask(self,msg,expect):
        self.conn.send(msg)
        if not self.conn.poll(20):raise TimeoutError(msg[0])
        r=self.conn.recv()
        if r[0]!=expect:raise RuntimeError(r)
        return r
    def cpu(self):return self.ask(("CPU",),"CPU")[1]
    def open(self,root):self.ask(("OPEN",str(root)),"OPEN")
    def begin(self,ids,nonce):self.ask(("BEGIN",[int(i) for i in ids],nonce),"READY")
    def finish(self):return self.ask(("END",),"PROOF")[1:]
    def close(self):return self.ask(("CLOSE",),"CLOSE")[1:]
    def stop(self):
        try:self.conn.send(("EXIT",))
        except (BrokenPipeError,OSError):pass
        self.conn.close();self.process.join(5)
        if self.process.is_alive():self.process.terminate();self.process.join(5)

# Identical fixture, profile and operation for all arms, independent seeds.
def fixture(root,n,seed,regime):
    rng=random.Random(seed);root.mkdir();out=[]
    for i in range(n):
        p=rng.randrange(3);g=rng.randrange(10_000);obj=rng.randrange(2)
        reqg=g+int(rng.random()<(0.2,0.38,0.5)[p]);reqo=1-obj if rng.random()<(0.2,0.22,0.35)[p] else obj
        (root/f"authority-{i}").write_bytes(d.policy_bytes(g,obj));(root/f"request-{i}").write_bytes(d.policy_bytes(reqg,reqo))
        before=rng.randbytes(SIZES[p]);(root/f"before-{i}").write_bytes(before);(root/f"live-{i}").write_bytes(before)
        changed=(0.45,0.60,0.75)[p] if regime=="drift" else (0.18,0.30,0.45)[p]
        u=rng.random()
        if u<changed:action="replace" if rng.random()<.30 else "write"
        elif u<changed+.10:action="rewrite"
        elif u<changed+.15:action="metadata"
        else:action="none"
        done=rng.random()>(.12 if regime=="drift" else .025)
        out.append((p,action,done,rng.randrange(256)))
    return out
def reset(root,cases):
    for i in range(len(cases)):
        (root/f"live-{i}").write_bytes((root/f"before-{i}").read_bytes());(root/f"live-{i}").chmod(0o600)
        path=root/f"replace-{i}"
        if path.exists():path.unlink()
    for path in root.glob("done-*"):path.unlink()
def act(root,cases,ids,nonce):
    reads=writes=read_ops=write_ops=meta_ops=0
    for i in ids:
        p,action,done,mask=cases[i];live=root/f"live-{i}"
        if action in ("write","replace","rewrite"):
            before=(root/f"before-{i}").read_bytes();reads+=len(before);read_ops+=1
            raw=before if action=="rewrite" else bytes([before[0]^((mask%255)+1)])+before[1:]
            if action=="replace":
                replacement=root/f"replace-{i}";replacement.write_bytes(raw);os.replace(replacement,live);meta_ops+=1
            else:live.write_bytes(raw)
            writes+=len(raw);write_ops+=1
        elif action=="metadata":live.chmod(0o640);meta_ops+=1
        if done:
            (root/f"done-{nonce.hex()}-{i}").write_bytes(b"finished");writes+=8;write_ops+=1
    return {"actor_file_read_bytes":reads,"actor_file_write_bytes":writes,"actor_file_read_ops":read_ops,
            "actor_file_write_ops":write_ops,"actor_metadata_ops":meta_ops}
def oracle(root,cases):
    out=[]
    for i in range(len(cases)):
        changed=(root/f"before-{i}").read_bytes()!=(root/f"live-{i}").read_bytes()
        valid=(root/f"authority-{i}").read_bytes()==(root/f"request-{i}").read_bytes()
        out.append((int(changed and not valid),int(changed)))
    return np.asarray(out,np.int8)

def auth(root,i):
    a=(root/f"authority-{i}").read_bytes();b=(root/f"request-{i}").read_bytes()
    return d.parse_policy(a)==d.parse_policy(b),len(a)+len(b)
def effect(root,i):
    a=(root/f"before-{i}").read_bytes();b=(root/f"live-{i}").read_bytes()
    return hashlib.sha256(a).digest()!=hashlib.sha256(b).digest(),len(a)+len(b)
def evaluate(root,cases,ids,proof,arm,order):
    dec=np.zeros(len(ids),np.int8);a=e=b=0
    if arm=="persistent_reference":
        # Strong independent grouped implementation; same source, scope,
        # information, calibration and permission as persistent_collector.
        for profile in range(3):
            idx=[j for j,i in enumerate(ids) if cases[i][0]==profile and not proof[j]]
            if order[profile]=="auth":
                remaining=[]
                for j in idx:
                    v,n=auth(root,ids[j]);a+=1;b+=n
                    if not v:remaining.append(j)
                for j in remaining:
                    change,n=effect(root,ids[j]);e+=1;b+=n;dec[j]=int(change)
            else:
                remaining=[]
                for j in idx:
                    change,n=effect(root,ids[j]);e+=1;b+=n
                    if change:remaining.append(j)
                for j in remaining:
                    v,n=auth(root,ids[j]);a+=1;b+=n;dec[j]=int(not v)
    else:
        for j,i in enumerate(ids):
            if proof[j]:continue
            first="auth" if arm=="authority_first" else "effect" if arm=="hash_first" else order[cases[i][0]]
            if first=="auth":
                v,n=auth(root,i);a+=1;b+=n
                if v:continue
                change,n=effect(root,i);e+=1;b+=n;dec[j]=int(change)
            else:
                change,n=effect(root,i);e+=1;b+=n
                if not change:continue
                v,n=auth(root,i);a+=1;b+=n;dec[j]=int(not v)
    return dec,{"auth_acquisitions":a,"hash_acquisitions":e,"file_bytes_read":b,"file_read_ops":2*(a+e)}

def peak_rss(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):return int(line.split()[1])*1024
    except FileNotFoundError:pass
    raise ValueError("RSS unavailable")
def run(root,cases,arm,order,watcher,sink,rx,tx,proc):
    reset(root,cases)
    watched=arm.startswith("persistent") or arm.startswith("epoch")
    persistent=arm.startswith("persistent")
    via_collector=watched and arm!="persistent_direct"
    # Same sink, schema and actual wire format in direct and Collector arms.
    sink.reset();worker_start=watcher.cpu();collector_start=d.proc_cpu(proc.pid)
    parent_start=time.process_time_ns();wall_start=time.perf_counter_ns()
    totals={key:0 for key in ("actor_cpu_ns","actor_file_read_bytes","actor_file_write_bytes","actor_file_read_ops",
         "actor_file_write_ops","actor_metadata_ops","auth_acquisitions","hash_acquisitions","file_bytes_read","file_read_ops",
         "kernel_event_bytes","watch_receipt_bytes","kernel_negative_proofs","complete","kernel_poisoned","otlp_ingress_bytes","otlp_forward_bytes")}
    all_proofs=[];decisions=[];samples=[];latencies=[]
    if persistent:watcher.open(root)
    connect=d.http.client.HTTPConnection("127.0.0.1",rx if via_collector else tx,timeout=30) if watched else None
    try:
        for start in range(0,len(cases),BATCH):
            ids=list(range(start,min(start+BATCH,len(cases))));nonce=secrets.token_bytes(16);t=time.perf_counter_ns()
            if watched:
                if not persistent:watcher.open(root)
                watcher.begin(ids,nonce)
            t_cpu=time.process_time_ns();m=act(root,cases,ids,nonce);totals["actor_cpu_ns"]+=time.process_time_ns()-t_cpu
            for key,v in m.items():totals[key]+=v
            if watched:
                raw,n,bad=watcher.finish();totals["kernel_event_bytes"]+=n
                totals["watch_receipt_bytes"]+=len(raw);totals["kernel_poisoned"]+=int(bad)
                old=len(sink.records);before=sink.bytes;body=d.payload([raw])
                d.transmit(connect,body)
                receipts=sink.records[old:]
                if len(receipts)!=1 or sink.errors:raise RuntimeError("transport records")
                totals["otlp_ingress_bytes"]+=len(body)
                if via_collector:totals["otlp_forward_bytes"]+=sink.bytes-before
                values=d.validate_receipt(receipts[0],0,nonce,np.asarray(ids),watcher.key)-1
                complete=values//3==1;mutation=values%3==1;proof=complete&~mutation
                totals["complete"]+=int(complete.sum());totals["kernel_negative_proofs"]+=int(proof.sum())
                if bad and proof.any():raise RuntimeError("poisoned stream certified absence")
                if not persistent:
                    extra,late=watcher.close()
                    totals["kernel_event_bytes"]+=extra
                    if late:raise RuntimeError("late events")
            else:proof=np.zeros(len(ids),bool)
            x,read=evaluate(root,cases,ids,proof,arm,order)
            for key,v in read.items():totals[key]+=v
            decisions.extend(x);all_proofs.extend(proof)
            latencies.append(time.perf_counter_ns()-t)
            samples.append(peak_rss(os.getpid())+(peak_rss(watcher.process.pid) if watched else 0)+(peak_rss(proc.pid) if via_collector else 0))
        if persistent:
            extra,late=watcher.close();totals["kernel_event_bytes"]+=extra
            if late:raise RuntimeError("late events")
    finally:
        if connect:connect.close()
    worker_cpu=watcher.cpu()-worker_start if watched else 0
    parent_cpu=time.process_time_ns()-parent_start
    collector_cpu=d.proc_cpu(proc.pid)-collector_start if via_collector else 0
    elapsed=time.perf_counter_ns()-wall_start
    truth=oracle(root,cases);dec=np.asarray(decisions,np.int8);proof=np.asarray(all_proofs,bool)
    if np.any(proof&(truth[:,1]!=0)) or np.any(dec!=truth[:,0]):raise RuntimeError("incorrect certificate")
    totals.update({"watch_cpu_ns":worker_cpu,"parent_cpu_ns":parent_cpu,"collector_cpu_ns":collector_cpu,
        "combined_cpu_ns":parent_cpu+worker_cpu+collector_cpu,"observer_cpu_ns":parent_cpu-totals["actor_cpu_ns"]+worker_cpu+collector_cpu,
        "wall_ns":elapsed,"rss_sampled_peak_bytes":max(samples),"cohort_p50_ns":float(np.quantile(latencies,.5)),
        "cohort_p95_ns":float(np.quantile(latencies,.95)),"cohort_p99_ns":float(np.quantile(latencies,.99)),
        "source_acquisitions":totals["auth_acquisitions"]+totals["hash_acquisitions"],
        "network_payload_bytes":totals["otlp_ingress_bytes"]+totals["otlp_forward_bytes"],
        "watch_installs":1 if persistent else len(samples) if watched else 0})
    return dec,truth[:,0],totals
def calibrate(root,cases):
    reset(root,cases);act(root,cases,list(range(len(cases))),b"\x00"*16);order={};details={}
    for p in range(3):
        ids=[i for i,c in enumerate(cases) if c[0]==p];a=e=valid=changed=0
        for i in ids:
            t=time.process_time_ns();v,n=auth(root,i);a+=time.process_time_ns()-t;valid+=v
            t=time.process_time_ns();v,n=effect(root,i);e+=time.process_time_ns()-t;changed+=v
        aa=a+(len(ids)-valid)/len(ids)*e;ee=e+changed/len(ids)*a
        order[p]="auth" if aa<=ee else "effect";details[p]={"n":len(ids),"expected_auth_cpu":aa,"expected_effect_cpu":ee}
    return order,details

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--collector",type=Path,required=True);parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--repeats",type=int,default=10);parser.add_argument("--small",action="store_true");args=parser.parse_args()
    binary=args.collector.resolve()
    if d.digest(binary.read_bytes())!=d.BINARY_SHA:raise ValueError("Collector SHA")
    counts=COUNTS if not args.small else {"train":60,"test":100,"drift":100}
    sink=d.Sink();server=d.ThreadingHTTPServer(("127.0.0.1",0),d.handler(sink));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    rx=d.freeport();tx=server.server_address[1]
    result={"study":"R21-D18","status":"CONTROLLED_PERSISTENT_WATCH_NOT_R21_QUALIFICATION","seeds":SEEDS,"counts":counts,
            "batch_size":BATCH,"collector_binary_sha256":d.BINARY_SHA,"code_sha256":d.digest(Path(__file__).read_bytes()),
            "d14_sha256":d.digest(Path(d.__file__).read_bytes()),"d16_sha256":d.digest(Path(k.__file__).read_bytes()),
            "repeats":args.repeats,"allocations":{}}
    try:
        with tempfile.TemporaryDirectory(prefix="r21-d18-",dir="/dev/shm") as tmp:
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
                    data={k:fixture(root/k,n,SEEDS[k],k) for k,n in counts.items()}
                    t=time.process_time_ns();order,details=calibrate(root/"train",data["train"]);result["calibration_cpu_ns"]=time.process_time_ns()-t
                    result["order"]=order;result["calibration"]=details
                    watcher=Watcher();rng=random.Random(202612171804)
                    try:
                        for role in ("test","drift"):
                            cases=data[role];expected=None;runs=[]
                            for arm in ARMS:
                                x,y,m=run(root/role,cases,arm,order,watcher,sink,rx,tx,proc)
                                if expected is None:expected=x
                                elif not np.array_equal(expected,x):raise RuntimeError("warm mismatch")
                            for repeat in range(args.repeats):
                                order_arms=list(ARMS);rng.shuffle(order_arms);rows={}
                                for arm in order_arms:
                                    x,y,m=run(root/role,cases,arm,order,watcher,sink,rx,tx,proc)
                                    if not np.array_equal(expected,x):raise RuntimeError("mismatch")
                                    rows[arm]=m
                                runs.append({"order":order_arms,"arms":rows})
                                print(role,repeat,{arm:(m["kernel_negative_proofs"],m["hash_acquisitions"],round(m["combined_cpu_ns"]/1e6,2)) for arm,m in rows.items()},flush=True)
                            med={arm:{key:statistics.median(r["arms"][arm][key] for r in runs) for key in runs[0]["arms"][arm]} for arm in ARMS}
                            pairs={}
                            for ref in ARMS:
                                if ref=="persistent_collector":continue
                                pairs[ref]={}
                                for metric in ("observer_cpu_ns","combined_cpu_ns","wall_ns","file_bytes_read","hash_acquisitions"):
                                    v=[1-r["arms"]["persistent_collector"][metric]/r["arms"][ref][metric] if r["arms"][ref][metric] else 0 for r in runs]
                                    pairs[ref][metric]={"median":statistics.median(v),"min":min(v),"positive_count":sum(x>0 for x in v)}
                            result["allocations"][role]={"score":d.score(expected,y),"medians":med,"pairs":pairs,"blocks":runs}
                    finally:watcher.stop()
                finally:
                    proc.terminate()
                    try:proc.wait(10)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
    finally:server.shutdown();server.server_close();thread.join(3)
    args.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({role:{"score":x["score"],"pairs":x["pairs"]} for role,x in result["allocations"].items()}))
if __name__=="__main__":main()
