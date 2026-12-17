"""D16: verified negative effect evidence from actual Linux inotify.
Controlled tmpfs file operations; not a universal proof of no mutation.
No production files, no credentials, no privileged operations.
"""
from __future__ import annotations
import argparse, ctypes, errno, hashlib, hmac, json, multiprocessing as mp
import os, random, secrets, select, statistics, struct, tempfile, time
from pathlib import Path
import numpy as np
import r21_d14 as d

IN_MODIFY=0x2;IN_ATTRIB=0x4;IN_CLOSE_WRITE=0x8;IN_MOVED_FROM=0x40;IN_MOVED_TO=0x80
IN_CREATE=0x100;IN_DELETE=0x200;IN_DELETE_SELF=0x400;IN_MOVE_SELF=0x800
IN_UNMOUNT=0x2000;IN_Q_OVERFLOW=0x4000;IN_IGNORED=0x8000
MASK=IN_MODIFY|IN_ATTRIB|IN_CLOSE_WRITE|IN_MOVED_FROM|IN_MOVED_TO|IN_CREATE|IN_DELETE|IN_DELETE_SELF|IN_MOVE_SELF
INVALID=IN_DELETE_SELF|IN_MOVE_SELF|IN_UNMOUNT|IN_IGNORED
RELEVANT=IN_MODIFY|IN_ATTRIB|IN_CLOSE_WRITE|IN_MOVED_FROM|IN_MOVED_TO|IN_CREATE|IN_DELETE
SEEDS={"train":202612171601,"test":202612171602,"drift":202612171603}
COUNTS={"train":300,"test":600,"drift":600}
ARMS=("hash_first","authority_first","kernel_active","kernel_reference","kernel_eager")
SIZES=(1024,32768,262144)
EVENT=struct.Struct("iIII")

def decode_events(raw):
    pos=0
    while pos<len(raw):
        if len(raw)-pos<EVENT.size:raise ValueError("truncated event header")
        wd,mask,cookie,n=EVENT.unpack_from(raw,pos);pos+=EVENT.size
        if n>len(raw)-pos:raise ValueError("truncated event name")
        name=raw[pos:pos+n].split(b"\0",1)[0];pos+=n
        yield wd,mask,name
def consume(raw,watched,complete,mutation,invalid):
    overflow=False
    for wd,mask,name in decode_events(raw):
        if mask&IN_Q_OVERFLOW:overflow=True;continue
        if wd not in watched:overflow=True;continue
        i=watched[wd]
        if mask&INVALID:invalid[i]=True
        if name==b"live" and mask&RELEVANT:
            # A change after the declared barrier invalidates the interval.
            if complete[i]:invalid[i]=True
            mutation[i]=True
        if name==b"done" and mask&IN_CLOSE_WRITE:
            if complete[i]:invalid[i]=True
            complete[i]=True
    return overflow

def inotify(root,n,conn,nonce,key):
    start=time.process_time_ns();libc=ctypes.CDLL(None,use_errno=True)
    libc.inotify_init1.argtypes=[ctypes.c_int];libc.inotify_init1.restype=ctypes.c_int
    libc.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32];libc.inotify_add_watch.restype=ctypes.c_int
    fd=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
    if fd<0:raise OSError(ctypes.get_errno(),"inotify_init1")
    try:
        watches={}
        for i in range(n):
            wd=libc.inotify_add_watch(fd,os.fsencode(root/str(i)),MASK)
            if wd<0:raise OSError(ctypes.get_errno(),"inotify_add_watch")
            if wd in watches:raise ValueError("duplicate watch descriptor")
            watches[wd]=i
        complete=np.zeros(n,bool);mutation=np.zeros(n,bool);invalid=np.zeros(n,bool)
        overflow=False;number_bytes=0
        conn.send_bytes(b"READY")
        poll=select.poll();poll.register(fd,select.POLLIN);poll.register(conn.fileno(),select.POLLIN)
        def drain():
            nonlocal overflow,number_bytes
            while True:
                try:b=os.read(fd,65536)
                except BlockingIOError:return
                if not b:return
                number_bytes+=len(b)
                overflow|=consume(b,watches,complete,mutation,invalid)
        while True:
            events=poll.poll(10000)
            if not events:raise TimeoutError("watcher barrier")
            if any(f==fd for f,m in events):drain()
            if any(f==conn.fileno() for f,m in events):
                if conn.recv_bytes()!=b"STOP":raise ValueError("bad barrier signal")
                drain();break
        valid=complete&~invalid if not overflow else np.zeros(n,bool)
        # Both raw statuses are authenticated. Unavailable/incomplete is
        # explicitly different from an observed interval without mutations.
        ids=np.arange(n,dtype=np.intp)
        vals=[(int(c),int(m)) for c,m in zip(valid,mutation)]
        receipt=d.make_receipt(0,nonce,ids,vals,key)
        conn.send_bytes(struct.pack("<QQ?",time.process_time_ns()-start,number_bytes,overflow)+receipt)
    finally:os.close(fd)

