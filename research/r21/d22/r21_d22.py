"""D22: full controlled sealed publication/receipt chain comparison, Linux only.
No production activity. Same-user mediator/receiver, not adversarial trust.
"""
from __future__ import annotations
import argparse,array,hashlib,hmac,json,multiprocessing as mp,os,random,resource,secrets,socket,statistics,struct,time
from pathlib import Path
import r21_d21 as k
SCOPE=b"R21-D22-chain-v1"
PACKET=struct.Struct("!4s16sQ16s6QB")
CHALLENGE=struct.Struct("!Q16s")
ACK=struct.Struct("!B")
MAGIC=b"R222"
ARMS=("json_two","binary_two","binary_one","cached_readback","chunk_readback")
SEEDS={"small":202612172201,"large":202612172202}
SIZES={"small":(4096,16384,65536),"large":(65536,262144,1048576)}
def body(gen,nonce,prior,current,effect):
    return {"scope":SCOPE.hex(),"generation":gen,"nonce":nonce.hex(),"old":prior,"new":current,"net_effect":effect}
def encode(codec,gen,nonce,prior,current,effect,key):
    if codec=="json":return k.canonical(k.sign(body(gen,nonce,prior,current,effect),key))
    raw=PACKET.pack(MAGIC,SCOPE,gen,nonce,*prior,*current,effect)
    return raw+hmac.digest(key,raw,"sha256")
def decode(codec,raw,gen,nonce,prior,current,key,expected_source=True):
    if codec=="json":
        obj=json.loads(raw)
        if set(obj)!={"body","mac"} or set(obj["body"])!={"scope","generation","nonce","old","new","net_effect"}:raise ValueError("schema")
        b=obj["body"];effect=b["net_effect"]
        if not hmac.compare_digest(obj["mac"],hmac.digest(key,k.canonical(b),"sha256").hex()):raise ValueError("MAC")
        if b!=body(gen,nonce,prior,current,effect):raise ValueError("binding")
    else:
        if len(raw)!=PACKET.size+32:raise ValueError("length")
        data,mac=raw[:-32],raw[-32:]
        if not hmac.compare_digest(mac,hmac.digest(key,data,"sha256")):raise ValueError("MAC")
        magic,scope,g,n,*tail=PACKET.unpack(data)
        if (magic,scope,g,n)!=(MAGIC,SCOPE,gen,nonce) or tail[:3]!=prior or tail[3:6]!=current:raise ValueError("binding")
        effect=tail[6]
    if type(effect) is not int or effect not in ((0,1) if expected_source else (2,)):raise ValueError("effect")
    return effect
def transfer(sock,raw,fds):
    if sock.sendmsg([raw],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array("i",fds))])!=len(raw):raise OSError("short transfer")
def receive(sock,count):
    ar=array.array("i");raw,anc,flags,_=sock.recvmsg(8192,socket.CMSG_SPACE(count*ar.itemsize),socket.MSG_CMSG_CLOEXEC)
    opened=[]
    try:
        for lev,ty,b in anc:
            if (lev,ty)!=(socket.SOL_SOCKET,socket.SCM_RIGHTS):raise ValueError("ancillary")
            f=array.array("i");f.frombytes(b[:len(b)-len(b)%f.itemsize]);opened.extend(f)
        if flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC) or len(opened)!=count or not raw:raise ValueError("transfer")
        return raw,opened
    except BaseException:
        for f in opened:os.close(f)
        raise
def exact(fd):
    b=k.read_all(fd)
    return b,len(b)
def chunk_compare(old,new,prior,current):
    if prior[2]!=current[2]:return 1,0
    size=prior[2];off=used=0
    while off<size:
        n=min(65536,size-off);a=os.pread(old,n,off);b=os.pread(new,n,off)
        if len(a)!=n or len(b)!=n:raise OSError("short pread")
        used+=2*n
        if a!=b:return 1,used
        off+=n
    return 0,used