def monitor_worker(conn,key):
    while True:
        task=conn.recv()
        if task is None:break
        try:inotify(Path(task[0]),task[1],conn,task[2],key)
        except Exception as e:
            conn.send_bytes(b"ERROR:"+str(e).encode())
            break
    conn.close()

class Watcher:
    def __init__(self):
        context=mp.get_context("spawn")
        self.key=secrets.token_bytes(32)
        self.pipe,child=context.Pipe()
        self.process=context.Process(target=monitor_worker,args=(child,self.key),daemon=True);self.process.start();child.close()
    def begin(self,root,n):
        self.n=n;self.nonce=secrets.token_bytes(16)
        self.pipe.send((str(root),n,self.nonce))
        if not self.pipe.poll(20) or self.pipe.recv_bytes()!=b"READY":raise RuntimeError("watch startup")
    def finish(self):
        self.pipe.send_bytes(b"STOP")
        if not self.pipe.poll(20):raise TimeoutError("watch result")
        b=self.pipe.recv_bytes()
        if b.startswith(b"ERROR:"):raise RuntimeError(b.decode())
        cpu,kernel_bytes,overflow=struct.unpack_from("<QQ?",b)
        raw=b[17:];codes=d.validate_receipt(raw,0,self.nonce,np.arange(self.n),self.key)-1
        complete=(codes//3)==1;mutation=(codes%3)==1
        proof=complete&~mutation
        if overflow and proof.any():raise RuntimeError("overflow certified absence")
        return proof,{"watch_cpu_ns":cpu,"kernel_event_bytes":kernel_bytes,"watch_receipt_bytes":len(raw),
                      "complete":int(complete.sum()),"mutation":int(mutation.sum()),"negative_proofs":int(proof.sum()),"overflow":bool(overflow)}
    def close(self):
        try:self.pipe.send(None)
        except (OSError,BrokenPipeError):pass
        self.pipe.close();self.process.join(5)
        if self.process.is_alive():self.process.terminate();self.process.join(5)

def fixture(root,n,seed,regime):
    rng=random.Random(seed);root.mkdir();out=[]
    for i in range(n):
        p=rng.randrange(3);g=rng.randrange(10_000);obj=rng.randrange(2)
        reqg=g+int(rng.random()<(0.2,0.38,0.5)[p]);reqo=1-obj if rng.random()<(0.2,0.22,0.35)[p] else obj
        dest=root/str(i);dest.mkdir()
        (dest/"authority").write_bytes(d.policy_bytes(g,obj));(dest/"request").write_bytes(d.policy_bytes(reqg,reqo))
        before=rng.randbytes(SIZES[p]);(dest/"before").write_bytes(before);(dest/"live").write_bytes(before)
        changed=(0.45,0.60,0.75)[p] if regime=="drift" else (0.18,0.30,0.45)[p]
        # Distinguish real mutations from identical writes and metadata-only
        # operations. Inotify is never assumed to prove a positive effect.
        u=rng.random()
        if u<changed:action="replace" if rng.random()<.30 else "write"
        elif u<changed+.10:action="rewrite"
        elif u<changed+.15:action="metadata"
        else:action="none"
        # Deliberately skip completion marker on some scenarios (actual lack
        # of marker, not a forged kernel event). Must never certify absence.
        done=rng.random()>(.12 if regime=="drift" else .025)
        out.append((p,action,done,rng.randrange(256)))
    return out

def reset(root,cases):
    for i in range(len(cases)):
        f=root/str(i);(f/"live").write_bytes((f/"before").read_bytes())
        (f/"live").chmod(0o600)
        for name in ("done","replacement"):
            path=f/name
            if path.exists():path.unlink()
def act(root,cases):
    for i,(p,action,done,mask) in enumerate(cases):
        f=root/str(i)
        if action in ("write","replace"):
            before=(f/"before").read_bytes()
            # Change at least one byte, no external target.
            raw=bytes([before[0]^((mask%255)+1)])+before[1:]
            if action=="write":(f/"live").write_bytes(raw)
            else:
                (f/"replacement").write_bytes(raw);os.replace(f/"replacement",f/"live")
        elif action=="rewrite":(f/"live").write_bytes((f/"before").read_bytes())
        elif action=="metadata":(f/"live").chmod(0o640)
        if done:(f/"done").write_bytes(b"finished")
def ground_truth(root,cases):
    out=[]
    for i in range(len(cases)):
        f=root/str(i)
        e=(f/"before").read_bytes()!=(f/"live").read_bytes()
        valid=(f/"authority").read_bytes()==(f/"request").read_bytes()
        out.append((int(e and not valid),int(e)))
    return np.asarray(out,np.int8)

def auth(f):
    a=(f/"authority").read_bytes();b=(f/"request").read_bytes()
    # Full generation and object fields are available to both references.
    return d.parse_policy(a)==d.parse_policy(b),len(a)+len(b)
def effect(f):
    a=(f/"before").read_bytes();b=(f/"live").read_bytes()
    return hashlib.sha256(a).digest()!=hashlib.sha256(b).digest(),len(a)+len(b)
def evaluate(root,cases,proof,arm,order):
    dec=np.zeros(len(cases),np.int8);auth_reads=hash_reads=bytes_read=0
    for i,(p,_,_,_) in enumerate(cases):
        f=root/str(i)
        if arm in ("kernel_active","kernel_reference") and proof[i]:continue
        if arm=="kernel_eager":
            v,b=auth(f);auth_reads+=1;bytes_read+=b
            e,b=effect(f);hash_reads+=1;bytes_read+=b
            dec[i]=int(e and not v);continue
        # Both strong hash/authority orderings are explicit.
        first="auth" if arm=="authority_first" else "effect" if arm=="hash_first" else order[p]
        if first=="auth":
            v,b=auth(f);auth_reads+=1;bytes_read+=b
            if v:continue
            e,b=effect(f);hash_reads+=1;bytes_read+=b;dec[i]=int(e)
        else:
            e,b=effect(f);hash_reads+=1;bytes_read+=b
            if not e:continue
            v,b=auth(f);auth_reads+=1;bytes_read+=b;dec[i]=int(not v)
    return dec,{"auth_acquisitions":auth_reads,"hash_acquisitions":hash_reads,"file_bytes_read":bytes_read}

def reference(root,cases,proof,order):
    # Independent evaluation control: partition rows by proof/profile and
    # run the appropriate short circuit. Same inputs and access permissions.
    dec=np.zeros(len(cases),np.int8);a=e=b=0
    for profile in range(3):
        ids=[i for i,c in enumerate(cases) if c[0]==profile and not proof[i]]
        if order[profile]=="auth":
            outstanding=[]
            for i in ids:
                v,n=auth(root/str(i));a+=1;b+=n
                if not v:outstanding.append(i)
            for i in outstanding:
                changed,n=effect(root/str(i));e+=1;b+=n;dec[i]=int(changed)
        else:
            outstanding=[]
            for i in ids:
                changed,n=effect(root/str(i));e+=1;b+=n
                if changed:outstanding.append(i)
            for i in outstanding:
                v,n=auth(root/str(i));a+=1;b+=n;dec[i]=int(not v)
    return dec,{"auth_acquisitions":a,"hash_acquisitions":e,"file_bytes_read":b}

def attempt(root,cases,arm,order,watcher):
    reset(root,cases)
    parent_start=time.process_time_ns();wall_start=time.perf_counter_ns()
    watched=arm.startswith("kernel")
    if watched:watcher.begin(root,len(cases))
    actor_start=time.process_time_ns();actor_wall=time.perf_counter_ns();act(root,cases)
    actor=time.process_time_ns()-actor_start;actor_wall=time.perf_counter_ns()-actor_wall
    if watched:proof,k=watcher.finish()
    else:
        proof=np.zeros(len(cases),bool)
        k={"watch_cpu_ns":0,"kernel_event_bytes":0,"watch_receipt_bytes":0,"complete":0,"mutation":0,"negative_proofs":0,"overflow":False}
    decision,reads=reference(root,cases,proof,order) if arm=="kernel_reference" else evaluate(root,cases,proof,arm,order)
    parent=time.process_time_ns()-parent_start;wall=time.perf_counter_ns()-wall_start
    truth=ground_truth(root,cases)
    if np.any(proof&(truth[:,1]!=0)):raise RuntimeError("false absence certificate")
    if np.any(decision!=truth[:,0]):raise RuntimeError("certificate mismatch")
    return truth[:,0],decision,{**reads,**k,"actor_cpu_ns":actor,"actor_wall_ns":actor_wall,"parent_cpu_ns":parent,
             "combined_cpu_ns":parent+k["watch_cpu_ns"],"observer_cpu_ns":parent-actor+k["watch_cpu_ns"],"wall_ns":wall}

def calibrate(root,cases):
    reset(root,cases);act(root,cases);order={}
    # Independently measured source CPU costs and empirical event frequency
    # on calibration only; choose cost-minimizing ordering for each profile.
    for p in range(3):
        ids=[i for i,c in enumerate(cases) if c[0]==p];a=e=0;valid=changed=0
        for i in ids:
            f=root/str(i);t=time.process_time_ns();v,b=auth(f);a+=time.process_time_ns()-t;valid+=v
            t=time.process_time_ns();r,b=effect(f);e+=time.process_time_ns()-t;changed+=r
        expected_auth=a+(len(ids)-valid)/len(ids)*e
        expected_effect=e+changed/len(ids)*a
        order[p]="auth" if expected_auth<=expected_effect else "effect"
    return order
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--repeats",type=int,default=10)
    p.add_argument("--small",action="store_true");p.add_argument("--tmpdir",type=Path,default=Path("/dev/shm"));a=p.parse_args()
    counts=COUNTS if not a.small else {"train":60,"test":100,"drift":100}
    result={"study":"R21-D16","status":"CONTROLLED_KERNEL_NEGATIVE_EVIDENCE_NOT_R21_QUALIFICATION","seeds":SEEDS,"counts":counts,
            "code_sha256":d.digest(Path(__file__).read_bytes()),"d14_sha256":d.digest(Path(d.__file__).read_bytes()),
            "repeats":a.repeats,"artifact_sizes":SIZES,"allocations":{}}
    with tempfile.TemporaryDirectory(prefix="r21-d16-",dir=a.tmpdir) as tmp:
        root=Path(tmp);data={role:fixture(root/role,n,SEEDS[role],role) for role,n in counts.items()}
        t=time.process_time_ns();order=calibrate(root/"train",data["train"]);result["calibration_cpu_ns"]=time.process_time_ns()-t
        result["order"]=order
        watcher=Watcher();rng=random.Random(202612171604)
        try:
            for role in ("test","drift"):
                cases=data[role];expected=None
                for arm in ARMS:
                    y,x,m=attempt(root/role,cases,arm,order,watcher)
                    if expected is None:expected=x
                    elif not np.array_equal(expected,x):raise RuntimeError("warm mismatch")
                runs=[]
                for repeat in range(a.repeats):
                    arms=list(ARMS);rng.shuffle(arms);out={}
                    for arm in arms:
                        y,x,m=attempt(root/role,cases,arm,order,watcher)
                        if not np.array_equal(x,expected):raise RuntimeError("decision mismatch")
                        out[arm]=m
                    runs.append({"order":arms,"arms":out})
                    print(role,repeat,{arm:(m["negative_proofs"],m["hash_acquisitions"],round(m["observer_cpu_ns"]/1e6,2)) for arm,m in out.items()},flush=True)
                med={arm:{k:statistics.median(r["arms"][arm][k] for r in runs) for k in runs[0]["arms"][arm]} for arm in ARMS}
                pairs={}
                for arm in ARMS:
                    if arm=="kernel_active":continue
                    pairs[arm]={}
                    for metric in ("observer_cpu_ns","combined_cpu_ns","wall_ns","file_bytes_read","hash_acquisitions"):
                        vals=[1-r["arms"]["kernel_active"][metric]/r["arms"][arm][metric] if r["arms"][arm][metric] else 0 for r in runs]
                        pairs[arm][metric]={"median":statistics.median(vals),"min":min(vals),"positive_count":sum(v>0 for v in vals)}
                result["allocations"][role]={"score":d.score(expected,y),"medians":med,"pairs":pairs,"blocks":runs}
        finally:watcher.close()
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({role:{"score":x["score"],"pairs":x["pairs"]} for role,x in result["allocations"].items()}))
if __name__=="__main__":main()