def worker(sock,key,n,arm,genesis):
    sock.settimeout(30);prior_fd=None
    two=arm.endswith("_two");codec="json" if arm=="json_two" else "binary";source=arm not in ("cached_readback","chunk_readback")
    try:
        raw,fds=receive(sock,1);prior_fd=fds[0]
        if raw!=b"GENESIS" or not k.is_sealed(prior_fd) or k.identity(prior_fd)!=genesis:raise ValueError("genesis")
        prior=genesis
        cache=k.read_all(prior_fd) if arm=="cached_readback" else None
        sock.send(b"READY")
        start=time.process_time_ns();reads=0;lat=[];payload=0;fd_count=0;decisions=hashlib.sha256()
        for i in range(n):
            t=time.perf_counter_ns();nonce=secrets.token_bytes(16);sock.send(CHALLENGE.pack(i,nonce))
            raw,fds=receive(sock,2 if two else 1);new=fds[-1]
            try:
                payload+=len(raw);fd_count+=len(fds)
                if two and (not k.is_sealed(fds[0]) or k.identity(fds[0])!=prior):raise ValueError("old FD")
                if not k.is_sealed(new):raise ValueError("new FD")
                cur=k.identity(new)
                # Retained prior descriptor is sealed irrevocably; no need to
                # requery the same inode when accepting its next successor.
                effect=decode(codec,raw,i,nonce,prior,cur,key,source)
                if arm=="cached_readback":
                    b,nr=exact(new);reads+=nr;effect=int(cache!=b);cache=b
                elif arm=="chunk_readback":
                    effect,nr=chunk_compare(prior_fd,new,prior,cur);reads+=nr
                os.close(prior_fd);prior_fd=os.dup(new);prior=cur
                decisions.update(bytes([effect]));sock.send(ACK.pack(effect));lat.append(time.perf_counter_ns()-t)
            finally:
                for f in fds:os.close(f)
        cpu=time.process_time_ns()-start
        sock.send(k.canonical({"cpu_ns":cpu,"observer_read_bytes":reads,"receipt_bytes":payload,"fd_transfers":fd_count,"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"receiver_p99_ns":sorted(lat)[min(len(lat)-1,int(.99*len(lat)))],"decisions_sha256":decisions.hexdigest()}))
    finally:
        if prior_fd is not None:os.close(prior_fd)
        sock.close()
def proposal(rng,old,i,regime):
    if i%4==0:return old
    if i%4==1:
        pos=rng.randrange(len(old));return old[:pos]+bytes([old[pos]^1])+old[pos+1:]
    if i%4==2:return rng.randbytes(rng.choice(SIZES[regime]))
    # resize, preserving prefix; forces a trivial length witness
    return old[:-1] if len(old)>4096 else old+b"X"
def run(arm,regime,n):
    rng=random.Random(SEEDS[regime]);old_data=rng.randbytes(SIZES[regime][1]);old=k.publish(old_data);key=secrets.token_bytes(32)
    s1,s2=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);s1.settimeout(30);s2.settimeout(30)
    ctx=mp.get_context("spawn");proc=ctx.Process(target=worker,args=(s2,key,n,arm,k.identity(old)))
    setup=time.perf_counter_ns();proc.start();s2.close()
    try:
        transfer(s1,b"GENESIS",[old])
        if s1.recv(16)!=b"READY":raise RuntimeError("genesis")
        setup=time.perf_counter_ns()-setup
        source=arm not in ("cached_readback","chunk_readback");codec="json" if arm=="json_two" else "binary";two=arm.endswith("_two")
        totals={"producer_cpu_ns":0,"wall_ns":0,"bytes_written":0,"oracle_read_bytes":0,"correct":0,"packet_bytes":0}
        lat=[];expected_hash=hashlib.sha256()
        for i in range(n):
            new_data=proposal(rng,old_data,i,regime)
            t=time.process_time_ns();w=time.perf_counter_ns()
            gen,nonce=CHALLENGE.unpack(s1.recv(CHALLENGE.size))
            if gen!=i:raise ValueError("challenge")
            new=k.publish(new_data)
            try:
                e=int(old_data!=new_data) if source else 2
                packet=encode(codec,i,nonce,k.identity(old),k.identity(new),e,key)
                transfer(s1,packet,[old,new] if two else [new])
                outcome=ACK.unpack(s1.recv(ACK.size))[0]
                elapsed=time.perf_counter_ns()-w;cpu=time.process_time_ns()-t;lat.append(elapsed)
                totals["wall_ns"]+=elapsed;totals["producer_cpu_ns"]+=cpu;totals["bytes_written"]+=len(new_data);totals["packet_bytes"]+=len(packet)
                # Separately audit actual sealed objects outside measured sender
                # and outside receiver CPU (receiver waits for next proposal).
                a=k.read_all(old);b=k.read_all(new);verdict=int(a!=b);totals["oracle_read_bytes"]+=len(a)+len(b)
                if verdict!=outcome or b!=new_data:raise RuntimeError("incorrect decision")
                totals["correct"]+=1;expected_hash.update(bytes([verdict]))
                os.close(old);old=os.dup(new);old_data=new_data
            finally:os.close(new)
        r=json.loads(s1.recv(8192))
        if r["decisions_sha256"]!=expected_hash.hexdigest() or r["receipt_bytes"]!=totals["packet_bytes"]:raise RuntimeError("audit mismatch")
        totals.update(r);totals["combined_cpu_ns"]=totals["producer_cpu_ns"]+r["cpu_ns"];totals["setup_wall_ns"]=setup
        totals["p99_wall_ns"]=sorted(lat)[min(len(lat)-1,int(.99*len(lat)))];return totals
    finally:
        os.close(old);s1.close();proc.join(10)
        if proc.is_alive():proc.terminate();proc.join()
        if proc.exitcode!=0:raise RuntimeError(f"receiver exit {proc.exitcode}")
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);a.add_argument("--n",type=int,default=800);a.add_argument("--repeats",type=int,default=8);args=a.parse_args()
    result={"study":"R21-D22","status":"CONTROLLED_SEALED_CHAIN_NOT_QUALIFICATION","n":args.n,"repeats":args.repeats,"seeds":SEEDS,"sizes":SIZES,"source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"d21_sha256":hashlib.sha256(Path(k.__file__).read_bytes()).hexdigest(),"allocations":{}}
    rnd=random.Random(202612172203)
    for regime in SIZES:
        blocks=[];expected=None
        for rep in range(args.repeats):
            order=list(ARMS);rnd.shuffle(order);rows={}
            for arm in order:
                row=run(arm,regime,args.n)
                if expected is None:expected=row["decisions_sha256"]
                elif row["decisions_sha256"]!=expected:raise RuntimeError("paired equality")
                rows[arm]=row
            blocks.append({"order":order,"arms":rows});print(regime,rep,{arm:round(row["combined_cpu_ns"]/1e6,2) for arm,row in rows.items()},flush=True)
        cand="binary_one";pairs={}
        for ref in ARMS:
            if ref==cand:continue
            pairs[ref]={}
            for metric in ("combined_cpu_ns","cpu_ns","producer_cpu_ns","wall_ns","observer_read_bytes","receipt_bytes","p99_wall_ns"):
                vals=[1-b["arms"][cand][metric]/b["arms"][ref][metric] for b in blocks if b["arms"][ref][metric]]
                pairs[ref][metric]={"median":statistics.median(vals),"minimum":min(vals),"wins":sum(v>0 for v in vals),"n":len(vals)} if vals else None
        result["allocations"][regime]={"blocks":blocks,"paired":pairs,"medians":{arm:{m:statistics.median(b["arms"][arm][m] for b in blocks) for m in blocks[0]["arms"][arm] if m!="decisions_sha256"} for arm in ARMS}}
    args.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({reg:x["paired"] for reg,x in result["allocations"].items()}))
if __name__=="__main__":main()
